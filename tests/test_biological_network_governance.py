import hashlib
import json

from fastapi.testclient import TestClient

from medusa.api.main import app
from medusa.security import Actor, get_current_actor


def _node(client: TestClient, node_id: str, domain: str = "DOM-001"):
    response = client.post("/biological-network/nodes", json={
        "node_id": node_id, "label": node_id, "node_type": "protein",
        "organism_code": "synthetic", "domain_codes": [domain], "synthetic": True,
    })
    assert response.status_code == 201, response.text


def _edge(client: TestClient, edge_id: str, source: str, target: str):
    response = client.post("/biological-network/edges", json={
        "edge_id": edge_id, "source_node_id": source, "target_node_id": target,
        "relation_type": "physical_interaction", "evidence_class": "literature",
        "causal_status": "observed_interaction", "source_type": "internal_reference",
        "source_reference": f"SYNTHETIC-{edge_id}",
    })
    assert response.status_code == 201, response.text


def _evidence(client: TestClient, edge_id: str, evidence_id: str, direction: str):
    response = client.post(f"/biological-network/edges/{edge_id}/evidence", json={
        "evidence_id": evidence_id, "source_type": "doi", "source_reference": f"10.1234/{evidence_id.lower()}",
        "evidence_class": "literature", "evidence_direction": direction,
        "evidence_level": "E2", "limitations": ["synthetic software-test record"],
    })
    assert response.status_code == 201, response.text


def test_evidence_review_requires_curator_and_independent_reviewer(client):
    _node(client, "REV-A"); _node(client, "REV-B")
    _edge(client, "REV-EDGE", "REV-A", "REV-B")
    _evidence(client, "REV-EDGE", "REV-EV1", "supports")
    denied = client.post("/biological-network/evidence/REV-EV1/reviews", json={
        "review_id": "REV-REVIEW-DENIED", "review_decision": "supports", "review_status": "accepted",
    })
    assert denied.status_code == 403

    app.dependency_overrides[get_current_actor] = lambda: Actor("independent-curator", "curator")
    _evidence(client, "REV-EDGE", "REV-EV-OWN", "unclear")
    own = client.post("/biological-network/evidence/REV-EV-OWN/reviews", json={
        "review_id": "REV-REVIEW-OWN", "review_decision": "supports", "review_status": "accepted",
    })
    assert own.status_code == 403

    # Add a second evidence item as a researcher, then return to independent curator.
    app.dependency_overrides[get_current_actor] = lambda: Actor("second-researcher", "researcher")
    _evidence(client, "REV-EDGE", "REV-EV2", "contradicts")
    app.dependency_overrides[get_current_actor] = lambda: Actor("independent-curator", "curator")
    accepted = client.post("/biological-network/evidence/REV-EV1/reviews", json={
        "review_id": "REV-REVIEW-1", "review_decision": "supports", "quality_assessment": "moderate",
        "review_status": "accepted", "notes": "Independent synthetic test review",
    })
    assert accepted.status_code == 201, accepted.text
    contradict = client.post("/biological-network/evidence/REV-EV2/reviews", json={
        "review_id": "REV-REVIEW-2", "review_decision": "contradicts", "quality_assessment": "low",
        "review_status": "accepted",
    })
    assert contradict.status_code == 201, contradict.text
    summary = client.get("/biological-network/edges/REV-EDGE/evidence").json()["review_summary"]
    assert summary["conflict_detected"] is True
    assert summary["accepted_supporting_evidence_count"] == 1
    assert summary["accepted_contradictory_evidence_count"] == 1


