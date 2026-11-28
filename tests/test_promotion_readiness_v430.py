from __future__ import annotations

from medusa.security import Actor, get_current_actor
import medusa.api.main as api_main


def _as_curator(name="readiness-curator"):
    api_main.app.dependency_overrides[get_current_actor] = lambda: Actor(name, "curator")


def _stage(client, import_id="IMPORT-READY-001", records=None):
    records = records or [{"accession": "SRC-NODE-1", "label": "Synthetic node"}]
    response = client.post("/biological-network/imports", json={
        "import_id": import_id, "source_catalog": "generic", "source_release": "synthetic-v430",
        "data_format": "json", "staged_records": records,
        "notes": "Synthetic-only fixture for promotion readiness contract tests.",
    })
    assert response.status_code == 201, response.text
    return response.json()


def _create_mapping(client, import_id, mapping_id, index, identifier, entity_type="node", payload=None):
    payload = payload or {
        "node_id": f"CAN-{mapping_id}", "label": "Synthetic candidate", "node_type": "gene",
        "organism_code": "synthetic_fixture", "taxon_id": "9606",
        "identifiers": [{"namespace": "test", "value": identifier}], "synthetic": True,
    }
    response = client.post(f"/biological-network/imports/{import_id}/mappings", json={
        "mapping_id": mapping_id, "record_index": index, "source_identifier": identifier,
        "canonical_entity_type": entity_type, "mapping_status": "new", "mapping_strategy": "manual",
        "proposed_payload": payload,
    })
    assert response.status_code == 201, response.text
    return response.json()


def _approve_and_license(client, import_id, mapping_ids):
    _as_curator()
    for index, mapping_id in enumerate(mapping_ids):
        comparison = client.get(f"/biological-network/curation/mappings/{mapping_id}/comparison")
        assert comparison.status_code == 200, comparison.text
        reviewed = client.post(f"/biological-network/curation/mappings/{mapping_id}/reviews", json={
            "review_id": f"READY-REVIEW-{index}-{mapping_id}", "decision": "approve",
            "rationale": "Independent synthetic review bound to the exact comparison digest.",
            "comparison_digest": comparison.json()["comparison_digest"],
        })
        assert reviewed.status_code == 201, reviewed.text
    license_review = client.post(f"/biological-network/imports/{import_id}/license-reviews", json={
        "review_id": f"READY-LICENSE-{import_id}", "decision": "approved_for_ingestion",
        "license_name": "Synthetic internal test terms", "license_reference": "https://example.org/synthetic-terms",
        "terms_checked": True, "ingestion_permitted": True,
        "redistribution_allowed": False, "derivative_allowed": False,
        "attribution_required": False,
        "notes": "Synthetic test assessment; not a real source licence determination.",
    })
    assert license_review.status_code == 201, license_review.text


def _evaluate(client, import_id, evaluation_id, mapping_ids):
    return client.post(f"/biological-network/imports/{import_id}/promotion-readiness", json={
        "evaluation_id": evaluation_id, "mapping_ids": mapping_ids, "dry_run": True,
    })


def test_promotion_policies_are_explicit_and_entity_specific(client):
    response = client.get("/biological-network/imports/promotion-policies")
    assert response.status_code == 200
    body = response.json()
    assert body["policy_version"] == "4.4.0"
    assert "taxon_id" in body["entity_types"]["node"]["recommended_fields"]
    assert "source_node_id" in body["entity_types"]["edge"]["dependencies"]
    assert "edge_id" in body["entity_types"]["evidence"]["dependencies"]


def test_successful_readiness_dry_run_persists_report_without_mutating_registry(client):
    _stage(client)
    mapping = _create_mapping(client, "IMPORT-READY-001", "MAP-READY-001", 0, "SRC-NODE-1")
    _approve_and_license(client, "IMPORT-READY-001", [mapping["mapping_id"]])

    before_nodes = client.get("/biological-network/nodes").json()
    evaluated = _evaluate(client, "IMPORT-READY-001", "EVAL-READY-001", [mapping["mapping_id"]])
    assert evaluated.status_code == 201, evaluated.text
    body = evaluated.json()
    assert body["readiness_status"] == "ready"
    assert body["canonical_registry_mutated"] is False
    assert body["dry_run_only"] is True
    report = body["evaluation_report"]
    assert report["blockers"] == []
    assert report["records"][0]["ready"] is True
    assert any(x["code"] == "redistribution_not_permitted" for x in report["warnings"])
    assert client.get("/biological-network/nodes").json() == before_nodes == []

    fetched = client.get("/biological-network/promotion-readiness/EVAL-READY-001")
    assert fetched.status_code == 200
    assert fetched.json()["evaluation_digest_valid"] is True
    assert fetched.json()["evaluation_digest"] == body["evaluation_digest"]


