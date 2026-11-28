from __future__ import annotations

import hashlib

from medusa.external.adapters import canonical_json
import medusa.api.main as api_main
from medusa.security import Actor, get_current_actor
from test_external_snapshot_staging_bridge_v400 import _lookup, _bridge


def _workflow_mapping(client, monkeypatch, import_id="IMPORT-CURATOR-001", bridge_id="BRIDGE-CURATOR-001", workflow_id="WFLOW-CURATOR-001"):
    snapshot = _lookup(
        client, monkeypatch, "hgnc", "symbol", "CDKN1A",
        {"response": {"numFound": 1, "docs": [{
            "hgnc_id": "HGNC:1784", "symbol": "CDKN1A", "name": "cyclin dependent kinase inhibitor 1A",
        }]}},
        "https://rest.genenames.org/fetch/symbol/CDKN1A",
    )
    bridged = _bridge(client, snapshot["fetch_id"], bridge_id, import_id)
    assert bridged.status_code == 201, bridged.text
    workflow = client.post(
        f"/external-references/staging-bridges/{bridge_id}/workflow-runs",
        json={"workflow_id": workflow_id},
    )
    assert workflow.status_code == 201, workflow.text
    assert workflow.json()["mapping_ids"]
    return workflow.json()["mapping_ids"][0], workflow.json()


def _as_curator(name="independent-curator"):
    api_main.app.dependency_overrides[get_current_actor] = lambda: Actor(name, "curator")


def test_curator_queue_is_role_restricted_and_lists_pending_mapping(client, monkeypatch):
    mapping_id, _ = _workflow_mapping(client, monkeypatch)
    denied = client.get("/biological-network/curation/queue")
    assert denied.status_code == 403

    _as_curator()
    response = client.get("/biological-network/curation/queue?review_status=pending")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["mapping_id"] == mapping_id
    assert body["items"][0]["review_status"] == "pending"
    assert body["items"][0]["source_record_digest"]


def test_side_by_side_comparison_and_digest_bound_independent_review(client, monkeypatch):
    mapping_id, _ = _workflow_mapping(client, monkeypatch)
    _as_curator()
    comparison_response = client.get(f"/biological-network/curation/mappings/{mapping_id}/comparison")
    assert comparison_response.status_code == 200, comparison_response.text
    comparison = comparison_response.json()
    assert comparison["source_record"]["source_identifier"] == "1784"
    assert comparison["mapping"]["mapping_id"] == mapping_id
    assert comparison["canonical_entity"] is None
    assert len(comparison["source_record_digest"]) == 64
    assert len(comparison["comparison_digest"]) == 64

    stale = client.post(f"/biological-network/curation/mappings/{mapping_id}/reviews", json={
        "review_id": "REVIEW-CURATOR-STALE", "decision": "approve",
        "rationale": "The stale comparison digest must be rejected.",
        "comparison_digest": "0" * 64,
    })
    assert stale.status_code == 409

    approved = client.post(f"/biological-network/curation/mappings/{mapping_id}/reviews", json={
        "review_id": "REVIEW-CURATOR-APPROVE", "decision": "approve",
        "rationale": "Independent review of this synthetic candidate record.",
        "comparison_digest": comparison["comparison_digest"],
    })
    assert approved.status_code == 201, approved.text
    assert approved.json()["source_record_digest"] == comparison["source_record_digest"]
    assert approved.json()["comparison_digest"] == comparison["comparison_digest"]

    refreshed = client.get(f"/biological-network/curation/mappings/{mapping_id}/comparison").json()
    assert refreshed["review_status"] == "approve"
    assert refreshed["latest_review"]["review_id"] == "REVIEW-CURATOR-APPROVE"
    assert client.get("/biological-network/nodes").json() == []


def test_curator_cannot_review_own_mapping_from_workspace(client, monkeypatch):
    mapping_id, _ = _workflow_mapping(client, monkeypatch)
    _as_curator("test-researcher")
    comparison = client.get(f"/biological-network/curation/mappings/{mapping_id}/comparison").json()
    denied = client.post(f"/biological-network/curation/mappings/{mapping_id}/reviews", json={
        "review_id": "REVIEW-CURATOR-SELF", "decision": "reject",
        "rationale": "Self-review must not be allowed.",
        "comparison_digest": comparison["comparison_digest"],
    })
    assert denied.status_code == 403


