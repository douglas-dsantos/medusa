from fastapi.testclient import TestClient

import medusa.api.main as main
from medusa.security import Actor, get_current_actor


def _role(role: str, username: str | None = None):
    main.app.dependency_overrides[get_current_actor] = lambda: Actor(username or f"v411-{role}", role)


def _edge(client: TestClient, edge_id="EDGE-V411-001", relation_type="organ_cross_talk"):
    _role("researcher", "v411-researcher")
    for node_id, domain_code in (("NODE-V411-SOURCE", "DOM-001"), ("NODE-V411-TARGET", "DOM-002")):
        response = client.post("/biological-network/nodes", json={
            "node_id": node_id, "label": node_id, "node_type": "process",
            "organism_code": "synthetic", "domain_codes": [domain_code],
            "description": "Synthetic software test node only.", "synthetic": True,
        })
        assert response.status_code == 201, response.text
    response = client.post("/biological-network/edges", json={
        "edge_id": edge_id, "source_node_id": "NODE-V411-SOURCE",
        "target_node_id": "NODE-V411-TARGET", "relation_type": relation_type,
        "evidence_class": "literature", "causal_status": "unknown",
        "source_type": "internal_reference", "source_reference": "SYNTHETIC-V411-EDGE",
        "evidence_note": "Synthetic edge for API test only.",
    })
    assert response.status_code == 201, response.text
    return response.json()


def _evidence(client, evidence_id, edge_id="EDGE-V411-001", direction="supports"):
    response = client.post(f"/biological-network/edges/{edge_id}/evidence", json={
        "evidence_id": evidence_id, "source_type": "internal_reference",
        "source_reference": f"SYNTHETIC-{evidence_id}", "evidence_class": "literature",
        "evidence_direction": direction, "evidence_level": "E1",
        "study_design": "observational", "claim_scope": "statistical_association",
        "domain_codes": ["DOM-001", "DOM-002"], "mechanism_codes": ["AGE-07"],
        "study_context": {"context": "synthetic software test only"},
        "limitations": ["This synthetic record is not biological evidence."],
    })
    assert response.status_code == 201, response.text
    return response


def _review(client, evidence_id, review_id, decision):
    _role("curator", f"v411-reviewer-{review_id}")
    response = client.post(f"/biological-network/evidence/{evidence_id}/reviews", json={
        "review_id": review_id, "review_decision": decision,
        "quality_assessment": "moderate", "review_status": "accepted",
        "notes": "Synthetic review used only for software tests.",
    })
    assert response.status_code == 201, response.text
    return response


def _candidate_payload(candidate_id="CAND-V411-001"):
    return {
        "candidate_id": candidate_id, "edge_id": "EDGE-V411-001",
        "mechanism_code": "AGE-07", "source_domain_code": "DOM-001",
        "target_domain_code": "DOM-002",
        "hypothesis_statement": "Hypothesis: this synthetic cross-domain edge may represent a context-dependent relationship to be examined in future model design.",
        "limitations": ["Synthetic software example; no biological inference is supported."],
    }


def test_mechanism_map_groups_edges_and_reviewed_evidence(client):
    _edge(client)
    _evidence(client, "EVID-V411-001")
    response = client.get("/biological-network/mechanism-maps?scope_type=mechanism&mechanism_codes=AGE-07")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["summary"]["edge_count"] == 1
    assert body["edges"][0]["context_classification"] == "registered_cross_organ_edge"
    assert body["edges"][0]["evidence"][0]["claim_scope"] == "statistical_association"
    assert "by themselves prove organ-to-organ" in body["interpretation"]


def test_cross_domain_edge_is_not_automatically_labelled_organ_cross_talk(client):
    _edge(client, relation_type="association")
    response = client.get("/biological-network/mechanism-maps?scope_type=cross_domain&domain_codes=DOM-001&domain_codes=DOM-002")
    assert response.status_code == 200, response.text
    assert response.json()["edges"][0]["context_classification"] == "cross_domain_edge"
    assert response.json()["summary"]["registered_cross_organ_edge_count"] == 0


def test_cross_organ_context_can_filter_by_one_domain(client):
    _edge(client)
    response = client.get("/biological-network/cross-organ-context?source_domain_code=DOM-001")
    assert response.status_code == 200, response.text
    assert len(response.json()["edges"]) == 1


def test_mechanism_map_snapshot_is_immutable_and_digest_valid(client):
    _edge(client)
    _evidence(client, "EVID-V411-SNAPSHOT")
    _role("curator", "v411-snapshot-curator")
    response = client.post("/biological-network/mechanism-maps/snapshots", json={
        "scope_type": "mechanism", "mechanism_codes": ["AGE-07"], "limit": 100,
    })
    assert response.status_code == 201, response.text
    body = response.json()
    fetched = client.get(f"/biological-network/mechanism-maps/snapshots/{body['snapshot_id']}")
    assert fetched.status_code == 200
    assert fetched.json()["snapshot_digest_valid"] is True
    assert fetched.json()["immutable"] is True


def test_candidate_without_accepted_review_requires_more_evidence(client):
    _edge(client)
    _evidence(client, "EVID-V411-UNREVIEWED")
    response = client.post("/biological-network/mechanistic-hypothesis-candidates", json=_candidate_payload())
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["candidate_status"] == "requires_more_evidence"
    assert body["model_execution_status"] == "not_executable"
    assert len(body["missing_requirements"]) >= 8
    fetched = client.get("/biological-network/mechanistic-hypothesis-candidates/CAND-V411-001")
    assert fetched.status_code == 200
    assert fetched.json()["input_digest_valid"] is True


def test_candidate_can_be_eligible_for_model_design_review_without_becoming_causal(client):
    _edge(client)
    _evidence(client, "EVID-V411-SUPPORT")
    _review(client, "EVID-V411-SUPPORT", "REVIEW-V411-SUPPORT", "supports")
    response = client.post("/biological-network/mechanistic-hypothesis-candidates", json=_candidate_payload("CAND-V411-SUPPORT"))
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["candidate_status"] == "eligible_for_model_design_review"
    assert body["model_execution_status"] == "not_executable"
    assert "causal" not in body["candidate_status"]


def test_accepted_support_and_contradiction_block_candidate(client):
    _edge(client)
    _evidence(client, "EVID-V411-SUPPORT", direction="supports")
    _evidence(client, "EVID-V411-CONTRA", direction="contradicts")
    _review(client, "EVID-V411-SUPPORT", "REVIEW-V411-SUPPORT-2", "supports")
    _review(client, "EVID-V411-CONTRA", "REVIEW-V411-CONTRA-2", "contradicts")
    response = client.post("/biological-network/mechanistic-hypothesis-candidates", json=_candidate_payload("CAND-V411-CONFLICT"))
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["candidate_status"] == "blocked_conflicting_evidence"
    assert len(body["supporting_evidence_ids"]) == 1
    assert len(body["contradictory_evidence_ids"]) == 1


def test_candidate_rejects_domain_not_registered_on_endpoint(client):
    _edge(client)
    _evidence(client, "EVID-V411-WRONG-DOMAIN")
    payload = _candidate_payload("CAND-V411-WRONG-DOMAIN")
    payload["source_domain_code"] = "DOM-003"
    response = client.post("/biological-network/mechanistic-hypothesis-candidates", json=payload)
    assert response.status_code == 422


def test_map_filter_rejects_unknown_mechanism(client):
    response = client.get("/biological-network/mechanism-maps?scope_type=mechanism&mechanism_codes=AGE-99")
    assert response.status_code == 422


def test_snapshot_creation_requires_curator(client):
    response = client.post("/biological-network/mechanism-maps/snapshots", json={"scope_type": "combined"})
    assert response.status_code == 403


def test_candidate_creation_requires_researcher_or_curator(client):
    _role("viewer", "v411-viewer")
    response = client.post("/biological-network/mechanistic-hypothesis-candidates", json=_candidate_payload())
    assert response.status_code == 403