def test_actual_promotion_uses_same_readiness_gate_after_successful_dry_run(client):
    _stage(client, "IMPORT-READY-ACTUAL")
    mapping = _create_mapping(client, "IMPORT-READY-ACTUAL", "MAP-READY-ACTUAL", 0, "SRC-ACTUAL")
    _approve_and_license(client, "IMPORT-READY-ACTUAL", [mapping["mapping_id"]])
    readiness = _evaluate(client, "IMPORT-READY-ACTUAL", "EVAL-READY-ACTUAL", [mapping["mapping_id"]])
    assert readiness.status_code == 201 and readiness.json()["readiness_status"] == "ready"

    promoted = client.post("/biological-network/imports/IMPORT-READY-ACTUAL/promote", json={
        "promotion_id": "PROMOTION-READY-ACTUAL", "mapping_ids": [mapping["mapping_id"]],
    })
    assert promoted.status_code == 201, promoted.text
    assert promoted.json()["promoted_count"] == 1
    assert client.get("/biological-network/nodes/CAN-MAP-READY-ACTUAL").status_code == 200


def test_edge_dependencies_must_exist_or_be_selected_new_nodes(client):
    _stage(client, "IMPORT-READY-DEPS", [
        {"accession": "SRC-A"}, {"accession": "SRC-EDGE"},
    ])
    node = _create_mapping(client, "IMPORT-READY-DEPS", "MAP-READY-DEP-NODE", 0, "SRC-A")
    edge = _create_mapping(client, "IMPORT-READY-DEPS", "MAP-READY-DEP-EDGE", 1, "SRC-EDGE", "edge", {
        "edge_id": "CAN-READY-EDGE", "source_node_id": "CAN-MAP-READY-DEP-NODE",
        "target_node_id": "MISSING-NODE", "relation_type": "physical_interaction",
        "evidence_class": "curated_database", "causal_status": "observed_interaction",
        "source_type": "database_id", "source_reference": "synthetic-edge-ref",
    })
    _approve_and_license(client, "IMPORT-READY-DEPS", [node["mapping_id"], edge["mapping_id"]])
    evaluated = _evaluate(client, "IMPORT-READY-DEPS", "EVAL-READY-DEPS", [node["mapping_id"], edge["mapping_id"]])
    assert evaluated.status_code == 201, evaluated.text
    body = evaluated.json()
    assert body["readiness_status"] == "blocked"
    assert any(x["code"] == "edge_endpoint_unresolved" and x["mapping_id"] == edge["mapping_id"] for x in body["evaluation_report"]["blockers"])
    assert client.get("/biological-network/nodes").json() == []