def test_quality_report_captures_coverage_review_state_and_exports_csv(client, monkeypatch):
    mapping_id, _ = _workflow_mapping(client, monkeypatch)
    _as_curator()
    created = client.post("/biological-network/imports/IMPORT-CURATOR-001/quality-reports", json={
        "report_id": "QUALITY-CURATOR-001",
    })
    assert created.status_code == 201, created.text
    report = created.json()
    assert report["mapping_count"] == 1
    body = report["quality_report"]
    assert body["summary"]["source_records"] == 1
    assert body["summary"]["coverage_percent"] == 100.0
    assert body["summary"]["review_status_counts"]["pending"] == 1
    assert "not a biological quality score" in body["interpretation"]
    assert body["governance"]["automatic_promotion"] is False
    assert body["records"][0]["mapping_id"] == mapping_id

    digest = hashlib.sha256(canonical_json(body)).hexdigest()
    assert report["report_digest"] == digest
    listed = client.get("/biological-network/imports/IMPORT-CURATOR-001/quality-reports")
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    csv_response = client.get("/biological-network/quality-reports/QUALITY-CURATOR-001?format=csv")
    assert csv_response.status_code == 200
    assert "text/csv" in csv_response.headers["content-type"]
    assert "mapping_id" in csv_response.text
    assert mapping_id in csv_response.text


def test_quality_report_counts_unmapped_source_records_and_immutable_db_rows(client, monkeypatch):
    mapping_id, _ = _workflow_mapping(client, monkeypatch)
    # The imported batch is immutable; create a generic second import with an intentionally unrepresented record.
    staged = client.post("/biological-network/imports", json={
        "import_id": "IMPORT-UNCOVERED-001", "source_catalog": "generic",
        "source_release": "synthetic-fixture", "data_format": "json",
        "mapping_profile": {}, "staged_records": [
            {"id": "SYN-1", "name": "First synthetic record"},
            {"id": "SYN-2", "name": "Second synthetic record"},
        ], "notes": "Synthetic quality-report coverage fixture.",
    })
    assert staged.status_code == 201, staged.text
    _as_curator()
    report_response = client.post("/biological-network/imports/IMPORT-UNCOVERED-001/quality-reports", json={
        "report_id": "QUALITY-UNCOVERED-001",
    })
    assert report_response.status_code == 201, report_response.text
    report = report_response.json()["quality_report"]
    assert report["summary"]["unmapped_source_records"] == 2
    assert report["summary"]["coverage_percent"] == 0.0
    assert all("mapping_missing" in item["issue_codes"] for item in report["records"])

    from medusa.domain.models import BiologicalNetworkImportQualityReport
    from sqlalchemy import select
    from medusa.database import get_session
    # API-level immutability is also enforced in the ORM model registry.
    assert BiologicalNetworkImportQualityReport in __import__("medusa.domain.models", fromlist=["IMMUTABLE_RECORD_TYPES"]).IMMUTABLE_RECORD_TYPES


def test_existing_mapping_review_endpoint_now_records_exact_digests(client, monkeypatch):
    mapping_id, _ = _workflow_mapping(client, monkeypatch)
    _as_curator()
    review = client.post(f"/biological-network/import-mappings/{mapping_id}/reviews", json={
        "review_id": "REVIEW-LEGACY-ENDPOINT-V42", "decision": "approve",
        "rationale": "Compatibility endpoint records the source and comparison snapshots.",
    })
    assert review.status_code == 201, review.text
    assert len(review.json()["source_record_digest"]) == 64
    assert len(review.json()["comparison_digest"]) == 64


def test_matched_mapping_comparison_includes_canonical_entity_snapshot(client, monkeypatch):
    node = client.post("/biological-network/nodes", json={
        "node_id": "NODE-CDKN1A-CANON", "label": "CDKN1A", "node_type": "gene",
        "organism_code": "human", "taxon_id": "9606",
        "identifiers": [{"namespace": "hgnc", "value": "1784"}],
        "description": "Synthetic fixture for curator comparison.",
    })
    assert node.status_code == 201, node.text
    mapping_id, _ = _workflow_mapping(client, monkeypatch, "IMPORT-MATCHED-001", "BRIDGE-MATCHED-001", "WFLOW-MATCHED-001")
    mapping = client.get("/biological-network/imports/IMPORT-MATCHED-001/mappings").json()[0]
    assert mapping["mapping_status"] == "matched"
    _as_curator()
    comparison = client.get(f"/biological-network/curation/mappings/{mapping_id}/comparison")
    assert comparison.status_code == 200, comparison.text
    body = comparison.json()
    assert body["canonical_entity"]["node_id"] == "NODE-CDKN1A-CANON"
    assert body["canonical_entity"]["node_type"] == "gene"
    assert len(body["canonical_entity_digest"]) == 64


