"""Synthetic confidence-interval coverage diagnostics for tau-squared.

The study measures coverage by testing the known data-generating tau-squared
value, which is equivalent to asking whether a test-inverted confidence set
contains that value. It does not construct interval endpoints.
"""
from __future__ import annotations

from math import isfinite, sqrt
from typing import Any

import numpy as np
from scipy.optimize import minimize_scalar
from scipy.stats import chi2

from medusa.domain.synthesis_variance_components import _reml_evaluate

METHOD_VERSION = "1.0.0"
SCHEMA = "medusa.synthetic-interval-coverage.v1"


def validate_config(config: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = {} if config is None else config
    if not isinstance(cfg, dict):
        raise ValueError("coverage_study must be an object")
    rho_handling = cfg.get("rho_handling", "oracle_fixed_known")
    if rho_handling == "joint_estimated":
        from medusa.domain.synthesis_joint_bootstrap_intervals import validate_config as validate_joint_config
        if "joint_bootstrap_study" in cfg:
            if set(cfg) != {"rho_handling", "joint_bootstrap_study"}:
                raise ValueError("normalized joint-estimated coverage configuration has unexpected fields")
            joint_cfg = cfg["joint_bootstrap_study"]
        else:
            joint_cfg = {key: value for key, value in cfg.items() if key != "rho_handling"}
        return {"rho_handling": "joint_estimated",
                "joint_bootstrap_study": validate_joint_config(joint_cfg)}
    if rho_handling != "oracle_fixed_known":
        raise ValueError("rho_handling must be 'oracle_fixed_known' or 'joint_estimated'")
    allowed = {"study_counts", "true_tau_squared_values", "replications", "bootstrap_replicates",
               "confidence_levels", "effects_per_study", "true_rho", "seed", "rho_handling"}
    extra = sorted(set(cfg) - allowed)
    if extra:
        raise ValueError(f"Unsupported coverage_study fields: {', '.join(extra)}")

    study_counts = cfg.get("study_counts", [3, 10])
    if (not isinstance(study_counts, list) or not study_counts or
            any(isinstance(v, bool) or not isinstance(v, int) or v not in {3, 5, 8, 10, 20, 40} for v in study_counts) or
            len(set(study_counts)) != len(study_counts)):
        raise ValueError("study_counts must be a non-empty unique list drawn from [3, 5, 8, 10, 20, 40]")

    tau_values = cfg.get("true_tau_squared_values", [0.0, 0.2])
    if (not isinstance(tau_values, list) or not tau_values or
            any(isinstance(v, bool) or not isinstance(v, (int, float)) or not isfinite(float(v)) or not 0 <= float(v) <= 5 for v in tau_values) or
            len({float(v) for v in tau_values}) != len(tau_values)):
        raise ValueError("true_tau_squared_values must be unique finite non-negative values <= 5")
    tau_values = [float(v) for v in tau_values]

    reps = cfg.get("replications", 10)
    if isinstance(reps, bool) or not isinstance(reps, int) or not 10 <= reps <= 1000:
        raise ValueError("replications must be an integer between 10 and 1000")
    boot = cfg.get("bootstrap_replicates", 10)
    if isinstance(boot, bool) or not isinstance(boot, int) or not 10 <= boot <= 200:
        raise ValueError("bootstrap_replicates must be an integer between 10 and 200")
    effects = cfg.get("effects_per_study", 3)
    if isinstance(effects, bool) or not isinstance(effects, int) or not 2 <= effects <= 6:
        raise ValueError("effects_per_study must be an integer between 2 and 6")
    levels = cfg.get("confidence_levels", [90, 95])
    if (not isinstance(levels, list) or not levels or
            any(isinstance(v, bool) or not isinstance(v, int) or v not in {90, 95, 99} for v in levels) or
            len(set(levels)) != len(levels)):
        raise ValueError("confidence_levels must be a unique non-empty list drawn from [90, 95, 99]")
    rho = cfg.get("true_rho", 0.35)
    if isinstance(rho, bool) or not isinstance(rho, (int, float)) or not isfinite(float(rho)):
        raise ValueError("true_rho must be a finite number")
    rho = float(rho)
    rho_min = -1.0 / (effects - 1) + 1e-5
    if not rho_min < rho < 0.95:
        raise ValueError(f"true_rho must be between {rho_min:.6f} and 0.95 (exclusive)")
    seed = cfg.get("seed", 20261111)
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= 2**32 - 1:
        raise ValueError("seed must be an integer between 0 and 2^32-1")

    # Oracle-rho design: one primary fit + B percentile fits + B LR fits.
    work = len(study_counts) * len(tau_values) * reps * (1 + 2 * boot)
    if work > 1500:
        raise ValueError("coverage_study exceeds the bounded compute budget (1,500 model-fit units); reduce scenarios, replications, or bootstrap_replicates")
    return {"study_counts": study_counts, "true_tau_squared_values": tau_values,
            "replications": reps, "bootstrap_replicates": boot,
            "confidence_levels": levels, "effects_per_study": effects,
            "true_rho": rho, "seed": seed, "rho_handling": "oracle_fixed_known"}


def _design(n_studies: int, effects: int) -> tuple[list[np.ndarray], list[float]]:
    moderators = np.linspace(-1.0, 1.0, n_studies, dtype=float)
    if np.std(moderators) > 0:
        moderators = (moderators - np.mean(moderators)) / np.std(moderators)
    se_blocks = []
    base = np.linspace(0.22, 0.72, effects, dtype=float)
    for i in range(n_studies):
        # Fixed heterogeneous SE design; held constant across repeated samples.
        scale = 0.90 + 0.04 * (i % 4)
        se_blocks.append(base * scale)
    return se_blocks, [float(v) for v in moderators]


def _simulate(se_blocks: list[np.ndarray], moderators: list[float], tau2: float,
              rho: float, beta: list[float] | np.ndarray, rng: np.random.Generator) -> list[np.ndarray]:
    y_blocks = []
    for se, moderator in zip(se_blocks, moderators):
        q = len(se)
        corr = np.full((q, q), rho, dtype=float)
        np.fill_diagonal(corr, 1.0)
        sampling = np.diag(se) @ np.linalg.cholesky(corr) @ rng.normal(size=q)
        random_intercept = sqrt(max(0.0, tau2)) * float(rng.normal())
        y = float(beta[0]) + float(beta[1]) * moderator + random_intercept + sampling
        y_blocks.append(np.asarray(y, dtype=float))
    return y_blocks


def _fit_known_rho(y_blocks: list[np.ndarray], se_blocks: list[np.ndarray], moderators: list[float],
                   rho: float) -> dict[str, Any]:
    """Fast one-dimensional REML fit in the oracle-rho submodel."""
    all_y = np.concatenate(y_blocks)
    all_se = np.concatenate(se_blocks)
    tau_upper = max(1.0, 100.0 * (float(np.var(all_y)) + float(np.mean(all_se ** 2)) + 1.0))

    def objective(tau: float) -> float:
        try:
            ll = float(_reml_evaluate(y_blocks, se_blocks, moderators, float(tau), rho,
                                      "compound_symmetry")["reml_log_likelihood"])
            return -ll if isfinite(ll) else 1e100
        except (ValueError, np.linalg.LinAlgError, FloatingPointError):
            return 1e100

    result = minimize_scalar(objective, method="bounded", bounds=(0.0, tau_upper),
                             options={"xatol": 1e-6, "maxiter": 80})
    candidates = [(0.0, objective(0.0)), (float(tau_upper), objective(tau_upper)),
                  (float(result.x), float(result.fun))]
    tau_hat, best_obj = min(candidates, key=lambda item: item[1])
    if not isfinite(best_obj) or best_obj >= 1e99:
        raise ValueError("oracle-rho REML fit failed")
    evaluated = _reml_evaluate(y_blocks, se_blocks, moderators, tau_hat, rho, "compound_symmetry")
    return {"tau_squared_estimate": float(tau_hat), "rho_estimate": float(rho),
            "reml_log_likelihood": float(evaluated["reml_log_likelihood"]),
            "fixed_effects": evaluated["beta"].tolist(),
            "converged": bool(result.success), "optimizer": "bounded_scalar_oracle_rho",
            "tau_squared_at_zero_boundary": bool(tau_hat <= 1e-8)}


def _constrained_fit(y_blocks: list[np.ndarray], se_blocks: list[np.ndarray], moderators: list[float],
                     tau2: float, rho: float) -> dict[str, Any]:
    """Evaluate the candidate under the controlled oracle-rho design."""
    evaluated = _reml_evaluate(y_blocks, se_blocks, moderators, tau2, rho, "compound_symmetry")
    return {"tau_squared": float(tau2), "rho": float(rho),
            "log_likelihood": float(evaluated["reml_log_likelihood"]), "beta": evaluated["beta"]}


def _lr_statistic(y_blocks: list[np.ndarray], se_blocks: list[np.ndarray], moderators: list[float],
                  candidate_tau2: float, rho: float) -> tuple[float, dict[str, Any], dict[str, Any]]:
    constrained = _constrained_fit(y_blocks, se_blocks, moderators, candidate_tau2, rho)
    alternative = _fit_known_rho(y_blocks, se_blocks, moderators, rho)
    if not bool(alternative["converged"]):
        raise ValueError("alternative REML optimizer did not converge")
    lr = max(0.0, 2.0 * (float(alternative["reml_log_likelihood"]) - constrained["log_likelihood"]))
    return float(lr), constrained, alternative


def _interval_result(covered: list[bool], requested: int, failures: int,
                     bootstrap_valid: list[int] | None = None) -> dict[str, Any]:
    n = len(covered)
    p = float(sum(covered) / n) if n else None
    return {"coverage_probability": p,
            "coverage_monte_carlo_se": sqrt(p * (1.0 - p) / n) if n and p is not None else None,
            "valid_outer_replications": n,
            "outer_fit_failures": failures,
            "valid_outer_replication_rate": n / requested,
            "mean_valid_inner_bootstrap_replications": float(np.mean(bootstrap_valid)) if bootstrap_valid else None}


def _run_scenario(n_studies: int, tau_true: float, cfg: dict[str, Any],
                  seed: int) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    se_blocks, moderators = _design(n_studies, cfg["effects_per_study"])
    levels = cfg["confidence_levels"]
    covered = {
        "restricted_lr_chi_square_oracle_rho": {str(level): [] for level in levels},
        "restricted_lr_half_chi_square_mixture_oracle_rho": {str(level): [] for level in levels},
        "plugin_percentile_bootstrap": {str(level): [] for level in levels},
        "candidate_specific_bootstrap_lr_test_inversion": {str(level): [] for level in levels},
    }
    outer_failures = 0
    percentile_boot_valid: list[int] = []
    calibrated_lr_valid: list[int] = []
    calibrated_lr_failures = 0
    percentile_failures = 0
    lr_bootstrap_critical_values: dict[str, list[float]] = {str(level): [] for level in levels}

    for _ in range(cfg["replications"]):
        y = _simulate(se_blocks, moderators, tau_true, cfg["true_rho"], [0.0, 0.4], rng)
        try:
            observed_lr, constrained, alternative = _lr_statistic(y, se_blocks, moderators, tau_true, cfg["true_rho"])
        except (ValueError, ArithmeticError, np.linalg.LinAlgError, FloatingPointError, KeyError):
            outer_failures += 1
            continue

        # Profile LR test inversion coverage at the known true candidate.
        for level in levels:
            key = str(level)
            chi_cut = float(chi2.ppf(level / 100.0, 1))
            covered["restricted_lr_chi_square_oracle_rho"][key].append(observed_lr <= chi_cut)
            if tau_true == 0.0 and level > 50:
                mix_cut = float(chi2.ppf(2.0 * level / 100.0 - 1.0, 1))
                covered["restricted_lr_half_chi_square_mixture_oracle_rho"][key].append(observed_lr <= mix_cut)

        # Plug-in percentile bootstrap: refit tau-squared under the fitted alternative.
        boot_tau: list[float] = []
        for _b in range(cfg["bootstrap_replicates"]):
            try:
                yb = _simulate(se_blocks, moderators, float(alternative["tau_squared_estimate"]),
                               cfg["true_rho"], alternative["fixed_effects"], rng)
                fb = _fit_known_rho(yb, se_blocks, moderators, cfg["true_rho"])
                if not bool(fb["converged"]) or not isfinite(float(fb["tau_squared_estimate"])):
                    percentile_failures += 1
                    continue
                boot_tau.append(max(0.0, float(fb["tau_squared_estimate"])))
            except (ValueError, ArithmeticError, np.linalg.LinAlgError, FloatingPointError, KeyError):
                percentile_failures += 1
        percentile_boot_valid.append(len(boot_tau))
        if len(boot_tau) >= max(10, int(0.8 * cfg["bootstrap_replicates"])):
            vals = np.asarray(boot_tau, dtype=float)
            for level in levels:
                alpha = 1.0 - level / 100.0
                lo, hi = np.quantile(vals, [alpha / 2.0, 1.0 - alpha / 2.0])
                covered["plugin_percentile_bootstrap"][str(level)].append(bool(lo <= tau_true <= hi))

        # Candidate-specific parametric bootstrap for test-inversion coverage.
        # Each resample is generated under H0: tau² = tau_true and the known
        # generating rho; the LR is recalculated from the constrained and
        # unrestricted fits in the oracle-rho submodel.
        lr_values: list[float] = []
        for _b in range(cfg["bootstrap_replicates"]):
            try:
                yb = _simulate(se_blocks, moderators, tau_true, cfg["true_rho"],
                               constrained["beta"], rng)
                lrb, _, _ = _lr_statistic(yb, se_blocks, moderators, tau_true, cfg["true_rho"])
                if isfinite(lrb):
                    lr_values.append(lrb)
                else:
                    calibrated_lr_failures += 1
            except (ValueError, ArithmeticError, np.linalg.LinAlgError, FloatingPointError, KeyError):
                calibrated_lr_failures += 1
        calibrated_lr_valid.append(len(lr_values))
        if len(lr_values) >= max(10, int(0.8 * cfg["bootstrap_replicates"])):
            for level in levels:
                key = str(level)
                cutoff = float(np.quantile(np.asarray(lr_values), level / 100.0, method="higher"))
                lr_bootstrap_critical_values[key].append(cutoff)
                covered["candidate_specific_bootstrap_lr_test_inversion"][key].append(observed_lr <= cutoff)

    methods: dict[str, Any] = {}
    for method, by_level in covered.items():
        methods[method] = {
            key: _interval_result(values, cfg["replications"], outer_failures,
                                 percentile_boot_valid if method == "plugin_percentile_bootstrap" else
                                 calibrated_lr_valid if method == "candidate_specific_bootstrap_lr_test_inversion" else None)
            for key, values in by_level.items()
        }
    critical_summary = {}
    for level, values in lr_bootstrap_critical_values.items():
        critical_summary[level] = {
            "median": float(np.median(values)) if values else None,
            "minimum": float(np.min(values)) if values else None,
            "maximum": float(np.max(values)) if values else None,
            "valid_outer_candidate_bootstraps": len(values),
        }
    return {
        "scenario": {"n_studies": n_studies, "effects_per_study": cfg["effects_per_study"],
                     "true_tau_squared": tau_true, "true_rho": cfg["true_rho"],
                     "rho_handling": "oracle_fixed_known",
                     "cluster_size_design": "balanced", "standard_error_design": "fixed_heterogeneous"},
        "requested_outer_replications": cfg["replications"],
        "outer_fit_failures": outer_failures,
        "inner_bootstrap": {"replications_requested_per_outer_sample": cfg["bootstrap_replicates"],
                             "percentile_bootstrap_total_failures": percentile_failures,
                             "candidate_lr_bootstrap_total_failures": calibrated_lr_failures,
                             "mean_valid_percentile_replicates": float(np.mean(percentile_boot_valid)) if percentile_boot_valid else None,
                             "mean_valid_candidate_lr_replicates": float(np.mean(calibrated_lr_valid)) if calibrated_lr_valid else None},
        "coverage_by_method_and_confidence_level": methods,
        "candidate_lr_bootstrap_critical_value_summary": critical_summary,
        "status": "pilot_coverage_diagnostic",
    }


def run_interval_coverage_benchmark(config: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = validate_config(config)
    all_results = []
    # Stable scenario-specific seed derivation independent of execution ordering.
    for i, n_studies in enumerate(cfg["study_counts"]):
        for j, tau_true in enumerate(cfg["true_tau_squared_values"]):
            scenario_seed = (cfg["seed"] + 104729 * (i + 1) + 13007 * (j + 1)) % (2**32)
            all_results.append(_run_scenario(n_studies, tau_true, cfg, scenario_seed))

    return {
        "schema": SCHEMA,
        "method_version": METHOD_VERSION,
        "benchmark": "tau_squared_confidence_interval_coverage_by_test_inversion_oracle_rho",
        "configuration": cfg,
        "estimated_model_fit_units": cfg["estimated_model_fit_units"] if "estimated_model_fit_units" in cfg else (
            len(cfg["study_counts"]) * len(cfg["true_tau_squared_values"]) * cfg["replications"] *
            (1 + 2 * cfg["bootstrap_replicates"])
        ),
        "scenarios": all_results,
        "method_definitions": {
            "restricted_lr_chi_square_oracle_rho": "Coverage is assessed by the restricted-likelihood ratio statistic at the true tau-squared candidate against the asymptotic chi-square(1) cutoff, with rho fixed to its known generating value. This is equivalent to inclusion in the test-inverted confidence set for this oracle-rho submodel; interval endpoints are not constructed.",
            "restricted_lr_half_chi_square_mixture_oracle_rho": "At tau-squared=0 only, compares with the 50:50 point-mass-at-zero / chi-square(1) reference for the one-variance-component oracle-rho submodel; assumptions are stated explicitly.",
            "plugin_percentile_bootstrap": "Coverage is assessed from a percentile interval of tau-squared estimates obtained by refitting parametric samples generated under the outer sample's fitted alternative, with rho fixed at its known design value. This is a plug-in bootstrap and can be biased near the boundary.",
            "candidate_specific_bootstrap_lr_test_inversion": "For each outer sample, calibrates the LR test at the true candidate tau-squared by simulating under that candidate and the known fixed rho. Inclusion of the true candidate in the inverted test set is recorded; interval endpoints are not constructed.",
        },
        "uncertainty_and_limitations": [
            "This is a bounded pilot Monte Carlo experiment, not a definitive validation. Coverage Monte Carlo standard errors quantify only outer-simulation sampling error.",
            "Inner bootstrap critical values are noisy when bootstrap_replicates is small; 20 or fewer replicates cannot support stable 99% tail calibration.",
            "Coverage is conditional on valid outer fits and valid inner bootstrap sets; all failure counts and denominators are reported.",
            "Only normal sampling errors, a fixed heterogeneous standard-error design, a study-level moderator, random study intercept, and compound-symmetric within-study sampling-error correlation are represented. The sampling-error correlation rho is fixed to its known generating value (oracle-rho design), not estimated.",
            "The 50:50 mixture comparator relies on the usual one-component boundary regularity conditions; this oracle-rho experiment does not validate that reference for the full model with estimated rho.",
            "Test-inversion coverage is evaluated at the known true candidate; no general-purpose confidence interval endpoints are generated in this release.",
            "Results do not directly validate the full V4.28/V4.30 model where rho is estimated jointly with tau-squared; joint-nuisance coverage remains a separate validation target.",
            "All data are generated synthetically. No observed evidence, patient data, clinical inference, or production pooling is supported or authorized.",
        ],
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }
