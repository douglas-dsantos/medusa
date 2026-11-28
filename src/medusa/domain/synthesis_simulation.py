"""Monte Carlo operating-characteristic checks for MEDUSA meta-analysis methods.

Synthetic-only. The data-generating process is a univariate normal-normal
random-effects model with known parameters. This is software/method validation,
not evidence synthesis, biological validation, clinical advice, or a guarantee
that methods perform well outside the declared simulation conditions.
"""
from __future__ import annotations

from math import fsum, isfinite, log, sqrt
from statistics import median, stdev
from typing import Any

import numpy as np
from scipy.optimize import minimize_scalar
from scipy.stats import norm, t

from medusa.domain.synthesis_meta_analysis import (
    METHOD_RANDOM_DL,
    METHOD_RANDOM_PM,
    METHOD_RANDOM_REML,
    _q_at_tau,
    _tau2_dl,
    _tau2_pm,
    _tau2_reml,
    _weighted_summary,
)

SIMULATION_METHOD_VERSION = "1.0.0"
REFERENCE_FIXTURE_ID = "medusa-crosscheck-normal-normal-001"
REFERENCE_EFFECTS = [0.2, 1.4, 2.7, 3.1]
REFERENCE_VARIANCES = [0.4, 1.2, 0.8, 2.0]

METHODS = {
    METHOD_RANDOM_DL: _tau2_dl,
    METHOD_RANDOM_REML: _tau2_reml,
    METHOD_RANDOM_PM: _tau2_pm,
}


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


def validate_simulation_config(config: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(config, dict):
        raise ValueError("simulation configuration must be an object")
    allowed = {
        "number_of_studies", "replications", "true_mean", "true_tau_squared",
        "within_study_se_design", "within_study_se", "min_within_study_se",
        "max_within_study_se", "seed",
    }
    extra = sorted(set(config) - allowed)
    if extra:
        raise ValueError(f"Unsupported simulation configuration fields: {', '.join(extra)}")

    k = config.get("number_of_studies", 8)
    if isinstance(k, bool) or not isinstance(k, int) or not 3 <= k <= 30:
        raise ValueError("number_of_studies must be an integer between 3 and 30")
    reps = config.get("replications", 1000)
    if isinstance(reps, bool) or not isinstance(reps, int) or not 100 <= reps <= 5000:
        raise ValueError("replications must be an integer between 100 and 5000")
    if k * reps > 100_000:
        raise ValueError("number_of_studies * replications must not exceed 100000")
    seed = config.get("seed", 20261107)
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= 2**32 - 1:
        raise ValueError("seed must be an integer between 0 and 2^32-1")

    design = config.get("within_study_se_design", "balanced")
    if not isinstance(design, str) or design not in {"balanced", "heterogeneous"}:
        raise ValueError("within_study_se_design must be 'balanced' or 'heterogeneous'")
    normalized = {
        "number_of_studies": k,
        "replications": reps,
        "true_mean": _number(config.get("true_mean", 0.0), "true_mean", minimum=-100000, maximum=100000),
        "true_tau_squared": _number(config.get("true_tau_squared", 0.25), "true_tau_squared", minimum=0, maximum=10000),
        "within_study_se_design": design,
        "seed": seed,
    }
    if design == "balanced":
        normalized["within_study_se"] = _number(config.get("within_study_se", 0.5), "within_study_se", minimum=1e-6, maximum=100)
    else:
        low = _number(config.get("min_within_study_se", 0.25), "min_within_study_se", minimum=1e-6, maximum=100)
        high = _number(config.get("max_within_study_se", 1.0), "max_within_study_se", minimum=1e-6, maximum=100)
        if high <= low:
            raise ValueError("max_within_study_se must be greater than min_within_study_se")
        normalized.update({"min_within_study_se": low, "max_within_study_se": high})
    return normalized


def _mcse_mean(values: list[float]) -> float | None:
    if len(values) < 2:
        return None
    return stdev(values) / sqrt(len(values))


def _summarize_method(method: str, tau2_values: list[float], mu_errors: list[float],
                      inference: dict[str, dict[str, list[float]]], true_tau2: float,
                      replications: int, failures: int) -> dict[str, Any]:
    valid = len(tau2_values)
    tau_errors = [x - true_tau2 for x in tau2_values]
    tau_bias = fsum(tau_errors) / valid if valid else None
    mu_bias = fsum(mu_errors) / valid if valid else None
    inference_summary: dict[str, Any] = {}
    for name, items in inference.items():
        cover = items["covered"]
        n = len(cover)
        p = fsum(cover) / n if n else None
        inference_summary[name] = {
            "valid_intervals": n,
            "coverage_probability": p,
            "coverage_monte_carlo_se": sqrt(p * (1.0 - p) / n) if n and p is not None else None,
            "mean_interval_width": fsum(items["widths"]) / n if n else None,
        }
    return {
        "method": method,
        "requested_replications": replications,
        "valid_replications": valid,
        "convergence_failures": failures,
        "valid_replication_rate": valid / replications,
        "tau_squared": {
            "true_value": true_tau2,
            "mean_estimate": fsum(tau2_values) / valid if valid else None,
            "median_estimate": median(tau2_values) if valid else None,
            "bias": tau_bias,
            "bias_monte_carlo_se": _mcse_mean(tau_errors),
            "root_mean_squared_error": sqrt(fsum(x * x for x in tau_errors) / valid) if valid else None,
            "boundary_zero_rate": sum(x <= 1e-12 for x in tau2_values) / valid if valid else None,
        },
        "pooled_mean": {
            "true_value": None,
            "bias": mu_bias,
            "bias_monte_carlo_se": _mcse_mean(mu_errors),
            "root_mean_squared_error": sqrt(fsum(x * x for x in mu_errors) / valid) if valid else None,
        },
        "inference": inference_summary,
    }


def run_monte_carlo_benchmark(config: dict[str, Any]) -> dict[str, Any]:
    """Run a deterministic, bounded Monte Carlo benchmark under the declared DGP."""
    cfg = validate_simulation_config(config)
    k, reps = cfg["number_of_studies"], cfg["replications"]
    true_mu, true_tau2 = cfg["true_mean"], cfg["true_tau_squared"]
    rng = np.random.default_rng(cfg["seed"])
    df = k - 1
    tcrit = float(t.ppf(0.975, df))
    accum = {
        method: {"tau2": [], "mu_errors": [], "inference": {
            "hartung_knapp": {"covered": [], "widths": []},
            "modified_hartung_knapp": {"covered": [], "widths": []},
        }, "failures": 0}
        for method in METHODS
    }
    tau_sd = sqrt(true_tau2)

    for _ in range(reps):
        if cfg["within_study_se_design"] == "balanced":
            ses = np.full(k, cfg["within_study_se"], dtype=float)
        else:
            ses = rng.uniform(cfg["min_within_study_se"], cfg["max_within_study_se"], size=k)
        true_effects = rng.normal(true_mu, tau_sd, size=k) if tau_sd > 0 else np.full(k, true_mu)
        observed = rng.normal(true_effects, ses)
        yi = observed.tolist()
        vi = (ses * ses).tolist()
        fixed_weights = [1.0 / v for v in vi]
        q0 = _q_at_tau(yi, vi, 0.0)
        for method, estimator in METHODS.items():
            try:
                if method == METHOD_RANDOM_DL:
                    tau2_hat = estimator(yi, vi, q0, df, fixed_weights)
                else:
                    tau2_hat = estimator(yi, vi, df) if method == METHOD_RANDOM_PM else estimator(yi, vi)
                if not isfinite(tau2_hat) or tau2_hat < 0:
                    raise ValueError("Invalid tau-squared estimate")
                mu_hat, _, weights = _weighted_summary(yi, vi, tau2_hat)
                q_at_hat = _q_at_tau(yi, vi, tau2_hat)
                q_hk = max(0.0, q_at_hat / df)
                sum_w = fsum(weights)
                for inference_name, scale in (("hartung_knapp", q_hk), ("modified_hartung_knapp", max(1.0, q_hk))):
                    interval_se = sqrt(scale / sum_w)
                    low, high = mu_hat - tcrit * interval_se, mu_hat + tcrit * interval_se
                    accum[method]["inference"][inference_name]["covered"].append(float(low <= true_mu <= high))
                    accum[method]["inference"][inference_name]["widths"].append(high - low)
                accum[method]["tau2"].append(float(tau2_hat))
                accum[method]["mu_errors"].append(float(mu_hat - true_mu))
            except (ValueError, ArithmeticError, OverflowError, ZeroDivisionError):
                accum[method]["failures"] += 1

    methods = [
        _summarize_method(method, values["tau2"], values["mu_errors"], values["inference"],
                          true_tau2, reps, values["failures"])
        for method, values in accum.items()
    ]
    for entry in methods:
        entry["pooled_mean"]["true_value"] = true_mu
    return {
        "schema": "medusa.synthetic-monte-carlo-meta-analysis.v1",
        "simulation_method_version": SIMULATION_METHOD_VERSION,
        "data_generating_process": {
            "model": "univariate_normal_normal_random_effects",
            "true_effect_distribution": "normal", "sampling_distribution": "normal",
            "number_of_studies": k, "true_mean": true_mu,
            "true_tau_squared": true_tau2, "within_study_se_design": cfg["within_study_se_design"],
            "within_study_se": cfg.get("within_study_se"),
            "min_within_study_se": cfg.get("min_within_study_se"),
            "max_within_study_se": cfg.get("max_within_study_se"),
            "variance_known_to_generator": True,
        },
        "execution": {"replications": reps, "seed": cfg["seed"], "rng": "numpy.default_rng/PCG64",
                      "confidence_level": 0.95, "degrees_of_freedom_for_hk": df},
        "method_results": methods,
        "interpretation_limits": [
            "This benchmark uses only synthetic data from a univariate normal-normal random-effects model.",
            "Within-study variances are known by construction; real-world variance derivation uncertainty is not simulated.",
            "Normal true effects and normal sampling errors are assumptions, not universal properties of biological evidence.",
            "Coverage is conditional on this declared data-generating process and does not certify clinical or biological validity.",
            "Dependence, shared controls, multi-arm trials, missingness, selective reporting, outliers and model misspecification are not represented.",
            "Monte Carlo standard errors quantify simulation noise; they are not uncertainty intervals for real biological effects.",
        ],
        "synthetic_only": True,
        "clinical_use_authorized": False,
    }


def _restricted_loglik_objective(tau2: float, yi: list[float], vi: list[float]) -> float:
    weights = [1.0 / (v + tau2) for v in vi]
    sum_w = fsum(weights)
    mu = fsum(w * y for w, y in zip(weights, yi)) / sum_w
    q = fsum(w * (y - mu) ** 2 for w, y in zip(weights, yi))
    return fsum(log(v + tau2) for v in vi) + log(sum_w) + q


def run_reference_cross_validation() -> dict[str, Any]:
    """Compare a fixed fixture with Statsmodels and an independent REML optimizer."""
    yi, vi = REFERENCE_EFFECTS, REFERENCE_VARIANCES
    df = len(yi) - 1
    q0 = _q_at_tau(yi, vi, 0.0)
    fixed_weights = [1.0 / v for v in vi]
    checks: list[dict[str, Any]] = []
    try:
        from statsmodels.stats.meta_analysis import combine_effects
        from importlib.metadata import version
        statsmodels_version = version("statsmodels")
        external_dl = combine_effects(np.asarray(yi, dtype=float), np.asarray(vi, dtype=float), method_re="chi2")
        external_pm = combine_effects(np.asarray(yi, dtype=float), np.asarray(vi, dtype=float), method_re="iterated")
        references = {
            METHOD_RANDOM_DL: (float(external_dl.tau2), float(external_dl.mean_effect_re), "statsmodels.combine_effects(method_re='chi2')"),
            METHOD_RANDOM_PM: (float(external_pm.tau2), float(external_pm.mean_effect_re), "statsmodels.combine_effects(method_re='iterated')"),
        }
        for method, (reference_tau2, reference_mu, reference_name) in references.items():
            medusa_tau2 = (_tau2_dl(yi, vi, q0, df, fixed_weights) if method == METHOD_RANDOM_DL
                           else _tau2_pm(yi, vi, df))
            medusa_mu = _weighted_summary(yi, vi, medusa_tau2)[0]
            tau_diff = abs(medusa_tau2 - reference_tau2)
            mu_diff = abs(medusa_mu - reference_mu)
            checks.append({"method": method, "reference": reference_name,
                           "medusa_tau_squared": medusa_tau2, "reference_tau_squared": reference_tau2,
                           "absolute_tau_squared_difference": tau_diff,
                           "medusa_pooled_mean": medusa_mu, "reference_pooled_mean": reference_mu,
                           "absolute_pooled_mean_difference": mu_diff,
                           "passed": tau_diff <= 1e-7 and mu_diff <= 1e-7})
    except ImportError:
        statsmodels_version = "not-installed"

    # Independent REML check: minimize the restricted negative log-likelihood,
    # rather than solving MEDUSA's score equation by root finding.
    upper = max(10.0, 100.0 * max(vi), 100.0 * (max(yi) - min(yi)) ** 2)
    optimum = minimize_scalar(lambda x: _restricted_loglik_objective(float(x), yi, vi),
                              bounds=(0.0, upper), method="bounded",
                              options={"xatol": 1e-12, "maxiter": 1000})
    reference_reml_tau2 = 0.0 if not optimum.success else float(optimum.x)
    medusa_reml_tau2 = _tau2_reml(yi, vi)
    medusa_reml_mu = _weighted_summary(yi, vi, medusa_reml_tau2)[0]
    reference_reml_weights = [1.0 / (variance + reference_reml_tau2) for variance in vi]
    reference_reml_mu = sum(weight * effect for weight, effect in zip(reference_reml_weights, yi)) / sum(reference_reml_weights)
    reml_tau_diff = abs(medusa_reml_tau2 - reference_reml_tau2)
    reml_mu_diff = abs(medusa_reml_mu - reference_reml_mu)
    checks.append({"method": METHOD_RANDOM_REML,
                   "reference": "scipy.minimize_scalar on restricted log-likelihood",
                   "medusa_tau_squared": medusa_reml_tau2,
                   "reference_tau_squared": reference_reml_tau2,
                   "absolute_tau_squared_difference": reml_tau_diff,
                   "medusa_pooled_mean": medusa_reml_mu,
                   "reference_pooled_mean": reference_reml_mu,
                   "absolute_pooled_mean_difference": reml_mu_diff,
                   "optimizer_success": bool(optimum.success),
                   "passed": bool(optimum.success and reml_tau_diff <= 1e-6 and reml_mu_diff <= 1e-6)})
    passed = sum(bool(x["passed"]) for x in checks)
    status = "passed" if passed == 3 else ("partial" if passed else "failed")
    if statsmodels_version == "not-installed":
        status = "partial"
    return {
        "schema": "medusa.independent-reference-crosscheck.v1",
        "fixture_id": REFERENCE_FIXTURE_ID,
        "fixture_effects": yi,
        "fixture_variances": vi,
        "statsmodels_version": statsmodels_version,
        "checks": checks,
        "passed_checks": passed,
        "total_checks": 3,
        "status": status,
        "limitations": [
            "This is one fixed numerical fixture, not a broad equivalence study.",
            "Statsmodels independently checks DL and Paule-Mandel; REML is checked by a separate likelihood optimizer.",
            "The same mathematical model and fixture are used, but agreement does not prove correctness for all inputs.",
        ],
    }
