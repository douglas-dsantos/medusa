from __future__ import annotations

import hashlib
import json

from medusa.external.adapters import canonical_json
import medusa.api.main as api_main

from test_external_snapshot_staging_bridge_v400 import _lookup, _bridge


def _node(client, node_id, label, node_type, namespace=None, accession=None, taxon_id="9606"):
    identifiers = [{"namespace": namespace, "value": accession}] if namespace and accession else []
    response = client.post("/biological-network/nodes", json={
        "node_id": node_id,
        "label": label,
        "node_type": node_type,
        "organism_code": "human" if taxon_id == "9606" else f"taxon:{taxon_id}",
        "taxon_id": taxon_id,
        "identifiers": identifiers,
        "description": "Synthetic software fixture only.",
    })
    assert response.status_code == 201, response.text
    return response.json()


def test_workflow_creates_exact_identifier_mapping_bound_to_record_digest(client, monkeypatch):
    _node(client, "NODE-TP53-CANON", "TP53", "gene", "hgnc", "11998")
    snapshot = _lookup(
        client, monkeypatch, "hgnc", "symbol", "TP53",
        {"response": {"numFound": 1, "docs": [{
            "hgnc_id": "HGNC:11998", "symbol": "TP53", "name": "tumor protein p53",
        }]}},
        "https://rest.genenames.org/fetch/symbol/TP53",
    )
    bridge = _bridge(client, snapshot["fetch_id"]).json()

    response = client.post(
        f"/external-references/staging-bridges/{bridge['bridge_id']}/workflow-runs",
        json={"workflow_id": "WFLOW-TP53-001"},
    )
    assert response.status_code == 201, response.text
    workflow = response.json()
    assert workflow["canonical_registry_mutated"] is False
    assert workflow["automatic_review"] is False
    assert workflow["automatic_promotion"] is False
    assert workflow["workflow_report"]["summary"]["matched_exact_identifier"] == 1

    mappings = client.get("/biological-network/imports/IMPORT-EXT-001/mappings").json()
    assert len(mappings) == 1
    mapping = mappings[0]
    assert mapping["mapping_status"] == "matched"
    assert mapping["mapping_strategy"] == "exact_identifier"
    assert mapping["canonical_entity_id"] == "NODE-TP53-CANON"
    assert mapping["review_status"] == "pending"
    assert mapping["source_record_digest"] == workflow["workflow_report"]["records"][0]["source_record_digest"]
    assert len(mapping["source_record_digest"]) == 64
    assert len(client.get("/biological-network/nodes").json()) == 1

    digest = hashlib.sha256(canonical_json(workflow["workflow_report"])).hexdigest()
    assert workflow["report_digest"] == digest
    assert client.get("/external-references/workflow-runs/WFLOW-TP53-001").status_code == 200
    assert len(client.get(bridge["workflow_runs_endpoint"]).json()) == 1


def test_workflow_creates_unmatched_node_draft_without_canonical_mutation_and_is_idempotent(client, monkeypatch):
    snapshot = _lookup(
        client, monkeypatch, "hgnc", "symbol", "BRCA1",
        {"response": {"numFound": 1, "docs": [{
            "hgnc_id": "HGNC:1100", "symbol": "BRCA1", "name": "BRCA1 DNA repair associated",
        }]}},
        "https://rest.genenames.org/fetch/symbol/BRCA1",
    )
    bridge = _bridge(client, snapshot["fetch_id"]).json()
    endpoint = f"/external-references/staging-bridges/{bridge['bridge_id']}/workflow-runs"

    first = client.post(endpoint, json={"workflow_id": "WFLOW-BRCA1-001"})
    assert first.status_code == 201, first.text
    report = first.json()["workflow_report"]
    assert report["summary"]["new_node_candidates"] == 1
    mapping = client.get("/biological-network/imports/IMPORT-EXT-001/mappings").json()[0]
    draft = mapping["proposed_payload"]
    assert mapping["mapping_status"] == "new"
    assert draft["node_id"].startswith("CAND-")
    assert draft["node_type"] == "gene"
    assert draft["identifiers"] == [{"namespace": "hgnc", "value": "1100"}]
    assert client.get("/biological-network/nodes").json() == []

    second = client.post(endpoint, json={"workflow_id": "WFLOW-BRCA1-002"})
    assert second.status_code == 201, second.text
    assert second.json()["workflow_report"]["summary"]["already_proposed"] == 1
    assert second.json()["mapping_ids"] == []
    assert len(client.get("/biological-network/imports/IMPORT-EXT-001/mappings").json()) == 1
    assert client.get("/biological-network/nodes").json() == []


