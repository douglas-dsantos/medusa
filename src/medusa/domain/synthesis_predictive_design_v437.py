"""V4.37 design-variable two-arm simulation and predictive-interval benchmark.

The generator follows the published two-arm mean-difference structure: study
sample sizes are specified, arm sample variances are chi-square draws, observed
standard errors are computed from those sample variances, and observed effects
are generated using the theoretical sampling variance. All outputs are synthetic.
"""
from __future__ import annotations

from hashlib import sha256
import json
import os
from math import isfinite, pi, sqrt
from pathlib import Path
from typing import Any

import numpy as np
from scipy.optimize import brentq
from scipy.stats import norm, skewnorm

from medusa.domain.synthesis_predictive_validation_v436 import (
    METHODS,
    METHOD_LABELS,
    _classical_prediction_intervals,
    _empirical_crps,
    _paired_crps_comparisons,
    _randomized_rank_pit_by_case,
    _rank_pit_dataset_diagnostics,
    _score_summary,
    _seed32,
)
from medusa.domain.synthesis_predictive_edgington import (
    _coverage_distribution_summary,
    run_edgington_predictive_distribution,
)
from medusa.domain.synthesis_predictive_bootstrap import run_nagashima_prediction_interval

VERSION = "4.38.0"
METHOD_VERSION = "1.1.0"
SAMPLE_SIZE_DESIGNS = (
    "balanced_30", "balanced_50", "balanced_100", "balanced_200",
    "balanced_500", "balanced_1000", "balanced_2000", "mixed_50_100_500",
)
DISTRIBUTIONS = (
    "normal", "skew_normal", "skew_normal_0_5", "skew_normal_0_75", "skew_normal_0_99",
    "uniform", "bimodal", "student_t3", "student_t5", "contaminated_normal"
)
ARTICLE_STUDY_COUNTS = [3, 4, 5, 7, 10, 15, 20, 30, 100]
ARTICLE_TAU2_VALUES = [0.1, 0.2, 0.3, 0.5, 1.0, 2.0, 5.0]
ARTICLE_SAMPLE_DESIGNS = list(SAMPLE_SIZE_DESIGNS)
PIT_BIN_EDGES = np.linspace(0.0, 1.0, 11)

# The published estimators condition on the observed within-study variances.
# Here those variances are generated as sample estimates and then supplied to
# the interval procedures as fixed observed inputs, exactly as in a two-step MA.
METHOD_ASSUMPTIONS = {
    "one_effect_per_independent_study": True,
    "within_study_variances_treated_as_known": True,
    "normal_within_study_sampling_error_assumption": True,
    "normal_random_effects_assumption": True,
}


def _skewnorm_shape_for_skewness(target: float) -> float:
    """Invert the standardized skew-normal skewness parameterization."""
    if not 0.0 <= target < 0.9953:
        raise ValueError("skew-normal target skewness must be in [0, 0.9953)")

    def gamma1(shape: float) -> float:
        delta = shape / sqrt(1.0 + shape * shape)
        numerator = ((4.0 - pi) / 2.0) * (delta * sqrt(2.0 / pi)) ** 3
        denominator = (1.0 - 2.0 * delta * delta / pi) ** 1.5
        return numerator / denominator

    if target == 0.0:
        return 0.0
    return float(brentq(lambda a: gamma1(a) - target, 0.0, 1e4, xtol=1e-11))


def _sample_size_totals(design: str, study_count: int) -> np.ndarray:
    if isinstance(study_count, bool) or not isinstance(study_count, int) or study_count < 3:
        raise ValueError("study_count must be an integer >= 3")
    if design.startswith("balanced_"):
        try:
            total = int(design.split("_", 1)[1])
        except ValueError as exc:
            raise ValueError(f"unsupported sample-size design: {design}") from exc
        if design not in SAMPLE_SIZE_DESIGNS or total % 2:
            raise ValueError(f"unsupported sample-size design: {design}")
        return np.full(study_count, total, dtype=int)
    if design == "mixed_50_100_500":
        return np.resize(np.array([50, 100, 500], dtype=int), study_count)
    raise ValueError(f"unsupported sample-size design: {design}")


def _skewness_target(distribution: str) -> float:
    return {"skew_normal": 0.75, "skew_normal_0_5": 0.5,
            "skew_normal_0_75": 0.75, "skew_normal_0_99": 0.99}[distribution]


