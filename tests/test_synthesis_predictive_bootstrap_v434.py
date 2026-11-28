import json

import numpy as np
import pytest
from scipy.stats import chi2

from medusa.domain.synthesis_predictive_bootstrap import (
    _confidence_distribution_tau2_draws,
    _generalized_chi_square_cdf,
    _q_eigenvalues,
    run_nagashima_prediction_interval,
)
from medusa.domain.synthesis_predictive_validation import (
    _conditional_coverage,
    _draw_random_effects,
    _classical_prediction_intervals,
    run_predictive_validation_campaign,
    validate_predictive_campaign_config,
)

ASSUMPTIONS = {
    "one_effect_per_independent_study": True,
    "within_study_variances_treated_as_known": True,
    "normal_within_study_sampling_error_assumption": True,
    "normal_random_effects_assumption": True,
}
PROVENANCE = {
    "dataset_class": "synthetic",
    "generator": "medusa.v434.test_fixture.v1",
    "seed": 43401,
    "scenario_id": "independent-four-study-fixture",
}


def test_generalized_q_cdf_reduces_to_scaled_chisquare_for_equal_eigenvalues():
    eigenvalues = np.full(4, 0.7)
    for q in (0.5, 2.0, 5.0, 10.0):
        observed, error = _generalized_chi_square_cdf(q, eigenvalues)
        expected = chi2.cdf(q / 0.7, df=4)
        assert observed == pytest.approx(expected, abs=1e-12)
        assert error == 0.0



def test_imhoff_generalized_q_cdf_is_within_seeded_monte_carlo_error():
    # Independent Monte Carlo cross-check for a three-eigenvalue quadratic form.
    eigenvalues = np.array([0.4, 0.9, 1.7], dtype=float)
    q_value = 2.5
    observed, integration_error = _generalized_chi_square_cdf(q_value, eigenvalues)
    draws = np.random.default_rng(43406).chisquare(1, size=(200_000, 3)) @ eigenvalues
    empirical = float(np.mean(draws <= q_value))
    mcse = (empirical * (1.0 - empirical) / len(draws)) ** 0.5
    assert abs(observed - empirical) <= 5.0 * mcse
    assert integration_error < 2e-4

def test_equal_rank_two_eigenvalues_reduce_to_scaled_chisquare():
    eigenvalues = _q_eigenvalues(np.array([0.25, 0.25, 0.25]), 0.4)
    assert eigenvalues == pytest.approx(np.array([2.6, 2.6]), rel=1e-10, abs=1e-10)
    observed, _ = _generalized_chi_square_cdf(1.3, eigenvalues)
    expected = chi2.cdf(1.3 / 2.6, df=2)
    assert observed == pytest.approx(expected, abs=1e-9)


def test_rank_two_bessel_generalized_q_cdf_matches_seeded_monte_carlo():
    eigenvalues = np.array([0.7, 2.6], dtype=float)
    q_value = 3.0
    observed, integration_error = _generalized_chi_square_cdf(q_value, eigenvalues)
    draws = np.random.default_rng(43407).chisquare(1, size=(200_000, 2)) @ eigenvalues
    empirical = float(np.mean(draws <= q_value))
    mcse = (empirical * (1.0 - empirical) / len(draws)) ** 0.5
    assert abs(observed - empirical) <= 5.0 * mcse
    assert integration_error < 1e-8


def test_tau_confidence_distribution_draws_are_reproducible_and_nonnegative():
    y = np.array([-0.2, 0.4, 0.1, 0.8, -0.1])
    variances = np.full(5, 0.2**2)
    a, diag_a = _confidence_distribution_tau2_draws(y, variances, 4000, np.random.default_rng(43402), grid_size=81)
    b, diag_b = _confidence_distribution_tau2_draws(y, variances, 4000, np.random.default_rng(43402), grid_size=81)
    assert np.array_equal(a, b)
    assert np.all(a >= 0)
    assert 0 <= diag_a["confidence_distribution_mass_at_zero"] <= 1
    assert diag_a == diag_b
    assert diag_a["grid_points_evaluated"] >= 25


def test_nagashima_interval_is_reproducible_and_scoped_to_synthetic_inputs():
    args = dict(
        effects=[-0.2, 0.1, 0.3, 0.05],
        standard_errors=[0.1, 0.2, 0.15, 0.25],
        bootstrap_draws=1000,
        confidence_levels=[90, 95],
        seed=43403,
        grid_size=25,
        design_assumptions=ASSUMPTIONS,
        synthetic_provenance=PROVENANCE,
    )
    first = run_nagashima_prediction_interval(**args)
    second = run_nagashima_prediction_interval(**args)
    assert first == second
    assert first["synthetic_only"] is True
    assert first["clinical_use_authorized"] is False
    assert first["production_pooling_authorized"] is False
    pi = first["predictive_distribution"]["intervals"]["95"]
    assert pi["lower"] <= pi["upper"]
    assert first["confidence_distribution_diagnostics"]["max_quadrature_error_estimate"] < 2e-4


