"""Synthetic REML variance-component and covariance-structure benchmarks.

Bounded research implementation for a study-level moderator, a random study
intercept, known within-study standard errors, and compound-symmetric
within-study sampling-error correlation. The estimator profiles the REML
likelihood over tau-squared and (for the CS model) rho. It is not a general
multilevel meta-analysis engine and does not authorize production pooling.
"""
from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version
from math import fsum, isfinite, log, sqrt
from statistics import stdev
from typing import Any
import platform
import sys

import numpy as np
from scipy.linalg import cho_factor, cho_solve
from scipy.optimize import minimize, minimize_scalar
from scipy.stats import norm

METHOD_VERSION = "1.0.0"
SCHEMA = "medusa.synthetic-variance-components.v1"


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


def validate_config(config: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(config, dict):
        raise ValueError("configuration must be an object")
    allowed = {
        "number_of_studies", "replications", "effects_per_study", "cluster_size_design",
        "true_intercept", "true_moderator_effect", "true_tau_squared",
        "true_sampling_error_correlation", "sampling_distribution", "sampling_t_df",
        "within_study_se_design", "within_study_se", "min_within_study_se",
        "max_within_study_se", "seed",
    }
    extra = sorted(set(config) - allowed)
    if extra:
        raise ValueError(f"Unsupported variance-component configuration fields: {', '.join(extra)}")
    studies = config.get("number_of_studies", 20)
    if isinstance(studies, bool) or not isinstance(studies, int) or not 10 <= studies <= 80:
        raise ValueError("number_of_studies must be an integer between 10 and 80")
    reps = config.get("replications", 200)
    if isinstance(reps, bool) or not isinstance(reps, int) or not 100 <= reps <= 2000:
        raise ValueError("replications must be an integer between 100 and 2000")
    effects = config.get("effects_per_study", 3)
    if isinstance(effects, bool) or not isinstance(effects, int) or not 2 <= effects <= 6:
        raise ValueError("effects_per_study must be an integer between 2 and 6")
    if studies * reps * effects > 24_000:
        raise ValueError("number_of_studies * replications * effects_per_study must not exceed 24000 for bounded API execution")
    seed = config.get("seed", 20261107)
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= 2**32 - 1:
        raise ValueError("seed must be an integer between 0 and 2^32-1")
    cluster_design = config.get("cluster_size_design", "unbalanced")
    if not isinstance(cluster_design, str) or cluster_design not in {"balanced", "unbalanced"}:
        raise ValueError("cluster_size_design must be 'balanced' or 'unbalanced'")
    se_design = config.get("within_study_se_design", "heterogeneous")
    if not isinstance(se_design, str) or se_design not in {"balanced", "heterogeneous"}:
        raise ValueError("within_study_se_design must be 'balanced' or 'heterogeneous'")
    sample_dist = config.get("sampling_distribution", "normal")
    if not isinstance(sample_dist, str) or sample_dist not in {"normal", "student_t"}:
        raise ValueError("sampling_distribution must be 'normal' or 'student_t'")
    # A compound-symmetric correlation matrix of size up to q is positive
    # definite only when rho > -1/(q-1) and rho < 1.
    rho_min = -1.0 / (effects - 1) + 1e-5
    rho = _number(config.get("true_sampling_error_correlation", 0.35),
                  "true_sampling_error_correlation", minimum=rho_min, maximum=0.95)
    normalized: dict[str, Any] = {
        "number_of_studies": studies,
        "replications": reps,
        "effects_per_study": effects,
        "cluster_size_design": cluster_design,
        "true_intercept": _number(config.get("true_intercept", 0.0), "true_intercept", minimum=-1e4, maximum=1e4),
        "true_moderator_effect": _number(config.get("true_moderator_effect", 0.4), "true_moderator_effect", minimum=-1e4, maximum=1e4),
        "true_tau_squared": _number(config.get("true_tau_squared", 0.3), "true_tau_squared", minimum=0, maximum=1e4),
        "true_sampling_error_correlation": rho,
        "sampling_distribution": sample_dist,
        "sampling_t_df": _number(config.get("sampling_t_df", 7), "sampling_t_df", minimum=3, maximum=100),
        "within_study_se_design": se_design,
        "seed": seed,
        "rho_lower_bound": rho_min,
        "rho_upper_bound": 0.95,
    }
    if se_design == "balanced":
        normalized["within_study_se"] = _number(config.get("within_study_se", 0.45), "within_study_se", minimum=1e-5, maximum=100)
    else:
        low = _number(config.get("min_within_study_se", 0.2), "min_within_study_se", minimum=1e-5, maximum=100)
        high = _number(config.get("max_within_study_se", 0.8), "max_within_study_se", minimum=1e-5, maximum=100)
        if high <= low:
            raise ValueError("max_within_study_se must be greater than min_within_study_se")
        normalized.update({"min_within_study_se": low, "max_within_study_se": high})
    return normalized


def _correlation_matrix(q: int, rho: float, structure: str) -> np.ndarray:
    if structure == "independence":
        return np.eye(q, dtype=float)
    if structure != "compound_symmetry":
        raise ValueError(f"Unsupported covariance structure: {structure}")
    corr = np.full((q, q), rho, dtype=float)
    np.fill_diagonal(corr, 1.0)
    return corr


def _block_covariance(se: np.ndarray, tau_squared: float, rho: float,
                      structure: str = "compound_symmetry") -> np.ndarray:
    corr = _correlation_matrix(len(se), rho, structure)
    d = np.diag(se)
    cov = d @ corr @ d + tau_squared * np.ones((len(se), len(se)), dtype=float)
    return (cov + cov.T) / 2.0


def _reml_evaluate(y_blocks: list[np.ndarray], se_blocks: list[np.ndarray],
                   moderator_blocks: list[float], tau_squared: float,
                   rho: float, structure: str) -> dict[str, Any]:
    """Evaluate restricted log-likelihood using block Cholesky solves."""
    if not isfinite(tau_squared) or tau_squared < 0 or not isfinite(rho):
        raise ValueError("variance/correlation parameters are invalid")
    p = 2
    information = np.zeros((p, p), dtype=float)
    xt_viy = np.zeros(p, dtype=float)
    y_viy = 0.0
    logdet_v = 0.0
    n = 0
    min_eigen = float("inf")
    max_condition = 0.0
    for y, se, moderator in zip(y_blocks, se_blocks, moderator_blocks):
        cov = _block_covariance(se, tau_squared, rho, structure)
        # Positive definiteness follows from positive se, tau^2 >= 0 and an
        # admissible compound-symmetry correlation. Avoid an eigensolve at
        # every optimizer evaluation; diagnostics are computed once post-fit.
        factor, lower = cho_factor(cov, lower=True, check_finite=True)
        logdet_v += 2.0 * float(np.sum(np.log(np.diag(factor))))
        xg = np.column_stack([np.ones(len(y)), np.full(len(y), moderator)])
        vi_x = cho_solve((factor, lower), xg, check_finite=True)
        vi_y = cho_solve((factor, lower), y, check_finite=True)
        information += xg.T @ vi_x
        xt_viy += xg.T @ vi_y
        y_viy += float(y @ vi_y)
        n += len(y)
    if np.linalg.matrix_rank(information) < p:
        raise ValueError("fixed-effect information matrix is rank deficient")
    factor_info, lower_info = cho_factor(information, lower=True, check_finite=True)
    beta_cov = cho_solve((factor_info, lower_info), np.eye(p), check_finite=True)
    beta = beta_cov @ xt_viy
    residual_quadratic = y_viy - float(beta @ information @ beta)
    sign, logdet_info = np.linalg.slogdet(information)
    if sign <= 0 or not isfinite(float(logdet_info)):
        raise ValueError("fixed-effect information determinant is invalid")
    df_resid = n - p
    reml_loglik = -0.5 * (logdet_v + float(logdet_info) + residual_quadratic + df_resid * log(2.0 * np.pi))
    if not isfinite(reml_loglik):
        raise ValueError("restricted log-likelihood is not finite")
    return {
        "reml_log_likelihood": float(reml_loglik),
        "beta": beta,
        "beta_covariance": (beta_cov + beta_cov.T) / 2.0,
        "n_observations": n,
        "fixed_effect_parameters": p,
        "residual_quadratic_form": residual_quadratic,
        "logdet_v": logdet_v,
        "logdet_information": float(logdet_info),
    }


def _criteria(loglik: float, n: int, parameter_count: int) -> dict[str, float | None]:
    deviance = -2.0 * loglik
    aic = deviance + 2.0 * parameter_count
    bic = deviance + parameter_count * log(n)
    aicc = aic + (2.0 * parameter_count * (parameter_count + 1)) / (n - parameter_count - 1) if n > parameter_count + 1 else None
    return {"AIC": float(aic), "AICc": None if aicc is None else float(aicc), "BIC": float(bic)}


def _fit_reml(y_blocks: list[np.ndarray], se_blocks: list[np.ndarray],
              moderator_blocks: list[float], *, structure: str,
              estimate_rho: bool, fixed_rho: float = 0.0) -> dict[str, Any]:
    all_y = np.concatenate(y_blocks)
    all_se = np.concatenate(se_blocks)
    n = len(all_y)
    max_q = max(map(len, se_blocks))
    rho_lower = -1.0 / (max_q - 1) + 1e-5
    rho_upper = 0.95
    tau_upper = max(1.0, 100.0 * (float(np.var(all_y)) + float(np.mean(all_se ** 2)) + 1.0))
    rough_tau = max(1e-6, float(np.var([float(np.mean(y)) for y in y_blocks])) - float(np.mean(all_se ** 2)))

    def objective(params: np.ndarray) -> float:
        tau = float(params[0])
        rho = float(params[1]) if estimate_rho else fixed_rho
        try:
            return -_reml_evaluate(y_blocks, se_blocks, moderator_blocks, tau, rho, structure)["reml_log_likelihood"]
        except (ValueError, np.linalg.LinAlgError, FloatingPointError):
            return 1e100

    candidates: list[tuple[float, Any]] = []
    if estimate_rho:
        # One informed, deterministic start and a strict function-evaluation
        # budget prevent pathological flat likelihoods from monopolizing an
        # API request. Boundary/flat-profile cases are reported as diagnostics.
        start = np.asarray([min(rough_tau, tau_upper), min(0.25, rho_upper)])
        fitted = minimize(
            objective, start, method="L-BFGS-B",
            bounds=[(0.0, tau_upper), (rho_lower, rho_upper)],
            options={"maxiter": 70, "maxfun": 260, "ftol": 1e-8, "gtol": 2e-6, "maxls": 15},
        )
        if np.isfinite(fitted.fun):
            candidates.append((float(fitted.fun), fitted))
        if not candidates:
            raise ValueError("REML optimizer did not return a finite candidate")
        _, best = min(candidates, key=lambda item: item[0])
        tau_hat, rho_hat = float(best.x[0]), float(best.x[1])
        success = bool(best.success)
        message = str(best.message)
        optimizer = "scipy.optimize.L-BFGS-B/single-informed-start"
        parameter_count = 4  # two fixed effects + tau-squared + rho
    else:
        def scalar_objective(tau: float) -> float:
            return objective(np.asarray([tau, fixed_rho]))
        fitted_scalar = minimize_scalar(
            scalar_objective, method="bounded", bounds=(0.0, tau_upper),
            options={"xatol": 1e-10, "maxiter": 500},
        )
        choices = [(float(fitted_scalar.fun), float(fitted_scalar.x)),
                   (scalar_objective(0.0), 0.0), (scalar_objective(tau_upper), tau_upper)]
        best_value, tau_hat = min(choices, key=lambda item: item[0])
        rho_hat = fixed_rho
        success = bool(fitted_scalar.success)
        message = str(fitted_scalar.message)
        optimizer = "scipy.optimize.minimize_scalar/bounded"
        parameter_count = 3  # two fixed effects + tau-squared
    evaluated = _reml_evaluate(y_blocks, se_blocks, moderator_blocks, tau_hat, rho_hat, structure)
    min_eigen = float("inf")
    max_condition = 0.0
    for se in se_blocks:
        final_cov = _block_covariance(se, tau_hat, rho_hat, structure)
        eig = np.linalg.eigvalsh(final_cov)
        min_eigen = min(min_eigen, float(eig[0]))
        max_condition = max(max_condition, float(np.linalg.cond(final_cov)))
    evaluated["minimum_covariance_eigenvalue"] = min_eigen
    evaluated["maximum_covariance_condition_number"] = max_condition
    fit_criteria = _criteria(evaluated["reml_log_likelihood"], n, parameter_count)
    tau_boundary = tau_hat <= max(1e-8, tau_upper * 1e-8)
    tau_upper_boundary = tau_hat >= tau_upper * (1.0 - 1e-6)
    rho_lower_boundary = estimate_rho and rho_hat <= rho_lower + 1e-5
    rho_upper_boundary = estimate_rho and rho_hat >= rho_upper - 1e-5
    return {
        "structure": structure,
        "tau_squared_estimate": tau_hat,
        "rho_estimate": rho_hat,
        "rho_estimated": estimate_rho,
        "reml_log_likelihood": evaluated["reml_log_likelihood"],
        "fixed_effects": evaluated["beta"].tolist(),
        "fixed_effect_covariance": evaluated["beta_covariance"].tolist(),
        "moderator_standard_error": sqrt(max(0.0, float(evaluated["beta_covariance"][1, 1]))),
        "n_observations": n,
        "minimum_covariance_eigenvalue": evaluated["minimum_covariance_eigenvalue"],
        "maximum_covariance_condition_number": evaluated["maximum_covariance_condition_number"],
        "converged": success,
        "optimizer": optimizer,
        "optimizer_message": message,
        "optimizer_iterations": int(getattr(best, "nit", 0)) if estimate_rho else int(getattr(fitted_scalar, "nit", 0)),
        "optimizer_function_evaluations": int(getattr(best, "nfev", 0)) if estimate_rho else int(getattr(fitted_scalar, "nfev", 0)),
        "tau_squared_at_zero_boundary": tau_boundary,
        "tau_squared_at_upper_boundary": tau_upper_boundary,
        "rho_at_lower_boundary": bool(rho_lower_boundary),
        "rho_at_upper_boundary": bool(rho_upper_boundary),
        "upper_tau_squared_search_bound": tau_upper,
        **fit_criteria,
    }


def _standardized_t(rng: np.random.Generator, df: float) -> np.ndarray:
    return rng.standard_t(df, size=1) / sqrt(df / (df - 2.0))


def _generate_dataset(cfg: dict[str, Any], rng: np.random.Generator) -> tuple[list[np.ndarray], list[np.ndarray], list[float], dict[str, Any]]:
    g = cfg["number_of_studies"]
    x = rng.normal(size=g)
    x = (x - float(np.mean(x))) / max(float(np.std(x, ddof=0)), 1e-12)
    ys: list[np.ndarray] = []
    ses: list[np.ndarray] = []
    moderators: list[float] = []
    sizes: dict[str, int] = {}
    qmax = cfg["effects_per_study"]
    corr = cfg["true_sampling_error_correlation"]
    for i in range(g):
        q = qmax if cfg["cluster_size_design"] == "balanced" else int(rng.integers(2, qmax + 1))
        sizes[str(q)] = sizes.get(str(q), 0) + 1
        if cfg["within_study_se_design"] == "balanced":
            se = np.full(q, cfg["within_study_se"], dtype=float)
        else:
            se = rng.uniform(cfg["min_within_study_se"], cfg["max_within_study_se"], size=q)
        if cfg["sampling_distribution"] == "normal":
            raw = rng.normal(size=q)
        else:
            raw = rng.standard_t(cfg["sampling_t_df"], size=q) / sqrt(cfg["sampling_t_df"] / (cfg["sampling_t_df"] - 2.0))
        corr_matrix = _correlation_matrix(q, corr, "compound_symmetry")
        sampling_error = se * (np.linalg.cholesky(corr_matrix) @ raw)
        random_intercept = sqrt(cfg["true_tau_squared"]) * float(rng.normal())
        moderator = float(x[i])
        y = cfg["true_intercept"] + cfg["true_moderator_effect"] * moderator + random_intercept + sampling_error
        ys.append(np.asarray(y, dtype=float))
        ses.append(np.asarray(se, dtype=float))
        moderators.append(moderator)
    return ys, ses, moderators, {"observed_cluster_size_counts": sizes}


def _bucket() -> dict[str, list[float]]:
    return {key: [] for key in ("errors", "covered", "widths", "lower_boundary", "upper_boundary")}


def _summarize(bucket: dict[str, list[float]], requested: int, truth: float, *, variance_parameter: bool) -> dict[str, Any]:
    errors = bucket["errors"]
    n = len(errors)
    result = {
        "valid_replications": n,
        "convergence_failures": requested - n,
        "valid_replication_rate": n / requested,
        "bias": fsum(errors) / n if n else None,
        "bias_monte_carlo_se": stdev(errors) / sqrt(n) if n > 1 else None,
        "root_mean_squared_error": sqrt(fsum(v * v for v in errors) / n) if n else None,
        "lower_boundary_rate": fsum(bucket["lower_boundary"]) / n if n else None,
        "upper_boundary_rate": fsum(bucket["upper_boundary"]) / n if n else None,
    }
    if not variance_parameter:
        coverage = fsum(bucket["covered"]) / n if n else None
        result.update({
            "nominal_95_coverage": coverage,
            "coverage_monte_carlo_se": sqrt(coverage * (1.0 - coverage) / n) if n and coverage is not None else None,
            "mean_interval_width": fsum(bucket["widths"]) / n if n else None,
        })
    else:
        result["nominal_95_coverage"] = None
        result["interval_note"] = "No variance-component confidence interval is implemented in this release."
    return result


def run_benchmark(config: dict[str, Any]) -> dict[str, Any]:
    cfg = validate_config(config)
    rng = np.random.default_rng(cfg["seed"])
    methods = ("independence_sampling_errors", "compound_symmetry_estimated", "oracle_true_rho")
    params = ("tau_squared", "rho", "moderator_effect")
    buckets = {m: {p: _bucket() for p in params} for m in methods}
    failures = {m: 0 for m in methods}
    cs_selected = 0
    aic_differences: list[float] = []
    tau_estimates: dict[str, list[float]] = {m: [] for m in methods}
    rho_estimates: list[float] = []
    min_eigen = float("inf")
    max_condition = 0.0
    cluster_counts: dict[str, int] = {}

    for _ in range(cfg["replications"]):
        y_blocks, se_blocks, moderators, design = _generate_dataset(cfg, rng)
        for key, value in design["observed_cluster_size_counts"].items():
            cluster_counts[key] = cluster_counts.get(key, 0) + value
        fits: dict[str, dict[str, Any]] = {}
        try:
            fits["independence_sampling_errors"] = _fit_reml(
                y_blocks, se_blocks, moderators, structure="independence", estimate_rho=False, fixed_rho=0.0
            )
            fits["compound_symmetry_estimated"] = _fit_reml(
                y_blocks, se_blocks, moderators, structure="compound_symmetry", estimate_rho=True
            )
            fits["oracle_true_rho"] = _fit_reml(
                y_blocks, se_blocks, moderators, structure="compound_symmetry", estimate_rho=False,
                fixed_rho=cfg["true_sampling_error_correlation"],
            )
        except (ValueError, ArithmeticError, np.linalg.LinAlgError, FloatingPointError):
            for method in methods:
                failures[method] += 1
            continue
        for method, fit in fits.items():
            if not fit["converged"]:
                failures[method] += 1
                continue
            tau_hat = float(fit["tau_squared_estimate"])
            beta_hat = float(fit["fixed_effects"][1])
            beta_se = float(fit["moderator_standard_error"])
            beta_low, beta_high = beta_hat - 1.96 * beta_se, beta_hat + 1.96 * beta_se
            values = {"tau_squared": tau_hat, "moderator_effect": beta_hat}
            for param, estimate in values.items():
                truth = cfg["true_tau_squared"] if param == "tau_squared" else cfg["true_moderator_effect"]
                bucket = buckets[method][param]
                bucket["errors"].append(estimate - truth)
                bucket["lower_boundary"].append(float(fit["tau_squared_at_zero_boundary"]) if param == "tau_squared" else 0.0)
                bucket["upper_boundary"].append(float(fit["tau_squared_at_upper_boundary"]) if param == "tau_squared" else 0.0)
                if param == "moderator_effect":
                    bucket["covered"].append(float(beta_low <= truth <= beta_high))
                    bucket["widths"].append(beta_high - beta_low)
            if method == "compound_symmetry_estimated":
                rho_hat = float(fit["rho_estimate"])
                rho_estimates.append(rho_hat)
                rb = buckets[method]["rho"]
                rb["errors"].append(rho_hat - cfg["true_sampling_error_correlation"])
                rb["lower_boundary"].append(float(fit["rho_at_lower_boundary"]))
                rb["upper_boundary"].append(float(fit["rho_at_upper_boundary"]))
            tau_estimates[method].append(tau_hat)
            if method == "compound_symmetry_estimated":
                min_eigen = min(min_eigen, float(fit["minimum_covariance_eigenvalue"]))
                max_condition = max(max_condition, float(fit["maximum_covariance_condition_number"]))
        if all(name in fits and fits[name]["converged"] for name in ("independence_sampling_errors", "compound_symmetry_estimated")):
            aic0 = float(fits["independence_sampling_errors"]["AICc"] or fits["independence_sampling_errors"]["AIC"])
            aic1 = float(fits["compound_symmetry_estimated"]["AICc"] or fits["compound_symmetry_estimated"]["AIC"])
            aic_differences.append(aic1 - aic0)
            if aic1 < aic0:
                cs_selected += 1

    model_rows = []
    for method in methods:
        summaries = {}
        for param in params:
            truth = {
                "tau_squared": cfg["true_tau_squared"],
                "rho": cfg["true_sampling_error_correlation"],
                "moderator_effect": cfg["true_moderator_effect"],
            }[param]
            summary = _summarize(buckets[method][param], cfg["replications"], truth,
                                variance_parameter=param in {"tau_squared", "rho"})
            if method != "compound_symmetry_estimated" and param == "rho":
                summary = {"valid_replications": 0, "convergence_failures": None,
                           "note": "rho is fixed by this comparator and is not estimated."}
            summaries[param] = summary
        model_rows.append({"model": method, "convergence_failures": failures[method], "parameters": summaries})

    valid_model_comparisons = len(aic_differences)
    aic_selected_rate = cs_selected / valid_model_comparisons if valid_model_comparisons else None
    return {
        "schema": SCHEMA,
        "method_version": METHOD_VERSION,
        "data_generating_process": {
            "model": "y_gj = beta_0 + beta_1*x_g + u_g + epsilon_gj",
            "independent_unit": "study_cluster",
            "random_intercept_distribution": "normal",
            "true_random_intercept_variance_tau_squared": cfg["true_tau_squared"],
            "true_sampling_error_structure": "compound_symmetry",
            "true_sampling_error_correlation_rho": cfg["true_sampling_error_correlation"],
            "sampling_distribution": cfg["sampling_distribution"],
            "within_study_se_design": cfg["within_study_se_design"],
            "cluster_size_design": cfg["cluster_size_design"],
            "observed_cluster_size_counts": cluster_counts,
        },
        "execution": {
            "replications": cfg["replications"],
            "seed": cfg["seed"],
            "rng": "numpy.default_rng/PCG64",
            "estimation_method": "profile_REML",
            "optimizer": "scipy.optimize L-BFGS-B single informed start and bounded scalar minimization",
            "confidence_level_fixed_effect": 0.95,
            "fixed_effect_interval": "asymptotic_normal_using_REML_model_based_covariance",
            "model_selection": "exploratory_REML_AIC_AICc_BIC_same_fixed_effect_design",
        },
        "model_results": model_rows,
        "covariance_structure_comparison": {
            "candidate_models": ["independence_sampling_errors", "compound_symmetry_estimated"],
            "compound_symmetry_selected_by_AICc_rate": aic_selected_rate,
            "valid_model_comparisons": valid_model_comparisons,
            "mean_AICc_difference_CS_minus_independence": fsum(aic_differences) / len(aic_differences) if aic_differences else None,
            "compound_symmetry_rho_estimates_mean": fsum(rho_estimates) / len(rho_estimates) if rho_estimates else None,
            "compound_symmetry_rho_estimates_sd": stdev(rho_estimates) if len(rho_estimates) > 1 else None,
            "minimum_estimated_covariance_eigenvalue": min_eigen if isfinite(min_eigen) else None,
            "maximum_estimated_covariance_condition_number": max_condition if isfinite(max_condition) else None,
            "interpretation": "AICc comparison is exploratory and only compares these two covariance structures under identical fixed effects; it is not a definitive identification test.",
        },
        "known_parameter_limits": [
            "No confidence interval for tau-squared or rho is implemented; profile-likelihood intervals remain future work.",
            "rho is bounded to the positive-definite compound-symmetry region determined by maximum cluster size, with upper bound 0.95.",
            "Only independent study clusters and one study-level moderator are supported.",
            "The rho parameter describes the within-study sampling-error correlation under an assumed compound-symmetry design; it is not the correlation of random effects.",
            "The oracle comparator fixes rho at its known data-generating value and is not available for real evidence synthesis.",
            "AICc structure selection is exploratory, not proof that the covariance structure is identified.",
            "REML variance-component estimates may lie on boundaries and may be weakly identified with few clusters.",
            "No real evidence, patient data, clinical prediction, or production dependent-effect pooling is used or authorized.",
        ],
        "estimation_diagnostics": {
            "maximum_tau_squared_boundary_rate": max((row["parameters"]["tau_squared"]["lower_boundary_rate"] or 0.0) for row in model_rows),
            "failed_model_fits": {row["model"]: row["convergence_failures"] for row in model_rows},
        },
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }


def run_reml_dense_reference_fixture() -> dict[str, Any]:
    """Cross-check block REML likelihood against a separate dense-matrix formula."""
    y_blocks = [np.asarray([0.32, 0.58]), np.asarray([0.71, 0.86, 0.63]),
                np.asarray([0.91, 1.12]), np.asarray([0.48, 0.69, 0.77]),
                np.asarray([1.18, 1.29]), np.asarray([0.65, 0.88, 0.79])]
    se_blocks = [np.asarray([0.30, 0.45]), np.asarray([0.40, 0.55, 0.35]),
                 np.asarray([0.42, 0.50]), np.asarray([0.50, 0.38, 0.44]),
                 np.asarray([0.36, 0.52]), np.asarray([0.43, 0.39, 0.48])]
    moderators = [-1.2, -0.7, -0.2, 0.2, 0.7, 1.2]
    tau, rho = 0.27, 0.32
    block = _reml_evaluate(y_blocks, se_blocks, moderators, tau, rho, "compound_symmetry")
    y = np.concatenate(y_blocks)
    x = np.vstack([np.column_stack([np.ones(len(v)), np.full(len(v), m)]) for v, m in zip(y_blocks, moderators)])
    v_parts = [_block_covariance(se, tau, rho, "compound_symmetry") for se in se_blocks]
    n = len(y)
    v = np.zeros((n, n), dtype=float)
    cursor = 0
    for vg in v_parts:
        q = len(vg)
        v[cursor:cursor + q, cursor:cursor + q] = vg
        cursor += q
    sign_v, logdet_v = np.linalg.slogdet(v)
    vinv = np.linalg.inv(v)
    info = x.T @ vinv @ x
    sign_i, logdet_i = np.linalg.slogdet(info)
    beta = np.linalg.solve(info, x.T @ vinv @ y)
    pmat = vinv - vinv @ x @ np.linalg.inv(info) @ x.T @ vinv
    quad = float(y @ pmat @ y)
    dense_ll = -0.5 * (logdet_v + logdet_i + quad + (n - x.shape[1]) * log(2.0 * np.pi))
    beta_diff = float(np.max(np.abs(block["beta"] - beta)))
    ll_diff = abs(float(block["reml_log_likelihood"]) - float(dense_ll))
    return {
        "status": "passed" if sign_v > 0 and sign_i > 0 and max(beta_diff, ll_diff) <= 1e-10 else "failed",
        "fixture_studies": len(y_blocks),
        "fixture_observations": n,
        "tau_squared": tau,
        "rho": rho,
        "block_reml_log_likelihood": block["reml_log_likelihood"],
        "dense_reml_log_likelihood": dense_ll,
        "block_fixed_effects": block["beta"].tolist(),
        "dense_fixed_effects": beta.tolist(),
        "maximum_absolute_loglik_difference": ll_diff,
        "maximum_absolute_fixed_effect_difference": beta_diff,
        "tolerance": 1e-10,
        "reference_implementation": "independent_dense_block_diagonal_covariance_and_REML_projection",
    }


def software_versions() -> dict[str, str]:
    def pkg(name: str) -> str:
        try:
            return version(name)
        except PackageNotFoundError:
            return "not-installed"
    return {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "numpy": pkg("numpy"),
        "scipy": pkg("scipy"),
        "statsmodels": pkg("statsmodels"),
        "metafor_external_target": "5.2-1",
        "Rscript": "not-installed",
    }


def run_reml_estimation_reference_fixture() -> dict[str, Any]:
    """Pinned synthetic fixture for an external metafor::rma.mv comparison."""
    config = validate_config({
        "number_of_studies": 24,
        "replications": 100,
        "effects_per_study": 3,
        "cluster_size_design": "balanced",
        "true_intercept": 0.0,
        "true_moderator_effect": 0.4,
        "true_tau_squared": 0.4,
        "true_sampling_error_correlation": 0.35,
        "sampling_distribution": "normal",
        "within_study_se_design": "heterogeneous",
        "min_within_study_se": 0.2,
        "max_within_study_se": 0.8,
        "seed": 20261107,
    })
    y_blocks, se_blocks, moderators, _ = _generate_dataset(config, np.random.default_rng(config["seed"]))
    independent = _fit_reml(
        y_blocks, se_blocks, moderators, structure="independence", estimate_rho=False, fixed_rho=0.0
    )
    compound = _fit_reml(
        y_blocks, se_blocks, moderators, structure="compound_symmetry", estimate_rho=True
    )
    records = []
    for study_index, (y, se, moderator) in enumerate(zip(y_blocks, se_blocks, moderators), start=1):
        for yi, sei in zip(y, se):
            records.append({
                "study_id": f"study_{study_index:02d}",
                "moderator": float(moderator),
                "yi": float(yi),
                "sei": float(sei),
            })
    return {
        "status": "passed" if independent["converged"] and compound["converged"]
                  and not compound["tau_squared_at_zero_boundary"]
                  and not compound["rho_at_lower_boundary"]
                  and not compound["rho_at_upper_boundary"] else "warning",
        "fixture_id": "MEDUSA-REML-CS-20261107-01",
        "data_generating_truth": {
            "true_tau_squared": config["true_tau_squared"],
            "true_rho": config["true_sampling_error_correlation"],
            "true_intercept": config["true_intercept"],
            "true_moderator_effect": config["true_moderator_effect"],
            "seed": config["seed"],
        },
        "independence_sampling_errors_fit": {
            "tau_squared": independent["tau_squared_estimate"],
            "rho_fixed": 0.0,
            "beta": independent["fixed_effects"],
            "reml_log_likelihood": independent["reml_log_likelihood"],
            "AICc": independent["AICc"],
            "converged": independent["converged"],
        },
        "compound_symmetry_profile_reml_fit": {
            "tau_squared": compound["tau_squared_estimate"],
            "rho": compound["rho_estimate"],
            "beta": compound["fixed_effects"],
            "reml_log_likelihood": compound["reml_log_likelihood"],
            "AICc": compound["AICc"],
            "converged": compound["converged"],
            "tau_squared_at_zero_boundary": compound["tau_squared_at_zero_boundary"],
            "rho_at_boundary": compound["rho_at_lower_boundary"] or compound["rho_at_upper_boundary"],
        },
        "synthetic_observations": records,
        "external_validation_status": "not_executed",
        "note": "The fixture is deterministic and synthetic. The external R script must fit the same fixed sampling-error covariance V and one study random intercept; it is not clinical validation.",
    }
