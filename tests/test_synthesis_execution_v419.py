import pytest
from medusa.domain.synthesis_execution import execute_descriptive


def fixture():
    results = [
        {"result_id":"R1","effect":{"estimate":1.0}},
        {"result_id":"R2","effect":{"estimate":2.0}},
        {"result_id":"R3","effect":{"estimate":3.0}},
    ]
    group = {"group_id":"G001","result_ids":["R1","R2","R3"],"dimensions":{"effect_measure":"mean_difference","unit":"mg/L"}}
    return {"preflight_status":"preflight_clear_for_protocol_review","input_package":{"results":results,"groups":[group]},"warnings":[]}


def plan():
    return {"plan_status":"finalized","synthesis_approach":"descriptive","planned_effect_measures":["mean_difference"]}


def test_known_answer_descriptive_statistics():
    out = execute_descriptive(fixture(), plan())
    group = out["groups"][0]
    assert group["n_result_records"] == 3
    assert group["estimate_min"] == 1.0
    assert group["estimate_max"] == 3.0
    assert group["estimate_mean"] == 2.0
    assert group["estimate_median"] == 2.0
    assert group["estimate_sample_sd"] == 1.0
    assert out["pooled_estimate"] is None
    assert out["meta_analysis_performed"] is False


def test_missing_estimates_are_reported_not_imputed():
    data = fixture(); data["input_package"]["results"][1]["effect"]["estimate"] = None
    group = execute_descriptive(data, plan())["groups"][0]
    assert group["n_result_records"] == 2
    assert group["n_missing_estimates"] == 1
    assert group["missing_estimate_result_ids"] == ["R2"]


def test_possible_shared_cohort_blocks_aggregation():
    data = fixture(); data["warnings"] = [{"code":"possible_shared_cohort_or_dependence","result_ids":["R1","R2"]}]
    group = execute_descriptive(data, plan())["groups"][0]
    assert group["status"] == "not_aggregated"
    assert "mean" not in group


def test_unplanned_effect_measure_is_not_executed():
    group = execute_descriptive(fixture(), {**plan(), "planned_effect_measures": ["risk_ratio"]})["groups"][0]
    assert group["status"] == "not_executed"
    assert group["reason"] == "effect_measure_not_declared_in_plan"


def test_non_descriptive_plan_is_rejected():
    with pytest.raises(ValueError, match="only executes plans explicitly declared as descriptive"):
        execute_descriptive(fixture(), {**plan(), "synthesis_approach":"meta_analysis_if_eligible"})


def test_blocked_preflight_is_rejected():
    with pytest.raises(ValueError, match="Preflight package is blocked"):
        execute_descriptive({**fixture(), "preflight_status":"blocked"}, plan())
