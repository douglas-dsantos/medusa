"""Joint-nuisance parametric-bootstrap confidence-set inversion for tau-squared.

Synthetic-only research diagnostic. The within-study compound-symmetry
correlation rho is estimated under both constrained and unrestricted fits.
Candidate-specific plug-in parametric bootstrap tests are inverted over a
finite tau-squared grid; the resulting confidence set is a grid approximation,
not a continuously optimized interval.
"""
from __future__ import annotations

from math import isfinite, sqrt
from typing import Any

import numpy as np
from scipy.optimize import minimize_scalar
from scipy.stats import chi2

from medusa.domain.synthesis_interval_coverage import _design, _simulate
from medusa.domain.synthesis_variance_components import _fit_reml, _reml_evaluate

METHOD_VERSION = "1.0.0"
SCHEMA = "medusa.synthetic-joint-nuisance-bootstrap-intervals.v1"


def _fit_tau_candidate(
    y_blocks: list[np.ndarray], se_blocks: list[np.ndarray], moderators: list[float], tau2: float
) -> dict[str, Any]:
    """REML fit under fixed tau-squared, profiling the nuisance rho parameter."""
    if not isfinite(float(tau2)) or float(tau2) < 0:
        raise ValueError("candidate tau-squared must be finite and non-negative")
    max_q = max(map(len, se_blocks))
    rho_lower = -1.0 / (max_q - 1) + 1e-5
    rho_upper = 0.95

    def objective(rho: float) -> float:
        try:
            value = float(_reml_evaluate(
                y_blocks, se_blocks, moderators, float(tau2), float(rho), "compound_symmetry"
            )["reml_log_likelihood"])
            return -value if isfinite(value) else 1e100
        except (ValueError, np.linalg.LinAlgError, FloatingPointError):
            return 1e100

    result = minimize_scalar(
        objective, method="bounded", bounds=(rho_lower, rho_upper),
        options={"xatol": 1e-7, "maxiter": 80},
    )
    choices = [(float(result.x), float(result.fun)),
               (rho_lower, objective(rho_lower)), (rho_upper, objective(rho_upper))]
    rho_hat, best_obj = min(choices, key=lambda item: item[1])
    if not isfinite(best_obj) or best_obj >= 1e99:
        raise ValueError("constrained rho profile fit failed")
    evaluated = _reml_evaluate(
        y_blocks, se_blocks, moderators, float(tau2), float(rho_hat), "compound_symmetry"
    )
    return {
        "tau_squared": float(tau2), "rho_estimate": float(rho_hat),
        "reml_log_likelihood": float(evaluated["reml_log_likelihood"]),
        "fixed_effects": evaluated["beta"].tolist(),
        "converged": bool(result.success),
        "rho_at_lower_boundary": bool(rho_hat <= rho_lower + 1e-5),
        "rho_at_upper_boundary": bool(rho_hat >= rho_upper - 1e-5),
    }


def _fit_unrestricted(
    y_blocks: list[np.ndarray], se_blocks: list[np.ndarray], moderators: list[float]
) -> dict[str, Any]:
    fit = _fit_reml(
        y_blocks, se_blocks, moderators, structure="compound_symmetry", estimate_rho=True
    )
    if not bool(fit.get("converged")):
        raise ValueError("unrestricted joint REML optimizer did not converge")
    return fit


def _lr(y_blocks: list[np.ndarray], se_blocks: list[np.ndarray], moderators: list[float],
        candidate_tau2: float, unrestricted: dict[str, Any] | None = None) -> tuple[float, dict[str, Any]]:
    alt = unrestricted or _fit_unrestricted(y_blocks, se_blocks, moderators)
    restricted = _fit_tau_candidate(y_blocks, se_blocks, moderators, candidate_tau2)
    if not restricted["converged"]:
        raise ValueError("constrained rho optimizer did not converge")
    statistic = max(0.0, 2.0 * (
        float(alt["reml_log_likelihood"]) - float(restricted["reml_log_likelihood"])
    ))
    return float(statistic), restricted


def _simulate_from_fit(
    se_blocks: list[np.ndarray], moderators: list[float], tau2: float,
    fit: dict[str, Any], rng: np.random.Generator,
) -> list[np.ndarray]:
    return _simulate(
        se_blocks, moderators, float(tau2), float(fit["rho_estimate"]),
        fit["fixed_effects"], rng,
    )


def _cutoff(level: int, candidate_tau2: float, lr_values: list[float]) -> float:
    return float(np.quantile(np.asarray(lr_values, dtype=float), level / 100.0, method="higher"))


