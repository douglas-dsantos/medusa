"""MEDUSA V4.43 endpoint-governed Catoni confidence sequences.

Extends V4.42 with endpoint-specific, predeclared predictable conditional
central-moment bounds, sensitivity grids, and independent-but-not-identically-
distributed (i.n.i.d.) streams with a common mean. A deterministic lambda
schedule is selected using the maximum predeclared bound; the supermartingale
penalty uses the bound applicable at each time point.

Synthetic-only. The theorem is conditional on every supplied bound being valid
for every observation given the past. Sensitivity values are separate assumed
protocols; MEDUSA never chooses the most favourable bound after seeing outcomes.
"""
from __future__ import annotations

from hashlib import sha256
import json
import math
from pathlib import Path
from typing import Any, Iterable

import numpy as np
from scipy import stats

from medusa.domain import synthesis_predictive_seqheavy_v442 as v442
from medusa.domain import synthesis_predictive_validation_v436 as v436
from medusa.domain import synthesis_predictive_design_v437 as v437
from medusa.domain import synthesis_predictive_precision_v439 as v439

VERSION = "4.43.0"
METHOD_VERSION = "1.0.0"
SCHEMA = "medusa.v443.endpoint-governed-predictable-catoni.v1"
MAX_STREAM_LENGTH = v442.MAX_STREAM_LENGTH


def endpoint_id(scenario_id: str, metric: str, level: int | None, candidate: str) -> str:
    """Stable protocol key for an endpoint."""
    return f"{scenario_id}::{metric}::{level if level is not None else 'na'}::{candidate}"


def _validate_bound_path(values: Any, n: int) -> np.ndarray:
    arr = np.asarray(values, dtype=float)
    if arr.ndim == 0:
        arr = np.full(n, float(arr), dtype=float)
    if arr.ndim != 1 or arr.size != n:
        raise ValueError("moment_upper_bounds must be a positive scalar or a length-n vector")
    if not np.all(np.isfinite(arr)) or np.any(arr <= 0):
        raise ValueError("every conditional moment upper bound must be finite and positive")
    return arr



def _p_catoni_reference_lambda_schedule(n: int, alpha: float, p: float, maximum_bound: float) -> np.ndarray:
    """Published default tuning used by Wang-Ramdas' reference implementation."""
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        raise ValueError("n must be a positive integer")
    alpha = v442._validate_alpha(alpha)
    p = float(p)
    maximum_bound = float(maximum_bound)
    if not 1.0 < p < 2.0 or not math.isfinite(maximum_bound) or maximum_bound <= 0:
        raise ValueError("p must be in (1,2) and maximum_bound must be finite and positive")
    t_index = np.arange(1, n + 1, dtype=float)
    raw = 0.5 * np.power((2.0 * p * math.log(2.0 / alpha)) / (t_index * maximum_bound), 1.0 / p)
    return np.minimum(1.0, raw)