def test_network_versions_are_immutable_snapshots_and_diffable(client):
    _node(client, "VER-A", "DOM-001"); _node(client, "VER-B", "DOM-001")
    _edge(client, "VER-AB", "VER-A", "VER-B")
    _evidence(client, "VER-AB", "VER-EV1", "supports")
    created = client.post("/biological-network/networks", json={
        "network_id": "NET-SYNTH-01", "name": "Synthetic network",
        "description": "Versioning test only", "node_ids": ["VER-A", "VER-B"],
        "edge_ids": ["VER-AB"], "change_summary": "Initial test snapshot",
    })
    assert created.status_code == 201, created.text
    first = created.json()["initial_version"]
    assert first["version_number"] == 1
    assert [x["evidence_id"] for x in first["snapshot"]["evidence"]] == ["VER-EV1"]
    canonical = json.dumps(first["snapshot"], sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assert first["snapshot_digest"] == hashlib.sha256(canonical.encode()).hexdigest()

    _node(client, "VER-C", "DOM-002")
    _edge(client, "VER-AC", "VER-A", "VER-C")
    _evidence(client, "VER-AB", "VER-EV2", "contradicts")
    app.dependency_overrides[get_current_actor] = lambda: Actor("independent-version-reviewer", "curator")
    reviewed = client.post("/biological-network/evidence/VER-EV1/reviews", json={
        "review_id": "VER-REVIEW-1", "review_decision": "supports", "review_status": "accepted",
        "quality_assessment": "moderate", "notes": "Synthetic snapshot test review",
    })
    assert reviewed.status_code == 201, reviewed.text
    second = client.post("/biological-network/networks/NET-SYNTH-01/versions", json={
        "node_ids": ["VER-A", "VER-B", "VER-C"], "edge_ids": ["VER-AB", "VER-AC"],
        "change_summary": "Added a synthetic cross-domain node and edge",
    })
    assert second.status_code == 201, second.text
    diff = client.get("/biological-network/versions/compare", params={
        "base_version_id": first["network_version_id"],
        "target_version_id": second.json()["network_version_id"],
    }).json()
    assert diff["added_nodes"] == ["VER-C"]
    assert diff["added_edges"] == ["VER-AC"]
    assert diff["removed_nodes"] == []
    assert diff["added_evidence"] == ["VER-EV2"]
    assert diff["added_reviews"] == ["VER-REVIEW-1"]


def test_network_snapshot_rejects_edges_with_missing_endpoint(client):
    _node(client, "SNAP-A"); _node(client, "SNAP-B")
    _node(client, "SNAP-C")
    _edge(client, "SNAP-AC", "SNAP-A", "SNAP-C")
    response = client.post("/biological-network/networks", json={
        "network_id": "NET-BAD-SNAPSHOT", "name": "Invalid snapshot",
        "node_ids": ["SNAP-A", "SNAP-B"], "edge_ids": ["SNAP-AC"],
        "change_summary": "Must reject because endpoint C is excluded",
    })
    assert response.status_code == 422


def test_import_batch_is_staged_and_does_not_mutate_registry(client):
    payload = {
        "import_id": "IMPORT-TEST-01", "source_catalog": "reactome", "source_release": "test-release",
        "data_format": "json", "mapping_profile": {"source_id": "id", "target_label": "name"},
        "staged_records": [{"id": "R-HSA-SYN", "name": "Synthetic pathway", "record_kind": "pathway"}],
        "notes": "Synthetic test fixture; no live source fetch performed",
    }
    response = client.post("/biological-network/imports", json=payload)
    assert response.status_code == 201, response.text
    result = response.json()
    assert result["status"] == "staged_for_review"
    assert result["registry_mutated"] is False
    assert len(result["payload_digest"]) == 64
    assert client.get("/biological-network/nodes").json() == []
    detail = client.get("/biological-network/imports/IMPORT-TEST-01").json()
    assert detail["staged_records"] == payload["staged_records"]


def test_import_batch_rejects_personal_or_clinical_identifier_fields(client):
    response = client.post("/biological-network/imports", json={
        "import_id": "IMPORT-BAD-01", "source_catalog": "generic", "source_release": "1",
        "data_format": "json", "staged_records": [{"gene_id": "X", "patient_id": "P123"}],
    })
    assert response.status_code == 422