def _asymptotic_cutoff(level: int, candidate_tau2: float) -> float:
    probability = level / 100.0
    if candidate_tau2 <= 1e-12:
        # Single variance-component boundary comparator, with rho treated as
        # an identified nuisance parameter. It is a reference, not a guarantee.
        return float(chi2.ppf(2.0 * probability - 1.0, 1))
    return float(chi2.ppf(probability, 1))


def _components(grid: list[float], accepted: list[bool | None]) -> list[dict[str, Any]]:
    runs: list[list[float]] = []
    current: list[float] = []
    for value, is_accepted in zip(grid, accepted):
        if is_accepted is True:
            current.append(float(value))
        elif current:
            runs.append(current)
            current = []
    if current:
        runs.append(current)
    return [{"lower_grid_value": run[0], "upper_grid_value": run[-1],
             "candidate_count": len(run)} for run in runs]


def _mc_summary(values: list[bool], requested: int, fit_failures: int) -> dict[str, Any]:
    n = len(values)
    p = float(np.mean(values)) if n else None
    return {
        "coverage_probability": p,
        "coverage_monte_carlo_se": sqrt(p * (1.0 - p) / n) if n and p is not None else None,
        "valid_outer_replications": n,
        "requested_outer_replications": requested,
        "outer_or_method_fit_failures": fit_failures,
    }


def _run_scenario(n_studies: int, tau_true: float, cfg: dict[str, Any], seed: int) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    se_blocks, moderators = _design(n_studies, cfg["effects_per_study"])
    grid = sorted(set(float(v) for v in cfg["candidate_tau_grid"]) | {float(tau_true)})
    levels = cfg["confidence_levels"]
    accepted: dict[str, dict[str, list[bool]]] = {
        method: {str(level): [] for level in levels}
        for method in ("asymptotic_profile_lr", "candidate_specific_bootstrap_lr_test_inversion")
    }
    percentile_covered = {str(level): [] for level in levels}
    interval_records: list[dict[str, Any]] = []
    critical_values: dict[str, dict[str, list[float]]] = {
        str(candidate): {str(level): [] for level in levels} for candidate in grid
    }
    outer_failures = 0
    inner_failures = 0
    percentile_failures = 0
    valid_percentile_counts: list[int] = []
    valid_candidate_bootstraps: list[int] = []
    joint_fit_boundary_counts = {"tau_zero": 0, "rho_lower": 0, "rho_upper": 0}

    for outer_index in range(cfg["replications"]):
        y = _simulate(se_blocks, moderators, tau_true, cfg["true_rho"], [0.0, 0.4], rng)
        try:
            unrestricted = _fit_unrestricted(y, se_blocks, moderators)
        except (ValueError, ArithmeticError, np.linalg.LinAlgError, FloatingPointError, KeyError):
            outer_failures += 1
            continue
        joint_fit_boundary_counts["tau_zero"] += int(bool(unrestricted.get("tau_squared_at_zero_boundary")))
        joint_fit_boundary_counts["rho_lower"] += int(bool(unrestricted.get("rho_at_lower_boundary")))
        joint_fit_boundary_counts["rho_upper"] += int(bool(unrestricted.get("rho_at_upper_boundary")))

        # Percentile bootstrap from the joint unrestricted plug-in fit.
        percentile_tau: list[float] = []
        for _ in range(cfg["bootstrap_replicates"]):
            try:
                yb = _simulate_from_fit(se_blocks, moderators,
                                        float(unrestricted["tau_squared_estimate"]), unrestricted, rng)
                fb = _fit_unrestricted(yb, se_blocks, moderators)
                percentile_tau.append(max(0.0, float(fb["tau_squared_estimate"])))
            except (ValueError, ArithmeticError, np.linalg.LinAlgError, FloatingPointError, KeyError):
                percentile_failures += 1
        valid_percentile_counts.append(len(percentile_tau))

        # Test inversion over the requested candidate grid.
        asymptotic_acceptance = {str(level): [] for level in levels}
        bootstrap_acceptance = {str(level): [] for level in levels}
        candidate_valid_counts = []
        candidate_validity = []
        for candidate in grid:
            try:
                observed_lr, restricted = _lr(y, se_blocks, moderators, candidate, unrestricted)
            except (ValueError, ArithmeticError, np.linalg.LinAlgError, FloatingPointError, KeyError):
                inner_failures += 1
                for level in levels:
                    asymptotic_acceptance[str(level)].append(False)
                    bootstrap_acceptance[str(level)].append(None)
                candidate_valid_counts.append(0)
                candidate_validity.append({"candidate_tau_squared": candidate, "status": "candidate_fit_failed"})
                continue

            for level in levels:
                asymptotic_acceptance[str(level)].append(
                    observed_lr <= _asymptotic_cutoff(level, candidate)
                )

            lr_boot: list[float] = []
            for _ in range(cfg["bootstrap_replicates"]):
                try:
                    yb = _simulate_from_fit(se_blocks, moderators, candidate, restricted, rng)
                    lr_b, _ = _lr(yb, se_blocks, moderators, candidate)
                    if isfinite(lr_b):
                        lr_boot.append(lr_b)
                    else:
                        inner_failures += 1
                except (ValueError, ArithmeticError, np.linalg.LinAlgError, FloatingPointError, KeyError):
                    inner_failures += 1
            candidate_valid_counts.append(len(lr_boot))
            if len(lr_boot) < max(10, int(0.8 * cfg["bootstrap_replicates"])):
                for level in levels:
                    bootstrap_acceptance[str(level)].append(None)
                candidate_validity.append({"candidate_tau_squared": candidate,
                                           "status": "insufficient_valid_bootstrap_replicates",
                                           "valid_replicates": len(lr_boot),
                                           "requested_replicates": cfg["bootstrap_replicates"]})
                continue
            candidate_validity.append({"candidate_tau_squared": candidate,
                                       "status": "calibrated",
                                       "valid_replicates": len(lr_boot),
                                       "requested_replicates": cfg["bootstrap_replicates"]})
            for level in levels:
                crit = _cutoff(level, candidate, lr_boot)
                critical_values[str(candidate)][str(level)].append(crit)
                bootstrap_acceptance[str(level)].append(observed_lr <= crit)

        valid_candidate_bootstraps.extend(candidate_valid_counts)
        for level in levels:
            key = str(level)
            asymptotic_acceptance[key] += [False] * (len(grid) - len(asymptotic_acceptance[key]))
            bootstrap_acceptance[key] += [None] * (len(grid) - len(bootstrap_acceptance[key]))
            accepted["asymptotic_profile_lr"][key].append(asymptotic_acceptance[key][grid.index(tau_true)])
            # Only treat the bootstrap candidate as evaluable when it passed the
            # predeclared inner-bootstrap validity threshold.
            if candidate_valid_counts[grid.index(tau_true)] >= max(10, int(0.8 * cfg["bootstrap_replicates"])):
                accepted["candidate_specific_bootstrap_lr_test_inversion"][key].append(
                    bootstrap_acceptance[key][grid.index(tau_true)]
                )

            # Percentile interval coverage is calculated independently for each
            # level, with invalid bootstrap sets omitted from its denominator.
            if len(percentile_tau) >= max(10, int(0.8 * cfg["bootstrap_replicates"])):
                alpha = 1.0 - level / 100.0
                lo, hi = np.quantile(np.asarray(percentile_tau), [alpha / 2.0, 1.0 - alpha / 2.0])
                percentile_covered[key].append(bool(lo <= tau_true <= hi))

            interval_records.append({
                "outer_replication": outer_index + 1,
                "confidence_level": level,
                "asymptotic_profile_lr_set": _components(grid, asymptotic_acceptance[key]),
                "bootstrap_lr_inverted_set": _components(grid, bootstrap_acceptance[key]),
                "bootstrap_candidate_validity": candidate_validity,
                "grid": grid,
                "grid_resolution_warning": "Finite candidate grid; endpoints are reported as accepted grid values without interpolation. Candidates without a valid bootstrap calibration are omitted, not interpreted as rejected.",
            })

    methods: dict[str, Any] = {
        "asymptotic_profile_lr": {
            str(level): _mc_summary(accepted["asymptotic_profile_lr"][str(level)],
                                    cfg["replications"], outer_failures)
            for level in levels
        },
        "candidate_specific_bootstrap_lr_test_inversion": {
            str(level): _mc_summary(accepted["candidate_specific_bootstrap_lr_test_inversion"][str(level)],
                                    cfg["replications"],
                                    cfg["replications"] - len(accepted["candidate_specific_bootstrap_lr_test_inversion"][str(level)]))
            for level in levels
        },
        "joint_plugin_percentile_interval": {
            str(level): _mc_summary(percentile_covered[str(level)], cfg["replications"],
                                    cfg["replications"] - len(percentile_covered[str(level)]))
            for level in levels
        },
    }
    critical_summary = {}
    for candidate, by_level in critical_values.items():
        critical_summary[candidate] = {}
        for level, vals in by_level.items():
            critical_summary[candidate][level] = {
                "valid_calibrations": len(vals),
                "median": float(np.median(vals)) if vals else None,
                "minimum": float(np.min(vals)) if vals else None,
                "maximum": float(np.max(vals)) if vals else None,
            }
    return {
        "scenario": {
            "n_studies": n_studies, "effects_per_study": cfg["effects_per_study"],
            "true_tau_squared": tau_true, "true_rho": cfg["true_rho"],
            "rho_handling": "jointly_estimated_nuisance_parameter",
            "cluster_size_design": "balanced", "standard_error_design": "fixed_heterogeneous",
        },
        "requested_outer_replications": cfg["replications"],
        "valid_outer_replications": cfg["replications"] - outer_failures,
        "outer_fit_failures": outer_failures,
        "inner_candidate_and_bootstrap_fit_failures": inner_failures,
        "percentile_bootstrap_fit_failures": percentile_failures,
        "mean_valid_percentile_bootstrap_replications": float(np.mean(valid_percentile_counts)) if valid_percentile_counts else None,
        "mean_valid_candidate_bootstrap_replications_per_candidate": float(np.mean(valid_candidate_bootstraps)) if valid_candidate_bootstraps else None,
        "joint_unrestricted_fit_boundary_counts": joint_fit_boundary_counts,
        "coverage_by_method_and_confidence_level": methods,
        "candidate_specific_lr_critical_value_summary": critical_summary,
        "grid_approximated_confidence_sets": interval_records,
        "candidate_tau_grid": grid,
        "status": "synthetic_joint_nuisance_pilot",
    }


