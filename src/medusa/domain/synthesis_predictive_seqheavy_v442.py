"""MEDUSA V4.42 heavy-tailed sequential inference for paired predictive losses.

Implements Catoni-style time-uniform confidence sequences for a mean under a
predeclared, known upper bound on a conditional central moment.  The finite
variance case uses the Catoni influence function (p=2); the p-Catoni extension
supports 1 < p < 2 when only a known central p-th-moment bound is available.

The method requires independent outer replications (or the stated conditional
moment assumption), a correct *a priori* moment bound, and deterministic or
predictable tuning parameters.  An empirical sample variance is not accepted
as a substitute for the known bound.  All examples and integration points are
synthetic-only; no clinical inference or production pooling is authorized.
"""
from __future__ import annotations

from hashlib import sha256
import json
import math
from pathlib import Path
from typing import Any, Iterable

import numpy as np
from scipy.optimize import brentq
from scipy.special import gammaln
from scipy import stats

from medusa.domain import synthesis_predictive_validation_v436 as v436
from medusa.domain import synthesis_predictive_design_v437 as v437
from medusa.domain import synthesis_predictive_precision_v439 as v439

VERSION = "4.42.0"
METHOD_VERSION = "1.0.0"
SCHEMA = "medusa.v442.heavy-tail-catoni-confidence-sequence.v1"
MIN_ALPHA = 1e-15
MAX_ALPHA = 0.2
MAX_STREAM_LENGTH = 5000


def _finite_1d(values: Any, name: str = "observations") -> np.ndarray:
    arr = np.asarray(values, dtype=float)
    if arr.ndim != 1 or arr.size == 0 or not np.all(np.isfinite(arr)):
        raise ValueError(f"{name} must be a nonempty finite one-dimensional array")
    if arr.size > MAX_STREAM_LENGTH:
        raise ValueError(f"{name} exceeds the maximum stream length {MAX_STREAM_LENGTH}")
    return arr


def _validate_alpha(alpha: float) -> float:
    a = float(alpha)
    if not math.isfinite(a) or not MIN_ALPHA <= a <= MAX_ALPHA:
        raise ValueError(f"alpha must be between {MIN_ALPHA} and {MAX_ALPHA}")
    return a


def _catoni_phi(z: np.ndarray | float, p: float) -> np.ndarray:
    """Stable odd p-Catoni influence function from Wang & Ramdas (2023)."""
    arr = np.asarray(z, dtype=float)
    az = np.abs(arr)
    # log(1 + |z| + |z|^p/p), evaluated in log space to avoid overflow.
    with np.errstate(divide="ignore", invalid="ignore"):
        log_abs = np.log(az)
        terms = np.stack(
            [np.zeros_like(arr), log_abs, p * log_abs - math.log(p)], axis=0
        )
        m = np.max(terms, axis=0)
        log_sum = m + np.log(np.sum(np.exp(terms - m), axis=0))
    out = np.sign(arr) * log_sum
    return np.where(az == 0.0, 0.0, out)


def _lambda_schedule(n: int, alpha: float, moment_order: float, moment_bound: float) -> np.ndarray:
    """Deterministic tuning sequence; predictability is automatic."""
    log_term = math.log(2.0 / alpha)
    t = np.arange(1, n + 1, dtype=float)
    if moment_order == 2.0:
        sigma2 = moment_bound
        # Equation (33), Wang & Ramdas, with a positive deterministic
        # denominator safeguard in the early-time region. Any fixed,
        # predictable positive schedule preserves the CS validity; this
        # schedule is a practical tuning choice, not a separate theorem.
        eta_denom = np.maximum(t - 2.0 * log_term, 1.0)
        eta2 = 2.0 * sigma2 * log_term / eta_denom
        return np.sqrt(2.0 * log_term / (t * (sigma2 + eta2)))
    p = moment_order
    # Equation (134), Wang & Ramdas, for a uniform known p-th moment bound.
    return 0.5 * np.power((2.0 * p * log_term) / (t * moment_bound), 1.0 / p)


def _moment_penalty(lambdas: np.ndarray, alpha: float, p: float, bound: float) -> np.ndarray:
    log_term = math.log(2.0 / alpha)
    if p == 2.0:
        return 0.5 * bound * np.cumsum(lambdas * lambdas) + log_term
    return (bound / p) * np.cumsum(np.power(lambdas, p)) + log_term


