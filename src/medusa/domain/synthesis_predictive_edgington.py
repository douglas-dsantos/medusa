"""Confidence-distribution predictive inference for independent-study meta-analysis.

Research-only implementation inspired by Kronthaler & Held (Biometrics, 2026).
The method is intentionally restricted to one independent effect estimate per
study, fixed within-study variances, and normally distributed random effects.
It is not interchangeable with MEDUSA's dependent/multilevel effect models.
"""
from __future__ import annotations

from hashlib import sha256
from math import comb, factorial, isfinite, sqrt
from typing import Any

import numpy as np
from scipy.optimize import brentq, minimize_scalar
from scipy.special import ndtr
from scipy.stats import chi2, skew, t

METHOD_VERSION = "1.1.0"
SCHEMA = "medusa.synthetic-predictive-cd-edgington.v1"
REFERENCE_DOI = "10.1093/biomtc/ujag167"


def _validate_vectors(effects: list[float] | np.ndarray,
                      standard_errors: list[float] | np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    y = np.asarray(effects, dtype=float)
    se = np.asarray(standard_errors, dtype=float)
    if y.ndim != 1 or se.ndim != 1 or len(y) != len(se):
        raise ValueError("effects and standard_errors must be one-dimensional vectors of equal length")
    if not 3 <= len(y) <= 50:
        raise ValueError("the independent-study method requires between 3 and 50 study effects")
    if not np.all(np.isfinite(y)):
        raise ValueError("effects must contain only finite values")
    if not np.all(np.isfinite(se)) or np.any(se <= 0):
        raise ValueError("standard_errors must be finite and strictly positive")
    return y, se * se


def _q_tau2(tau2: float, y: np.ndarray, variances: np.ndarray) -> float:
    weights = 1.0 / (variances + float(tau2))
    centered = y - float(np.mean(y))
    total_weight = float(np.sum(weights))
    weighted_sum = float(np.dot(weights, centered))
    return max(0.0, float(np.dot(weights, centered * centered) - weighted_sum * weighted_sum / total_weight))


def _q_tau2_many(tau2: np.ndarray, centered_y: np.ndarray,
                 variances: np.ndarray) -> np.ndarray:
    weights = 1.0 / (variances[None, :] + tau2[:, None])
    sw = np.sum(weights, axis=1)
    sy = weights @ centered_y
    sy2 = weights @ (centered_y * centered_y)
    return np.maximum(0.0, sy2 - (sy * sy / sw))


def _paule_mandel_tau2(y: np.ndarray, variances: np.ndarray) -> float:
    """Paule-Mandel point estimate; used only for the PCD-fixed comparator."""
    target = float(len(y) - 1)
    q0 = _q_tau2(0.0, y, variances)
    if q0 <= target:
        return 0.0
    high = max(1.0, float(np.var(y)), float(np.max(variances)))
    while _q_tau2(high, y, variances) > target:
        high *= 2.0
        if high > 1e14:
            raise ArithmeticError("could not bracket Paule-Mandel tau-squared root")
    return float(brentq(lambda x: _q_tau2(x, y, variances) - target,
                        0.0, high, xtol=1e-11, rtol=1e-10, maxiter=200))


def _tau2_draw_chunk(w_draws: np.ndarray, y: np.ndarray,
                     variances: np.ndarray) -> np.ndarray:
    """Invert generalized Q in a vectorized bisection, clipping at tau²=0."""
    centered = y - float(np.mean(y))
    q0 = _q_tau2(0.0, y, variances)
    draws = np.zeros(len(w_draws), dtype=float)
    positive = w_draws < q0
    if not np.any(positive):
        return draws
    target = w_draws[positive]
    high_scalar = max(1.0, float(np.var(y)), float(np.max(variances)))
    while float(_q_tau2_many(np.asarray([high_scalar]), centered, variances)[0]) > float(np.min(target)):
        high_scalar *= 2.0
        if high_scalar > 1e14:
            raise ArithmeticError("could not bracket generalized-Q tau-squared draws")
    low = np.zeros(len(target), dtype=float)
    high = np.full(len(target), high_scalar, dtype=float)
    for _ in range(72):
        mid = (low + high) / 2.0
        q_mid = _q_tau2_many(mid, centered, variances)
        move_low = q_mid > target
        low[move_low] = mid[move_low]
        high[~move_low] = mid[~move_low]
    draws[positive] = (low + high) / 2.0
    return draws


def _edgington_cdf(mu: np.ndarray, tau2: np.ndarray, y: np.ndarray,
                    variances: np.ndarray) -> np.ndarray:
    """One-sided Edgington combined p-value function, used as a CD CDF."""
    k = len(y)
    scale = np.sqrt(tau2[:, None] + variances[None, :])
    one_sided = ndtr((mu[:, None] - y[None, :]) / scale)
    total = np.sum(one_sided, axis=1)
    if k >= 12:
        # CLT approximation used in the 2026 article for k >= 12.
        combined = ndtr(np.sqrt(12.0 * k) * (total / k - 0.5))
    else:
        # Exact Irwin-Hall CDF: P(sum(U_i) <= total), U_i iid Uniform(0,1).
        combined = np.zeros_like(total)
        for j in range(k):
            delta = np.maximum(total - float(j), 0.0)
            combined += ((-1.0) ** j) * comb(k, j) * np.power(delta, k)
        combined /= float(factorial(k))
    return np.clip(combined, 0.0, 1.0)


def _mu_draw_chunk(uniforms: np.ndarray, tau2: np.ndarray, y: np.ndarray,
                   variances: np.ndarray) -> np.ndarray:
    k = len(y)
    scale = np.sqrt(tau2 + float(np.max(variances)))
    low = np.full(len(uniforms), float(np.min(y)) - 16.0 * scale)
    high = np.full(len(uniforms), float(np.max(y)) + 16.0 * scale)
    for _ in range(72):
        mid = (low + high) / 2.0
        cdf = _edgington_cdf(mid, tau2, y, variances)
        move_low = cdf < uniforms
        low[move_low] = mid[move_low]
        high[~move_low] = mid[~move_low]
    return (low + high) / 2.0


def _draw_pcd(y: np.ndarray, variances: np.ndarray, draws: int,
              rng: np.random.Generator, *, tau2_fixed: float | None = None,
              batch_size: int = 5000) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    tau_samples = np.empty(draws, dtype=float)
    mu_samples = np.empty(draws, dtype=float)
    predictive_samples = np.empty(draws, dtype=float)
    df = len(y) - 1
    for start in range(0, draws, batch_size):
        stop = min(draws, start + batch_size)
        n = stop - start
        if tau2_fixed is None:
            w = rng.chisquare(df, size=n)
            tau = _tau2_draw_chunk(w, y, variances)
        else:
            tau = np.full(n, float(tau2_fixed), dtype=float)
        mu = _mu_draw_chunk(rng.uniform(size=n), tau, y, variances)
        future = mu + np.sqrt(tau) * rng.normal(size=n)
        tau_samples[start:stop] = tau
        mu_samples[start:stop] = mu
        predictive_samples[start:stop] = future
    return tau_samples, mu_samples, predictive_samples


def _reml_tau2_and_mu(y: np.ndarray, variances: np.ndarray) -> tuple[float, float, float]:
    """Scalar REML comparator for the ordinary independent normal-normal model."""
    upper = max(1.0, 100.0 * (float(np.var(y)) + float(np.mean(variances)) + 1.0))

    def objective(tau2: float) -> float:
        total = variances + float(tau2)
        weights = 1.0 / total
        sw = float(np.sum(weights))
        mu = float(np.dot(weights, y) / sw)
        q = float(np.dot(weights, (y - mu) ** 2))
        value = float(np.sum(np.log(total)) + np.log(sw) + q)
        return value if isfinite(value) else 1e100

    result = minimize_scalar(objective, method="bounded", bounds=(0.0, upper),
                             options={"xatol": 1e-10, "maxiter": 250})
    candidates = [(0.0, objective(0.0)), (upper, objective(upper)),
                  (float(result.x), float(result.fun))]
    tau2, _ = min(candidates, key=lambda item: item[1])
    weights = 1.0 / (variances + tau2)
    mu = float(np.dot(weights, y) / np.sum(weights))
    se_mu = sqrt(1.0 / float(np.sum(weights)))
    return float(tau2), mu, se_mu


def _intervals(samples: np.ndarray, confidence_levels: list[int]) -> dict[str, dict[str, float]]:
    result = {}
    for level in confidence_levels:
        alpha = 1.0 - level / 100.0
        lo, hi = np.quantile(samples, [alpha / 2.0, 1.0 - alpha / 2.0])
        result[str(level)] = {"lower": float(lo), "upper": float(hi),
                              "width": float(hi - lo)}
    return result


def _safe_skewness(samples: np.ndarray) -> float | None:
    values = np.asarray(samples, dtype=float)
    if len(values) <= 2 or not np.all(np.isfinite(values)):
        return None
    if float(np.std(values)) <= 1e-14 * max(1.0, float(np.max(np.abs(values)))):
        return None
    value = float(skew(values, bias=False))
    return value if isfinite(value) else None


def _distribution_summary(samples: np.ndarray) -> dict[str, Any]:
    quantiles = np.quantile(samples, [0.025, 0.10, 0.25, 0.50, 0.75, 0.90, 0.975])
    return {
        "mean": float(np.mean(samples)),
        "standard_deviation": float(np.std(samples, ddof=1)),
        "skewness": _safe_skewness(samples),
        "quantiles": {str(q): float(value) for q, value in zip(
            [0.025, 0.10, 0.25, 0.50, 0.75, 0.90, 0.975], quantiles)},
    }


def run_edgington_predictive_distribution(
    effects: list[float] | np.ndarray,
    standard_errors: list[float] | np.ndarray,
    *,
    draws: int = 100_000,
    confidence_levels: list[int] | None = None,
    seed: int = 20261112,
    batch_size: int = 5000,
    design_assumptions: dict[str, bool] | None = None,
    synthetic_provenance: dict[str, Any] | None = None,
    include_predictive_samples: bool = False,
) -> dict[str, Any]:
    """Generate PCD-fixed and PCD-full predictive distributions.

    The input contract requires one independent effect per study and within-
    study variances treated as known. The assumption declarations are caller
    attestations; the numerical routine cannot verify study independence.
    """
    y, variances = _validate_vectors(effects, standard_errors)
    assumptions = design_assumptions or {}
    required = {
        "one_effect_per_independent_study": True,
        "within_study_variances_treated_as_known": True,
        "normal_within_study_sampling_error_assumption": True,
        "normal_random_effects_assumption": True,
    }
    if assumptions != required:
        raise ValueError("design_assumptions must explicitly declare the independent one-effect normal model")
    provenance = synthetic_provenance or {}
    if (not isinstance(provenance, dict) or provenance.get("dataset_class") != "synthetic" or
            not isinstance(provenance.get("generator"), str) or not provenance["generator"].strip() or
            isinstance(provenance.get("seed"), bool) or not isinstance(provenance.get("seed"), int) or
            not 0 <= provenance["seed"] <= 2**32 - 1 or
            not isinstance(provenance.get("scenario_id"), str) or not provenance["scenario_id"].strip()):
        raise ValueError("synthetic_provenance must identify a synthetic generator, seed and scenario_id")
    if isinstance(draws, bool) or not isinstance(draws, int) or not 1000 <= draws <= 200_000:
        raise ValueError("draws must be an integer between 1,000 and 200,000")
    if isinstance(batch_size, bool) or not isinstance(batch_size, int) or not 500 <= batch_size <= 25_000:
        raise ValueError("batch_size must be an integer between 500 and 25,000")
    levels = [90, 95, 99] if confidence_levels is None else confidence_levels
    if (not isinstance(levels, list) or not levels or
            any(isinstance(x, bool) or not isinstance(x, int) or x not in {90, 95, 99} for x in levels) or
            len(set(levels)) != len(levels)):
        raise ValueError("confidence_levels must be a unique non-empty list from [90, 95, 99]")
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= 2**32 - 1:
        raise ValueError("seed must be an integer between 0 and 2^32-1")

    rng = np.random.default_rng(seed)
    tau2_pm = _paule_mandel_tau2(y, variances)
    tau_fixed, mu_fixed, pred_fixed = _draw_pcd(
        y, variances, draws, rng, tau2_fixed=tau2_pm, batch_size=batch_size
    )
    tau_full, mu_full, pred_full = _draw_pcd(
        y, variances, draws, rng, tau2_fixed=None, batch_size=batch_size
    )
    q0 = _q_tau2(0.0, y, variances)
    predictive_output = {
        "pcd_fixed": {"intervals": _intervals(pred_fixed, levels),
                      "summary": _distribution_summary(pred_fixed)},
        "pcd_full": {"intervals": _intervals(pred_full, levels),
                     "summary": _distribution_summary(pred_full)},
    }
    if include_predictive_samples:
        predictive_output["pcd_fixed"]["samples"] = pred_fixed.tolist()
        predictive_output["pcd_full"]["samples"] = pred_full.tolist()
    return {
        "schema": SCHEMA,
        "method_version": METHOD_VERSION,
        "method": "CD-Edgington predictive confidence distribution",
        "reference_doi": REFERENCE_DOI,
        "study_count": int(len(y)),
        "design_assumptions": required,
        "synthetic_provenance": {
            "dataset_class": "synthetic",
            "generator": provenance["generator"],
            "seed": provenance["seed"],
            "scenario_id": provenance["scenario_id"],
            "attestation": "caller-declared; the numerical kernel cannot independently verify data origin",
        },
        "input_scope": "one effect estimate per independent study; standard errors treated as fixed and known",
        "configuration": {"draws": draws, "batch_size": batch_size,
                        "confidence_levels": levels, "seed": seed},
        "heterogeneity": {
            "generalized_q_at_zero": float(q0),
            "paule_mandel_tau_squared_for_pcd_fixed": float(tau2_pm),
            "pcd_fixed_tau_squared_distribution": _distribution_summary(tau_fixed),
            "pcd_full_tau_squared_distribution": _distribution_summary(tau_full),
            "pcd_full_empirical_mass_at_zero": float(np.mean(tau_full <= 1e-12)),
        },
        "confidence_distribution_for_mean": {
            "pcd_fixed": _distribution_summary(mu_fixed),
            "pcd_full": _distribution_summary(mu_full),
        },
        "predictive_distributions": predictive_output,
        "interpretation": [
            "Confidence distributions are frequentist uncertainty summaries, not Bayesian posterior distributions.",
            "PCD-fixed plugs in the Paule-Mandel tau-squared estimate; PCD-full integrates over the generalized-Q confidence distribution for tau-squared.",
            "The generalized-Q pivot is exact only when within-study variances are known; treating reported standard errors as fixed makes it approximate in ordinary applications.",
            "The normal random-effects and independent-study assumptions are substantive and cannot be verified from this vector input.",
            "The Monte Carlo quantiles have simulation error; increase draws and assess stability before interpreting narrow differences.",
            "Synthetic provenance is a caller attestation; it is not a cryptographic or forensic verification of data origin.",
        ],
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }


def _conditional_coverage(lower: float, upper: float, true_mu: float,
                          true_tau2: float) -> float:
    if true_tau2 <= 0.0:
        return float(lower <= true_mu <= upper)
    scale = sqrt(true_tau2)
    return float(ndtr((upper - true_mu) / scale) - ndtr((lower - true_mu) / scale))


def _coverage_distribution_summary(values: list[float], nominal: float) -> dict[str, Any]:
    a = np.asarray(values, dtype=float)
    sd = float(np.std(a, ddof=1)) if len(a) > 1 else 0.0
    q = np.quantile(a, [0.05, 0.25, 0.50, 0.75, 0.95])
    return {
        "outer_datasets": int(len(a)),
        "mean_conditional_coverage": float(np.mean(a)),
        "mean_monte_carlo_se": float(sd / sqrt(len(a))) if len(a) > 1 else None,
        "median_conditional_coverage": float(np.median(a)),
        "standard_deviation_across_datasets": sd,
        "skewness_across_datasets": _safe_skewness(a),
        "coverage_quantiles": {str(level): float(value) for level, value in zip(
            [0.05, 0.25, 0.50, 0.75, 0.95], q)},
        "fraction_below_nominal": float(np.mean(a < nominal - 1e-12)),
        "fraction_within_2_5_percentage_points": float(np.mean(np.abs(a - nominal) <= 0.025)),
        "fraction_above_nominal": float(np.mean(a > nominal + 1e-12)),
    }


def validate_predictive_coverage_config(config: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = {} if config is None else config
    if not isinstance(cfg, dict):
        raise ValueError("predictive_coverage_study must be an object")
    allowed = {"study_counts", "true_tau_squared_values", "true_mu", "outer_replications",
               "predictive_draws", "confidence_levels", "seed", "batch_size"}
    extra = sorted(set(cfg) - allowed)
    if extra:
        raise ValueError(f"Unsupported predictive_coverage_study fields: {', '.join(extra)}")
    studies = cfg.get("study_counts", [3, 5, 10])
    if (not isinstance(studies, list) or not studies or
            any(isinstance(x, bool) or not isinstance(x, int) or not 3 <= x <= 50 for x in studies) or
            len(set(studies)) != len(studies)):
        raise ValueError("study_counts must be unique integers between 3 and 50")
    tau_values = cfg.get("true_tau_squared_values", [0.0, 0.2, 1.0])
    if (not isinstance(tau_values, list) or not tau_values or
            any(isinstance(x, bool) or not isinstance(x, (int, float)) or not isfinite(float(x)) or not 0 <= float(x) <= 5 for x in tau_values) or
            len({float(x) for x in tau_values}) != len(tau_values)):
        raise ValueError("true_tau_squared_values must be unique finite values between 0 and 5")
    tau_values = [float(x) for x in tau_values]
    true_mu = cfg.get("true_mu", 0.0)
    if isinstance(true_mu, bool) or not isinstance(true_mu, (int, float)) or not isfinite(float(true_mu)):
        raise ValueError("true_mu must be finite")
    outer = cfg.get("outer_replications", 10)
    if isinstance(outer, bool) or not isinstance(outer, int) or not 10 <= outer <= 500:
        raise ValueError("outer_replications must be an integer between 10 and 500")
    draws = cfg.get("predictive_draws", 2000)
    if isinstance(draws, bool) or not isinstance(draws, int) or not 1000 <= draws <= 20_000:
        raise ValueError("predictive_draws must be an integer between 1,000 and 20,000")
    levels = cfg.get("confidence_levels", [90, 95])
    if (not isinstance(levels, list) or not levels or
            any(isinstance(x, bool) or not isinstance(x, int) or x not in {90, 95, 99} for x in levels) or
            len(set(levels)) != len(levels)):
        raise ValueError("confidence_levels must be a unique non-empty list from [90, 95, 99]")
    seed = cfg.get("seed", 20261113)
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= 2**32 - 1:
        raise ValueError("seed must be an integer between 0 and 2^32-1")
    batch = cfg.get("batch_size", 2000)
    if isinstance(batch, bool) or not isinstance(batch, int) or not 500 <= batch <= 5000:
        raise ValueError("batch_size must be an integer between 500 and 5,000")
    # Two predictive procedures (PCD-fixed and PCD-full) are generated per
    # outer dataset. This is an execution-budget proxy, not a FLOP estimate.
    work = 2 * len(studies) * len(tau_values) * outer * draws
    if work > 1_500_000:
        raise ValueError("predictive_coverage_study exceeds 1,500,000 predictive-draw units")
    return {"study_counts": studies, "true_tau_squared_values": tau_values,
            "true_mu": float(true_mu), "outer_replications": outer,
            "predictive_draws": draws, "confidence_levels": levels,
            "seed": seed, "batch_size": batch,
            "estimated_predictive_draw_units": work}


def _derive_scenario_seed(master_seed: int, study_count: int, tau_squared: float) -> int:
    material = f"MEDUSA-V4.33.0|{master_seed}|k={study_count}|tau2={tau_squared:.17g}".encode("utf-8")
    return int.from_bytes(sha256(material).digest()[:4], "big")


def run_predictive_coverage_pilot(config: dict[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate the distribution of conditional PI coverages over synthetic datasets."""
    cfg = validate_predictive_coverage_config(config)
    scenarios: list[dict[str, Any]] = []
    design_assumptions = {
        "one_effect_per_independent_study": True,
        "within_study_variances_treated_as_known": True,
        "normal_within_study_sampling_error_assumption": True,
        "normal_random_effects_assumption": True,
    }
    for k in cfg["study_counts"]:
        # Fixed heterogeneous SEs; only the number of studies changes.
        se = np.linspace(0.22, 0.72, k, dtype=float)
        variances = se * se
        for tau_true in cfg["true_tau_squared_values"]:
            scenario_seed = _derive_scenario_seed(cfg["seed"], k, tau_true)
            rng = np.random.default_rng(scenario_seed)
            conditional: dict[str, dict[str, list[float]]] = {
                method: {str(level): [] for level in cfg["confidence_levels"]}
                for method in ("pcd_fixed", "pcd_full", "hts_reml_t_k_minus_2")
            }
            widths: dict[str, dict[str, list[float]]] = {
                method: {str(level): [] for level in cfg["confidence_levels"]}
                for method in conditional
            }
            failures = 0
            tau_hats: list[float] = []
            for _ in range(cfg["outer_replications"]):
                y = cfg["true_mu"] + np.sqrt(tau_true + variances) * rng.normal(size=k)
                try:
                    report = run_edgington_predictive_distribution(
                        y, se, draws=cfg["predictive_draws"],
                        confidence_levels=cfg["confidence_levels"],
                        seed=int(rng.integers(0, 2**32 - 1)),
                        batch_size=min(cfg["batch_size"], cfg["predictive_draws"]),
                        design_assumptions=design_assumptions,
                        synthetic_provenance={
                            "dataset_class": "synthetic",
                            "generator": "medusa.synthetic_predictive_coverage_pilot.v1",
                            "seed": int(scenario_seed),
                            "scenario_id": f"k{k}_tau2_{tau_true:g}_rep_{len(tau_hats) + failures + 1}",
                        },
                    )
                    tau_hat, mu_hat, se_mu = _reml_tau2_and_mu(y, variances)
                    tau_hats.append(tau_hat)
                    for method in ("pcd_fixed", "pcd_full"):
                        intervals = report["predictive_distributions"][method]["intervals"]
                        for level in cfg["confidence_levels"]:
                            item = intervals[str(level)]
                            conditional[method][str(level)].append(_conditional_coverage(
                                item["lower"], item["upper"], cfg["true_mu"], tau_true
                            ))
                            widths[method][str(level)].append(float(item["width"]))
                    for level in cfg["confidence_levels"]:
                        df = k - 2
                        critical = float(t.ppf(0.5 + level / 200.0, df))
                        half_width = critical * sqrt(tau_hat + se_mu * se_mu)
                        lower, upper = mu_hat - half_width, mu_hat + half_width
                        conditional["hts_reml_t_k_minus_2"][str(level)].append(
                            _conditional_coverage(lower, upper, cfg["true_mu"], tau_true)
                        )
                        widths["hts_reml_t_k_minus_2"][str(level)].append(2.0 * half_width)
                except (ValueError, ArithmeticError, FloatingPointError, np.linalg.LinAlgError):
                    failures += 1
            summaries: dict[str, Any] = {}
            for method in conditional:
                summaries[method] = {}
                for level in cfg["confidence_levels"]:
                    vals = conditional[method][str(level)]
                    summaries[method][str(level)] = {
                        **(_coverage_distribution_summary(vals, level / 100.0) if vals else {}),
                        "mean_interval_width": float(np.mean(widths[method][str(level)])) if vals else None,
                    }
            scenarios.append({
                "scenario_seed": scenario_seed,
                "seed_derivation": "first 32 bits of SHA-256(MEDUSA-V4.33.0|master_seed|study_count|true_tau_squared)",
                "scenario": {"study_count": k, "true_mu": cfg["true_mu"],
                             "true_tau_squared": tau_true,
                             "standard_error_design": "fixed_heterogeneous",
                             "data_generating_model": "independent_normal_normal_random_effects"},
                "requested_outer_replications": cfg["outer_replications"],
                "valid_outer_replications": cfg["outer_replications"] - failures,
                "outer_failures": failures,
                "mean_reml_tau_squared": float(np.mean(tau_hats)) if tau_hats else None,
                "conditional_coverage_distribution_by_method_and_level": summaries,
                "status": "synthetic_pilot_not_nominal_coverage_validation",
            })
    return {
        "schema": "medusa.synthetic-predictive-coverage-distribution.v1",
        "method_version": METHOD_VERSION,
        "benchmark": "distribution_of_conditional_prediction_interval_coverage",
        "configuration": cfg,
        "scenarios": scenarios,
        "method_definitions": {
            "pcd_fixed": "CD-Edgington predictive distribution conditional on a Paule-Mandel plug-in estimate of tau-squared.",
            "pcd_full": "CD-Edgington predictive distribution integrating over the generalized-Q confidence distribution of tau-squared.",
            "hts_reml_t_k_minus_2": "Higgins-Thompson-Spiegelhalter prediction interval using a REML estimate of tau-squared and a Student-t critical value with k-2 degrees of freedom.",
        },
        "coverage_definition": "For each simulated meta-analysis D, C(D)=P(L(D)<=theta_new<=U(D)|D, true_mu, true_tau_squared); this conditional coverage is calculated from the known synthetic normal random-effects distribution, then its distribution is summarized over outer datasets.",
        "uncertainty_and_limitations": [
            "The conditional-coverage distribution is distinct from a single pooled empirical hit rate; mean coverage alone is not sufficient to describe its shape.",
            "Outer replication counts and predictive Monte Carlo draws are bounded pilots; no nominal-coverage guarantee is established.",
            "The PCD methods rely on independent studies, one effect per study, fixed within-study variances and normally distributed true effects.",
            "The generalized-Q confidence distribution is exact under known within-study variances; use of estimated standard errors makes it approximate.",
            "The HTS comparator is the t_(k-2) version described in the cited prediction-interval literature; other degrees-of-freedom and HKSJ variants are not included here.",
            "This engine does not model dependent effects, multiple effects per study, shared controls, moderator structure, non-normal sampling errors or selection bias.",
            "All inputs are generated internally. No observed evidence or patient data are accepted in this synthetic pilot.",
        ],
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }
