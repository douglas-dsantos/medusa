from fastapi.testclient import TestClient

from medusa.api.main import app
from medusa.security import Actor, get_current_actor


def _create_evidence_and_result(client: TestClient, evidence_id: str, result_id: str):
    for suffix in ("A", "B"):
        response = client.post("/biological-network/nodes", json={
            "node_id": f"{evidence_id}-{suffix}", "label": f"{evidence_id}-{suffix}",
            "node_type": "protein", "organism_code": "synthetic", "domain_codes": ["DOM-001"], "synthetic": True,
        })
        assert response.status_code == 201, response.text
    response = client.post("/biological-network/edges", json={
        "edge_id": f"{evidence_id}-EDGE", "source_node_id": f"{evidence_id}-A",
        "target_node_id": f"{evidence_id}-B", "relation_type": "association",
        "evidence_class": "literature", "causal_status": "association_only",
        "source_type": "internal_reference", "source_reference": f"SYN-{evidence_id}",
    })
    assert response.status_code == 201, response.text
    evidence = client.post(f"/biological-network/edges/{evidence_id}-EDGE/evidence", json={
        "evidence_id": evidence_id, "source_type": "doi", "source_reference": f"10.5555/{evidence_id.lower()}",
        "evidence_class": "literature", "evidence_direction": "supports", "evidence_level": "E2",
        "study_design": "observational", "claim_scope": "statistical_association",
        "study_context": {"temporal_design": "longitudinal"}, "limitations": ["Synthetic software fixture"],
    })
    assert evidence.status_code == 201, evidence.text
    result = client.post(f"/biological-network/evidence/{evidence_id}/results", json={
        "result_id": result_id, "result_role": "primary", "result_label": "Primary synthetic study outcome",
        "source_locator": "Table 1", "population_description": "Synthetic adult population",
        "population_taxon_id": "9606", "exposure_or_intervention": "synthetic exposure",
        "comparator": "synthetic comparator", "outcome_label": "Synthetic biomarker",
        "outcome_ontology_system": "TEST", "outcome_ontology_code": "OUT-1",
        "timepoint_label": "12 weeks", "timepoint_value": 12, "timepoint_unit": "weeks",
        "analysis_population": "intention_to_treat", "effect_measure": "mean_difference",
        "estimate": 1.2, "standard_error": 0.4, "ci_lower": 0.4, "ci_upper": 2.0,
        "ci_level": 0.95, "unit": "mg/dL", "sample_size_total": 40,
        "sample_size_exposure": 20, "sample_size_comparator": 20,
        "contrast_direction": "exposed_vs_unexposed", "notes": "Synthetic test only",
    })
    assert result.status_code == 201, result.text
    return result.json()


def _protocol_payload(version_id="PROTO-V1", protocol_version="1.0.0", **overrides):
    payload = {
        "protocol_version_id": version_id, "protocol_id": "SYNTHESIS-PROTOCOL-01",
        "protocol_version": protocol_version, "protocol_title": "Synthetic protocol for software testing",
        "review_type": "systematic_review", "question_framework": "PICO",
        "question": {"population": "Synthetic adult subjects", "intervention_or_exposure": "Synthetic exposure",
                     "comparator": "Synthetic comparator", "outcome": "Synthetic biomarker"},
        "inclusion_criteria": ["Synthetic cohort studies with defined comparator"],
        "exclusion_criteria": ["Non-human records"], "primary_outcomes": ["Synthetic biomarker at 12 weeks"],
        "secondary_outcomes": ["Synthetic safety outcome"], "eligible_study_designs": ["observational"],
        "target_domains": ["DOM-001"], "protocol_status": "registered",
        "registration_reference": "https://example.org/protocol/SYNTH-01",
    }
    payload.update(overrides)
    return payload


def _create_protocol(client, **overrides):
    app.dependency_overrides[get_current_actor] = lambda: Actor("protocol-curator", "curator")
    response = client.post("/biological-network/evidence-synthesis/protocol-versions", json=_protocol_payload(**overrides))
    assert response.status_code == 201, response.text
    return response.json()


