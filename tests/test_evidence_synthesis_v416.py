from fastapi.testclient import TestClient

from medusa.api.main import app
from medusa.security import Actor, get_current_actor


def _setup_evidence(client: TestClient, evidence_id: str, study_design="observational"):
    for suffix in ("A", "B"):
        response = client.post("/biological-network/nodes", json={
            "node_id": f"{evidence_id}-{suffix}", "label": f"{evidence_id}-{suffix}",
            "node_type": "protein", "organism_code": "synthetic",
            "domain_codes": ["DOM-001"], "synthetic": True,
        })
        assert response.status_code == 201, response.text
    response = client.post("/biological-network/edges", json={
        "edge_id": f"{evidence_id}-EDGE", "source_node_id": f"{evidence_id}-A",
        "target_node_id": f"{evidence_id}-B", "relation_type": "association",
        "evidence_class": "literature", "causal_status": "association_only",
        "source_type": "internal_reference", "source_reference": f"SYNTHETIC-{evidence_id}",
    })
    assert response.status_code == 201, response.text
    response = client.post(f"/biological-network/edges/{evidence_id}-EDGE/evidence", json={
        "evidence_id": evidence_id, "source_type": "doi", "source_reference": f"10.1234/{evidence_id.lower()}",
        "evidence_class": "literature", "evidence_direction": "supports", "evidence_level": "E2",
        "study_design": study_design, "claim_scope": "statistical_association",
        "study_context": {"temporal_design": "longitudinal"},
        "limitations": ["Synthetic software fixture only"],
    })
    assert response.status_code == 201, response.text


def _result_payload(result_id: str, label: str, **overrides):
    payload = {
        "result_id": result_id,
        "result_role": "primary",
        "result_label": label,
        "source_locator": "Table 2, row 4",
        "population_description": "Synthetic adult cohort for software tests",
        "population_taxon_id": "9606",
        "exposure_or_intervention": "synthetic_exposure_A",
        "comparator": "synthetic_usual_care",
        "outcome_label": "Synthetic biomarker concentration",
        "outcome_ontology_system": "TEST_ONTOLOGY",
        "outcome_ontology_code": "OUTCOME-001",
        "timepoint_label": "12-week follow-up",
        "timepoint_value": 12,
        "timepoint_unit": "weeks",
        "analysis_population": "intention_to_treat",
        "effect_measure": "mean_difference",
        "estimate": -2.5,
        "standard_error": 0.8,
        "ci_lower": -4.1,
        "ci_upper": -0.9,
        "ci_level": 0.95,
        "p_value": 0.02,
        "unit": "mg/dL",
        "sample_size_total": 120,
        "sample_size_exposure": 60,
        "sample_size_comparator": 60,
        "contrast_direction": "intervention_vs_comparator",
        "notes": "Synthetic result fixture; not biological evidence.",
    }
    payload.update(overrides)
    return payload


def _create_result(client, evidence_id, result_id, label, **overrides):
    response = client.post(f"/biological-network/evidence/{evidence_id}/results",
                           json=_result_payload(result_id, label, **overrides))
    assert response.status_code == 201, response.text
    return response.json()


def _appraise_result(client, evidence_id, result_id, label, assessment_id, assessor):
    profiles = client.get("/biological-network/appraisal/profiles").json()["profiles"]
    profile = next(x for x in profiles if x["profile_code"] == "observational_cohort_reporting")
    domains = [{
        "domain_code": code,
        "domain_label": code.replace("_", " ").title(),
        "judgement": "reported",
        "rationale": "Synthetic reviewer notes that the reported domain is documented for testing.",
    } for code in profile["domain_codes"]]
    app.dependency_overrides[get_current_actor] = lambda: Actor(assessor, "curator")
    appraisal = client.post(f"/biological-network/evidence/{evidence_id}/appraisals", json={
        "assessment_id": assessment_id,
        "profile_code": profile["profile_code"],
        "target_result": label,
        "domains": domains,
    })
    assert appraisal.status_code == 201, appraisal.text
    link = client.post(f"/biological-network/evidence-results/{result_id}/appraisal-links", json={
        "link_id": f"LINK-{result_id}", "assessment_id": assessment_id,
    })
    assert link.status_code == 201, link.text
    return appraisal.json(), link.json()


def test_result_level_extraction_preserves_multiple_results_and_digest(client):
    _setup_evidence(client, "SYNTH-RESULT-EVID")
    first = _create_result(client, "SYNTH-RESULT-EVID", "RESULT-PRIMARY", "Primary result: synthetic biomarker at week 12")
    second = _create_result(client, "SYNTH-RESULT-EVID", "RESULT-SECONDARY", "Secondary result: synthetic biomarker at week 24",
                            result_role="secondary", timepoint_label="24-week follow-up", timepoint_value=24)
    assert first["input_digest_valid"] is True
    assert second["input_digest_valid"] is True
    assert first["result_id"] != second["result_id"]
    listed = client.get("/biological-network/evidence/SYNTH-RESULT-EVID/results")
    assert listed.status_code == 200
    assert listed.json()["count"] == 2
    assert listed.json()["pooled_estimate"] is None