def test_evidence_dependency_can_resolve_to_edge_selected_in_same_scope(client):
    _stage(client, "IMPORT-READY-EVIDENCE", [
        {"accession": "SRC-A"}, {"accession": "SRC-B"}, {"accession": "SRC-EDGE"}, {"accession": "SRC-EVID"},
    ])
    node_a = _create_mapping(client, "IMPORT-READY-EVIDENCE", "MAP-EVID-NODE-A", 0, "SRC-A")
    node_b = _create_mapping(client, "IMPORT-READY-EVIDENCE", "MAP-EVID-NODE-B", 1, "SRC-B")
    edge = _create_mapping(client, "IMPORT-READY-EVIDENCE", "MAP-EVID-EDGE", 2, "SRC-EDGE", "edge", {
        "edge_id": "CAN-EVID-EDGE", "source_node_id": "CAN-MAP-EVID-NODE-A",
        "target_node_id": "CAN-MAP-EVID-NODE-B", "relation_type": "physical_interaction",
        "evidence_class": "curated_database", "causal_status": "observed_interaction",
        "source_type": "database_id", "source_reference": "synthetic-edge-ref",
    })
    evidence = _create_mapping(client, "IMPORT-READY-EVIDENCE", "MAP-EVID-EVIDENCE", 3, "SRC-EVID", "evidence", {
        "edge_id": "CAN-EVID-EDGE", "evidence_id": "CAN-EVID-RECORD", "source_type": "database_id",
        "source_reference": "synthetic-evidence-ref", "evidence_class": "curated_database",
        "evidence_direction": "supports", "evidence_level": "E1", "limitations": ["synthetic fixture"],
    })
    ids = [node_a["mapping_id"], node_b["mapping_id"], edge["mapping_id"], evidence["mapping_id"]]
    _approve_and_license(client, "IMPORT-READY-EVIDENCE", ids)
    evaluated = _evaluate(client, "IMPORT-READY-EVIDENCE", "EVAL-READY-EVIDENCE", ids)
    assert evaluated.status_code == 201, evaluated.text
    assert evaluated.json()["readiness_status"] == "ready", evaluated.json()["evaluation_report"]["blockers"]
    edge_row = next(x for x in evaluated.json()["evaluation_report"]["records"] if x["mapping_id"] == edge["mapping_id"])
    evidence_row = next(x for x in evaluated.json()["evaluation_report"]["records"] if x["mapping_id"] == evidence["mapping_id"])
    assert all(x["resolved"] for x in edge_row["dependencies"])
    assert evidence_row["dependencies"][0]["resolution"] == "selected_new_mapping"
    assert client.get("/biological-network/nodes").json() == []


def test_missing_license_and_unreviewed_mapping_are_explicit_blockers(client):
    _stage(client, "IMPORT-READY-BLOCKED")
    mapping = _create_mapping(client, "IMPORT-READY-BLOCKED", "MAP-READY-BLOCKED", 0, "SRC-BLOCKED")
    _as_curator()
    evaluated = _evaluate(client, "IMPORT-READY-BLOCKED", "EVAL-READY-BLOCKED", [mapping["mapping_id"]])
    assert evaluated.status_code == 201
    codes = {x["code"] for x in evaluated.json()["evaluation_report"]["blockers"]}
    assert "independent_mapping_approval_missing" in codes
    assert "source_terms_review_missing" in codes
    assert evaluated.json()["readiness_status"] == "blocked"


def test_readiness_blocks_stale_source_digest(client, monkeypatch):
    _stage(client, "IMPORT-READY-STALE")
    mapping = _create_mapping(client, "IMPORT-READY-STALE", "MAP-READY-STALE", 0, "SRC-STALE")
    _approve_and_license(client, "IMPORT-READY-STALE", [mapping["mapping_id"]])
    monkeypatch.setattr(api_main, "_mapping_record_digest", lambda _record: "f" * 64)
    evaluated = _evaluate(client, "IMPORT-READY-STALE", "EVAL-READY-STALE", [mapping["mapping_id"]])
    assert evaluated.status_code == 201
    codes = {x["code"] for x in evaluated.json()["evaluation_report"]["blockers"]}
    assert "source_digest_stale" in codes
    assert "mapping_comparison_unavailable" in codes
    assert evaluated.json()["readiness_status"] == "blocked"


def test_dry_run_flag_is_mandatory_and_evaluation_is_append_only(client):
    _stage(client, "IMPORT-READY-IMMUTABLE")
    mapping = _create_mapping(client, "IMPORT-READY-IMMUTABLE", "MAP-READY-IMMUTABLE", 0, "SRC-IMMUTABLE")
    _as_curator()
    wrong = client.post("/biological-network/imports/IMPORT-READY-IMMUTABLE/promotion-readiness", json={
        "evaluation_id": "EVAL-NOT-DRY", "mapping_ids": [mapping["mapping_id"]], "dry_run": False,
    })
    assert wrong.status_code == 422

    _as_curator()
    created = _evaluate(client, "IMPORT-READY-IMMUTABLE", "EVAL-READY-IMMUTABLE", [mapping["mapping_id"]])
    assert created.status_code == 201
    from medusa.domain.models import BiologicalNetworkPromotionReadinessEvaluation, IMMUTABLE_RECORD_TYPES
    assert BiologicalNetworkPromotionReadinessEvaluation in IMMUTABLE_RECORD_TYPES
    from sqlalchemy import select
    from medusa.database import get_session
    session_generator = api_main.app.dependency_overrides[get_session]()
    session = next(session_generator)
    try:
        evaluation = session.get(BiologicalNetworkPromotionReadinessEvaluation, "EVAL-READY-IMMUTABLE")
        evaluation.created_by = "tampered"
        import pytest
        with pytest.raises(ValueError, match="append-only"):
            session.commit()
        session.rollback()
        evaluation = session.get(BiologicalNetworkPromotionReadinessEvaluation, "EVAL-READY-IMMUTABLE")
        session.delete(evaluation)
        with pytest.raises(ValueError, match="append-only"):
            session.commit()
        session.rollback()
    finally:
        try:
            next(session_generator)
        except StopIteration:
            pass


def test_readiness_evaluation_ids_cannot_be_reused(client):
    _stage(client, "IMPORT-READY-UNIQUE")
    mapping = _create_mapping(client, "IMPORT-READY-UNIQUE", "MAP-READY-UNIQUE", 0, "SRC-UNIQUE")
    _as_curator()
    first = _evaluate(client, "IMPORT-READY-UNIQUE", "EVAL-READY-UNIQUE", [mapping["mapping_id"]])
    assert first.status_code == 201
    second = _evaluate(client, "IMPORT-READY-UNIQUE", "EVAL-READY-UNIQUE", [mapping["mapping_id"]])
    assert second.status_code == 409


def test_selected_edge_is_blocked_when_its_selected_node_is_not_approved(client):
    _stage(client, "IMPORT-READY-DEPENDENCY-APPROVAL", [{"id": "A"}, {"id": "EDGE"}])
    node = _create_mapping(client, "IMPORT-READY-DEPENDENCY-APPROVAL", "MAP-DEPENDENCY-NODE", 0, "A")
    edge = _create_mapping(client, "IMPORT-READY-DEPENDENCY-APPROVAL", "MAP-DEPENDENCY-EDGE", 1, "EDGE", "edge", {
        "edge_id": "CAN-DEPENDENCY-EDGE", "source_node_id": "CAN-MAP-DEPENDENCY-NODE",
        "target_node_id": "CANONICAL-EXISTING-MISSING", "relation_type": "physical_interaction",
        "evidence_class": "curated_database", "causal_status": "observed_interaction",
        "source_type": "database_id", "source_reference": "synthetic-edge-ref",
    })
    _as_curator()
    comparison = client.get(f"/biological-network/curation/mappings/{edge['mapping_id']}/comparison").json()
    reviewed = client.post(f"/biological-network/curation/mappings/{edge['mapping_id']}/reviews", json={
        "review_id": "REVIEW-DEPENDENCY-EDGE", "decision": "approve",
        "rationale": "Approve edge proposal for dependency gate test only.",
        "comparison_digest": comparison["comparison_digest"],
    })
    assert reviewed.status_code == 201, reviewed.text
    license_review = client.post("/biological-network/imports/IMPORT-READY-DEPENDENCY-APPROVAL/license-reviews", json={
        "review_id": "LICENSE-DEPENDENCY-APPROVAL", "decision": "approved_for_ingestion",
        "license_name": "Synthetic test terms", "license_reference": "https://example.org/terms",
        "terms_checked": True, "ingestion_permitted": True,
        "notes": "Synthetic-only test; not a real licence opinion.",
    })
    assert license_review.status_code == 201, license_review.text
    evaluated = _evaluate(client, "IMPORT-READY-DEPENDENCY-APPROVAL", "EVAL-DEPENDENCY-APPROVAL", [node["mapping_id"], edge["mapping_id"]])
    assert evaluated.status_code == 201
    blockers = evaluated.json()["evaluation_report"]["blockers"]
    assert any(x["code"] == "independent_mapping_approval_missing" and x["mapping_id"] == node["mapping_id"] for x in blockers)
    assert any(x["code"] == "dependency_mapping_not_ready" and x["mapping_id"] == edge["mapping_id"] for x in blockers)
    edge_row = next(x for x in evaluated.json()["evaluation_report"]["records"] if x["mapping_id"] == edge["mapping_id"])
    assert edge_row["dependencies"][0]["resolution"] == "selected_mapping_blocked"
    assert evaluated.json()["readiness_status"] == "blocked"


