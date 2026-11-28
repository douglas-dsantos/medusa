from __future__ import annotations

import math

import numpy as np
import pytest

from medusa.domain import synthesis_predictive_design_v437 as v437
from medusa.domain import synthesis_predictive_validation_v436 as v436
from medusa.domain import synthesis_predictive_seqheavy_v442 as v442


def _checkpoint(outer: int = 20, failures: int = 0):
    cfg = v437.validate_design_campaign_config({
        "study_counts": [3],
        "sample_size_designs": ["balanced_50"],
        "true_tau_squared_values": [0.2],
        "random_effect_distributions": ["student_t3"],
        "outer_replications": outer,
        "replications_per_batch": 10,
        "pcd_predictive_draws": 1000,
        "classical_predictive_draws": 1000,
        "nagashima_bootstrap_draws": 1000,
        "score_target_draws": 64,
        "rank_pit_ensemble_size": 10,
        "confidence_levels": [95],
        "seed": 20261112,
    })
    scenario = v437._scenario_definitions(cfg)[0]
    state = v437._new_state(scenario)
    state["completed_replications"] = outer
    state["valid_replications"] = outer - failures
    state["failures"] = failures
    state["status"] = "complete" if failures == 0 else "complete_with_failures"
    for mi, method in enumerate(v436.METHODS):
        state["crps_scores"][method] = [1.0 + mi * 0.01 + 0.001 * i for i in range(outer - failures)]
        state["crps_target_mcse"][method] = [0.01] * (outer - failures)
        state["interval_widths"][method]["95"] = [2.0 + mi * 0.01 + 0.001 * i for i in range(outer - failures)]
        state["conditional_coverages"][method]["95"] = [0.95] * (outer - failures)
    state["sample_size_totals"] = [[100] for _ in range(outer - failures)]
    state["observed_se_means"] = [0.5] * (outer - failures)
    state["theoretical_se_means"] = [0.49] * (outer - failures)
    state["se_estimation_ratio_means"] = [1.02] * (outer - failures)
    return {
        "schema": "medusa.v438.design-variable-predictive-campaign.v1",
        "application_version": "4.42.0",
        "configuration": cfg,
        "scenario_states": {scenario["scenario_id"]: state},
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }


def test_p_catoni_influence_is_odd_and_matches_p2_catoni_definition():
    x = np.array([-100.0, -2.0, -0.1, 0.0, 0.1, 2.0, 100.0])
    phi = v442._catoni_phi(x, 2.0)
    assert np.allclose(phi, -v442._catoni_phi(-x, 2.0))
    assert phi[3] == 0.0
    assert np.all(np.diff(phi) > 0.0)


def test_finite_variance_catoni_sequence_contains_zero_for_synthetic_normal_stream():
    x = np.random.default_rng(10).normal(size=150)
    result = v442.catoni_mean_confidence_sequence(
        x, alpha=0.05, moment_order=2, moment_upper_bound=1.1,
        bound_source="normal generator variance known analytically before simulation",
        predeclared=True, evaluation_times=[20, 50, 100, 150], reference_mean=0.0,
    )
    assert result["time_uniform_confidence_level"] == 0.95
    assert all(p["contains_reference_mean_for_validation_only"] for p in result["points"])
    assert result["guarantee_scope"].startswith("time-uniform nonasymptotic")


def test_p_catoni_handles_infinite_variance_with_known_finite_p_moment():
    p = 1.3
    bound = 1.05 * v442._student_t_abs_moment(1.6, p)
    x = np.random.default_rng(11).standard_t(1.6, size=160)
    result = v442.catoni_mean_confidence_sequence(
        x, alpha=0.05, moment_order=p, moment_upper_bound=bound,
        bound_source="Student-t(1.6) analytic absolute p-th moment times predeclared safety factor",
        predeclared=True, evaluation_times=[30, 80, 160], reference_mean=0.0,
    )
    assert math.isfinite(bound) and bound > 0
    assert all(math.isfinite(row["lower"]) and math.isfinite(row["upper"]) for row in result["points"])
    assert all(row["contains_reference_mean_for_validation_only"] for row in result["points"])
    assert result["method"] == "p-Catoni-style confidence sequence"


