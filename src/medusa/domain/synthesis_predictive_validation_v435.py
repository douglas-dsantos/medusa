"""V4.35 resumable predictive calibration, CRPS and robustness campaigns."""
from __future__ import annotations

from hashlib import sha256
import json
import os
from math import isfinite, sqrt
from pathlib import Path
from typing import Any

import numpy as np
from scipy.special import ndtr
from scipy.stats import skewnorm, t, norm
from scipy.optimize import brentq

from medusa.domain.synthesis_predictive_edgington import (
    _coverage_distribution_summary,
    _reml_tau2_and_mu,
    run_edgington_predictive_distribution,
)
from medusa.domain.synthesis_predictive_bootstrap import run_nagashima_prediction_interval

METHODS = (
    "nagashima_parametric_bootstrap",
    "pcd_full",
    "pcd_fixed",
    "hts_dl_t_k_minus_2",
    "partlett_riley_reml_hk_t_k_minus_2",
)
DISTRIBUTIONS = ("normal", "skew_normal", "uniform", "bimodal", "student_t3", "student_t5", "contaminated_normal")
LEVELS = (90, 95, 99)

ASSUMPTIONS = {
    "one_effect_per_independent_study": True,
    "within_study_variances_treated_as_known": True,
    "normal_within_study_sampling_error_assumption": True,
    "normal_random_effects_assumption": True,
}


def _seed32(*parts: Any) -> int:
    raw = "|".join(str(x) for x in parts).encode("utf-8")
    return int.from_bytes(sha256(raw).digest()[:4], "big")


def _draw_random_effects(distribution: str, size: int, rng: np.random.Generator) -> np.ndarray:
    """Draw zero-mean, unit-variance study effects under the declared DGP."""
    if distribution == "normal":
        return rng.normal(size=size)
    if distribution == "skew_normal":
        shape = 6.0
        delta = shape / sqrt(1.0 + shape * shape)
        mean = delta * sqrt(2.0 / np.pi)
        sd = sqrt(1.0 - 2.0 * delta * delta / np.pi)
        return (skewnorm.rvs(shape, size=size, random_state=rng) - mean) / sd
    if distribution == "uniform":
        return rng.uniform(-sqrt(3.0), sqrt(3.0), size=size)
    if distribution == "bimodal":
        component = rng.choice(np.array([-0.8, 0.8]), size=size)
        return component + 0.6 * rng.normal(size=size)
    if distribution == "student_t3":
        return rng.standard_t(df=3, size=size) / sqrt(3.0)
    if distribution == "student_t5":
        return rng.standard_t(df=5, size=size) / sqrt(5.0 / 3.0)
    if distribution == "contaminated_normal":
        contaminated = rng.random(size=size) < 0.05
        draws = rng.normal(size=size)
        draws[contaminated] = rng.normal(scale=5.0, size=int(np.sum(contaminated)))
        return draws / sqrt(2.2)
    raise ValueError(f"unsupported random-effect distribution: {distribution}")


def _random_effect_cdf(value: float | np.ndarray, distribution: str) -> np.ndarray:
    x = np.asarray(value, dtype=float)
    if distribution == "normal":
        return ndtr(x)
    if distribution == "skew_normal":
        shape = 6.0
        delta = shape / sqrt(1.0 + shape * shape)
        mean = delta * sqrt(2.0 / np.pi)
        sd = sqrt(1.0 - 2.0 * delta * delta / np.pi)
        return skewnorm.cdf(x * sd + mean, shape)
    if distribution == "uniform":
        return np.clip((x + sqrt(3.0)) / (2.0 * sqrt(3.0)), 0.0, 1.0)
    if distribution == "bimodal":
        return 0.5 * ndtr((x - 0.8) / 0.6) + 0.5 * ndtr((x + 0.8) / 0.6)
    if distribution == "student_t3":
        return t.cdf(x * sqrt(3.0), df=3)
    if distribution == "student_t5":
        return t.cdf(x * sqrt(5.0 / 3.0), df=5)
    if distribution == "contaminated_normal":
        scale = sqrt(2.2)
        return 0.95 * ndtr(x * scale) + 0.05 * ndtr(x * scale / 5.0)
    raise ValueError(f"unsupported random-effect distribution: {distribution}")


