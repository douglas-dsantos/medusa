"""Human-adjudicated, conservative eligibility screening; never performs pooling."""
from __future__ import annotations
from collections import Counter
from typing import Any

INDEPENDENCE = {"independent", "dependent", "uncertain"}
ARM_STRUCTURES = {"single_arm", "multi_arm_no_shared_control", "shared_control", "unknown"}
VARIANCE_STATUS = {"reported_se", "reported_ci", "missing", "not_applicable", "unverified"}
DECISIONS = {"eligible_for_method_review", "ineligible", "hold"}


def validate_and_assess(package_report: dict[str, Any], adjudications: list[dict[str, Any]]) -> dict[str, Any]:
    pkg = package_report.get("input_package") or {}
    results = pkg.get("results") or []
    if not results:
        raise ValueError("The frozen input package contains no results to adjudicate")
    result_ids = [x.get("result_id") for x in results]
    if any(not isinstance(rid, str) or not rid for rid in result_ids) or len(result_ids) != len(set(result_ids)):
        raise ValueError("Frozen input package contains missing or duplicate result IDs")
    expected = set(result_ids)
    if any(not isinstance(x, dict) for x in adjudications):
        raise ValueError("Each adjudication must be an object")
    supplied = [x.get("result_id") for x in adjudications]
    if len(supplied) != len(set(supplied)):
        raise ValueError("Each result must have exactly one adjudication; duplicate result_id supplied")
    if set(supplied) != expected:
        raise ValueError("Adjudications must cover exactly every result in the frozen input package")
    normalized = []
    for item in sorted(adjudications, key=lambda x: str(x.get("result_id"))):
        rid = item.get("result_id")
        study_unit = item.get("study_unit_id")
        if not isinstance(study_unit, str) or not study_unit.strip() or len(study_unit) > 160:
            raise ValueError(f"{rid}: study_unit_id must be a non-empty stable study identifier")
        independence = item.get("independence_status")
        arm = item.get("arm_structure")
        variance = item.get("variance_status")
        decision = item.get("decision")
        rationale = item.get("rationale")
        if independence not in INDEPENDENCE or arm not in ARM_STRUCTURES or variance not in VARIANCE_STATUS or decision not in DECISIONS:
            raise ValueError(f"{rid}: one or more adjudication values are unsupported")
        if not isinstance(rationale, str) or len(rationale.strip()) < 20:
            raise ValueError(f"{rid}: rationale must contain at least 20 characters")
        if arm == "shared_control" and decision == "eligible_for_method_review":
            raise ValueError(f"{rid}: shared-control structure cannot be marked eligible in V4.20.0")
        if independence != "independent" and decision == "eligible_for_method_review":
            raise ValueError(f"{rid}: only explicitly independent results can be marked eligible")
        if variance not in {"reported_se", "reported_ci"} and decision == "eligible_for_method_review":
            raise ValueError(f"{rid}: eligible results require reported SE or CI; no variance derivation is supported")
        if arm == "unknown" and decision == "eligible_for_method_review":
            raise ValueError(f"{rid}: unknown arm structure cannot be marked eligible")
        normalized.append({
            "result_id": rid, "study_unit_id": study_unit.strip(),
            "independence_status": independence, "arm_structure": arm,
            "variance_status": variance, "decision": decision,
            "rationale": rationale.strip(),
        })
    by_id = {x["result_id"]: x for x in normalized}
    group_results = []
    for group in pkg.get("groups") or []:
        ids = list(group.get("result_ids") or [])
        if any(rid not in by_id for rid in ids):
            raise ValueError(f"{group.get('group_id', 'unknown group')}: group references a result outside the frozen package")
        units = [by_id[x]["study_unit_id"] for x in ids]
        repeated_units = sorted(k for k, count in Counter(units).items() if count > 1)
        statuses = [by_id[x]["decision"] for x in ids]
        blockers = []
        if not ids:
            blockers.append({"code": "empty_estimand_group"})
        if repeated_units:
            blockers.append({"code": "multiple_results_same_study_unit_within_estimand", "study_unit_ids": repeated_units})
        if any(by_id[x]["arm_structure"] == "shared_control" for x in ids):
            blockers.append({"code": "shared_control_requires_method_specific_handling"})
        if any(by_id[x]["independence_status"] != "independent" for x in ids):
            blockers.append({"code": "independence_not_established"})
        if any(by_id[x]["variance_status"] not in {"reported_se", "reported_ci"} for x in ids):
            blockers.append({"code": "reported_sampling_variance_unavailable"})
        if any(s != "eligible_for_method_review" for s in statuses):
            blockers.append({"code": "reviewer_decision_not_eligible_for_method_review"})
        group_results.append({
            "group_id": group["group_id"],
            "status": "candidate_for_later_method_specific_review" if not blockers else "not_eligible_pending_resolution",
            "result_count": len(ids), "distinct_study_units": len(set(units)),
            "study_unit_ids": sorted(set(units)), "blockers": blockers,
            "meta_analysis_authorized": False,
        })
    eligible = sum(x["status"] == "candidate_for_later_method_specific_review" for x in group_results)
    return {
        "review_schema": "medusa.synthesis-eligibility-review.v1",
        "review_status": "candidate_groups_identified" if eligible else "no_candidate_groups",
        "result_adjudications": normalized, "estimand_groups": group_results,
        "candidate_group_count": eligible,
        "limitations": [
            "Reviewer adjudications are attestations, not independently verified facts.",
            "Candidate status is not approval to run meta-analysis or inferential statistics.",
            "Shared-control and multi-arm dependence corrections are not implemented.",
            "No variance is derived from sample sizes, p-values, test statistics, or other quantities.",
            "No units are converted, records deduplicated, cohorts merged, or estimates pooled.",
        ],
        "meta_analysis_performed": False, "meta_analysis_authorized": False,
    }
