"""V4.39 Monte Carlo precision governance for synthetic predictive campaigns.

The precision gate is restricted to mean conditional coverage, whose outer-
replication values are in [0, 1]. It uses a two-sided empirical-Bernstein
bound at each n with alpha spending over all n and Bonferroni allocation over
all declared scenario/method/level endpoints. The union bound makes the
sequence simultaneously valid over all looks, assuming independent outer
replications within each declared scenario. CRPS and interval-width MCSEs are
reported descriptively only; they do not drive the sequential stop rule.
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

from medusa.domain import synthesis_predictive_design_v437 as v437
from medusa.domain import synthesis_predictive_sharding_v438 as v438
from medusa.domain.synthesis_predictive_validation_v436 import METHODS, METHOD_LABELS

VERSION = "4.40.0"
METHOD_VERSION = "1.1.0"
REPORT_SCHEMA = "medusa.v439.predictive-precision-report.v1"
MERGED_SCHEMA = "medusa.v439.merged-predictive-precision-reports.v1"


def _canonical_digest(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return sha256(raw).hexdigest()


def _raw_campaign_config(config: dict[str, Any]) -> dict[str, Any]:
    """Drop derived fields returned by the V4.37 validator before revalidation."""
    fields = (
        "study_counts", "sample_size_designs", "true_tau_squared_values", "random_effect_distributions",
        "true_mu", "population_variance", "outer_replications", "replications_per_batch",
        "pcd_predictive_draws", "classical_predictive_draws", "nagashima_bootstrap_draws",
        "nagashima_grid_size", "confidence_levels", "seed", "score_target_draws", "rank_pit_ensemble_size",
    )
    return {key: config[key] for key in fields if key in config}


def _file_digest(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    raw = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    with temp.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(raw)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)


def validate_precision_config(
    precision: dict[str, Any] | None,
    *,
    max_outer_replications: int,
) -> dict[str, Any]:
    """Validate precision stopping settings independently from DGP settings."""
    cfg = {} if precision is None else precision
    if not isinstance(cfg, dict):
        raise ValueError("precision settings must be an object")
    allowed = {
        "minimum_replications", "target_half_width", "familywise_alpha",
        "max_batches_per_invocation", "max_invocations_per_call",
    }
    normalized_metadata = {"stopping_metric", "stopping_bound", "assumption", "continuous_metrics_stop_rule"}
    extra = sorted(set(cfg) - allowed - normalized_metadata)
    if extra:
        raise ValueError(f"unsupported precision fields: {', '.join(extra)}")

    minimum = cfg.get("minimum_replications", 100)
    if isinstance(minimum, bool) or not isinstance(minimum, int) or not 10 <= minimum <= max_outer_replications:
        raise ValueError("minimum_replications must be an integer between 10 and max outer_replications")
    half_width = cfg.get("target_half_width", 0.05)
    if isinstance(half_width, bool) or not isinstance(half_width, (int, float)) or not math.isfinite(float(half_width)) or not 0.001 <= float(half_width) <= 0.25:
        raise ValueError("target_half_width must be finite and between 0.001 and 0.25")
    alpha = cfg.get("familywise_alpha", 0.05)
    if isinstance(alpha, bool) or not isinstance(alpha, (int, float)) or not math.isfinite(float(alpha)) or not 0.001 <= float(alpha) <= 0.2:
        raise ValueError("familywise_alpha must be finite and between 0.001 and 0.2")
    batches = cfg.get("max_batches_per_invocation", 1)
    if isinstance(batches, bool) or not isinstance(batches, int) or not 1 <= batches <= 10_000:
        raise ValueError("max_batches_per_invocation must be an integer between 1 and 10,000")
    invocations = cfg.get("max_invocations_per_call", 1)
    if isinstance(invocations, bool) or not isinstance(invocations, int) or not 1 <= invocations <= 10_000:
        raise ValueError("max_invocations_per_call must be an integer between 1 and 10,000")
    return {
        "minimum_replications": minimum,
        "target_half_width": float(half_width),
        "familywise_alpha": float(alpha),
        "max_batches_per_invocation": batches,
        "max_invocations_per_call": invocations,
        "stopping_metric": "mean_conditional_coverage_by_scenario_method_confidence_level",
        "stopping_bound": "two-sided empirical-Bernstein fixed-look bounds with alpha spending over every n and Bonferroni over all endpoints",
        "assumption": "independent outer replications within each fixed scenario; each conditional coverage value is bounded in [0,1]",
        "continuous_metrics_stop_rule": False,
    }


def _empirical_bernstein_time_uniform_interval(
    values: list[float] | np.ndarray,
    *,
    familywise_alpha: float,
    endpoint_count: int,
) -> dict[str, Any]:
    """Two-sided bounded-mean interval with alpha spent over all n >= 2.

    At each n, empirical Bernstein gives a fixed-time bound. We allocate
    alpha/(endpoint_count) * 6/(pi^2*n^2) to both tails jointly by splitting
    the per-look budget in half. Summing over n, tails and endpoints is <=
    familywise_alpha. This deliberately conservative union-bound construction
    avoids invalid ordinary repeated peeking.
    """
    arr = np.asarray(values, dtype=float)
    if arr.ndim != 1 or not np.all(np.isfinite(arr)):
        raise ValueError("coverage observations must be a finite one-dimensional array")
    if arr.size and (np.any(arr < 0.0) or np.any(arr > 1.0)):
        raise ValueError("conditional coverage observations must lie in [0, 1]")
    n = int(arr.size)
    if n == 0:
        return {"n": 0, "mean": None, "sample_variance": None, "mcse": None,
                "lower": 0.0, "upper": 1.0, "half_width": 0.5,
                "look_alpha_joint": None, "log_term": None}
    mean = float(np.mean(arr))
    if n == 1:
        return {"n": 1, "mean": mean, "sample_variance": None, "mcse": None,
                "lower": 0.0, "upper": 1.0, "half_width": max(mean, 1.0 - mean),
                "look_alpha_joint": None, "log_term": None}
    sample_variance = float(np.var(arr, ddof=1))
    mcse = math.sqrt(max(0.0, sample_variance) / n)
    alpha_n_joint = familywise_alpha / endpoint_count * 6.0 / (math.pi ** 2 * n ** 2)
    alpha_tail = alpha_n_joint / 2.0
    log_term = math.log(2.0 / alpha_tail)
    radius = math.sqrt(2.0 * sample_variance * log_term / n) + 7.0 * log_term / (3.0 * (n - 1))
    lower = max(0.0, mean - radius)
    upper = min(1.0, mean + radius)
    half = max(mean - lower, upper - mean)
    return {
        "n": n,
        "mean": mean,
        "sample_variance": sample_variance,
        "mcse": mcse,
        "lower": float(lower),
        "upper": float(upper),
        "half_width": float(half),
        "uncapped_empirical_bernstein_radius": float(radius),
        "look_alpha_joint": float(alpha_n_joint),
        "log_term": float(log_term),
        "bound": "Maurer-Pontil empirical Bernstein, two-sided; union-bound alpha spending over n and endpoints",
    }


def _normal_approx_required_n(target_half_width: float, alpha: float, p: float = 0.5, multiplicity: int = 1) -> int:
    """Fixed-look normal-approximation planning only (not the stopping rule)."""
    if not 0.0 < p < 1.0 or multiplicity < 1:
        raise ValueError("p must be in (0,1) and multiplicity must be >= 1")
    from scipy.stats import norm
    z = float(norm.ppf(1.0 - alpha / (2.0 * multiplicity)))
    return int(math.ceil((z * z * p * (1.0 - p)) / (target_half_width ** 2)))


def _empirical_bernstein_worst_case_required_n(
    target_half_width: float, alpha: float, endpoint_count: int
) -> int:
    """Find n satisfying the union-bound EB width using worst-case variance 1/4."""
    def radius(n: int) -> float:
        alpha_n_joint = alpha / endpoint_count * 6.0 / (math.pi ** 2 * n ** 2)
        alpha_tail = alpha_n_joint / 2.0
        log_term = math.log(2.0 / alpha_tail)
        return math.sqrt(0.5 * log_term / n) + 7.0 * log_term / (3.0 * (n - 1))
    lo, hi = 2, 2
    while radius(hi) > target_half_width and hi < 100_000_000:
        hi *= 2
    if hi >= 100_000_000 and radius(hi) > target_half_width:
        raise ValueError("requested precision requires more than 100,000,000 replications per endpoint")
    while lo < hi:
        mid = (lo + hi) // 2
        if radius(mid) <= target_half_width:
            hi = mid
        else:
            lo = mid + 1
    return lo


def build_precision_plan(
    campaign_config: dict[str, Any] | None,
    precision_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    cfg = v437.validate_design_campaign_config(campaign_config)
    pcfg = validate_precision_config(precision_config, max_outer_replications=cfg["outer_replications"])
    endpoint_count = cfg["scenario_count"] * len(METHODS) * len(cfg["confidence_levels"])
    target = pcfg["target_half_width"]
    alpha = pcfg["familywise_alpha"]
    worst_n = _empirical_bernstein_worst_case_required_n(target, alpha, endpoint_count)
    normal_n = _normal_approx_required_n(target, alpha, multiplicity=endpoint_count)
    return {
        "schema": "medusa.v439.monte-carlo-precision-plan.v1",
        "application_version": VERSION,
        "configuration_sha256": _canonical_digest(cfg),
        "precision_configuration": pcfg,
        "scenario_count": cfg["scenario_count"],
        "methods": list(METHODS),
        "confidence_levels": cfg["confidence_levels"],
        "monitored_endpoint_count": endpoint_count,
        "max_outer_replications_per_scenario": cfg["outer_replications"],
        "minimum_required_by_precision_setting": pcfg["minimum_replications"],
        "worst_case_empirical_bernstein_planning_replications_per_endpoint": worst_n,
        "fixed_look_normal_approx_planning_replications_per_endpoint": normal_n,
        "planned_total_outer_datasets_at_worst_case_eb_bound": worst_n * cfg["scenario_count"],
        "max_total_outer_datasets": cfg["outer_replications"] * cfg["scenario_count"],
        "estimated_draw_units_per_dataset": cfg["estimated_draw_units_per_dataset"],
        "estimated_draw_units_per_batch": cfg["estimated_draw_units_per_batch"],
        "estimated_total_draw_units_at_worst_case_precision": worst_n * cfg["scenario_count"] * cfg["estimated_draw_units_per_dataset"],
        "estimated_total_draw_units_at_configured_cap": cfg["estimated_draw_units_total"],
        "precision_feasible_with_configured_cap": worst_n <= cfg["outer_replications"],
        "planning_note": "Worst-case EB count is conservative and uses a time-uniform alpha-spending bound; normal approximation is fixed-look planning only and must not be used as the sequential stopping guarantee.",
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }


def _metric_mean_summary(values: list[float], *, inner_mcse: list[float] | None = None) -> dict[str, Any]:
    arr = np.asarray(values, dtype=float)
    if arr.size == 0:
        return {"n": 0, "mean": None, "sample_sd": None, "outer_mcse": None}
    sd = float(np.std(arr, ddof=1)) if arr.size > 1 else None
    output = {
        "n": int(arr.size),
        "mean": float(np.mean(arr)),
        "sample_sd": sd,
        "outer_mcse": float(sd / math.sqrt(arr.size)) if sd is not None else None,
        "uncertainty_note": "conventional outer-replication MCSE; descriptive fixed-look quantity, not used by the sequential stopping rule",
    }
    if inner_mcse:
        finite = np.asarray(inner_mcse, dtype=float)
        finite = finite[np.isfinite(finite)]
        output["mean_inner_monte_carlo_error"] = float(np.mean(finite)) if finite.size else None
        output["inner_mcse_n"] = int(finite.size)
    return output


def assess_checkpoint_precision(
    checkpoint: dict[str, Any],
    precision_config: dict[str, Any] | None = None,
    *,
    familywise_endpoint_count: int | None = None,
) -> dict[str, Any]:
    cfg = v437.validate_design_campaign_config(_raw_campaign_config(checkpoint.get("configuration", {})))
    pcfg = validate_precision_config(precision_config, max_outer_replications=cfg["outer_replications"])
    states = checkpoint.get("scenario_states")
    if not isinstance(states, dict) or not states:
        raise ValueError("checkpoint contains no scenario_states")
    endpoint_count = familywise_endpoint_count or (len(states) * len(METHODS) * len(cfg["confidence_levels"]))
    if isinstance(endpoint_count, bool) or not isinstance(endpoint_count, int) or endpoint_count < len(states) * len(METHODS) * len(cfg["confidence_levels"]):
        raise ValueError("familywise_endpoint_count cannot be smaller than the monitored endpoint count")
    endpoints: list[dict[str, Any]] = []
    descriptive: dict[str, Any] = {}
    all_met = True
    for scenario_id, state in states.items():
        scenario_report = {"conditional_coverage": {}, "interval_width": {}, "crps": {}, "paired_crps_vs_pcd_full": {}}
        scenario_failures = int(state.get("failures", 0))
        scenario_completed = int(state.get("completed_replications", 0))
        scenario_valid = int(state.get("valid_replications", 0))
        failure_gate_met = scenario_failures == 0 and scenario_valid == scenario_completed
        for method in METHODS:
            scenario_report["conditional_coverage"][method] = {}
            scenario_report["interval_width"][method] = {}
            for level in cfg["confidence_levels"]:
                key = str(level)
                coverage_values = state.get("conditional_coverages", {}).get(method, {}).get(key, [])
                interval = _empirical_bernstein_time_uniform_interval(
                    coverage_values,
                    familywise_alpha=pcfg["familywise_alpha"], endpoint_count=endpoint_count,
                )
                met_min = interval["n"] >= pcfg["minimum_replications"]
                met_width = interval["half_width"] <= pcfg["target_half_width"]
                coverage_accounting_gate_met = interval["n"] == scenario_valid
                met = bool(met_min and met_width and failure_gate_met and coverage_accounting_gate_met)
                endpoint = {
                    "scenario_id": scenario_id,
                    "method": method,
                    "confidence_level": int(level),
                    **interval,
                    "minimum_replications_met": bool(met_min),
                    "target_half_width_met": bool(met_width),
                    "scenario_failure_gate_met": bool(failure_gate_met),
                    "coverage_accounting_gate_met": bool(coverage_accounting_gate_met),
                    "scenario_completed_replications": scenario_completed,
                    "scenario_valid_replications": scenario_valid,
                    "scenario_failures": scenario_failures,
                    "precision_met": met,
                    "target_half_width": pcfg["target_half_width"],
                }
                endpoints.append(endpoint)
                all_met = all_met and met
                scenario_report["conditional_coverage"][method][key] = endpoint
                widths = state.get("interval_widths", {}).get(method, {}).get(key, [])
                scenario_report["interval_width"][method][key] = _metric_mean_summary(widths)
            scenario_report["crps"][method] = _metric_mean_summary(
                state.get("crps_scores", {}).get(method, []),
                inner_mcse=state.get("crps_target_mcse", {}).get(method, []),
            )
        reference = np.asarray(state.get("crps_scores", {}).get("pcd_full", []), dtype=float)
        for method in METHODS:
            values = np.asarray(state.get("crps_scores", {}).get(method, []), dtype=float)
            if values.size and reference.size == values.size:
                paired = values - reference
                scenario_report["paired_crps_vs_pcd_full"][method] = {
                    "n": int(paired.size),
                    "mean_difference": float(np.mean(paired)),
                    "sample_sd": float(np.std(paired, ddof=1)) if paired.size > 1 else None,
                    "outer_mcse": float(np.std(paired, ddof=1) / math.sqrt(paired.size)) if paired.size > 1 else None,
                    "reference_method": "pcd_full",
                    "interpretation": "paired descriptive difference; positive means worse CRPS than PCD-full; no multiplicity-adjusted inferential claim",
                }
        descriptive[scenario_id] = scenario_report
    return {
        "schema": "medusa.v439.precision-assessment.v1",
        "status": "precision_reached" if all_met else "precision_not_yet_reached",
        "precision_reached": bool(all_met),
        "precision_configuration": pcfg,
        "familywise_endpoint_count": endpoint_count,
        "actual_endpoint_count": len(endpoints),
        "endpoints_met": int(sum(bool(x["precision_met"]) for x in endpoints)),
        "endpoints_not_met": int(sum(not bool(x["precision_met"]) for x in endpoints)),
        "endpoints": endpoints,
        "descriptive_metrics_by_scenario": descriptive,
        "interpretation": "Precision gate applies only to mean conditional coverage in [0,1]. CRPS, interval width and paired CRPS differences have descriptive outer MCSEs only and do not determine stopping. Any scenario fit failure or inconsistency between completed, valid and failed outer replications blocks precision promotion for that scenario.",
        "statistical_guarantee": "Assuming independent outer replications within each scenario, the two-sided empirical-Bernstein bounds are valid at each n; allocating alpha proportional to 1/n^2, across both tails and all declared endpoints gives a simultaneous familywise guarantee over every look and endpoint. This is conservative and does not validate the predictive methods themselves.",
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }


def _completed_total(checkpoint: dict[str, Any]) -> int:
    return sum(int(x.get("completed_replications", 0)) for x in checkpoint.get("scenario_states", {}).values())


def run_precision_campaign(
    campaign_config: dict[str, Any] | None,
    *,
    checkpoint_path: str | Path,
    report_path: str | Path,
    precision_config: dict[str, Any] | None = None,
    familywise_endpoint_count: int | None = None,
    campaign_context: dict[str, Any] | None = None,
    max_batches_this_invocation: int | None = None,
) -> dict[str, Any]:
    """Run one or more fixed-size batches and stop only when coverage precision is met.

    The underlying V4.37/V4.38 checkpoint format is retained, so existing shard
    state remains resumable. A report is rewritten atomically after every batch.
    """
    cfg = v437.validate_design_campaign_config(campaign_config)
    pcfg = validate_precision_config(precision_config, max_outer_replications=cfg["outer_replications"])
    invocation_cap = max_batches_this_invocation or pcfg["max_batches_per_invocation"] * pcfg["max_invocations_per_call"]
    if isinstance(invocation_cap, bool) or not isinstance(invocation_cap, int) or not 1 <= invocation_cap <= 100_000:
        raise ValueError("max_batches_this_invocation must be an integer between 1 and 100,000")
    if cfg["estimated_draw_units_per_batch"] * invocation_cap > 10_000_000:
        raise ValueError("estimated work for this invocation exceeds 10,000,000 draw-units; reduce max_batches or per-method draw budgets")
    checkpoint = Path(checkpoint_path).expanduser().resolve()
    report_file = Path(report_path).expanduser().resolve()
    config_digest = _canonical_digest(cfg)
    precision_digest = _canonical_digest(pcfg)
    if report_file.exists():
        previous = json.loads(report_file.read_text(encoding="utf-8"))
        if previous.get("configuration_sha256") != config_digest:
            raise ValueError("precision report configuration differs; use a new report path")
        if previous.get("precision_configuration_sha256") != precision_digest:
            raise ValueError("precision settings differ; use a new report path")
        if previous.get("familywise_endpoint_count") != familywise_endpoint_count:
            raise ValueError("familywise endpoint count differs; use a new report path")
        if previous.get("campaign_context") != campaign_context:
            raise ValueError("campaign context differs; use a new report path")
        if checkpoint.exists() and previous.get("checkpoint_sha256") != _file_digest(checkpoint):
            raise ValueError("underlying checkpoint changed since the last precision report")
        history = list(previous.get("performance", {}).get("batch_history", []))
        invocations_total = int(previous.get("performance", {}).get("invocations_total", 0))
    else:
        history = []
        invocations_total = 0
    batches_run = 0
    if not checkpoint.exists():
        batch_start = time.perf_counter()
        current = v437.run_design_variable_campaign(_raw_campaign_config(cfg), checkpoint, max_batches=1)
        elapsed = max(0.0, time.perf_counter() - batch_start)
        current["application_version"] = VERSION
        _atomic_write_json(checkpoint, current)
        delta = _completed_total(current)
        batches_run = 1
        history.append({
            "batch_number": len(history) + 1,
            "wall_seconds": elapsed,
            "completed_outer_datasets_delta": delta,
            "datasets_per_second": float(delta / elapsed) if elapsed > 0 else None,
            "checkpoint_flushes_total": int(current.get("checkpoint_flushes_total", 0)),
            "campaign_status": current.get("status"),
        })
    else:
        current = json.loads(checkpoint.read_text(encoding="utf-8"))
    if current.get("configuration_sha256") != _canonical_digest(cfg):
        raise ValueError("underlying campaign checkpoint does not match V4.40 configuration")
    if current.get("application_version") != VERSION:
        current["application_version"] = VERSION
        _atomic_write_json(checkpoint, current)

    assessment = assess_checkpoint_precision(
        current, pcfg, familywise_endpoint_count=familywise_endpoint_count,
    )
    while not assessment["precision_reached"] and batches_run < invocation_cap:
        completed_before = _completed_total(current)
        batch_start = time.perf_counter()
        current = v437.run_design_variable_campaign(_raw_campaign_config(cfg), checkpoint, max_batches=1)
        elapsed = max(0.0, time.perf_counter() - batch_start)
        current["application_version"] = VERSION
        _atomic_write_json(checkpoint, current)
        completed_after = _completed_total(current)
        delta = max(0, completed_after - completed_before)
        batches_run += 1
        history.append({
            "batch_number": len(history) + 1,
            "wall_seconds": elapsed,
            "completed_outer_datasets_delta": delta,
            "datasets_per_second": float(delta / elapsed) if elapsed > 0 else None,
            "checkpoint_flushes_total": int(current.get("checkpoint_flushes_total", 0)),
            "campaign_status": current.get("status"),
        })
        assessment = assess_checkpoint_precision(
            current, pcfg, familywise_endpoint_count=familywise_endpoint_count,
        )
        if delta == 0:
            break
    invocations_total += 1
    completed = _completed_total(current)
    maximum = len(current["scenario_states"]) * cfg["outer_replications"]
    if assessment["precision_reached"]:
        status = "precision_reached"
    elif completed >= maximum:
        status = "maximum_replications_reached_without_precision"
    else:
        status = "in_progress_budget_exhausted_for_invocation"
    total_wall = sum(float(x["wall_seconds"]) for x in history)
    datasets = sum(int(x["completed_outer_datasets_delta"]) for x in history)
    report = {
        "schema": REPORT_SCHEMA,
        "application_version": VERSION,
        "method_version": METHOD_VERSION,
        "status": status,
        "configuration": cfg,
        "configuration_sha256": config_digest,
        "precision_configuration": pcfg,
        "precision_configuration_sha256": precision_digest,
        "familywise_endpoint_count": familywise_endpoint_count,
        "campaign_context": campaign_context,
        "checkpoint_file": checkpoint.name,
        "checkpoint_path": str(checkpoint),
        "checkpoint_sha256": _file_digest(checkpoint),
        "underlying_campaign_status": current.get("status"),
        "completed_outer_datasets": completed,
        "maximum_outer_datasets": maximum,
        "precision_assessment": assessment,
        "performance": {
            "invocations_total": invocations_total,
            "batches_run_this_invocation": batches_run,
            "batch_history": history,
            "total_recorded_wall_seconds": total_wall,
            "datasets_in_recorded_batches": datasets,
            "aggregate_datasets_per_second": float(datasets / total_wall) if total_wall > 0 else None,
            "python_version": sys.version.split()[0],
            "platform": platform.platform(),
            "logical_cpu_count": os.cpu_count(),
            "peak_rss_mb": None,
            "resource_note": "peak RSS is not collected in this portable release; wall time and throughput are recorded per batch",
        },
        "reproducibility": {
            "scenario_seeds": "inherited from V4.37 deterministic scenario/replication seed derivation",
            "outer_replication_order": "scenario and replication indices are deterministic; one writer per checkpoint required",
            "checkpoint_flush": "inherited V4.37 atomic JSON checkpoint after each scenario batch",
        },
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }
    _atomic_write_json(report_file, report)
    return report


def run_precision_shard(
    full_campaign_config: dict[str, Any] | None,
    *,
    shard_index: int,
    shard_count: int,
    output_dir: str | Path,
    precision_config: dict[str, Any] | None = None,
    max_batches_this_invocation: int | None = None,
) -> dict[str, Any]:
    full_cfg = v437.validate_design_campaign_config(full_campaign_config)
    shard_cfgs = v438.build_shard_configs(full_campaign_config, shard_count)
    if isinstance(shard_index, bool) or not isinstance(shard_index, int) or not 0 <= shard_index < shard_count:
        raise ValueError("shard_index must be in [0, shard_count)")
    pcfg = validate_precision_config(precision_config, max_outer_replications=full_cfg["outer_replications"])
    outdir = Path(output_dir).expanduser().resolve()
    outdir.mkdir(parents=True, exist_ok=True)
    expected_global_endpoints = full_cfg["scenario_count"] * len(METHODS) * len(full_cfg["confidence_levels"])
    context = {
        "full_configuration_sha256": _canonical_digest(full_cfg),
        "shard_index": shard_index,
        "shard_count": shard_count,
        "study_counts": shard_cfgs[shard_index]["study_counts"],
        "precision_scope": "global endpoint multiplicity across all shards",
    }
    return run_precision_campaign(
        shard_cfgs[shard_index],
        checkpoint_path=outdir / f"precision_shard_{shard_index:02d}.checkpoint.json",
        report_path=outdir / f"precision_shard_{shard_index:02d}.report.json",
        precision_config=pcfg,
        familywise_endpoint_count=expected_global_endpoints,
        campaign_context=context,
        max_batches_this_invocation=max_batches_this_invocation,
    )


def merge_precision_shards(
    full_campaign_config: dict[str, Any] | None,
    *,
    report_paths: list[str | Path],
    output_path: str | Path,
    shard_count: int,
    precision_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    full_cfg = v437.validate_design_campaign_config(full_campaign_config)
    pcfg = validate_precision_config(precision_config, max_outer_replications=full_cfg["outer_replications"])
    expected_config_digest = _canonical_digest(full_cfg)
    expected_precision_digest = _canonical_digest(pcfg)
    if len(report_paths) != shard_count or not report_paths:
        raise ValueError("report_paths must contain exactly one report per shard")
    expected_global_endpoints = full_cfg["scenario_count"] * len(METHODS) * len(full_cfg["confidence_levels"])
    shard_cfgs = v438.build_shard_configs(full_campaign_config, shard_count)
    seen: set[int] = set()
    endpoint_rows: list[dict[str, Any]] = []
    report_summaries = []
    for value in report_paths:
        path = Path(value).expanduser().resolve()
        report = json.loads(path.read_text(encoding="utf-8"))
        context = report.get("campaign_context") or {}
        index = context.get("shard_index")
        if context.get("full_configuration_sha256") != expected_config_digest:
            raise ValueError("shard report full configuration mismatch")
        if index not in range(shard_count) or index in seen:
            raise ValueError("duplicate or invalid shard index")
        if context.get("shard_count") != shard_count:
            raise ValueError("inconsistent shard count")
        if context.get("study_counts") != shard_cfgs[index]["study_counts"]:
            raise ValueError("shard K assignment mismatch")
        if report.get("configuration_sha256") != _canonical_digest(v437.validate_design_campaign_config(shard_cfgs[index])):
            raise ValueError("shard campaign configuration mismatch")
        if report.get("precision_configuration_sha256") != expected_precision_digest:
            raise ValueError("shard precision configuration mismatch")
        if report.get("familywise_endpoint_count") != expected_global_endpoints:
            raise ValueError("shard global endpoint multiplicity mismatch")
        checkpoint = Path(report.get("checkpoint_path", "")).expanduser().resolve()
        if not checkpoint.is_file() or _file_digest(checkpoint) != report.get("checkpoint_sha256"):
            raise ValueError("shard checkpoint missing or hash mismatch")
        endpoints = report.get("precision_assessment", {}).get("endpoints", [])
        expected_scenarios = {
            x["scenario_id"] for x in v437._scenario_definitions(v437.validate_design_campaign_config(shard_cfgs[index]))
        }
        actual_scenarios = {x.get("scenario_id") for x in endpoints}
        if actual_scenarios != expected_scenarios:
            raise ValueError("shard endpoint scenario coverage is incomplete")
        endpoint_rows.extend(endpoints)
        seen.add(index)
        report_summaries.append({
            "shard_index": index,
            "study_counts": context["study_counts"],
            "status": report.get("status"),
            "completed_outer_datasets": report.get("completed_outer_datasets"),
            "maximum_outer_datasets": report.get("maximum_outer_datasets"),
            "report_sha256": _file_digest(path),
            "checkpoint_sha256": report.get("checkpoint_sha256"),
            "performance": report.get("performance", {}),
        })
    if seen != set(range(shard_count)):
        raise ValueError("one or more shard reports are missing")
    if len(endpoint_rows) != expected_global_endpoints:
        raise ValueError("merged endpoint count does not match the global plan")
    all_met = bool(endpoint_rows) and all(bool(x.get("precision_met")) for x in endpoint_rows)
    reports_terminal = all(x["status"] in {"precision_reached", "maximum_replications_reached_without_precision"} for x in report_summaries)
    if all_met:
        status = "precision_reached"
    elif reports_terminal:
        status = "maximum_replications_reached_without_precision"
    else:
        status = "in_progress"
    merged = {
        "schema": MERGED_SCHEMA,
        "application_version": VERSION,
        "status": status,
        "configuration_sha256": expected_config_digest,
        "precision_configuration": pcfg,
        "precision_configuration_sha256": expected_precision_digest,
        "familywise_endpoint_count": expected_global_endpoints,
        "shard_count": shard_count,
        "shards": sorted(report_summaries, key=lambda x: x["shard_index"]),
        "endpoint_count": len(endpoint_rows),
        "endpoints_met": int(sum(bool(x.get("precision_met")) for x in endpoint_rows)),
        "endpoints_not_met": int(sum(not bool(x.get("precision_met")) for x in endpoint_rows)),
        "endpoints": endpoint_rows,
        "interpretation": "merged precision-governed synthetic campaign; original shard checkpoints and individual reports remain the resumable sources of truth",
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }
    _atomic_write_json(Path(output_path).expanduser().resolve(), merged)
    return merged
