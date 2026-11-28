import pytest

from medusa.domain.synthesis_interval_coverage import (
    METHOD_VERSION,
    SCHEMA,
    run_interval_coverage_benchmark,
    validate_config,
)
from medusa.domain.synthesis_profile_likelihood import validate_config as validate_profile_config


def test_coverage_benchmark_reports_three_methods_mcse_and_oracle_rho_scope():
    report = run_interval_coverage_benchmark({
        "study_counts": [3],
        "true_tau_squared_values": [0.0, 0.2],
        "replications": 10,
        "bootstrap_replicates": 10,
        "confidence_levels": [90, 95],
        "seed": 43101,
    })
    assert report["schema"] == SCHEMA
    assert report["method_version"] == METHOD_VERSION
    assert report["synthetic_only"] is True
    assert report["clinical_use_authorized"] is False
    assert report["production_pooling_authorized"] is False
    assert len(report["scenarios"]) == 2
    zero, positive = report["scenarios"]
    assert zero["scenario"]["rho_handling"] == "oracle_fixed_known"
    assert zero["outer_fit_failures"] == 0
    methods = zero["coverage_by_method_and_confidence_level"]
    for method in (
        "restricted_lr_chi_square_oracle_rho",
        "restricted_lr_half_chi_square_mixture_oracle_rho",
        "plugin_percentile_bootstrap",
        "candidate_specific_bootstrap_lr_test_inversion",
    ):
        assert set(methods[method]) == {"90", "95"}
        for item in methods[method].values():
            if item["coverage_probability"] is not None:
                assert 0.0 <= item["coverage_probability"] <= 1.0
                assert item["coverage_monte_carlo_se"] >= 0.0
    positive_methods = positive["coverage_by_method_and_confidence_level"]
    assert positive_methods["restricted_lr_half_chi_square_mixture_oracle_rho"]["90"]["coverage_probability"] is None
    assert report["uncertainty_and_limitations"]


def test_coverage_config_bounds_compute_and_rejects_invalid_inputs():
    normalized = validate_config({"study_counts": [3, 5], "replications": 10, "bootstrap_replicates": 10})
    assert normalized["study_counts"] == [3, 5]
    assert normalized["replications"] == 10
    for bad in (
        {"study_counts": [2]},
        {"study_counts": [3, 3]},
        {"true_tau_squared_values": [-0.1]},
        {"replications": 9},
        {"bootstrap_replicates": 9},
        {"confidence_levels": [80]},
        {"true_rho": 0.99},
        {"unexpected": True},
        {"study_counts": [3, 5, 8, 10, 20, 40], "true_tau_squared_values": [0, 0.2, 0.4, 0.6, 0.8], "replications": 200, "bootstrap_replicates": 200},
    ):
        with pytest.raises(ValueError):
            validate_config(bad)


def test_profile_configuration_accepts_optional_coverage_study_only():
    cfg = validate_profile_config({"coverage_study": {
        "study_counts": [3], "true_tau_squared_values": [0.0],
        "replications": 10, "bootstrap_replicates": 10,
    }})
    assert cfg["coverage_study"]["study_counts"] == [3]
    with pytest.raises(ValueError):
        validate_profile_config({"coverage_study": {"patient_data": []}})


def test_fast_oracle_rho_fit_matches_existing_scalar_reml_reference():
    import numpy as np
    from medusa.domain.synthesis_interval_coverage import _design, _fit_known_rho, _simulate
    from medusa.domain.synthesis_variance_components import _fit_reml

    se_blocks, moderators = _design(5, 3)
    y_blocks = _simulate(se_blocks, moderators, 0.2, 0.35, [0.0, 0.4], np.random.default_rng(777))
    fast = _fit_known_rho(y_blocks, se_blocks, moderators, 0.35)
    reference = _fit_reml(y_blocks, se_blocks, moderators, structure="compound_symmetry",
                          estimate_rho=False, fixed_rho=0.35)
    assert fast["converged"] is True
    assert reference["converged"] is True
    assert fast["tau_squared_estimate"] == pytest.approx(reference["tau_squared_estimate"], abs=1e-6)
    assert fast["reml_log_likelihood"] == pytest.approx(reference["reml_log_likelihood"], abs=1e-9)