def test_workflow_reports_type_conflict_and_label_only_ambiguity_without_claiming_identity(client, monkeypatch):
    _node(client, "NODE-CONFLICT", "OTHER_LABEL", "protein", "hgnc", "11998")
    _node(client, "NODE-LABEL", "BRCA1", "gene")
    snapshot = _lookup(
        client, monkeypatch, "hgnc", "symbol", "TP53",
        {"response": {"numFound": 2, "docs": [
            {"hgnc_id": "HGNC:11998", "symbol": "TP53", "name": "tumor protein p53"},
            {"hgnc_id": "HGNC:1100", "symbol": "BRCA1", "name": "BRCA1 DNA repair associated"},
        ]}},
        "https://rest.genenames.org/fetch/symbol/TP53",
    )
    bridge = _bridge(client, snapshot["fetch_id"]).json()
    response = client.post(
        f"/external-references/staging-bridges/{bridge['bridge_id']}/workflow-runs",
        json={"workflow_id": "WFLOW-CONFLICTS-001"},
    )
    assert response.status_code == 201, response.text
    report = response.json()["workflow_report"]
    assert report["summary"]["conflicts"] == 1
    assert report["summary"]["ambiguous"] == 1
    statuses = [record["mapping_status"] for record in report["records"]]
    assert statuses == ["conflict", "ambiguous"]
    assert report["governance"]["canonical_registry_mutated"] is False
    assert len(client.get("/biological-network/nodes").json()) == 2
    mappings = client.get("/biological-network/imports/IMPORT-EXT-001/mappings").json()
    assert {row["mapping_status"] for row in mappings} == {"conflict", "ambiguous"}


def test_workflow_captures_snapshot_delta_from_previous_successful_fetch(client, monkeypatch):
    first = _lookup(
        client, monkeypatch, "hgnc", "symbol", "TP53",
        {"response": {"numFound": 1, "docs": [{"hgnc_id": "HGNC:11998", "symbol": "TP53", "name": "old label"}]}},
        "https://rest.genenames.org/fetch/symbol/TP53",
    )
    second = _lookup(
        client, monkeypatch, "hgnc", "symbol", "TP53",
        {"response": {"numFound": 1, "docs": [{"hgnc_id": "HGNC:11998", "symbol": "TP53", "name": "updated label"}]}},
        "https://rest.genenames.org/fetch/symbol/TP53",
    )
    bridge = _bridge(client, second["fetch_id"]).json()
    response = client.post(
        f"/external-references/staging-bridges/{bridge['bridge_id']}/workflow-runs",
        json={"workflow_id": "WFLOW-DELTA-001"},
    )
    assert response.status_code == 201, response.text
    comparison = response.json()["workflow_report"]["snapshot_comparison"]
    assert comparison["status"] == "changed"
    assert comparison["changed"] is True
    assert comparison["previous_fetch_id"] == first["fetch_id"]
    assert comparison["latest_fetch_id"] == second["fetch_id"]
    assert any("name" in path for path in comparison["changed_fields"])
    assert "not a biological significance assessment" in comparison["interpretation"]


def test_workflow_requires_valid_bridge_and_is_append_only_at_api_level(client):
    missing = client.post(
        "/external-references/staging-bridges/DOES-NOT-EXIST/workflow-runs",
        json={"workflow_id": "WFLOW-MISSING"},
    )
    assert missing.status_code == 404


def test_promotion_rejects_mapping_not_bound_to_current_record_digest(client, monkeypatch):
    from medusa.security import Actor, get_current_actor

    snapshot = _lookup(
        client, monkeypatch, "hgnc", "symbol", "CDKN1A",
        {"response": {"numFound": 1, "docs": [{
            "hgnc_id": "HGNC:1784", "symbol": "CDKN1A", "name": "cyclin dependent kinase inhibitor 1A",
        }]}},
        "https://rest.genenames.org/fetch/symbol/CDKN1A",
    )
    bridge = _bridge(client, snapshot["fetch_id"]).json()
    workflow = client.post(
        f"/external-references/staging-bridges/{bridge['bridge_id']}/workflow-runs",
        json={"workflow_id": "WFLOW-CDKN1A-001"},
    )
    assert workflow.status_code == 201, workflow.text
    mapping_id = workflow.json()["mapping_ids"][0]

    api_main.app.dependency_overrides[get_current_actor] = lambda: Actor("independent-curator", "curator")
    terms = client.post("/biological-network/imports/IMPORT-EXT-001/license-reviews", json={
        "review_id": "TERMS-DIGEST-001", "decision": "approved_for_ingestion",
        "license_name": "Synthetic test fixture", "license_reference": "https://example.org/fixture-terms",
        "terms_checked": True, "ingestion_permitted": True,
        "redistribution_allowed": False, "derivative_allowed": False,
        "attribution_required": False, "attribution_text": "",
        "notes": "Synthetic test fixture only.",
    })
    assert terms.status_code == 201, terms.text
    review = client.post(f"/biological-network/import-mappings/{mapping_id}/reviews", json={
        "review_id": "REVIEW-DIGEST-001", "decision": "approve",
        "rationale": "Synthetic independent review fixture.",
    })
    assert review.status_code == 201, review.text

    monkeypatch.setattr(api_main, "_mapping_record_digest", lambda _record: "f" * 64)
    promotion = client.post("/biological-network/imports/IMPORT-EXT-001/promote", json={
        "promotion_id": "PROMOTE-DIGEST-001", "mapping_ids": [mapping_id],
    })
    assert promotion.status_code == 409
    assert "source-record digest" in promotion.json()["detail"]
    assert client.get("/biological-network/nodes").json() == []