def _draw_standardized_random_effects(
    distribution: str, size: int, rng: np.random.Generator
) -> np.ndarray:
    """Draw zero-mean/unit-variance study effects for the declared DGP."""
    if size < 1:
        raise ValueError("size must be positive")
    if distribution == "normal":
        return rng.normal(size=size)
    if distribution.startswith("skew_normal"):
        target_skew = _skewness_target(distribution)
        shape = _skewnorm_shape_for_skewness(target_skew)
        delta = shape / sqrt(1.0 + shape * shape)
        mean = delta * sqrt(2.0 / pi)
        sd = sqrt(1.0 - 2.0 * delta * delta / pi)
        return (skewnorm.rvs(shape, size=size, random_state=rng) - mean) / sd
    if distribution == "uniform":
        return rng.uniform(-sqrt(3.0), sqrt(3.0), size=size)
    if distribution == "bimodal":
        # Authors' Base_parameters.R / EnvStats rnormMix design, standardized
        # to mean 0 and variance 1: p=.5, means +/-0.8, component variances
        # 1/5 and 0.52. The mixture variance is exactly 1:
        # 0.5*(0.2 + 0.52) + 0.5*(0.8^2 + 0.8^2) = 1.
        component_two = rng.random(size=size) >= 0.5
        means = np.where(component_two, 0.8, -0.8)
        sds = np.where(component_two, sqrt(0.52), sqrt(0.2))
        return means + sds * rng.normal(size=size)
    if distribution == "student_t3":
        return rng.standard_t(df=3, size=size) / sqrt(3.0)
    if distribution == "student_t5":
        return rng.standard_t(df=5, size=size) / sqrt(5.0 / 3.0)
    if distribution == "contaminated_normal":
        contaminated = rng.random(size=size) < 0.05
        values = rng.normal(size=size)
        values[contaminated] = rng.normal(scale=5.0, size=int(contaminated.sum()))
        return values / sqrt(2.2)
    raise ValueError(f"unsupported random-effect distribution: {distribution}")


def _standardized_random_effect_cdf(value: float | np.ndarray, distribution: str) -> np.ndarray:
    x = np.asarray(value, dtype=float)
    if distribution == "normal":
        return norm.cdf(x)
    if distribution.startswith("skew_normal"):
        shape = _skewnorm_shape_for_skewness(_skewness_target(distribution))
        delta = shape / sqrt(1.0 + shape * shape)
        mean = delta * sqrt(2.0 / pi)
        sd = sqrt(1.0 - 2.0 * delta * delta / pi)
        return skewnorm.cdf(x * sd + mean, shape)
    if distribution == "uniform":
        return np.clip((x + sqrt(3.0)) / (2.0 * sqrt(3.0)), 0.0, 1.0)
    if distribution == "bimodal":
        return 0.5 * norm.cdf((x + 0.8) / sqrt(0.2)) + 0.5 * norm.cdf((x - 0.8) / sqrt(0.52))
    if distribution == "student_t3":
        from scipy.stats import t
        return t.cdf(x * sqrt(3.0), df=3)
    if distribution == "student_t5":
        from scipy.stats import t
        return t.cdf(x * sqrt(5.0 / 3.0), df=5)
    if distribution == "contaminated_normal":
        scale = sqrt(2.2)
        return 0.95 * norm.cdf(x * scale) + 0.05 * norm.cdf(x * scale / 5.0)
    raise ValueError(f"unsupported random-effect distribution: {distribution}")


def _standardized_random_effect_quantile(probability: float, distribution: str) -> float:
    p = float(probability)
    if not 0.0 < p < 1.0:
        raise ValueError("probability must be in (0, 1)")
    if distribution == "normal":
        return float(norm.ppf(p))
    if distribution.startswith("skew_normal"):
        shape = _skewnorm_shape_for_skewness(_skewness_target(distribution))
        delta = shape / sqrt(1.0 + shape * shape)
        mean = delta * sqrt(2.0 / pi)
        sd = sqrt(1.0 - 2.0 * delta * delta / pi)
        return float((skewnorm.ppf(p, shape) - mean) / sd)
    return float(brentq(lambda z: float(_standardized_random_effect_cdf(z, distribution)) - p, -100.0, 100.0))