def _analysis_plan_payload(plan_id="PLAN-01", **overrides):
    payload = {
        "plan_id": plan_id, "synthesis_approach": "meta_analysis_if_eligible",
        "planned_effect_measures": ["mean_difference"], "statistical_model": "random_effects",
        "heterogeneity_methods": ["i_squared", "tau_squared", "clinical_methodological_assessment"],
        "missing_data_strategy": "sensitivity_analysis",
        "missing_data_assumptions": "Missingness mechanisms will be described; sensitivity analyses will be prespecified where data allow.",
        "dependence_handling": "multilevel_model", "unit_harmonization": "separate_incompatible_units",
        "subgroup_plan": ["Species, if more than one eligible species is represented"],
        "sensitivity_plan": ["Exclude studies with high risk-of-bias concerns"],
        "small_study_effects_plan": "Consider only if the number of studies and design permit.",
        "multiplicity_plan": "Primary outcome prespecified; secondary outcomes interpreted cautiously.",
        "planned_software": "R and documented packages; version to be captured before execution.",
        "analysis_code_digest": "a" * 64, "plan_status": "finalized",
    }
    payload.update(overrides)
    return payload


def test_protocol_framework_catalogue_and_pico_validation(client):
    frameworks = client.get("/biological-network/evidence-synthesis/protocol-frameworks")
    assert frameworks.status_code == 200
    assert {x["code"] for x in frameworks.json()["frameworks"]} >= {"PICO", "PECO", "PCC", "SPIDER"}
    invalid = _protocol_payload(question={"population": "adults", "intervention_or_exposure": "x", "outcome": "y"})
    app.dependency_overrides[get_current_actor] = lambda: Actor("pico-curator", "curator")
    response = client.post("/biological-network/evidence-synthesis/protocol-versions", json=invalid)
    assert response.status_code == 422


def test_protocol_version_amendment_is_explicit_and_immutable(client):
    first = _create_protocol(client)
    second = _protocol_payload(version_id="PROTO-V2", protocol_version="1.1.0", supersedes_protocol_version_id="PROTO-V1",
        amendment_reason="A prespecified eligibility definition was clarified before full-text screening.",
        amendment_category="eligibility_change", amendment_timing="before_screening", changed_fields=["inclusion_criteria"])
    app.dependency_overrides[get_current_actor] = lambda: Actor("protocol-curator-v2", "curator")
    response = client.post("/biological-network/evidence-synthesis/protocol-versions", json=second)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["protocol_digest_valid"] is True
    assert body["superseding_amendment_id"]
    fetched = client.get("/biological-network/evidence-synthesis/protocol-versions/PROTO-V2")
    assert fetched.json()["amendment"]["timing_relative_to_results"] == "before_screening"
    bad = _protocol_payload(version_id="PROTO-V3", protocol_version="1.2.0", supersedes_protocol_version_id="PROTO-V2")
    response = client.post("/biological-network/evidence-synthesis/protocol-versions", json=bad)
    assert response.status_code == 422


def test_protocol_logical_id_cannot_branch_without_supersedes(client):
    _create_protocol(client)
    second = _protocol_payload(version_id="PROTO-BRANCH", protocol_version="2.0.0")
    app.dependency_overrides[get_current_actor] = lambda: Actor("branch-curator", "curator")
    response = client.post("/biological-network/evidence-synthesis/protocol-versions", json=second)
    assert response.status_code == 409


def test_analysis_plan_requires_prespecified_model_and_heterogeneity_for_meta_analysis(client):
    _create_protocol(client)
    app.dependency_overrides[get_current_actor] = lambda: Actor("plan-curator", "curator")
    invalid = _analysis_plan_payload(statistical_model="not_specified", heterogeneity_methods=[])
    response = client.post("/biological-network/evidence-synthesis/protocol-versions/PROTO-V1/analysis-plan", json=invalid)
    assert response.status_code == 422
    valid = client.post("/biological-network/evidence-synthesis/protocol-versions/PROTO-V1/analysis-plan", json=_analysis_plan_payload())
    assert valid.status_code == 201, valid.text
    fetched = client.get("/biological-network/evidence-synthesis/protocol-versions/PROTO-V1/analysis-plan")
    assert fetched.status_code == 200
    assert fetched.json()["plan_digest_valid"] is True
    duplicate = client.post("/biological-network/evidence-synthesis/protocol-versions/PROTO-V1/analysis-plan", json=_analysis_plan_payload("PLAN-02"))
    assert duplicate.status_code == 409


