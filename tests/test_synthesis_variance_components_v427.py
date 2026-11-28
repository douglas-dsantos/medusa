import pytest

from medusa.domain.synthesis_variance_components import (
    METHOD_VERSION,
    run_benchmark,
    run_reml_dense_reference_fixture,
    run_reml_estimation_reference_fixture,
    validate_config,
)


def configuration(**updates):
    value = {
        "number_of_studies": 10,
        "replications": 100,
        "effects_per_study": 2,
        "cluster_size_design": "balanced",
        "true_intercept": 0.0,
        "true_moderator_effect": 0.4,
        "true_tau_squared": 0.15,
        "true_sampling_error_correlation": 0.35,
        "sampling_distribution": "normal",
        "within_study_se_design": "balanced",
        "within_study_se": 0.45,
        "seed": 20261107,
    }
    value.update(updates)
    return value


def test_dense_reml_likelihood_matches_independent_matrix_formula():
    result = run_reml_dense_reference_fixture()
    assert result["status"] == "passed"
    assert result["maximum_absolute_loglik_difference"] <= 1e-10
    assert result["maximum_absolute_fixed_effect_difference"] <= 1e-10


def test_external_metafor_fixture_has_interior_reproducible_reml_estimates():
    first = run_reml_estimation_reference_fixture()
    second = run_reml_estimation_reference_fixture()
    assert first == second
    assert first["status"] == "passed"
    assert first["fixture_id"] == "MEDUSA-REML-CS-20261107-01"
    fit = first["compound_symmetry_profile_reml_fit"]
    assert 0.0 < fit["tau_squared"] < 2.0
    assert -0.49999 < fit["rho"] < 0.95
    assert fit["converged"] is True
    assert len(first["synthetic_observations"]) == 72


def test_benchmark_estimates_tau_and_rho_and_compares_covariance_structures():
    first = run_benchmark(configuration())
    second = run_benchmark(configuration())
    assert first == second
    assert first["method_version"] == METHOD_VERSION
    assert first["synthetic_only"] is True
    assert first["clinical_use_authorized"] is False
    assert first["production_pooling_authorized"] is False
    rows = {row["model"]: row for row in first["model_results"]}
    assert set(rows) == {
        "independence_sampling_errors",
        "compound_symmetry_estimated",
        "oracle_true_rho",
    }
    assert rows["compound_symmetry_estimated"]["parameters"]["rho"]["valid_replications"] == 100
    assert rows["compound_symmetry_estimated"]["parameters"]["tau_squared"]["valid_replications"] == 100
    comparison = first["covariance_structure_comparison"]
    assert comparison["valid_model_comparisons"] == 100
    assert 0.0 <= comparison["compound_symmetry_selected_by_AICc_rate"] <= 1.0



@pytest.mark.parametrize("bad", [
    {"number_of_studies": 9},
    {"replications": 99},
    {"effects_per_study": 1},
    {"true_sampling_error_correlation": 0.96},
    {"true_sampling_error_correlation": -1.0},
    {"sampling_distribution": ["normal"]},
    {"within_study_se_design": "automatic"},
    {"within_study_se_design": "heterogeneous", "max_within_study_se": 0.1},
    {"unknown_field": "clinical"},
    {"seed": True},
])
def test_invalid_configuration_is_rejected(bad):
    with pytest.raises(ValueError):
        validate_config({**configuration(), **bad})


def test_work_limit_prevents_unbounded_api_simulation():
    with pytest.raises(ValueError, match="bounded API execution"):
        validate_config(configuration(number_of_studies=80, replications=100, effects_per_study=6))
