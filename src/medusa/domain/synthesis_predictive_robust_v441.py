"""MEDUSA V4.41 robust paired comparisons and seqcomp export.

Robust estimands (median and trimmed mean) are kept distinct from the mean
loss estimand used in V4.40. The exact order-statistic interval targets the
population median under iid continuous paired differences. Percentile
bootstrap intervals are fixed-horizon approximations, not confidence
sequences. All workflows are synthetic-only.
"""
from __future__ import annotations

from hashlib import sha256
import csv
import json
import math
from pathlib import Path
from typing import Any, Callable

import numpy as np
from scipy import stats
from scipy.stats import binom

from medusa.domain import synthesis_predictive_design_v437 as v437
from medusa.domain import synthesis_predictive_validation_v436 as v436
from medusa.domain import synthesis_predictive_precision_v439 as v439

VERSION = "4.41.0"
METHOD_VERSION = "1.0.0"
ROBUST_SCHEMA = "medusa.v441.robust-paired-comparison.v1"
SEQCOMP_EXPORT_SCHEMA = "medusa.v441.seqcomp-paired-stream.v1"
BOOTSTRAP_MIN = 200
BOOTSTRAP_MAX = 50_000


def _finite_1d(values: Any, name: str) -> np.ndarray:
    array = np.asarray(values, dtype=float)
    if array.ndim != 1 or array.size == 0 or not np.all(np.isfinite(array)):
        raise ValueError(f"{name} must be a nonempty finite one-dimensional array")
    return array


def _percentile_interval(values: np.ndarray, alpha: float) -> dict[str, Any]:
    if values.size == 0:
        return {"lower": None, "upper": None}
    if alpha / 2.0 < 1.0 / (values.size + 1.0):
        return {
            "lower": None,
            "upper": None,
            "status": "insufficient_bootstrap_tail_resolution_for_requested_familywise_alpha",
            "minimum_resolvable_two_sided_alpha_approx": float(2.0 / (values.size + 1.0)),
        }
    lo, hi = np.quantile(values, [alpha / 2.0, 1.0 - alpha / 2.0], method="linear")
    return {"lower": float(lo), "upper": float(hi), "status": "percentile_interval_computed"}