def test_selection_records_require_valid_result_and_exclusion_reason(client):
    _create_protocol(client)
    _create_evidence_and_result(client, "PROTO-EVID-01", "PROTO-RESULT-01")
    app.dependency_overrides[get_current_actor] = lambda: Actor("screen-reviewer", "researcher")
    bad = client.post("/biological-network/evidence-synthesis/protocol-versions/PROTO-V1/selections", json={
        "selection_id": "SEL-BAD", "result_id": "PROTO-RESULT-01", "screening_stage": "full_text",
        "decision": "exclude", "rationale": "The record does not meet criteria."})
    assert bad.status_code == 422
    valid = client.post("/biological-network/evidence-synthesis/protocol-versions/PROTO-V1/selections", json={
        "selection_id": "SEL-INC", "result_id": "PROTO-RESULT-01", "screening_stage": "full_text",
        "decision": "include", "rationale": "The full text meets all stated eligibility criteria."})
    assert valid.status_code == 201, valid.text
    assert valid.json()["result_digest"]


def test_reviewer_disagreement_is_reported_without_automatic_consensus(client):
    _create_protocol(client)
    _create_evidence_and_result(client, "PROTO-EVID-02", "PROTO-RESULT-02")
    for reviewer, decision, selection in (("reviewer-one", "include", "SEL-R1"), ("reviewer-two", "exclude", "SEL-R2")):
        app.dependency_overrides[get_current_actor] = lambda reviewer=reviewer: Actor(reviewer, "researcher")
        response = client.post("/biological-network/evidence-synthesis/protocol-versions/PROTO-V1/selections", json={
            "selection_id": selection, "result_id": "PROTO-RESULT-02", "screening_stage": "full_text",
            "decision": decision, "rationale": "Independent synthetic screening decision.",
            "exclusion_reason": "Not eligible for this synthetic protocol." if decision == "exclude" else None})
        assert response.status_code == 201, response.text
    report = client.get("/biological-network/evidence-synthesis/protocol-versions/PROTO-V1/selection-disagreements")
    assert report.status_code == 200
    assert len(report.json()["disagreements"]) == 1
    assert report.json()["automatic_consensus"] is False


def test_selection_snapshot_requires_registered_protocol_final_plan_and_unanimous_full_text(client):
    _create_protocol(client)
    _create_evidence_and_result(client, "PROTO-EVID-03", "PROTO-RESULT-03")
    app.dependency_overrides[get_current_actor] = lambda: Actor("snapshot-curator", "curator")
    before_plan = client.post("/biological-network/evidence-synthesis/protocol-versions/PROTO-V1/selection-snapshots", json={"snapshot_id": "SNAP-BEFORE"})
    assert before_plan.status_code == 409
    plan = client.post("/biological-network/evidence-synthesis/protocol-versions/PROTO-V1/analysis-plan", json=_analysis_plan_payload())
    assert plan.status_code == 201
    for reviewer, selection in (("reviewer-a", "SEL-SNAP-A"), ("reviewer-b", "SEL-SNAP-B")):
        app.dependency_overrides[get_current_actor] = lambda reviewer=reviewer: Actor(reviewer, "researcher")
        response = client.post("/biological-network/evidence-synthesis/protocol-versions/PROTO-V1/selections", json={
            "selection_id": selection, "result_id": "PROTO-RESULT-03", "screening_stage": "full_text",
            "decision": "include", "rationale": "The full text meets all eligibility criteria."})
        assert response.status_code == 201, response.text
    app.dependency_overrides[get_current_actor] = lambda: Actor("snapshot-curator", "curator")
    snapshot = client.post("/biological-network/evidence-synthesis/protocol-versions/PROTO-V1/selection-snapshots", json={"snapshot_id": "SNAP-READY"})
    assert snapshot.status_code == 201, snapshot.text
    body = snapshot.json()
    assert body["selected_result_ids"] == ["PROTO-RESULT-03"]
    assert body["analysis_executed"] is False
    fetched = client.get("/biological-network/evidence-synthesis/selection-snapshots/SNAP-READY")
    assert fetched.status_code == 200
    assert fetched.json()["snapshot_digest_valid"] is True
    assert fetched.json()["selection_digest_valid"] is True
    assert fetched.json()["result_digests_current"] is True


def test_selection_snapshot_cannot_be_frozen_while_reviewers_disagree(client):
    _create_protocol(client)
    _create_evidence_and_result(client, "PROTO-EVID-04", "PROTO-RESULT-04")
    app.dependency_overrides[get_current_actor] = lambda: Actor("snapshot-curator-2", "curator")
    assert client.post("/biological-network/evidence-synthesis/protocol-versions/PROTO-V1/analysis-plan", json=_analysis_plan_payload("PLAN-DISAGREE")).status_code == 201
    for reviewer, decision, selection in (("reviewer-a2", "include", "SEL-DIS-A"), ("reviewer-b2", "exclude", "SEL-DIS-B")):
        app.dependency_overrides[get_current_actor] = lambda reviewer=reviewer: Actor(reviewer, "researcher")
        response = client.post("/biological-network/evidence-synthesis/protocol-versions/PROTO-V1/selections", json={
            "selection_id": selection, "result_id": "PROTO-RESULT-04", "screening_stage": "full_text",
            "decision": decision, "rationale": "Independent screening assessment.",
            "exclusion_reason": "Fails eligibility criteria." if decision == "exclude" else None})
        assert response.status_code == 201, response.text
    app.dependency_overrides[get_current_actor] = lambda: Actor("snapshot-curator-2", "curator")
    response = client.post("/biological-network/evidence-synthesis/protocol-versions/PROTO-V1/selection-snapshots", json={"snapshot_id": "SNAP-DISAGREEMENT"})
    assert response.status_code == 409


def test_dual_independent_policy_blocks_snapshot_until_two_full_text_reviews(client):
    _create_protocol(client)
    _create_evidence_and_result(client, "PROTO-EVID-05", "PROTO-RESULT-05")
    app.dependency_overrides[get_current_actor] = lambda: Actor("dual-policy-curator", "curator")
    plan = client.post("/biological-network/evidence-synthesis/protocol-versions/PROTO-V1/analysis-plan", json=_analysis_plan_payload("PLAN-DUAL"))
    assert plan.status_code == 201
    app.dependency_overrides[get_current_actor] = lambda: Actor("only-reviewer", "researcher")
    selection = client.post("/biological-network/evidence-synthesis/protocol-versions/PROTO-V1/selections", json={
        "selection_id": "SEL-ONLY-ONE", "result_id": "PROTO-RESULT-05", "screening_stage": "full_text",
        "decision": "include", "rationale": "One reviewer independently screened the synthetic record."})
    assert selection.status_code == 201
    app.dependency_overrides[get_current_actor] = lambda: Actor("dual-policy-curator", "curator")
    snapshot = client.post("/biological-network/evidence-synthesis/protocol-versions/PROTO-V1/selection-snapshots", json={"snapshot_id": "SNAP-ONLY-ONE"})
    assert snapshot.status_code == 409
    assert "insufficient_independent_full_text_reviews" in str(snapshot.json())


def test_curator_adjudication_resolves_screening_disagreement_but_preserves_it(client):
    _create_protocol(client)
    _create_evidence_and_result(client, "PROTO-EVID-06", "PROTO-RESULT-06")
    app.dependency_overrides[get_current_actor] = lambda: Actor("adjudication-curator", "curator")
    assert client.post("/biological-network/evidence-synthesis/protocol-versions/PROTO-V1/analysis-plan", json=_analysis_plan_payload("PLAN-ADJ")).status_code == 201
    for reviewer, decision, selection in (("reviewer-include", "include", "SEL-ADJ-IN"), ("reviewer-exclude", "exclude", "SEL-ADJ-OUT")):
        app.dependency_overrides[get_current_actor] = lambda reviewer=reviewer: Actor(reviewer, "researcher")
        response = client.post("/biological-network/evidence-synthesis/protocol-versions/PROTO-V1/selections", json={
            "selection_id": selection, "result_id": "PROTO-RESULT-06", "screening_stage": "full_text",
            "decision": decision, "rationale": "Independent full-text screening decision.",
            "exclusion_reason": "The synthetic study does not meet the inclusion criteria." if decision == "exclude" else None})
        assert response.status_code == 201, response.text
    app.dependency_overrides[get_current_actor] = lambda: Actor("unauthorized-adjudicator", "researcher")
    forbidden = client.post("/biological-network/evidence-synthesis/protocol-versions/PROTO-V1/selections", json={
        "selection_id": "SEL-ADJ-FORBIDDEN", "result_id": "PROTO-RESULT-06", "screening_stage": "adjudication",
        "decision": "include", "rationale": "A researcher cannot perform adjudication."})
    assert forbidden.status_code == 403
    app.dependency_overrides[get_current_actor] = lambda: Actor("adjudication-curator", "curator")
    adjudication = client.post("/biological-network/evidence-synthesis/protocol-versions/PROTO-V1/selections", json={
        "selection_id": "SEL-ADJ-FINAL", "result_id": "PROTO-RESULT-06", "screening_stage": "adjudication",
        "decision": "include", "rationale": "A curator adjudicated the documented eligibility dispute."})
    assert adjudication.status_code == 201, adjudication.text
    report = client.get("/biological-network/evidence-synthesis/protocol-versions/PROTO-V1/selection-disagreements")
    assert report.status_code == 200
    assert any(x["stage"] == "full_text" for x in report.json()["disagreements"])
    snapshot = client.post("/biological-network/evidence-synthesis/protocol-versions/PROTO-V1/selection-snapshots", json={"snapshot_id": "SNAP-ADJUDICATED"})
    assert snapshot.status_code == 201, snapshot.text
    assert snapshot.json()["selected_result_ids"] == ["PROTO-RESULT-06"]


def test_protocol_can_freeze_a_completed_screening_with_no_eligible_results(client):
    _create_protocol(client)
    _create_evidence_and_result(client, "PROTO-EVID-07", "PROTO-RESULT-07")
    app.dependency_overrides[get_current_actor] = lambda: Actor("no-include-curator", "curator")
    assert client.post("/biological-network/evidence-synthesis/protocol-versions/PROTO-V1/analysis-plan", json=_analysis_plan_payload("PLAN-NO-INCLUDE", synthesis_approach="narrative", planned_effect_measures=[], statistical_model="not_applicable", heterogeneity_methods=["not_planned"])).status_code == 201
    for reviewer, selection in (("no-include-reviewer-a", "SEL-NO-INCLUDE-A"), ("no-include-reviewer-b", "SEL-NO-INCLUDE-B")):
        app.dependency_overrides[get_current_actor] = lambda reviewer=reviewer: Actor(reviewer, "researcher")
        response = client.post("/biological-network/evidence-synthesis/protocol-versions/PROTO-V1/selections", json={
            "selection_id": selection, "result_id": "PROTO-RESULT-07", "screening_stage": "full_text",
            "decision": "exclude", "rationale": "The full-text study fails the synthetic protocol eligibility criteria.",
            "exclusion_reason": "The outcome is not eligible under the prespecified criteria."})
        assert response.status_code == 201, response.text
    app.dependency_overrides[get_current_actor] = lambda: Actor("no-include-curator", "curator")
    snapshot = client.post("/biological-network/evidence-synthesis/protocol-versions/PROTO-V1/selection-snapshots", json={"snapshot_id": "SNAP-NO-ELIGIBLE-RESULTS"})
    assert snapshot.status_code == 201, snapshot.text
    assert snapshot.json()["selected_result_ids"] == []
    fetched = client.get("/biological-network/evidence-synthesis/selection-snapshots/SNAP-NO-ELIGIBLE-RESULTS")
    assert fetched.status_code == 200 and fetched.json()["snapshot_digest_valid"] is True
