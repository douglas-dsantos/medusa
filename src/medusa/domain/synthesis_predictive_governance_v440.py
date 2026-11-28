"""MEDUSA V4.40 campaign extension, paired inference, and resource governance.

Coverage remains governed by V4.39's bounded, time-uniform empirical-Bernstein
rule. Continuous metrics (CRPS and interval width) use fixed-horizon paired
t intervals and descriptive MCSEs only; they are never used for sequential
stopping here. Extension events are append-only and hash chained.
"""
from __future__ import annotations

from hashlib import sha256
import json
import math
import os
from pathlib import Path
import platform
import sys
import time
from typing import Any

import numpy as np
from scipy.stats import t as student_t

from medusa.domain import synthesis_predictive_design_v437 as v437
from medusa.domain import synthesis_predictive_precision_v439 as v439
from medusa.domain.synthesis_predictive_validation_v436 import METHODS

VERSION = "4.40.0"
METHOD_VERSION = "1.1.0"
EXTENSION_SCHEMA = "medusa.v440.campaign-extension-ledger.v1"
COMPARISON_SCHEMA = "medusa.v440.paired-continuous-metric-comparison.v1"
RESOURCE_SCHEMA = "medusa.v440.shard-resource-ledger.v1"


def _json_digest(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return sha256(raw).hexdigest()


def _v437_config_digest(cfg: dict[str, Any]) -> str:
    return sha256(json.dumps(cfg, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _file_digest(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    raw = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    with temp.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(raw)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)


def _validate_checkpoint_accounting(checkpoint: dict[str, Any], cfg: dict[str, Any]) -> None:
    states = checkpoint.get("scenario_states")
    if not isinstance(states, dict) or not states:
        raise ValueError("checkpoint contains no scenario states")
    expected_scenarios = {x["scenario_id"] for x in v437._scenario_definitions(cfg)}
    if set(states) != expected_scenarios:
        raise ValueError("checkpoint scenarios differ from the immutable campaign design")
    for sid, state in states.items():
        completed = int(state.get("completed_replications", -1))
        valid = int(state.get("valid_replications", -1))
        failures = int(state.get("failures", -1))
        if completed < 0 or valid < 0 or failures < 0 or valid + failures != completed:
            raise ValueError(f"scenario {sid} has inconsistent completed/valid/failure counts")
        if completed > cfg["outer_replications"]:
            raise ValueError(f"scenario {sid} exceeds the configured outer_replications")
        if int(state.get("study_count", -1)) not in cfg["study_counts"]:
            raise ValueError(f"scenario {sid} has an unexpected study count")
        for method in METHODS:
            for field in ("crps_scores", "crps_target_mcse"):
                values = state.get(field, {}).get(method)
                if not isinstance(values, list) or len(values) != valid:
                    raise ValueError(f"scenario {sid} {field}/{method} does not match valid_replications")
            for field in ("conditional_coverages", "interval_widths"):
                for level in cfg["confidence_levels"]:
                    values = state.get(field, {}).get(method, {}).get(str(level))
                    if not isinstance(values, list) or len(values) != valid:
                        raise ValueError(f"scenario {sid} {field}/{method}/{level} does not match valid_replications")
        for field in ("sample_size_totals", "observed_se_means", "theoretical_se_means", "se_estimation_ratio_means"):
            values = state.get(field)
            if not isinstance(values, list) or len(values) != valid:
                raise ValueError(f"scenario {sid} {field} does not match valid_replications")
        if not isinstance(state.get("scenario_seed"), int):
            raise ValueError(f"scenario {sid} is missing its deterministic scenario seed")


def verify_extension_ledger(ledger: dict[str, Any]) -> dict[str, Any]:
    if ledger.get("schema") != EXTENSION_SCHEMA:
        raise ValueError("extension ledger schema is invalid")
    events = ledger.get("events")
    if not isinstance(events, list):
        raise ValueError("extension ledger events must be a list")
    previous = ledger.get("root_configuration_sha256")
    expected_from = ledger.get("initial_outer_replications")
    for index, event in enumerate(events, start=1):
        if event.get("event_index") != index or event.get("previous_event_sha256") != previous:
            raise ValueError("extension ledger chain order or previous hash is invalid")
        if event.get("from_outer_replications") != expected_from:
            raise ValueError("extension ledger replication sequence is discontinuous")
        body = {k: v for k, v in event.items() if k != "event_sha256"}
        if _json_digest(body) != event.get("event_sha256"):
            raise ValueError(f"extension ledger event {index} hash mismatch")
        previous = event["event_sha256"]
        expected_from = event["to_outer_replications"]
    return {"valid": True, "event_count": len(events), "final_outer_replications": expected_from,
            "final_event_sha256": previous}


def extend_campaign(
    *,
    checkpoint_path: str | Path,
    previous_report_path: str | Path,
    new_outer_replications: int,
    extension_reason: str,
    extension_ledger_path: str | Path,
    extension_config_path: str | Path,
) -> dict[str, Any]:
    """Append replications to an existing V4.39 checkpoint without changing its DGP.

    Existing data, scenario seeds, method budgets, and replication indices are
    retained. The previous precision report is preserved; a new report path is
    returned for the next V4.39/V4.40 resume invocation.
    """
    checkpoint_file = Path(checkpoint_path).expanduser().resolve()
    report_file = Path(previous_report_path).expanduser().resolve()
    ledger_file = Path(extension_ledger_path).expanduser().resolve()
    config_file = Path(extension_config_path).expanduser().resolve()
    if not checkpoint_file.is_file() or not report_file.is_file():
        raise ValueError("both the existing checkpoint and its last precision report are required")
    reason = str(extension_reason).strip()
    if len(reason) < 8 or len(reason) > 1000:
        raise ValueError("extension_reason must contain between 8 and 1,000 characters")
    checkpoint = json.loads(checkpoint_file.read_text(encoding="utf-8"))
    previous_report = json.loads(report_file.read_text(encoding="utf-8"))
    if checkpoint.get("schema") != "medusa.v438.design-variable-predictive-campaign.v1":
        raise ValueError("only a V4.38/V4.39 design-variable campaign checkpoint can be extended")
    old_cfg = v437.validate_design_campaign_config(v439._raw_campaign_config(checkpoint.get("configuration", {})))
    _validate_checkpoint_accounting(checkpoint, old_cfg)
    old_digest = _v437_config_digest(old_cfg)
    if checkpoint.get("configuration_sha256") != old_digest:
        raise ValueError("checkpoint configuration digest mismatch")
    if previous_report.get("checkpoint_sha256") != _file_digest(checkpoint_file):
        raise ValueError("previous precision report does not match the current checkpoint")
    if previous_report.get("configuration_sha256") != v439._canonical_digest(old_cfg):
        raise ValueError("previous report configuration differs from checkpoint")
    if new_outer_replications <= old_cfg["outer_replications"]:
        raise ValueError("new_outer_replications must strictly exceed the current campaign cap")
    if isinstance(new_outer_replications, bool) or not isinstance(new_outer_replications, int) or new_outer_replications > 100_000:
        raise ValueError("new_outer_replications must be an integer no greater than 100,000")

    candidate_raw = v439._raw_campaign_config(old_cfg)
    candidate_raw["outer_replications"] = new_outer_replications
    new_cfg = v437.validate_design_campaign_config(candidate_raw)
    immutable_old_design = {k: v for k, v in v439._raw_campaign_config(old_cfg).items() if k != "outer_replications"}
    immutable_new_design = {k: v for k, v in v439._raw_campaign_config(new_cfg).items() if k != "outer_replications"}
    if immutable_old_design != immutable_new_design:
        raise ValueError("extension may change only outer_replications; DGP, methods, seeds and draw budgets are immutable")
    _validate_checkpoint_accounting(checkpoint, old_cfg)

    embedded_ledger = checkpoint.get("medusa_v440_extension_ledger")
    if embedded_ledger is not None:
        ledger = embedded_ledger
        verification = verify_extension_ledger(ledger)
        repair_external_ledger = False
        if ledger_file.exists():
            external_ledger = json.loads(ledger_file.read_text(encoding="utf-8"))
            if _json_digest(external_ledger) != _json_digest(ledger):
                # The checkpoint is the commit point. If a process stopped after
                # replacing it but before refreshing the sidecar, the sidecar may
                # be a verified strict prefix of the embedded append-only ledger.
                # Repair only that exact crash-recovery case; reject divergence or
                # an external ledger that is ahead of the checkpoint.
                verify_extension_ledger(external_ledger)
                same_ledger_header = all(
                    external_ledger.get(key) == ledger.get(key)
                    for key in (
                        "schema", "campaign_root_configuration_sha256",
                        "root_configuration_sha256", "initial_outer_replications",
                    )
                )
                external_events = external_ledger.get("events", [])
                embedded_events = ledger.get("events", [])
                is_verified_prefix = (
                    same_ledger_header
                    and len(external_events) < len(embedded_events)
                    and embedded_events[:len(external_events)] == external_events
                )
                if not is_verified_prefix:
                    raise ValueError("external extension ledger differs from checkpoint-embedded ledger")
                repair_external_ledger = True
        if ledger.get("campaign_root_configuration_sha256") != _json_digest(immutable_old_design):
            raise ValueError("extension ledger belongs to a different campaign design")
        if verification["final_outer_replications"] != old_cfg["outer_replications"]:
            raise ValueError("extension ledger does not end at the current campaign cap")
        previous_event_hash = verification["final_event_sha256"]
        events = list(ledger["events"])
        root_digest = ledger["root_configuration_sha256"]
        initial_cap = ledger["initial_outer_replications"]
        if repair_external_ledger:
            _atomic_json(ledger_file, ledger)
    elif ledger_file.exists():
        ledger = json.loads(ledger_file.read_text(encoding="utf-8"))
        verification = verify_extension_ledger(ledger)
        if ledger.get("campaign_root_configuration_sha256") != _json_digest(immutable_old_design):
            raise ValueError("extension ledger belongs to a different campaign design")
        if verification["final_outer_replications"] != old_cfg["outer_replications"]:
            raise ValueError("extension ledger does not end at the current campaign cap")
        previous_event_hash = verification["final_event_sha256"]
        events = list(ledger["events"])
        root_digest = ledger["root_configuration_sha256"]
        initial_cap = ledger["initial_outer_replications"]
    else:
        events = []
        root_digest = old_digest
        previous_event_hash = root_digest
        initial_cap = old_cfg["outer_replications"]
        ledger = {
            "schema": EXTENSION_SCHEMA,
            "campaign_root_configuration_sha256": _json_digest(immutable_old_design),
            "root_configuration_sha256": root_digest,
            "initial_outer_replications": initial_cap,
            "events": [],
            "synthetic_only": True,
            "clinical_use_authorized": False,
            "production_pooling_authorized": False,
        }

    prior_checkpoint_digest = _file_digest(checkpoint_file)
    prior_report_digest = _file_digest(report_file)
    event_body = {
        "event_index": len(events) + 1,
        "from_outer_replications": old_cfg["outer_replications"],
        "to_outer_replications": new_outer_replications,
        "reason": reason,
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "prior_checkpoint_sha256": prior_checkpoint_digest,
        "prior_precision_report_sha256": prior_report_digest,
        "immutable_campaign_design_sha256": _json_digest(immutable_old_design),
        "preserved_scenario_seed_policy": "scenario_seed and per-replication index are unchanged; V4.37 deterministic seed derivation continues at the previous completed_replications index",
        "new_configuration_sha256": _v437_config_digest(new_cfg),
    }
    event = {**event_body, "previous_event_sha256": previous_event_hash}
    event["event_sha256"] = _json_digest(event)
    events.append(event)
    ledger["events"] = events
    verification = verify_extension_ledger(ledger)

    updated = dict(checkpoint)
    updated["configuration"] = new_cfg
    updated["configuration_sha256"] = _v437_config_digest(new_cfg)
    updated["application_version"] = VERSION
    updated["medusa_v440_extension_ledger"] = ledger
    for state in updated["scenario_states"].values():
        state["status"] = "in_progress" if int(state["completed_replications"]) < new_outer_replications else (
            "complete_with_failures" if int(state["failures"]) else "complete"
        )
    updated["status"] = "in_progress"
    meta = {
        "schema": "medusa.v440.extension-resume-context.v1",
        "precision_configuration": previous_report.get("precision_configuration"),
        "familywise_endpoint_count": previous_report.get("familywise_endpoint_count"),
        "campaign_context": previous_report.get("campaign_context"),
        "previous_report_sha256": prior_report_digest,
        "next_report_path": str(report_file.with_name(f"{report_file.stem}.extension{len(events):03d}{report_file.suffix}")),
        "extension_ledger_path": str(ledger_file),
    }
    updated["medusa_v440_resume_context"] = meta

    distinct_paths = {checkpoint_file, report_file, ledger_file, config_file}
    if len(distinct_paths) != 4:
        raise ValueError("checkpoint, report, extension ledger and config outputs must use distinct paths")
    if config_file.exists():
        raise ValueError("extension config output already exists; choose a new path")
    next_report = Path(meta["next_report_path"])
    if next_report.exists():
        raise ValueError("next report path already exists; choose a new report stem")
    # Write sidecars first; checkpoint replacement is the commit point.
    _atomic_json(config_file, v439._raw_campaign_config(new_cfg))
    _atomic_json(checkpoint_file, updated)
    _atomic_json(ledger_file, ledger)
    return {
        "status": "extension_prepared",
        "from_outer_replications": old_cfg["outer_replications"],
        "to_outer_replications": new_outer_replications,
        "added_replications_per_scenario": new_outer_replications - old_cfg["outer_replications"],
        "scenario_count": len(updated["scenario_states"]),
        "completed_replications_preserved": sum(int(s["completed_replications"]) for s in updated["scenario_states"].values()),
        "configuration_sha256": updated["configuration_sha256"],
        "extension_event": event,
        "ledger_verification": verification,
        "extension_config_path": str(config_file),
        "next_report_path": meta["next_report_path"],
        "previous_report_preserved_at": str(report_file),
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }


def _finite_array(values: Any, label: str) -> np.ndarray:
    arr = np.asarray(values, dtype=float)
    if arr.ndim != 1 or not np.all(np.isfinite(arr)):
        raise ValueError(f"{label} must be a finite one-dimensional sequence")
    return arr


def _fixed_horizon_t_summary(values: np.ndarray, *, alpha: float) -> dict[str, Any]:
    n = int(values.size)
    if n == 0:
        return {"n": 0, "mean": None, "sample_sd": None, "outer_mcse": None,
                "confidence_interval": None, "status": "insufficient_data"}
    mean = float(np.mean(values))
    if n < 2:
        return {"n": n, "mean": mean, "sample_sd": None, "outer_mcse": None,
                "confidence_interval": None, "status": "insufficient_data"}
    sd = float(np.std(values, ddof=1))
    mcse = sd / math.sqrt(n)
    critical = float(student_t.ppf(1.0 - alpha / 2.0, df=n - 1))
    half = critical * mcse
    return {
        "n": n,
        "mean": mean,
        "sample_sd": sd,
        "outer_mcse": mcse,
        "confidence_interval": {"level": 1.0 - alpha, "lower": mean - half, "upper": mean + half,
                                "half_width": half, "critical_value": critical, "degrees_of_freedom": n - 1},
        "status": "computed_fixed_horizon_t_interval",
        "assumptions": "independent outer replications and finite variance; Student-t interval is fixed-horizon and approximate unless paired differences are normally distributed",
    }


def _inner_mcse_adjustment(inner_mcse: np.ndarray, n: int) -> dict[str, Any]:
    if inner_mcse.size == 0:
        return {"mean_inner_mcse": None, "inner_mcse_contribution_to_mean": None, "combined_mcse": None}
    if np.any(inner_mcse < 0):
        raise ValueError("inner MCSE values must be nonnegative")
    # If each outer score has an independent inner Monte Carlo error s_i,
    # Var(mean score) gets sum(s_i^2)/n^2.
    contribution = float(math.sqrt(float(np.sum(inner_mcse ** 2)) / (n ** 2))) if n else None
    return {
        "mean_inner_mcse": float(np.mean(inner_mcse)),
        "inner_mcse_contribution_to_mean": contribution,
        "combined_mcse": contribution,
    }


def compare_paired_continuous_metrics(
    checkpoint: dict[str, Any],
    comparison_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Fixed-horizon paired comparisons of CRPS and interval width vs baseline.

    Negative score difference (method minus baseline) favours the candidate.
    Margins must be explicitly predeclared; no superiority/non-inferiority
    label is emitted without them. Bonferroni controls the declared comparison
    family. These intervals are not valid for sequential peeking.
    """
    cfg = comparison_config or {}
    if not isinstance(cfg, dict):
        raise ValueError("comparison_config must be an object")
    allowed = {"baseline_method", "alpha", "metrics", "margins", "multiplicity_adjustment"}
    extra = sorted(set(cfg) - allowed)
    if extra:
        raise ValueError(f"unsupported comparison fields: {', '.join(extra)}")
    baseline = cfg.get("baseline_method", "pcd_full")
    if baseline not in METHODS:
        raise ValueError("baseline_method must be one of the registered predictive methods")
    alpha = cfg.get("alpha", 0.05)
    if isinstance(alpha, bool) or not isinstance(alpha, (int, float)) or not math.isfinite(float(alpha)) or not 0.001 <= float(alpha) <= 0.2:
        raise ValueError("alpha must be finite and between 0.001 and 0.2")
    metrics = cfg.get("metrics", ["crps", "interval_width"])
    if not isinstance(metrics, list) or not metrics or len(set(metrics)) != len(metrics) or any(m not in {"crps", "interval_width"} for m in metrics):
        raise ValueError("metrics must be a nonempty unique subset of crps and interval_width")
    margins = cfg.get("margins", {})
    if not isinstance(margins, dict) or set(margins) - {"crps", "interval_width"}:
        raise ValueError("margins may contain only crps and interval_width")
    normalized_margins: dict[str, dict[str, float]] = {}
    for metric, item in margins.items():
        if not isinstance(item, dict) or set(item) - {"superiority", "noninferiority"}:
            raise ValueError(f"margins for {metric} must specify superiority/noninferiority")
        row = {}
        for key, value in item.items():
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)) or float(value) < 0:
                raise ValueError(f"{metric} {key} margin must be finite and nonnegative")
            row[key] = float(value)
        normalized_margins[metric] = row

    scenarios = checkpoint.get("scenario_states")
    if not isinstance(scenarios, dict) or not scenarios:
        raise ValueError("checkpoint contains no scenario states")
    campaign_cfg = v437.validate_design_campaign_config(v439._raw_campaign_config(checkpoint.get("configuration", {})))
    scenario_comparison_counts = 0
    for state in scenarios.values():
        for method in METHODS:
            if method == baseline:
                continue
            for metric in metrics:
                scenario_comparison_counts += len(campaign_cfg["confidence_levels"]) if metric == "interval_width" else 1
    endpoint_count = scenario_comparison_counts
    if endpoint_count <= 0:
        raise ValueError("no paired comparisons are available")
    adjusted_alpha = float(alpha) / endpoint_count if cfg.get("multiplicity_adjustment", True) else float(alpha)
    comparisons: list[dict[str, Any]] = []
    scenario_metric_summaries: dict[str, Any] = {}
    for sid, state in scenarios.items():
        completed = int(state.get("completed_replications", 0))
        valid = int(state.get("valid_replications", 0))
        failures = int(state.get("failures", 0))
        failure_free = failures == 0 and completed == valid
        campaign_complete = completed == campaign_cfg["outer_replications"]
        inferential_gate = failure_free and campaign_complete
        scenario_metric_summaries[sid] = {}
        for metric in metrics:
            scenario_metric_summaries[sid][metric] = {"descriptive_by_method": {}, "paired_vs_baseline": {}}
            for method in METHODS:
                if metric == "crps":
                    method_values = _finite_array(state.get("crps_scores", {}).get(method, []), f"{sid}/{method}/crps")
                    method_inner = _finite_array(state.get("crps_target_mcse", {}).get(method, []), f"{sid}/{method}/crps_inner_mcse")
                    method_summary = _fixed_horizon_t_summary(method_values, alpha=float(alpha))
                    if method_inner.size != method_values.size:
                        raise ValueError(f"inner CRPS MCSE accounting differs for {sid}/{method}")
                    method_summary["inner_mcse"] = _inner_mcse_adjustment(method_inner, int(method_values.size))
                    method_summary["interval_note"] = "fixed-horizon t interval for outer mean; inner Monte Carlo uncertainty is reported separately"
                    scenario_metric_summaries[sid][metric]["descriptive_by_method"][method] = method_summary
                else:
                    scenario_metric_summaries[sid][metric]["descriptive_by_method"][method] = {}
                    for level in campaign_cfg["confidence_levels"]:
                        method_values = _finite_array(state.get("interval_widths", {}).get(method, {}).get(str(level), []), f"{sid}/{method}/width/{level}")
                        scenario_metric_summaries[sid][metric]["descriptive_by_method"][method][str(level)] = _fixed_horizon_t_summary(method_values, alpha=float(alpha))
            if metric == "crps":
                base = _finite_array(state.get("crps_scores", {}).get(baseline, []), f"{sid}/{baseline}/crps")
                base_inner = _finite_array(state.get("crps_target_mcse", {}).get(baseline, []), f"{sid}/{baseline}/crps_inner_mcse")
                levels: list[str | None] = [None]
            else:
                base = None
                base_inner = np.asarray([], dtype=float)
                levels = [str(x) for x in campaign_cfg["confidence_levels"]]
            for method in METHODS:
                if method == baseline:
                    continue
                if metric == "crps":
                    candidate = _finite_array(state.get("crps_scores", {}).get(method, []), f"{sid}/{method}/crps")
                    inner = _finite_array(state.get("crps_target_mcse", {}).get(method, []), f"{sid}/{method}/crps_inner_mcse")
                    base_values = base
                else:
                    candidate = None
                    inner = np.asarray([], dtype=float)
                    base_values = None
                for level in levels:
                    if metric == "interval_width":
                        candidate = _finite_array(state.get("interval_widths", {}).get(method, {}).get(level, []), f"{sid}/{method}/width/{level}")
                        base_values = _finite_array(state.get("interval_widths", {}).get(baseline, {}).get(level, []), f"{sid}/{baseline}/width/{level}")
                    if candidate.size != base_values.size or candidate.size != valid:
                        raise ValueError(f"paired outer-replication counts differ from valid_replications for {sid}/{method}/{metric}/{level}")
                    delta = candidate - base_values
                    summary = _fixed_horizon_t_summary(delta, alpha=adjusted_alpha)
                    margin = normalized_margins.get(metric)
                    classification = "estimate_and_fixed_horizon_interval_only_no_margin_predeclared"
                    if summary["confidence_interval"] is not None and margin:
                        ci = summary["confidence_interval"]
                        sup_margin = margin.get("superiority")
                        ni_margin = margin.get("noninferiority")
                        if sup_margin is not None and ci["upper"] < -sup_margin:
                            classification = "superiority_supported_at_adjusted_alpha"
                        elif ni_margin is not None and ci["upper"] < ni_margin:
                            classification = "noninferiority_supported_at_adjusted_alpha_not_superiority"
                        elif ni_margin is not None and ci["lower"] > ni_margin:
                            classification = "inferiority_supported_at_adjusted_alpha"
                        else:
                            classification = "inconclusive_at_adjusted_alpha"
                    if not failure_free:
                        classification = "descriptive_only_due_to_outer_fit_failures"
                    elif not campaign_complete:
                        classification = "descriptive_only_campaign_incomplete"
                    comparison = {
                        "scenario_id": sid,
                        "metric": metric,
                        "confidence_level": int(level) if level is not None else None,
                        "candidate_method": method,
                        "baseline_method": baseline,
                        **summary,
                        "mean_inner_mcse_contribution_to_mean": None,
                        "family_comparison_count": endpoint_count,
                        "familywise_alpha": float(alpha),
                        "per_comparison_alpha": adjusted_alpha,
                        "multiplicity_adjustment": "Bonferroni" if cfg.get("multiplicity_adjustment", True) else "none",
                        "predeclared_margins": margin,
                        "interpretation": "negative candidate-minus-baseline score difference favours candidate; lower CRPS/interval width is better",
                        "classification": classification,
                        "outer_fit_failure_gate_met": failure_free,
                        "campaign_complete_gate_met": campaign_complete,
                        "inferential_gate_met": inferential_gate,
                        "completed_replications": completed,
                        "valid_replications": valid,
                        "failures": failures,
                        "sequential_stopping_authorized": False,
                    }
                    if metric == "crps":
                        candidate_inner = inner
                        base_inner_values = base_inner
                        if candidate_inner.size != candidate.size or base_inner_values.size != base.size:
                            raise ValueError(f"inner CRPS MCSE accounting differs for scenario {sid}")
                        combined_candidate = _inner_mcse_adjustment(candidate_inner, int(candidate.size))
                        combined_baseline = _inner_mcse_adjustment(base_inner_values, int(base.size))
                        if comparison["outer_mcse"] is not None:
                            inner_contribution = math.sqrt(
                                float(combined_candidate["inner_mcse_contribution_to_mean"] or 0.0) ** 2
                                + float(combined_baseline["inner_mcse_contribution_to_mean"] or 0.0) ** 2
                            )
                            comparison["candidate_inner_mcse_contribution_to_mean"] = combined_candidate["inner_mcse_contribution_to_mean"]
                            comparison["baseline_inner_mcse_contribution_to_mean"] = combined_baseline["inner_mcse_contribution_to_mean"]
                            comparison["inner_mcse_covariance_note"] = "reported separately; the methods share outer target draws, so the covariance of their inner Monte Carlo errors is not assumed to be zero"
                    comparisons.append(comparison)
                    key = f"{method}" if level is None else f"{method}|{level}"
                    scenario_metric_summaries[sid][metric]["paired_vs_baseline"][key] = comparison

    return {
        "schema": COMPARISON_SCHEMA,
        "application_version": VERSION,
        "method_version": METHOD_VERSION,
        "baseline_method": baseline,
        "comparisons": comparisons,
        "comparison_count": len(comparisons),
        "familywise_alpha": float(alpha),
        "per_comparison_alpha": adjusted_alpha,
        "multiplicity_adjustment": "Bonferroni" if cfg.get("multiplicity_adjustment", True) else "none",
        "metrics": metrics,
        "predeclared_margins": normalized_margins,
        "scenario_summaries": scenario_metric_summaries,
        "inference_scope": "fixed-horizon paired comparisons on shared outer synthetic datasets; inferential classifications require a complete campaign with no outer-fit failures; t intervals are approximate and assume independent outer replications with finite variance",
        "margin_governance": "margins are supplied with the comparison request; superiority/non-inferiority labels are meaningful only when the numerical margins were specified before examining comparative outcomes",
        "sequential_stopping_authorized": False,
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }



def merge_extended_shards(
    full_campaign_config: dict[str, Any],
    *,
    checkpoint_paths: list[str | Path],
    output_path: str | Path,
    shard_count: int,
) -> dict[str, Any]:
    """Merge V4.40-extended shard reports using their checkpoint resume contexts."""
    if len(checkpoint_paths) != shard_count or shard_count < 1:
        raise ValueError("checkpoint_paths must contain exactly one checkpoint per shard")
    report_paths: list[Path] = []
    precision_config: dict[str, Any] | None = None
    seen_indices: set[int] = set()
    for value in checkpoint_paths:
        cp_path = Path(value).expanduser().resolve()
        if not cp_path.is_file():
            raise ValueError(f"extended shard checkpoint not found: {cp_path}")
        cp = json.loads(cp_path.read_text(encoding="utf-8"))
        meta = cp.get("medusa_v440_resume_context")
        if not isinstance(meta, dict) or meta.get("schema") != "medusa.v440.extension-resume-context.v1":
            raise ValueError(f"checkpoint has no V4.40 extension metadata: {cp_path}")
        context = meta.get("campaign_context") or {}
        idx = context.get("shard_index")
        if not isinstance(idx, int) or idx in seen_indices or not 0 <= idx < shard_count:
            raise ValueError("extended shard set has duplicate or invalid shard indices")
        seen_indices.add(idx)
        pconfig = meta.get("precision_configuration")
        if not isinstance(pconfig, dict):
            raise ValueError("extended shard is missing precision settings")
        if precision_config is None:
            precision_config = pconfig
        elif pconfig != precision_config:
            raise ValueError("extended shards use different precision configurations")
        report_path = Path(meta["next_report_path"]).expanduser().resolve()
        if not report_path.is_file():
            raise ValueError(f"latest precision report for shard {idx} is missing: {report_path}")
        report = json.loads(report_path.read_text(encoding="utf-8"))
        if report.get("checkpoint_sha256") != _file_digest(cp_path):
            raise ValueError(f"latest report for shard {idx} does not match its checkpoint")
        report_paths.append(report_path)
    if seen_indices != set(range(shard_count)):
        raise ValueError("one or more extended shards are missing")
    return v439.merge_precision_shards(
        full_campaign_config, report_paths=report_paths, output_path=output_path,
        shard_count=shard_count, precision_config=precision_config,
    )

def resource_snapshot() -> dict[str, Any]:
    """Portable process resource snapshot; peak RSS is process-lifetime high-water mark."""
    snapshot: dict[str, Any] = {
        "platform": platform.platform(),
        "python_version": sys.version.split()[0],
        "logical_cpu_count": os.cpu_count(),
        "rss_current_mb": None,
        "rss_peak_process_lifetime_mb": None,
        "user_cpu_seconds": None,
        "system_cpu_seconds": None,
        "resource_source": None,
    }
    try:
        import psutil  # type: ignore
        proc = psutil.Process(os.getpid())
        snapshot["rss_current_mb"] = float(proc.memory_info().rss / (1024 ** 2))
        snapshot["resource_source"] = "psutil"
        try:
            snapshot["user_cpu_seconds"] = float(proc.cpu_times().user)
            snapshot["system_cpu_seconds"] = float(proc.cpu_times().system)
        except (AttributeError, OSError):
            pass
    except ImportError:
        pass
    try:
        import resource
        usage = resource.getrusage(resource.RUSAGE_SELF)
        peak = float(usage.ru_maxrss)
        # Linux reports KiB; macOS reports bytes.
        if sys.platform == "darwin":
            peak /= 1024 ** 2
        else:
            peak /= 1024
        snapshot["rss_peak_process_lifetime_mb"] = peak
        snapshot["user_cpu_seconds"] = float(usage.ru_utime)
        snapshot["system_cpu_seconds"] = float(usage.ru_stime)
        snapshot["resource_source"] = (snapshot["resource_source"] or "resource") + "+resource"
    except (ImportError, AttributeError, OSError):
        pass
    return snapshot


def append_resource_event(
    ledger_path: str | Path,
    *,
    shard_id: str,
    invocation_label: str,
    start_snapshot: dict[str, Any],
    end_snapshot: dict[str, Any],
    wall_seconds: float,
    report_path: str | Path | None = None,
) -> dict[str, Any]:
    path = Path(ledger_path).expanduser().resolve()
    if path.exists():
        ledger = json.loads(path.read_text(encoding="utf-8"))
        if ledger.get("schema") != RESOURCE_SCHEMA:
            raise ValueError("resource ledger schema mismatch")
        events = list(ledger.get("events", []))
        previous = events[-1]["event_sha256"] if events else ledger.get("root_sha256")
        for i, event in enumerate(events, start=1):
            body = {k: v for k, v in event.items() if k != "event_sha256"}
            if event.get("event_index") != i or event.get("previous_event_sha256") != (ledger.get("root_sha256") if i == 1 else events[i - 2].get("event_sha256")) or _json_digest(body) != event.get("event_sha256"):
                raise ValueError("resource ledger hash chain is invalid")
    else:
        events = []
        previous = _json_digest({"schema": RESOURCE_SCHEMA, "shard_id": shard_id})
        ledger = {"schema": RESOURCE_SCHEMA, "shard_id": shard_id, "root_sha256": previous,
                  "events": [], "single_writer_required": True}
    event = {
        "event_index": len(events) + 1,
        "previous_event_sha256": previous,
        "invocation_label": str(invocation_label),
        "started_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "wall_seconds": max(0.0, float(wall_seconds)),
        "start_resources": start_snapshot,
        "end_resources": end_snapshot,
        "report_path": str(Path(report_path).resolve()) if report_path else None,
        "report_sha256": _file_digest(Path(report_path).resolve()) if report_path and Path(report_path).is_file() else None,
        "throughput_note": "throughput and wall time describe this invocation only; peak RSS is process-lifetime high-water mark, not shard-exclusive memory",
    }
    event["event_sha256"] = _json_digest(event)
    events.append(event)
    ledger["events"] = events
    _atomic_json(path, ledger)
    return event


def resume_extended_campaign(
    checkpoint_path: str | Path,
    *,
    max_batches_this_invocation: int | None = None,
) -> dict[str, Any]:
    checkpoint_file = Path(checkpoint_path).expanduser().resolve()
    if not checkpoint_file.is_file():
        raise ValueError("checkpoint does not exist")
    checkpoint = json.loads(checkpoint_file.read_text(encoding="utf-8"))
    meta = checkpoint.get("medusa_v440_resume_context")
    if not isinstance(meta, dict) or meta.get("schema") != "medusa.v440.extension-resume-context.v1":
        raise ValueError("checkpoint has no valid V4.40 extension resume context")
    cfg = v437.validate_design_campaign_config(v439._raw_campaign_config(checkpoint.get("configuration", {})))
    if checkpoint.get("configuration_sha256") != _v437_config_digest(cfg):
        raise ValueError("extended checkpoint configuration digest mismatch")
    ledger_path = Path(meta["extension_ledger_path"])
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    verification = verify_extension_ledger(ledger)
    if verification["final_outer_replications"] != cfg["outer_replications"]:
        raise ValueError("extension ledger cap does not match checkpoint configuration")
    precision = meta.get("precision_configuration")
    if not isinstance(precision, dict):
        raise ValueError("extension resume context is missing precision settings")
    checkpoint_sha_before = _file_digest(checkpoint_file)
    report_path = Path(meta["next_report_path"])
    start_resources = resource_snapshot()
    start = time.perf_counter()
    result = v439.run_precision_campaign(
        v439._raw_campaign_config(cfg),
        checkpoint_path=checkpoint_file,
        report_path=report_path,
        precision_config=precision,
        familywise_endpoint_count=meta.get("familywise_endpoint_count"),
        campaign_context=meta.get("campaign_context"),
        max_batches_this_invocation=max_batches_this_invocation,
    )
    wall = time.perf_counter() - start
    end_resources = resource_snapshot()
    # The original campaign checkpoint is still the single source of truth;
    # refresh its extension metadata if the runner preserved it.
    current = json.loads(checkpoint_file.read_text(encoding="utf-8"))
    if current.get("configuration_sha256") != _v437_config_digest(cfg):
        raise ValueError("runner changed the extended campaign configuration unexpectedly")
    return {
        "report": result,
        "report_path": str(report_path),
        "resource_invocation": {
            "wall_seconds": wall,
            "start": start_resources,
            "end": end_resources,
            "checkpoint_sha256_before": checkpoint_sha_before,
            "checkpoint_sha256_after": _file_digest(checkpoint_file),
            "report_sha256": _file_digest(report_path),
        },
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }
