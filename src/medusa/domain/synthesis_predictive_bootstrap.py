"""Nagashima confidence-distribution parametric prediction interval.

Research-only implementation for the independent one-effect-per-study
normal-normal random-effects model.  The generalized Cochran-Q distribution
is evaluated as a weighted sum of independent chi-square(1) variables using
Imhof inversion (and a closed-form two-eigenvalue integral for K=3).
"""
from __future__ import annotations

import warnings
from math import isfinite, sqrt
from typing import Any

import numpy as np
from scipy.integrate import IntegrationWarning, quad
from scipy.interpolate import PchipInterpolator
from scipy.special import i0e
from scipy.stats import chi2, t

from medusa.domain.synthesis_predictive_edgington import (
    _distribution_summary,
    _intervals,
    _validate_vectors,
)

METHOD_VERSION = "1.1.0"
SCHEMA = "medusa.synthetic-predictive-nagashima.v1"
REFERENCE_DOI = "10.1177/0962280218773520"


def _cochran_q_fixed_weights(y: np.ndarray, variances: np.ndarray) -> float:
    weights = 1.0 / variances
    mean = float(np.dot(weights, y) / np.sum(weights))
    return float(np.dot(weights, (y - mean) ** 2))


def _q_eigenvalues(variances: np.ndarray, tau_squared: float) -> np.ndarray:
    """Eigenvalues for Q = Z' Sigma^(1/2) A Sigma^(1/2) Z."""
    fixed_weights = 1.0 / variances
    weight_sum = float(np.sum(fixed_weights))
    a_matrix = np.diag(fixed_weights) - np.outer(fixed_weights, fixed_weights) / weight_sum
    marginal_sd = np.sqrt(variances + float(tau_squared))
    quadratic = marginal_sd[:, None] * a_matrix * marginal_sd[None, :]
    eigenvalues = np.linalg.eigvalsh(quadratic)
    largest = float(np.max(eigenvalues))
    if not isfinite(largest) or largest <= 0:
        raise ArithmeticError("generalized-Q quadratic form has no positive eigenvalues")
    eigenvalues = eigenvalues[eigenvalues > largest * 1e-12]
    if len(eigenvalues) < 2 or not np.all(np.isfinite(eigenvalues)):
        raise ArithmeticError("generalized-Q eigenvalue calculation is numerically singular")
    return eigenvalues


def _generalized_chi_square_cdf(q_value: float, eigenvalues: np.ndarray) -> tuple[float, float]:
    """CDF of sum(lambda_j * chi2_1), using exact numerical inversion.

    Returns (cdf, quadrature_error_estimate). For K=3 the rank is two and a
    one-dimensional Bessel-I0 density integral is used. For equal eigenvalues,
    the distribution reduces to a scaled chi-square distribution.
    """
    q_value = float(q_value)
    lam = np.asarray(eigenvalues, dtype=float)
    if not isfinite(q_value) or q_value < 0 or lam.ndim != 1 or len(lam) < 2:
        raise ValueError("q_value and generalized-Q eigenvalues are invalid")
    if q_value == 0:
        return 0.0, 0.0
    if not np.all(np.isfinite(lam)) or np.any(lam <= 0):
        raise ValueError("generalized-Q eigenvalues must be finite and positive")
    scale = float(np.max(lam))
    if float(np.max(lam) - np.min(lam)) <= 1e-10 * scale:
        return float(chi2.cdf(q_value / float(np.mean(lam)), df=len(lam))), 0.0

    if len(lam) == 2:
        l1, l2 = float(lam[0]), float(lam[1])
        a = 0.25 * (1.0 / l1 + 1.0 / l2)
        b = 0.25 * abs(1.0 / l1 - 1.0 / l2)

        def density(x: float) -> float:
            # exp(-a*x) I0(b*x), evaluated stably using exponentially scaled I0.
            return float(np.exp(-(a - b) * x) * i0e(b * x) / (2.0 * sqrt(l1 * l2)))

        value, error = quad(density, 0.0, q_value, epsabs=1e-10,
                            epsrel=1e-9, limit=250)
        return float(np.clip(value, 0.0, 1.0)), float(error)

    def imhof_integrand(u: float) -> float:
        if u == 0.0:
            return 0.0
        z = 2.0 * lam * u
        phase = 0.5 * float(np.sum(np.arctan(z))) - q_value * u
        log_modulus = -0.25 * float(np.sum(np.log1p(z * z)))
        return float(np.sin(phase) * np.exp(log_modulus) / u)

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", IntegrationWarning)
        integral, error = quad(
            imhof_integrand, 0.0, np.inf,
            epsabs=2e-7, epsrel=2e-7, limit=1200,
        )
    if not isfinite(integral) or not isfinite(error) or error > 2e-4:
        raise ArithmeticError(f"Imhof generalized-Q integration did not converge (error={error:g})")
    cdf = float(np.clip(0.5 - integral / np.pi, 0.0, 1.0))
    return cdf, float(error)


def _confidence_distribution_tau2_draws(
    effects: np.ndarray,
    variances: np.ndarray,
    draws: int,
    rng: np.random.Generator,
    *,
    grid_size: int = 81,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Sample tau² from H(tau²)=1-F_Q(q_obs; tau²), clipped at zero.

    H is evaluated on an adaptive geometric grid, then inverted by monotone
    PCHIP interpolation. This is a numerical approximation to the exact CD;
    the report records the grid and the maximum quadrature error.
    """
    if not 25 <= grid_size <= 201:
        raise ValueError("grid_size must be between 25 and 201")
    q_obs = _cochran_q_fixed_weights(effects, variances)
    uniforms = rng.uniform(size=draws)

    def h_value(tau2: float) -> tuple[float, float]:
        eig = _q_eigenvalues(variances, tau2)
        cdf, error = _generalized_chi_square_cdf(q_obs, eig)
        return float(np.clip(1.0 - cdf, 0.0, 1.0)), error

    h_zero, err_zero = h_value(0.0)
    positive_uniforms = uniforms[uniforms > h_zero]
    tau_draws = np.zeros(draws, dtype=float)
    if len(positive_uniforms) == 0:
        return tau_draws, {
            "observed_cochran_q": q_obs,
            "cdf_at_tau_squared_zero": 1.0 - h_zero,
            "confidence_distribution_mass_at_zero": 1.0,
            "grid_points_evaluated": 1,
            "max_quadrature_error_estimate": err_zero,
            "inversion": "generalized-Q confidence distribution; clipped to tau-squared >= 0",
        }

    scale = max(float(np.max(variances)), float(np.var(effects)), 1e-6)
    upper = scale
    h_upper, err_upper = h_value(upper)
    required_max = float(np.max(positive_uniforms))
    expansions = 0
    while h_upper < required_max and expansions < 24:
        upper *= 4.0
        h_upper, err = h_value(upper)
        err_upper = max(err_upper, err)
        expansions += 1
    if h_upper < required_max:
        raise ArithmeticError("could not bracket the upper tail of the tau-squared confidence distribution")

    lower_positive = max(scale * 1e-7, 1e-12)
    grid = np.concatenate(([0.0], np.geomspace(lower_positive, upper, grid_size - 1)))
    h_values = np.empty(len(grid), dtype=float)
    h_values[0] = h_zero
    max_error = max(err_zero, err_upper)
    for index, tau2 in enumerate(grid[1:], start=1):
        h_values[index], err = h_value(float(tau2))
        max_error = max(max_error, err)

    # The theoretical CDF is monotone. Enforce monotonicity only against
    # tiny numerical integration fluctuations, then remove flat grid points.
    monotone_h = np.maximum.accumulate(h_values)
    keep = np.concatenate(([True], np.diff(monotone_h) > 1e-12))
    h_unique = monotone_h[keep]
    tau_unique = grid[keep]
    if len(h_unique) < 2 or h_unique[-1] < required_max:
        raise ArithmeticError("tau-squared confidence-distribution grid is not invertible")

    interpolator = PchipInterpolator(h_unique, tau_unique, extrapolate=False)
    tau_draws[uniforms > h_zero] = np.maximum(
        0.0, np.asarray(interpolator(positive_uniforms), dtype=float)
    )
    return tau_draws, {
        "observed_cochran_q": q_obs,
        "cdf_at_tau_squared_zero": 1.0 - h_zero,
        "confidence_distribution_mass_at_zero": float(np.mean(tau_draws == 0.0)),
        "grid_points_evaluated": int(len(grid)),
        "grid_upper_tau_squared": float(upper),
        "upper_bracket_expansions": expansions,
        "max_quadrature_error_estimate": float(max_error),
        "inversion": "generalized-Q confidence distribution; PCHIP interpolation on adaptive geometric grid; clipped at zero",
    }


def run_nagashima_prediction_interval(
    effects: list[float] | np.ndarray,
    standard_errors: list[float] | np.ndarray,
    *,
    bootstrap_draws: int = 5000,
    confidence_levels: list[int] | None = None,
    seed: int = 20261114,
    grid_size: int = 81,
    design_assumptions: dict[str, bool] | None = None,
    synthetic_provenance: dict[str, Any] | None = None,
    include_predictive_samples: bool = False,
) -> dict[str, Any]:
    """Construct the Nagashima-Noma-Furukawa predictive interval.

    Algorithm: draw tau² from the exact generalized-Q confidence distribution;
    draw Z~N(0,1) and T~t_(K-1); compute the inverse-variance weighted mean and
    Hartung variance conditional on each tau² draw; form theta_new*=mu_tilde +
    Z*sqrt(tau²) - T*SE_H. The finite grid approximation is disclosed.
    """
    y, variances = _validate_vectors(effects, standard_errors)
    assumptions = {
        "one_effect_per_independent_study": True,
        "within_study_variances_treated_as_known": True,
        "normal_within_study_sampling_error_assumption": True,
        "normal_random_effects_assumption": True,
    }
    if design_assumptions != assumptions:
        raise ValueError("design_assumptions must explicitly declare the independent normal-normal model")
    provenance = synthetic_provenance or {}
    if (not isinstance(provenance, dict) or provenance.get("dataset_class") != "synthetic" or
            not isinstance(provenance.get("generator"), str) or not provenance["generator"].strip() or
            isinstance(provenance.get("seed"), bool) or not isinstance(provenance.get("seed"), int) or
            not 0 <= provenance["seed"] <= 2**32 - 1 or
            not isinstance(provenance.get("scenario_id"), str) or not provenance["scenario_id"].strip()):
        raise ValueError("synthetic_provenance must declare synthetic generator, seed and scenario_id")
    if isinstance(bootstrap_draws, bool) or not isinstance(bootstrap_draws, int) or not 1000 <= bootstrap_draws <= 200_000:
        raise ValueError("bootstrap_draws must be an integer between 1,000 and 200,000")
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= 2**32 - 1:
        raise ValueError("seed must be an integer between 0 and 2^32-1")
    levels = [90, 95, 99] if confidence_levels is None else confidence_levels
    if (not isinstance(levels, list) or not levels or
            any(isinstance(x, bool) or not isinstance(x, int) or x not in {90, 95, 99} for x in levels) or
            len(set(levels)) != len(levels)):
        raise ValueError("confidence_levels must be a unique non-empty list from [90, 95, 99]")

    rng = np.random.default_rng(seed)
    tau2_draws, cd_diagnostics = _confidence_distribution_tau2_draws(
        y, variances, bootstrap_draws, rng, grid_size=grid_size
    )
    weights = 1.0 / (variances[None, :] + tau2_draws[:, None])
    weight_sum = np.sum(weights, axis=1)
    mu_draws = np.sum(weights * y[None, :], axis=1) / weight_sum
    residuals = y[None, :] - mu_draws[:, None]
    se_hk_squared = np.sum((weights / weight_sum[:, None]) * residuals**2, axis=1) / (len(y) - 1)
    z_draws = rng.normal(size=bootstrap_draws)
    t_draws = rng.standard_t(df=len(y) - 1, size=bootstrap_draws)
    predictive = mu_draws + z_draws * np.sqrt(tau2_draws) - t_draws * np.sqrt(np.maximum(se_hk_squared, 0.0))
    if not np.all(np.isfinite(predictive)):
        raise ArithmeticError("Nagashima predictive draws contain non-finite values")

    predictive_output = {
        "summary": _distribution_summary(predictive),
        "intervals": _intervals(predictive, levels),
    }
    if include_predictive_samples:
        predictive_output["samples"] = predictive.tolist()
    return {
        "schema": SCHEMA,
        "method_version": METHOD_VERSION,
        "method": "Nagashima-Noma-Furukawa confidence-distribution parametric prediction interval",
        "reference_doi": REFERENCE_DOI,
        "study_count": int(len(y)),
        "configuration": {"bootstrap_draws": bootstrap_draws,
                          "confidence_levels": levels, "seed": seed,
                          "generalized_q_grid_size": grid_size},
        "design_assumptions": assumptions,
        "synthetic_provenance": {
            "dataset_class": "synthetic", "generator": provenance["generator"],
            "seed": provenance["seed"], "scenario_id": provenance["scenario_id"],
            "attestation": "caller-declared; not an independent verification of data origin",
        },
        "confidence_distribution_diagnostics": cd_diagnostics,
        "tau_squared_distribution": _distribution_summary(tau2_draws),
        "hartung_standard_error_distribution": _distribution_summary(np.sqrt(np.maximum(se_hk_squared, 0.0))),
        "predictive_distribution": predictive_output,
        "algorithm": [
            "Compute fixed-weight Cochran Q using weights 1/within-study variance.",
            "Sample tau-squared from H(tau-squared)=1-F_Q(Q_observed; tau-squared), where F_Q is the generalized weighted-chi-square distribution.",
            "Clip negative confidence-distribution draws to the zero boundary.",
            "For each draw, calculate the weighted mean and Hartung standard error using weights 1/(within-study variance + tau-squared).",
            "Generate Z~Normal(0,1), T~Student-t(K-1), and theta_new*=mu_tilde + Z*sqrt(tau-squared) - T*SE_H.",
            "Use empirical predictive quantiles as equi-tailed prediction limits.",
        ],
        "numerical_approximation": "Generalized-Q CDF evaluated by Imhof inversion or the rank-two Bessel integral; tau-squared CD inverted by PCHIP interpolation over a geometric grid.",
        "uncertainty_and_limitations": [
            "The generalized-Q distribution is exact under the normal-normal model with known within-study variances; real estimated standard errors make this approximation conditional on fixed supplied values.",
            "The confidence-distribution inverse is numerically approximated on a finite grid; refine grid_size and compare results before interpreting small differences.",
            "The parametric prediction method assumes normal random effects and normal within-study sampling errors.",
            "This one-effect independent-study method does not apply to correlated effects, shared controls, multilevel models, moderators, or compound-symmetric within-study covariance.",
            "Bootstrap Monte Carlo quantiles have simulation error; more draws are required for stable tail limits.",
            "All supplied inputs must be synthetic in this prototype; provenance is a caller attestation, not forensic verification.",
        ],
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }
