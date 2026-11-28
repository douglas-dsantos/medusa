import numpy as np
import pytest

from medusa.domain.synthesis_multilevel_inference import (
    MULTILEVEL_METHOD_VERSION,
    run_multilevel_cr2_matrix_reference,
    run_multilevel_inference_benchmark,
    validate_multilevel_config,
)


def config(**updates):
    value = {
        "number_of_studies": 12,
        "replications": 120,
        "effects_per_study": 3,
        "cluster_size_design": "unbalanced",
        "true_intercept": 0.0,
        "true_moderator_effect": 0.45,
        "true_tau_squared": 0.25,
        "working_tau_squared": 0.15,
        "true_within_cluster_correlation": 0.55,
        "working_within_cluster_correlation": 0.20,
        "study_effect_distribution": "normal",
        "sampling_distribution": "normal",
        "within_study_se_design": "heterogeneous",
        "min_within_study_se": 0.2,
        "max_within_study_se": 0.8,
        "seed": 20261107,
    }
    value.update(updates)
    return value


def test_multilevel_benchmark_is_reproducible_and_synthetic_only():
    first = run_multilevel_inference_benchmark(config())
    second = run_multilevel_inference_benchmark(config())
    assert first == second
    assert first["method_version"] == MULTILEVEL_METHOD_VERSION
    assert first["synthetic_only"] is True
    assert first["clinical_use_authorized"] is False
    assert first["production_pooling_authorized"] is False
    assert first["data_generating_process"]["independent_unit"] == "study_cluster"


def test_multilevel_benchmark_reports_all_methods_and_both_coefficients():
    result = run_multilevel_inference_benchmark(config(replications=100))
    rows = result["estimator_results"]
    methods = {row["estimator"] for row in rows}
    coefficients = {row["coefficient"] for row in rows}
    assert methods == {"working_model", "CR0", "CR1_G", "CR2_Satterthwaite", "CR3"}
    assert coefficients == {"intercept", "moderator"}
    assert len(rows) == 10
    assert all(row["valid_replications"] == 100 for row in rows)
    cr2 = [row for row in rows if row["estimator"] == "CR2_Satterthwaite"]
    assert all(row["mean_satterthwaite_df"] > 0 for row in cr2)
    assert cr2[0]["mean_satterthwaite_df"] != pytest.approx(cr2[1]["mean_satterthwaite_df"])


def test_multilevel_known_answer_cr2_matrix_fixture():
    result = run_multilevel_cr2_matrix_reference()
    assert result["status"] == "passed"
    assert result["fixture_clusters"] == 6
    assert result["production_coefficients"] == pytest.approx(
        [0.9908816896228978, 0.24506389659116024], abs=1e-12
    )
    assert result["production_CR2_covariance"][0][0] == pytest.approx(0.017257062267609286, abs=1e-12)
    assert result["production_satterthwaite_df"] == pytest.approx(
        [3.592016288530506, 2.217842797749706], abs=1e-10
    )
    assert result["maximum_absolute_covariance_difference"] <= 1e-10
    assert result["maximum_absolute_df_difference"] <= 1e-10
    assert result["clubSandwich_external_validation"]["status"] == "not_executed"


def test_working_covariance_misspecification_is_recorded():
    result = run_multilevel_inference_benchmark(config(
        true_tau_squared=0.4,
        working_tau_squared=0.05,
        true_within_cluster_correlation=0.7,
        working_within_cluster_correlation=0.0,
    ))
    dgp = result["data_generating_process"]
    assert dgp["working_covariance_matches_true_covariance"] is False
    assert dgp["random_intercept_variance"] == 0.4
    assert dgp["working_random_intercept_variance"] == 0.05
    assert dgp["true_sampling_error_correlation"] == 0.7
    assert dgp["working_sampling_error_correlation"] == 0.0
    assert dgp["minimum_true_covariance_eigenvalue"] > 0
    assert dgp["minimum_working_covariance_eigenvalue"] > 0


def test_multilevel_student_t_and_balanced_design_are_supported():
    result = run_multilevel_inference_benchmark(config(
        cluster_size_design="balanced",
        within_study_se_design="balanced",
        within_study_se=0.5,
        study_effect_distribution="student_t",
        study_effect_t_df=4,
        sampling_distribution="student_t",
        sampling_t_df=5,
        replications=100,
    ))
    dgp = result["data_generating_process"]
    assert dgp["study_random_intercept_distribution"] == "student_t"
    assert dgp["sampling_error_distribution"] == "student_t"
    assert set(dgp["observed_cluster_size_counts"]) == {"3"}
    assert all(row["valid_replications"] == 100 for row in result["estimator_results"])


@pytest.mark.parametrize("bad", [
    {"number_of_studies": 7},
    {"number_of_studies": True},
    {"replications": 99},
    {"effects_per_study": 1},
    {"true_within_cluster_correlation": 1.0},
    {"working_tau_squared": -1},
    {"within_study_se_design": "automatic"},
    {"sampling_distribution": ["normal"]},
    {"unknown_patient_field": "x"},
    {"seed": True},
])
def test_invalid_configurations_are_rejected(bad):
    with pytest.raises(ValueError):
        validate_multilevel_config(bad)
