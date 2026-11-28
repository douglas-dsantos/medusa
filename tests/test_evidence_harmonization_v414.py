from __future__ import annotations

from fastapi.testclient import TestClient

import medusa.api.main as main
from medusa.security import Actor, get_current_actor


def _role(role: str, username: str):
    main.app.dependency_overrides[get_current_actor] = lambda: Actor(username, role)


def _setup_evidence(client: TestClient, evidence_id: str = "EVID-V414-001"):
    _role("researcher", "v414-evidence-author")
    for node_id, domain in (("NODE-V414-A", "DOM-001"), ("NODE-V414-B", "DOM-002")):
        resp = client.post("/biological-network/nodes", json={
            "node_id": node_id, "label": node_id, "node_type": "process",
            "organism_code": "synthetic", "domain_codes": [domain],
            "description": "Synthetic software-test node only.", "synthetic": True,
        })
        assert resp.status_code == 201, resp.text
    edge = client.post("/biological-network/edges", json={
        "edge_id": "EDGE-V414", "source_node_id": "NODE-V414-A",
        "target_node_id": "NODE-V414-B", "relation_type": "association",
        "evidence_class": "literature", "causal_status": "association_only",
        "source_type": "internal_reference", "source_reference": "SYNTHETIC-V414-EDGE",
        "evidence_note": "Synthetic testing relation; no biological assertion.",
    })
    assert edge.status_code == 201, edge.text
    evidence = client.post("/biological-network/edges/EDGE-V414/evidence", json={
        "evidence_id": evidence_id, "source_type": "internal_reference",
        "source_reference": f"SYNTHETIC-{evidence_id}", "evidence_class": "literature",
        "evidence_direction": "unclear", "evidence_level": "E1",
        "study_design": "observational", "claim_scope": "statistical_association",
        "domain_codes": ["DOM-001", "DOM-002"], "mechanism_codes": ["AGE-07"],
        "study_context": {"context": "synthetic software test only"},
        "limitations": ["No biological inference; synthetic software test."],
    })
    assert evidence.status_code == 201, evidence.text
    return evidence_id


def _create_flow(client: TestClient, evidence_id: str, flow_id: str = "FLOW-V414-001"):
    _role("researcher", "v414-flow-author")
    response = client.post(f"/biological-network/evidence/{evidence_id}/cohort-flow", json={
        "flow_id": flow_id, "cohort_code": f"COHORT-{flow_id}",
        "temporal_design": "longitudinal", "screened_n": 120, "eligible_n": 110,
        "enrolled_n": 100, "baseline_n": 96, "followed_up_n": 90,
        "completed_n": 84, "analyzed_n": 80,
        "missingness_by_variable": {}, "missingness_mechanism": "not_reported",
        "denominator_notes": "Aggregate cohort counts from synthetic test fixture.",
    })
    assert response.status_code == 201, response.text
    return flow_id


def _signals():
    return {
        "sampling_frame": {"judgement": "some_concerns", "rationale": "Sampling frame is incompletely described in the synthetic test record."},
        "measurement_validity": {"judgement": "low_concern", "rationale": "Study record describes a pre-specified validated measurement for the synthetic example."},
        "randomization": {"judgement": "not_applicable", "rationale": "Not an interventional allocation design in this synthetic example.", "applicability_basis": "Observational design; allocation randomization is not applicable."},
        "missing_data_handling": {"judgement": "not_reported", "rationale": "The source record does not describe missing-data handling."},
    }


def test_ontology_release_registration_and_version_uniqueness(client):
    _role("curator", "v414-ontology-curator")
    payload = {
        "release_id": "REL-UBERON-2026-01", "ontology_code": "UBERON",
        "ontology_name": "Uberon synthetic test release", "release_version": "2026-01",
        "release_date": "2026-01-15", "source_uri": "https://example.org/uberon/releases/2026-01",
        "license_reference": "SYNTHETIC-TEST-LICENSE-RECORD",
        "source_content_digest": "a" * 64,
    }
    created = client.post("/biological-network/ontology-releases", json=payload)
    assert created.status_code == 201, created.text
    assert created.json()["release_digest_valid"] is True
    duplicate = client.post("/biological-network/ontology-releases", json={**payload, "release_id": "REL-UBERON-DUP"})
    assert duplicate.status_code == 409
    listing = client.get("/biological-network/ontology-releases?ontology_code=UBERON")
    assert listing.status_code == 200
    assert listing.json()["count"] == 1


def test_ontology_release_requires_https_source(client):
    _role("curator", "v414-release-curator")
    payload = {
        "release_id": "REL-INSECURE", "ontology_code": "TESTONTO",
        "ontology_name": "Synthetic ontology", "release_version": "1",
        "source_uri": "http://example.org/ontology", "license_reference": "SYNTHETIC-LICENSE",
    }
    response = client.post("/biological-network/ontology-releases", json=payload)
    assert response.status_code == 422


def test_accepted_mapping_can_be_bound_to_exact_ontology_release(client):
    _setup_evidence(client)
    _role("researcher", "v414-map-author")
    mapping = client.post("/biological-network/context-ontology-mappings", json={
        "mapping_id": "MAP-V414-UBERON", "mapping_kind": "tissue",
        "source_namespace": "TEST", "source_identifier": "LIVER", "source_label": "liver",
        "target_namespace": "UBERON", "target_identifier": "0002107", "target_label": "liver",
        "mapping_relation": "exact", "source_reference": "SYNTHETIC-MAPPING-REFERENCE",
    })
    assert mapping.status_code == 201, mapping.text
    _role("curator", "v414-map-reviewer")
    review = client.post("/biological-network/context-ontology-mappings/MAP-V414-UBERON/reviews", json={
        "decision": "accepted", "notes": "Independent synthetic mapping review for testing only."
    })
    assert review.status_code == 201, review.text
    release = client.post("/biological-network/ontology-releases", json={
        "release_id": "REL-UBERON-V414", "ontology_code": "UBERON",
        "ontology_name": "Uberon test snapshot", "release_version": "test-v1",
        "source_uri": "https://example.org/uberon/test-v1", "license_reference": "SYNTHETIC-LICENSE",
    })
    assert release.status_code == 201, release.text
    use = client.post("/biological-network/context-ontology-mappings/MAP-V414-UBERON/release-uses", json={
        "release_id": "REL-UBERON-V414", "use_notes": "Mapping reviewed against this synthetic release snapshot."
    })
    assert use.status_code == 201, use.text
    assert use.json()["mapping_digest"] == mapping.json()["mapping_digest"]
    listing = client.get("/biological-network/context-ontology-mappings/MAP-V414-UBERON/release-uses")
    assert listing.status_code == 200
    assert listing.json()["release_uses"][0]["mapping_digest_valid"] is True


def test_stage_details_preserve_denominators_and_warn_on_unit_mismatch(client):
    evidence_id = _setup_evidence(client)
    flow_id = _create_flow(client, evidence_id)
    _role("researcher", "v414-stage-author")
    first = client.post(f"/biological-network/cohort-flow/{flow_id}/stage-details", json={
        "stage_record_id": "STAGE-V414-BASELINE", "stage_code": "baseline",
        "stage_label": "Baseline assessed", "stage_order": 1, "stage_count": 96,
        "denominator": 100, "unit_of_analysis": "participants",
        "denominator_basis": "All enrolled participants were eligible for baseline assessment.",
    })
    assert first.status_code == 201, first.text
    assert first.json()["proportion_percent"] == 96.0
    second = client.post(f"/biological-network/cohort-flow/{flow_id}/stage-details", json={
        "stage_record_id": "STAGE-V414-CELLS", "stage_code": "other",
        "stage_label": "Cell specimens assayed", "stage_order": 2, "stage_count": 160,
        "denominator": 200, "unit_of_analysis": "specimens",
        "denominator_basis": "Specimen count from nested samples; not participant count.",
    })
    assert second.status_code == 201, second.text
    report = client.get(f"/biological-network/cohort-flow/{flow_id}/harmonized-report")
    assert report.status_code == 200
    body = report.json()
    assert body["summary"]["stage_detail_count"] == 2
    assert body["summary"]["stage_denominator_warning_count"] >= 1
    assert body["pooling_performed"] is False


def test_stage_detail_must_match_previously_reported_standard_flow_count(client):
    evidence_id = _setup_evidence(client)
    flow_id = _create_flow(client, evidence_id)
    _role("researcher", "v414-stage-mismatch")
    response = client.post(f"/biological-network/cohort-flow/{flow_id}/stage-details", json={
        "stage_record_id": "STAGE-V414-MISMATCH", "stage_code": "baseline",
        "stage_label": "Baseline", "stage_order": 1, "stage_count": 92,
        "denominator": 100, "unit_of_analysis": "participants",
        "denominator_basis": "Synthetic test denominator basis.",
    })
    assert response.status_code == 422