def test_actual_promotion_returns_actionable_blockers_without_mutation(client):
    _stage(client, "IMPORT-READY-ACTUAL-BLOCK", [{"id": "EDGE"}])
    edge = _create_mapping(client, "IMPORT-READY-ACTUAL-BLOCK", "MAP-ACTUAL-BLOCK-EDGE", 0, "EDGE", "edge", {
        "edge_id": "CAN-ACTUAL-BLOCK-EDGE", "source_node_id": "MISSING-A", "target_node_id": "MISSING-B",
        "relation_type": "physical_interaction", "evidence_class": "curated_database",
        "causal_status": "observed_interaction", "source_type": "database_id", "source_reference": "synthetic-edge-ref",
    })
    _approve_and_license(client, "IMPORT-READY-ACTUAL-BLOCK", [edge["mapping_id"]])
    before_nodes = client.get("/biological-network/nodes").json()
    before_edges = client.get("/biological-network/edges").json()
    response = client.post("/biological-network/imports/IMPORT-READY-ACTUAL-BLOCK/promote", json={
        "promotion_id": "PROMOTION-ACTUAL-BLOCK", "mapping_ids": [edge["mapping_id"]],
    })
    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "promotion_readiness_blocked"
    assert any(x["code"] == "edge_endpoint_unresolved" for x in body["blockers"])
    assert body["registry_mutated"] is False
    assert client.get("/biological-network/nodes").json() == before_nodes == []
    assert client.get("/biological-network/edges").json() == before_edges == []
    from medusa.database import get_session
    from medusa.domain.models import AuditEvent
    from sqlalchemy import select
    session_generator = api_main.app.dependency_overrides[get_session]()
    session = next(session_generator)
    try:
        audit = session.scalar(select(AuditEvent).where(
            AuditEvent.action == "biological_network_import.promotion_blocked",
            AuditEvent.resource_id == "IMPORT-READY-ACTUAL-BLOCK",
        ).order_by(AuditEvent.created_at.desc()).limit(1))
        assert audit is not None
        assert audit.details["blockers"][0]["code"] == "edge_endpoint_unresolved"
    finally:
        try:
            next(session_generator)
        except StopIteration:
            pass


def test_evaluation_persists_policy_snapshot_and_digest(client):
    _stage(client, "IMPORT-READY-POLICY-DIGEST")
    mapping = _create_mapping(client, "IMPORT-READY-POLICY-DIGEST", "MAP-READY-POLICY-DIGEST", 0, "SRC-POLICY")
    _as_curator()
    result = _evaluate(client, "IMPORT-READY-POLICY-DIGEST", "EVAL-READY-POLICY-DIGEST", [mapping["mapping_id"]])
    assert result.status_code == 201
    report = result.json()["evaluation_report"]
    from medusa.external.adapters import canonical_json, sha256_hex
    assert report["policy_snapshot"]["policy_version"] == "4.4.0"
    assert report["policy_digest"] == sha256_hex(canonical_json(report["policy_snapshot"]))
    assert report["scope"]["full_batch_selected"] is True


def test_batch_payload_digest_mismatch_blocks_readiness(client, monkeypatch):
    _stage(client, "IMPORT-READY-BATCH-DIGEST")
    mapping = _create_mapping(client, "IMPORT-READY-BATCH-DIGEST", "MAP-READY-BATCH-DIGEST", 0, "SRC-BATCH-DIGEST")
    _approve_and_license(client, "IMPORT-READY-BATCH-DIGEST", [mapping["mapping_id"]])
    monkeypatch.setattr(api_main, "sha256_hex", lambda _payload: "0" * 64)
    evaluated = _evaluate(client, "IMPORT-READY-BATCH-DIGEST", "EVAL-READY-BATCH-DIGEST", [mapping["mapping_id"]])
    assert evaluated.status_code == 201
    codes = {x["code"] for x in evaluated.json()["evaluation_report"]["blockers"]}
    assert "batch_payload_digest_mismatch" in codes
    assert evaluated.json()["readiness_status"] == "blocked"