def _random_effect_quantile(probability: float, distribution: str) -> float:
    """Quantile of the standardized true-effect DGP used for width normalization."""
    p = float(probability)
    if not 0.0 < p < 1.0:
        raise ValueError("probability must be strictly between zero and one")
    if distribution == "normal":
        return float(norm.ppf(p))
    if distribution == "skew_normal":
        shape = 6.0
        delta = shape / sqrt(1.0 + shape * shape)
        mean = delta * sqrt(2.0 / np.pi)
        sd = sqrt(1.0 - 2.0 * delta * delta / np.pi)
        return float((skewnorm.ppf(p, shape) - mean) / sd)
    if distribution == "uniform":
        return float((2.0 * p - 1.0) * sqrt(3.0))
    if distribution == "bimodal":
        return float(brentq(lambda z: float(_random_effect_cdf(z, distribution)) - p,
                            -12.0, 12.0))
    if distribution == "student_t3":
        return float(t.ppf(p, df=3) / sqrt(3.0))
    if distribution == "student_t5":
        return float(t.ppf(p, df=5) / sqrt(5.0 / 3.0))
    if distribution == "contaminated_normal":
        return float(brentq(lambda z: float(_random_effect_cdf(z, distribution)) - p,
                            -15.0, 15.0))
    raise ValueError(f"unsupported random-effect distribution: {distribution}")


def _oracle_predictive_width(distribution: str, true_tau_squared: float, level: int) -> float:
    if true_tau_squared <= 0.0:
        return 0.0
    alpha = 1.0 - float(level) / 100.0
    lo = _random_effect_quantile(alpha / 2.0, distribution)
    hi = _random_effect_quantile(1.0 - alpha / 2.0, distribution)
    return float(sqrt(true_tau_squared) * (hi - lo))


def _empirical_crps(forecast_samples: np.ndarray, observations: np.ndarray) -> tuple[float, float]:
    """Mean empirical-distribution CRPS and target-Monte-Carlo SE.

    For sorted ensemble values x_(i), the half pairwise absolute-distance
    expectation is computed from prefix sums. The empirical forecast uses the
    M² denominator (not the fair finite-ensemble U-statistic correction).
    """
    x = np.asarray(forecast_samples, dtype=float)
    y = np.asarray(observations, dtype=float)
    if x.ndim != 1 or y.ndim != 1 or len(x) < 2 or len(y) < 2:
        raise ValueError("CRPS requires at least two one-dimensional forecast and target draws")
    if not np.all(np.isfinite(x)) or not np.all(np.isfinite(y)):
        raise ValueError("CRPS inputs must be finite")
    ordered = np.sort(x)
    m = len(ordered)
    coefficients = 2.0 * np.arange(1, m + 1, dtype=float) - m - 1.0
    half_pairwise = float(np.dot(coefficients, ordered) / (m * m))
    prefix = np.concatenate(([0.0], np.cumsum(ordered)))
    positions = np.searchsorted(ordered, y, side="left")
    absolute_sum = (
        y * positions - prefix[positions]
        + (prefix[m] - prefix[positions]) - y * (m - positions)
    )
    scores = absolute_sum / m - half_pairwise
    if float(np.min(scores)) < -1e-10:
        raise ArithmeticError("empirical CRPS calculation produced a material negative score")
    scores = np.maximum(scores, 0.0)  # clip only floating-point roundoff
    mean = float(np.mean(scores))
    mcse = float(np.std(scores, ddof=1) / sqrt(len(scores))) if len(scores) > 1 else None
    return mean, mcse


def _score_summary(values: list[float]) -> dict[str, Any]:
    a = np.asarray(values, dtype=float)
    if a.ndim != 1 or len(a) == 0 or not np.all(np.isfinite(a)):
        return {"outer_datasets": 0}
    sd = float(np.std(a, ddof=1)) if len(a) > 1 else 0.0
    return {
        "outer_datasets": int(len(a)),
        "mean_crps": float(np.mean(a)),
        "standard_deviation_across_datasets": sd,
        "outer_monte_carlo_se": float(sd / sqrt(len(a))) if len(a) > 1 else None,
        "quantiles": {str(q): float(v) for q, v in zip(
            [0.05, 0.25, 0.50, 0.75, 0.95], np.quantile(a, [0.05, 0.25, 0.50, 0.75, 0.95]))},
    }


