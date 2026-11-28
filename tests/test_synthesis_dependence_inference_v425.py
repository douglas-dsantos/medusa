import numpy as np
import pytest

from medusa.domain.synthesis_dependence_inference import (
    _cluster_robust_variances,
    _working_gls_transform,
    run_cr0_reference_crosscheck,
    run_dependence_inference_benchmark,
    validate_dependence_inference_config,
)


def config(**updates):
    value = {
        "number_of_studies": 12,
        "replications": 250,
        "effects_per_study": 3,
        "cluster_size_design": "balanced",
        "true_mean": 0.4,
        "true_tau_squared": 0.25,
        "within_study_se_design": "heterogeneous",
        "min_within_study_se": 0.2,
        "max_within_study_se": 0.9,
        "true_within_cluster_correlation": 0.6,
        "working_within_cluster_correlation": 0.1,
        "working_tau_squared": 0.25,
        "study_effect_distribution": "normal",
        "sampling_distribution": "normal",
        "seed": 20261107,
    }
    value.update(updates)
    return value


def results_by_method(result):
    return {item["estimator"]: item for item in result["estimator_results"]}


def test_dependence_inference_is_reproducible_and_synthetic_only():
    first = run_dependence_inference_benchmark(config())
    second = run_dependence_inference_benchmark(config())
    assert first == second
    assert first["synthetic_only"] is True
    assert first["clinical_use_authorized"] is False
    assert first["production_pooling_authorized"] is False
    assert first["execution"]["independent_unit"] == "study_cluster"


def test_cr2_satterthwaite_matches_single_observation_cluster_known_answer():
    z = np.asarray([1.0, 2.0, 3.0, 4.0])
    x = np.ones(4)
    clusters = [np.asarray([i]) for i in range(4)]
    robust = _cluster_robust_variances(z, x, clusters)
    expected = float(np.var(z, ddof=1) / len(z))
    assert robust["CR2"][0] == pytest.approx(expected, abs=1e-12)
    assert robust["CR2"][1] == pytest.approx(3.0, abs=1e-12)
    assert robust["CR0"][0] < robust["CR2"][0]


def test_cr2_unequal_weight_multirecord_fixture_is_stable():
    y_blocks = [
        np.asarray([0.2, 0.7]), np.asarray([1.1, 0.6]),
        np.asarray([0.8, 1.3]), np.asarray([0.4, 0.9]),
        np.asarray([1.4, 1.0]), np.asarray([0.5, 1.2]),
    ]
    se_blocks = [
        np.asarray([0.5, 0.8]), np.asarray([0.6, 0.7]),
        np.asarray([0.4, 0.9]), np.asarray([0.55, 0.65]),
        np.asarray([0.75, 0.45]), np.asarray([0.7, 0.5]),
    ]
    z, x, clusters, beta, _ = _working_gls_transform(y_blocks, se_blocks, 0.0, 0.0)
    result = _cluster_robust_variances(z, x, clusters)
    assert beta == pytest.approx(0.8121959028442417, abs=1e-12)
    assert result["CR2"][0] == pytest.approx(0.012139818860157739, abs=1e-12)
    assert result["CR2"][1] == pytest.approx(4.8872994667867875, abs=1e-10)


def test_covariance_misspecification_is_explicitly_reported():
    result = run_dependence_inference_benchmark(config(
        true_within_cluster_correlation=0.7,
        working_within_cluster_correlation=0.0,
        true_tau_squared=0.4,
        working_tau_squared=0.1,
    ))
    dgp = result["data_generating_process"]
    assert dgp["working_covariance_matches_true_covariance"] is False
    assert dgp["true_within_cluster_sampling_correlation"] == 0.7
    assert dgp["working_within_cluster_correlation"] == 0.0
    assert dgp["true_covariance_positive_definite"] is True
    assert dgp["working_covariance_positive_definite"] is True


def test_correctly_specified_working_covariance_is_recorded():
    result = run_dependence_inference_benchmark(config(
        true_within_cluster_correlation=0.4,
        working_within_cluster_correlation=0.4,
        true_tau_squared=0.2,
        working_tau_squared=0.2,
    ))
    assert result["data_generating_process"]["working_covariance_matches_true_covariance"] is True


def test_unbalanced_clusters_and_student_t_errors_are_supported():
    result = run_dependence_inference_benchmark(config(
        cluster_size_design="unbalanced",
        study_effect_distribution="student_t",
        study_effect_t_df=4,
        sampling_distribution="student_t",
        sampling_t_df=5,
    ))
    assert result["data_generating_process"]["cluster_size_design"] == "unbalanced"
    assert result["data_generating_process"]["study_effect_distribution"] == "student_t"
    assert result["data_generating_process"]["sampling_distribution"] == "student_t"
    assert all(item["valid_replications"] == 250 for item in result["estimator_results"])


def test_all_inference_estimators_return_operating_characteristics():
    result = run_dependence_inference_benchmark(config(replications=100))
    methods = results_by_method(result)
    assert set(methods) == {"working_model", "CR0", "CR1_G", "CR2_Satterthwaite"}
    for item in methods.values():
        assert item["valid_replication_rate"] == 1.0
        assert 0 <= item["nominal_95_coverage"] <= 1
        assert item["mean_interval_width"] >= 0
    assert methods["CR2_Satterthwaite"]["mean_satterthwaite_df"] > 0


def test_cr0_matches_statsmodels_independent_reference_when_available():
    result = run_cr0_reference_crosscheck()
    assert result["status"] in {"passed", "partial"}
    if result["reference_version"] != "not-installed":
        assert result["status"] == "passed"
        assert result["absolute_variance_difference"] <= 1e-10
        assert result["reference_coefficient"] == pytest.approx(result["medusa_coefficient"], abs=1e-10)


@pytest.mark.parametrize("bad", [
    {"number_of_studies": 5},
    {"number_of_studies": True},
    {"replications": 99},
    {"replications": 100.5},
    {"effects_per_study": 1},
    {"effects_per_study": 7},
    {"cluster_size_design": []},
    {"cluster_size_design": "unknown"},
    {"true_within_cluster_correlation": 0.96},
    {"working_within_cluster_correlation": -0.1},
    {"study_effect_distribution": "cauchy"},
    {"sampling_distribution": []},
    {"working_tau_squared": -0.1},
    {"within_study_se_design": "unknown"},
    {"unknown_parameter": 4},
])
def test_invalid_configs_are_rejected(bad):
    with pytest.raises(ValueError):
        validate_dependence_inference_config(config(**bad))


def test_simulation_budget_is_bounded():
    with pytest.raises(ValueError, match="must not exceed"):
        validate_dependence_inference_config(config(number_of_studies=60, replications=1500, effects_per_study=3))