def generate_two_arm_mean_difference_dataset(
    *,
    study_count: int,
    sample_size_design: str,
    true_tau_squared: float,
    true_mu: float = 0.0,
    random_effect_distribution: str = "normal",
    population_variance: float = 10.0,
    seed: int = 20261117,
) -> dict[str, Any]:
    """Generate an article-style two-arm mean-difference meta-analysis input.

    Total N is split equally between experimental and control arms. Arm sample
    variances are independent chi-square sample-variance draws. The observed
    effect uses the theoretical mean-difference sampling variance while the
    input SE uses the realized estimated arm variances.
    """
    if random_effect_distribution not in DISTRIBUTIONS:
        raise ValueError(f"random_effect_distribution must be one of {list(DISTRIBUTIONS)}")
    for name, value in (("true_tau_squared", true_tau_squared), ("true_mu", true_mu),
                        ("population_variance", population_variance)):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(float(value)):
            raise ValueError(f"{name} must be finite")
    if true_tau_squared < 0 or population_variance <= 0:
        raise ValueError("true_tau_squared must be non-negative and population_variance positive")
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= 2**32 - 1:
        raise ValueError("seed must be an integer between 0 and 2^32-1")

    rng = np.random.default_rng(seed)
    total_n = _sample_size_totals(sample_size_design, study_count)
    n_e = total_n // 2
    n_c = total_n // 2
    if np.any(n_e < 2) or np.any(n_c < 2):
        raise ValueError("each arm requires at least two participants")
    true_effects_standardized = _draw_standardized_random_effects(random_effect_distribution, study_count, rng)
    true_effects = float(true_mu) + sqrt(float(true_tau_squared)) * true_effects_standardized

    df_e = n_e - 1
    df_c = n_c - 1
    sample_var_e = float(population_variance) * rng.chisquare(df_e) / df_e
    sample_var_c = float(population_variance) * rng.chisquare(df_c) / df_c
    observed_variance = sample_var_e / n_e + sample_var_c / n_c
    theoretical_variance = float(population_variance) / n_e + float(population_variance) / n_c
    if (not np.all(np.isfinite(observed_variance)) or np.any(observed_variance <= 0)
            or not np.all(np.isfinite(theoretical_variance)) or np.any(theoretical_variance <= 0)):
        raise ArithmeticError("generated within-study variances must be finite and positive")
    observed_effects = true_effects + np.sqrt(theoretical_variance) * rng.normal(size=study_count)
    observed_se = np.sqrt(observed_variance)
    return {
        "study_count": int(study_count),
        "sample_size_design": sample_size_design,
        "total_sample_sizes": total_n.astype(int).tolist(),
        "experimental_sample_sizes": n_e.astype(int).tolist(),
        "control_sample_sizes": n_c.astype(int).tolist(),
        "population_variance_by_arm": float(population_variance),
        "experimental_sample_variances": sample_var_e.astype(float).tolist(),
        "control_sample_variances": sample_var_c.astype(float).tolist(),
        "true_sampling_variances": theoretical_variance.astype(float).tolist(),
        "observed_sampling_variances": observed_variance.astype(float).tolist(),
        "observed_standard_errors": observed_se.astype(float).tolist(),
        "true_effects": true_effects.astype(float).tolist(),
        "observed_effects": observed_effects.astype(float).tolist(),
        "true_mu": float(true_mu),
        "true_tau_squared": float(true_tau_squared),
        "random_effect_distribution": random_effect_distribution,
        "seed": int(seed),
        "generator": "medusa.v437.two_arm_mean_difference.chisq_variance.v1",
        "within_study_variance_generation": "independent scaled chi-square arm sample variances; observed SE^2 = sE^2/nE + sC^2/nC",
        "observed_effect_generation": "true effect + Normal(0, theoretical population mean-difference variance)",
    }