def _paired_crps_comparisons(scores: dict[str, list[float]], baseline: str = "pcd_full") -> dict[str, Any]:
    if baseline not in scores:
        return {}
    base = np.asarray(scores[baseline], dtype=float)
    output: dict[str, Any] = {}
    for method, values in scores.items():
        candidate = np.asarray(values, dtype=float)
        n = min(len(base), len(candidate))
        if n < 2:
            output[method] = {"paired_datasets": n, "status": "insufficient_data"}
            continue
        delta = candidate[:n] - base[:n]
        sd = float(np.std(delta, ddof=1))
        se_delta = sd / sqrt(n)
        mean_delta = float(np.mean(delta))
        output[method] = {
            "paired_datasets": n,
            "baseline_method": baseline,
            "mean_crps_difference_vs_baseline": mean_delta,
            "paired_monte_carlo_se": float(se_delta),
            "normal_approximation_95_percent_interval": [
                float(mean_delta - 1.96 * se_delta), float(mean_delta + 1.96 * se_delta)
            ],
            "direction": "lower_crps_is_better; negative_difference_favors_candidate",
            "multiplicity_adjustment": "none; descriptive paired comparisons only",
        }
    return output

def _conditional_coverage(lower: float, upper: float, true_mu: float,
                          true_tau_squared: float, distribution: str) -> float:
    if true_tau_squared <= 0.0:
        return float(lower <= true_mu <= upper)
    scale = sqrt(true_tau_squared)
    cdf_upper = float(_random_effect_cdf((upper - true_mu) / scale, distribution))
    cdf_lower = float(_random_effect_cdf((lower - true_mu) / scale, distribution))
    return float(np.clip(cdf_upper - cdf_lower, 0.0, 1.0))


def _dl_tau2(y: np.ndarray, variances: np.ndarray) -> float:
    """DerSimonian-Laird moment estimate, truncated at zero."""
    fixed_weights = 1.0 / variances
    weight_sum = float(np.sum(fixed_weights))
    q = float(np.dot(fixed_weights, (y - np.dot(fixed_weights, y) / weight_sum) ** 2))
    c_value = weight_sum - float(np.dot(fixed_weights, fixed_weights)) / weight_sum
    if c_value <= 0.0:
        raise ArithmeticError("DerSimonian-Laird denominator is non-positive")
    return max(0.0, (q - (len(y) - 1)) / c_value)


def _classical_prediction_intervals(y: np.ndarray, variances: np.ndarray,
                                    levels: list[int], *, predictive_draws: int = 0,
                                    rng: np.random.Generator | None = None) -> dict[str, dict[str, Any]]:
    """Official HTS (DL) and Partlett-Riley/HK (REML) prediction intervals."""
    k = len(y)
    if k < 3:
        raise ValueError("HTS and Partlett-Riley prediction intervals require at least 3 studies")

    # Higgins-Thompson-Spiegelhalter: DL tau², conventional variance of mu,
    # and t_(K-2) reference distribution.
    tau2_dl = _dl_tau2(y, variances)
    weights_dl = 1.0 / (variances + tau2_dl)
    weight_sum_dl = float(np.sum(weights_dl))
    mu_dl = float(np.dot(weights_dl, y) / weight_sum_dl)
    se_mu_dl_sq = 1.0 / weight_sum_dl
    se_pred_dl = sqrt(max(tau2_dl + se_mu_dl_sq, 0.0))

    # Partlett-Riley/HK: REML tau² and Hartung-Knapp variance estimator,
    # also using t_(K-2). The t_(K-1) variant is deliberately not labelled HTS.
    tau2_reml, mu_reml, _ = _reml_tau2_and_mu(y, variances)
    weights_reml = 1.0 / (variances + tau2_reml)
    weight_sum_reml = float(np.sum(weights_reml))
    residuals = y - mu_reml
    se_hk2 = float(np.sum((weights_reml / weight_sum_reml) * residuals**2) / (k - 1))
    se_hk = sqrt(max(se_hk2, 0.0))
    se_pred_hk = sqrt(max(tau2_reml + se_hk2, 0.0))

    result: dict[str, dict[str, float]] = {}
    for level in levels:
        critical = float(t.ppf(0.5 + level / 200.0, k - 2))
        half_hts = critical * se_pred_dl
        half_hk = critical * se_pred_hk
        result[f"hts_dl_t_k_minus_2:{level}"] = {
            "lower": float(mu_dl - half_hts), "upper": float(mu_dl + half_hts),
            "width": float(2.0 * half_hts), "tau_squared_dl": float(tau2_dl),
            "variance_of_mean": float(se_mu_dl_sq), "degrees_of_freedom": float(k - 2),
        }
        result[f"partlett_riley_reml_hk_t_k_minus_2:{level}"] = {
            "lower": float(mu_reml - half_hk), "upper": float(mu_reml + half_hk),
            "width": float(2.0 * half_hk), "tau_squared_reml": float(tau2_reml),
            "hartung_knapp_se": float(se_hk), "degrees_of_freedom": float(k - 2),
        }
    if predictive_draws:
        if predictive_draws < 2 or rng is None:
            raise ValueError("predictive_draws >= 2 and a random generator are required")
        result["hts_predictive_samples"] = (
            mu_dl + rng.standard_t(df=k - 2, size=predictive_draws) * se_pred_dl
        )
        result["partlett_riley_hk_predictive_samples"] = (
            mu_reml + rng.standard_t(df=k - 2, size=predictive_draws) * se_pred_hk
        )
    return result

