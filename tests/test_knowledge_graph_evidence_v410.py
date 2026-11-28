from __future__ import annotations

from fastapi.testclient import TestClient

import medusa.api.main as main
from medusa.security import Actor, get_current_actor


def _role(role: str, username: str | None = None):
    main.app.dependency_overrides[get_current_actor] = lambda: Actor(username or f"kg-{role}", role)


def _create_edge(client: TestClient, *, edge_id: str = "EDGE-KG-001", causal_status: str = "association_only"):
    _role("researcher", "kg-researcher")
    for node_id, label in (("NODE-KG-A", "Synthetic node A"), ("NODE-KG-B", "Synthetic node B")):
        response = client.post("/biological-network/nodes", json={
            "node_id": node_id, "label": label, "node_type": "gene",
            "organism_code": "synthetic", "synthetic": True,
            "domain_codes": ["DOM-002"],
        })
        assert response.status_code == 201, response.text
    edge = client.post("/biological-network/edges", json={
        "edge_id": edge_id, "source_node_id": "NODE-KG-A", "target_node_id": "NODE-KG-B",
        "relation_type": "physical_interaction", "evidence_class": "experimental",
        "causal_status": causal_status, "source_type": "internal_reference",
        "source_reference": "SYNTHETIC-EDGE-SOURCE", "evidence_note": "Synthetic software test only.",
    })
    assert edge.status_code == 201, edge.text
    return edge.json()


def _create_evidence(client: TestClient, *, evidence_id: str, edge_id: str = "EDGE-KG-001", **overrides):
    payload = {
        "evidence_id": evidence_id, "source_type": "doi", "source_reference": "10.0000/synthetic-test",
        "evidence_class": "experimental", "evidence_direction": "supports", "evidence_level": "E1",
        "study_design": "observational", "claim_scope": "statistical_association",
        "study_context": {"population": "synthetic test", "purpose": "software validation"},
        "domain_codes": ["DOM-002"], "mechanism_codes": ["AGE-11"],
        "limitations": ["Synthetic example; not biological evidence."],
    }
    payload.update(overrides)
    response = client.post(f"/biological-network/edges/{edge_id}/evidence", json=payload)
    return response


def _review(client: TestClient, evidence_id: str, review_id: str, decision: str, *, username: str):
    _role("curator", username)
    response = client.post(f"/biological-network/evidence/{evidence_id}/reviews", json={
        "review_id": review_id, "review_decision": decision, "quality_assessment": "moderate",
        "review_status": "accepted", "notes": "Synthetic test curation decision.",
    })
    assert response.status_code == 201, response.text
    return response


def test_evidence_captures_study_design_claim_scope_domain_and_mechanism(client: TestClient):
    _create_edge(client)
    response = _create_evidence(client, evidence_id="EVID-KG-OBS-001")
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["study_design"] == "observational"
    assert body["claim_scope"] == "statistical_association"
    assert body["domain_codes"] == ["DOM-002"]
    assert body["mechanism_codes"] == ["AGE-11"]
    assert body["causal_inference_basis"] is None


def test_observational_evidence_cannot_be_labelled_causal_evidence(client: TestClient):
    _create_edge(client)
    response = _create_evidence(client, evidence_id="EVID-KG-BAD-001", claim_scope="causal_evidence",
                                causal_inference_basis="A sufficiently long rationale that should be rejected because the design is observational.")
    assert response.status_code == 422


def test_causal_evidence_requires_explicit_basis_and_eligible_design(client: TestClient):
    _create_edge(client)
    missing_basis = _create_evidence(client, evidence_id="EVID-KG-BAD-002", study_design="interventional_experimental",
                                     claim_scope="causal_evidence")
    assert missing_basis.status_code == 422
    valid = _create_evidence(client, evidence_id="EVID-KG-CAUSAL-001",
        study_design="interventional_experimental", claim_scope="causal_evidence",
        causal_inference_basis="Controlled intervention with temporal ordering and explicit scope limitations.")
    assert valid.status_code == 201, valid.text


def test_hypothesis_class_cannot_be_presented_as_causal_evidence(client: TestClient):
    _create_edge(client)
    response = _create_evidence(client, evidence_id="EVID-KG-HYP-CAUSAL", evidence_class="hypothesis",
        study_design="interventional_experimental", claim_scope="causal_evidence",
        causal_inference_basis="This is an untested hypothesis incorrectly labelled as causal evidence.")
    assert response.status_code == 422


def test_unknown_domain_and_mechanism_codes_are_rejected(client: TestClient):
    _create_edge(client)
    bad_domain = _create_evidence(client, evidence_id="EVID-KG-BAD-DOMAIN", domain_codes=["DOM-999"])
    assert bad_domain.status_code == 422
    bad_mechanism = _create_evidence(client, evidence_id="EVID-KG-BAD-MECH", mechanism_codes=["AGE-99"])
    assert bad_mechanism.status_code == 422


def test_knowledge_graph_assessment_flags_edges_without_evidence(client: TestClient):
    _create_edge(client)
    _role("curator", "kg-curator")
    response = client.post("/biological-network/knowledge-graph/assessments")
    assert response.status_code == 201, response.text
    report = response.json()["report"]
    assert report["summary"]["edge_count"] == 1
    assert report["summary"]["edges_without_evidence_count"] == 1
    assert response.json()["status"] == "warning"
    fetched = client.get(f"/biological-network/knowledge-graph/assessments/{response.json()['assessment_id']}")
    assert fetched.status_code == 200
    assert fetched.json()["report_digest_valid"] is True


def test_accepted_conflicting_reviews_remain_visible_as_conflict(client: TestClient):
    _create_edge(client)
    assert _create_evidence(client, evidence_id="EVID-KG-SUPPORT").status_code == 201
    assert _create_evidence(client, evidence_id="EVID-KG-CONTRA", evidence_direction="contradicts").status_code == 201
    _review(client, "EVID-KG-SUPPORT", "REVIEW-KG-SUPPORT", "supports", username="curator-a")
    _review(client, "EVID-KG-CONTRA", "REVIEW-KG-CONTRA", "contradicts", username="curator-b")
    _role("curator", "kg-assessor")
    response = client.post("/biological-network/knowledge-graph/assessments")
    assert response.status_code == 201, response.text
    report = response.json()["report"]
    assert report["summary"]["accepted_evidence_conflict_count"] == 1
    assert report["conflicting_evidence"][0]["edge_id"] == "EDGE-KG-001"
    assert "not a vote" in report["conflicting_evidence"][0]["interpretation"]


def test_causal_supported_edge_without_accepted_causal_evidence_is_flagged(client: TestClient):
    _create_edge(client, causal_status="causal_supported")
    assert _create_evidence(client, evidence_id="EVID-KG-OBS-CAUSAL").status_code == 201
    _review(client, "EVID-KG-OBS-CAUSAL", "REVIEW-KG-OBS-CAUSAL", "supports", username="curator-c")
    _role("curator", "kg-assessor")
    response = client.post("/biological-network/knowledge-graph/assessments")
    assert response.status_code == 201, response.text
    report = response.json()["report"]
    assert report["summary"]["causal_claim_gap_count"] == 1
    assert report["summary"]["observational_causal_concern_count"] == 1
    assert response.json()["status"] == "fail"


def test_causal_evidence_reviewed_as_contradicting_does_not_support_causal_claim(client: TestClient):
    _create_edge(client, causal_status="causal_supported")
    created = _create_evidence(client, evidence_id="EVID-KG-CAUSAL-CONTRA",
        study_design="interventional_experimental", claim_scope="causal_evidence",
        causal_inference_basis="Controlled intervention with temporal ordering and explicit scope limitations.")
    assert created.status_code == 201, created.text
    _review(client, "EVID-KG-CAUSAL-CONTRA", "REVIEW-KG-CAUSAL-CONTRA", "contradicts", username="curator-contra")
    _role("curator", "kg-assessor")
    response = client.post("/biological-network/knowledge-graph/assessments")
    assert response.status_code == 201, response.text
    assert response.json()["report"]["summary"]["causal_claim_gap_count"] == 1


def test_latest_needs_revision_review_supersedes_previous_accepted_review(client: TestClient):
    _create_edge(client)
    assert _create_evidence(client, evidence_id="EVID-KG-REVIEW-LATEST").status_code == 201
    _review(client, "EVID-KG-REVIEW-LATEST", "REVIEW-KG-REVIEW-ACCEPT", "supports", username="curator-one")
    _role("curator", "curator-two")
    response = client.post("/biological-network/evidence/EVID-KG-REVIEW-LATEST/reviews", json={
        "review_id": "REVIEW-KG-REVIEW-REVISION", "review_decision": "uncertain",
        "quality_assessment": "low", "review_status": "needs_revision", "notes": "Further review needed.",
    })
    assert response.status_code == 201, response.text
    _role("curator", "kg-assessor")
    assessment = client.post("/biological-network/knowledge-graph/assessments")
    assert assessment.status_code == 201, assessment.text
    assert assessment.json()["report"]["summary"]["edges_without_accepted_review_count"] == 1


