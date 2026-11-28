from fastapi.testclient import TestClient

from medusa.api.main import app
from medusa.security import Actor, get_current_actor


def _setup_evidence(client: TestClient, evidence_id: str, study_design: str, study_context=None):
    for node_id in (f"{evidence_id}-A", f"{evidence_id}-B"):
        response = client.post("/biological-network/nodes", json={
            "node_id": node_id, "label": node_id, "node_type": "protein",
            "organism_code": "synthetic", "domain_codes": ["DOM-001"], "synthetic": True,
        })
        assert response.status_code == 201, response.text
    response = client.post("/biological-network/edges", json={
        "edge_id": f"{evidence_id}-EDGE", "source_node_id": f"{evidence_id}-A",
        "target_node_id": f"{evidence_id}-B", "relation_type": "physical_interaction",
        "evidence_class": "literature", "causal_status": "observed_interaction",
        "source_type": "internal_reference", "source_reference": f"SYNTHETIC-{evidence_id}",
    })
    assert response.status_code == 201, response.text
    response = client.post(f"/biological-network/edges/{evidence_id}-EDGE/evidence", json={
        "evidence_id": evidence_id, "source_type": "doi", "source_reference": f"10.1234/{evidence_id.lower()}",
        "evidence_class": "literature", "evidence_direction": "supports", "evidence_level": "E2",
        "study_design": study_design, "claim_scope": "statistical_association",
        "study_context": study_context or {}, "limitations": ["Synthetic software test only"],
    })
    assert response.status_code == 201, response.text


def _domains_from_profile(profile, overrides=None):
    overrides = overrides or {}
    result = []
    for code in profile["domain_codes"]:
        judgement = overrides.get(code, "reported")
        if judgement == "low_concern":
            rationale = "Synthetic test evidence supports this descriptive judgement."
        else:
            rationale = "Synthetic test record indicates the reporting status for this domain."
        result.append({
            "domain_code": code, "domain_label": code.replace("_", " ").title(),
            "judgement": judgement, "rationale": rationale,
        })
    return result


def test_profiles_distinguish_reporting_guidelines_from_risk_of_bias_tools(client):
    response = client.get("/biological-network/appraisal/profiles")
    assert response.status_code == 200
    profiles = {item["profile_code"]: item for item in response.json()["profiles"]}
    assert profiles["observational_cohort_reporting"]["framework_code"] == "STROBE"
    assert profiles["observational_cohort_reporting"]["framework_role"] == "reporting_guideline_not_risk_of_bias_tool"
    assert profiles["animal_in_vivo_reporting_arrive"]["framework_code"] == "ARRIVE_2_0"
    assert profiles["systematic_review_reporting_prisma2020"]["framework_code"] == "PRISMA_2020"
    assert profiles["randomized_parallel_trial_rob2_capture"]["external_tool_capture"] is True
    assert profiles["nonrandomized_intervention_cohort_robins_i_v2_capture"]["framework_status"] == "draft_subject_to_change"
    assert "does not reproduce" in response.json()["interpretation_limits"][1]


def test_strobe_cohort_appraisal_is_reviewed_independently_and_comparable(client):
    _setup_evidence(client, "APPRAISAL-STROBE-1", "observational", {"temporal_design": "longitudinal"})
    profile_resp = client.get("/biological-network/appraisal/profiles", params={"study_design": "observational"})
    profiles = {item["profile_code"]: item for item in profile_resp.json()["profiles"]}
    profile = profiles["observational_cohort_reporting"]
    domains_a = _domains_from_profile(profile, {"missing_data": "partially_reported"})

    app.dependency_overrides[get_current_actor] = lambda: Actor("curator-appraisal-a", "curator")
    first = client.post("/biological-network/evidence/APPRAISAL-STROBE-1/appraisals", json={
        "assessment_id": "APPRAISAL-STROBE-A", "profile_code": profile["profile_code"],
        "target_result": "Association between synthetic exposure and synthetic outcome at follow-up",
        "domains": domains_a,
    })
    assert first.status_code == 201, first.text
    assert first.json()["assessment_status"] == "warning"
    assert first.json()["input_digest_valid"] is True
    assert first.json()["composite_score"] is None

    domains_b = _domains_from_profile(profile, {"missing_data": "not_reported"})
    app.dependency_overrides[get_current_actor] = lambda: Actor("curator-appraisal-b", "curator")
    second = client.post("/biological-network/evidence/APPRAISAL-STROBE-1/appraisals", json={
        "assessment_id": "APPRAISAL-STROBE-B", "profile_code": profile["profile_code"],
        "target_result": "Association between synthetic exposure and synthetic outcome at follow-up",
        "domains": domains_b,
    })
    assert second.status_code == 201, second.text
    assert second.json()["assessment_status"] == "warning"

    comparison = client.post("/biological-network/appraisal-comparisons", json={
        "comparison_id": "APPRAISAL-STROBE-COMP", "assessment_ids": ["APPRAISAL-STROBE-A", "APPRAISAL-STROBE-B"],
    })
    assert comparison.status_code == 201, comparison.text
    report = comparison.json()["report"]
    assert report["summary"]["disagreement_count"] == 1
    assert report["summary"]["exact_agreement_ratio"] is not None
    assert "No consensus is inferred" in report["interpretation"]
    fetched = client.get("/biological-network/appraisal-comparisons/APPRAISAL-STROBE-COMP")
    assert fetched.status_code == 200
    assert fetched.json()["report_digest_valid"] is True