def validate_predictive_campaign_config(config: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = {} if config is None else config
    if not isinstance(cfg, dict):
        raise ValueError("campaign config must be an object")
    allowed = {
        "study_counts", "true_tau_squared_values", "random_effect_distributions",
        "true_mu", "outer_replications", "replications_per_batch",
        "pcd_predictive_draws", "nagashima_bootstrap_draws", "nagashima_grid_size",
        "confidence_levels", "seed", "score_target_draws",
    }
    extra = sorted(set(cfg) - allowed)
    if extra:
        raise ValueError(f"unsupported campaign fields: {', '.join(extra)}")
    study_counts = cfg.get("study_counts", [3, 5, 10])
    if (not isinstance(study_counts, list) or not study_counts or
            any(isinstance(x, bool) or not isinstance(x, int) or not 3 <= x <= 50 for x in study_counts) or
            len(set(study_counts)) != len(study_counts)):
        raise ValueError("study_counts must be unique integers between 3 and 50")
    tau_values = cfg.get("true_tau_squared_values", [0.0, 0.2, 1.0])
    if (not isinstance(tau_values, list) or not tau_values or
            any(isinstance(x, bool) or not isinstance(x, (int, float)) or not isfinite(float(x)) or not 0 <= float(x) <= 5 for x in tau_values) or
            len({float(x) for x in tau_values}) != len(tau_values)):
        raise ValueError("true_tau_squared_values must be unique finite values between 0 and 5")
    tau_values = [float(x) for x in tau_values]
    distributions = cfg.get("random_effect_distributions", ["normal", "skew_normal", "uniform", "bimodal"])
    if (not isinstance(distributions, list) or not distributions or
            any(x not in DISTRIBUTIONS for x in distributions) or len(set(distributions)) != len(distributions)):
        raise ValueError(f"random_effect_distributions must be unique values from {list(DISTRIBUTIONS)}")
    true_mu = cfg.get("true_mu", 0.0)
    if isinstance(true_mu, bool) or not isinstance(true_mu, (int, float)) or not isfinite(float(true_mu)):
        raise ValueError("true_mu must be finite")
    outer = cfg.get("outer_replications", 1000)
    if isinstance(outer, bool) or not isinstance(outer, int) or not 10 <= outer <= 100_000:
        raise ValueError("outer_replications must be an integer between 10 and 100,000")
    batch = cfg.get("replications_per_batch", 10)
    if isinstance(batch, bool) or not isinstance(batch, int) or not 1 <= batch <= 250:
        raise ValueError("replications_per_batch must be an integer between 1 and 250")
    pcd_draws = cfg.get("pcd_predictive_draws", 2000)
    if isinstance(pcd_draws, bool) or not isinstance(pcd_draws, int) or not 1000 <= pcd_draws <= 20_000:
        raise ValueError("pcd_predictive_draws must be an integer between 1,000 and 20,000")
    boot_draws = cfg.get("nagashima_bootstrap_draws", 2000)
    if isinstance(boot_draws, bool) or not isinstance(boot_draws, int) or not 1000 <= boot_draws <= 100_000:
        raise ValueError("nagashima_bootstrap_draws must be an integer between 1,000 and 100,000")
    grid = cfg.get("nagashima_grid_size", 41)
    if isinstance(grid, bool) or not isinstance(grid, int) or not 25 <= grid <= 201:
        raise ValueError("nagashima_grid_size must be an integer between 25 and 201")
    levels = cfg.get("confidence_levels", [95])
    if (not isinstance(levels, list) or not levels or
            any(isinstance(x, bool) or not isinstance(x, int) or x not in LEVELS for x in levels) or
            len(set(levels)) != len(levels)):
        raise ValueError(f"confidence_levels must be unique values from {list(LEVELS)}")
    seed = cfg.get("seed", 20261115)
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= 2**32 - 1:
        raise ValueError("seed must be an integer between 0 and 2^32-1")
    score_targets = cfg.get("score_target_draws", 256)
    if isinstance(score_targets, bool) or not isinstance(score_targets, int) or not 64 <= score_targets <= 5000:
        raise ValueError("score_target_draws must be an integer between 64 and 5,000")
    scenario_count = len(study_counts) * len(tau_values) * len(distributions)
    work_units_per_outer_dataset = 2 * pcd_draws + boot_draws + 5 * score_targets
    work_units_per_batch = scenario_count * batch * work_units_per_outer_dataset
    if work_units_per_batch > 5_000_000:
        raise ValueError(
            "estimated predictive work per batch exceeds 5,000,000 draw-units; "
            "reduce replications_per_batch or internal draw counts"
        )
    return {
        "study_counts": study_counts,
        "true_tau_squared_values": tau_values,
        "random_effect_distributions": distributions,
        "true_mu": float(true_mu),
        "outer_replications": outer,
        "replications_per_batch": batch,
        "pcd_predictive_draws": pcd_draws,
        "nagashima_bootstrap_draws": boot_draws,
        "nagashima_grid_size": grid,
        "confidence_levels": levels,
        "seed": seed,
        "score_target_draws": score_targets,
        "scenario_count": scenario_count,
        "total_requested_outer_datasets": scenario_count * outer,
        "estimated_predictive_draw_units_per_outer_dataset": work_units_per_outer_dataset,
        "estimated_predictive_draw_units_per_batch": work_units_per_batch,
        "estimated_predictive_draw_units_total": scenario_count * outer * work_units_per_outer_dataset,
    }


def _scenario_definitions(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    scenarios = []
    for k in cfg["study_counts"]:
        for tau2 in cfg["true_tau_squared_values"]:
            for distribution in cfg["random_effect_distributions"]:
                scenario_id = f"k{k}_tau2_{tau2:g}_{distribution}"
                scenarios.append({
                    "scenario_id": scenario_id,
                    "study_count": k,
                    "true_tau_squared": tau2,
                    "random_effect_distribution": distribution,
                    "scenario_seed": _seed32("MEDUSA-V4.35.0", cfg["seed"], scenario_id),
                    "analysis_random_effect_model": "normal",
                    "generating_distribution_matches_analysis_model": distribution == "normal",
                    "misspecification_stress_test": distribution != "normal",
                })
    return scenarios


def _new_scenario_state(scenario: dict[str, Any]) -> dict[str, Any]:
    return {
        **scenario,
        "completed_replications": 0,
        "valid_replications": 0,
        "failures": 0,
        "failure_types": {},
        "conditional_coverages": {method: {str(level): [] for level in LEVELS} for method in METHODS},
        "interval_widths": {method: {str(level): [] for level in LEVELS} for method in METHODS},
        "crps_scores": {method: [] for method in METHODS},
        "crps_target_mcse": {method: [] for method in METHODS},
        "status": "pending",
    }


def _evaluate_one_dataset(y: np.ndarray, se: np.ndarray, scenario: dict[str, Any],
                          cfg: dict[str, Any], replication_seed: int) -> tuple[
                              dict[str, dict[str, float]], dict[str, dict[str, float]],
                              dict[str, float], dict[str, float]]:
    rng = np.random.default_rng(replication_seed)
    provenance = {
        "dataset_class": "synthetic",
        "generator": "medusa.v435.predictive_validation.generator.v1",
        "seed": replication_seed,
        "scenario_id": scenario["scenario_id"],
    }
    pcd = run_edgington_predictive_distribution(
        y, se, draws=cfg["pcd_predictive_draws"], confidence_levels=cfg["confidence_levels"],
        seed=int(rng.integers(0, 2**32 - 1)),
        batch_size=min(5000, cfg["pcd_predictive_draws"]),
        design_assumptions=ASSUMPTIONS, synthetic_provenance=provenance,
        include_predictive_samples=True,
    )
    nagashima = run_nagashima_prediction_interval(
        y, se, bootstrap_draws=cfg["nagashima_bootstrap_draws"],
        confidence_levels=cfg["confidence_levels"],
        seed=int(rng.integers(0, 2**32 - 1)), grid_size=cfg["nagashima_grid_size"],
        design_assumptions=ASSUMPTIONS, synthetic_provenance=provenance,
        include_predictive_samples=True,
    )
    variances = se * se
    score_rng = np.random.default_rng(_seed32("MEDUSA-V4.35.0-score", replication_seed))
    classical = _classical_prediction_intervals(
        y, variances, cfg["confidence_levels"],
        predictive_draws=cfg["pcd_predictive_draws"], rng=score_rng,
    )

    intervals: dict[str, dict[str, Any]] = {
        "nagashima_parametric_bootstrap": nagashima["predictive_distribution"]["intervals"],
        "pcd_full": pcd["predictive_distributions"]["pcd_full"]["intervals"],
        "pcd_fixed": pcd["predictive_distributions"]["pcd_fixed"]["intervals"],
        "hts_dl_t_k_minus_2": {},
        "partlett_riley_reml_hk_t_k_minus_2": {},
    }
    for level in cfg["confidence_levels"]:
        intervals["hts_dl_t_k_minus_2"][str(level)] = classical[f"hts_dl_t_k_minus_2:{level}"]
        intervals["partlett_riley_reml_hk_t_k_minus_2"][str(level)] = classical[f"partlett_riley_reml_hk_t_k_minus_2:{level}"]

    forecast_samples = {
        "nagashima_parametric_bootstrap": np.asarray(nagashima["predictive_distribution"]["samples"], dtype=float),
        "pcd_full": np.asarray(pcd["predictive_distributions"]["pcd_full"]["samples"], dtype=float),
        "pcd_fixed": np.asarray(pcd["predictive_distributions"]["pcd_fixed"]["samples"], dtype=float),
        "hts_dl_t_k_minus_2": np.asarray(classical["hts_predictive_samples"], dtype=float),
        "partlett_riley_reml_hk_t_k_minus_2": np.asarray(classical["partlett_riley_hk_predictive_samples"], dtype=float),
    }
    target_rng = np.random.default_rng(_seed32("MEDUSA-V4.35.0-future-targets", replication_seed))
    future_effects = cfg["true_mu"] + sqrt(scenario["true_tau_squared"]) * _draw_random_effects(
        scenario["random_effect_distribution"], cfg["score_target_draws"], target_rng
    )

    coverage: dict[str, dict[str, float]] = {method: {} for method in METHODS}
    widths: dict[str, dict[str, float]] = {method: {} for method in METHODS}
    crps: dict[str, float] = {}
    target_mcse: dict[str, float] = {}
    for method in METHODS:
        for level in cfg["confidence_levels"]:
            item = intervals[method][str(level)]
            coverage[method][str(level)] = _conditional_coverage(
                item["lower"], item["upper"], cfg["true_mu"],
                scenario["true_tau_squared"], scenario["random_effect_distribution"],
            )
            widths[method][str(level)] = float(item["upper"] - item["lower"])
        crps[method], target_mcse[method] = _empirical_crps(forecast_samples[method], future_effects)
    return coverage, widths, crps, target_mcse

def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    serialized = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    with temporary.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(serialized)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def run_predictive_validation_campaign(
    config: dict[str, Any] | None,
    checkpoint_path: str | Path,
    *,
    max_batches: int = 1,
) -> dict[str, Any]:
    """Run/restart a synthetic campaign, persisting after every batch.

    The per-replication seed is derived from scenario and replication index,
    so a stopped campaign resumes reproducibly without depending on RNG state.
    """
    cfg = validate_predictive_campaign_config(config)
    if isinstance(max_batches, bool) or not isinstance(max_batches, int) or not 1 <= max_batches <= 10_000:
        raise ValueError("max_batches must be an integer between 1 and 10,000")
    path = Path(checkpoint_path).expanduser().resolve()
    config_digest = sha256(json.dumps(cfg, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    if path.exists():
        checkpoint = json.loads(path.read_text(encoding="utf-8"))
        if checkpoint.get("schema") != "medusa.v435.predictive-validation-campaign.v1":
            raise ValueError("checkpoint schema is not a MEDUSA V4.35 campaign")
        if checkpoint.get("configuration_sha256") != config_digest:
            raise ValueError("checkpoint configuration differs; use a new checkpoint path")
        states = checkpoint["scenario_states"]
    else:
        scenarios = _scenario_definitions(cfg)
        states = {s["scenario_id"]: _new_scenario_state(s) for s in scenarios}
        checkpoint = {
            "schema": "medusa.v435.predictive-validation-campaign.v1",
            "application_version": "4.35.0",
            "method_version": "1.1.0",
            "configuration": cfg,
            "configuration_sha256": config_digest,
            "scenario_states": states,
            "synthetic_only": True,
            "clinical_use_authorized": False,
            "production_pooling_authorized": False,
            "checkpoint_semantics": "atomic JSON checkpoint after each scenario batch and after each full sweep; deterministic seed per scenario and replication; a single campaign runner is required",
            "checkpoint_flush_policy": "after_each_scenario_batch",
            "checkpoint_flushes_total": 0,
            "method_comparison": list(METHODS),
            "proper_scoring_rule": "empirical-distribution CRPS; lower is better; target expectation is Monte Carlo approximated",
            "crps_baseline_method": "pcd_full",
            "interpretation": (
                "Nonnormal distributions are deliberate misspecification stress tests: all intervals are fitted using "
                "normal-random-effects working assumptions, while coverage is computed under each declared true DGP."
            ),
            "synthetic_data_generation": {
                "within_study_sampling_errors": "independent normal with fixed, known standard errors",
                "standard_error_design": "linearly spaced from 0.22 to 0.72 across studies",
                "random_effect_variance": "true_tau_squared",
                "random_effect_distributions": list(DISTRIBUTIONS),
            },
        }

    batches_run = 0
    for _ in range(max_batches):
        any_work = False
        for scenario_id, state in states.items():
            start = int(state["completed_replications"])
            if start >= cfg["outer_replications"]:
                state["status"] = "complete_with_failures" if state["failures"] else "complete"
                continue
            any_work = True
            stop = min(cfg["outer_replications"], start + cfg["replications_per_batch"])
            k = int(state["study_count"])
            tau2 = float(state["true_tau_squared"])
            se = np.linspace(0.22, 0.72, k, dtype=float)
            for replication_index in range(start, stop):
                replication_seed = _seed32("MEDUSA-V4.35.0-rep", state["scenario_seed"], replication_index)
                rng = np.random.default_rng(replication_seed)
                random_effects = _draw_random_effects(state["random_effect_distribution"], k, rng)
                y = cfg["true_mu"] + sqrt(tau2) * random_effects + se * rng.normal(size=k)
                try:
                    coverage, widths, crps, target_mcse = _evaluate_one_dataset(y, se, state, cfg, replication_seed)
                    for method in METHODS:
                        state["crps_scores"][method].append(crps[method])
                        state["crps_target_mcse"][method].append(target_mcse[method])
                        for level in cfg["confidence_levels"]:
                            key = str(level)
                            state["conditional_coverages"][method][key].append(coverage[method][key])
                            state["interval_widths"][method][key].append(widths[method][key])
                    state["valid_replications"] += 1
                except (ValueError, ArithmeticError, FloatingPointError, np.linalg.LinAlgError) as exc:
                    state["failures"] += 1
                    label = type(exc).__name__
                    state["failure_types"][label] = state["failure_types"].get(label, 0) + 1
                state["completed_replications"] = replication_index + 1
            state["status"] = "complete_with_failures" if state["completed_replications"] == cfg["outer_replications"] and state["failures"] else (
                "complete" if state["completed_replications"] == cfg["outer_replications"] else "in_progress"
            )
            # Persist every scenario chunk: interruption while later scenarios run
            # no longer discards completed scenarios from the current sweep.
            checkpoint["scenario_states"] = states
            checkpoint["checkpoint_flushes_total"] = int(checkpoint.get("checkpoint_flushes_total", 0)) + 1
            checkpoint["status"] = "complete" if all(
                item["completed_replications"] >= cfg["outer_replications"] for item in states.values()
            ) else "in_progress"
            _atomic_write_json(path, checkpoint)
        if not any_work:
            break
        batches_run += 1
        checkpoint["scenario_states"] = states
        checkpoint["batches_run_total"] = int(checkpoint.get("batches_run_total", 0)) + 1
        checkpoint["checkpoint_flushes_total"] = int(checkpoint.get("checkpoint_flushes_total", 0)) + 1
        checkpoint["status"] = "complete" if all(
            s["completed_replications"] >= cfg["outer_replications"] for s in states.values()
        ) else "in_progress"
        _atomic_write_json(path, checkpoint)

    summaries: dict[str, Any] = {}
    for scenario_id, state in states.items():
        method_summaries: dict[str, Any] = {}
        for method in METHODS:
            method_summaries[method] = {}
            for level in cfg["confidence_levels"]:
                key = str(level)
                coverages = state["conditional_coverages"][method][key]
                method_summaries[method][key] = {
                    **(_coverage_distribution_summary(coverages, level / 100.0) if coverages else {}),
                    "mean_interval_width": float(np.mean(state["interval_widths"][method][key])) if coverages else None,
                }
        crps_summary = {
            method: {
                **_score_summary(state["crps_scores"][method]),
                "mean_within_dataset_target_mcse": (
                    float(np.mean(state["crps_target_mcse"][method]))
                    if state["crps_target_mcse"][method] else None
                ),
            }
            for method in METHODS
        }
        paired_crps = _paired_crps_comparisons(state["crps_scores"])
        normalized_widths: dict[str, Any] = {}
        for method in METHODS:
            normalized_widths[method] = {}
            for level in cfg["confidence_levels"]:
                widths = state["interval_widths"][method][str(level)]
                oracle_width = _oracle_predictive_width(
                    state["random_effect_distribution"], state["true_tau_squared"], level
                )
                normalized_widths[method][str(level)] = {
                    "oracle_true_effect_distribution_interval_width": oracle_width,
                    "mean_observed_interval_width": float(np.mean(widths)) if widths else None,
                    "mean_width_relative_to_oracle": (
                        float(np.mean(widths) / oracle_width) if widths and oracle_width > 0 else None
                    ),
                    "undefined_when_true_tau_squared_is_zero": bool(oracle_width == 0.0),
                }
        summaries[scenario_id] = {
            "scenario": {k: state[k] for k in ("study_count", "true_tau_squared", "random_effect_distribution", "scenario_seed",
                                     "analysis_random_effect_model", "generating_distribution_matches_analysis_model",
                                     "misspecification_stress_test")},
            "completed_replications": state["completed_replications"],
            "valid_replications": state["valid_replications"],
            "failures": state["failures"],
            "failure_types": state["failure_types"],
            "status": state["status"],
            "conditional_coverage_distribution_by_method_and_level": method_summaries,
            "proper_predictive_score_crps_by_method": crps_summary,
            "paired_crps_differences_vs_pcd_full": paired_crps,
            "interval_width_relative_to_oracle_true_effect_distribution": normalized_widths,
        }
    total_completed = sum(int(s["completed_replications"]) for s in states.values())
    total_valid = sum(int(s["valid_replications"]) for s in states.values())
    total_failures = sum(int(s["failures"]) for s in states.values())
    checkpoint["summary"] = {
        "scenarios": summaries,
        "scenario_count": len(states),
        "total_completed_replications": total_completed,
        "total_valid_replications": total_valid,
        "total_failures": total_failures,
        "max_batches_this_invocation": max_batches,
        "batches_run_this_invocation": batches_run,
        "status": checkpoint.get("status", "in_progress"),
        "interpretation": "synthetic method-comparison pilot/campaign; coverage is conditional on a specified data-generating model; CRPS assesses the full predictive distribution; neither establishes clinical validity",
    }
    _atomic_write_json(path, checkpoint)
    return checkpoint