def validate_config(config: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = {} if config is None else config
    if not isinstance(cfg, dict):
        raise ValueError("joint_bootstrap_study must be an object")
    allowed = {"study_counts", "true_tau_squared_values", "candidate_tau_grid", "replications",
               "bootstrap_replicates", "confidence_levels", "effects_per_study", "true_rho", "seed"}
    extra = sorted(set(cfg) - allowed)
    if extra:
        raise ValueError(f"Unsupported joint_bootstrap_study fields: {', '.join(extra)}")
    study_counts = cfg.get("study_counts", [5])
    if (not isinstance(study_counts, list) or not study_counts or
            any(isinstance(v, bool) or not isinstance(v, int) or v not in {3, 5, 8, 10, 20, 40} for v in study_counts) or
            len(set(study_counts)) != len(study_counts)):
        raise ValueError("study_counts must be a unique non-empty list from [3, 5, 8, 10, 20, 40]")
    tau_values = cfg.get("true_tau_squared_values", [0.0, 0.2])
    if (not isinstance(tau_values, list) or not tau_values or
            any(isinstance(v, bool) or not isinstance(v, (int, float)) or not isfinite(float(v)) or not 0 <= float(v) <= 5 for v in tau_values) or
            len({float(v) for v in tau_values}) != len(tau_values)):
        raise ValueError("true_tau_squared_values must be unique finite non-negative values <= 5")
    tau_values = [float(v) for v in tau_values]
    candidates = cfg.get("candidate_tau_grid", [0.0, 0.2, 0.4])
    if (not isinstance(candidates, list) or not candidates or len(candidates) > 9 or
            any(isinstance(v, bool) or not isinstance(v, (int, float)) or not isfinite(float(v)) or not 0 <= float(v) <= 5 for v in candidates) or
            len({float(v) for v in candidates}) != len(candidates)):
        raise ValueError("candidate_tau_grid must contain 1-9 unique finite values between 0 and 5")
    reps = cfg.get("replications", 10)
    boot = cfg.get("bootstrap_replicates", 10)
    effects = cfg.get("effects_per_study", 3)
    if isinstance(reps, bool) or not isinstance(reps, int) or not 10 <= reps <= 1000:
        raise ValueError("replications must be an integer between 10 and 1000")
    if isinstance(boot, bool) or not isinstance(boot, int) or not 10 <= boot <= 200:
        raise ValueError("bootstrap_replicates must be an integer between 10 and 200")
    if isinstance(effects, bool) or not isinstance(effects, int) or not 2 <= effects <= 6:
        raise ValueError("effects_per_study must be an integer between 2 and 6")
    levels = cfg.get("confidence_levels", [90, 95])
    if (not isinstance(levels, list) or not levels or
            any(isinstance(v, bool) or not isinstance(v, int) or v not in {90, 95, 99} for v in levels) or
            len(set(levels)) != len(levels)):
        raise ValueError("confidence_levels must be unique values from [90, 95, 99]")
    rho = cfg.get("true_rho", 0.35)
    if isinstance(rho, bool) or not isinstance(rho, (int, float)) or not isfinite(float(rho)):
        raise ValueError("true_rho must be finite")
    rho = float(rho)
    rho_min = -1.0 / (effects - 1) + 1e-5
    if not rho_min < rho < 0.95:
        raise ValueError(f"true_rho must be between {rho_min:.6f} and 0.95 (exclusive)")
    seed = cfg.get("seed", 20261112)
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= 2**32 - 1:
        raise ValueError("seed must be an integer between 0 and 2^32-1")
    grid_count = len(set(float(v) for v in candidates) | set(tau_values))
    # Count actual restricted/unrestricted REML model evaluations. The cap is
    # designed for synchronous API use, not large validation campaigns.
    fit_units = len(study_counts) * len(tau_values) * reps * (
        1 + boot + grid_count * (1 + 2 * boot)
    )
    if fit_units > 1600:
        raise ValueError("joint_bootstrap_study exceeds the synchronous compute budget (1,600 model-fit units); reduce scenarios, repetitions, bootstrap replicates, or candidate grid")
    return {"study_counts": study_counts, "true_tau_squared_values": tau_values,
            "candidate_tau_grid": [float(v) for v in candidates],
            "replications": reps, "bootstrap_replicates": boot,
            "confidence_levels": levels, "effects_per_study": effects,
            "true_rho": rho, "seed": seed}


def run_joint_bootstrap_interval_benchmark(config: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = validate_config(config)
    scenarios = []
    for i, n_studies in enumerate(cfg["study_counts"]):
        for j, tau_true in enumerate(cfg["true_tau_squared_values"]):
            scenario_seed = (cfg["seed"] + 104729 * (i + 1) + 13007 * (j + 1)) % (2**32)
            scenarios.append(_run_scenario(n_studies, tau_true, cfg, scenario_seed))
    grid_count = len(set(float(v) for v in cfg["candidate_tau_grid"]) | set(cfg["true_tau_squared_values"]))
    fit_units = len(cfg["study_counts"]) * len(cfg["true_tau_squared_values"]) * cfg["replications"] * (
        1 + cfg["bootstrap_replicates"] + grid_count * (1 + 2 * cfg["bootstrap_replicates"])
    )
    return {
        "schema": SCHEMA,
        "method_version": METHOD_VERSION,
        "benchmark": "joint_nuisance_parametric_bootstrap_confidence_set_inversion_for_tau_squared",
        "configuration": cfg,
        "estimated_model_fit_units": fit_units,
        "scenarios": scenarios,
        "method_definitions": {
            "asymptotic_profile_lr": "A two-parameter profile REML likelihood-ratio statistic is evaluated at each candidate tau-squared; rho is profiled as a nuisance parameter. Interior candidates use chi-square(1); the zero-boundary comparator uses the one-component 50:50 mixture reference.",
            "candidate_specific_bootstrap_lr_test_inversion": "For every candidate tau-squared, rho is estimated under that constrained null; synthetic samples are generated at the constrained fit and each sample is refit under both the constrained null and unrestricted joint model. Accepted candidates form a finite-grid confidence set.",
            "joint_plugin_percentile_interval": "Parametric samples are generated from the unrestricted joint plug-in fit; both tau-squared and rho are re-estimated in every bootstrap sample, and percentile quantiles of tau-squared form the comparator interval.",
        },
        "uncertainty_and_limitations": [
            "The inverted bootstrap confidence set is a finite-grid approximation. Reported lower and upper values are accepted grid points; no interpolation or continuous endpoint solver is claimed.",
            "Candidate-specific bootstrap calibrates using a plug-in estimate of nuisance rho under each candidate. It is not an exact finite-sample nuisance-parameter elimination procedure and does not guarantee nominal coverage.",
            "The current pilot uses a bounded number of outer replications and inner bootstrap draws. Monte Carlo standard errors quantify outer simulation error only; they do not include uncertainty from finite inner bootstrap calibration.",
            "The asymptotic 50:50 mixture comparator at tau-squared zero is conditional on usual single variance-component boundary regularity assumptions. Weak identification, covariance-boundary behavior, and very small numbers of studies can invalidate simple reference approximations.",
            "The percentile interval is a plug-in comparator and can perform poorly near the tau-squared boundary.",
            "Only normal synthetic outcomes, a fixed heterogeneous standard-error design, a study-level moderator, random study intercept, and compound-symmetric within-study covariance are represented.",
            "All data are synthetic. No clinical inference, patient-data processing, production evidence pooling, or treatment-related use is supported or authorized.",
        ],
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }
