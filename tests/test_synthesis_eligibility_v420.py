import pytest
from medusa.domain.synthesis_eligibility import validate_and_assess


def report():
    return {"input_package": {
        "results": [{"result_id":"R1"}, {"result_id":"R2"}],
        "groups": [{"group_id":"G1", "result_ids":["R1","R2"], "dimensions":{"effect_measure":"mean_difference"}}]
    }}


def decision(rid, **overrides):
    value = {"result_id":rid,"study_unit_id":f"STUDY-{rid}","independence_status":"independent","arm_structure":"single_arm","variance_status":"reported_se","decision":"eligible_for_method_review","rationale":"Source reports a distinct study unit and its standard error."}
    value.update(overrides)
    return value


def test_candidate_group_requires_distinct_study_units_and_reported_variance():
    out = validate_and_assess(report(), [decision("R1"), decision("R2")])
    assert out["candidate_group_count"] == 1
    assert out["estimand_groups"][0]["status"] == "candidate_for_later_method_specific_review"
    assert out["meta_analysis_authorized"] is False


def test_shared_control_cannot_be_marked_eligible():
    with pytest.raises(ValueError, match="shared-control"):
        validate_and_assess(report(), [decision("R1", arm_structure="shared_control"), decision("R2")])


def test_unknown_or_dependent_study_unit_cannot_be_marked_eligible():
    with pytest.raises(ValueError, match="explicitly independent"):
        validate_and_assess(report(), [decision("R1", independence_status="uncertain"), decision("R2")])


def test_missing_variance_cannot_be_marked_eligible():
    with pytest.raises(ValueError, match="reported SE or CI"):
        validate_and_assess(report(), [decision("R1", variance_status="missing"), decision("R2")])


def test_repeated_study_unit_within_estimand_blocks_candidate_group():
    out = validate_and_assess(report(), [decision("R1", study_unit_id="STUDY-X"), decision("R2", study_unit_id="STUDY-X")])
    assert out["candidate_group_count"] == 0
    assert "multiple_results_same_study_unit_within_estimand" in {b["code"] for b in out["estimand_groups"][0]["blockers"]}


def test_all_results_must_be_adjudicated_exactly_once():
    with pytest.raises(ValueError, match="exactly every result"):
        validate_and_assess(report(), [decision("R1")])
    with pytest.raises(ValueError, match="duplicate result_id"):
        validate_and_assess(report(), [decision("R1"), decision("R1"), decision("R2")])


def test_malformed_adjudication_objects_are_rejected():
    with pytest.raises(ValueError, match="Each adjudication must be an object"):
        validate_and_assess(report(), ["R1", decision("R2")])


def test_group_cannot_reference_result_outside_frozen_package():
    bad = report()
    bad["input_package"]["groups"][0]["result_ids"].append("R999")
    with pytest.raises(ValueError, match="references a result outside"):
        validate_and_assess(bad, [decision("R1"), decision("R2")])


def test_empty_frozen_package_cannot_be_adjudicated():
    with pytest.raises(ValueError, match="contains no results"):
        validate_and_assess({"input_package":{"results":[],"groups":[]}}, [])


def test_empty_estimand_group_is_not_a_candidate():
    empty = report()
    empty["input_package"]["groups"][0]["result_ids"] = []
    out = validate_and_assess(empty, [decision("R1"), decision("R2")])
    assert out["candidate_group_count"] == 0
    assert out["estimand_groups"][0]["blockers"][0]["code"] == "empty_estimand_group"