def _invert_catoni_prefix(
    observations: np.ndarray,
    lambdas: np.ndarray,
    threshold: float,
    p: float,
) -> tuple[float, float]:
    """Invert the monotone Catoni estimating equation at one time point."""
    def score_at(candidate_mean: float) -> float:
        return float(np.sum(_catoni_phi(lambdas * (observations - candidate_mean), p)))

    center = float(np.median(observations))
    mad = float(np.median(np.abs(observations - center))) * 1.4826
    spread = max(float(np.std(observations, ddof=1)) if observations.size > 1 else 0.0, mad, 1.0)
    left = center - spread
    right = center + spread
    # S(m) is continuous and decreasing. Expand until the two roots are bracketed.
    for _ in range(256):
        if score_at(left) > threshold and score_at(right) < -threshold:
            break
        spread *= 2.0
        left = center - spread
        right = center + spread
        if not math.isfinite(left) or not math.isfinite(right):
            raise ArithmeticError("could not bracket Catoni confidence-sequence roots")
    else:
        raise ArithmeticError("failed to bracket Catoni confidence-sequence roots")

    lower = brentq(lambda m: score_at(m) - threshold, left, right, maxiter=200)
    upper = brentq(lambda m: score_at(m) + threshold, left, right, maxiter=200)
    if lower > upper:
        raise ArithmeticError("Catoni confidence-sequence inversion returned reversed limits")
    return float(lower), float(upper)


def catoni_mean_confidence_sequence(
    observations: Any,
    *,
    alpha: float = 0.05,
    moment_order: float = 2.0,
    moment_upper_bound: float,
    bound_source: str,
    predeclared: bool,
    evaluation_times: Iterable[int] | None = None,
    reference_mean: float | None = None,
) -> dict[str, Any]:
    """Compute Catoni/p-Catoni time-uniform CSs at requested prefixes.

    ``moment_upper_bound`` is a known upper bound on E[|X_t-mu|^p | F_{t-1}].
    It must be justified before inspecting the paired-difference stream.
    For p=2 this is an upper bound on conditional variance.  For 1<p<2 it
    permits infinite-variance streams with a finite p-th central moment.
    """
    x = _finite_1d(observations)
    a = _validate_alpha(alpha)
    p = float(moment_order)
    if not math.isfinite(p) or not 1.0 < p <= 2.0:
        raise ValueError("moment_order must be in (1, 2]")
    bound = float(moment_upper_bound)
    if not math.isfinite(bound) or bound <= 0:
        raise ValueError("moment_upper_bound must be finite and positive")
    if not isinstance(predeclared, bool) or not predeclared:
        raise ValueError("predeclared=True is required; moment bounds cannot be estimated from this stream")
    source = str(bound_source).strip()
    if len(source) < 8:
        raise ValueError("bound_source must document an a priori analytic or external justification")
    if reference_mean is not None and not math.isfinite(float(reference_mean)):
        raise ValueError("reference_mean must be finite when supplied")

    if evaluation_times is None:
        times = list(range(1, x.size + 1))
    else:
        raw_times = list(evaluation_times)
        if any(isinstance(t, bool) or not isinstance(t, (int, np.integer)) for t in raw_times):
            raise ValueError("evaluation_times must contain integer prefixes")
        times = [int(t) for t in raw_times]
        if not times or times != sorted(set(times)) or any(t < 1 or t > x.size for t in times):
            raise ValueError("evaluation_times must be a nonempty strictly increasing set of valid prefixes")

    lambdas_all = _lambda_schedule(int(x.size), a, p, bound)
    thresholds_all = _moment_penalty(lambdas_all, a, p, bound)
    points: list[dict[str, Any]] = []
    for t in times:
        lower, upper = _invert_catoni_prefix(
            x[:t], lambdas_all[:t], float(thresholds_all[t - 1]), p
        )
        row: dict[str, Any] = {
            "t": t,
            "sample_mean_descriptive_only": float(np.mean(x[:t])),
            "lower": lower,
            "upper": upper,
            "width": float(upper - lower),
            "lambda_last": float(lambdas_all[t - 1]),
            "lambda_sum": float(np.sum(lambdas_all[:t])),
            "moment_penalty": float(thresholds_all[t - 1]),
            "contains_reference_mean_for_validation_only": (
                bool(lower <= float(reference_mean) <= upper) if reference_mean is not None else None
            ),
        }
        points.append(row)

    return {
        "schema": SCHEMA,
        "application_version": VERSION,
        "method_version": METHOD_VERSION,
        "method": "Catoni-style confidence sequence" if p == 2.0 else "p-Catoni-style confidence sequence",
        "moment_order": p,
        "moment_upper_bound": bound,
        "moment_bound_scope": "conditional central moment E[|X_t-mu|^p | F_{t-1}] bounded by this known value for every t",
        "moment_bound_source": source,
        "moment_bound_predeclared": True,
        "alpha": a,
        "time_uniform_confidence_level": 1.0 - a,
        "n_observations": int(x.size),
        "evaluation_times": times,
        "evaluated_all_prefixes": times == list(range(1, x.size + 1)),
        "points": points,
        "assumptions": [
            "the mean exists and is constant over the stream",
            "independent outer replications are a sufficient special case; more generally the stated conditional central-moment bound must hold given the past",
            "moment upper bound is known a priori and is not estimated from the observed stream",
            "lambda sequence is deterministic/predictable",
            "the target is the mean paired score difference, not its median or trimmed mean",
        ],
        "guarantee_scope": "time-uniform nonasymptotic confidence sequence under the stated conditional moment bound; valid at arbitrary data-dependent stopping times",
        "limitations": "a wrong or data-derived moment bound invalidates the guarantee; heavy tails do not disappear; width may remain large; this is not a predictive-interval calibration guarantee",
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }


def _stable_seed(master_seed: int, label: str) -> int:
    return int.from_bytes(sha256(f"{master_seed}|{label}".encode()).digest()[:4], "big")


def _student_t_abs_moment(df: float, order: float) -> float:
    if not 0.0 < order < df:
        raise ValueError("Student-t absolute moment exists only when 0 < order < df")
    log_moment = (
        (order / 2.0) * math.log(df)
        + gammaln((order + 1.0) / 2.0)
        + gammaln((df - order) / 2.0)
        - 0.5 * math.log(math.pi)
        - gammaln(df / 2.0)
    )
    return float(math.exp(log_moment))


def _null_scenario_draw(rng: np.random.Generator, scenario: str, n: int) -> tuple[np.ndarray, float, float, str]:
    if scenario == "normal_variance_1":
        return rng.normal(0.0, 1.0, n), 2.0, 1.05, "normal variance=1; analytic upper variance bound 1.05"
    if scenario == "student_t3_unit_variance":
        return rng.standard_t(3.0, n) / math.sqrt(3.0), 2.0, 1.05, "Student-t(3)/sqrt(3); analytic variance=1, upper bound 1.05"
    if scenario == "contaminated_normal":
        outer = rng.random(n) < 0.05
        values = rng.normal(0.0, 1.0, n)
        values[outer] = rng.normal(0.0, 4.0, int(np.sum(outer)))
        return values, 2.0, 1.85, "95% N(0,1) + 5% N(0,16); analytic variance=1.75, upper bound 1.85"
    if scenario == "student_t1_6_p1_3":
        p = 1.3
        bound = 1.05 * _student_t_abs_moment(1.6, p)
        return rng.standard_t(1.6, n), p, bound, f"Student-t(1.6); analytic central absolute p={p} moment x 1.05 safety factor"
    raise ValueError(f"unknown null stress scenario: {scenario}")


def _wilson_interval(successes: int, total: int, alpha: float = 0.05) -> tuple[float, float]:
    if total <= 0:
        return 0.0, 1.0
    z = float(stats.norm.ppf(1.0 - alpha / 2.0))
    phat = successes / total
    den = 1.0 + z * z / total
    center = (phat + z * z / (2.0 * total)) / den
    half = z * math.sqrt(phat * (1.0 - phat) / total + z * z / (4.0 * total * total)) / den
    return max(0.0, center - half), min(1.0, center + half)


