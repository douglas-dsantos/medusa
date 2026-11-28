import numpy as np
import pytest
from scipy.special import ndtr
from scipy.stats import irwinhall

from medusa.domain.synthesis_predictive_edgington import (
    _edgington_cdf,
    _q_tau2,
    _tau2_draw_chunk,
    _derive_scenario_seed,
    run_edgington_predictive_distribution,
    run_predictive_coverage_pilot,
    validate_predictive_coverage_config,
)

ASSUMPTIONS = {
    "one_effect_per_independent_study": True,
    "within_study_variances_treated_as_known": True,
    "normal_within_study_sampling_error_assumption": True,
    "normal_random_effects_assumption": True,
}


def test_exact_edgington_combination_matches_irwin_hall_cdf_for_k_below_12():
    rng = np.random.default_rng(33201)
    for k in (3, 4, 7, 11):
        y = rng.normal(size=k)
        variances = rng.uniform(0.05, 0.6, size=k)
        tau = np.full(9, 0.3)
        mu = np.linspace(-2, 2, 9)
        observed = _edgington_cdf(mu, tau, y, variances)
        scale = np.sqrt(tau[:, None] + variances[None, :])
        total = np.sum(ndtr((mu[:, None] - y[None, :]) / scale), axis=1)
        expected = irwinhall(k).cdf(total)
        assert observed == pytest.approx(expected, abs=2e-11)


def test_large_k_clt_branch_is_bounded_and_monotone():
    k = 12
    y = np.linspace(-1.5, 1.5, k)
    variances = np.full(k, 0.25)
    mu = np.linspace(-3, 3, 101)
    values = _edgington_cdf(mu, np.full(len(mu), 0.4), y, variances)
    assert np.all(np.isfinite(values))
    assert np.all((values >= 0) & (values <= 1))
    assert np.all(np.diff(values) >= -1e-12)


def test_generalized_q_decreases_and_tau_draws_respect_nonnegative_boundary():
    y = np.array([-0.7, 0.1, 0.4, 0.9, -0.1])
    variances = np.array([0.04, 0.09, 0.16, 0.25, 0.36])
    grid = np.array([0.0, 0.1, 0.3, 0.8, 2.0])
    q_values = np.array([_q_tau2(x, y, variances) for x in grid])
    assert np.all(np.diff(q_values) <= 1e-10)
    w = np.random.default_rng(33202).chisquare(4, 1000)
    draws = _tau2_draw_chunk(w, y, variances)
    assert np.all(np.isfinite(draws))
    assert np.all(draws >= 0)
    assert np.any(draws == 0)
    assert np.any(draws > 0)
    positive = draws > 0
    reconstructed = np.array([_q_tau2(x, y, variances) for x in draws[positive]])
    assert reconstructed == pytest.approx(w[positive], abs=1e-9)


def test_predictive_distribution_is_reproducible_and_declares_research_scope():
    args = dict(
        effects=[-0.2, 0.1, 0.3, 0.05],
        standard_errors=[0.1, 0.2, 0.15, 0.25],
        draws=1000,
        confidence_levels=[90, 95],
        seed=33203,
        batch_size=500,
        design_assumptions=ASSUMPTIONS,
        synthetic_provenance={"dataset_class": "synthetic", "generator": "medusa.synthetic_test_fixture.v1", "seed": 33203, "scenario_id": "four-study-fixture"},
    )
    first = run_edgington_predictive_distribution(**args)
    second = run_edgington_predictive_distribution(**args)
    assert first == second
    assert first["synthetic_only"] is True
    assert first["clinical_use_authorized"] is False
    assert first["production_pooling_authorized"] is False
    assert first["predictive_distributions"]["pcd_full"]["intervals"]["95"]["lower"] <= first["predictive_distributions"]["pcd_full"]["intervals"]["95"]["upper"]
    assert first["heterogeneity"]["pcd_full_empirical_mass_at_zero"] >= 0