def test_appraisal_rejects_wrong_design_missing_domains_and_author_self_review(client):
    _setup_evidence(client, "APPRAISAL-OBS-2", "observational", {"temporal_design": "longitudinal"})
    profiles = client.get("/biological-network/appraisal/profiles").json()["profiles"]
    case_profile = next(p for p in profiles if p["profile_code"] == "observational_case_control_reporting")
    app.dependency_overrides[get_current_actor] = lambda: Actor("curator-appraisal-c", "curator")
    wrong_profile = client.post("/biological-network/evidence/APPRAISAL-OBS-2/appraisals", json={
        "assessment_id": "APPRAISAL-WRONG-DESIGN", "profile_code": "systematic_review_reporting_prisma2020",
        "target_result": "Synthetic result", "domains": _domains_from_profile(next(p for p in profiles if p["profile_code"] == "systematic_review_reporting_prisma2020")),
    })
    assert wrong_profile.status_code == 422
    missing_domain = client.post("/biological-network/evidence/APPRAISAL-OBS-2/appraisals", json={
        "assessment_id": "APPRAISAL-MISSING-DOMAIN", "profile_code": case_profile["profile_code"],
        "target_result": "Synthetic case control result", "domains": _domains_from_profile(case_profile)[:-1],
    })
    assert missing_domain.status_code == 422

    app.dependency_overrides[get_current_actor] = lambda: Actor("test-researcher", "curator")
    own = client.post("/biological-network/evidence/APPRAISAL-OBS-2/appraisals", json={
        "assessment_id": "APPRAISAL-SELF-REVIEW", "profile_code": "observational_cohort_reporting",
        "target_result": "Synthetic longitudinal result", "domains": _domains_from_profile(next(p for p in profiles if p["profile_code"] == "observational_cohort_reporting")),
    })
    assert own.status_code == 403


def test_rob2_external_capture_and_unknown_domain_sensitivity(client):
    _setup_evidence(client, "APPRAISAL-ROB2-1", "interventional_experimental", {"randomized": True})
    profile = next(p for p in client.get("/biological-network/appraisal/profiles").json()["profiles"]
                   if p["profile_code"] == "randomized_parallel_trial_rob2_capture")
    domains = [
        {"domain_code": "assessor_domain_1", "domain_label": "External domain one", "judgement": "low_concern",
         "rationale": "Reviewer recorded a low concern judgement from the external instrument.", "external_judgement": "Low risk"},
        {"domain_code": "assessor_domain_2", "domain_label": "External domain two", "judgement": "unclear",
         "rationale": "Available report does not permit a clear judgement in this domain.", "external_judgement": "Some information missing"},
        {"domain_code": "assessor_domain_3", "domain_label": "External domain three", "judgement": "some_concerns",
         "rationale": "Reviewer recorded some concerns from the external instrument.", "external_judgement": "Some concerns"},
    ]
    app.dependency_overrides[get_current_actor] = lambda: Actor("curator-rob2", "curator")
    created = client.post("/biological-network/evidence/APPRAISAL-ROB2-1/appraisals", json={
        "assessment_id": "APPRAISAL-ROB2-A", "profile_code": profile["profile_code"],
        "target_result": "Effect estimate for synthetic outcome at week 12",
        "framework_version": "2019-08-22", "external_tool_variant": "individually_randomized_parallel",
        "domains": domains,
    })
    assert created.status_code == 201, created.text
    assert created.json()["framework_code"] == "ROB2"
    assert created.json()["framework_reference_url"].startswith("https://")

    sensitivity = client.post("/biological-network/appraisal-sensitivities", json={
        "sensitivity_id": "APPRAISAL-ROB2-SENS", "assessment_id": "APPRAISAL-ROB2-A",
    })
    assert sensitivity.status_code == 201, sensitivity.text
    scenarios = sensitivity.json()["result"]["scenarios"]
    assert scenarios["optimistic_bound"]["judgement_counts"]["low_concern"] == 2
    assert scenarios["pessimistic_bound"]["judgement_counts"]["high_concern"] == 1
    assert scenarios["exclude_unknown"]["excluded_unknown_domain_count"] == 1
    assert all(value["composite_score"] is None for value in scenarios.values())
    fetched = client.get("/biological-network/appraisal-sensitivities/APPRAISAL-ROB2-SENS")
    assert fetched.status_code == 200
    assert fetched.json()["result_digest_valid"] is True


def test_robins_i_v2_capture_requires_explicit_nonrandomized_intervention_cohort(client):
    _setup_evidence(client, "APPRAISAL-ROBINSI-1", "observational", {"design_subtype": "case_control"})
    profile = "nonrandomized_intervention_cohort_robins_i_v2_capture"
    app.dependency_overrides[get_current_actor] = lambda: Actor("curator-robinsi", "curator")
    domains = [{"domain_code": "reviewer_defined_domain_1", "domain_label": "Reviewer domain", "judgement": "unclear",
                "rationale": "The available study information is insufficient for a precise judgement.",
                "external_judgement": "No information"}]
    rejected = client.post("/biological-network/evidence/APPRAISAL-ROBINSI-1/appraisals", json={
        "assessment_id": "APPRAISAL-ROBINSI-REJECT", "profile_code": profile,
        "target_result": "Synthetic intervention effect", "framework_version": "2025-11-20-draft",
        "domains": domains,
    })
    assert rejected.status_code == 422
    # Evidence metadata must explicitly state the eligible design; the route
    # intentionally does not infer eligibility from a generic observational label.

    app.dependency_overrides[get_current_actor] = lambda: Actor("second-researcher-robinsi", "researcher")
    _setup_evidence(client, "APPRAISAL-ROBINSI-2", "observational", {"design_subtype": "nonrandomized_intervention_cohort"})
    app.dependency_overrides[get_current_actor] = lambda: Actor("curator-robinsi-second", "curator")
    accepted = client.post("/biological-network/evidence/APPRAISAL-ROBINSI-2/appraisals", json={
        "assessment_id": "APPRAISAL-ROBINSI-ACCEPT", "profile_code": profile,
        "target_result": "Synthetic non-randomized intervention effect",
        "framework_version": "2025-11-20-draft", "domains": domains,
    })
    assert accepted.status_code == 201, accepted.text
    assert accepted.json()["framework_status"] == "draft_subject_to_change"


def test_randomized_trial_capture_requires_explicit_randomization_context(client):
    _setup_evidence(client, "APPRAISAL-ROB2-NOT-RANDOMIZED", "interventional_experimental", {"design_subtype": "experimental"})
    app.dependency_overrides[get_current_actor] = lambda: Actor("curator-rob2-negative", "curator")
    response = client.post("/biological-network/evidence/APPRAISAL-ROB2-NOT-RANDOMIZED/appraisals", json={
        "assessment_id": "APPRAISAL-ROB2-NOT-RANDOMIZED-A",
        "profile_code": "randomized_parallel_trial_rob2_capture",
        "target_result": "Synthetic outcome at week 12", "framework_version": "2019-08-22",
        "external_tool_variant": "individually_randomized_parallel",
        "domains": [{"domain_code": "external_domain", "domain_label": "External domain",
            "judgement": "unclear", "rationale": "There is insufficient information to make a precise judgement.",
            "external_judgement": "Unclear"}],
    })
    assert response.status_code == 422


def test_reporting_guideline_profile_does_not_allow_sensitivity_bounds(client):
    _setup_evidence(client, "APPRAISAL-REPORT-ONLY", "systematic_review", {})
    profile = next(p for p in client.get("/biological-network/appraisal/profiles").json()["profiles"]
                   if p["profile_code"] == "systematic_review_reporting_prisma2020")
    domains = _domains_from_profile(profile)
    app.dependency_overrides[get_current_actor] = lambda: Actor("curator-prisma", "curator")
    created = client.post("/biological-network/evidence/APPRAISAL-REPORT-ONLY/appraisals", json={
        "assessment_id": "APPRAISAL-PRISMA-A", "profile_code": profile["profile_code"],
        "target_result": "Systematic review reporting completeness", "domains": domains,
    })
    assert created.status_code == 201, created.text
    sensitivity = client.post("/biological-network/appraisal-sensitivities", json={
        "sensitivity_id": "APPRAISAL-PRISMA-SENS", "assessment_id": "APPRAISAL-PRISMA-A",
    })
    assert sensitivity.status_code == 409
