"""Experimental cluster-robust inference benchmarks for synthetic meta-analysis.

This module is a bounded methods laboratory. It evaluates working-covariance
misspecification and cluster-robust sandwich corrections (CR0, CR1-G, CR2)
for an intercept-only weighted GLS estimator. CR2 uses the bias-reduced
linearization adjustment under a whitened working-independence target and a
scalar Satterthwaite approximation. It is not a general-purpose RVE engine,
not a drop-in replacement for clubSandwich, and never authorizes production
pooling.
"""
from __future__ import annotations

from math import fsum, isfinite, sqrt
from statistics import stdev
from typing import Any

import numpy as np
from scipy.stats import norm, t

DEPENDENCE_INFERENCE_METHOD_VERSION = "1.0.0"
DEPENDENCE_INFERENCE_SCHEMA = "medusa.synthetic-dependence-inference.v1"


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


def validate_dependence_inference_config(config: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(config, dict):
        raise ValueError("dependence-inference configuration must be an object")
    allowed = {
        "number_of_studies", "replications", "effects_per_study", "cluster_size_design",
        "true_mean", "true_tau_squared", "within_study_se_design", "within_study_se",
        "min_within_study_se", "max_within_study_se", "true_within_cluster_correlation",
        "working_within_cluster_correlation", "working_tau_squared", "study_effect_distribution",
        "sampling_distribution", "study_effect_t_df", "sampling_t_df", "seed",
    }
    extra = sorted(set(config) - allowed)
    if extra:
        raise ValueError(f"Unsupported dependence-inference configuration fields: {', '.join(extra)}")

    studies = config.get("number_of_studies", 12)
    if isinstance(studies, bool) or not isinstance(studies, int) or not 6 <= studies <= 60:
        raise ValueError("number_of_studies must be an integer between 6 and 60")
    reps = config.get("replications", 1000)
    if isinstance(reps, bool) or not isinstance(reps, int) or not 100 <= reps <= 5000:
        raise ValueError("replications must be an integer between 100 and 5000")
    effects = config.get("effects_per_study", 3)
    if isinstance(effects, bool) or not isinstance(effects, int) or not 2 <= effects <= 6:
        raise ValueError("effects_per_study must be an integer between 2 and 6")
    if studies * reps * effects > 250_000:
        raise ValueError("number_of_studies * replications * effects_per_study must not exceed 250000")
    seed = config.get("seed", 20261107)
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= 2**32 - 1:
        raise ValueError("seed must be an integer between 0 and 2^32-1")

    cluster_design = config.get("cluster_size_design", "balanced")
    if not isinstance(cluster_design, str) or cluster_design not in {"balanced", "unbalanced"}:
        raise ValueError("cluster_size_design must be 'balanced' or 'unbalanced'")
    se_design = config.get("within_study_se_design", "heterogeneous")
    if not isinstance(se_design, str) or se_design not in {"balanced", "heterogeneous"}:
        raise ValueError("within_study_se_design must be 'balanced' or 'heterogeneous'")
    study_dist = config.get("study_effect_distribution", "normal")
    if not isinstance(study_dist, str) or study_dist not in {"normal", "student_t"}:
        raise ValueError("study_effect_distribution must be 'normal' or 'student_t'")
    sampling_dist = config.get("sampling_distribution", "normal")
    if not isinstance(sampling_dist, str) or sampling_dist not in {"normal", "student_t"}:
        raise ValueError("sampling_distribution must be 'normal' or 'student_t'")

    normalized: dict[str, Any] = {
        "number_of_studies": studies,
        "replications": reps,
        "effects_per_study": effects,
        "cluster_size_design": cluster_design,
        "true_mean": _number(config.get("true_mean", 0.0), "true_mean", minimum=-100000, maximum=100000),
        "true_tau_squared": _number(config.get("true_tau_squared", 0.25), "true_tau_squared", minimum=0, maximum=10000),
        "true_within_cluster_correlation": _number(config.get("true_within_cluster_correlation", 0.5), "true_within_cluster_correlation", minimum=0, maximum=0.95),
        "working_within_cluster_correlation": _number(config.get("working_within_cluster_correlation", 0.0), "working_within_cluster_correlation", minimum=0, maximum=0.95),
        "working_tau_squared": _number(config.get("working_tau_squared", 0.25), "working_tau_squared", minimum=0, maximum=10000),
        "study_effect_distribution": study_dist,
        "sampling_distribution": sampling_dist,
        "study_effect_t_df": _number(config.get("study_effect_t_df", 5), "study_effect_t_df", minimum=3, maximum=100),
        "sampling_t_df": _number(config.get("sampling_t_df", 5), "sampling_t_df", minimum=3, maximum=100),
        "within_study_se_design": se_design,
        "seed": seed,
    }
    if se_design == "balanced":
        normalized["within_study_se"] = _number(config.get("within_study_se", 0.5), "within_study_se", minimum=1e-6, maximum=100)
    else:
        low = _number(config.get("min_within_study_se", 0.2), "min_within_study_se", minimum=1e-6, maximum=100)
        high = _number(config.get("max_within_study_se", 0.9), "max_within_study_se", minimum=1e-6, maximum=100)
        if high <= low:
            raise ValueError("max_within_study_se must be greater than min_within_study_se")
        normalized.update({"min_within_study_se": low, "max_within_study_se": high})
    return normalized


def _standardized_t(rng: np.random.Generator, df: float, size: int | tuple[int, ...] = 1) -> np.ndarray:
    return rng.standard_t(df, size=size) / sqrt(df / (df - 2.0))


def _exchangeable_covariance(se: np.ndarray, rho: float, tau_squared: float) -> np.ndarray:
    n = len(se)
    correlation = np.full((n, n), rho, dtype=float)
    np.fill_diagonal(correlation, 1.0)
    covariance = np.diag(se) @ correlation @ np.diag(se)
    covariance += tau_squared * np.ones((n, n), dtype=float)
    # Force symmetric arithmetic before Cholesky/eigenvalue checks.
    return (covariance + covariance.T) / 2.0


def _symmetric_inverse_sqrt(matrix: np.ndarray) -> np.ndarray:
    values, vectors = np.linalg.eigh((matrix + matrix.T) / 2.0)
    if np.min(values) <= 1e-10:
        raise ValueError("CR2 leverage adjustment is singular or not positive definite")
    return (vectors * (1.0 / np.sqrt(values))) @ vectors.T


def _working_gls_transform(y_blocks: list[np.ndarray], se_blocks: list[np.ndarray],
                           working_tau_squared: float, working_rho: float
                           ) -> tuple[np.ndarray, np.ndarray, list[np.ndarray], float, float]:
    whitened_y: list[np.ndarray] = []
    whitened_x: list[np.ndarray] = []
    indices: list[slice] = []
    offset = 0
    min_eig = float("inf")
    max_cond = 0.0
    for y, se in zip(y_blocks, se_blocks):
        covariance = _exchangeable_covariance(se, working_rho, working_tau_squared)
        eigenvalues = np.linalg.eigvalsh(covariance)
        min_eig = min(min_eig, float(eigenvalues[0]))
        max_cond = max(max_cond, float(np.linalg.cond(covariance)))
        chol = np.linalg.cholesky(covariance)
        whitened_y.append(np.linalg.solve(chol, y))
        whitened_x.append(np.linalg.solve(chol, np.ones(len(y), dtype=float)))
        indices.append(slice(offset, offset + len(y)))
        offset += len(y)
    z = np.concatenate(whitened_y)
    x = np.concatenate(whitened_x)
    information = float(x @ x)
    if not isfinite(information) or information <= 1e-12:
        raise ValueError("working GLS information is singular")
    beta = float(x @ z / information)
    return z, x, [np.arange(s.start, s.stop) for s in indices], beta, 1.0 / information


def _cluster_robust_variances(z: np.ndarray, x: np.ndarray, indices: list[np.ndarray]
                              ) -> dict[str, tuple[float, float]]:
    """Return (variance, Satterthwaite df) for CR0, CR1-G, and CR2.

    CR2 follows bias-reduced linearization for an intercept-only whitened GLS
    model with identity working target covariance. The scalar df is computed
    from the quadratic-form Satterthwaite approximation.
    """
    information = float(x @ x)
    beta = float(x @ z / information)
    residual = z - x * beta
    bread = 1.0 / information
    cluster_scores_cr0: list[float] = []
    cluster_scores_cr2: list[float] = []
    n = len(z)
    l_rows: list[np.ndarray] = []

    for idx in indices:
        xi = x[idx]
        ri = residual[idx]
        hii = np.outer(xi, xi) * bread
        adjustment = _symmetric_inverse_sqrt(np.eye(len(idx)) - hii)
        cluster_scores_cr0.append(float(xi @ ri))
        cluster_scores_cr2.append(float(xi @ adjustment @ ri))
        # Linear map from the full whitened response to the adjusted cluster score,
        # constructed without allocating the dense N x N residual-maker matrix.
        adjusted_design = np.asarray(xi @ adjustment, dtype=float)
        leverage_scalar = float(adjusted_design @ xi)
        linear_map = -leverage_scalar * x / information
        linear_map = linear_map.copy()
        linear_map[idx] += adjusted_design
        l_rows.append(linear_map)

    meat_cr0 = fsum(score * score for score in cluster_scores_cr0)
    cr0 = bread * bread * meat_cr0
    clusters = len(indices)
    cr1 = cr0 * clusters / (clusters - 1.0)
    cr2 = bread * bread * fsum(score * score for score in cluster_scores_cr2)

    # Under the whitened working Gaussian target, CR2 variance is a quadratic
    # form z'Pz. Its Satterthwaite df is tr(P)^2 / tr(P^2).
    l_matrix = np.vstack(l_rows)
    gram = l_matrix @ l_matrix.T
    trace_p = float(np.sum(l_matrix * l_matrix))
    trace_p2 = float(np.sum(gram * gram))
    df = trace_p * trace_p / trace_p2 if trace_p2 > 1e-16 else float("nan")
    if not isfinite(df) or df <= 0:
        raise ValueError("CR2 Satterthwaite degrees of freedom could not be computed")
    return {"CR0": (cr0, clusters - 1.0), "CR1_G": (cr1, clusters - 1.0), "CR2": (cr2, df)}


def _record_metric(bucket: dict[str, list[float]], estimate: float, se: float,
                   low: float, high: float, truth: float, df: float | None) -> None:
    bucket["errors"].append(float(estimate - truth))
    bucket["covered"].append(float(low <= truth <= high))
    bucket["widths"].append(float(high - low))
    bucket["ses"].append(float(se))
    if df is not None:
        bucket["dfs"].append(float(df))


def _summarize(bucket: dict[str, list[float]], requested: int) -> dict[str, Any]:
    errors = bucket["errors"]
    n = len(errors)
    coverage = fsum(bucket["covered"]) / len(bucket["covered"]) if bucket["covered"] else None
    return {
        "valid_replications": n,
        "convergence_failures": requested - n,
        "valid_replication_rate": n / requested,
        "bias": fsum(errors) / n if n else None,
        "bias_monte_carlo_se": stdev(errors) / sqrt(n) if n > 1 else None,
        "root_mean_squared_error": sqrt(fsum(x * x for x in errors) / n) if n else None,
        "nominal_95_coverage": coverage,
        "coverage_monte_carlo_se": sqrt(coverage * (1.0 - coverage) / len(bucket["covered"])) if bucket["covered"] else None,
        "mean_interval_width": fsum(bucket["widths"]) / len(bucket["widths"]) if bucket["widths"] else None,
        "mean_standard_error": fsum(bucket["ses"]) / len(bucket["ses"]) if bucket["ses"] else None,
        "mean_satterthwaite_df": fsum(bucket["dfs"]) / len(bucket["dfs"]) if bucket["dfs"] else None,
        "minimum_satterthwaite_df": min(bucket["dfs"]) if bucket["dfs"] else None,
    }


def run_dependence_inference_benchmark(config: dict[str, Any]) -> dict[str, Any]:
    """Run bounded synthetic clustered-mean GLS/RVE simulation.

    Independent sampling units are studies/clusters. Multiple effects from one
    study share a study random intercept and can have correlated sampling
    errors. Working covariance may differ from the true covariance.
    """
    cfg = validate_dependence_inference_config(config)
    rng = np.random.default_rng(cfg["seed"])
    g = cfg["number_of_studies"]
    reps = cfg["replications"]
    mu = cfg["true_mean"]
    true_tau = cfg["true_tau_squared"]
    true_rho = cfg["true_within_cluster_correlation"]
    work_tau = cfg["working_tau_squared"]
    work_rho = cfg["working_within_cluster_correlation"]
    names = ["working_model", "CR0", "CR1_G", "CR2_Satterthwaite"]
    buckets = {name: {key: [] for key in ["errors", "covered", "widths", "ses", "dfs"]} for name in names}
    failures = {name: 0 for name in names}
    min_true_eig = float("inf")
    min_work_eig = float("inf")
    max_true_cond = 0.0
    max_work_cond = 0.0
    example_true_cov = None
    example_work_cov = None
    cluster_size_counts: dict[str, int] = {}

    for _ in range(reps):
        y_blocks: list[np.ndarray] = []
        se_blocks: list[np.ndarray] = []
        cluster_sizes: list[int] = []
        for _study in range(g):
            if cfg["cluster_size_design"] == "balanced":
                q = cfg["effects_per_study"]
            else:
                q = int(rng.integers(2, cfg["effects_per_study"] + 1))
            cluster_sizes.append(q)
            if cfg["within_study_se_design"] == "balanced":
                se = np.full(q, cfg["within_study_se"], dtype=float)
            else:
                se = rng.uniform(cfg["min_within_study_se"], cfg["max_within_study_se"], size=q)
            if cfg["study_effect_distribution"] == "normal":
                study_effect = float(rng.normal())
            else:
                study_effect = float(_standardized_t(rng, cfg["study_effect_t_df"])[0])
            latent = mu + sqrt(true_tau) * study_effect
            corr = np.full((q, q), true_rho, dtype=float)
            np.fill_diagonal(corr, 1.0)
            chol = np.linalg.cholesky(corr)
            sample_noise = chol @ rng.normal(size=q)
            if cfg["sampling_distribution"] == "student_t":
                scale = sqrt(rng.chisquare(cfg["sampling_t_df"]) / cfg["sampling_t_df"])
                sample_noise = sample_noise / scale * sqrt((cfg["sampling_t_df"] - 2.0) / cfg["sampling_t_df"])
            y = latent + se * sample_noise
            true_cov = _exchangeable_covariance(se, true_rho, true_tau)
            work_cov = _exchangeable_covariance(se, work_rho, work_tau)
            true_eigen = np.linalg.eigvalsh(true_cov)
            work_eigen = np.linalg.eigvalsh(work_cov)
            min_true_eig = min(min_true_eig, float(true_eigen[0]))
            min_work_eig = min(min_work_eig, float(work_eigen[0]))
            max_true_cond = max(max_true_cond, float(np.linalg.cond(true_cov)))
            max_work_cond = max(max_work_cond, float(np.linalg.cond(work_cov)))
            if example_true_cov is None:
                example_true_cov = true_cov.tolist()
                example_work_cov = work_cov.tolist()
            y_blocks.append(np.asarray(y, dtype=float))
            se_blocks.append(np.asarray(se, dtype=float))
        for size in cluster_sizes:
            cluster_size_counts[str(size)] = cluster_size_counts.get(str(size), 0) + 1

        try:
            z, x, indices, beta, model_variance = _working_gls_transform(
                y_blocks, se_blocks, work_tau, work_rho
            )
            model_se = sqrt(model_variance)
            model_crit = float(norm.ppf(0.975))
            replication_records = [("working_model", beta, model_se,
                                    beta - model_crit * model_se, beta + model_crit * model_se, None)]
            robust = _cluster_robust_variances(z, x, indices)
            for key, bucket_name in [("CR0", "CR0"), ("CR1_G", "CR1_G"), ("CR2", "CR2_Satterthwaite")]:
                variance, df = robust[key]
                if not isfinite(variance) or variance < 0:
                    raise ValueError(f"{key} variance is invalid")
                se_est = sqrt(variance)
                if se_est == 0.0:
                    low = high = beta
                else:
                    critical = float(t.ppf(0.975, df))
                    low, high = beta - critical * se_est, beta + critical * se_est
                replication_records.append((bucket_name, beta, se_est, low, high, df))
            # Commit the replication to all methods only after every correction
            # (including CR2 and its df) is valid.
            for bucket_name, estimate, se_est, low, high, df in replication_records:
                _record_metric(buckets[bucket_name], estimate, se_est, low, high, mu, df)
        except (ValueError, ArithmeticError, np.linalg.LinAlgError, FloatingPointError):
            for name in names:
                failures[name] += 1

    summary = []
    for name in names:
        summary.append({"estimator": name, **_summarize(buckets[name], reps)})
        # All four estimators use the same fitted coefficient; a failed CR2
        # correction invalidates the replication for a coherent comparison.
        summary[-1]["convergence_failures"] = failures[name]

    return {
        "schema": DEPENDENCE_INFERENCE_SCHEMA,
        "dependence_inference_method_version": DEPENDENCE_INFERENCE_METHOD_VERSION,
        "data_generating_process": {
            "independent_clusters": g,
            "maximum_effects_per_cluster": cfg["effects_per_study"],
            "cluster_size_design": cfg["cluster_size_design"],
            "observed_cluster_size_counts_across_replications": cluster_size_counts,
            "true_mean": mu,
            "true_tau_squared": true_tau,
            "true_within_cluster_sampling_correlation": true_rho,
            "working_covariance_tau_squared": work_tau,
            "working_within_cluster_correlation": work_rho,
            "working_covariance_matches_true_covariance": bool(abs(true_rho - work_rho) < 1e-12 and abs(true_tau - work_tau) < 1e-12),
            "study_effect_distribution": cfg["study_effect_distribution"],
            "study_effect_t_df": cfg["study_effect_t_df"] if cfg["study_effect_distribution"] == "student_t" else None,
            "sampling_distribution": cfg["sampling_distribution"],
            "sampling_t_df": cfg["sampling_t_df"] if cfg["sampling_distribution"] == "student_t" else None,
            "within_study_se_design": cfg["within_study_se_design"],
            "true_covariance_example": example_true_cov,
            "working_covariance_example": example_work_cov,
            "true_covariance_positive_definite": True,
            "working_covariance_positive_definite": True,
            "minimum_true_covariance_eigenvalue": min_true_eig,
            "minimum_working_covariance_eigenvalue": min_work_eig,
            "maximum_true_covariance_condition_number": max_true_cond,
            "maximum_working_covariance_condition_number": max_work_cond,
        },
        "execution": {
            "replications": reps,
            "seed": cfg["seed"],
            "rng": "numpy.default_rng/PCG64",
            "confidence_level": 0.95,
            "independent_unit": "study_cluster",
            "working_estimator": "intercept_only_weighted_GLS",
            "CR0": "uncorrected_cluster_sandwich; t_reference_df=G-1",
            "CR1_G": "CR0_variance_times_G_over_G_minus_1; t_reference_df=G-1",
            "CR2": "bias_reduced_linearization_under_whitened_identity_target; scalar_Satterthwaite_df",
            "satterthwaite_assumption": "quadratic-form approximation under the declared whitened Gaussian working target",
        },
        "estimator_results": summary,
        "interpretation_limits": [
            "Synthetic-only operating-characteristic benchmark; not a real evidence synthesis.",
            "The number of independent units is the number of study clusters, not the number of effect-size rows.",
            "CR0 and CR1_G are included as transparent comparators and can have poor small-sample coverage.",
            "CR2 is a scalar intercept-only implementation using a whitened identity working target; it is not a complete clubSandwich-compatible implementation.",
            "The Satterthwaite degrees of freedom rely on a quadratic-form approximation under the stated working model; misspecification and non-normality are stress tests, not guaranteed coverage conditions.",
            "The working covariance is analyst-specified and may differ from the true simulation covariance; robust inference is not guaranteed under few clusters.",
            "No moderators, multi-parameter contrasts, meta-regression, or production covariance estimation are implemented.",
            "No automatic pooling or adjustment is enabled in the production evidence-synthesis workflow.",
            "Simulation performance is not biological, clinical, causal, or therapeutic validation.",
        ],
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }


def run_cr0_reference_crosscheck() -> dict[str, Any]:
    """Cross-check the CR0 scalar WLS sandwich variance against Statsmodels."""
    y = np.asarray([0.2, 0.7, 1.1, 0.4, 1.4, 1.0, 0.5, 0.9], dtype=float)
    weights = np.asarray([1.0, 1.5, 0.8, 1.2, 0.7, 1.1, 1.3, 0.9], dtype=float)
    groups = np.asarray([0, 0, 1, 1, 2, 2, 3, 3])
    x = np.sqrt(weights)
    z = x * y
    information = float(x @ x)
    beta = float(x @ z / information)
    residual = z - x * beta
    score_sum = 0.0
    for group in np.unique(groups):
        mask = groups == group
        score_sum += float(x[mask] @ residual[mask]) ** 2
    medusa_variance = (1.0 / information) ** 2 * score_sum
    try:
        from importlib.metadata import version
        from statsmodels.regression.linear_model import WLS
        from statsmodels.stats.sandwich_covariance import cov_cluster
        fit = WLS(y, np.ones((len(y), 1)), weights=weights).fit()
        external = cov_cluster(fit, groups, use_correction=False)
        external_variance = float(external[0, 0])
        difference = abs(medusa_variance - external_variance)
        passed = difference <= 1e-10
        return {
            "status": "passed" if passed else "failed",
            "reference_implementation": "statsmodels.WLS + cov_cluster(use_correction=False)",
            "reference_version": version("statsmodels"),
            "medusa_coefficient": beta,
            "reference_coefficient": float(fit.params[0]),
            "medusa_CR0_variance": medusa_variance,
            "reference_CR0_variance": external_variance,
            "absolute_variance_difference": difference,
            "tolerance": 1e-10,
        }
    except ImportError:
        return {
            "status": "partial",
            "reference_implementation": "statsmodels.WLS + cov_cluster",
            "reference_version": "not-installed",
            "medusa_coefficient": beta,
            "medusa_CR0_variance": medusa_variance,
            "limitations": ["Statsmodels is unavailable; external CR0 cross-check was not executed."],
        }
