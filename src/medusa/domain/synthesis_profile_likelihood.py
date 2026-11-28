"""Profile-likelihood uncertainty and identifiability diagnostics.

This module is deliberately limited to the deterministic synthetic V4.27
reference fixture: a study random intercept plus compound-symmetric within-
study sampling-error covariance. It is not a general-purpose meta-analysis
engine and does not authorize synthesis of observed evidence.
"""
from __future__ import annotations

from math import isfinite, sqrt
from typing import Any, Callable

import numpy as np
from scipy.optimize import brentq, minimize_scalar
from scipy.stats import chi2

from medusa.domain.synthesis_variance_components import (
    _block_covariance,
    _generate_dataset,
    _reml_evaluate,
    _fit_reml,
    validate_config as validate_variance_config,
)

METHOD_VERSION = "4.1.0"
SCHEMA = "medusa.synthetic-profile-likelihood.v1"
FIXTURE_ID = "MEDUSA-PROFILE-REML-CS-20261107-01"


def validate_config(config: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(config, dict):
        raise ValueError("configuration must be an object")
    allowed = {"confidence_level", "profile_grid_points", "joint_grid_points", "fixture_id", "bootstrap_replicates", "bootstrap_seed", "boundary_stress_replicates", "lr_bootstrap_replicates", "lr_bootstrap_seed", "coverage_study"}
    extra = sorted(set(config) - allowed)
    if extra:
        raise ValueError(f"Unsupported profile-likelihood configuration fields: {', '.join(extra)}")
    fixture_id = config.get("fixture_id", FIXTURE_ID)
    if fixture_id != FIXTURE_ID:
        raise ValueError(f"fixture_id must be {FIXTURE_ID}")
    level = config.get("confidence_level", 95)
    if isinstance(level, bool) or not isinstance(level, int) or level not in {90, 95, 99}:
        raise ValueError("confidence_level must be one of 90, 95, or 99")
    grid_points = config.get("profile_grid_points", 31)
    if isinstance(grid_points, bool) or not isinstance(grid_points, int) or not 21 <= grid_points <= 81:
        raise ValueError("profile_grid_points must be an integer between 21 and 81")
    joint_points = config.get("joint_grid_points", 11)
    if isinstance(joint_points, bool) or not isinstance(joint_points, int) or not 9 <= joint_points <= 31:
        raise ValueError("joint_grid_points must be an integer between 9 and 31")
    bootstrap_reps = config.get("bootstrap_replicates", 20)
    if isinstance(bootstrap_reps, bool) or not isinstance(bootstrap_reps, int) or not 20 <= bootstrap_reps <= 200:
        raise ValueError("bootstrap_replicates must be an integer between 20 and 200")
    boundary_reps = config.get("boundary_stress_replicates", 20)
    if isinstance(boundary_reps, bool) or not isinstance(boundary_reps, int) or not 20 <= boundary_reps <= 200:
        raise ValueError("boundary_stress_replicates must be an integer between 20 and 200")
    lr_reps = config.get("lr_bootstrap_replicates", 0)
    if isinstance(lr_reps, bool) or not isinstance(lr_reps, int) or not (lr_reps == 0 or 20 <= lr_reps <= 200):
        raise ValueError("lr_bootstrap_replicates must be 0 (disabled) or an integer between 20 and 200")
    bootstrap_seed = config.get("bootstrap_seed", 20261108)
    if isinstance(bootstrap_seed, bool) or not isinstance(bootstrap_seed, int) or not 0 <= bootstrap_seed <= 2**32 - 1:
        raise ValueError("bootstrap_seed must be an integer between 0 and 2^32-1")
    lr_seed = config.get("lr_bootstrap_seed", 20261110)
    if isinstance(lr_seed, bool) or not isinstance(lr_seed, int) or not 0 <= lr_seed <= 2**32 - 1:
        raise ValueError("lr_bootstrap_seed must be an integer between 0 and 2^32-1")
    coverage_config = config.get("coverage_study")
    if coverage_config is not None:
        from medusa.domain.synthesis_interval_coverage import validate_config as validate_coverage_config
        coverage_config = validate_coverage_config(coverage_config)
    return {
        "fixture_id": fixture_id,
        "confidence_level": level,
        "profile_grid_points": grid_points,
        "joint_grid_points": joint_points,
        "bootstrap_replicates": bootstrap_reps,
        "bootstrap_seed": bootstrap_seed,
        "boundary_stress_replicates": boundary_reps,
        "lr_bootstrap_replicates": lr_reps,
        "lr_bootstrap_seed": lr_seed,
        "coverage_study": coverage_config,
    }


def _safe_negative(fn: Callable[[float], float], value: float) -> float:
    result = fn(value)
    return -result if isfinite(result) else 1e100


def _maximize_bounded(
    fn: Callable[[float], float],
    lower: float,
    upper: float,
    *,
    points: int = 11,
    grid: np.ndarray | None = None,
) -> tuple[float, float, dict[str, Any]]:
    """Deterministic coarse scan plus bounded local refinement and endpoints."""
    if not (isfinite(lower) and isfinite(upper) and upper > lower):
        raise ValueError("invalid bounded optimization interval")
    xs = np.asarray(grid if grid is not None else np.linspace(lower, upper, points), dtype=float)
    xs = np.unique(np.clip(np.concatenate(([lower, upper], xs)), lower, upper))
    vals = np.asarray([fn(float(x)) for x in xs], dtype=float)
    vals[~np.isfinite(vals)] = -1e100
    best_i = int(np.argmax(vals))
    candidates: list[tuple[float, float]] = [(float(xs[best_i]), float(vals[best_i]))]
    if 0 < best_i < len(xs) - 1:
        left, right = float(xs[best_i - 1]), float(xs[best_i + 1])
        refined = minimize_scalar(
            lambda x: _safe_negative(fn, float(x)),
            bounds=(left, right), method="bounded",
            options={"xatol": max(1e-11, (right - left) * 1e-9), "maxiter": 180},
        )
        refined_value = fn(float(refined.x))
        if isfinite(refined_value):
            candidates.append((float(refined.x), float(refined_value)))
    for x in (lower, upper):
        value = fn(float(x))
        if isfinite(value):
            candidates.append((float(x), float(value)))
    best_x, best_value = max(candidates, key=lambda item: item[1])
    return best_x, best_value, {
        "coarse_grid_points": int(len(xs)),
        "local_refinement_success": bool(best_i in (0, len(xs) - 1) or len(candidates) > 3),
        "candidate_count": len(candidates),
    }


def _tau_upper_bound(y_blocks: list[np.ndarray], se_blocks: list[np.ndarray]) -> float:
    all_y = np.concatenate(y_blocks)
    all_se = np.concatenate(se_blocks)
    return max(1.0, 100.0 * (float(np.var(all_y)) + float(np.mean(all_se ** 2)) + 1.0))


def _profile_functions(y_blocks: list[np.ndarray], se_blocks: list[np.ndarray],
                       moderators: list[float]) -> tuple[Callable[[float], tuple[float, float]],
                                                          Callable[[float], tuple[float, float]],
                                                          dict[str, float]]:
    max_q = max(map(len, se_blocks))
    rho_lower = -1.0 / (max_q - 1) + 1e-5
    rho_upper = 0.95
    tau_upper = _tau_upper_bound(y_blocks, se_blocks)
    tau_scale = max(float(np.mean(np.concatenate(se_blocks) ** 2)), 1e-5)
    tau_grid = tau_upper * np.linspace(0.0, 1.0, 11) ** 2

    def profile_tau(tau: float) -> tuple[float, float]:
        tau = float(np.clip(tau, 0.0, tau_upper))
        def ll_rho(rho: float) -> float:
            try:
                return float(_reml_evaluate(y_blocks, se_blocks, moderators, tau, float(rho),
                                            "compound_symmetry")["reml_log_likelihood"])
            except (ValueError, np.linalg.LinAlgError, FloatingPointError):
                return -1e100
        rho_hat, loglik, _ = _maximize_bounded(ll_rho, rho_lower, rho_upper, points=11)
        return loglik, rho_hat

    def profile_rho(rho: float) -> tuple[float, float]:
        rho = float(np.clip(rho, rho_lower, rho_upper))
        def ll_tau(tau: float) -> float:
            try:
                return float(_reml_evaluate(y_blocks, se_blocks, moderators, float(tau), rho,
                                            "compound_symmetry")["reml_log_likelihood"])
            except (ValueError, np.linalg.LinAlgError, FloatingPointError):
                return -1e100
        tau_hat, loglik, _ = _maximize_bounded(ll_tau, 0.0, tau_upper, grid=tau_grid)
        return loglik, tau_hat

    bounds = {
        "rho_lower": rho_lower,
        "rho_upper": rho_upper,
        "tau_squared_upper_search_bound": tau_upper,
        "tau_squared_scale": tau_scale,
    }
    return profile_tau, profile_rho, bounds


def _find_crossing(fn: Callable[[float], float], left: float, right: float,
                   target: float) -> float | None:
    fl = fn(left) - target
    fr = fn(right) - target
    if not (isfinite(fl) and isfinite(fr)) or fl * fr > 0:
        return None
    if abs(fl) < 1e-10:
        return float(left)
    if abs(fr) < 1e-10:
        return float(right)
    return float(brentq(lambda x: fn(float(x)) - target, left, right,
                        xtol=1e-9, rtol=1e-9, maxiter=100))


def _profile_interval(parameter: str, profile_fn: Callable[[float], tuple[float, float]],
                      estimate: float, lower_bound: float, upper_bound: float,
                      target: float, tau_scale: float) -> dict[str, Any]:
    ll_fn = lambda value: profile_fn(float(value))[0]
    lower_truncated = False
    upper_truncated = False
    if estimate <= lower_bound + 1e-8 * max(1.0, abs(upper_bound - lower_bound)):
        lower = lower_bound
        lower_truncated = True
    else:
        ll_lower = ll_fn(lower_bound)
        if ll_lower >= target:
            lower = lower_bound
            lower_truncated = True
        else:
            lower = _find_crossing(ll_fn, lower_bound, estimate, target)
            if lower is None:
                lower = lower_bound
                lower_truncated = True

    if estimate >= upper_bound - 1e-8 * max(1.0, abs(upper_bound - lower_bound)):
        upper = upper_bound
        upper_truncated = True
    else:
        ll_upper = ll_fn(upper_bound)
        if ll_upper >= target:
            upper = upper_bound
            upper_truncated = True
        else:
            upper = _find_crossing(ll_fn, estimate, upper_bound, target)
            if upper is None:
                upper = upper_bound
                upper_truncated = True

    width = max(0.0, float(upper - lower))
    reference_scale = max(abs(float(estimate)), tau_scale, 1e-12) if parameter == "tau_squared" else max(upper_bound - lower_bound, 1e-12)
    return {
        "parameter": parameter,
        "lower": float(lower),
        "upper": float(upper),
        "width": width,
        "estimate": float(estimate),
        "lower_truncated_at_admissible_boundary": lower_truncated,
        "upper_truncated_at_search_boundary": upper_truncated,
        "interval_width_fraction_of_reference_scale": float(width / reference_scale),
        "interpretation": "Asymptotic profile-likelihood interval; boundary and small-sample calibration is not established.",
    }


def _profile_shape(values: np.ndarray, logliks: np.ndarray, cutoff: float) -> dict[str, Any]:
    if len(values) < 3 or not np.all(np.isfinite(logliks)):
        return {"local_peak_count": None, "confidence_set_component_count": None,
                "within_likelihood_ratio_support_fraction": None, "flat_profile_flag": True,
                "multiple_local_peaks_flag": True, "disconnected_confidence_set_flag": True}
    peak_indices = [i for i in range(1, len(logliks) - 1)
                    if logliks[i] > logliks[i - 1] and logliks[i] >= logliks[i + 1]
                    and logliks[i] >= float(np.max(logliks)) - 0.5]
    # A confidence set can be disconnected; count runs of points within the LR cutoff.
    accepted = (2.0 * (float(np.max(logliks)) - logliks)) <= cutoff
    components = int(np.sum(accepted & np.concatenate(([True], ~accepted[:-1]))))
    support_fraction = float(np.mean(accepted))
    peak_count = int(len(peak_indices) + int(logliks[0] > logliks[1]) + int(logliks[-1] > logliks[-2]))
    return {
        "local_peak_count": peak_count,
        "multiple_local_peaks_flag": bool(peak_count > 1),
        "confidence_set_component_count": components,
        "disconnected_confidence_set_flag": bool(components > 1),
        "within_likelihood_ratio_support_fraction": support_fraction,
        "flat_profile_flag": bool(support_fraction >= 0.80),
    }


def _joint_surface(y_blocks: list[np.ndarray], se_blocks: list[np.ndarray],
                   moderators: list[float], tau_upper: float,
                   rho_lower: float, rho_upper: float, points: int) -> dict[str, Any]:
    tau_grid = tau_upper * np.linspace(0.0, 1.0, points) ** 2
    rho_grid = np.linspace(rho_lower, rho_upper, points)
    rows: list[tuple[float, float, float]] = []
    for tau in tau_grid:
        for rho in rho_grid:
            try:
                ll = float(_reml_evaluate(y_blocks, se_blocks, moderators, float(tau), float(rho),
                                          "compound_symmetry")["reml_log_likelihood"])
            except (ValueError, np.linalg.LinAlgError, FloatingPointError):
                ll = -1e100
            if isfinite(ll) and ll > -1e90:
                rows.append((float(tau), float(rho), ll))
    if not rows:
        return {"status": "failed", "near_optimal_cells_delta_loglik_0_5": 0,
                "near_optimal_parameter_correlation": None, "ridge_flag": True}
    best = max(item[2] for item in rows)
    near = [item for item in rows if best - item[2] <= 0.5]
    correlation = None
    if len(near) >= 4 and np.std([v[0] for v in near]) > 0 and np.std([v[1] for v in near]) > 0:
        correlation = float(np.corrcoef([v[0] for v in near], [v[1] for v in near])[0, 1])
    return {
        "status": "screening_grid_only",
        "grid_shape": [points, points],
        "valid_grid_cells": len(rows),
        "near_optimal_cells_delta_loglik_0_5": len(near),
        "near_optimal_parameter_correlation": correlation,
        "ridge_flag": bool(correlation is not None and abs(correlation) >= 0.90 and len(near) >= 5),
        "warning": "Coarse two-dimensional grid is a diagnostic screen, not a formal identifiability test.",
    }


def _parametric_bootstrap(y_blocks: list[np.ndarray], se_blocks: list[np.ndarray],
                         moderators: list[float], tau_hat: float, rho_hat: float,
                         beta: list[float], replicates: int, seed: int) -> dict[str, Any]:
    """Plug-in parametric bootstrap for estimator uncertainty; not an LR calibration."""
    rng = np.random.default_rng(seed)
    tau_values: list[float] = []
    rho_values: list[float] = []
    failures = 0
    qmax = max(map(len, se_blocks))
    rho_min = -1.0 / (qmax - 1) + 1e-5
    for _ in range(replicates):
        simulated: list[np.ndarray] = []
        for se, moderator in zip(se_blocks, moderators):
            q = len(se)
            corr = np.full((q, q), rho_hat, dtype=float)
            np.fill_diagonal(corr, 1.0)
            try:
                sampling = np.diag(se) @ np.linalg.cholesky(corr) @ rng.normal(size=q)
                random_intercept = sqrt(max(tau_hat, 0.0)) * float(rng.normal())
                simulated.append(float(beta[0]) + float(beta[1]) * moderator + random_intercept + sampling)
            except (ValueError, np.linalg.LinAlgError):
                failures += 1
                break
        else:
            try:
                fitted = _fit_reml(simulated, se_blocks, moderators, structure="compound_symmetry",
                                   estimate_rho=True)
                if not isfinite(float(fitted["tau_squared_estimate"])) or not isfinite(float(fitted["rho_estimate"])):
                    failures += 1
                    continue
                tau_values.append(max(0.0, float(fitted["tau_squared_estimate"])))
                rho_values.append(float(np.clip(fitted["rho_estimate"], rho_min, 0.95)))
            except (ValueError, np.linalg.LinAlgError, FloatingPointError, KeyError):
                failures += 1
    def summary(values: list[float]) -> dict[str, Any]:
        if len(values) < max(10, int(0.8 * replicates)):
            return {"lower": None, "median": None, "upper": None, "valid_replicates": len(values),
                    "convergence_failures": failures, "status": "insufficient_valid_replicates"}
        q = np.quantile(np.asarray(values), [0.025, 0.5, 0.975])
        return {"lower": float(q[0]), "median": float(q[1]), "upper": float(q[2]),
                "valid_replicates": len(values), "convergence_failures": failures,
                "status": "exploratory_percentile_interval"}
    return {"method": "plug_in_parametric_bootstrap_percentile", "replications_requested": replicates,
            "seed": seed, "tau_squared": summary(tau_values), "rho": summary(rho_values),
            "calibration_warning": "This plug-in bootstrap is exploratory. It does not calibrate the likelihood-ratio cutoff, does not establish nominal coverage, and may be unreliable at variance-component boundaries or under weak identification.",
            "synthetic_only": True}



def _bootstrap_lr_null_calibration(y_blocks: list[np.ndarray], se_blocks: list[np.ndarray],
                                   moderators: list[float], replicates: int, seed: int) -> dict[str, Any]:
    """Calibrate the tau²=0 LR test by a parametric bootstrap under fitted null.

    The sampling-error rho remains estimated under the null. This is a test
    calibration only; it does not invert candidate-specific tests into CIs.
    """
    rng = np.random.default_rng(seed)
    qmax = max(map(len, se_blocks))
    rho_lower = -1.0 / (qmax - 1) + 1e-5
    rho_upper = 0.95
    null_profile = lambda rho: float(_reml_evaluate(
        y_blocks, se_blocks, moderators, 0.0, float(rho), "compound_symmetry"
    )["reml_log_likelihood"])
    rho0, ll0, observed_null_diagnostics = _maximize_bounded(null_profile, rho_lower, rho_upper, points=15)
    beta0 = _reml_evaluate(y_blocks, se_blocks, moderators, 0.0, rho0, "compound_symmetry")["beta"]
    observed_alt = _fit_reml(y_blocks, se_blocks, moderators, structure="compound_symmetry", estimate_rho=True)
    observed_lr = max(0.0, 2.0 * (float(observed_alt["reml_log_likelihood"]) - ll0))
    stats: list[float] = []
    failures = 0
    for _ in range(replicates):
        simulated = []
        for se, moderator in zip(se_blocks, moderators):
            q = len(se)
            corr = np.full((q, q), rho0, dtype=float)
            np.fill_diagonal(corr, 1.0)
            try:
                sampling = np.diag(se) @ np.linalg.cholesky(corr) @ rng.normal(size=q)
                simulated.append(float(beta0[0]) + float(beta0[1]) * moderator + sampling)
            except (ValueError, np.linalg.LinAlgError):
                failures += 1
                break
        else:
            try:
                null_ll = lambda rho: float(_reml_evaluate(
                    simulated, se_blocks, moderators, 0.0, float(rho), "compound_symmetry"
                )["reml_log_likelihood"])
                _, sim_ll0, _ = _maximize_bounded(null_ll, rho_lower, rho_upper, points=11)
                alt = _fit_reml(simulated, se_blocks, moderators, structure="compound_symmetry", estimate_rho=True)
                if not bool(alt["converged"]):
                    failures += 1
                    continue
                lr = max(0.0, 2.0 * (float(alt["reml_log_likelihood"]) - sim_ll0))
                if isfinite(lr):
                    stats.append(lr)
                else:
                    failures += 1
            except (ValueError, np.linalg.LinAlgError, FloatingPointError, KeyError):
                failures += 1
    valid = len(stats)
    exceedances = sum(value >= observed_lr for value in stats)
    bootstrap_p = (1.0 + exceedances) / (valid + 1.0) if valid else None
    bootstrap_p_mcse = sqrt(bootstrap_p * (1.0 - bootstrap_p) / (valid + 1.0)) if valid and bootstrap_p is not None else None
    quantiles = {}
    rejection = {}
    for level in (90, 95, 99):
        key = str(level)
        quantiles[key] = float(np.quantile(stats, level / 100.0)) if valid >= max(10, int(0.8 * replicates)) else None
        chi_cut = float(chi2.ppf(level / 100.0, 1))
        mix_cut = 0.0 if level <= 50 else float(chi2.ppf((2.0 * level / 100.0 - 1.0), 1))
        count = sum(value > chi_cut for value in stats)
        mix_count = sum(value > mix_cut for value in stats) if level > 50 else None
        rejection[key] = {
            "nominal_level": level / 100.0,
            "chi_square_1df_cutoff": chi_cut,
            "empirical_rejection_rate_at_chi_square_cutoff": count / valid if valid else None,
            "monte_carlo_se_at_chi_square_cutoff": sqrt((count / valid) * (1.0 - count / valid) / valid) if valid else None,
            "half_chi_square_mixture_cutoff_if_applicable": mix_cut if level > 50 else None,
            "empirical_rejection_rate_at_mixture_cutoff": mix_count / valid if valid and mix_count is not None else None,
            "monte_carlo_se_at_mixture_cutoff": sqrt((mix_count / valid) * (1.0 - mix_count / valid) / valid) if valid and mix_count is not None else None,
        }
    return {
        "method": "parametric_bootstrap_likelihood_ratio_null_calibration",
        "null_hypothesis": "tau_squared = 0",
        "null_nuisance_parameter": "compound_symmetry_sampling_error_rho_estimated_under_null",
        "observed_lr_statistic": observed_lr,
        "bootstrap_upper_tail_p_value_plus_one": bootstrap_p,
        "bootstrap_p_value_monte_carlo_se": bootstrap_p_mcse,
        "null_fit": {"tau_squared": 0.0, "rho_estimate": float(rho0), "reml_log_likelihood": float(ll0), "profile_optimizer_diagnostics": observed_null_diagnostics},
        "observed_alternative_fit_converged": bool(observed_alt["converged"]),
        "replications_requested": replicates, "valid_replications": valid,
        "convergence_or_simulation_failures": failures, "seed": seed,
        "bootstrap_critical_values": quantiles,
        "null_rejection_diagnostics": rejection,
        "status": "calibrated_null_test_only" if valid >= max(10, int(0.8 * replicates)) else "insufficient_valid_replicates",
        "limitations": [
            "The empirical distribution is conditional on the fitted null nuisance parameter and the fixed synthetic design.",
            "This calibrates the tau-squared-zero test only; it is not a confidence interval for tau-squared.",
            "The 50:50 chi-square mixture is shown only as a conditional theoretical comparator; nuisance identifiability and boundary regularity must be assessed for the model before relying on it.",
            "Monte Carlo uncertainty can be substantial with the bounded replication count; this is not a formal coverage guarantee.",
        ],
        "synthetic_only": True,
    }


def _boundary_stress(replicates: int, seed: int) -> dict[str, Any]:
    """Small synthetic stress experiment with true tau-squared exactly zero."""
    base = validate_variance_config({
        "number_of_studies": 24, "replications": 100, "effects_per_study": 3,
        "cluster_size_design": "balanced", "true_intercept": 0.0,
        "true_moderator_effect": 0.4, "true_tau_squared": 0.0,
        "true_sampling_error_correlation": 0.35, "sampling_distribution": "normal",
        "within_study_se_design": "heterogeneous", "min_within_study_se": 0.2,
        "max_within_study_se": 0.8, "seed": seed,
    })
    rng = np.random.default_rng(seed)
    tau: list[float] = []
    rho: list[float] = []
    failures = 0
    boundary = 0
    for _ in range(replicates):
        y, se, moderators, _ = _generate_dataset(base, rng)
        try:
            fit = _fit_reml(y, se, moderators, structure="compound_symmetry", estimate_rho=True)
            estimate = float(fit["tau_squared_estimate"])
            tau.append(estimate)
            rho.append(float(fit["rho_estimate"]))
            boundary += int(bool(fit["tau_squared_at_zero_boundary"]))
            failures += int(not bool(fit["converged"]))
        except (ValueError, np.linalg.LinAlgError, FloatingPointError):
            failures += 1
    valid = len(tau)
    return {
        "data_generating_truth": {"tau_squared": 0.0, "rho": 0.35},
        "replications_requested": replicates, "valid_fits": valid,
        "optimizer_nonconvergence_or_fit_failures": failures,
        "tau_squared_zero_boundary_rate": float(boundary / valid) if valid else None,
        "mean_tau_squared_estimate": float(np.mean(tau)) if valid else None,
        "median_tau_squared_estimate": float(np.median(tau)) if valid else None,
        "mean_rho_estimate": float(np.mean(rho)) if valid else None,
        "seed": seed, "status": "synthetic_boundary_stress_not_coverage_validation",
    }


def run_profile_likelihood_fixture(config: dict[str, Any] | None = None) -> dict[str, Any]:
    """Compute profile likelihood intervals and diagnostic curves on a pinned fixture."""
    cfg = validate_config(config or {})
    generation_config = validate_variance_config({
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
    y_blocks, se_blocks, moderators, design = _generate_dataset(
        generation_config, np.random.default_rng(generation_config["seed"])
    )
    fit = _fit_reml(y_blocks, se_blocks, moderators, structure="compound_symmetry", estimate_rho=True)
    profile_tau, profile_rho, bounds = _profile_functions(y_blocks, se_blocks, moderators)

    # Refine the joint maximum through a one-dimensional outer profile over tau-squared.
    tau_grid = bounds["tau_squared_upper_search_bound"] * np.linspace(0.0, 1.0, 15) ** 2
    tau_hat, ll_hat, outer_diagnostics = _maximize_bounded(
        lambda tau: profile_tau(float(tau))[0], 0.0, bounds["tau_squared_upper_search_bound"],
        grid=tau_grid,
    )
    ll_at_tau, rho_hat = profile_tau(tau_hat)
    ll_at_rho, tau_from_rho = profile_rho(rho_hat)
    profile_max_ll = max(ll_hat, ll_at_tau, ll_at_rho)
    tau_hat_from_profile = tau_hat
    if ll_at_rho > ll_at_tau + 1e-7:
        tau_hat_from_profile = tau_from_rho
        tau_hat = tau_from_rho
        ll_at_tau, rho_hat = profile_tau(tau_hat)
        profile_max_ll = max(profile_max_ll, ll_at_tau)
    profile_fit_gap = max(0.0, profile_max_ll - float(fit["reml_log_likelihood"]))
    profile_mle = _reml_evaluate(y_blocks, se_blocks, moderators, tau_hat, rho_hat, "compound_symmetry")
    bootstrap = _parametric_bootstrap(y_blocks, se_blocks, moderators, tau_hat, rho_hat,
                                      profile_mle["beta"].tolist(), cfg["bootstrap_replicates"], cfg["bootstrap_seed"])
    boundary_stress = _boundary_stress(cfg["boundary_stress_replicates"], cfg["bootstrap_seed"] + 1)
    interval_coverage = None
    if cfg["coverage_study"] is not None:
        coverage_cfg = cfg["coverage_study"]
        if coverage_cfg.get("rho_handling") == "joint_estimated":
            from medusa.domain.synthesis_joint_bootstrap_intervals import run_joint_bootstrap_interval_benchmark
            interval_coverage = run_joint_bootstrap_interval_benchmark(coverage_cfg["joint_bootstrap_study"])
        else:
            from medusa.domain.synthesis_interval_coverage import run_interval_coverage_benchmark
            interval_coverage = run_interval_coverage_benchmark(coverage_cfg)

    lr_calibration = (
        _bootstrap_lr_null_calibration(y_blocks, se_blocks, moderators, cfg["lr_bootstrap_replicates"], cfg["lr_bootstrap_seed"])
        if cfg["lr_bootstrap_replicates"] >= 20 else {
            "method": "parametric_bootstrap_likelihood_ratio_null_calibration",
            "status": "disabled_by_configuration", "replications_requested": 0,
            "note": "Set lr_bootstrap_replicates to 20–200 to run the computationally intensive null calibration.",
            "synthetic_only": True,
        }
    )

    confidence_level = cfg["confidence_level"] / 100.0
    lr_critical = float(chi2.ppf(confidence_level, df=1))
    lr_target = profile_max_ll - 0.5 * lr_critical
    tau_interval = _profile_interval(
        "tau_squared", profile_tau, tau_hat, 0.0,
        bounds["tau_squared_upper_search_bound"], lr_target, bounds["tau_squared_scale"],
    )
    rho_interval = _profile_interval(
        "rho", profile_rho, rho_hat, bounds["rho_lower"], bounds["rho_upper"],
        lr_target, bounds["tau_squared_scale"],
    )

    # Evaluate curves over the relevant admissible ranges, retaining the boundaries.
    tau_curve_upper = min(
        bounds["tau_squared_upper_search_bound"],
        max(tau_interval["upper"] * 1.20, tau_hat * 2.0,
            bounds["tau_squared_scale"] * 3.0, 1e-4),
    )
    tau_values = np.unique(np.concatenate([
        np.linspace(0.0, tau_curve_upper, cfg["profile_grid_points"]), [tau_hat]
    ]))
    tau_lls = np.asarray([profile_tau(float(value))[0] for value in tau_values])
    rho_values = np.unique(np.concatenate([
        np.linspace(bounds["rho_lower"], bounds["rho_upper"], cfg["profile_grid_points"]), [rho_hat]
    ]))
    rho_lls = np.asarray([profile_rho(float(value))[0] for value in rho_values])
    tau_shape = _profile_shape(tau_values, tau_lls, lr_critical)
    rho_shape = _profile_shape(rho_values, rho_lls, lr_critical)
    joint = _joint_surface(
        y_blocks, se_blocks, moderators, tau_curve_upper,
        bounds["rho_lower"], bounds["rho_upper"], cfg["joint_grid_points"],
    )
    weak_identification = bool(
        tau_shape["flat_profile_flag"] or rho_shape["flat_profile_flag"]
        or tau_shape["disconnected_confidence_set_flag"] or rho_shape["disconnected_confidence_set_flag"]
        or tau_shape["multiple_local_peaks_flag"] or rho_shape["multiple_local_peaks_flag"]
        or tau_interval["upper_truncated_at_search_boundary"]
        or rho_interval["lower_truncated_at_admissible_boundary"]
        or rho_interval["upper_truncated_at_search_boundary"]
        or joint["ridge_flag"]
    )
    tau_boundary = bool(tau_hat <= 1e-8)
    rho_boundary = bool(
        rho_hat <= bounds["rho_lower"] + 1e-5
        or rho_hat >= bounds["rho_upper"] - 1e-5
    )

    return {
        "schema": SCHEMA,
        "method_version": METHOD_VERSION,
        "fixture_id": cfg["fixture_id"],
        "data_generating_truth": {
            "true_tau_squared": generation_config["true_tau_squared"],
            "true_rho": generation_config["true_sampling_error_correlation"],
            "true_intercept": generation_config["true_intercept"],
            "true_moderator_effect": generation_config["true_moderator_effect"],
            "seed": generation_config["seed"],
            "n_studies": generation_config["number_of_studies"],
            "n_effects": int(sum(map(len, y_blocks))),
            "cluster_size_counts": design["observed_cluster_size_counts"],
        },
        "estimates": {
            "tau_squared": float(tau_hat),
            "rho": float(rho_hat),
            "fixed_effects_at_profile_maximum": profile_mle["beta"].tolist(),
            "reml_log_likelihood_profile_maximum": float(profile_max_ll),
            "original_optimizer_log_likelihood": float(fit["reml_log_likelihood"]),
            "profile_vs_original_optimizer_loglik_gap": float(profile_fit_gap),
            "converged_original_optimizer": bool(fit["converged"]),
            "tau_squared_at_boundary": tau_boundary,
            "rho_at_boundary": rho_boundary,
        },
        "confidence_intervals": {
            "confidence_level_percent": cfg["confidence_level"],
            "likelihood_ratio_critical_value_chi_square_1df": lr_critical,
            "tau_squared": tau_interval,
            "rho": rho_interval,
            "calibration_warning": (
                "The chi-square(1) likelihood-ratio cutoff is asymptotic and can be unreliable near the variance-component boundary. The separate parametric bootstrap "
                "calibrates only the tau-squared-zero test under its fitted null; it does not create a "
                "bootstrap confidence interval or establish interval coverage."
            ),
        },
        "parametric_bootstrap": bootstrap,
        "boundary_stress": boundary_stress,
        "likelihood_ratio_null_calibration": lr_calibration,
        "interval_coverage_study": interval_coverage,
        "profile_diagnostics": {
            "tau_squared": {
                **tau_shape,
                "curve": [{"value": float(x), "log_likelihood": float(y)} for x, y in zip(tau_values, tau_lls)],
            },
            "rho": {
                **rho_shape,
                "curve": [{"value": float(x), "log_likelihood": float(y)} for x, y in zip(rho_values, rho_lls)],
            },
            "joint_surface_screen": joint,
            "outer_tau_profile_optimizer": outer_diagnostics,
            "weak_identification_flag": weak_identification,
            "interpretation": (
                "Profile flatness, disconnected support, boundary truncation, likelihood ridges and "
                "disagreement with the original optimizer are diagnostic warnings, not formal tests."
            ),
        },
        "covariance_structure_scope": {
            "fitted_structure": "compound_symmetry_sampling_error_plus_study_random_intercept",
            "alternative_structure_added": False,
            "ar1_status": "deferred: the fixture has no justified within-study temporal/order index",
            "aicc_selection_authorized": False,
        },
        "external_validation": {
            "reference_package": "metafor",
            "reference_version": "5.2-1",
            "script": "scripts/validate_profile_likelihood_metafor_v428.R",
            "status": "not_executed",
            "reason": "R/Rscript is not available in this environment; profile endpoints and curve equivalence require execution against the pinned external package.",
        },
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
        "limitations": [
            "Only a deterministic 24-study/72-effect synthetic fixture is supported.",
            "Only a study random intercept and compound-symmetric sampling-error correlation are profiled.",
            "The rho parameter is sampling-error correlation under an assumed exchangeable structure, not random-effects correlation.",
            "Profile-likelihood intervals use an asymptotic chi-square(1) cutoff and are not boundary-calibrated.",
            "The plug-in percentile bootstrap is exploratory and does not calibrate likelihood-ratio cutoffs or establish finite-sample coverage.",
            "The null LR bootstrap calibrates a test at tau-squared zero only; it does not invert tests into confidence intervals or establish coverage.",
            "Optional V4.31 oracle-rho coverage diagnostics measure true-candidate acceptance without constructing endpoints; V4.32 joint-nuisance diagnostics add finite-grid bootstrap test-inversion confidence sets, still pilot-only.",
            "The joint surface is a coarse screening grid, not a formal proof of identifiability or global optimality.",
            "No AR(1) structure is fitted because the fixture lacks a justified ordered index.",
            "No patient data, real evidence package, clinical use, or production dependent-effect pooling is accepted or authorized.",
        ],
    }


def software_versions() -> dict[str, str]:
    from medusa.domain.synthesis_variance_components import software_versions as base_versions
    return {**base_versions(), "profile_likelihood_module": METHOD_VERSION}