def test_visit_variable_missingness_requires_exact_denominator_and_reports_rate(client):
    evidence_id = _setup_evidence(client)
    flow_id = _create_flow(client, evidence_id)
    _role("researcher", "v414-missingness-author")
    invalid = client.post(f"/biological-network/cohort-flow/{flow_id}/visit-missingness", json={
        "missingness_id": "MISS-V414-BAD", "visit_code": "V2", "visit_label": "Month 6",
        "visit_order": 2, "time_from_baseline": 6, "time_unit": "month",
        "variable_code": "SYN_MARKER", "expected_n": 100, "observed_n": 91,
        "missing_n": 8, "missing_reason": "assay_failure",
        "denominator_basis": "Expected samples at this visit.",
    })
    assert invalid.status_code == 422
    valid = client.post(f"/biological-network/cohort-flow/{flow_id}/visit-missingness", json={
        "missingness_id": "MISS-V414-GOOD", "visit_code": "V2", "visit_label": "Month 6",
        "visit_order": 2, "time_from_baseline": 6, "time_unit": "month",
        "variable_code": "SYN_MARKER", "expected_n": 100, "observed_n": 90,
        "missing_n": 8, "not_assessed_n": 2, "missing_reason": "assay_failure",
        "denominator_basis": "Expected synthetic samples at this visit.",
    })
    assert valid.status_code == 201, valid.text
    assert valid.json()["missing_percent"] == 8.0
    assert valid.json()["not_assessed_percent"] == 2.0
    report = client.get(f"/biological-network/cohort-flow/{flow_id}/harmonized-report")
    assert report.status_code == 200
    assert report.json()["visit_level_missingness"][0]["record_digest_valid"] is True
    assert report.json()["missingness_inferred"] is False


def test_study_quality_signals_are_domain_specific_without_composite_score(client):
    evidence_id = _setup_evidence(client)
    _role("curator", "v414-quality-curator")
    response = client.post(f"/biological-network/evidence/{evidence_id}/study-quality-assessments", json={
        "assessment_id": "QUALITY-V414-001", "framework_version": "1.0.0",
        "signals": _signals(),
        "limitations": ["Synthetic software-test assessment only; not a validated risk-of-bias instrument."],
    })
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["assessment_status"] == "warning"
    assert body["composite_quality_score"] is None
    assert body["signal_counts"]["some_concerns"] == 1
    assert body["report_digest_valid"] is True
    read = client.get("/biological-network/study-quality-assessments/QUALITY-V414-001")
    assert read.status_code == 200
    assert read.json()["report_digest_valid"] is True


def test_study_quality_not_applicable_requires_basis_and_authorization(client):
    evidence_id = _setup_evidence(client)
    _role("curator", "v414-quality-validator")
    signals = _signals()
    signals["randomization"]["applicability_basis"] = ""
    response = client.post(f"/biological-network/evidence/{evidence_id}/study-quality-assessments", json={
        "assessment_id": "QUALITY-V414-INVALID", "signals": signals,
    })
    assert response.status_code == 422
    _role("researcher", "v414-quality-researcher")
    denied = client.post(f"/biological-network/evidence/{evidence_id}/study-quality-assessments", json={
        "assessment_id": "QUALITY-V414-DENIED", "signals": _signals(),
    })
    assert denied.status_code == 403


def test_cohort_comparability_report_includes_latest_quality_signal_summary(client):
    _setup_evidence(client, "EVID-V414-COMP-A")
    # Add a second evidence item on the same synthetic edge.
    _role("researcher", "v414-second-evidence")
    second = client.post("/biological-network/edges/EDGE-V414/evidence", json={
        "evidence_id": "EVID-V414-COMP-B", "source_type": "internal_reference",
        "source_reference": "SYNTHETIC-EVID-V414-COMP-B", "evidence_class": "literature",
        "evidence_direction": "unclear", "evidence_level": "E1",
        "study_design": "observational", "claim_scope": "statistical_association",
        "domain_codes": ["DOM-001"], "mechanism_codes": ["AGE-07"],
        "study_context": {"context": "synthetic software test only"},
        "limitations": ["No biological inference."],
    })
    assert second.status_code == 201, second.text
    _role("curator", "v414-quality-curator-2")
    q = client.post("/biological-network/evidence/EVID-V414-COMP-A/study-quality-assessments", json={
        "assessment_id": "QUALITY-V414-COMP-A", "signals": _signals(),
    })
    assert q.status_code == 201, q.text
    _role("curator", "v414-comparability-curator")
    report = client.post("/biological-network/cohort-comparability/assessments", json={
        "evidence_ids": ["EVID-V414-COMP-A", "EVID-V414-COMP-B"],
        "include_cohort_flow": False,
    })
    assert report.status_code == 201, report.text
    profiles = {x["evidence_id"]: x for x in report.json()["report"]["evidence_profiles"]}
    assert profiles["EVID-V414-COMP-A"]["latest_study_quality_signals"]["assessment_id"] == "QUALITY-V414-COMP-A"
    assert profiles["EVID-V414-COMP-B"]["latest_study_quality_signals"] is None
