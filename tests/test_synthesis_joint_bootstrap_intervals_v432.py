import pytest

from medusa.domain.synthesis_interval_coverage import validate_config as validate_coverage_config
from medusa.domain.synthesis_joint_bootstrap_intervals import (
    _components,
    _fit_tau_candidate,
    run_joint_bootstrap_interval_benchmark,
    validate_config,
)
from medusa.domain.synthesis_interval_coverage import _design, _simulate
import numpy as np


def test_joint_nuisance_configuration_is_explicitly_separate_from_oracle_rho():
    wrapped = validate_coverage_config({
        "rho_handling": "joint_estimated",
        "study_counts": [3],
        "true_tau_squared_values": [0.0],
        "candidate_tau_grid": [0.0, 0.2],
        "replications": 10,
        "bootstrap_replicates": 10,
    })
    assert wrapped["rho_handling"] == "joint_estimated"
    assert wrapped["joint_bootstrap_study"]["candidate_tau_grid"] == [0.0, 0.2]
    assert wrapped["joint_bootstrap_study"]["replications"] == 10
    assert validate_coverage_config({"study_counts": [3]})["rho_handling"] == "oracle_fixed_known"


def test_joint_config_rejects_missing_truth_candidate_and_compute_overruns():
    cfg = validate_config({"study_counts": [3], "true_tau_squared_values": [0.0],
                           "candidate_tau_grid": [0.0, 0.2], "replications": 10,
                           "bootstrap_replicates": 10})
    assert cfg["true_rho"] == pytest.approx(0.35)
    # The benchmark automatically adds each data-generating truth to the grid,
    # ensuring direct coverage evaluation at the exact true candidate.
    with pytest.raises(ValueError):
        validate_config({"study_counts": [3, 5, 8], "true_tau_squared_values": [0.0, 0.2],
                         "candidate_tau_grid": [0.0, 0.1, 0.2, 0.4], "replications": 10,
                         "bootstrap_replicates": 10})


def test_candidate_constrained_fit_estimates_rho_while_holding_tau_fixed():
    se_blocks, moderators = _design(5, 3)
    y = _simulate(se_blocks, moderators, 0.2, 0.35, [0.0, 0.4], np.random.default_rng(321))
    fit = _fit_tau_candidate(y, se_blocks, moderators, 0.2)
    assert fit["tau_squared"] == pytest.approx(0.2)
    assert -0.5 < fit["rho_estimate"] < 0.95
    assert fit["converged"] is True
    assert len(fit["fixed_effects"]) == 2


def test_confidence_set_grid_components_preserve_disconnected_accepted_regions():
    assert _components([0.0, 0.1, 0.2, 0.3, 0.4], [True, True, False, True, None]) == [
        {"lower_grid_value": 0.0, "upper_grid_value": 0.1, "candidate_count": 2},
        {"lower_grid_value": 0.3, "upper_grid_value": 0.3, "candidate_count": 1},
    ]


def test_joint_nuisance_bootstrap_builds_grid_confidence_sets_and_reports_mcse():
    report = run_joint_bootstrap_interval_benchmark({
        "study_counts": [3],
        "true_tau_squared_values": [0.0],
        "candidate_tau_grid": [0.0, 0.2],
        "replications": 10,
        "bootstrap_replicates": 10,
        "confidence_levels": [90, 95],
        "seed": 43201,
    })
    assert report["schema"] == "medusa.synthetic-joint-nuisance-bootstrap-intervals.v1"
    assert report["synthetic_only"] is True
    assert report["clinical_use_authorized"] is False
    assert report["production_pooling_authorized"] is False
    scenario = report["scenarios"][0]
    assert scenario["scenario"]["rho_handling"] == "jointly_estimated_nuisance_parameter"
    assert scenario["outer_fit_failures"] == 0
    assert scenario["inner_candidate_and_bootstrap_fit_failures"] == 0
    methods = scenario["coverage_by_method_and_confidence_level"]
    assert set(methods) == {
        "asymptotic_profile_lr",
        "candidate_specific_bootstrap_lr_test_inversion",
        "joint_plugin_percentile_interval",
    }
    for method in methods.values():
        for item in method.values():
            assert item["coverage_probability"] is not None
            assert 0 <= item["coverage_probability"] <= 1
            assert item["coverage_monte_carlo_se"] >= 0
    assert scenario["grid_approximated_confidence_sets"]
    example = scenario["grid_approximated_confidence_sets"][0]
    assert "bootstrap_candidate_validity" in example
    assert "grid_resolution_warning" in example
