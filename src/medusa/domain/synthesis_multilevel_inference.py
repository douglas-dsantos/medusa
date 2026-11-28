"""Synthetic one-moderator GLS/RVE benchmarks for clustered meta-regression.

This module is intentionally bounded: one study-level moderator, independent
study clusters, a random-intercept data-generating process, analyst-declared
working covariance, and CR0/CR1-G/CR2/CR3 cluster sandwich comparators. CR2 is
implemented for a whitened identity target with coefficient-specific scalar
Satterthwaite degrees of freedom. It is not a general clubSandwich replacement.
"""
from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version
from math import fsum, isfinite, sqrt
from statistics import stdev
from typing import Any
import shutil

import numpy as np
from scipy.stats import t

MULTILEVEL_METHOD_VERSION = "1.0.0"
MULTILEVEL_SCHEMA = "medusa.synthetic-multilevel-inference.v1"


def _number(value: Any, name: str, *, minimum: float | None = None,
            maximum: float | None = None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number")
    value = float(value)
    if not isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    if minimum is not None and value < minimum:
        raise ValueError(f"{name} must be >= {minimum}")
    if maximum is not None and value > maximum:
        raise ValueError(f"{name} must be <= {maximum}")
    return value


def validate_multilevel_config(config: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(config, dict):
        raise ValueError("multilevel configuration must be an object")
    allowed = {
        "number_of_studies", "replications", "effects_per_study", "cluster_size_design",
        "true_intercept", "true_moderator_effect", "true_tau_squared", "working_tau_squared",
        "true_within_cluster_correlation", "working_within_cluster_correlation",
        "study_effect_distribution", "study_effect_t_df", "sampling_distribution",
        "sampling_t_df", "within_study_se_design", "within_study_se",
        "min_within_study_se", "max_within_study_se", "seed",
    }
    extra = sorted(set(config) - allowed)
    if extra:
        raise ValueError(f"Unsupported multilevel configuration fields: {', '.join(extra)}")
    studies = config.get("number_of_studies", 16)
    if isinstance(studies, bool) or not isinstance(studies, int) or not 8 <= studies <= 80:
        raise ValueError("number_of_studies must be an integer between 8 and 80")
    reps = config.get("replications", 1000)
    if isinstance(reps, bool) or not isinstance(reps, int) or not 100 <= reps <= 4000:
        raise ValueError("replications must be an integer between 100 and 4000")
    effects = config.get("effects_per_study", 3)
    if isinstance(effects, bool) or not isinstance(effects, int) or not 2 <= effects <= 6:
        raise ValueError("effects_per_study must be an integer between 2 and 6")
    if studies * reps * effects > 300_000:
        raise ValueError("number_of_studies * replications * effects_per_study must not exceed 300000")
    seed = config.get("seed", 20261107)
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= 2**32 - 1:
        raise ValueError("seed must be an integer between 0 and 2^32-1")
    cluster_design = config.get("cluster_size_design", "unbalanced")
    if not isinstance(cluster_design, str) or cluster_design not in {"balanced", "unbalanced"}:
        raise ValueError("cluster_size_design must be 'balanced' or 'unbalanced'")
    se_design = config.get("within_study_se_design", "heterogeneous")
    if not isinstance(se_design, str) or se_design not in {"balanced", "heterogeneous"}:
        raise ValueError("within_study_se_design must be 'balanced' or 'heterogeneous'")
    study_dist = config.get("study_effect_distribution", "normal")
    sample_dist = config.get("sampling_distribution", "normal")
    if not isinstance(study_dist, str) or study_dist not in {"normal", "student_t"}:
        raise ValueError("study_effect_distribution must be 'normal' or 'student_t'")
    if not isinstance(sample_dist, str) or sample_dist not in {"normal", "student_t"}:
        raise ValueError("sampling_distribution must be 'normal' or 'student_t'")
    normalized: dict[str, Any] = {
        "number_of_studies": studies,
        "replications": reps,
        "effects_per_study": effects,
        "cluster_size_design": cluster_design,
        "true_intercept": _number(config.get("true_intercept", 0.0), "true_intercept", minimum=-1e5, maximum=1e5),
        "true_moderator_effect": _number(config.get("true_moderator_effect", 0.5), "true_moderator_effect", minimum=-1e5, maximum=1e5),
        "true_tau_squared": _number(config.get("true_tau_squared", 0.25), "true_tau_squared", minimum=0, maximum=1e4),
        "working_tau_squared": _number(config.get("working_tau_squared", 0.25), "working_tau_squared", minimum=0, maximum=1e4),
        "true_within_cluster_correlation": _number(config.get("true_within_cluster_correlation", 0.5), "true_within_cluster_correlation", minimum=0, maximum=0.95),
        "working_within_cluster_correlation": _number(config.get("working_within_cluster_correlation", 0.0), "working_within_cluster_correlation", minimum=0, maximum=0.95),
        "study_effect_distribution": study_dist,
        "study_effect_t_df": _number(config.get("study_effect_t_df", 5), "study_effect_t_df", minimum=3, maximum=100),
        "sampling_distribution": sample_dist,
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


def _standardized_t(rng: np.random.Generator, df: float) -> float:
    return float(rng.standard_t(df) / sqrt(df / (df - 2.0)))


def _exchangeable_covariance(se: np.ndarray, rho: float, tau_squared: float) -> np.ndarray:
    q = len(se)
    corr = np.full((q, q), rho, dtype=float)
    np.fill_diagonal(corr, 1.0)
    cov = np.diag(se) @ corr @ np.diag(se)
    cov += tau_squared * np.ones((q, q), dtype=float)
    return (cov + cov.T) / 2.0


def _symmetric_power(matrix: np.ndarray, power: float) -> np.ndarray:
    values, vectors = np.linalg.eigh((matrix + matrix.T) / 2.0)
    if float(values.min()) <= 1e-10:
        raise ValueError("cluster leverage adjustment is singular or not positive definite")
    return (vectors * np.power(values, power)) @ vectors.T


def _fit_whitened_gls(y_blocks: list[np.ndarray], se_blocks: list[np.ndarray],
                      moderator_blocks: list[float], tau_squared: float,
                      rho: float) -> tuple[np.ndarray, np.ndarray, list[np.ndarray], np.ndarray, np.ndarray, float]:
    z_blocks: list[np.ndarray] = []
    x_blocks: list[np.ndarray] = []
    indices: list[np.ndarray] = []
    offset = 0
    min_eig = float("inf")
    max_condition = 0.0
    for y, se, moderator in zip(y_blocks, se_blocks, moderator_blocks):
        cov = _exchangeable_covariance(se, rho, tau_squared)
        eig = np.linalg.eigvalsh(cov)
        min_eig = min(min_eig, float(eig[0]))
        max_condition = max(max_condition, float(np.linalg.cond(cov)))
        chol = np.linalg.cholesky(cov)
        x_raw = np.column_stack([np.ones(len(y)), np.full(len(y), moderator)])
        z_blocks.append(np.linalg.solve(chol, y))
        x_blocks.append(np.linalg.solve(chol, x_raw))
        indices.append(np.arange(offset, offset + len(y)))
        offset += len(y)
    z = np.concatenate(z_blocks)
    x = np.vstack(x_blocks)
    information = x.T @ x
    if np.linalg.matrix_rank(information) < 2:
        raise ValueError("moderator design is rank deficient")
    bread = np.linalg.inv(information)
    beta = bread @ x.T @ z
    return z, x, indices, beta, bread, max_condition


def _coefficient_satterthwaite_df(x: np.ndarray, bread: np.ndarray, indices: list[np.ndarray],
                                  adjustments: list[np.ndarray], coefficient: int) -> float:
    n, p = x.shape
    residual_maker = np.eye(n) - x @ bread @ x.T
    contrast = np.zeros(p, dtype=float)
    contrast[coefficient] = 1.0
    maps: list[np.ndarray] = []
    for idx, adjustment in zip(indices, adjustments):
        xg = x[idx]
        left = contrast @ bread @ xg.T @ adjustment
        maps.append(left @ residual_maker[idx, :])
    l_matrix = np.vstack(maps)
    trace_p = float(np.sum(l_matrix * l_matrix))
    gram = l_matrix @ l_matrix.T
    trace_p2 = float(np.sum(gram * gram))
    if trace_p2 <= 1e-18 or trace_p <= 1e-18:
        raise ValueError("Satterthwaite degrees of freedom are not identifiable")
    df = trace_p * trace_p / trace_p2
    if not isfinite(df) or df <= 0:
        raise ValueError("Satterthwaite degrees of freedom are invalid")
    return float(df)


def _cluster_covariance_estimators(z: np.ndarray, x: np.ndarray, indices: list[np.ndarray],
                                   bread: np.ndarray) -> dict[str, tuple[np.ndarray, list[float] | None]]:
    """Return robust covariance matrices and CR2 coefficient-specific dfs.

    CR2 uses A_g=(I-H_gg)^(-1/2); CR3 uses A_g=(I-H_gg)^(-1).
    Both refer to an identity target after block GLS whitening.
    """
    p = x.shape[1]
    beta = bread @ x.T @ z
    residual = z - x @ beta
    n = len(z)
    covariances: dict[str, np.ndarray] = {}
    df_cr2: list[float] = []
    for method in ("CR0", "CR1_G", "CR2", "CR3"):
        meat = np.zeros((p, p), dtype=float)
        adjustments: list[np.ndarray] = []
        for idx in indices:
            xg = x[idx]
            rg = residual[idx]
            leverage_residual = np.eye(len(idx)) - xg @ bread @ xg.T
            if method == "CR2":
                adj = _symmetric_power(leverage_residual, -0.5)
            elif method == "CR3":
                adj = np.linalg.inv(leverage_residual)
            else:
                adj = np.eye(len(idx))
            adjustments.append(adj)
            score = xg.T @ adj @ rg
            meat += np.outer(score, score)
        covariance = bread @ meat @ bread
        if method == "CR1_G":
            g = len(indices)
            covariance *= g / (g - 1.0)
        covariances[method] = (covariance + covariance.T) / 2.0
        if method == "CR2":
            df_cr2 = [
                _coefficient_satterthwaite_df(x, bread, indices, adjustments, j)
                for j in range(p)
            ]
    return {
        "CR0": (covariances["CR0"], None),
        "CR1_G": (covariances["CR1_G"], None),
        "CR2": (covariances["CR2"], df_cr2),
        "CR3": (covariances["CR3"], None),
    }


def _metric_bucket() -> dict[str, list[float]]:
    return {key: [] for key in ("errors", "covered", "widths", "ses", "dfs", "rejected")}


def _summarize_bucket(bucket: dict[str, list[float]], requested: int, truth: float) -> dict[str, Any]:
    errors = bucket["errors"]
    n = len(errors)
    coverage = fsum(bucket["covered"]) / n if n else None
    return {
        "valid_replications": n,
        "convergence_failures": requested - n,
        "valid_replication_rate": n / requested,
        "bias": fsum(errors) / n if n else None,
        "bias_monte_carlo_se": stdev(errors) / sqrt(n) if n > 1 else None,
        "root_mean_squared_error": sqrt(fsum(v * v for v in errors) / n) if n else None,
        "nominal_95_coverage": coverage,
        "coverage_monte_carlo_se": sqrt(coverage * (1 - coverage) / n) if n and coverage is not None else None,
        "mean_interval_width": fsum(bucket["widths"]) / n if n else None,
        "mean_standard_error": fsum(bucket["ses"]) / n if n else None,
        "mean_satterthwaite_df": fsum(bucket["dfs"]) / len(bucket["dfs"]) if bucket["dfs"] else None,
        "minimum_satterthwaite_df": min(bucket["dfs"]) if bucket["dfs"] else None,
        "null_rejection_rate": fsum(bucket["rejected"]) / n if n and abs(truth) < 1e-12 else None,
        "rejection_rate_when_alternative_true": fsum(bucket["rejected"]) / n if n and abs(truth) >= 1e-12 else None,
    }


def _register(bucket: dict[str, list[float]], estimate: float, se: float, df: float,
              truth: float, *, with_satt: bool = False) -> None:
    critical = float(t.ppf(0.975, df))
    low, high = estimate - critical * se, estimate + critical * se
    bucket["errors"].append(float(estimate - truth))
    bucket["covered"].append(float(low <= truth <= high))
    bucket["widths"].append(float(high - low))
    bucket["ses"].append(float(se))
    bucket["rejected"].append(float(abs(estimate / se) > critical) if se > 0 else 0.0)
    if with_satt:
        bucket["dfs"].append(float(df))


def run_multilevel_inference_benchmark(config: dict[str, Any]) -> dict[str, Any]:
    """Run a one-moderator clustered GLS meta-regression simulation.

    Study clusters are independent. Within each study, repeated effects share
    a random intercept and correlated sampling errors. The fixed moderator is
    study-level and standardized. No variance components are estimated: the
    analyst-specified working covariance is compared with the true DGP.
    """
    cfg = validate_multilevel_config(config)
    rng = np.random.default_rng(cfg["seed"])
    g, reps = cfg["number_of_studies"], cfg["replications"]
    beta_true = np.asarray([cfg["true_intercept"], cfg["true_moderator_effect"]], dtype=float)
    methods = ["working_model", "CR0", "CR1_G", "CR2_Satterthwaite", "CR3"]
    names = ["intercept", "moderator"]
    buckets = {m: {n: _metric_bucket() for n in names} for m in methods}
    failures = {m: {n: 0 for n in names} for m in methods}
    cluster_size_counts: dict[str, int] = {}
    min_true_eig = float("inf")
    min_work_eig = float("inf")
    max_true_condition = 0.0
    max_work_condition = 0.0
    moderator_design_example: list[float] | None = None
    true_cov_example: list[list[float]] | None = None
    work_cov_example: list[list[float]] | None = None

    for _rep in range(reps):
        # A fixed, centered study-level moderator design avoids rare rank failures;
        # random permutation prevents any accidental ordering pattern by cluster ID.
        x_study = rng.permutation(np.linspace(-1.0, 1.0, g, dtype=float))
        x_study = (x_study - float(np.mean(x_study))) / float(np.std(x_study, ddof=0))
        y_blocks: list[np.ndarray] = []
        se_blocks: list[np.ndarray] = []
        moderator_blocks: list[float] = []
        true_covs: list[np.ndarray] = []
        work_covs: list[np.ndarray] = []
        for i in range(g):
            q = cfg["effects_per_study"] if cfg["cluster_size_design"] == "balanced" else int(rng.integers(2, cfg["effects_per_study"] + 1))
            cluster_size_counts[str(q)] = cluster_size_counts.get(str(q), 0) + 1
            if cfg["within_study_se_design"] == "balanced":
                se = np.full(q, cfg["within_study_se"], dtype=float)
            else:
                se = rng.uniform(cfg["min_within_study_se"], cfg["max_within_study_se"], size=q)
            u_standard = float(rng.normal()) if cfg["study_effect_distribution"] == "normal" else _standardized_t(rng, cfg["study_effect_t_df"])
            random_intercept = sqrt(cfg["true_tau_squared"]) * u_standard
            corr = np.full((q, q), cfg["true_within_cluster_correlation"], dtype=float)
            np.fill_diagonal(corr, 1.0)
            chol_corr = np.linalg.cholesky(corr)
            sample_noise = chol_corr @ rng.normal(size=q)
            if cfg["sampling_distribution"] == "student_t":
                scale = sqrt(rng.chisquare(cfg["sampling_t_df"]) / cfg["sampling_t_df"])
                sample_noise = sample_noise / scale * sqrt((cfg["sampling_t_df"] - 2.0) / cfg["sampling_t_df"])
            xg = float(x_study[i])
            y = beta_true[0] + beta_true[1] * xg + random_intercept + se * sample_noise
            true_cov = _exchangeable_covariance(se, cfg["true_within_cluster_correlation"], cfg["true_tau_squared"])
            work_cov = _exchangeable_covariance(se, cfg["working_within_cluster_correlation"], cfg["working_tau_squared"])
            true_eig = np.linalg.eigvalsh(true_cov)
            work_eig = np.linalg.eigvalsh(work_cov)
            min_true_eig = min(min_true_eig, float(true_eig[0]))
            min_work_eig = min(min_work_eig, float(work_eig[0]))
            max_true_condition = max(max_true_condition, float(np.linalg.cond(true_cov)))
            max_work_condition = max(max_work_condition, float(np.linalg.cond(work_cov)))
            y_blocks.append(np.asarray(y, dtype=float))
            se_blocks.append(np.asarray(se, dtype=float))
            moderator_blocks.append(xg)
            true_covs.append(true_cov)
            work_covs.append(work_cov)
        if moderator_design_example is None:
            moderator_design_example = x_study.tolist()
            true_cov_example = true_covs[0].tolist()
            work_cov_example = work_covs[0].tolist()
        try:
            z, x, indices, beta_hat, bread, _ = _fit_whitened_gls(
                y_blocks, se_blocks, moderator_blocks,
                cfg["working_tau_squared"], cfg["working_within_cluster_correlation"],
            )
            robust = _cluster_covariance_estimators(z, x, indices, bread)
            df_cluster = float(g - x.shape[1])
            if df_cluster <= 1:
                raise ValueError("insufficient independent clusters for t reference")
            estimator_summaries: dict[str, tuple[np.ndarray, list[float] | None, float]] = {
                "working_model": (bread, None, df_cluster),
                "CR0": (robust["CR0"][0], None, df_cluster),
                "CR1_G": (robust["CR1_G"][0], None, df_cluster),
                "CR2_Satterthwaite": (robust["CR2"][0], robust["CR2"][1], df_cluster),
                "CR3": (robust["CR3"][0], None, df_cluster),
            }
            for method in methods:
                covariance, dfs, default_df = estimator_summaries[method]
                for j, coef_name in enumerate(names):
                    variance = float(covariance[j, j])
                    if not isfinite(variance) or variance <= 0:
                        raise ValueError(f"{method} variance for {coef_name} is invalid")
                    df = float(dfs[j]) if dfs is not None else default_df
                    if not isfinite(df) or df <= 1e-6:
                        raise ValueError(f"{method} degrees of freedom for {coef_name} is invalid")
                    _register(buckets[method][coef_name], float(beta_hat[j]), sqrt(variance), df,
                              float(beta_true[j]), with_satt=dfs is not None)
        except (ValueError, ArithmeticError, np.linalg.LinAlgError, FloatingPointError):
            for method in methods:
                for coef_name in names:
                    failures[method][coef_name] += 1

    summaries: list[dict[str, Any]] = []
    for method in methods:
        for coef_name in names:
            row = {"estimator": method, "coefficient": coef_name, **_summarize_bucket(buckets[method][coef_name], reps, float(beta_true[names.index(coef_name)]))}
            row["convergence_failures"] = failures[method][coef_name]
            summaries.append(row)
    covariance_matches = (
        abs(cfg["true_tau_squared"] - cfg["working_tau_squared"]) < 1e-12
        and abs(cfg["true_within_cluster_correlation"] - cfg["working_within_cluster_correlation"]) < 1e-12
    )
    return {
        "schema": MULTILEVEL_SCHEMA,
        "method_version": MULTILEVEL_METHOD_VERSION,
        "data_generating_process": {
            "model": "y_gj = beta_0 + beta_1*x_g + u_g + epsilon_gj",
            "independent_unit": "study_cluster",
            "random_intercept_variance": cfg["true_tau_squared"],
            "study_random_intercept_distribution": cfg["study_effect_distribution"],
            "sampling_error_distribution": cfg["sampling_distribution"],
            "true_sampling_error_correlation": cfg["true_within_cluster_correlation"],
            "working_sampling_error_correlation": cfg["working_within_cluster_correlation"],
            "working_random_intercept_variance": cfg["working_tau_squared"],
            "working_covariance_matches_true_covariance": covariance_matches,
            "true_intercept": cfg["true_intercept"],
            "true_moderator_effect": cfg["true_moderator_effect"],
            "moderator_design_example": moderator_design_example,
            "true_covariance_example": true_cov_example,
            "working_covariance_example": work_cov_example,
            "minimum_true_covariance_eigenvalue": min_true_eig,
            "minimum_working_covariance_eigenvalue": min_work_eig,
            "maximum_true_covariance_condition_number": max_true_condition,
            "maximum_working_covariance_condition_number": max_work_condition,
            "observed_cluster_size_counts": cluster_size_counts,
        },
        "execution": {
            "replications": reps,
            "seed": cfg["seed"],
            "rng": "numpy.default_rng/PCG64",
            "confidence_level": 0.95,
            "fixed_effect_model": "intercept_plus_one_study_level_moderator",
            "working_estimator": "block_whitened_GLS",
            "working_model_reference_df": "number_of_independent_studies_minus_two",
            "CR0_reference_df": "G_minus_p",
            "CR1_G_factor": "G_over_G_minus_1",
            "CR2_adjustment": "(I-H_gg)^(-1/2) under whitened identity target",
            "CR2_degrees_of_freedom": "coefficient_specific_scalar_Satterthwaite_quadratic_form",
            "CR3_adjustment": "(I-H_gg)^(-1), coefficient reference df G_minus_p",
        },
        "estimator_results": summaries,
        "interpretation_limits": [
            "Synthetic-only one-moderator GLS meta-regression operating-characteristic benchmark.",
            "The DGP contains a study random intercept; the procedure does not estimate variance components.",
            "Working covariance parameters are declared inputs and may be misspecified; they are not estimated.",
            "The moderator is study-level and repeated within study; no within-study moderator or interaction is supported.",
            "CR2 is restricted to a whitened identity target with coefficient-specific scalar Satterthwaite df.",
            "CR3 uses (I-H_gg)^(-1) and G-p reference df as a comparator; it is not claimed to match every software convention.",
            "No multi-parameter Wald/F tests, moderator selection, publication-bias analysis or production pooling are implemented.",
            "No clinical data or patient-level observations are used; simulation performance is not biological or clinical validation.",
        ],
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }


def run_multilevel_cr2_matrix_reference() -> dict[str, Any]:
    """Cross-check CR2 against a separate, fully dense matrix derivation."""
    y_blocks = [np.asarray([0.4, 0.8]), np.asarray([0.9, 1.1, 0.7]),
                np.asarray([1.3, 1.5]), np.asarray([0.6, 0.9, 1.0]),
                np.asarray([1.7, 1.4]), np.asarray([0.8, 1.2, 1.1])]
    se_blocks = [np.asarray([0.4, 0.6]), np.asarray([0.5, 0.7, 0.45]),
                 np.asarray([0.55, 0.65]), np.asarray([0.6, 0.5, 0.7]),
                 np.asarray([0.45, 0.75]), np.asarray([0.55, 0.5, 0.6])]
    moderators = [-1.2, -0.7, -0.2, 0.2, 0.7, 1.2]

    # Production path: block Cholesky whitening and block CR2 implementation.
    z_prod, x_prod, idx_prod, beta_prod, bread_prod, _ = _fit_whitened_gls(
        y_blocks, se_blocks, moderators, 0.0, 0.0
    )
    covariance_prod, df_prod = _cluster_covariance_estimators(
        z_prod, x_prod, idx_prod, bread_prod
    )["CR2"]

    # Reference path: independently construct the whitened design and full
    # residual-maker matrix from the original fixture, without production helpers.
    z_ref_parts = []
    x_ref_parts = []
    idx_ref: list[np.ndarray] = []
    cursor = 0
    for y, se, moderator in zip(y_blocks, se_blocks, moderators):
        z_ref_parts.append(np.asarray(y / se, dtype=float))
        x_ref_parts.append(np.column_stack([1.0 / se, np.full(len(se), moderator) / se]))
        idx_ref.append(np.arange(cursor, cursor + len(se)))
        cursor += len(se)
    z_ref = np.concatenate(z_ref_parts)
    x_ref = np.vstack(x_ref_parts)
    bread_ref = np.linalg.inv(x_ref.T @ x_ref)
    beta_ref = bread_ref @ x_ref.T @ z_ref
    residual_ref = z_ref - x_ref @ beta_ref
    full_hat = x_ref @ bread_ref @ x_ref.T
    full_residual_maker = np.eye(len(z_ref)) - full_hat
    meat_ref = np.zeros((2, 2), dtype=float)
    adjustments_ref: list[np.ndarray] = []
    for idx in idx_ref:
        hgg = full_hat[np.ix_(idx, idx)]
        eigenvalues, eigenvectors = np.linalg.eigh(np.eye(len(idx)) - hgg)
        if float(np.min(eigenvalues)) <= 1e-10:
            raise ValueError("dense CR2 reference adjustment is singular")
        # Explicit spectral inverse square-root, independent of the production helper.
        adj = (eigenvectors * (1.0 / np.sqrt(eigenvalues))) @ eigenvectors.T
        adjustments_ref.append(adj)
        score = x_ref[idx].T @ adj @ residual_ref[idx]
        meat_ref += np.outer(score, score)
    covariance_ref = bread_ref @ meat_ref @ bread_ref
    covariance_ref = (covariance_ref + covariance_ref.T) / 2.0

    df_ref: list[float] = []
    for coefficient in range(2):
        contrast = np.zeros(2, dtype=float)
        contrast[coefficient] = 1.0
        l_blocks = []
        for idx, adj in zip(idx_ref, adjustments_ref):
            left = contrast @ bread_ref @ x_ref[idx].T @ adj
            l_blocks.append(left @ full_residual_maker[idx, :])
        lmat = np.vstack(l_blocks)
        trace_p = float(np.sum(lmat * lmat))
        gram = lmat @ lmat.T
        trace_p2 = float(np.sum(gram * gram))
        if trace_p2 <= 1e-18:
            raise ValueError("dense Satterthwaite reference is not identifiable")
        df_ref.append(trace_p * trace_p / trace_p2)

    beta_difference = float(np.max(np.abs(beta_prod - beta_ref)))
    covariance_difference = float(np.max(np.abs(covariance_prod - covariance_ref)))
    df_difference = float(np.max(np.abs(np.asarray(df_prod) - np.asarray(df_ref))))
    max_difference = max(beta_difference, covariance_difference, df_difference)
    rscript_path = shutil.which("Rscript")
    try:
        import statsmodels
        statsmodels_version = statsmodels.__version__
    except ImportError:
        statsmodels_version = "not-installed"
    return {
        "status": "passed" if max_difference <= 1e-10 else "failed",
        "reference_implementation": "independent_full_dense_CR2_matrix_equations",
        "fixture_clusters": len(idx_ref),
        "fixture_coefficients": ["intercept", "moderator"],
        "production_coefficients": beta_prod.tolist(),
        "reference_coefficients": beta_ref.tolist(),
        "production_CR2_covariance": covariance_prod.tolist(),
        "reference_CR2_covariance": covariance_ref.tolist(),
        "production_satterthwaite_df": df_prod,
        "reference_satterthwaite_df": df_ref,
        "maximum_absolute_coefficient_difference": beta_difference,
        "maximum_absolute_covariance_difference": covariance_difference,
        "maximum_absolute_df_difference": df_difference,
        "tolerance": 1e-10,
        "clubSandwich_external_validation": {
            "status": "not_executed",
            "package_version_target": "0.7.0",
            "rscript_path": rscript_path,
            "reason": "Independent R/clubSandwich execution is not available in this release environment; a pinned R script is included for external execution.",
        },
        "software": {"statsmodels": statsmodels_version},
    }


def _package_version(name: str) -> str:
    try:
        return version(name)
    except PackageNotFoundError:
        return "not-installed"


def software_versions() -> dict[str, str]:
    import platform
    import sys
    return {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "numpy": _package_version("numpy"),
        "scipy": _package_version("scipy"),
        "statsmodels": _package_version("statsmodels"),
        "Rscript": shutil.which("Rscript") or "not-installed",
        "clubSandwich_target": "0.7.0",
    }
