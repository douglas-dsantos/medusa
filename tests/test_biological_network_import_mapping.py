from fastapi.testclient import TestClient

from medusa.api.main import app
from medusa.security import Actor, get_current_actor


def _stage(client: TestClient):
    payload = {
        "import_id": "IMPORT-MAP-001",
        "source_catalog": "generic",
        "source_release": "fixture-1",
        "data_format": "json",
        "mapping_profile": {"source_identifier_path": "accession", "label_path": "label", "identifier_namespace": "generic"},
        "staged_records": [
            {"accession": "SRC:GENE-001", "label": "Synthetic regulator", "kind": "gene"}
        ],
        "notes": "Synthetic mapping fixture; no external catalog was queried.",
    }
    response = client.post("/biological-network/imports", json=payload)
    assert response.status_code == 201, response.text
    return payload


def test_mapping_suggestions_are_non_mutating(client):
    _stage(client)
    response = client.get("/biological-network/imports/IMPORT-MAP-001/mapping-suggestions")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["suggestions"][0]["status"] == "unmatched"
    assert data["registry_mutated"] is False
    assert client.get("/biological-network/nodes").json() == []


def test_import_mapping_requires_independent_review_and_creates_lineage(client):
    _stage(client)
    mapping = {
        "mapping_id": "MAP-NEW-NODE-001",
        "record_index": 0,
        "source_identifier": "SRC:GENE-001",
        "canonical_entity_type": "node",
        "mapping_status": "new",
        "mapping_strategy": "manual",
        "proposed_payload": {
            "node_id": "CANONICAL-GENE-001",
            "label": "Synthetic regulator",
            "node_type": "gene",
            "organism_code": "synthetic_fixture",
            "identifiers": [{"namespace": "generic", "value": "SRC:GENE-001"}],
            "description": "Synthetic test node only.",
            "synthetic": True,
        },
    }
    created = client.post("/biological-network/imports/IMPORT-MAP-001/mappings", json=mapping)
    assert created.status_code == 201, created.text
    assert created.json()["review_status"] == "pending"
    assert client.get("/biological-network/nodes").json() == []

    denied = client.post("/biological-network/import-mappings/MAP-NEW-NODE-001/reviews", json={
        "review_id": "MAP-REVIEW-SELF", "decision": "approve", "rationale": "Self-review should be blocked."
    })
    assert denied.status_code == 403
    self_license = client.post("/biological-network/imports/IMPORT-MAP-001/license-reviews", json={
        "review_id": "LICENSE-REVIEW-SELF", "decision": "approved_for_ingestion",
        "license_name": "Synthetic test terms", "license_reference": "https://example.org/synthetic-terms",
        "terms_checked": True, "ingestion_permitted": True,
        "notes": "Self-review should be blocked."
    })
    assert self_license.status_code == 403

    app.dependency_overrides[get_current_actor] = lambda: Actor("independent-curator", "curator")
    approved = client.post("/biological-network/import-mappings/MAP-NEW-NODE-001/reviews", json={
        "review_id": "MAP-REVIEW-APPROVE", "decision": "approve", "rationale": "Mapping is internally consistent for this synthetic fixture."
    })
    assert approved.status_code == 201, approved.text
    blocked_without_license = client.post("/biological-network/imports/IMPORT-MAP-001/promote", json={
        "promotion_id": "PROMOTION-BEFORE-LICENSE", "mapping_ids": ["MAP-NEW-NODE-001"]
    })
    assert blocked_without_license.status_code == 409
    gate = client.post("/biological-network/imports/IMPORT-MAP-001/license-reviews", json={
        "review_id": "LICENSE-REVIEW-001", "decision": "approved_for_ingestion",
        "license_name": "Synthetic test terms", "license_reference": "https://example.org/synthetic-terms",
        "terms_checked": True, "ingestion_permitted": True, "redistribution_allowed": False,
        "derivative_allowed": False, "attribution_required": False,
        "notes": "Synthetic fixture only; no real source license is represented."
    })
    assert gate.status_code == 201, gate.text

    promoted = client.post("/biological-network/imports/IMPORT-MAP-001/promote", json={
        "promotion_id": "PROMOTION-001", "mapping_ids": ["MAP-NEW-NODE-001"]
    })
    assert promoted.status_code == 201, promoted.text
    assert promoted.json()["promoted_count"] == 1
    assert promoted.json()["registry_mutated"] is True
    node = client.get("/biological-network/nodes/CANONICAL-GENE-001")
    assert node.status_code == 200
    lineage = client.get("/biological-network/provenance/node/CANONICAL-GENE-001")
    assert lineage.status_code == 200
    assert lineage.json()["lineage_count"] == 1
    assert lineage.json()["lineage"][0]["source_catalog"] == "generic"
    assert lineage.json()["lineage"][0]["license_review_id"] == "LICENSE-REVIEW-001"
    batch_state = client.get("/biological-network/imports/IMPORT-MAP-001").json()
    assert batch_state["status"] == "promoted"
    assert batch_state["license_review_status"] == "approved_for_ingestion"

    duplicate = client.post("/biological-network/imports/IMPORT-MAP-001/promote", json={
        "promotion_id": "PROMOTION-002", "mapping_ids": ["MAP-NEW-NODE-001"]
    })
    assert duplicate.status_code == 409