def _exact_median_order_interval(values: np.ndarray, alpha: float) -> dict[str, Any]:
    """Distribution-free order-statistic interval for an iid continuous median."""
    ordered = np.sort(values)
    n = int(ordered.size)
    selected_k = None
    selected_tail = None
    for k in range(1, (n // 2) + 1):
        tail = float(binom.cdf(k - 1, n, 0.5))
        if 2.0 * tail <= alpha:
            selected_k, selected_tail = k, tail
    if selected_k is None:
        return {
            "available": False,
            "lower": None,
            "upper": None,
            "achieved_coverage_lower_bound": 1.0,
            "status": "sample_too_small_for_finite_interval_at_requested_confidence",
            "assumptions": "iid continuous paired differences; independent outer replications",
        }
    k = selected_k
    duplicate_count = int(n - np.unique(ordered).size)
    if duplicate_count:
        return {
            "available": False,
            "lower": None,
            "upper": None,
            "achieved_coverage_lower_bound": float(1.0 - 2.0 * selected_tail),
            "status": "not_reported_due_to_ties_in_paired_differences",
            "duplicate_count": duplicate_count,
            "assumptions": "the finite-sample order-statistic guarantee is stated for a continuous difference distribution",
        }
    return {
        "available": True,
        "lower": float(ordered[k - 1]),
        "upper": float(ordered[n - k]),
        "order_statistic_k": int(k),
        "achieved_coverage_lower_bound": float(1.0 - 2.0 * selected_tail),
        "status": "finite_sample_order_statistic_interval",
        "assumptions": "iid continuous paired differences; independent outer replications; targets the population median, not the mean",
    }


def _bootstrap_location_statistics(
    values: np.ndarray,
    *,
    alpha: float,
    proportion_to_cut: float,
    bootstrap_reps: int,
    seed: int,
    chunk_size: int = 32,
) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    n = int(values.size)
    means = np.empty(bootstrap_reps, dtype=float)
    medians = np.empty(bootstrap_reps, dtype=float)
    trimmed = np.empty(bootstrap_reps, dtype=float)
    cursor = 0
    while cursor < bootstrap_reps:
        batch = min(chunk_size, bootstrap_reps - cursor)
        index = rng.integers(0, n, size=(batch, n))
        samples = values[index]
        means[cursor:cursor + batch] = np.mean(samples, axis=1)
        medians[cursor:cursor + batch] = np.median(samples, axis=1)
        trimmed[cursor:cursor + batch] = stats.trim_mean(samples, proportiontocut=proportion_to_cut, axis=1)
        cursor += batch
    return {
        "bootstrap_reps": int(bootstrap_reps),
        "seed": int(seed),
        "resampling_unit": "paired outer-replication differences; candidate and baseline remain paired",
        "mean_percentile_ci": _percentile_interval(means, alpha),
        "median_percentile_ci": _percentile_interval(medians, alpha),
        "trimmed_mean_percentile_ci": _percentile_interval(trimmed, alpha),
        "method": "ordinary paired-difference percentile bootstrap",
        "limitations": "fixed-horizon approximation; may be unstable for very small samples, extreme tails, or infinite-variance differences; does not create a confidence sequence",
    }


def summarize_paired_differences(
    differences: Any,
    *,
    alpha: float = 0.05,
    trim_proportion: float = 0.20,
    bootstrap_reps: int = 2_000,
    seed: int = 20261108,
) -> dict[str, Any]:
    """Summarize candidate-minus-baseline paired differences robustly.

    Negative values favour the candidate for loss metrics (CRPS and width).
    The sign test targets a zero median under independent paired differences;
    the order-statistic interval targets the population median. The trimmed
    mean and bootstrap intervals are separate descriptive/inferential targets.
    """
    x = _finite_1d(differences, "differences")
    if not math.isfinite(float(alpha)) or not 1e-12 <= float(alpha) <= 0.2:
        raise ValueError("alpha must be finite and between 1e-12 and 0.2")
    if not 0.0 <= float(trim_proportion) < 0.5:
        raise ValueError("trim_proportion must be in [0, 0.5)")
    if isinstance(bootstrap_reps, bool) or not isinstance(bootstrap_reps, int) or not BOOTSTRAP_MIN <= bootstrap_reps <= BOOTSTRAP_MAX:
        raise ValueError(f"bootstrap_reps must be an integer in [{BOOTSTRAP_MIN}, {BOOTSTRAP_MAX}]")
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed < 2**32:
        raise ValueError("seed must be an integer in [0, 2^32)")

    n = int(x.size)
    med = float(np.median(x))
    mad_raw = float(np.median(np.abs(x - med)))
    mad_scaled = 1.4826 * mad_raw
    cut = int(math.floor(n * float(trim_proportion)))
    ordered = np.sort(x)
    trimmed_sample = ordered[cut:n - cut] if cut else ordered
    trimmed_mean = float(np.mean(trimmed_sample))
    winsorized = x.copy()
    if cut:
        winsorized = np.clip(winsorized, ordered[cut], ordered[n - cut - 1])
    winsorized_mean = float(np.mean(winsorized))

    nonzero = x[x != 0.0]
    positive = int(np.sum(nonzero > 0.0))
    negative = int(np.sum(nonzero < 0.0))
    sign_n = int(nonzero.size)
    zero_count = int(n - sign_n)
    # The usual exact sign test for a zero median relies on a continuous
    # difference distribution (no atom at zero). With observed zero ties,
    # the conditional nonzero signs need not be equiprobable under a median
    # null, so withhold the p-value rather than silently changing the null.
    sign_available = zero_count == 0 and sign_n > 0
    sign_p = float(stats.binomtest(positive, sign_n, 0.5, alternative="two-sided").pvalue) if sign_available else None

    near_constant = bool(np.ptp(x) <= np.finfo(float).eps * max(1.0, float(np.max(np.abs(x)))))
    if n >= 8 and not near_constant:
        sample_skew = float(stats.skew(x, bias=False))
        excess_kurtosis = float(stats.kurtosis(x, fisher=True, bias=False))
        moment_diagnostic_status = "sample_moments_reported_as_screening_diagnostics"
    else:
        sample_skew = None
        excess_kurtosis = None
        moment_diagnostic_status = "not_reported_for_small_or_nearly_constant_sample"
    abs_median = float(np.median(np.abs(x)))
    abs_q99 = float(np.quantile(np.abs(x), 0.99))
    abs_tail_ratio = float(abs_q99 / abs_median) if abs_median > 0 else None
    max_abs_over_scaled_mad = float(np.max(np.abs(x - med)) / mad_scaled) if mad_scaled > 0 else None

    bootstrap = _bootstrap_location_statistics(
        x, alpha=float(alpha), proportion_to_cut=float(trim_proportion),
        bootstrap_reps=bootstrap_reps, seed=seed,
    )
    return {
        "n": n,
        "estimand_direction": "candidate_minus_baseline; negative favours candidate for loss metrics",
        "mean_difference": float(np.mean(x)),
        "mean_sample_sd": float(np.std(x, ddof=1)) if n > 1 else None,
        "mean_outer_mcse": float(np.std(x, ddof=1) / math.sqrt(n)) if n > 1 else None,
        "median_difference": med,
        "median_absolute_deviation_raw": mad_raw,
        "median_absolute_deviation_normal_scaled": mad_scaled,
        "trimmed_mean_difference": trimmed_mean,
        "trim_proportion_each_tail": float(trim_proportion),
        "winsorized_mean_difference": winsorized_mean,
        "sign_test": {
            "positive_count": positive,
            "negative_count": negative,
            "zero_count": zero_count,
            "nonzero_count": sign_n,
            "two_sided_exact_p_value_for_median_zero": sign_p,
            "status": "computed_exact_sign_test" if sign_available else "withheld_due_to_zero_differences_or_no_nonzero_pairs",
            "assumptions": "independent paired differences from a continuous distribution; under a zero-median null, positive and negative signs are equiprobable",
        },
        "median_order_statistic_ci": _exact_median_order_interval(x, float(alpha)),
        "bootstrap": bootstrap,
        "distribution_diagnostics": {
            "sample_skewness": sample_skew,
            "sample_excess_kurtosis": excess_kurtosis,
            "absolute_q99_to_absolute_median_ratio": abs_tail_ratio,
            "maximum_absolute_deviation_over_scaled_mad": max_abs_over_scaled_mad,
            "status": moment_diagnostic_status,
            "interpretation": "screening summaries only; they do not test or establish existence of finite moments",
        },
        "inference_scope": "paired outer-replication differences; mean, median and trimmed mean are distinct estimands",
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }


def _seed_for_endpoint(master_seed: int, endpoint: str) -> int:
    digest = sha256(f"{master_seed}|{endpoint}".encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big")


def compare_checkpoint_robustly(
    checkpoint: dict[str, Any],
    comparison_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run robust paired sensitivity summaries over a V4.38+ checkpoint."""
    cfg = comparison_config or {}
    allowed = {"baseline_method", "alpha", "metrics", "trim_proportion", "bootstrap_reps", "seed", "multiplicity_adjustment"}
    if not isinstance(cfg, dict) or set(cfg) - allowed:
        raise ValueError("comparison_config contains unsupported fields")
    baseline = cfg.get("baseline_method", "pcd_full")
    if baseline not in v436.METHODS:
        raise ValueError("baseline_method is not registered")
    alpha = float(cfg.get("alpha", 0.05))
    if not math.isfinite(alpha) or not 0.001 <= alpha <= 0.2:
        raise ValueError("alpha must be finite and between 0.001 and 0.2")
    metrics = cfg.get("metrics", ["crps", "interval_width"])
    if not isinstance(metrics, list) or not metrics or len(set(metrics)) != len(metrics) or any(x not in {"crps", "interval_width"} for x in metrics):
        raise ValueError("metrics must be a nonempty unique subset of crps and interval_width")
    trim = float(cfg.get("trim_proportion", 0.20))
    if not 0 <= trim < 0.5:
        raise ValueError("trim_proportion must be in [0, 0.5)")
    reps = cfg.get("bootstrap_reps", 2_000)
    seed = cfg.get("seed", 20261108)
    if isinstance(reps, bool) or not isinstance(reps, int) or not BOOTSTRAP_MIN <= reps <= BOOTSTRAP_MAX:
        raise ValueError(f"bootstrap_reps must be an integer in [{BOOTSTRAP_MIN}, {BOOTSTRAP_MAX}]")
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed < 2**32:
        raise ValueError("seed must be an integer in [0, 2^32)")

    states = checkpoint.get("scenario_states")
    if not isinstance(states, dict) or not states:
        raise ValueError("checkpoint contains no scenario states")
    campaign_cfg = v437.validate_design_campaign_config(v439._raw_campaign_config(checkpoint.get("configuration", {})))
    endpoint_count = 0
    for state in states.values():
        for method in v436.METHODS:
            if method != baseline:
                endpoint_count += sum(len(campaign_cfg["confidence_levels"]) if metric == "interval_width" else 1 for metric in metrics)
    if endpoint_count < 1:
        raise ValueError("no robust paired comparisons are available")
    adjusted_alpha = alpha / endpoint_count if cfg.get("multiplicity_adjustment", True) else alpha

    comparisons: list[dict[str, Any]] = []
    for scenario_id, state in sorted(states.items()):
        completed = int(state.get("completed_replications", 0))
        valid = int(state.get("valid_replications", 0))
        failures = int(state.get("failures", 0))
        complete = completed == int(campaign_cfg["outer_replications"])
        failure_free = failures == 0 and completed == valid
        for metric in metrics:
            levels: list[int | None] = [None] if metric == "crps" else list(campaign_cfg["confidence_levels"])
            for candidate_method in v436.METHODS:
                if candidate_method == baseline:
                    continue
                for level in levels:
                    if metric == "crps":
                        cand = _finite_1d(state.get("crps_scores", {}).get(candidate_method, []), f"{scenario_id}/{candidate_method}/crps")
                        base = _finite_1d(state.get("crps_scores", {}).get(baseline, []), f"{scenario_id}/{baseline}/crps")
                    else:
                        cand = _finite_1d(state.get("interval_widths", {}).get(candidate_method, {}).get(str(level), []), f"{scenario_id}/{candidate_method}/width/{level}")
                        base = _finite_1d(state.get("interval_widths", {}).get(baseline, {}).get(str(level), []), f"{scenario_id}/{baseline}/width/{level}")
                    if cand.size != base.size or cand.size != valid:
                        raise ValueError(f"paired values do not match valid replication count for {scenario_id}/{candidate_method}/{metric}/{level}")
                    endpoint_id = f"{scenario_id}|{metric}|{level}|{candidate_method}|{baseline}"
                    summary = summarize_paired_differences(
                        cand - base, alpha=adjusted_alpha, trim_proportion=trim,
                        bootstrap_reps=reps, seed=_seed_for_endpoint(seed, endpoint_id),
                    )
                    inferential_gate = failure_free and complete
                    sign_p = summary["sign_test"]["two_sided_exact_p_value_for_median_zero"]
                    sign_p_adjusted = (min(1.0, sign_p * endpoint_count) if cfg.get("multiplicity_adjustment", True) else sign_p) if sign_p is not None else None
                    median_ci = summary["median_order_statistic_ci"]
                    if not inferential_gate:
                        status = "descriptive_only_due_to_failures_or_incomplete_campaign"
                    elif median_ci.get("available") and median_ci["upper"] < 0:
                        status = "negative_population_median_supported_for_this_loss_difference"
                    elif median_ci.get("available") and median_ci["lower"] > 0:
                        status = "positive_population_median_supported_for_this_loss_difference"
                    else:
                        status = "median_direction_not_resolved_at_adjusted_confidence"
                    comparisons.append({
                        "scenario_id": scenario_id,
                        "metric": metric,
                        "confidence_level": level,
                        "candidate_method": candidate_method,
                        "baseline_method": baseline,
                        "candidate_minus_baseline": summary,
                        "family_comparison_count": endpoint_count,
                        "nominal_alpha": alpha,
                        "per_comparison_alpha": adjusted_alpha,
                        "multiplicity_adjustment": "Bonferroni" if cfg.get("multiplicity_adjustment", True) else "none",
                        "sign_test_p_value_bonferroni_adjusted": sign_p_adjusted,
                        "sign_test_rejects_median_zero_at_family_alpha": bool(inferential_gate and sign_p_adjusted is not None and sign_p_adjusted < alpha),
                        "inferential_gate_met": inferential_gate,
                        "campaign_complete": complete,
                        "outer_fit_failure_free": failure_free,
                        "completed_replications": completed,
                        "valid_replications": valid,
                        "failures": failures,
                        "robust_median_status": status,
                        "margin_based_superiority_or_noninferiority_claim": False,
                        "sequential_stopping_authorized": False,
                    })
    return {
        "schema": ROBUST_SCHEMA,
        "application_version": VERSION,
        "method_version": METHOD_VERSION,
        "baseline_method": baseline,
        "comparison_count": len(comparisons),
        "family_comparison_count": endpoint_count,
        "nominal_alpha": alpha,
        "per_comparison_alpha": adjusted_alpha,
        "metrics": metrics,
        "bootstrap_reps": reps,
        "trim_proportion": trim,
        "comparisons": comparisons,
        "inference_scope": "robust paired sensitivity analysis; median sign/order-statistic inference and fixed-horizon percentile bootstrap for mean/median/trimmed mean are distinct procedures and estimands",
        "sequential_scope": "no native sequential guarantee is asserted for CRPS or interval width; see the optional seqcomp R reference adapter for its documented asymptotic finite-variance comparison",
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }


def export_seqcomp_pair_stream(
    checkpoint: dict[str, Any],
    output_csv: str | Path,
    *,
    baseline_method: str = "pcd_full",
    metrics: tuple[str, ...] = ("crps", "interval_width"),
) -> dict[str, Any]:
    """Export aligned loss streams for optional R/seqcomp asymptotic CS checks."""
    if baseline_method not in v436.METHODS:
        raise ValueError("baseline_method is not registered")
    if not metrics or any(x not in {"crps", "interval_width"} for x in metrics):
        raise ValueError("metrics must contain crps and/or interval_width")
    campaign_cfg = v437.validate_design_campaign_config(v439._raw_campaign_config(checkpoint.get("configuration", {})))
    states = checkpoint.get("scenario_states")
    if not isinstance(states, dict) or not states:
        raise ValueError("checkpoint contains no scenario states")
    rows: list[dict[str, Any]] = []
    for scenario_id, state in sorted(states.items()):
        completed = int(state.get("completed_replications", 0))
        valid = int(state.get("valid_replications", 0))
        failures = int(state.get("failures", 0))
        complete = completed == int(campaign_cfg["outer_replications"]) and failures == 0 and completed == valid
        for metric in metrics:
            levels: list[int | None] = [None] if metric == "crps" else list(campaign_cfg["confidence_levels"])
            for candidate in v436.METHODS:
                if candidate == baseline_method:
                    continue
                for level in levels:
                    if metric == "crps":
                        candidate_values = _finite_1d(state.get("crps_scores", {}).get(candidate, []), f"{scenario_id}/{candidate}/crps")
                        baseline_values = _finite_1d(state.get("crps_scores", {}).get(baseline_method, []), f"{scenario_id}/{baseline_method}/crps")
                    else:
                        candidate_values = _finite_1d(state.get("interval_widths", {}).get(candidate, {}).get(str(level), []), f"{scenario_id}/{candidate}/width/{level}")
                        baseline_values = _finite_1d(state.get("interval_widths", {}).get(baseline_method, {}).get(str(level), []), f"{scenario_id}/{baseline_method}/width/{level}")
                    if candidate_values.size != baseline_values.size or candidate_values.size != valid:
                        raise ValueError("candidate and baseline loss streams are not aligned with valid_replications")
                    for index, (cand, base) in enumerate(zip(candidate_values, baseline_values), start=1):
                        rows.append({
                            "scenario_id": scenario_id,
                            "metric": metric,
                            "confidence_level": "" if level is None else level,
                            "candidate_method": candidate,
                            "baseline_method": baseline_method,
                            "replication_index": index,
                            "candidate_loss": float(cand),
                            "baseline_loss": float(base),
                            "campaign_complete": int(complete),
                            "outer_fit_failures": failures,
                            "configured_outer_replications": int(campaign_cfg["outer_replications"]),
                        })
    path = Path(output_csv).expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = list(rows[0]) if rows else []
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    return {
        "schema": SEQCOMP_EXPORT_SCHEMA,
        "path": str(path),
        "row_count": len(rows),
        "endpoint_count": len({(r['scenario_id'], r['metric'], r['confidence_level'], r['candidate_method'], r['baseline_method']) for r in rows}),
        "orientation_note": "R adapter negates losses so higher positively-oriented seqcomp scores favour the candidate",
        "campaign_complete_endpoints": int(sum(int(r["campaign_complete"]) for r in rows)),
        "synthetic_only": True,
    }
