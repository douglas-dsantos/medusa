import pytest

from medusa.domain.synthesis_simulation import (
    METHOD_RANDOM_DL, METHOD_RANDOM_PM, METHOD_RANDOM_REML,
    run_monte_carlo_benchmark, run_reference_cross_validation, validate_simulation_config,
)


def config(**updates):
    value = {
        "number_of_studies": 8,
        "replications": 300,
        "true_mean": 0.5,
        "true_tau_squared": 0.25,
        "within_study_se_design": "balanced",
        "within_study_se": 0.5,
        "seed": 12345,
    }
    value.update(updates)
    return value


def test_monte_carlo_is_reproducible_for_same_seed_and_configuration():
    first = run_monte_carlo_benchmark(config())
    second = run_monte_carlo_benchmark(config())
    assert first == second
    assert first["synthetic_only"] is True
    assert first["clinical_use_authorized"] is False
    assert first["execution"]["seed"] == 12345


def test_monte_carlo_reports_tau_bias_rmse_and_hk_coverage_for_all_estimators():
    output = run_monte_carlo_benchmark(config(replications=500))
    by_method = {entry["method"]: entry for entry in output["method_results"]}
    assert set(by_method) == {METHOD_RANDOM_DL, METHOD_RANDOM_REML, METHOD_RANDOM_PM}
    for method in by_method.values():
        assert method["valid_replications"] == 500
        assert method["convergence_failures"] == 0
        assert method["tau_squared"]["root_mean_squared_error"] >= 0
        assert 0 <= method["inference"]["hartung_knapp"]["coverage_probability"] <= 1
        assert 0 <= method["inference"]["modified_hartung_knapp"]["coverage_probability"] <= 1
        assert method["inference"]["hartung_knapp"]["coverage_monte_carlo_se"] > 0


def test_heterogeneous_standard_error_design_is_recorded():
    output = run_monte_carlo_benchmark(config(
        within_study_se_design="heterogeneous", min_within_study_se=0.2,
        max_within_study_se=1.1,
    ))
    dgp = output["data_generating_process"]
    assert dgp["within_study_se_design"] == "heterogeneous"
    assert dgp["min_within_study_se"] == 0.2
    assert dgp["max_within_study_se"] == 1.1


def test_zero_true_heterogeneity_is_supported_and_reported():
    output = run_monte_carlo_benchmark(config(true_tau_squared=0.0, replications=200))
    for method in output["method_results"]:
        assert method["tau_squared"]["true_value"] == 0.0
        assert method["tau_squared"]["mean_estimate"] >= 0.0


@pytest.mark.parametrize("bad", [
    {"number_of_studies": 2},
    {"number_of_studies": True},
    {"replications": 99},
    {"replications": 5001},
    {"seed": -1},
    {"true_tau_squared": -0.1},
    {"within_study_se_design": "skewed"},
    {"within_study_se_design": []},
    {"unexpected_option": 1},
])
def test_invalid_simulation_configuration_is_rejected(bad):
    with pytest.raises(ValueError):
        validate_simulation_config(config(**bad))


def test_simulation_budget_is_bounded():
    with pytest.raises(ValueError, match="must not exceed 100000"):
        validate_simulation_config(config(number_of_studies=30, replications=5000))


def test_independent_cross_implementation_fixture_passes():
    output = run_reference_cross_validation()
    assert output["fixture_id"] == "medusa-crosscheck-normal-normal-001"
    assert output["total_checks"] == 3
    if output["statsmodels_version"] == "not-installed":
        assert output["status"] == "partial"
        assert output["passed_checks"] == 1
        assert any(item["method"] == METHOD_RANDOM_REML and item["passed"] for item in output["checks"])
    else:
        assert output["passed_checks"] == output["total_checks"]
        assert output["status"] == "passed"
        assert all(item["passed"] for item in output["checks"])
