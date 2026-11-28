from __future__ import annotations

import numpy as np
import pytest

from medusa.domain import synthesis_predictive_seqheavy_v443 as v443
from medusa.domain import synthesis_predictive_seqheavy_v442 as v442
from medusa.domain import synthesis_predictive_design_v437 as v437
from medusa.domain import synthesis_predictive_validation_v436 as v436


def _checkpoint(outer: int = 20):
    cfg = v437.validate_design_campaign_config({
        "study_counts": [3], "sample_size_designs": ["balanced_50"],
        "true_tau_squared_values": [0.2], "random_effect_distributions": ["normal"],
        "outer_replications": outer, "replications_per_batch": 10,
        "pcd_predictive_draws": 1000, "classical_predictive_draws": 1000,
        "nagashima_bootstrap_draws": 1000, "score_target_draws": 64,
        "rank_pit_ensemble_size": 10, "confidence_levels": [95], "seed": 20261113,
    })
    scenario = v437._scenario_definitions(cfg)[0]
    state = v437._new_state(scenario)
    state["completed_replications"] = outer
    state["valid_replications"] = outer
    state["failures"] = 0
    state["status"] = "complete"
    for mi, method in enumerate(v436.METHODS):
        state["crps_scores"][method] = [1.0 + mi * 0.02 + 0.005 * np.sin(i) for i in range(outer)]
        state["crps_target_mcse"][method] = [0.01] * outer
        state["interval_widths"][method]["95"] = [2.0 + mi * 0.02 + 0.005 * np.cos(i) for i in range(outer)]
        state["conditional_coverages"][method]["95"] = [0.95] * outer
    state["sample_size_totals"] = [[100] for _ in range(outer)]
    state["observed_se_means"] = [0.5] * outer
    state["theoretical_se_means"] = [0.49] * outer
    state["se_estimation_ratio_means"] = [1.02] * outer
    return {
        "schema": "medusa.v438.design-variable-predictive-campaign.v1",
        "application_version": "4.43.0", "configuration": cfg,
        "scenario_states": {scenario["scenario_id"]: state},
        "synthetic_only": True, "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }


def _config_for(checkpoint, *, sensitivity=True):
    scenario_id = next(iter(checkpoint["scenario_states"]))
    endpoint = v443.endpoint_id(scenario_id, "crps", None, "nagashima_parametric_bootstrap")
    primary = {
        "moment_order": 2.0, "moment_upper_bounds": [0.1 + 0.001 * i for i in range(20)],
        "bound_source": "Analytic synthetic score-difference variance envelope fixed in protocol",
        "predeclared": True,
    }
    specs = {endpoint: {"primary": primary}}
    if sensitivity:
        specs[endpoint]["sensitivity"] = [{
            "label": "1.5x_predeclared_envelope", "moment_order": 2.0,
            "moment_upper_bounds": [0.15 + 0.0015 * i for i in range(20)],
            "bound_source": "Analytic score-difference envelope multiplied by 1.5 before outcomes",
            "predeclared": True,
        }]
    return {
        "baseline_method": "pcd_full", "candidate_methods": ["nagashima_parametric_bootstrap"],
        "metrics": ["crps"], "alpha": 0.05, "predeclared": True,
        "evaluation_times": [5, 10, 20], "superiority_margin": 0.0,
        "moment_specs": specs,
    }


def test_varying_predictable_conditional_moment_bounds_support_non_iid_normal_stream():
    n = 120
    scales = np.linspace(0.5, 1.5, n)
    x = np.random.default_rng(2026).normal(0.0, scales)
    bounds = 1.05 * scales**2
    result = v443.catoni_mean_confidence_sequence_predictable_bounds(
        x, alpha=0.05, moment_order=2,
        moment_upper_bounds=bounds,
        bound_source="Normal independent non-identical variances known from the design before observations",
        predeclared=True, evaluation_times=[20, 60, 120], reference_mean=0.0,
    )
    assert result["moment_upper_bounds_summary"]["constant_over_time"] is False
    assert result["points"][-1]["contains_reference_mean_for_validation_only"] is True
    assert result["assumptions"][0].startswith("the target mean is constant")


def test_p_catoni_time_varying_bounds_support_infinite_variance_t_stream():
    n = 100
    p = 1.3
    scales = np.linspace(0.7, 1.3, n)
    moment = v442._student_t_abs_moment(1.6, p)
    x = np.random.default_rng(2027).standard_t(1.6, n) * scales
    result = v443.catoni_mean_confidence_sequence_predictable_bounds(
        x, alpha=0.05, moment_order=p,
        moment_upper_bounds=1.05 * moment * scales**p,
        bound_source="Analytic Student-t(1.6) absolute p=1.3 moment and predeclared scale path",
        predeclared=True, evaluation_times=[25, 50, 100], reference_mean=0.0,
    )
    assert result["method"] == "p-Catoni"
    assert result["points"][-1]["contains_reference_mean_for_validation_only"] is True


def test_predictable_moment_bound_path_rejects_wrong_shape_and_nonpositive_values():
    with pytest.raises(ValueError, match="length-n"):
        v443.catoni_mean_confidence_sequence_predictable_bounds(
            [1.0, -1.0, 0.5], moment_upper_bounds=[1.0, 2.0],
            bound_source="predeclared analytic bound from design", predeclared=True,
        )
    with pytest.raises(ValueError, match="positive"):
        v443.catoni_mean_confidence_sequence_predictable_bounds(
            [1.0, -1.0, 0.5], moment_upper_bounds=[1.0, 0.0, 2.0],
            bound_source="predeclared analytic bound from design", predeclared=True,
        )


def test_endpoint_specific_bound_sensitivity_is_multiplicity_adjusted_and_not_selected():
    checkpoint = _checkpoint()
    config = _config_for(checkpoint)
    result = v443.sequential_compare_checkpoint_endpoint_bounds_v443(checkpoint, config)
    assert result["application_version"] == "4.43.0"
    assert result["comparison_count"] == 1
    assert result["bound_assumption_count"] == 2
    row = result["comparisons"][0]
    assert row["sensitivity_status"] in {
        "same_direction_across_all_declared_bound_assumptions",
        "conclusion_sensitive_to_declared_bound_assumption",
    }
    assert len(row["bound_assumption_variants"]) == 2
    assert all(x["alpha_after_bonferroni"] == pytest.approx(0.025) for x in row["bound_assumption_variants"])


def test_endpoint_specific_bounds_require_exact_endpoint_coverage():
    checkpoint = _checkpoint()
    config = _config_for(checkpoint)
    config["moment_specs"] = {}
    with pytest.raises(ValueError, match="endpoint keys mismatch"):
        v443.sequential_compare_checkpoint_endpoint_bounds_v443(checkpoint, config)


def test_all_sensitivity_bounds_must_be_predeclared_with_provenance():
    checkpoint = _checkpoint()
    config = _config_for(checkpoint)
    endpoint = next(iter(config["moment_specs"]))
    config["moment_specs"][endpoint]["sensitivity"][0]["predeclared"] = False
    with pytest.raises(ValueError, match="predeclared=True"):
        v443.sequential_compare_checkpoint_endpoint_bounds_v443(checkpoint, config)


def test_non_iid_null_stress_is_deterministic_and_covers_four_families():
    a = v443.run_non_iid_moment_bound_stress_v443(
        streams_per_scenario=20, max_time=20, evaluation_times=[10, 20], seed=88
    )
    b = v443.run_non_iid_moment_bound_stress_v443(
        streams_per_scenario=20, max_time=20, evaluation_times=[10, 20], seed=88
    )
    assert a == b
    assert a["total_streams"] == 80
    assert {x["scenario"] for x in a["scenarios"]} == {
        "normal_heteroscedastic", "student_t3_heteroscedastic",
        "centered_exponential_heteroscedastic", "student_t1_6_heteroscedastic_p13",
    }


def test_endpoint_key_is_stable_and_explicit_for_crps_and_width():
    assert v443.endpoint_id("scenario-a", "crps", None, "method") == "scenario-a::crps::na::method"
    assert v443.endpoint_id("scenario-a", "interval_width", 95, "method") == "scenario-a::interval_width::95::method"


def test_p_catoni_lambda_schedule_matches_published_reference_cap_at_one():
    lambdas = v443._p_catoni_reference_lambda_schedule(8, 0.05, 1.3, 0.001)
    assert np.all(lambdas > 0)
    assert np.all(lambdas <= 1.0)
    assert lambdas[0] == pytest.approx(1.0)


def test_p_catoni_reference_influence_matches_published_wide_phi_equation():
    z = np.array([-4.0, -0.2, 0.0, 0.2, 4.0])
    p = 1.4
    expected = np.where(z >= 0, np.log(1 + z + np.abs(z) ** p / p), -np.log(1 - z + np.abs(z) ** p / p))
    actual = v442._catoni_phi(z, p)
    assert np.allclose(actual, expected, rtol=1e-13, atol=1e-13)
