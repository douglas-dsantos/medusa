import pytest

from medusa.domain.synthesis_profile_likelihood import (
    FIXTURE_ID,
    METHOD_VERSION,
    run_profile_likelihood_fixture,
    validate_config,
)


def test_profile_likelihood_fixture_has_bounded_intervals_and_identifiability_diagnostics():
    report = run_profile_likelihood_fixture({"profile_grid_points": 21, "joint_grid_points": 9})
    assert report["fixture_id"] == FIXTURE_ID
    assert report["method_version"] == METHOD_VERSION
    assert report["synthetic_only"] is True
    assert report["clinical_use_authorized"] is False
    assert report["production_pooling_authorized"] is False
    estimates = report["estimates"]
    intervals = report["confidence_intervals"]
    for parameter in ("tau_squared", "rho"):
        ci = intervals[parameter]
        assert ci["lower"] <= ci["estimate"] <= ci["upper"]
        assert ci["width"] > 0
        assert ci["lower_truncated_at_admissible_boundary"] is False
    assert estimates["profile_vs_original_optimizer_loglik_gap"] < 1e-6
    assert len(report["profile_diagnostics"]["tau_squared"]["curve"]) >= 21
    assert len(report["profile_diagnostics"]["rho"]["curve"]) >= 21
    assert report["profile_diagnostics"]["joint_surface_screen"]["status"] == "screening_grid_only"
    assert report["external_validation"]["status"] == "not_executed"
    assert report["parametric_bootstrap"]["replications_requested"] == 20
    assert report["parametric_bootstrap"]["tau_squared"]["valid_replicates"] >= 16
    assert report["boundary_stress"]["data_generating_truth"]["tau_squared"] == 0.0
    assert report["boundary_stress"]["valid_fits"] >= 16
    lr = report["likelihood_ratio_null_calibration"]
    assert lr["status"] == "disabled_by_configuration"
    assert lr["synthetic_only"] is True
    assert report["parametric_bootstrap"]["status"] if "status" in report["parametric_bootstrap"] else True
    assert report["covariance_structure_scope"]["alternative_structure_added"] is False


def test_profile_configuration_defaults_and_rejects_unknown_or_invalid_fields():
    assert validate_config({}) == {
        "fixture_id": FIXTURE_ID,
        "confidence_level": 95,
        "profile_grid_points": 31,
        "joint_grid_points": 11,
        "bootstrap_replicates": 20,
        "bootstrap_seed": 20261108,
        "boundary_stress_replicates": 20,
        "lr_bootstrap_replicates": 0,
        "lr_bootstrap_seed": 20261110,
        "coverage_study": None,
    }
    assert validate_config({"lr_bootstrap_replicates": 20})["lr_bootstrap_replicates"] == 20
    assert validate_config({"lr_bootstrap_replicates": 200})["lr_bootstrap_replicates"] == 200
    for bad in (
        {"confidence_level": 80},
        {"profile_grid_points": 20},
        {"joint_grid_points": 8},
        {"bootstrap_replicates": 19},
        {"bootstrap_seed": -1},
        {"boundary_stress_replicates": 19},
        {"lr_bootstrap_replicates": 19},
        {"lr_bootstrap_seed": -1},
        {"fixture_id": "untrusted-user-data"},
        {"patient_records": []},
    ):
        with pytest.raises(ValueError):
            validate_config(bad)


def test_profile_likelihood_intervals_use_chi_square_one_df_and_boundary_warning():
    report = run_profile_likelihood_fixture({"profile_grid_points": 21, "joint_grid_points": 9})
    ci = report["confidence_intervals"]
    assert ci["likelihood_ratio_critical_value_chi_square_1df"] == pytest.approx(3.841458820694124)
    assert "boundary" in ci["calibration_warning"].lower()
    assert "bootstrap" in ci["calibration_warning"].lower()


def test_profile_shape_flags_flat_and_disconnected_likelihood_support():
    import numpy as np
    from medusa.domain.synthesis_profile_likelihood import _profile_shape

    x = np.linspace(0.0, 1.0, 9)
    flat = _profile_shape(x, np.full(9, -0.01), 3.841458820694124)
    assert flat["flat_profile_flag"] is True
    assert flat["within_likelihood_ratio_support_fraction"] == 1.0

    separated_peaks = np.asarray([0.0, -1.0, -3.0, -5.0, -6.0, -5.0, -3.0, -1.0, 0.0])
    disconnected = _profile_shape(x, separated_peaks, 3.841458820694124)
    assert disconnected["confidence_set_component_count"] == 2
    assert disconnected["local_peak_count"] >= 2
    assert disconnected["disconnected_confidence_set_flag"] is True
    assert disconnected["multiple_local_peaks_flag"] is True