def _validate_config(config: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = {} if config is None else config
    if not isinstance(cfg, dict):
        raise ValueError("campaign config must be an object")
    allowed = {
        "study_counts", "sample_size_designs", "true_tau_squared_values", "random_effect_distributions",
        "true_mu", "population_variance", "outer_replications", "replications_per_batch",
        "pcd_predictive_draws", "classical_predictive_draws", "nagashima_bootstrap_draws", "nagashima_grid_size",
        "confidence_levels", "seed", "score_target_draws", "rank_pit_ensemble_size",
    }
    extra = sorted(set(cfg) - allowed)
    if extra:
        raise ValueError(f"unsupported campaign fields: {', '.join(extra)}")

    study_counts = cfg.get("study_counts", [3, 5])
    if (not isinstance(study_counts, list) or not study_counts
            or any(isinstance(x, bool) or not isinstance(x, int) or not 3 <= x <= 100 for x in study_counts)
            or len(set(study_counts)) != len(study_counts)):
        raise ValueError("study_counts must be unique integers between 3 and 100")
    designs = cfg.get("sample_size_designs", ["balanced_100", "mixed_50_100_500"])
    if not isinstance(designs, list) or not designs or any(x not in SAMPLE_SIZE_DESIGNS for x in designs) or len(set(designs)) != len(designs):
        raise ValueError(f"sample_size_designs must be unique values from {list(SAMPLE_SIZE_DESIGNS)}")
    tau_values = cfg.get("true_tau_squared_values", [0.2, 1.0])
    if (not isinstance(tau_values, list) or not tau_values
            or any(isinstance(x, bool) or not isinstance(x, (int, float)) or not isfinite(float(x)) or not 0 <= float(x) <= 5 for x in tau_values)
            or len({float(x) for x in tau_values}) != len(tau_values)):
        raise ValueError("true_tau_squared_values must be unique finite values between 0 and 5")
    tau_values = [float(x) for x in tau_values]
    distributions = cfg.get("random_effect_distributions", ["normal", "skew_normal", "uniform", "bimodal"])
    if not isinstance(distributions, list) or not distributions or any(x not in DISTRIBUTIONS for x in distributions) or len(set(distributions)) != len(distributions):
        raise ValueError(f"random_effect_distributions must be unique values from {list(DISTRIBUTIONS)}")
    true_mu = cfg.get("true_mu", 0.0)
    population_variance = cfg.get("population_variance", 10.0)
    for name, value in (("true_mu", true_mu), ("population_variance", population_variance)):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(float(value)):
            raise ValueError(f"{name} must be finite")
    if float(population_variance) <= 0 or float(population_variance) > 1e6:
        raise ValueError("population_variance must be in (0, 1,000,000]")
    outer = cfg.get("outer_replications", 10)
    if isinstance(outer, bool) or not isinstance(outer, int) or not 10 <= outer <= 100_000:
        raise ValueError("outer_replications must be an integer between 10 and 100,000")
    batch = cfg.get("replications_per_batch", 1)
    if isinstance(batch, bool) or not isinstance(batch, int) or not 1 <= batch <= 250:
        raise ValueError("replications_per_batch must be an integer between 1 and 250")
    pcd_draws = cfg.get("pcd_predictive_draws", 1000)
    if isinstance(pcd_draws, bool) or not isinstance(pcd_draws, int) or not 1000 <= pcd_draws <= 20_000:
        raise ValueError("pcd_predictive_draws must be an integer between 1,000 and 20,000")
    classical_draws = cfg.get("classical_predictive_draws", pcd_draws)
    if isinstance(classical_draws, bool) or not isinstance(classical_draws, int) or not 1000 <= classical_draws <= 20_000:
        raise ValueError("classical_predictive_draws must be an integer between 1,000 and 20,000")
    boot_draws = cfg.get("nagashima_bootstrap_draws", 1000)
    if isinstance(boot_draws, bool) or not isinstance(boot_draws, int) or not 1000 <= boot_draws <= 100_000:
        raise ValueError("nagashima_bootstrap_draws must be an integer between 1,000 and 100,000")
    grid = cfg.get("nagashima_grid_size", 25)
    if isinstance(grid, bool) or not isinstance(grid, int) or not 25 <= grid <= 201:
        raise ValueError("nagashima_grid_size must be an integer between 25 and 201")
    levels = cfg.get("confidence_levels", [95])
    if not isinstance(levels, list) or not levels or any(isinstance(x, bool) or not isinstance(x, int) or x not in {90, 95, 99} for x in levels) or len(set(levels)) != len(levels):
        raise ValueError("confidence_levels must be unique values from [90, 95, 99]")
    seed = cfg.get("seed", 20261117)
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= 2**32 - 1:
        raise ValueError("seed must be an integer between 0 and 2^32-1")
    score_targets = cfg.get("score_target_draws", 64)
    if isinstance(score_targets, bool) or not isinstance(score_targets, int) or not 64 <= score_targets <= 5000:
        raise ValueError("score_target_draws must be an integer between 64 and 5,000")
    rank_members = cfg.get("rank_pit_ensemble_size", 20)
    if isinstance(rank_members, bool) or not isinstance(rank_members, int) or not 10 <= rank_members <= 200:
        raise ValueError("rank_pit_ensemble_size must be an integer between 10 and 200")

    scenario_count = len(study_counts) * len(designs) * len(tau_values) * len(distributions)
    work_per_dataset = pcd_draws + classical_draws + boot_draws + 10 * score_targets * (rank_members + 1)
    work_per_batch = scenario_count * batch * work_per_dataset
    if work_per_batch > 5_000_000:
        raise ValueError("estimated draw-units per batch exceeds 5,000,000; lower batch or draw counts")
    return {
        "study_counts": study_counts,
        "sample_size_designs": designs,
        "true_tau_squared_values": tau_values,
        "random_effect_distributions": distributions,
        "true_mu": float(true_mu),
        "population_variance": float(population_variance),
        "outer_replications": outer,
        "replications_per_batch": batch,
        "pcd_predictive_draws": pcd_draws,
        "classical_predictive_draws": classical_draws,
        "nagashima_bootstrap_draws": boot_draws,
        "nagashima_grid_size": grid,
        "confidence_levels": levels,
        "seed": seed,
        "score_target_draws": score_targets,
        "rank_pit_ensemble_size": rank_members,
        "scenario_count": scenario_count,
        "total_requested_outer_datasets": scenario_count * outer,
        "estimated_draw_units_per_dataset": work_per_dataset,
        "estimated_draw_units_per_batch": work_per_batch,
        "estimated_draw_units_total": scenario_count * outer * work_per_dataset,
        "published_design_coverage": {
            "study_count_grid": ARTICLE_STUDY_COUNTS,
            "sample_size_designs": ARTICLE_SAMPLE_DESIGNS,
            "true_tau_squared_grid": ARTICLE_TAU2_VALUES,
            "random_effect_distributions": ["normal", "skew_normal_0_5", "skew_normal_0_75", "skew_normal_0_99", "bimodal", "uniform"],
            "note": "The six published DGP families are parameterized from the authors' public Base_parameters.R: normal, skew-normal at skewness 0.50/0.75/0.99, EnvStats-style equal-weight bimodal mixture, and uniform. The MEDUSA two-arm generator follows Sim_Cont_Many.R. A campaign is an exact factorial reproduction only when all published K, N, tau-squared and distribution levels plus method-specific outer/bootstrap budgets are matched; the included 72-scenario template is a subset.",
        },
    }


def _scenario_definitions(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    scenarios = []
    for k in cfg["study_counts"]:
        for sample_design in cfg["sample_size_designs"]:
            for tau2 in cfg["true_tau_squared_values"]:
                for distribution in cfg["random_effect_distributions"]:
                    sid = f"k{k}_{sample_design}_tau2_{tau2:g}_{distribution}"
                    scenarios.append({
                        "scenario_id": sid,
                        "study_count": k,
                        "sample_size_design": sample_design,
                        "true_tau_squared": tau2,
                        "random_effect_distribution": distribution,
                        "scenario_seed": _seed32("MEDUSA-V4.37.0", cfg["seed"], sid),
                        "analysis_random_effect_model": "normal-normal random-effects working model",
                        "sample_variances_generated_and_then_conditioned_on": True,
                        "generating_distribution_matches_analysis_model": distribution == "normal",
                        "misspecification_stress_test": distribution != "normal",
                    })
    return scenarios


def _conditional_coverage(lower: float, upper: float, scenario: dict[str, Any], true_mu: float) -> float:
    tau2 = float(scenario["true_tau_squared"])
    if tau2 <= 0:
        return float(lower <= true_mu <= upper)
    scale = sqrt(tau2)
    upper_cdf = float(_standardized_random_effect_cdf((upper - true_mu) / scale, scenario["random_effect_distribution"]))
    lower_cdf = float(_standardized_random_effect_cdf((lower - true_mu) / scale, scenario["random_effect_distribution"]))
    return float(np.clip(upper_cdf - lower_cdf, 0.0, 1.0))


def _evaluate_dataset(
    y: np.ndarray, se: np.ndarray, scenario: dict[str, Any], cfg: dict[str, Any], seed: int
) -> tuple[dict[str, Any], dict[str, Any], dict[str, float], dict[str, float], dict[str, Any]]:
    rng = np.random.default_rng(seed)
    provenance = {
        "dataset_class": "synthetic",
        "generator": "medusa.v437.two_arm_mean_difference.chisq_variance.v1",
        "seed": int(seed),
        "scenario_id": scenario["scenario_id"],
    }
    pcd = run_edgington_predictive_distribution(
        y, se, draws=cfg["pcd_predictive_draws"], confidence_levels=cfg["confidence_levels"],
        seed=int(rng.integers(0, 2**32 - 1)), batch_size=min(5000, cfg["pcd_predictive_draws"]),
        design_assumptions=METHOD_ASSUMPTIONS, synthetic_provenance=provenance,
        include_predictive_samples=True,
    )
    nagashima = run_nagashima_prediction_interval(
        y, se, bootstrap_draws=cfg["nagashima_bootstrap_draws"], confidence_levels=cfg["confidence_levels"],
        seed=int(rng.integers(0, 2**32 - 1)), grid_size=cfg["nagashima_grid_size"],
        design_assumptions=METHOD_ASSUMPTIONS, synthetic_provenance=provenance,
        include_predictive_samples=True,
    )
    classical = _classical_prediction_intervals(
        y, se * se, cfg["confidence_levels"], predictive_draws=cfg["classical_predictive_draws"],
        rng=np.random.default_rng(_seed32("MEDUSA-V4.37.0-classical", seed)),
    )
    intervals: dict[str, Any] = {
        "nagashima_parametric_bootstrap": nagashima["predictive_distribution"]["intervals"],
        "pcd_full": pcd["predictive_distributions"]["pcd_full"]["intervals"],
        "pcd_fixed": pcd["predictive_distributions"]["pcd_fixed"]["intervals"],
    }
    for method in METHODS:
        if method in intervals:
            continue
        intervals[method] = {str(level): classical[f"{method}:{level}"] for level in cfg["confidence_levels"]}

    forecast_samples = {
        "nagashima_parametric_bootstrap": np.asarray(nagashima["predictive_distribution"]["samples"], dtype=float),
        "pcd_full": np.asarray(pcd["predictive_distributions"]["pcd_full"]["samples"], dtype=float),
        "pcd_fixed": np.asarray(pcd["predictive_distributions"]["pcd_fixed"]["samples"], dtype=float),
        "hts_dl_t_k_minus_2": np.asarray(classical["hts_dl_t_k_minus_2_samples"], dtype=float),
        "hts_reml_t_k_minus_2": np.asarray(classical["hts_reml_t_k_minus_2_samples"], dtype=float),
        "hts_hksj_reml_t_k_minus_2": np.asarray(classical["hts_hksj_reml_t_k_minus_2_samples"], dtype=float),
        "hts_dl_t_k_minus_1": np.asarray(classical["hts_dl_t_k_minus_1_samples"], dtype=float),
        "hts_hksj_reml_t_k_minus_1": np.asarray(classical["hts_hksj_reml_t_k_minus_1_samples"], dtype=float),
        "hts_dl_z": np.asarray(classical["hts_dl_z_samples"], dtype=float),
        "wang_lee_ensemble": np.asarray(classical["wang_lee_ensemble_samples"], dtype=float),
    }
    future_rng = np.random.default_rng(_seed32("MEDUSA-V4.37.0-future", seed))
    future = cfg["true_mu"] + sqrt(scenario["true_tau_squared"]) * _draw_standardized_random_effects(
        scenario["random_effect_distribution"], cfg["score_target_draws"], future_rng
    )

    coverage: dict[str, dict[str, float]] = {m: {} for m in METHODS}
    widths: dict[str, dict[str, float]] = {m: {} for m in METHODS}
    crps: dict[str, float] = {}
    crps_mcse: dict[str, float] = {}
    pit: dict[str, Any] = {}
    for method in METHODS:
        for level in cfg["confidence_levels"]:
            item = intervals[method][str(level)]
            coverage[method][str(level)] = _conditional_coverage(item["lower"], item["upper"], scenario, cfg["true_mu"])
            widths[method][str(level)] = float(item["upper"] - item["lower"])
        crps[method], crps_mcse[method] = _empirical_crps(forecast_samples[method], future)
        ensemble_rng = np.random.default_rng(_seed32("MEDUSA-V4.37.0-rank-ensemble", seed, method))
        indices = ensemble_rng.integers(0, len(forecast_samples[method]), size=(len(future), cfg["rank_pit_ensemble_size"]))
        case_ensembles = forecast_samples[method][indices]
        pit_rng = np.random.default_rng(_seed32("MEDUSA-V4.37.0-rank-pit", seed, method))
        pit_values = _randomized_rank_pit_by_case(case_ensembles, future, pit_rng)
        pit[method] = _rank_pit_dataset_diagnostics(pit_values)
    return coverage, widths, crps, crps_mcse, pit


def _new_state(scenario: dict[str, Any]) -> dict[str, Any]:
    return {
        **scenario,
        "completed_replications": 0,
        "valid_replications": 0,
        "failures": 0,
        "failure_types": {},
        "conditional_coverages": {m: {str(level): [] for level in [90, 95, 99]} for m in METHODS},
        "interval_widths": {m: {str(level): [] for level in [90, 95, 99]} for m in METHODS},
        "crps_scores": {m: [] for m in METHODS},
        "crps_target_mcse": {m: [] for m in METHODS},
        "rank_pit_counts": {m: [0] * 10 for m in METHODS},
        "rank_pit_sum": {m: 0.0 for m in METHODS},
        "rank_pit_sum_squares": {m: 0.0 for m in METHODS},
        "rank_pit_n": {m: 0 for m in METHODS},
        "sample_size_totals": [],
        "observed_se_means": [],
        "theoretical_se_means": [],
        "se_estimation_ratio_means": [],
        "status": "pending",
    }


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    encoded = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    with temporary.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(encoded)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def run_design_variable_campaign(
    config: dict[str, Any] | None,
    checkpoint_path: str | Path,
    *,
    max_batches: int = 1,
) -> dict[str, Any]:
    """Run or resume design-variable synthetic benchmark with atomic checkpoints."""
    cfg = _validate_config(config)
    if isinstance(max_batches, bool) or not isinstance(max_batches, int) or not 1 <= max_batches <= 10_000:
        raise ValueError("max_batches must be an integer between 1 and 10,000")
    path = Path(checkpoint_path).expanduser().resolve()
    digest = sha256(json.dumps(cfg, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    if path.exists():
        checkpoint = json.loads(path.read_text(encoding="utf-8"))
        if checkpoint.get("schema") != "medusa.v438.design-variable-predictive-campaign.v1":
            raise ValueError("checkpoint schema is not a MEDUSA V4.38 campaign")
        if checkpoint.get("configuration_sha256") != digest:
            raise ValueError("checkpoint configuration differs; use a new checkpoint path")
        states = checkpoint["scenario_states"]
    else:
        scenarios = _scenario_definitions(cfg)
        states = {s["scenario_id"]: _new_state(s) for s in scenarios}
        checkpoint = {
            "schema": "medusa.v438.design-variable-predictive-campaign.v1",
            "application_version": VERSION,
            "method_version": METHOD_VERSION,
            "configuration": cfg,
            "configuration_sha256": digest,
            "scenario_states": states,
            "status": "in_progress",
            "synthetic_only": True,
            "clinical_use_authorized": False,
            "production_pooling_authorized": False,
            "method_comparison": list(METHODS),
            "method_labels": METHOD_LABELS,
            "sampling_design": {
                "effect_measure": "two-arm mean difference",
                "population_variance_each_arm": cfg["population_variance"],
                "arm_allocation": "equal allocation; nE=nC=Ntotal/2",
                "within_arm_sample_variance": "sigma2 * chi_square(df=n-1)/(n-1)",
                "observed_se_squared": "sE2/nE + sC2/nC",
                "true_sampling_variance_for_y_generation": "sigma2/nE + sigma2/nC",
                "observed_se_is_estimated_from_random_sample_variances": True,
                "analysis_conditions_on_realized_observed_se": True,
            },
            "reference_replication": {
                "pimeta": "external R reference for Nagashima and HTS methods",
                "cdmeta": "external R confidence-distribution propagation comparator; internally obtains tau2 draws via pimeta",
                "metafor": "external REML/HKSJ comparator",
                "execution_status": "prepared_not_executed_Rscript_unavailable_in_build_environment",
            },
            "checkpoint_semantics": "deterministic seed per scenario and replication; atomic JSON write after each scenario batch; single runner per checkpoint",
        }

    batches_run = 0
    for _ in range(max_batches):
        did_work = False
        for sid, state in states.items():
            start = int(state["completed_replications"])
            if start >= cfg["outer_replications"]:
                state["status"] = "complete_with_failures" if state["failures"] else "complete"
                continue
            did_work = True
            stop = min(cfg["outer_replications"], start + cfg["replications_per_batch"])
            for rep in range(start, stop):
                seed = _seed32("MEDUSA-V4.37.0-rep", state["scenario_seed"], rep)
                try:
                    dataset = generate_two_arm_mean_difference_dataset(
                        study_count=int(state["study_count"]),
                        sample_size_design=state["sample_size_design"],
                        true_tau_squared=float(state["true_tau_squared"]),
                        true_mu=cfg["true_mu"],
                        random_effect_distribution=state["random_effect_distribution"],
                        population_variance=cfg["population_variance"],
                        seed=seed,
                    )
                    y = np.asarray(dataset["observed_effects"], dtype=float)
                    se = np.asarray(dataset["observed_standard_errors"], dtype=float)
                    coverage, widths, crps, crps_mcse, pit = _evaluate_dataset(y, se, state, cfg, seed)
                    for method in METHODS:
                        state["crps_scores"][method].append(crps[method])
                        state["crps_target_mcse"][method].append(crps_mcse[method])
                        for level in cfg["confidence_levels"]:
                            key = str(level)
                            state["conditional_coverages"][method][key].append(coverage[method][key])
                            state["interval_widths"][method][key].append(widths[method][key])
                        values = pit[method]["values"]
                        counts, _ = np.histogram(values, bins=PIT_BIN_EDGES)
                        state["rank_pit_counts"][method] = [int(a) + int(b) for a, b in zip(state["rank_pit_counts"][method], counts)]
                        state["rank_pit_sum"][method] += float(np.sum(values))
                        state["rank_pit_sum_squares"][method] += float(np.dot(values, values))
                        state["rank_pit_n"][method] += int(len(values))
                    state["sample_size_totals"].append(dataset["total_sample_sizes"])
                    state["observed_se_means"].append(float(np.mean(se)))
                    state["theoretical_se_means"].append(float(np.mean(np.sqrt(dataset["true_sampling_variances"]))))
                    state["se_estimation_ratio_means"].append(float(np.mean(se / np.sqrt(dataset["true_sampling_variances"]))))
                    state["valid_replications"] += 1
                except (ValueError, ArithmeticError, FloatingPointError, np.linalg.LinAlgError) as exc:
                    label = type(exc).__name__
                    state["failure_types"][label] = state["failure_types"].get(label, 0) + 1
                    state["failures"] += 1
                state["completed_replications"] = rep + 1
            state["status"] = "complete_with_failures" if state["completed_replications"] == cfg["outer_replications"] and state["failures"] else (
                "complete" if state["completed_replications"] == cfg["outer_replications"] else "in_progress"
            )
            checkpoint["scenario_states"] = states
            all_completed = all(x["completed_replications"] >= cfg["outer_replications"] for x in states.values())
            any_failures = any(int(x["failures"]) > 0 for x in states.values())
            checkpoint["status"] = ("complete_with_failures" if any_failures else "complete") if all_completed else "in_progress"
            checkpoint["checkpoint_flushes_total"] = int(checkpoint.get("checkpoint_flushes_total", 0)) + 1
            _atomic_write_json(path, checkpoint)
        if not did_work:
            break
        batches_run += 1
        checkpoint["batches_run_total"] = int(checkpoint.get("batches_run_total", 0)) + 1
        all_completed = all(x["completed_replications"] >= cfg["outer_replications"] for x in states.values())
        any_failures = any(int(x["failures"]) > 0 for x in states.values())
        checkpoint["status"] = ("complete_with_failures" if any_failures else "complete") if all_completed else "in_progress"
        _atomic_write_json(path, checkpoint)

    scenario_summaries: dict[str, Any] = {}
    for sid, state in states.items():
        coverage_summary: dict[str, Any] = {}
        width_summary: dict[str, Any] = {}
        for method in METHODS:
            coverage_summary[method] = {}
            width_summary[method] = {}
            for level in cfg["confidence_levels"]:
                key = str(level)
                values = np.asarray(state["conditional_coverages"][method][key], dtype=float)
                widths = np.asarray(state["interval_widths"][method][key], dtype=float)
                coverage_summary[method][key] = _coverage_distribution_summary(values.tolist(), level / 100.0) if len(values) else {"outer_datasets": 0}
                if len(values):
                    coverage_summary[method][key]["mean_conditional_coverage_mcse"] = float(np.std(values, ddof=1) / sqrt(len(values))) if len(values) > 1 else None
                width_summary[method][key] = {
                    "outer_datasets": int(len(widths)),
                    "mean_width": float(np.mean(widths)) if len(widths) else None,
                    "median_width": float(np.median(widths)) if len(widths) else None,
                    "mean_width_outer_mcse": float(np.std(widths, ddof=1) / sqrt(len(widths))) if len(widths) > 1 else None,
                }
        crps_summary = {
            m: {**_score_summary(state["crps_scores"][m]),
                "mean_target_mcse": float(np.mean(state["crps_target_mcse"][m])) if state["crps_target_mcse"][m] else None}
            for m in METHODS
        }
        pit_summary = {}
        for m in METHODS:
            n = int(state["rank_pit_n"][m])
            counts = np.asarray(state["rank_pit_counts"][m], dtype=int)
            pit_summary[m] = {
                "pit_count": n,
                "histogram_counts": counts.tolist(),
                "histogram_frequencies": (counts / n).tolist() if n else [],
                "uniform_reference_frequency": 0.1,
                "mean_pit": float(state["rank_pit_sum"][m] / n) if n else None,
                "variance_pit": max(0.0, float(state["rank_pit_sum_squares"][m] / n - (state["rank_pit_sum"][m] / n) ** 2)) if n else None,
                "interpretation": "descriptive pooled randomized ensemble-rank PIT; marginal diagnostic only",
            }
        all_sizes = np.asarray(state["sample_size_totals"], dtype=float)
        scenario_summaries[sid] = {
            "scenario": {k: state[k] for k in ("study_count", "sample_size_design", "true_tau_squared", "random_effect_distribution", "scenario_seed", "sample_variances_generated_and_then_conditioned_on", "generating_distribution_matches_analysis_model", "misspecification_stress_test")},
            "completed_replications": state["completed_replications"],
            "valid_replications": state["valid_replications"],
            "failures": state["failures"],
            "failure_types": state["failure_types"],
            "status": state["status"],
            "actual_total_sample_size_range": [int(np.min(all_sizes)), int(np.max(all_sizes))] if all_sizes.size else None,
            "mean_observed_se": float(np.mean(state["observed_se_means"])) if state["observed_se_means"] else None,
            "mean_theoretical_se": float(np.mean(state["theoretical_se_means"])) if state["theoretical_se_means"] else None,
            "mean_observed_to_theoretical_se_ratio": float(np.mean(state["se_estimation_ratio_means"])) if state["se_estimation_ratio_means"] else None,
            "conditional_coverage_distribution_by_method": coverage_summary,
            "interval_width_by_method": width_summary,
            "crps_by_method": crps_summary,
            "paired_crps_differences_vs_pcd_full": _paired_crps_comparisons(state["crps_scores"]),
            "randomized_rank_pit_by_method": pit_summary,
        }
    checkpoint["summary"] = {
        "scenario_count": len(states),
        "total_requested_outer_datasets": cfg["scenario_count"] * cfg["outer_replications"],
        "total_completed_replications": sum(int(s["completed_replications"]) for s in states.values()),
        "total_valid_replications": sum(int(s["valid_replications"]) for s in states.values()),
        "total_failures": sum(int(s["failures"]) for s in states.values()),
        "batches_run_this_invocation": batches_run,
        "status": checkpoint.get("status", "in_progress"),
        "scenarios": scenario_summaries,
        "interpretation": "synthetic design-variable benchmark; conditional coverage, interval length, CRPS and randomized rank-PIT are distinct diagnostics; pilot results do not establish nominal coverage or method superiority",
    }
    _atomic_write_json(path, checkpoint)
    return checkpoint


def validate_design_campaign_config(config: dict[str, Any] | None = None) -> dict[str, Any]:
    """Public config validator for the V4.37 CLI and tests."""
    return _validate_config(config)
