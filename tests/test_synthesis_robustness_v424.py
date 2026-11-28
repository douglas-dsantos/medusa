import pytest

from medusa.domain.synthesis_robustness import (
    run_gls_reference_crosscheck,
    run_robustness_benchmark,
    validate_robustness_config,
)


def config(**updates):
    value = {
        "number_of_studies": 8,
        "replications": 300,
        "true_mean": 0.5,
        "true_tau_squared": 0.25,
        "within_study_se_design": "heterogeneous",
        "min_within_study_se": 0.25,
        "max_within_study_se": 0.9,
        "effect_distribution": "normal",
        "sampling_distribution": "normal",
        "within_study_dependence": "independent",
        "seed": 20261107,
    }
    value.update(updates)
    return value


def by_estimator(result):
    return {item["estimator"]: item for item in result["estimator_results"]}


def test_robustness_benchmark_is_reproducible_and_synthetic_only():
    first = run_robustness_benchmark(config())
    second = run_robustness_benchmark(config())
    assert first == second
    assert first["synthetic_only"] is True
    assert first["clinical_use_authorized"] is False
    assert first["production_pooling_authorized"] is False
    assert first["execution"]["seed"] == 20261107


def test_independent_gaussian_scenario_gls_and_naive_match():
    result = run_robustness_benchmark(config(within_study_se_design="balanced", within_study_se=0.5))
    methods = by_estimator(result)
    assert set(methods) == {"naive_independence", "gls_known_covariance"}
    assert methods["naive_independence"]["bias"] == methods["gls_known_covariance"]["bias"]
    assert methods["naive_independence"]["nominal_95_coverage"] == methods["gls_known_covariance"]["nominal_95_coverage"]
    assert result["data_generating_process"]["covariance_positive_definite"] is True


def test_shared_control_scenario_records_two_contrasts_and_known_dependence():
    result = run_robustness_benchmark(config(
        within_study_dependence="shared_control_two_arm",
        shared_control_correlation=0.65,
    ))
    dgp = result["data_generating_process"]
    assert dgp["contrasts_per_study"] == 2
    assert dgp["total_contrasts"] == 16
    assert dgp["shared_control_correlation_assumption"] == 0.65
    assert dgp["sampling_error_covariance"] == "known_block_diagonal_shared_control_structure"
    assert "not inferred" in " ".join(result["interpretation_limits"])
    assert all(item["valid_replications"] == 300 for item in result["estimator_results"])


def test_non_normal_marginals_are_supported_and_recorded():
    result = run_robustness_benchmark(config(
        effect_distribution="skew_normal",
        sampling_distribution="student_t",
        sampling_t_df=4,
        skew_normal_shape=8,
    ))
    dgp = result["data_generating_process"]
    assert dgp["effect_distribution"] == "skew_normal"
    assert dgp["sampling_distribution"] == "student_t"
    assert dgp["sampling_t_df"] == 4


def test_contaminated_normal_scenario_preserves_explicit_assumptions():
    result = run_robustness_benchmark(config(
        effect_distribution="contaminated_normal",
        sampling_distribution="contaminated_normal",
        contamination_probability=0.05,
        within_study_dependence="shared_control_two_arm",
        shared_control_correlation=0.4,
    ))
    dgp = result["data_generating_process"]
    assert dgp["contamination_probability"] == 0.05
    assert dgp["covariance_positive_definite"] is True


def test_gls_independent_reference_crosscheck_matches_statsmodels_when_available():
    result = run_gls_reference_crosscheck()
    assert result["status"] in {"passed", "partial"}
    if result["reference_version"] != "not-installed":
        assert result["status"] == "passed"
        assert result["absolute_estimate_difference"] <= 1e-10
        assert result["absolute_standard_error_difference"] <= 1e-10


@pytest.mark.parametrize("bad", [
    {"number_of_studies": 2},
    {"replications": 99},
    {"effect_distribution": "lognormal"},
    {"effect_distribution": []},
    {"sampling_distribution": "cauchy"},
    {"sampling_distribution": []},
    {"within_study_dependence": "clustered_unknown"},
    {"within_study_dependence": []},
    {"within_study_se_design": []},
    {"shared_control_correlation": 0.4},
    {"within_study_dependence": "shared_control_two_arm", "shared_control_correlation": 0.96},
    {"effect_t_df": 2.5},
    {"sampling_t_df": 101},
    {"contamination_probability": 0.2},
    {"unknown_parameter": 1},
])
def test_invalid_robustness_configs_are_rejected(bad):
    with pytest.raises(ValueError):
        validate_robustness_config(config(**bad))


def test_shared_control_requires_explicit_valid_correlation():
    with pytest.raises(ValueError, match="shared_control_correlation"):
        validate_robustness_config(config(within_study_dependence="shared_control_two_arm", shared_control_correlation=-0.1))


def test_simulation_budget_is_bounded():
    with pytest.raises(ValueError, match="must not exceed 100000"):
        validate_robustness_config(config(number_of_studies=30, replications=2000))