def test_nagashima_rejects_missing_design_assumptions_or_synthetic_provenance():
    with pytest.raises(ValueError):
        run_nagashima_prediction_interval(
            [0.1, 0.2, 0.3], [0.1, 0.2, 0.3], bootstrap_draws=1000,
            design_assumptions={"one_effect_per_independent_study": True},
            synthetic_provenance=PROVENANCE,
        )
    with pytest.raises(ValueError):
        run_nagashima_prediction_interval(
            [0.1, 0.2, 0.3], [0.1, 0.2, 0.3], bootstrap_draws=1000,
            design_assumptions=ASSUMPTIONS,
        )



def test_hts_and_partlett_riley_comparators_use_documented_estimators_and_k_minus_2_df():
    y = np.array([-0.3, 0.1, 0.45, 0.2, 0.7], dtype=float)
    variances = np.array([0.05, 0.09, 0.12, 0.2, 0.3], dtype=float)
    result = _classical_prediction_intervals(y, variances, [95])
    hts = result["hts_dl_t_k_minus_2:95"]
    hk = result["partlett_riley_reml_hk_t_k_minus_2:95"]
    assert hts["degrees_of_freedom"] == 3
    assert hk["degrees_of_freedom"] == 3
    assert hts["tau_squared_dl"] >= 0.0
    assert hk["tau_squared_reml"] >= 0.0
    assert hts["lower"] < hts["upper"]
    assert hk["lower"] < hk["upper"]

def test_nonnormal_conditional_coverage_uses_true_data_generating_cdf():
    # Uniform standardized to variance one has support +/- sqrt(3).
    assert _conditional_coverage(-10, 10, 0.0, 1.0, "uniform") == pytest.approx(1.0)
    assert _conditional_coverage(3, 4, 0.0, 1.0, "uniform") == pytest.approx(0.0)
    for distribution in ("normal", "skew_normal", "uniform", "bimodal"):
        value = _conditional_coverage(-1.0, 1.0, 0.0, 1.0, distribution)
        assert 0.0 <= value <= 1.0


def test_nonnormal_generators_are_centered_and_standardized_in_population():
    rng = np.random.default_rng(43404)
    for distribution in ("normal", "skew_normal", "uniform", "bimodal"):
        values = _draw_random_effects(distribution, 100_000, rng)
        assert abs(float(np.mean(values))) < 0.025
        assert float(np.var(values)) == pytest.approx(1.0, abs=0.04)


def test_campaign_checkpoint_resumes_without_replaying_completed_replicates(tmp_path):
    config = {
        "study_counts": [3],
        "true_tau_squared_values": [0.2],
        "random_effect_distributions": ["skew_normal"],
        "outer_replications": 10,
        "replications_per_batch": 5,
        "pcd_predictive_draws": 1000,
        "nagashima_bootstrap_draws": 1000,
        "nagashima_grid_size": 25,
        "confidence_levels": [95],
        "seed": 43405,
    }
    checkpoint = tmp_path / "resume.json"
    first = run_predictive_validation_campaign(config, checkpoint, max_batches=1)
    assert first["scenario_states"]["k3_tau2_0.2_skew_normal"]["completed_replications"] == 5
    second = run_predictive_validation_campaign(config, checkpoint, max_batches=1)
    state = second["scenario_states"]["k3_tau2_0.2_skew_normal"]
    assert state["completed_replications"] == 10
    assert state["valid_replications"] + state["failures"] == 10
    assert second["summary"]["total_completed_replications"] == 10
    # A mismatched config must never silently resume an incompatible campaign.
    altered = {**config, "seed": 43406}
    with pytest.raises(ValueError):
        run_predictive_validation_campaign(altered, checkpoint, max_batches=1)


def test_campaign_config_supports_high_replication_but_bounds_each_batch():
    config = validate_predictive_campaign_config({
        "study_counts": [3], "true_tau_squared_values": [0.2],
        "random_effect_distributions": ["normal"],
        "outer_replications": 10_000, "replications_per_batch": 25,
    })
    assert config["outer_replications"] == 10_000
    assert config["replications_per_batch"] == 25
    assert config["estimated_predictive_draw_units_per_batch"] > 0
    with pytest.raises(ValueError):
        validate_predictive_campaign_config({"random_effect_distributions": ["poisson"]})
    with pytest.raises(ValueError):
        validate_predictive_campaign_config({"replications_per_batch": 0})
    with pytest.raises(ValueError):
        validate_predictive_campaign_config({
            "study_counts": [3, 5, 10],
            "true_tau_squared_values": [0.0, 0.2, 1.0],
            "random_effect_distributions": ["normal", "skew_normal", "uniform", "bimodal"],
            "replications_per_batch": 250,
            "pcd_predictive_draws": 20_000,
            "nagashima_bootstrap_draws": 100_000,
        })