def test_ambiguous_mapping_cannot_be_approved(client):
    _stage(client)
    mapping = client.post("/biological-network/imports/IMPORT-MAP-001/mappings", json={
        "mapping_id": "MAP-AMB-001", "record_index": 0, "source_identifier": "SRC:GENE-001",
        "canonical_entity_type": "node", "mapping_status": "ambiguous", "mapping_strategy": "label_candidate",
    })
    assert mapping.status_code == 201, mapping.text
    app.dependency_overrides[get_current_actor] = lambda: Actor("curator-ambiguous-test", "curator")
    response = client.post("/biological-network/import-mappings/MAP-AMB-001/reviews", json={
        "review_id": "MAP-AMB-REVIEW", "decision": "approve", "rationale": "Cannot approve an ambiguous candidate."
    })
    assert response.status_code == 422


def test_node_edge_and_evidence_can_be_promoted_in_dependency_order(client):
    staged = client.post("/biological-network/imports", json={
        "import_id": "IMPORT-COMPOUND-001", "source_catalog": "generic", "source_release": "fixture-2",
        "data_format": "json", "staged_records": [
            {"accession": "SRC:A"}, {"accession": "SRC:B"}, {"accession": "SRC:EDGE"}, {"accession": "SRC:EVIDENCE"}
        ],
    })
    assert staged.status_code == 201, staged.text
    proposals = [
        {"mapping_id": "MAP-C-A", "record_index": 0, "source_identifier": "SRC:A", "canonical_entity_type": "node", "mapping_status": "new", "mapping_strategy": "manual", "proposed_payload": {"node_id": "CAN-A", "label": "Synthetic A", "node_type": "protein", "organism_code": "synthetic", "synthetic": True}},
        {"mapping_id": "MAP-C-B", "record_index": 1, "source_identifier": "SRC:B", "canonical_entity_type": "node", "mapping_status": "new", "mapping_strategy": "manual", "proposed_payload": {"node_id": "CAN-B", "label": "Synthetic B", "node_type": "protein", "organism_code": "synthetic", "synthetic": True}},
        {"mapping_id": "MAP-C-EDGE", "record_index": 2, "source_identifier": "SRC:EDGE", "canonical_entity_type": "edge", "mapping_status": "new", "mapping_strategy": "manual", "proposed_payload": {"edge_id": "CAN-EDGE", "source_node_id": "CAN-A", "target_node_id": "CAN-B", "relation_type": "physical_interaction", "evidence_class": "curated_database", "causal_status": "observed_interaction", "source_type": "database_id", "source_reference": "synthetic-fixture-edge"}},
        {"mapping_id": "MAP-C-EVIDENCE", "record_index": 3, "source_identifier": "SRC:EVIDENCE", "canonical_entity_type": "evidence", "mapping_status": "new", "mapping_strategy": "manual", "proposed_payload": {"edge_id": "CAN-EDGE", "evidence_id": "CAN-EVIDENCE", "source_type": "database_id", "source_reference": "synthetic-fixture-evidence", "evidence_class": "curated_database", "evidence_direction": "supports", "evidence_level": "E1", "limitations": ["Synthetic software test only"]}},
    ]
    for proposal in proposals:
        response = client.post("/biological-network/imports/IMPORT-COMPOUND-001/mappings", json=proposal)
        assert response.status_code == 201, response.text

    app.dependency_overrides[get_current_actor] = lambda: Actor("curator-compound", "curator")
    gate = client.post("/biological-network/imports/IMPORT-COMPOUND-001/license-reviews", json={
        "review_id": "LICENSE-COMPOUND-001", "decision": "approved_for_ingestion",
        "license_name": "Synthetic test terms", "license_reference": "https://example.org/synthetic-terms",
        "terms_checked": True, "ingestion_permitted": True, "redistribution_allowed": False,
        "derivative_allowed": False, "attribution_required": False,
        "notes": "Synthetic fixture only; not a real licence assessment."
    })
    assert gate.status_code == 201, gate.text
    for index, proposal in enumerate(proposals):
        response = client.post(f"/biological-network/import-mappings/{proposal['mapping_id']}/reviews", json={
            "review_id": f"REVIEW-C-{index}", "decision": "approve", "rationale": "Synthetic dependency-order validation."
        })
        assert response.status_code == 201, response.text
    promoted = client.post("/biological-network/imports/IMPORT-COMPOUND-001/promote", json={
        "promotion_id": "PROMOTION-COMPOUND-001", "mapping_ids": [p["mapping_id"] for p in proposals]
    })
    assert promoted.status_code == 201, promoted.text
    assert promoted.json()["promoted_count"] == 4
    assert client.get("/biological-network/edges/CAN-EDGE").status_code == 200
    assert client.get("/biological-network/edges/CAN-EDGE/evidence").json()["evidence"][0]["evidence_id"] == "CAN-EVIDENCE"
    for entity_type, entity_id in (("node", "CAN-A"), ("node", "CAN-B"), ("edge", "CAN-EDGE"), ("evidence", "CAN-EVIDENCE")):
        response = client.get(f"/biological-network/provenance/{entity_type}/{entity_id}")
        assert response.status_code == 200
        assert response.json()["lineage_count"] == 1