def catoni_mean_confidence_sequence_predictable_bounds(
    observations: Any,
    *,
    alpha: float = 0.05,
    moment_order: float = 2.0,
    moment_upper_bounds: Any,
    bound_source: str,
    predeclared: bool,
    evaluation_times: Iterable[int] | None = None,
    reference_mean: float | None = None,
) -> dict[str, Any]:
    """Catoni/p-Catoni CS with a predictable bound v_t that may vary over t.

    Assumption for a fixed, constant target mean mu:
      E[|X_t-mu|^p | F_{t-1}] <= v_t,
    where each v_t is finite and declared before observing X_t. Independent
    non-identically distributed observations are covered when their means are
    equal and their individual central moments satisfy the supplied bounds.
    Mean drift is not covered.
    """
    x = v442._finite_1d(observations)
    alpha = v442._validate_alpha(alpha)
    p = float(moment_order)
    if not math.isfinite(p) or not 1.0 < p <= 2.0:
        raise ValueError("moment_order must be in (1, 2]")
    if not isinstance(predeclared, bool) or not predeclared:
        raise ValueError("predeclared=True is required for every conditional moment bound")
    source = str(bound_source).strip()
    if len(source) < 8:
        raise ValueError("bound_source must document an a priori analytic or external justification")
    bounds = _validate_bound_path(moment_upper_bounds, x.size)
    if reference_mean is not None and not math.isfinite(float(reference_mean)):
        raise ValueError("reference_mean must be finite when supplied")

    if evaluation_times is None:
        times = list(range(1, x.size + 1))
    else:
        raw = list(evaluation_times)
        if any(isinstance(t, bool) or not isinstance(t, (int, np.integer)) for t in raw):
            raise ValueError("evaluation_times must contain integer prefixes")
        times = [int(t) for t in raw]
        if not times or times != sorted(set(times)) or any(t < 1 or t > x.size for t in times):
            raise ValueError("evaluation_times must be a nonempty sorted unique set of valid prefixes")

    # The maximum protocol bound is fixed before the stream is observed. For
    # 1 < p < 2, match the published RCS_Generator default tuning
    # lambda_t=min(1, 0.5*(2*p*log(2/alpha)/(t*v_max))^(1/p)); V4.42 omitted
    # the cap at one. Any positive predictable schedule preserves validity,
    # but the cap improves equation-level agreement with the reference.
    if p < 2.0:
        lambda_all = _p_catoni_reference_lambda_schedule(x.size, alpha, p, float(np.max(bounds)))
    else:
        lambda_all = v442._lambda_schedule(x.size, alpha, p, float(np.max(bounds)))
    if p == 2.0:
        penalty = 0.5 * np.cumsum(bounds * lambda_all**2) + math.log(2.0 / alpha)
    else:
        penalty = (1.0 / p) * np.cumsum(bounds * lambda_all**p) + math.log(2.0 / alpha)

    points: list[dict[str, Any]] = []
    for t in times:
        lower, upper = v442._invert_catoni_prefix(x[:t], lambda_all[:t], float(penalty[t - 1]), p)
        points.append({
            "t": t,
            "sample_mean_descriptive_only": float(np.mean(x[:t])),
            "lower": lower,
            "upper": upper,
            "width": float(upper - lower),
            "lambda_last": float(lambda_all[t - 1]),
            "cumulative_moment_penalty": float(penalty[t - 1]),
            "max_bound_seen_by_time": float(np.max(bounds[:t])),
            "contains_reference_mean_for_validation_only": (
                bool(lower <= float(reference_mean) <= upper) if reference_mean is not None else None
            ),
        })

    digest = sha256(np.asarray(bounds, dtype="<f8").tobytes()).hexdigest()
    return {
        "schema": SCHEMA,
        "application_version": VERSION,
        "method_version": METHOD_VERSION,
        "method": "Catoni" if p == 2.0 else "p-Catoni",
        "moment_order": p,
        "moment_upper_bounds_summary": {
            "minimum": float(np.min(bounds)),
            "maximum": float(np.max(bounds)),
            "constant_over_time": bool(np.all(bounds == bounds[0])),
            "sha256_little_endian_float64": digest,
            "source": source,
            "predeclared": True,
        },
        "moment_bound_scope": "for every t, E[|X_t-mu|^p | F_{t-1}] <= v_t; common constant mean mu",
        "alpha": alpha,
        "time_uniform_confidence_level": 1.0 - alpha,
        "n_observations": int(x.size),
        "evaluation_times": times,
        "evaluated_all_prefixes": times == list(range(1, x.size + 1)),
        "points": points,
        "assumptions": [
            "the target mean is constant over time; distributional shape and scale may vary",
            "the conditional central p-th moment bound v_t applies at every time t given the past",
            "every v_t is finite, predictable and declared before observing X_t",
            "the lambda schedule is deterministic and uses only the predeclared maximum bound",
            "the target is the mean, not the median or trimmed mean",
        ],
        "guarantee_scope": "time-uniform nonasymptotic confidence sequence under the stated conditional moment-bound and common-mean assumptions",
        "limitations": "invalid or post-selected bounds invalidate the guarantee; a changing mean is not covered; this is not a predictive calibration or clinical validity claim",
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }


def _extract_paired_endpoints(checkpoint: dict[str, Any], config: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    allowed = {
        "baseline_method", "candidate_methods", "metrics", "confidence_levels", "alpha",
        "moment_specs", "predeclared", "evaluation_times", "superiority_margin",
    }
    if not isinstance(config, dict) or set(config) - allowed:
        raise ValueError("config contains unsupported fields")
    baseline = config.get("baseline_method", "pcd_full")
    if baseline not in v436.METHODS:
        raise ValueError("baseline_method is not registered")
    candidates = config.get("candidate_methods", [m for m in v436.METHODS if m != baseline])
    if not isinstance(candidates, list) or not candidates or len(set(candidates)) != len(candidates):
        raise ValueError("candidate_methods must be a nonempty unique list")
    if any(m not in v436.METHODS or m == baseline for m in candidates):
        raise ValueError("candidate_methods must be registered and exclude the baseline")
    metrics = config.get("metrics", ["crps"])
    if not isinstance(metrics, list) or not metrics or len(set(metrics)) != len(metrics) or any(m not in {"crps", "interval_width"} for m in metrics):
        raise ValueError("metrics must contain unique crps and/or interval_width")
    levels = config.get("confidence_levels", [95])
    if not isinstance(levels, list) or not levels or len(set(levels)) != len(levels) or any(isinstance(x, bool) or not isinstance(x, int) or x not in {90, 95, 99} for x in levels):
        raise ValueError("confidence_levels must contain unique values from 90, 95 and/or 99")
    alpha = v442._validate_alpha(config.get("alpha", 0.05))
    margin = float(config.get("superiority_margin", 0.0))
    if not math.isfinite(margin) or margin < 0:
        raise ValueError("superiority_margin must be finite and nonnegative")
    if config.get("predeclared") is not True:
        raise ValueError("predeclared=True is required before inspecting comparative outcomes")

    states = checkpoint.get("scenario_states")
    if not isinstance(states, dict) or not states:
        raise ValueError("checkpoint contains no scenario states")
    campaign_cfg = v437.validate_design_campaign_config(v439._raw_campaign_config(checkpoint.get("configuration", {})))
    endpoints: list[dict[str, Any]] = []
    for scenario_id, state in sorted(states.items()):
        completed = int(state.get("completed_replications", 0))
        valid = int(state.get("valid_replications", 0))
        failures = int(state.get("failures", 0))
        if completed != int(campaign_cfg["outer_replications"]) or valid != completed or failures != 0:
            raise ValueError(f"scenario {scenario_id} is incomplete or has fit failures; sequential inference is blocked")
        for metric in metrics:
            metric_levels: list[int | None] = [None] if metric == "crps" else levels
            for level in metric_levels:
                if metric == "interval_width" and level not in campaign_cfg["confidence_levels"]:
                    raise ValueError("requested confidence_levels are not present in the campaign design")
                for candidate in candidates:
                    if metric == "crps":
                        cand = np.asarray(state.get("crps_scores", {}).get(candidate, []), dtype=float)
                        base = np.asarray(state.get("crps_scores", {}).get(baseline, []), dtype=float)
                    else:
                        cand = np.asarray(state.get("interval_widths", {}).get(candidate, {}).get(str(level), []), dtype=float)
                        base = np.asarray(state.get("interval_widths", {}).get(baseline, {}).get(str(level), []), dtype=float)
                    if cand.ndim != 1 or base.ndim != 1 or cand.size != base.size or cand.size != valid:
                        raise ValueError("candidate and baseline loss streams are not paired to valid outer replications")
                    if not np.all(np.isfinite(cand)) or not np.all(np.isfinite(base)):
                        raise ValueError("paired loss streams must be finite")
                    # Positive improvement favours the candidate.
                    endpoints.append({
                        "id": endpoint_id(str(scenario_id), metric, level, candidate),
                        "scenario_id": str(scenario_id), "metric": metric,
                        "confidence_level": level, "candidate_method": candidate,
                        "baseline_method": baseline, "improvements": base - cand,
                    })
    if not endpoints:
        raise ValueError("no paired endpoints available")
    return endpoints, {"baseline": baseline, "candidates": candidates, "metrics": metrics,
                       "levels": levels, "alpha": alpha, "margin": margin,
                       "outer_replications": int(campaign_cfg["outer_replications"])}


def _normalise_bound_spec(spec: dict[str, Any], n: int, label: str) -> tuple[float, np.ndarray, str]:
    if not isinstance(spec, dict):
        raise ValueError(f"{label} must be an object")
    if set(spec) - {"label", "moment_order", "moment_upper_bounds", "bound_source", "predeclared"}:
        raise ValueError(f"{label} contains unsupported fields")
    if spec.get("predeclared") is not True:
        raise ValueError(f"{label} must have predeclared=True")
    p = float(spec.get("moment_order", float("nan")))
    if not math.isfinite(p) or not 1.0 < p <= 2.0:
        raise ValueError(f"{label} moment_order must be in (1, 2]")
    source = str(spec.get("bound_source", "")).strip()
    if len(source) < 8:
        raise ValueError(f"{label} requires a documented analytic or external bound_source")
    bounds = _validate_bound_path(spec.get("moment_upper_bounds"), n)
    return p, bounds, source


def sequential_compare_checkpoint_endpoint_bounds_v443(checkpoint: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    """Compare paired endpoints with endpoint-specific predictable moment bounds.

    `moment_specs` must contain exactly one entry for every endpoint id. Each
    entry has `primary` and optional `sensitivity` list. Every sensitivity item
    is a separate predeclared bound assumption and is multiplicity-adjusted;
    MEDUSA reports robustness across assumptions but never selects a favourable
    bound after inspecting the results.
    """
    endpoints, meta = _extract_paired_endpoints(checkpoint, config)
    moment_specs = config.get("moment_specs")
    if not isinstance(moment_specs, dict):
        raise ValueError("moment_specs must map every endpoint id to its predeclared bounds")
    expected = {row["id"] for row in endpoints}
    supplied = set(moment_specs)
    if expected != supplied:
        missing = sorted(expected - supplied)
        extra = sorted(supplied - expected)
        raise ValueError(f"moment_specs endpoint keys mismatch; missing={missing}, extra={extra}")

    prepared: dict[str, list[tuple[str, float, np.ndarray, str]]] = {}
    total_assumptions = 0
    for row in endpoints:
        spec = moment_specs[row["id"]]
        if not isinstance(spec, dict) or set(spec) - {"primary", "sensitivity"} or "primary" not in spec:
            raise ValueError(f"moment_specs[{row['id']}] must contain primary and optional sensitivity")
        n = int(row["improvements"].size)
        p, bounds, source = _normalise_bound_spec(spec["primary"], n, f"{row['id']}/primary")
        entries = [("primary", p, bounds, source)]
        sens = spec.get("sensitivity", [])
        if not isinstance(sens, list):
            raise ValueError(f"moment_specs[{row['id']}]/sensitivity must be a list")
        labels = {"primary"}
        for idx, item in enumerate(sens):
            label = str(item.get("label", "")).strip() if isinstance(item, dict) else ""
            if not label or label in labels:
                raise ValueError(f"sensitivity item {idx} requires a unique nonempty label")
            labels.add(label)
            sp, sb, ss = _normalise_bound_spec(item, n, f"{row['id']}/sensitivity/{label}")
            entries.append((label, sp, sb, ss))
        prepared[row["id"]] = entries
        total_assumptions += len(entries)

    per_assumption_alpha = meta["alpha"] / total_assumptions
    all_rows: list[dict[str, Any]] = []
    default_times = None
    for row in endpoints:
        n = int(row["improvements"].size)
        if default_times is None:
            raw_times = config.get("evaluation_times")
            if raw_times is None:
                default_times = list(range(1, n + 1)) if n <= 250 else sorted(set([1, 5, 10, 20, 50, 100, 250, n]) & set(range(1, n + 1)))
            else:
                default_times = [int(t) for t in raw_times]
                if not default_times or default_times != sorted(set(default_times)) or any(t < 1 or t > n for t in default_times):
                    raise ValueError("evaluation_times must be sorted unique valid prefixes")
        variants = []
        statuses = []
        for label, p, bounds, source in prepared[row["id"]]:
            seq = catoni_mean_confidence_sequence_predictable_bounds(
                row["improvements"], alpha=per_assumption_alpha, moment_order=p,
                moment_upper_bounds=bounds, bound_source=source, predeclared=True,
                evaluation_times=default_times,
            )
            final = seq["points"][-1]
            margin = meta["margin"]
            if final["lower"] > margin:
                status = "candidate_superiority_supported_under_declared_bound_assumption"
            elif final["upper"] < -margin:
                status = "baseline_superiority_supported_under_declared_bound_assumption"
            else:
                status = "no_directional_conclusion_under_declared_bound_assumption"
            statuses.append(status)
            variants.append({
                "assumption_label": label,
                "moment_order": p,
                "moment_bound_min": float(np.min(bounds)),
                "moment_bound_max": float(np.max(bounds)),
                "moment_bound_source": source,
                "moment_bound_predeclared": True,
                "alpha_after_bonferroni": per_assumption_alpha,
                "sequence": seq,
                "status_at_final_reported_time": status,
            })
        primary_status = statuses[0]
        robustness = "same_direction_across_all_declared_bound_assumptions" if len(set(statuses)) == 1 else "conclusion_sensitive_to_declared_bound_assumption"
        all_rows.append({
            "endpoint_id": row["id"], "scenario_id": row["scenario_id"],
            "metric": row["metric"], "confidence_level": row["confidence_level"],
            "candidate_method": row["candidate_method"], "baseline_method": row["baseline_method"],
            "orientation": "baseline_loss minus candidate_loss; positive favours candidate",
            "primary_status": primary_status,
            "sensitivity_status": robustness,
            "bound_assumption_variants": variants,
            "familywise_alpha": meta["alpha"],
            "per_assumption_alpha": per_assumption_alpha,
            "total_endpoint_bound_assumptions": total_assumptions,
        })

    return {
        "schema": "medusa.v443.endpoint-governed-predictive-sequential-comparison.v1",
        "application_version": VERSION,
        "method_version": METHOD_VERSION,
        "baseline_method": meta["baseline"],
        "comparison_count": len(all_rows),
        "bound_assumption_count": total_assumptions,
        "familywise_alpha": meta["alpha"],
        "multiplicity_method": "Bonferroni across every endpoint x primary/sensitivity bound assumption",
        "comparisons": all_rows,
        "non_iid_scope": "independent non-identically distributed outer replications are allowed only with a common constant target mean and a valid predeclared conditional central-moment bound at each time; mean drift is not covered",
        "interpretation": "sensitivity variants are separate conditional assumptions; do not select the most favourable bound after observing the stream; all guarantees fail if any claimed upper bound is invalid",
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }


def _varying_null_draw(rng: np.random.Generator, scenario: str, n: int) -> tuple[np.ndarray, float, np.ndarray, str]:
    scale = np.linspace(0.55, 1.45, n)
    if scenario == "normal_heteroscedastic":
        x = rng.normal(0.0, scale)
        bounds = 1.05 * scale**2
        return x, 2.0, bounds, "normal observations with time-varying known variance scale_t^2; bound 1.05*scale_t^2 fixed analytically"
    if scenario == "student_t3_heteroscedastic":
        x = rng.standard_t(3.0, n) / math.sqrt(3.0) * scale
        bounds = 1.05 * scale**2
        return x, 2.0, bounds, "independent Student-t(3)/sqrt(3) with varying scale; conditional variance bound 1.05*scale_t^2"
    if scenario == "centered_exponential_heteroscedastic":
        x = (rng.exponential(1.0, n) - 1.0) * scale
        bounds = 1.05 * scale**2
        return x, 2.0, bounds, "centered exponential with varying scale; conditional variance equals scale_t^2 and bound is 1.05*scale_t^2"
    if scenario == "student_t1_6_heteroscedastic_p13":
        p = 1.3
        base = v442._student_t_abs_moment(1.6, p)
        x = rng.standard_t(1.6, n) * scale
        bounds = 1.05 * base * scale**p
        return x, p, bounds, "Student-t(1.6) with varying scale; analytic absolute central p=1.3 moment times 1.05 fixed before sampling"
    raise ValueError(f"unknown scenario: {scenario}")


def run_non_iid_moment_bound_stress_v443(
    *, streams_per_scenario: int = 50, max_time: int = 80,
    evaluation_times: Iterable[int] = (20, 40, 80), alpha: float = 0.05,
    seed: int = 20261109,
) -> dict[str, Any]:
    """Null stress for independent non-identically distributed streams.

    Empirical crossing rates are finite-Monte-Carlo diagnostics only. The
    inferential claim, when available, is conditional on the known v_t path.
    """
    if isinstance(streams_per_scenario, bool) or not isinstance(streams_per_scenario, int) or not 20 <= streams_per_scenario <= 2000:
        raise ValueError("streams_per_scenario must be an integer in [20, 2000]")
    if isinstance(max_time, bool) or not isinstance(max_time, int) or not 20 <= max_time <= MAX_STREAM_LENGTH:
        raise ValueError(f"max_time must be an integer in [20, {MAX_STREAM_LENGTH}]")
    times = [int(t) for t in evaluation_times]
    if not times or times != sorted(set(times)) or any(t < 1 or t > max_time for t in times):
        raise ValueError("evaluation_times must be sorted unique valid prefixes")
    alpha = v442._validate_alpha(alpha)
    scenarios = ["normal_heteroscedastic", "student_t3_heteroscedastic", "centered_exponential_heteroscedastic", "student_t1_6_heteroscedastic_p13"]
    out = []
    for scenario in scenarios:
        rejected = 0
        for stream_index in range(streams_per_scenario):
            seed_i = v442._stable_seed(seed, f"{scenario}|{stream_index}")
            rng = np.random.default_rng(seed_i)
            x, p, bounds, source = _varying_null_draw(rng, scenario, max_time)
            seq = catoni_mean_confidence_sequence_predictable_bounds(
                x, alpha=alpha, moment_order=p, moment_upper_bounds=bounds,
                bound_source=source, predeclared=True, evaluation_times=times,
                reference_mean=0.0,
            )
            rejected += int(any(point["lower"] > 0.0 or point["upper"] < 0.0 for point in seq["points"]))
        lo, hi = v442._wilson_interval(rejected, streams_per_scenario)
        rate = rejected / streams_per_scenario
        out.append({
            "scenario": scenario, "streams": streams_per_scenario,
            "evaluation_times": times, "false_directional_signals": rejected,
            "empirical_false_signal_rate_on_monitored_grid": rate,
            "wilson_95_interval": [lo, hi],
            "monte_carlo_se": math.sqrt(rate * (1.0 - rate) / streams_per_scenario),
            "interpretation": "not a proof of all-time validity; empirical diagnostic for selected times only",
        })
    return {
        "schema": "medusa.v443.non_iid_predictable_moment_null_stress.v1",
        "application_version": VERSION, "seed": int(seed),
        "streams_per_scenario": streams_per_scenario, "max_time": max_time,
        "scenarios": out, "total_streams": streams_per_scenario * len(scenarios),
        "assumption_scope": "independent but non-identically distributed observations with common mean zero and known time-varying conditional moment bounds",
        "synthetic_only": True, "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }


def write_json(path: str | Path, payload: dict[str, Any]) -> Path:
    target = Path(path).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
    tmp.replace(target)
    return target