def run_null_false_superiority_stress(
    *,
    streams_per_scenario: int = 100,
    max_time: int = 200,
    evaluation_times: Iterable[int] | None = None,
    alpha: float = 0.05,
    seed: int = 20261108,
) -> dict[str, Any]:
    """Empirical null stress test; reported rates are Monte Carlo diagnostics."""
    a = _validate_alpha(alpha)
    if isinstance(streams_per_scenario, bool) or not isinstance(streams_per_scenario, int) or not 20 <= streams_per_scenario <= 5000:
        raise ValueError("streams_per_scenario must be an integer in [20, 5000]")
    if isinstance(max_time, bool) or not isinstance(max_time, int) or not 20 <= max_time <= MAX_STREAM_LENGTH:
        raise ValueError(f"max_time must be an integer in [20, {MAX_STREAM_LENGTH}]")
    times = list(evaluation_times) if evaluation_times is not None else sorted(set([20, 50, 100, max_time]))
    if any(isinstance(t, bool) or not isinstance(t, (int, np.integer)) for t in times):
        raise ValueError("evaluation_times must contain integer prefixes")
    times = [int(t) for t in times]
    if not times or times != sorted(set(times)) or any(t < 1 or t > max_time for t in times):
        raise ValueError("evaluation_times must be sorted unique prefixes within max_time")

    scenarios = ["normal_variance_1", "student_t3_unit_variance", "contaminated_normal", "student_t1_6_p1_3"]
    results: list[dict[str, Any]] = []
    for scenario in scenarios:
        rejected = 0
        for stream_index in range(streams_per_scenario):
            rng = np.random.default_rng(_stable_seed(seed, f"{scenario}|{stream_index}"))
            values, p, bound, bound_source = _null_scenario_draw(rng, scenario, max_time)
            cs = catoni_mean_confidence_sequence(
                values,
                alpha=a,
                moment_order=p,
                moment_upper_bound=bound,
                bound_source=bound_source,
                predeclared=True,
                evaluation_times=times,
                reference_mean=0.0,
            )
            # Either side crossing zero is a false directional signal under the null.
            any_exclusion = any(
                point["lower"] > 0.0 or point["upper"] < 0.0
                for point in cs["points"]
            )
            rejected += int(any_exclusion)
        lo, hi = _wilson_interval(rejected, streams_per_scenario)
        rate = rejected / streams_per_scenario
        results.append({
            "scenario": scenario,
            "streams": streams_per_scenario,
            "time_points_monitored": times,
            "false_any_directional_signal_count_on_monitored_grid": rejected,
            "empirical_false_signal_rate_on_monitored_grid": rate,
            "wilson_95_interval_for_simulation_rate": [lo, hi],
            "monte_carlo_se": math.sqrt(rate * (1.0 - rate) / streams_per_scenario),
            "alpha": a,
            "moment_order": 2.0 if p == 2.0 else p,
            "moment_upper_bound": bound,
            "moment_bound_source": bound_source,
            "all_time_coverage_theorem": "applies under the stated bound; this pilot empirically inspects only the listed prefixes",
        })
    return {
        "schema": "medusa.v442.null-false-superiority-stress.v1",
        "application_version": VERSION,
        "seed": int(seed),
        "streams_per_scenario": streams_per_scenario,
        "max_time": max_time,
        "scenarios": results,
        "total_streams": streams_per_scenario * len(scenarios),
        "interpretation": "finite Monte Carlo stress diagnostic; observed rates do not prove the theoretical guarantee; monitored-prefix rate can be lower than all-integer-time crossing rate",
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }


def sequential_compare_checkpoint_heavy_tail(
    checkpoint: dict[str, Any],
    config: dict[str, Any],
) -> dict[str, Any]:
    """Compare paired loss streams using a predeclared Catoni/p-Catoni CS."""
    allowed = {
        "baseline_method", "candidate_methods", "metrics", "confidence_levels", "alpha",
        "moment_order", "moment_upper_bound", "bound_source", "predeclared",
        "evaluation_times", "superiority_margin",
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
        raise ValueError("metrics must be a nonempty unique list containing crps and/or interval_width")
    levels = config.get("confidence_levels", [95])
    if not isinstance(levels, list) or not levels or len(set(levels)) != len(levels) or any(isinstance(x, bool) or not isinstance(x, int) or x not in {90, 95, 99} for x in levels):
        raise ValueError("confidence_levels must contain unique values from 90, 95 and/or 99")
    p = float(config.get("moment_order", 2.0))
    try:
        bound = float(config.get("moment_upper_bound", float("nan")))
    except (TypeError, ValueError):
        bound = float("nan")
    source = str(config.get("bound_source", ""))
    predeclared = config.get("predeclared", False)
    alpha = _validate_alpha(config.get("alpha", 0.05))
    margin = float(config.get("superiority_margin", 0.0))
    if not math.isfinite(margin) or margin < 0:
        raise ValueError("superiority_margin must be finite and nonnegative")

    states = checkpoint.get("scenario_states")
    if not isinstance(states, dict) or not states:
        raise ValueError("checkpoint contains no scenario states")
    campaign_cfg = v437.validate_design_campaign_config(v439._raw_campaign_config(checkpoint.get("configuration", {})))
    endpoints: list[tuple[str, str, int | None, str, np.ndarray]] = []
    for scenario_id, state in sorted(states.items()):
        completed = int(state.get("completed_replications", 0))
        valid = int(state.get("valid_replications", 0))
        failures = int(state.get("failures", 0))
        if completed != int(campaign_cfg["outer_replications"]) or valid != completed or failures != 0:
            raise ValueError(f"scenario {scenario_id} is incomplete or has fit failures; sequential inference is blocked")
        for metric in metrics:
            metric_levels: list[int | None] = [None] if metric == "crps" else levels
            for level in metric_levels:
                for candidate in candidates:
                    if metric == "crps":
                        cand = _finite_1d(state.get("crps_scores", {}).get(candidate, []), f"{scenario_id}/{candidate}/crps")
                        base = _finite_1d(state.get("crps_scores", {}).get(baseline, []), f"{scenario_id}/{baseline}/crps")
                    else:
                        cand = _finite_1d(state.get("interval_widths", {}).get(candidate, {}).get(str(level), []), f"{scenario_id}/{candidate}/width/{level}")
                        base = _finite_1d(state.get("interval_widths", {}).get(baseline, {}).get(str(level), []), f"{scenario_id}/{baseline}/width/{level}")
                    if cand.size != base.size or cand.size != valid:
                        raise ValueError("candidate and baseline loss streams are not paired to valid outer replications")
                    # Positive improvement means candidate loss is lower.
                    endpoints.append((scenario_id, metric, level, candidate, base - cand))
    if not endpoints:
        raise ValueError("no paired endpoints available")
    if not isinstance(predeclared, bool) or not predeclared:
        raise ValueError("predeclared=True is required before inspecting comparative outcomes")
    if not math.isfinite(bound) or bound <= 0 or len(source.strip()) < 8:
        raise ValueError("a positive known moment_upper_bound and documented bound_source are required")
    if "interval_width" in metrics and any(level not in campaign_cfg["confidence_levels"] for level in levels):
        raise ValueError("requested confidence_levels are not present in the campaign design")
    per_endpoint_alpha = alpha / len(endpoints)

    comparison_rows: list[dict[str, Any]] = []
    for scenario_id, metric, level, candidate, improvement in endpoints:
        n = int(improvement.size)
        raw_times = config.get("evaluation_times")
        if raw_times is None:
            times = list(range(1, n + 1)) if n <= 250 else sorted(set([1, 5, 10, 20, 50, 100, 250, n]) & set(range(1, n + 1)))
        else:
            times = [int(t) for t in raw_times]
        seq = catoni_mean_confidence_sequence(
            improvement,
            alpha=per_endpoint_alpha,
            moment_order=p,
            moment_upper_bound=bound,
            bound_source=source,
            predeclared=True,
            evaluation_times=times,
        )
        final = seq["points"][-1]
        if final["lower"] > margin:
            status = "candidate_superiority_supported_at_all_time_valid_confidence_level"
        elif final["upper"] < -margin:
            status = "baseline_superiority_supported_at_all_time_valid_confidence_level"
        else:
            status = "no_directional_conclusion_at_current_information"
        comparison_rows.append({
            "scenario_id": scenario_id,
            "metric": metric,
            "confidence_level": level,
            "candidate_method": candidate,
            "baseline_method": baseline,
            "candidate_improvement_over_baseline": {
                "orientation": "baseline_loss minus candidate_loss; positive favours candidate",
                "sequence": seq,
            },
            "familywise_alpha": alpha,
            "per_endpoint_alpha_bonferroni": per_endpoint_alpha,
            "comparison_family_size": len(endpoints),
            "superiority_margin": margin,
            "status_at_final_reported_time": status,
            "time_uniform_guarantee_under_assumptions": True,
            "moment_bound_predeclared": True,
            "campaign_complete_and_failure_free": True,
        })
    return {
        "schema": "medusa.v442.sequential-heavy-tail-comparison.v1",
        "application_version": VERSION,
        "method_version": METHOD_VERSION,
        "baseline_method": baseline,
        "comparison_count": len(comparison_rows),
        "familywise_alpha": alpha,
        "moment_order": p,
        "moment_upper_bound": bound,
        "moment_bound_source": source,
        "moment_bound_predeclared": True,
        "comparisons": comparison_rows,
        "inference_scope": "time-uniform mean-improvement inference for paired outer synthetic losses; not median/trimmed-mean inference",
        "guarantee_scope": "Catoni/p-Catoni time-uniform coverage under known a priori conditional central moment bound and predictable tuning; Bonferroni across endpoint family",
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }


def write_json(path: str | Path, payload: dict[str, Any]) -> Path:
    target = Path(path).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
    tmp.replace(target)
    return target