def test_catoni_requires_predeclared_known_moment_bound_and_valid_order():
    x = [0.1, -0.2, 0.3]
    with pytest.raises(ValueError, match="predeclared"):
        v442.catoni_mean_confidence_sequence(
            x, moment_upper_bound=1.0, bound_source="known analytic bound", predeclared=False
        )
    with pytest.raises(ValueError, match="moment_upper_bound"):
        v442.catoni_mean_confidence_sequence(
            x, moment_upper_bound=0.0, bound_source="known analytic bound", predeclared=True
        )
    with pytest.raises(ValueError, match="moment_order"):
        v442.catoni_mean_confidence_sequence(
            x, moment_order=1.0, moment_upper_bound=1.0,
            bound_source="known analytic bound", predeclared=True,
        )


def test_catoni_rejects_unordered_or_duplicate_monitoring_times():
    with pytest.raises(ValueError, match="evaluation_times"):
        v442.catoni_mean_confidence_sequence(
            [1.0, 2.0, 3.0], moment_upper_bound=2.0,
            bound_source="known analytic bound", predeclared=True,
            evaluation_times=[2, 1],
        )


def test_null_stress_benchmark_is_reproducible_and_includes_finite_and_infinite_variance():
    a = v442.run_null_false_superiority_stress(
        streams_per_scenario=20, max_time=20, evaluation_times=[20], seed=99
    )
    b = v442.run_null_false_superiority_stress(
        streams_per_scenario=20, max_time=20, evaluation_times=[20], seed=99
    )
    assert a == b
    assert a["total_streams"] == 80
    assert {x["scenario"] for x in a["scenarios"]} == {
        "normal_variance_1", "student_t3_unit_variance", "contaminated_normal", "student_t1_6_p1_3"
    }
    assert all(0 <= x["empirical_false_signal_rate_on_monitored_grid"] <= 1 for x in a["scenarios"])


def test_sequential_checkpoint_comparison_requires_predeclared_bound():
    checkpoint = _checkpoint()
    config = {
        "baseline_method": "pcd_full", "candidate_methods": ["nagashima_parametric_bootstrap"],
        "metrics": ["crps"], "moment_order": 2,
        "moment_upper_bound": 1.0,
        "bound_source": "example bound supplied before inspecting campaign", "predeclared": False,
    }
    with pytest.raises(ValueError, match="predeclared"):
        v442.sequential_compare_checkpoint_heavy_tail(checkpoint, config)


def test_sequential_checkpoint_comparison_produces_time_uniform_paired_sequence():
    checkpoint = _checkpoint()
    config = {
        "baseline_method": "pcd_full", "candidate_methods": ["nagashima_parametric_bootstrap", "pcd_fixed"],
        "metrics": ["crps"], "moment_order": 2,
        "moment_upper_bound": 1.0,
        "bound_source": "synthetic paired-loss generator analytic variance envelope fixed in protocol",
        "predeclared": True, "evaluation_times": [5, 10, 20],
    }
    result = v442.sequential_compare_checkpoint_heavy_tail(checkpoint, config)
    assert result["application_version"] == "4.42.0"
    assert result["comparison_count"] == 2
    assert all(row["time_uniform_guarantee_under_assumptions"] for row in result["comparisons"])
    assert all(row["candidate_improvement_over_baseline"]["orientation"].startswith("baseline_loss") for row in result["comparisons"])


def test_sequential_checkpoint_comparison_blocks_incomplete_or_failed_campaign():
    checkpoint = _checkpoint(failures=1)
    config = {
        "baseline_method": "pcd_full", "candidate_methods": ["nagashima_parametric_bootstrap"],
        "metrics": ["crps"], "moment_order": 2,
        "moment_upper_bound": 1.0,
        "bound_source": "synthetic paired-loss generator analytic variance envelope fixed in protocol",
        "predeclared": True,
    }
    with pytest.raises(ValueError, match="incomplete or has fit failures"):
        v442.sequential_compare_checkpoint_heavy_tail(checkpoint, config)


def test_catoni_phi_is_stable_for_large_finite_arguments():
    values = v442._catoni_phi(np.array([-1e150, -1e10, 1e10, 1e150]), 1.5)
    assert np.all(np.isfinite(values))
    assert np.all(np.diff(values) > 0)


def test_p_catoni_requires_order_strictly_below_two_for_infinite_variance_branch():
    with pytest.raises(ValueError, match=r"in \(1, 2\]"):
        v442.catoni_mean_confidence_sequence(
            [1.0, -1.0], moment_order=2.1, moment_upper_bound=1.0,
            bound_source="known analytic bound", predeclared=True,
        )