def test_stale_source_record_is_blocked_and_flagged_in_queue_and_report(client, monkeypatch):
    mapping_id, _ = _workflow_mapping(client, monkeypatch, "IMPORT-STALE-001", "BRIDGE-STALE-001", "WFLOW-STALE-001")
    _as_curator()
    monkeypatch.setattr(api_main, "_mapping_record_digest", lambda _record: "f" * 64)
    comparison = client.get(f"/biological-network/curation/mappings/{mapping_id}/comparison")
    assert comparison.status_code == 409
    queue = client.get("/biological-network/curation/queue?import_id=IMPORT-STALE-001&review_status=stale")
    assert queue.status_code == 200, queue.text
    assert queue.json()["total"] == 1
    report = client.post("/biological-network/imports/IMPORT-STALE-001/quality-reports", json={
        "report_id": "QUALITY-STALE-001",
    })
    assert report.status_code == 201, report.text
    summary = report.json()["quality_report"]["summary"]
    assert summary["stale_source_digests"] == 1
    assert summary["review_status_counts"]["stale"] == 1


def test_csv_export_neutralizes_spreadsheet_formula_injection(client):
    staged = client.post("/biological-network/imports", json={
        "import_id": "IMPORT-CSV-SAFE-001", "source_catalog": "generic",
        "source_release": "synthetic-fixture", "data_format": "json",
        "mapping_profile": {}, "staged_records": [{"id": "=HYPERLINK(\"https://example.org\")", "name": "Formula fixture"}],
        "notes": "Synthetic CSV injection-safety fixture.",
    })
    assert staged.status_code == 201, staged.text
    created = client.post("/biological-network/imports/IMPORT-CSV-SAFE-001/mappings", json={
        "mapping_id": "MAP-CSV-SAFE-001", "record_index": 0,
        "source_identifier": "=HYPERLINK(\"https://example.org\")",
        "canonical_entity_type": "node", "mapping_status": "unmapped",
        "mapping_strategy": "label_candidate", "proposed_payload": {},
    })
    assert created.status_code == 201, created.text
    _as_curator()
    report = client.post("/biological-network/imports/IMPORT-CSV-SAFE-001/quality-reports", json={
        "report_id": "QUALITY-CSV-SAFE-001",
    })
    assert report.status_code == 201, report.text
    csv_response = client.get("/biological-network/quality-reports/QUALITY-CSV-SAFE-001?format=csv")
    assert csv_response.status_code == 200
    assert "'=HYPERLINK" in csv_response.text


def test_legacy_review_without_v420_digest_is_visible_but_stale(client, monkeypatch):
    from medusa.database import get_session
    from medusa.domain.models import BiologicalNetworkImportMappingReview

    mapping_id, _ = _workflow_mapping(
        client, monkeypatch, "IMPORT-LEGACY-REVIEW-001", "BRIDGE-LEGACY-REVIEW-001", "WFLOW-LEGACY-REVIEW-001"
    )
    session_generator = api_main.app.dependency_overrides[get_session]()
    session = next(session_generator)
    try:
        session.add(BiologicalNetworkImportMappingReview(
            review_id="REVIEW-PRE-V420-LEGACY", mapping_id=mapping_id,
            decision="approve", rationale="Historical review without comparison digest.",
            reviewed_by="historical-curator", source_record_digest=None,
            comparison_digest=None, reviewed_source_record=None,
            reviewed_canonical_snapshot=None,
        ))
        session.commit()
    finally:
        session_generator.close()

    _as_curator("current-curator")
    queue = client.get("/biological-network/curation/queue?import_id=IMPORT-LEGACY-REVIEW-001&review_status=stale")
    assert queue.status_code == 200, queue.text
    assert queue.json()["total"] == 1
    assert queue.json()["items"][0]["review_decision"] == "approve"
    assert queue.json()["items"][0]["review_status"] == "stale"