def test_predictive_distribution_rejects_non_independent_or_incomplete_assumptions():
    with pytest.raises(ValueError):
        run_edgington_predictive_distribution(
            [0.1, 0.2, 0.3], [0.1, 0.2, 0.3], draws=1000, batch_size=500,
            design_assumptions={"one_effect_per_independent_study": True},
            synthetic_provenance={"dataset_class": "synthetic", "generator": "fixture", "seed": 1, "scenario_id": "invalid"},
        )
    with pytest.raises(ValueError):
        run_edgington_predictive_distribution(
            [0.1, 0.2], [0.1, 0.2], draws=1000, batch_size=500,
            design_assumptions=ASSUMPTIONS,
            synthetic_provenance={"dataset_class": "synthetic", "generator": "fixture", "seed": 1, "scenario_id": "invalid"},
        )
    with pytest.raises(ValueError):
        run_edgington_predictive_distribution(
            [0.1, 0.2, 0.3], [0.1, 0.0, 0.3], draws=1000, batch_size=500,
            design_assumptions=ASSUMPTIONS,
            synthetic_provenance={"dataset_class": "synthetic", "generator": "fixture", "seed": 1, "scenario_id": "invalid"},
        )
    with pytest.raises(ValueError):
        run_edgington_predictive_distribution(
            [0.1, 0.2, 0.3], [0.1, 0.2, 0.3], draws=1000, batch_size=500,
            design_assumptions=ASSUMPTIONS,
        )
    with pytest.raises(ValueError):
        run_edgington_predictive_distribution(
            [0.1, 0.2, 0.3], [0.1, 0.2, 0.3], draws=1000, batch_size=500,
            design_assumptions=ASSUMPTIONS,
            synthetic_provenance={"dataset_class": "observed", "generator": "fixture", "seed": 1, "scenario_id": "invalid"},
        )


def test_coverage_distribution_pilot_reports_shape_not_only_mean_coverage():
    report = run_predictive_coverage_pilot({
        "study_counts": [3],
        "true_tau_squared_values": [0.0, 0.2],
        "outer_replications": 10,
        "predictive_draws": 1000,
        "confidence_levels": [90],
        "seed": 33204,
        "batch_size": 500,
    })
    assert report["synthetic_only"] is True
    assert len(report["scenarios"]) == 2
    for scenario in report["scenarios"]:
        assert scenario["valid_outer_replications"] == 10
        assert isinstance(scenario["scenario_seed"], int)
        methods = scenario["conditional_coverage_distribution_by_method_and_level"]
        assert set(methods) == {"pcd_fixed", "pcd_full", "hts_reml_t_k_minus_2"}
        for method_report in methods.values():
            values = method_report["90"]
            assert 0 <= values["mean_conditional_coverage"] <= 1
            assert 0 <= values["median_conditional_coverage"] <= 1
            assert len(values["coverage_quantiles"]) == 5
            assert values["mean_interval_width"] >= 0


def test_coverage_config_bounds_compute_and_reject_unknown_fields():
    config = validate_predictive_coverage_config({"study_counts": [3], "true_tau_squared_values": [0.0]})
    assert config["estimated_predictive_draw_units"] == 2 * 1 * 1 * 10 * 2000
    with pytest.raises(ValueError):
        validate_predictive_coverage_config({"study_counts": [2]})
    with pytest.raises(ValueError):
        validate_predictive_coverage_config({"unsupported": True})
    with pytest.raises(ValueError):
        validate_predictive_coverage_config({"study_counts": [3, 5, 10], "true_tau_squared_values": [0, 0.2, 1], "outer_replications": 500, "predictive_draws": 20000})


def test_scenario_seeds_are_order_invariant_and_stably_derived():
    a = _derive_scenario_seed(20261113, 3, 0.2)
    b = _derive_scenario_seed(20261113, 5, 0.2)
    assert a == _derive_scenario_seed(20261113, 3, 0.2)
    assert a != b
    assert a == _derive_scenario_seed(20261113, 3, float("0.2"))