def test_result_schema_rejects_invalid_ratio_units_and_incomplete_intervals(client):
    _setup_evidence(client, "SYNTH-RESULT-VALIDATION")
    ratio = _result_payload("RESULT-BAD-RATIO", "Synthetic risk ratio", effect_measure="risk_ratio", unit="mg/dL")
    response = client.post("/biological-network/evidence/SYNTH-RESULT-VALIDATION/results", json=ratio)
    assert response.status_code == 422
    smd = _result_payload("RESULT-BAD-SMD", "Synthetic standardized mean difference", effect_measure="standardized_mean_difference", unit="mg/dL")
    response = client.post("/biological-network/evidence/SYNTH-RESULT-VALIDATION/results", json=smd)
    assert response.status_code == 422
    ci = _result_payload("RESULT-BAD-CI", "Synthetic CI result", ci_lower=-2.0, ci_upper=None)
    response = client.post("/biological-network/evidence/SYNTH-RESULT-VALIDATION/results", json=ci)
    assert response.status_code == 422
    no_estimate = _result_payload("RESULT-NO-EST", "Synthetic missing estimate", effect_measure="mean_difference", estimate=None)
    response = client.post("/biological-network/evidence/SYNTH-RESULT-VALIDATION/results", json=no_estimate)
    assert response.status_code == 422


def test_appraisal_link_must_match_evidence_and_exact_result_label(client):
    _setup_evidence(client, "SYNTH-LINK-A")
    _setup_evidence(client, "SYNTH-LINK-B")
    _create_result(client, "SYNTH-LINK-A", "RESULT-LINK-A", "Exact result label for study A")
    _create_result(client, "SYNTH-LINK-B", "RESULT-LINK-B", "Exact result label for study B")
    profiles = client.get("/biological-network/appraisal/profiles").json()["profiles"]
    profile = next(x for x in profiles if x["profile_code"] == "observational_cohort_reporting")
    domains = [{"domain_code": code, "domain_label": code, "judgement": "reported",
                "rationale": "A synthetic note documenting the domain for software test purposes."}
               for code in profile["domain_codes"]]
    app.dependency_overrides[get_current_actor] = lambda: Actor("link-reviewer", "curator")
    bad = client.post("/biological-network/evidence/SYNTH-LINK-A/appraisals", json={
        "assessment_id": "APPRAISAL-WRONG-TARGET", "profile_code": "observational_cohort_reporting",
        "target_result": "Different result label", "domains": domains,
    })
    assert bad.status_code == 201
    wrong_link = client.post("/biological-network/evidence-results/RESULT-LINK-A/appraisal-links", json={
        "link_id": "LINK-WRONG-TARGET", "assessment_id": "APPRAISAL-WRONG-TARGET",
    })
    assert wrong_link.status_code == 422


def test_synthesis_readiness_requires_human_appraisal_links_and_keeps_no_pooling(client):
    _setup_evidence(client, "SYNTH-READY-A")
    _setup_evidence(client, "SYNTH-READY-B")
    _create_result(client, "SYNTH-READY-A", "RESULT-READY-A", "Comparable target result A")
    _create_result(client, "SYNTH-READY-B", "RESULT-READY-B", "Comparable target result B")
    _appraise_result(client, "SYNTH-READY-A", "RESULT-READY-A", "Comparable target result A", "APPRAISAL-READY-A", "appraiser-a")
    _appraise_result(client, "SYNTH-READY-B", "RESULT-READY-B", "Comparable target result B", "APPRAISAL-READY-B", "appraiser-b")
    app.dependency_overrides[get_current_actor] = lambda: Actor("synthesis-curator", "curator")
    response = client.post("/biological-network/evidence-synthesis/readiness", json={
        "assessment_id": "SYNTHESIS-READY-01", "result_ids": ["RESULT-READY-A", "RESULT-READY-B"],
    })
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["readiness_status"] == "candidate_for_human_synthesis_review"
    assert body["report"]["eligible_for_human_synthesis_review"] is True
    assert body["report"]["pooled_estimate"] is None
    assert body["report"]["meta_analysis_performed"] is False
    fetched = client.get("/biological-network/evidence-synthesis/readiness/SYNTHESIS-READY-01")
    assert fetched.status_code == 200
    assert fetched.json()["report_digest_valid"] is True


def test_synthesis_readiness_flags_outcome_unit_and_timepoint_mismatches(client):
    _setup_evidence(client, "SYNTH-MISMATCH-A")
    _setup_evidence(client, "SYNTH-MISMATCH-B")
    _create_result(client, "SYNTH-MISMATCH-A", "RESULT-MISMATCH-A", "Result A")
    _create_result(client, "SYNTH-MISMATCH-B", "RESULT-MISMATCH-B", "Result B",
                   outcome_ontology_code="OUTCOME-002", unit="mmol/L", timepoint_value=24,
                   timepoint_label="24-week follow-up")
    app.dependency_overrides[get_current_actor] = lambda: Actor("synthesis-curator-2", "curator")
    response = client.post("/biological-network/evidence-synthesis/readiness", json={
        "assessment_id": "SYNTHESIS-MISMATCH-01", "result_ids": ["RESULT-MISMATCH-A", "RESULT-MISMATCH-B"],
    })
    assert response.status_code == 201, response.text
    report = response.json()["report"]
    assert report["readiness_status"] == "not_comparable"
    codes = {item["code"] for item in report["blockers"]}
    assert {"mismatch_outcome_concept", "mismatch_unit", "mismatch_timepoint"}.issubset(codes)
    assert report["pooled_estimate"] is None


def test_not_estimated_results_are_not_candidates_for_synthesis(client):
    _setup_evidence(client, "SYNTH-NOEST-A")
    _setup_evidence(client, "SYNTH-NOEST-B")
    _create_result(client, "SYNTH-NOEST-A", "RESULT-NOEST-A", "No estimate A", effect_measure="not_estimated",
                   estimate=None, standard_error=None, ci_lower=None, ci_upper=None, ci_level=None, p_value=None)
    _create_result(client, "SYNTH-NOEST-B", "RESULT-NOEST-B", "No estimate B", effect_measure="not_estimated",
                   estimate=None, standard_error=None, ci_lower=None, ci_upper=None, ci_level=None, p_value=None)
    app.dependency_overrides[get_current_actor] = lambda: Actor("synthesis-curator-3", "curator")
    response = client.post("/biological-network/evidence-synthesis/readiness", json={
        "assessment_id": "SYNTHESIS-NOEST-01", "result_ids": ["RESULT-NOEST-A", "RESULT-NOEST-B"],
    })
    assert response.status_code == 201, response.text
    assert response.json()["readiness_status"] == "insufficient_information"


def test_readiness_rejects_duplicate_or_missing_result_ids(client):
    app.dependency_overrides[get_current_actor] = lambda: Actor("synthesis-curator-4", "curator")
    duplicate = client.post("/biological-network/evidence-synthesis/readiness", json={
        "assessment_id": "SYNTHESIS-DUP", "result_ids": ["RESULT-X", "RESULT-X"],
    })
    assert duplicate.status_code == 422
    missing = client.post("/biological-network/evidence-synthesis/readiness", json={
        "assessment_id": "SYNTHESIS-MISSING", "result_ids": ["RESULT-X", "RESULT-Y"],
    })
    assert missing.status_code == 404


def test_appending_context_invalidates_result_input_digest_without_mutating_result(client):
    _setup_evidence(client, "SYNTH-CONTEXT-DRIFT")
    created = _create_result(client, "SYNTH-CONTEXT-DRIFT", "RESULT-CONTEXT-DRIFT", "Result before context change")
    _create_result(client, "SYNTH-CONTEXT-DRIFT", "RESULT-CONTEXT-DRIFT-2", "Second result before context change")
    assert created["input_digest_valid"] is True
    app.dependency_overrides[get_current_actor] = lambda: Actor("context-curator", "curator")
    context = client.post("/biological-network/evidence/SYNTH-CONTEXT-DRIFT/contexts", json={
        "context_id": "CONTEXT-DRIFT-01", "study_population": "in_vivo",
        "temporal_design": "longitudinal", "timepoint_label": "week 12",
        "timepoint_order": 1, "time_from_baseline": 12, "time_unit": "week",
    })
    assert context.status_code == 201, context.text
    fetched = client.get("/biological-network/evidence-results/RESULT-CONTEXT-DRIFT")
    assert fetched.status_code == 200
    assert fetched.json()["input_digest_valid"] is False
    app.dependency_overrides[get_current_actor] = lambda: Actor("context-curator-2", "curator")
    readiness = client.post("/biological-network/evidence-synthesis/readiness", json={
        "assessment_id": "SYNTHESIS-STALE-RESULT", "result_ids": ["RESULT-CONTEXT-DRIFT", "RESULT-CONTEXT-DRIFT-2"],
    })
    assert readiness.status_code == 409
