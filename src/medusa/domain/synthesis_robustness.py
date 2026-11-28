"""Robustness and dependence-aware synthetic simulation benchmarks.

This module is deliberately experimental. It simulates known data-generating
processes, including non-normal marginals and shared-control sampling
correlation, and compares an independence-based estimator with GLS using the
known covariance matrix. It does not estimate missing covariance from studies
or authorize clinical evidence pooling.
"""
from __future__ import annotations

from math import fsum, isfinite, sqrt
from statistics import stdev
from typing import Any

import numpy as np
from scipy.stats import norm, skewnorm

ROBUSTNESS_METHOD_VERSION = "1.0.0"
ROBUSTNESS_SCHEMA = "medusa.synthetic-robustness-dependence.v1"

EFFECT_DISTRIBUTIONS = {"normal", "student_t", "skew_normal", "contaminated_normal"}
SAMPLING_DISTRIBUTIONS = {"normal", "student_t", "contaminated_normal"}
DEPENDENCE_DESIGNS = {"independent", "shared_control_two_arm"}


def _number(value: Any, name: str, *, minimum: float | None = None,
            maximum: float | None = None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number")
    result = float(value)
    if not isfinite(result):
        raise ValueError(f"{name} must be a finite number")
    if minimum is not None and result < minimum:
        raise ValueError(f"{name} must be >= {minimum}")
    if maximum is not None and result > maximum:
        raise ValueError(f"{name} must be <= {maximum}")
    return result


def validate_robustness_config(config: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(config, dict):
        raise ValueError("robustness configuration must be an object")
    allowed = {
        "number_of_studies", "replications", "true_mean", "true_tau_squared",
        "within_study_se_design", "within_study_se", "min_within_study_se",
        "max_within_study_se", "effect_distribution", "sampling_distribution",
        "effect_t_df", "sampling_t_df", "skew_normal_shape",
        "contamination_probability", "within_study_dependence",
        "shared_control_correlation", "seed",
    }
    extra = sorted(set(config) - allowed)
    if extra:
        raise ValueError(f"Unsupported robustness configuration fields: {', '.join(extra)}")

    k = config.get("number_of_studies", 8)
    if isinstance(k, bool) or not isinstance(k, int) or not 3 <= k <= 30:
        raise ValueError("number_of_studies must be an integer between 3 and 30")
    reps = config.get("replications", 1000)
    if isinstance(reps, bool) or not isinstance(reps, int) or not 100 <= reps <= 5000:
        raise ValueError("replications must be an integer between 100 and 5000")
    if 2 * k * reps > 100_000:
        raise ValueError("2 * number_of_studies * replications must not exceed 100000")
    seed = config.get("seed", 20261107)
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= 2**32 - 1:
        raise ValueError("seed must be an integer between 0 and 2^32-1")

    effect_distribution = config.get("effect_distribution", "normal")
    if not isinstance(effect_distribution, str) or effect_distribution not in EFFECT_DISTRIBUTIONS:
        raise ValueError(f"effect_distribution must be one of {sorted(EFFECT_DISTRIBUTIONS)}")
    sampling_distribution = config.get("sampling_distribution", "normal")
    if not isinstance(sampling_distribution, str) or sampling_distribution not in SAMPLING_DISTRIBUTIONS:
        raise ValueError(f"sampling_distribution must be one of {sorted(SAMPLING_DISTRIBUTIONS)}")
    dependence = config.get("within_study_dependence", "independent")
    if not isinstance(dependence, str) or dependence not in DEPENDENCE_DESIGNS:
        raise ValueError(f"within_study_dependence must be one of {sorted(DEPENDENCE_DESIGNS)}")

    se_design = config.get("within_study_se_design", "heterogeneous")
    if not isinstance(se_design, str) or se_design not in {"balanced", "heterogeneous"}:
        raise ValueError("within_study_se_design must be 'balanced' or 'heterogeneous'")
    normalized: dict[str, Any] = {
        "number_of_studies": k,
        "replications": reps,
        "true_mean": _number(config.get("true_mean", 0.0), "true_mean", minimum=-100000, maximum=100000),
        "true_tau_squared": _number(config.get("true_tau_squared", 0.25), "true_tau_squared", minimum=0, maximum=10000),
        "within_study_se_design": se_design,
        "effect_distribution": effect_distribution,
        "sampling_distribution": sampling_distribution,
        "effect_t_df": _number(config.get("effect_t_df", 5), "effect_t_df", minimum=3, maximum=100),
        "sampling_t_df": _number(config.get("sampling_t_df", 5), "sampling_t_df", minimum=3, maximum=100),
        "skew_normal_shape": _number(config.get("skew_normal_shape", 6), "skew_normal_shape", minimum=-20, maximum=20),
        "contamination_probability": _number(config.get("contamination_probability", 0.05), "contamination_probability", minimum=0.0, maximum=0.10),
        "within_study_dependence": dependence,
        "seed": seed,
    }
    if se_design == "balanced":
        normalized["within_study_se"] = _number(config.get("within_study_se", 0.5), "within_study_se", minimum=1e-6, maximum=100)
    else:
        low = _number(config.get("min_within_study_se", 0.25), "min_within_study_se", minimum=1e-6, maximum=100)
        high = _number(config.get("max_within_study_se", 1.0), "max_within_study_se", minimum=1e-6, maximum=100)
        if high <= low:
            raise ValueError("max_within_study_se must be greater than min_within_study_se")
        normalized.update({"min_within_study_se": low, "max_within_study_se": high})
    if dependence == "shared_control_two_arm":
        normalized["shared_control_correlation"] = _number(
            config.get("shared_control_correlation", 0.5), "shared_control_correlation", minimum=0, maximum=0.95
        )
    else:
        if "shared_control_correlation" in config:
            raise ValueError("shared_control_correlation is only valid for shared_control_two_arm")
        normalized["shared_control_correlation"] = 0.0
    return normalized


def _standardized_marginal(rng: np.random.Generator, size: int, distribution: str,
                           *, df: float, shape: float, contamination_probability: float) -> np.ndarray:
    if distribution == "normal":
        return rng.normal(size=size)
    if distribution == "student_t":
        return rng.standard_t(df, size=size) / sqrt(df / (df - 2.0))
    if distribution == "skew_normal":
        mean, variance = skewnorm.stats(shape, moments="mv")
        return (skewnorm.rvs(shape, size=size, random_state=rng) - float(mean)) / sqrt(float(variance))
    # A variance-standardized contaminated-normal mixture. The high-variance
    # component has SD=3; the inlier scale preserves unit marginal variance.
    p = contamination_probability
    inlier_variance = (1.0 - p * 9.0) / (1.0 - p)
    scales = np.where(rng.random(size) < p, 3.0, sqrt(inlier_variance))
    return rng.normal(size=size) * scales


def _sampling_noise(rng: np.random.Generator, correlation: float, distribution: str,
                    df: float, contamination_probability: float) -> np.ndarray:
    corr = np.asarray([[1.0, correlation], [correlation, 1.0]], dtype=float)
    chol = np.linalg.cholesky(corr)
    z = chol @ rng.normal(size=2)
    if distribution == "student_t":
        z = z / sqrt(rng.chisquare(df) / df) * sqrt((df - 2.0) / df)
    elif distribution == "contaminated_normal":
        p = contamination_probability
        inlier_variance = (1.0 - p * 9.0) / (1.0 - p)
        scale = 3.0 if rng.random() < p else sqrt(inlier_variance)
        z = z * scale
    return z


def _solve_gls(y_blocks: list[np.ndarray], covariance_blocks: list[np.ndarray]) -> tuple[float, float]:
    numerator = 0.0
    denominator = 0.0
    for y, covariance in zip(y_blocks, covariance_blocks):
        ones = np.ones(len(y), dtype=float)
        solved_y = np.linalg.solve(covariance, y)
        solved_ones = np.linalg.solve(covariance, ones)
        numerator += float(ones @ solved_y)
        denominator += float(ones @ solved_ones)
    if denominator <= 0 or not isfinite(denominator):
        raise ValueError("GLS covariance matrix is not positive definite")
    return numerator / denominator, sqrt(1.0 / denominator)


def _solve_naive_independence(y_blocks: list[np.ndarray], covariance_blocks: list[np.ndarray]) -> tuple[float, float]:
    numerator = 0.0
    denominator = 0.0
    for y, covariance in zip(y_blocks, covariance_blocks):
        weights = 1.0 / np.diag(covariance)
        numerator += float(weights @ y)
        denominator += float(np.sum(weights))
    if denominator <= 0 or not isfinite(denominator):
        raise ValueError("Independence weights are invalid")
    return numerator / denominator, sqrt(1.0 / denominator)


def _summary(errors: list[float], covered: list[float], widths: list[float], requested: int) -> dict[str, Any]:
    n = len(errors)
    coverage = fsum(covered) / len(covered) if covered else None
    return {
        "valid_replications": n,
        "convergence_failures": requested - n,
        "valid_replication_rate": n / requested,
        "bias": fsum(errors) / n if n else None,
        "bias_monte_carlo_se": stdev(errors) / sqrt(n) if n > 1 else None,
        "root_mean_squared_error": sqrt(fsum(x * x for x in errors) / n) if n else None,
        "empirical_standard_deviation": stdev(errors) if n > 1 else None,
        "nominal_95_coverage": coverage,
        "coverage_monte_carlo_se": sqrt(coverage * (1 - coverage) / len(covered)) if covered else None,
        "mean_interval_width": fsum(widths) / len(widths) if widths else None,
    }


def run_robustness_benchmark(config: dict[str, Any]) -> dict[str, Any]:
    """Run a bounded deterministic DGP benchmark with optional shared-control dependence."""
    cfg = validate_robustness_config(config)
    rng = np.random.default_rng(cfg["seed"])
    k = cfg["number_of_studies"]
    reps = cfg["replications"]
    arms_per_study = 2 if cfg["within_study_dependence"] == "shared_control_two_arm" else 1
    rho = cfg["shared_control_correlation"]
    mu = cfg["true_mean"]
    tau = sqrt(cfg["true_tau_squared"])
    zcrit = float(norm.ppf(0.975))

    estimators = {
        "naive_independence": {"errors": [], "covered": [], "widths": []},
        "gls_known_covariance": {"errors": [], "covered": [], "widths": []},
    }
    failures = {name: 0 for name in estimators}
    example_covariance: list[list[float]] | None = None
    min_eigenvalue = float("inf")
    max_condition_number = 0.0

    for _ in range(reps):
        if cfg["within_study_se_design"] == "balanced":
            ses = np.full((k, arms_per_study), cfg["within_study_se"], dtype=float)
        else:
            ses = rng.uniform(cfg["min_within_study_se"], cfg["max_within_study_se"], size=(k, arms_per_study))
        effect_noise = _standardized_marginal(
            rng, k * arms_per_study, cfg["effect_distribution"], df=cfg["effect_t_df"],
            shape=cfg["skew_normal_shape"], contamination_probability=cfg["contamination_probability"],
        ).reshape(k, arms_per_study)
        true_effects = mu + tau * effect_noise
        y_blocks: list[np.ndarray] = []
        covariance_blocks: list[np.ndarray] = []
        for study_index in range(k):
            se_vec = ses[study_index]
            if arms_per_study == 1:
                sampling_cov = np.asarray([[se_vec[0] ** 2]], dtype=float)
                sample_noise = np.asarray([rng.normal()])
                if cfg["sampling_distribution"] != "normal":
                    sample_noise = _sampling_noise(
                        rng, 0.0, cfg["sampling_distribution"], cfg["sampling_t_df"], cfg["contamination_probability"]
                    )[:1]
                sample_error = se_vec * sample_noise
            else:
                sampling_cov = np.asarray([
                    [se_vec[0] ** 2, rho * se_vec[0] * se_vec[1]],
                    [rho * se_vec[0] * se_vec[1], se_vec[1] ** 2],
                ], dtype=float)
                correlation_noise = _sampling_noise(
                    rng, rho, cfg["sampling_distribution"], cfg["sampling_t_df"], cfg["contamination_probability"]
                )
                sample_error = se_vec * correlation_noise
            total_cov = sampling_cov + np.eye(arms_per_study) * cfg["true_tau_squared"]
            # Cholesky and eigenvalue checks are explicit covariance safeguards.
            np.linalg.cholesky(total_cov)
            eigenvalues = np.linalg.eigvalsh(total_cov)
            min_eigenvalue = min(min_eigenvalue, float(eigenvalues[0]))
            max_condition_number = max(max_condition_number, float(np.linalg.cond(total_cov)))
            if example_covariance is None:
                example_covariance = total_cov.tolist()
            y_blocks.append(np.asarray(true_effects[study_index] + sample_error, dtype=float))
            covariance_blocks.append(total_cov)

        for name, solver in (("naive_independence", _solve_naive_independence),
                             ("gls_known_covariance", _solve_gls)):
            try:
                estimate, interval_se = solver(y_blocks, covariance_blocks)
                low, high = estimate - zcrit * interval_se, estimate + zcrit * interval_se
                estimators[name]["errors"].append(float(estimate - mu))
                estimators[name]["covered"].append(float(low <= mu <= high))
                estimators[name]["widths"].append(float(high - low))
            except (ValueError, ArithmeticError, np.linalg.LinAlgError, FloatingPointError):
                failures[name] += 1

    results = []
    for name, values in estimators.items():
        results.append({
            "estimator": name,
            **_summary(values["errors"], values["covered"], values["widths"], reps),
        })
        results[-1]["convergence_failures"] = failures[name]

    return {
        "schema": ROBUSTNESS_SCHEMA,
        "robustness_method_version": ROBUSTNESS_METHOD_VERSION,
        "data_generating_process": {
            "number_of_studies": k,
            "contrasts_per_study": arms_per_study,
            "total_contrasts": k * arms_per_study,
            "true_mean": mu,
            "true_tau_squared": cfg["true_tau_squared"],
            "effect_distribution": cfg["effect_distribution"],
            "effect_t_df": cfg["effect_t_df"] if cfg["effect_distribution"] == "student_t" else None,
            "skew_normal_shape": cfg["skew_normal_shape"] if cfg["effect_distribution"] == "skew_normal" else None,
            "sampling_distribution": cfg["sampling_distribution"],
            "sampling_t_df": cfg["sampling_t_df"] if cfg["sampling_distribution"] == "student_t" else None,
            "contamination_probability": cfg["contamination_probability"] if (
                cfg["effect_distribution"] == "contaminated_normal" or cfg["sampling_distribution"] == "contaminated_normal"
            ) else None,
            "within_study_se_design": cfg["within_study_se_design"],
            "within_study_dependence": cfg["within_study_dependence"],
            "shared_control_correlation_assumption": rho if arms_per_study == 2 else None,
            "random_effects_between_contrasts": "independent_within_study_by_design",
            "sampling_error_covariance": "known_block_diagonal_shared_control_structure" if arms_per_study == 2 else "diagonal",
            "covariance_matrix_example": example_covariance,
            "covariance_positive_definite": True,
            "minimum_observed_block_eigenvalue": min_eigenvalue,
            "maximum_observed_block_condition_number": max_condition_number,
        },
        "execution": {
            "replications": reps,
            "seed": cfg["seed"],
            "rng": "numpy.default_rng/PCG64",
            "confidence_level": 0.95,
            "interval_distribution": "normal_z",
            "covariance_knowledge": "oracle_known_from_simulation_design",
        },
        "estimator_results": results,
        "interpretation_limits": [
            "Synthetic-only operating-characteristic benchmark; not a real evidence synthesis.",
            "The shared-control correlation is an explicit simulation input, not inferred from arm sample sizes or clinical data.",
            "Random effects are independent across contrasts within a study; only sampling errors share the specified correlation.",
            "GLS is supplied the true covariance structure and true tau-squared (oracle benchmark); this does not test estimation of unknown covariance or heterogeneity.",
            "The naive estimator intentionally ignores off-diagonal covariance and is included as a comparator, not a recommended analysis.",
            "Normal-z intervals are exact only under the corresponding Gaussian known-covariance assumptions; non-normal coverage is an empirical stress test.",
            "No automatic pooling or adjustment is enabled in the production evidence-synthesis workflow.",
            "Simulation performance is not biological, clinical, causal, or therapeutic validation.",
        ],
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }


def run_gls_reference_crosscheck() -> dict[str, Any]:
    """Check the GLS block solver against Statsmodels GLS on a fixed fixture."""
    y_blocks = [np.asarray([0.2, 1.1]), np.asarray([0.5, 0.9]), np.asarray([1.4, 1.7])]
    covariance_blocks = [
        np.asarray([[0.8, 0.28], [0.28, 0.7]]),
        np.asarray([[0.9, 0.18], [0.18, 0.6]]),
        np.asarray([[0.5, 0.10], [0.10, 0.4]]),
    ]
    beta, se = _solve_gls(y_blocks, covariance_blocks)
    y = np.concatenate(y_blocks)
    covariance = np.zeros((len(y), len(y)), dtype=float)
    offset = 0
    for block in covariance_blocks:
        n = len(block)
        covariance[offset:offset+n, offset:offset+n] = block
        offset += n
    try:
        from statsmodels.regression.linear_model import GLS
        from importlib.metadata import version
        external = GLS(y, np.ones((len(y), 1)), sigma=covariance).fit()
        external_beta = float(external.params[0])
        # Statsmodels defaults to estimating a residual scale. Our GLS fixture
        # treats the supplied covariance as fully known, so request scale=1.
        external_se = float(np.sqrt(external.cov_params(scale=1.0)[0, 0]))
        passed = abs(beta - external_beta) <= 1e-10 and abs(se - external_se) <= 1e-10
        return {
            "status": "passed" if passed else "failed",
            "reference_implementation": "statsmodels.GLS",
            "reference_version": version("statsmodels"),
            "medusa_estimate": beta,
            "reference_estimate": external_beta,
            "absolute_estimate_difference": abs(beta - external_beta),
            "medusa_standard_error": se,
            "reference_standard_error": external_se,
            "absolute_standard_error_difference": abs(se - external_se),
            "tolerance": 1e-10,
        }
    except ImportError:
        return {
            "status": "partial",
            "reference_implementation": "statsmodels.GLS",
            "reference_version": "not-installed",
            "medusa_estimate": beta,
            "medusa_standard_error": se,
            "limitations": ["Independent Statsmodels comparison unavailable because the optional package is not installed."],
        }