def test_supported_causal_edge_requires_reviewed_causal_evidence_and_contracts(client: TestClient):
    _create_edge(client, causal_status="causal_supported")
    valid = _create_evidence(client, evidence_id="EVID-KG-CAUSAL-SUPPORTED",
        study_design="interventional_experimental", claim_scope="causal_evidence",
        causal_inference_basis="Controlled intervention with temporal ordering and explicit scope limitations.")
    assert valid.status_code == 201, valid.text
    _review(client, "EVID-KG-CAUSAL-SUPPORTED", "REVIEW-KG-CAUSAL-SUPPORTED", "supports", username="curator-d")

    _role("admin", "kg-admin")
    for resource_type, contract_id in (("network_edge", "CONTRACT-KG-EDGE-001"), ("evidence", "CONTRACT-KG-EVIDENCE-001")):
        created = client.post("/governance/data-contracts", json={
            "contract_id": contract_id, "resource_type": resource_type, "contract_version": "1.0.0",
            "status": "active", "required_fields": [], "field_types": {},
            "classification_allowlist": ["synthetic", "public_authorized", "restricted_pseudonymized"],
            "provenance_required": False, "description": "Synthetic knowledge graph contract test.",
        })
        assert created.status_code == 201, created.text

    _role("curator", "kg-classifier")
    for resource_type, resource_id, classification_id in (
        ("network_edge", "EDGE-KG-001", "CLASS-KG-EDGE-001"),
        ("evidence", "EVID-KG-CAUSAL-SUPPORTED", "CLASS-KG-EVIDENCE-001"),
    ):
        classified = client.post("/governance/classifications", json={
            "classification_id": classification_id, "resource_type": resource_type,
            "resource_id": resource_id, "classification": "synthetic", "access_status": "approved",
            "basis": "synthetic_test", "rationale": "Synthetic evidence created only for software tests.",
        })
        assert classified.status_code == 201, classified.text

    _role("curator", "kg-assessor")
    response = client.post("/biological-network/knowledge-graph/assessments")
    assert response.status_code == 201, response.text
    report = response.json()["report"]
    assert report["summary"]["causal_claim_gap_count"] == 0
    assert report["contracts"]["evidence"]["status"] == "pass"
    assert report["contracts"]["network_edge"]["status"] == "pass"
    assert response.json()["status"] == "pass"


def test_edge_scientific_evidence_summary_distinguishes_claim_scopes(client: TestClient):
    _create_edge(client)
    assert _create_evidence(client, evidence_id="EVID-KG-SUMMARY-1").status_code == 201
    _review(client, "EVID-KG-SUMMARY-1", "REVIEW-KG-SUMMARY-1", "supports", username="curator-summary")
    response = client.get("/biological-network/edges/EDGE-KG-001/scientific-evidence-summary")
    assert response.status_code == 200
    body = response.json()
    assert body["evidence_by_claim_scope"]["statistical_association"] == 1
    assert body["causal_status_consistency"] == "not_established_by_current_reviewed_evidence"


def test_contract_list_exposes_evidence_and_edge_contract_types(client: TestClient):
    response = client.get("/biological-network/knowledge-graph/contracts")
    assert response.status_code == 200
    assert response.json()["required_resource_types"] == ["network_edge", "evidence"]


def test_knowledge_graph_assessment_role_restrictions(client: TestClient):
    assert client.post("/biological-network/knowledge-graph/assessments").status_code == 403
    assert client.get("/biological-network/knowledge-graph/contracts").status_code == 200


def test_knowledge_graph_evidence_filters_by_domain_mechanism_and_claim_scope(client: TestClient):
    _create_edge(client)
    assert _create_evidence(client, evidence_id="EVID-KG-FILTER-001").status_code == 201
    response = client.get("/biological-network/knowledge-graph/evidence?domain_code=DOM-002&mechanism_code=AGE-11&claim_scope=statistical_association")
    assert response.status_code == 200, response.text
    assert response.json()["count"] == 1
    assert response.json()["items"][0]["evidence_id"] == "EVID-KG-FILTER-001"
