from fastapi import HTTPException

import medusa.api.main as api_main
from medusa.database import get_session
from medusa.domain.models import BiologicalNetworkPromotionExecutionPlan
from medusa.security import Actor, get_current_actor


def _curator():
    api_main.app.dependency_overrides[get_current_actor] = lambda: Actor("ledger-curator", "curator")


def _prepare_ready(client, import_id="IMPORT-LEDGER-001", mapping_id="MAP-LEDGER-001"):
    staged = client.post("/biological-network/imports", json={
        "import_id": import_id, "source_catalog": "generic", "source_release": "synthetic-ledger-v440",
        "data_format": "json", "staged_records": [{"accession": "SRC-LEDGER-001", "label": "Synthetic entity"}],
        "notes": "Synthetic-only execution ledger fixture.",
    })
    assert staged.status_code == 201, staged.text
    mapping = client.post(f"/biological-network/imports/{import_id}/mappings", json={
        "mapping_id": mapping_id, "record_index": 0, "source_identifier": "SRC-LEDGER-001",
        "canonical_entity_type": "node", "mapping_status": "new", "mapping_strategy": "manual",
        "proposed_payload": {
            "node_id": f"CAN-{mapping_id}", "label": "Synthetic entity", "node_type": "gene",
            "organism_code": "synthetic_fixture", "taxon_id": "9606",
            "identifiers": [{"namespace": "test", "value": "SRC-LEDGER-001"}], "synthetic": True,
        },
    })
    assert mapping.status_code == 201, mapping.text
    _curator()
    comparison = client.get(f"/biological-network/curation/mappings/{mapping_id}/comparison")
    assert comparison.status_code == 200, comparison.text
    review = client.post(f"/biological-network/curation/mappings/{mapping_id}/reviews", json={
        "review_id": f"REVIEW-{mapping_id}", "decision": "approve",
        "rationale": "Independent synthetic review bound to current digests.",
        "comparison_digest": comparison.json()["comparison_digest"],
    })
    assert review.status_code == 201, review.text
    license_review = client.post(f"/biological-network/imports/{import_id}/license-reviews", json={
        "review_id": f"LICENSE-{import_id}", "decision": "approved_for_ingestion",
        "license_name": "Synthetic internal terms", "license_reference": "https://example.org/synthetic-terms",
        "terms_checked": True, "ingestion_permitted": True, "redistribution_allowed": False,
        "derivative_allowed": False, "attribution_required": False,
        "notes": "Synthetic fixture only; not a legal assessment.",
    })
    assert license_review.status_code == 201, license_review.text
    evaluation = client.post(f"/biological-network/imports/{import_id}/promotion-readiness", json={
        "evaluation_id": f"EVAL-{import_id}", "mapping_ids": [mapping_id], "dry_run": True,
    })
    assert evaluation.status_code == 201, evaluation.text
    assert evaluation.json()["readiness_status"] == "ready"
    plan = client.post(f"/biological-network/imports/{import_id}/promotion-plans", json={
        "plan_id": f"PLAN-{import_id}", "evaluation_id": evaluation.json()["evaluation_id"],
        "evaluation_digest": evaluation.json()["evaluation_digest"],
    })
    assert plan.status_code == 201, plan.text
    return mapping_id, plan.json()


def test_execution_plan_runs_promotion_and_writes_hash_chained_ledger(client):
    mapping_id, plan = _prepare_ready(client)
    response = client.post(f"/biological-network/promotion-plans/{plan['plan_id']}/execute", json={
        "execution_id": "EXEC-LEDGER-001", "promotion_id": "PROMO-LEDGER-001",
    })
    assert response.status_code == 201, response.text
    assert response.json()["execution_status"] == "completed"
    assert response.json()["promoted_count"] == 1
    assert client.get(f"/biological-network/nodes/CAN-{mapping_id}").status_code == 200

    ledger = client.get("/biological-network/promotion-executions/EXEC-LEDGER-001")
    assert ledger.status_code == 200, ledger.text
    body = ledger.json()
    assert body["status"] == "completed"
    assert body["event_chain_valid"] is True
    assert [x["event_type"] for x in body["events"]] == ["started", "item_promoted", "completed"]
    assert body["promoted_items"][0]["mapping_id"] == mapping_id
    assert body["promoted_items"][0]["registry_entity_created"] is True
    assert body["registry_mutated"] is True

    duplicate = client.post(f"/biological-network/promotion-plans/{plan['plan_id']}/execute", json={
        "execution_id": "EXEC-LEDGER-002", "promotion_id": "PROMO-LEDGER-002",
    })
    assert duplicate.status_code == 409


def test_plan_rejects_tampered_readiness_digest(client):
    _prepare_ready(client, "IMPORT-LEDGER-TAMPER", "MAP-LEDGER-TAMPER")
    response = client.post("/biological-network/imports/IMPORT-LEDGER-TAMPER/promotion-plans", json={
        "plan_id": "PLAN-LEDGER-TAMPER", "evaluation_id": "EVAL-IMPORT-LEDGER-TAMPER",
        "evaluation_digest": "0" * 64,
    })
    assert response.status_code == 409


def test_failed_execution_is_terminal_and_is_not_automatically_retried(client, monkeypatch):
    _, plan = _prepare_ready(client, "IMPORT-LEDGER-FAIL", "MAP-LEDGER-FAIL")

    def fail_before_mutation(*args, **kwargs):
        raise HTTPException(503, "synthetic injected failure")

    monkeypatch.setattr(api_main, "promote_import_mappings", fail_before_mutation)
    response = client.post(f"/biological-network/promotion-plans/{plan['plan_id']}/execute", json={
        "execution_id": "EXEC-LEDGER-FAIL", "promotion_id": "PROMO-LEDGER-FAIL",
    })
    assert response.status_code == 503
    ledger = client.get("/biological-network/promotion-executions/EXEC-LEDGER-FAIL")
    assert ledger.status_code == 200
    assert ledger.json()["status"] == "failed"
    assert ledger.json()["event_chain_valid"] is True
    assert client.get("/biological-network/nodes").json() == []


def test_interrupted_execution_reconciles_without_mutating_registry(client):
    _, plan_payload = _prepare_ready(client, "IMPORT-LEDGER-RECON", "MAP-LEDGER-RECON")
    override = api_main.app.dependency_overrides[get_session]
    generator = override()
    session = next(generator)
    try:
        plan = session.get(BiologicalNetworkPromotionExecutionPlan, plan_payload["plan_id"])
        api_main._append_promotion_event(
            session, execution_id="EXEC-LEDGER-INTERRUPTED", plan=plan, event_type="started",
            event_payload={"promotion_id": "PROMO-LEDGER-INTERRUPTED", "mapping_ids": plan.mapping_ids,
                           "evaluation_id": plan.evaluation_id, "evaluation_digest": plan.evaluation_digest,
                           "plan_digest": plan.plan_digest}, actor_id="ledger-curator",
        )
        session.commit()
    finally:
        generator.close()

    before = client.get("/biological-network/nodes").json()
    interrupted = client.get("/biological-network/promotion-executions/EXEC-LEDGER-INTERRUPTED")
    assert interrupted.status_code == 200
    assert interrupted.json()["status"] == "interrupted"
    unsafe_retry = client.post(f"/biological-network/promotion-plans/{plan_payload['plan_id']}/execute", json={
        "execution_id": "EXEC-LEDGER-UNSAFE-RETRY", "promotion_id": "PROMO-LEDGER-UNSAFE-RETRY",
    })
    assert unsafe_retry.status_code == 409

    reconciled = client.post("/biological-network/promotion-executions/EXEC-LEDGER-INTERRUPTED/reconcile", json={
        "reconciliation_id": "RECON-LEDGER-001",
        "rationale": "Verify that the started execution made no canonical writes.",
    })
    assert reconciled.status_code == 200, reconciled.text
    body = reconciled.json()
    assert body["status"] == "reconciled_no_mutation"
    assert body["event_chain_valid"] is True
    assert client.get("/biological-network/nodes").json() == before == []

    safe_retry = client.post(f"/biological-network/promotion-plans/{plan_payload['plan_id']}/execute", json={
        "execution_id": "EXEC-LEDGER-SAFE-RETRY", "promotion_id": "PROMO-LEDGER-SAFE-RETRY",
    })
    assert safe_retry.status_code == 201, safe_retry.text
    assert safe_retry.json()["execution_status"] == "completed"


def test_reconciliation_rejects_non_interrupted_execution(client):
    _, plan = _prepare_ready(client, "IMPORT-LEDGER-RECON-BLOCK", "MAP-LEDGER-RECON-BLOCK")
    execution = client.post(f"/biological-network/promotion-plans/{plan['plan_id']}/execute", json={
        "execution_id": "EXEC-LEDGER-RECON-BLOCK", "promotion_id": "PROMO-LEDGER-RECON-BLOCK",
    })
    assert execution.status_code == 201, execution.text
    response = client.post("/biological-network/promotion-executions/EXEC-LEDGER-RECON-BLOCK/reconcile", json={
        "reconciliation_id": "RECON-TOO-EARLY", "rationale": "This execution is already complete.",
    })
    assert response.status_code == 409


def test_plan_becomes_blocked_when_readiness_evidence_changes_after_planning(client):
    _, plan = _prepare_ready(client, "IMPORT-LEDGER-STALE", "MAP-LEDGER-STALE")
    _curator()
    replacement_review = client.post("/biological-network/imports/IMPORT-LEDGER-STALE/license-reviews", json={
        "review_id": "LICENSE-IMPORT-LEDGER-STALE-SECOND", "decision": "approved_for_ingestion",
        "license_name": "Synthetic internal terms", "license_reference": "https://example.org/synthetic-terms-v2",
        "terms_checked": True, "ingestion_permitted": True, "redistribution_allowed": False,
        "derivative_allowed": False, "attribution_required": False,
        "notes": "New independent assessment changes the source-terms reference after planning.",
    })
    assert replacement_review.status_code == 201, replacement_review.text

    response = client.post(f"/biological-network/promotion-plans/{plan['plan_id']}/execute", json={
        "execution_id": "EXEC-LEDGER-STALE", "promotion_id": "PROMO-LEDGER-STALE",
    })
    assert response.status_code == 409
    ledger = client.get("/biological-network/promotion-executions/EXEC-LEDGER-STALE")
    assert ledger.status_code == 200
    assert ledger.json()["status"] == "blocked"
    assert any(
        event["event_payload"].get("blockers") and
        any(b["code"] == "readiness_evaluation_changed" for b in event["event_payload"]["blockers"])
        for event in ledger.json()["events"]
    )
    assert client.get("/biological-network/nodes").json() == []


def test_event_chain_tampering_is_detected_and_execution_status_is_integrity_error(client):
    _, plan = _prepare_ready(client, "IMPORT-LEDGER-TAMPER-EVENT", "MAP-LEDGER-TAMPER-EVENT")
    executed = client.post(f"/biological-network/promotion-plans/{plan['plan_id']}/execute", json={
        "execution_id": "EXEC-LEDGER-TAMPER-EVENT", "promotion_id": "PROMO-LEDGER-TAMPER-EVENT",
    })
    assert executed.status_code == 201, executed.text

    override = api_main.app.dependency_overrides[get_session]
    generator = override()
    session = next(generator)
    try:
        from sqlalchemy import update
        from medusa.domain.models import BiologicalNetworkPromotionExecutionEvent
        session.execute(update(BiologicalNetworkPromotionExecutionEvent).where(
            BiologicalNetworkPromotionExecutionEvent.execution_id == "EXEC-LEDGER-TAMPER-EVENT",
            BiologicalNetworkPromotionExecutionEvent.sequence_no == 1,
        ).values(event_payload={"tampered": True}))
        session.commit()
    finally:
        generator.close()

    state = client.get("/biological-network/promotion-executions/EXEC-LEDGER-TAMPER-EVENT")
    assert state.status_code == 200
    assert state.json()["event_chain_valid"] is False
    assert state.json()["status"] == "integrity_error"


def test_matched_mapping_creates_lineage_but_does_not_claim_canonical_registry_mutation(client):
    canonical = client.post("/biological-network/nodes", json={
        "node_id": "CANONICAL-EXISTING-001", "label": "Existing synthetic gene", "node_type": "gene",
        "organism_code": "synthetic_fixture", "taxon_id": "9606", "synthetic": True,
    })
    assert canonical.status_code == 201, canonical.text
    import_id = "IMPORT-LEDGER-MATCHED"
    staged = client.post("/biological-network/imports", json={
        "import_id": import_id, "source_catalog": "generic", "source_release": "synthetic-match-v440",
        "data_format": "json", "staged_records": [{"accession": "SRC-MATCHED-001"}],
        "notes": "Synthetic matched-entity fixture.",
    })
    assert staged.status_code == 201, staged.text
    mapping = client.post(f"/biological-network/imports/{import_id}/mappings", json={
        "mapping_id": "MAP-LEDGER-MATCHED", "record_index": 0, "source_identifier": "SRC-MATCHED-001",
        "canonical_entity_type": "node", "canonical_entity_id": "CANONICAL-EXISTING-001",
        "mapping_status": "matched", "mapping_strategy": "exact_identifier", "proposed_payload": {},
    })
    assert mapping.status_code == 201, mapping.text
    _curator()
    comparison = client.get("/biological-network/curation/mappings/MAP-LEDGER-MATCHED/comparison")
    assert comparison.status_code == 200
    reviewed = client.post("/biological-network/curation/mappings/MAP-LEDGER-MATCHED/reviews", json={
        "review_id": "REVIEW-LEDGER-MATCHED", "decision": "approve",
        "rationale": "Independent exact-identifier review against an existing synthetic node.",
        "comparison_digest": comparison.json()["comparison_digest"],
    })
    assert reviewed.status_code == 201, reviewed.text
    license_review = client.post(f"/biological-network/imports/{import_id}/license-reviews", json={
        "review_id": "LICENSE-LEDGER-MATCHED", "decision": "approved_for_ingestion",
        "license_name": "Synthetic internal terms", "license_reference": "https://example.org/synthetic-terms",
        "terms_checked": True, "ingestion_permitted": True,
        "notes": "Synthetic fixture only; not a legal assessment.",
    })
    assert license_review.status_code == 201, license_review.text
    evaluation = client.post(f"/biological-network/imports/{import_id}/promotion-readiness", json={
        "evaluation_id": "EVAL-LEDGER-MATCHED", "mapping_ids": ["MAP-LEDGER-MATCHED"], "dry_run": True,
    })
    assert evaluation.status_code == 201, evaluation.text
    assert evaluation.json()["readiness_status"] == "ready"
    plan = client.post(f"/biological-network/imports/{import_id}/promotion-plans", json={
        "plan_id": "PLAN-LEDGER-MATCHED", "evaluation_id": "EVAL-LEDGER-MATCHED",
        "evaluation_digest": evaluation.json()["evaluation_digest"],
    })
    assert plan.status_code == 201, plan.text
    executed = client.post("/biological-network/promotion-plans/PLAN-LEDGER-MATCHED/execute", json={
        "execution_id": "EXEC-LEDGER-MATCHED", "promotion_id": "PROMO-LEDGER-MATCHED",
    })
    assert executed.status_code == 201, executed.text
    state = client.get("/biological-network/promotion-executions/EXEC-LEDGER-MATCHED").json()
    assert state["status"] == "completed"
    assert state["registry_mutated"] is False
    assert state["promoted_items"][0]["registry_entity_created"] is False


def test_idempotency_key_replays_the_original_completed_execution(client):
    _, plan = _prepare_ready(client, "IMPORT-IDEMPOTENCY-REPLAY", "MAP-IDEMPOTENCY-REPLAY")
    url = f"/biological-network/promotion-plans/{plan['plan_id']}/execute"
    headers = {"Idempotency-Key": "promo-idem-key-replay-001"}
    first = client.post(url, headers=headers, json={
        "execution_id": "EXEC-IDEMPOTENCY-REPLAY", "promotion_id": "PROMO-IDEMPOTENCY-REPLAY",
    })
    assert first.status_code == 201, first.text
    replay = client.post(url, headers=headers, json={
        # The retry has a newly generated execution_id; the stable idempotency key
        # must resolve to the original execution and never start another mutation.
        "execution_id": "EXEC-IDEMPOTENCY-REPLAY-RETRY", "promotion_id": "PROMO-IDEMPOTENCY-REPLAY",
    })
    assert replay.status_code == 201, replay.text
    assert replay.json()["idempotent_replay"] is True
    assert replay.json()["execution_id"] == "EXEC-IDEMPOTENCY-REPLAY"
    assert len(client.get("/biological-network/promotion-executions/EXEC-IDEMPOTENCY-REPLAY").json()["events"]) == 3
    changed = client.post(url, headers=headers, json={
        "execution_id": "EXEC-IDEMPOTENCY-DIFFERENT", "promotion_id": "PROMO-DIFFERENT",
    })
    assert changed.status_code == 409


def test_execution_lease_blocks_a_second_active_request(client):
    from datetime import datetime, timedelta, timezone
    from medusa.domain.models import (
        BiologicalNetworkPromotionExecutionIdempotency,
        BiologicalNetworkPromotionExecutionLease,
    )
    _, plan_payload = _prepare_ready(client, "IMPORT-LEASE-ACTIVE", "MAP-LEASE-ACTIVE")
    override = api_main.app.dependency_overrides[get_session]
    generator = override()
    session = next(generator)
    try:
        plan = session.get(BiologicalNetworkPromotionExecutionPlan, plan_payload["plan_id"])
        now = datetime.now(timezone.utc)
        session.add(BiologicalNetworkPromotionExecutionIdempotency(
            idempotency_key="promo-lease-held-001", plan_id=plan.plan_id,
            execution_id="EXEC-LEASE-HELD", request_digest=api_main._promotion_execution_request_digest(
                plan_id=plan.plan_id, promotion_id="PROMO-LEASE-HELD", mapping_ids=plan.mapping_ids,
            ), created_by="ledger-curator", created_at=now,
        ))
        session.add(BiologicalNetworkPromotionExecutionLease(
            plan_id=plan.plan_id, execution_id="EXEC-LEASE-HELD",
            idempotency_key="promo-lease-held-001", acquired_at=now,
            lease_expires_at=now + timedelta(minutes=5),
        ))
        api_main._append_promotion_event(
            session, execution_id="EXEC-LEASE-HELD", plan=plan, event_type="started",
            event_payload={"promotion_id": "PROMO-LEASE-HELD", "mapping_ids": plan.mapping_ids},
            actor_id="ledger-curator",
        )
        session.commit()
    finally:
        generator.close()

    response = client.post(f"/biological-network/promotion-plans/{plan_payload['plan_id']}/execute", json={
        "execution_id": "EXEC-LEASE-SECOND", "promotion_id": "PROMO-LEASE-SECOND",
    })
    assert response.status_code == 409
    assert "currently leased" in response.text
    assert client.get("/biological-network/promotion-resilience/summary").json()["leases"]["active"] == 1

    # Exercise the cross-process database barrier directly: two rows cannot own
    # leases for the same plan, even when application-level checks are bypassed.
    from sqlalchemy import insert
    from sqlalchemy.exc import IntegrityError
    generator = override()
    session = next(generator)
    try:
        try:
            session.execute(insert(BiologicalNetworkPromotionExecutionLease).values(
                plan_id=plan_payload["plan_id"], execution_id="EXEC-LEASE-DUPLICATE",
                idempotency_key="promo-lease-held-001", acquired_at=datetime.now(timezone.utc),
                lease_expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
            ))
            session.commit()
            assert False, "Database unique plan lease constraint should reject a duplicate owner"
        except IntegrityError:
            session.rollback()
    finally:
        generator.close()


def test_expired_lease_requires_reconciliation_and_is_released_afterward(client):
    from datetime import datetime, timedelta, timezone
    from medusa.domain.models import (
        BiologicalNetworkPromotionExecutionIdempotency,
        BiologicalNetworkPromotionExecutionLease,
    )
    _, plan_payload = _prepare_ready(client, "IMPORT-LEASE-EXPIRED", "MAP-LEASE-EXPIRED")
    override = api_main.app.dependency_overrides[get_session]
    generator = override()
    session = next(generator)
    try:
        plan = session.get(BiologicalNetworkPromotionExecutionPlan, plan_payload["plan_id"])
        now = datetime.now(timezone.utc)
        session.add(BiologicalNetworkPromotionExecutionIdempotency(
            idempotency_key="promo-lease-expired-001", plan_id=plan.plan_id,
            execution_id="EXEC-LEASE-EXPIRED", request_digest=api_main._promotion_execution_request_digest(
                plan_id=plan.plan_id, promotion_id="PROMO-LEASE-EXPIRED", mapping_ids=plan.mapping_ids,
            ), created_by="ledger-curator", created_at=now,
        ))
        session.add(BiologicalNetworkPromotionExecutionLease(
            plan_id=plan.plan_id, execution_id="EXEC-LEASE-EXPIRED",
            idempotency_key="promo-lease-expired-001", acquired_at=now - timedelta(minutes=10),
            lease_expires_at=now - timedelta(minutes=5),
        ))
        api_main._append_promotion_event(
            session, execution_id="EXEC-LEASE-EXPIRED", plan=plan, event_type="started",
            event_payload={"promotion_id": "PROMO-LEASE-EXPIRED", "mapping_ids": plan.mapping_ids},
            actor_id="ledger-curator",
        )
        session.commit()
    finally:
        generator.close()

    refused = client.post(f"/biological-network/promotion-plans/{plan_payload['plan_id']}/execute", json={
        "execution_id": "EXEC-LEASE-NEW", "promotion_id": "PROMO-LEASE-NEW",
    })
    assert refused.status_code == 409
    assert "expired" in refused.text

    reconciled = client.post("/biological-network/promotion-executions/EXEC-LEASE-EXPIRED/reconcile", json={
        "reconciliation_id": "RECON-LEASE-EXPIRED", "rationale": "Lease expired; verify no mutation before retry.",
    })
    assert reconciled.status_code == 200, reconciled.text
    assert reconciled.json()["status"] == "reconciled_no_mutation"
    assert reconciled.json()["lease"]["present"] is False
    assert client.get("/biological-network/promotion-resilience/summary").json()["leases"]["expired_requiring_reconciliation"] == 0


def test_promotion_ledger_backup_is_verified_and_idempotently_restorable(client):
    _, plan = _prepare_ready(client, "IMPORT-LEDGER-BACKUP", "MAP-LEDGER-BACKUP")
    executed = client.post(f"/biological-network/promotion-plans/{plan['plan_id']}/execute", json={
        "execution_id": "EXEC-LEDGER-BACKUP", "promotion_id": "PROMO-LEDGER-BACKUP",
        "idempotency_key": "promo-backup-idempotency-001",
    })
    assert executed.status_code == 201, executed.text
    backup = client.get("/biological-network/promotion-ledger/backup")
    assert backup.status_code == 200, backup.text
    archive = backup.json()
    assert archive["backup_schema_version"] == 1
    assert archive["backup_digest"]
    valid, errors = api_main._verify_backup_payload(archive)
    assert valid is True, errors
    api_main.app.dependency_overrides[get_current_actor] = lambda: Actor("ledger-admin", "admin")

    restored = client.post("/biological-network/promotion-ledger/restore", json=archive)
    assert restored.status_code == 200, restored.text
    assert restored.json()["idempotent"] is True
    assert all(value == 0 for value in restored.json()["records_added"].values())

    tampered = {**archive, "events": list(archive["events"])}
    tampered["events"][0] = {**tampered["events"][0], "event_payload": {"changed": True}}
    rejected = client.post("/biological-network/promotion-ledger/restore", json=tampered)
    assert rejected.status_code == 422
    assert "backup_digest_mismatch" in rejected.text


def test_idempotency_registry_is_append_only_and_health_summary_counts_keys(client):
    from sqlalchemy import delete, update
    from sqlalchemy.exc import SQLAlchemyError
    from medusa.domain.models import BiologicalNetworkPromotionExecutionIdempotency
    _, plan = _prepare_ready(client, "IMPORT-IDEMPOTENCY-IMMUTABLE", "MAP-IDEMPOTENCY-IMMUTABLE")
    response = client.post(f"/biological-network/promotion-plans/{plan['plan_id']}/execute", json={
        "execution_id": "EXEC-IDEMPOTENCY-IMMUTABLE", "promotion_id": "PROMO-IDEMPOTENCY-IMMUTABLE",
    })
    assert response.status_code == 201, response.text

    override = api_main.app.dependency_overrides[get_session]
    generator = override()
    session = next(generator)
    try:
        row = session.get(BiologicalNetworkPromotionExecutionIdempotency, "execution:EXEC-IDEMPOTENCY-IMMUTABLE")
        assert row is not None
        row.request_digest = "f" * 64
        try:
            session.flush()
            assert False, "ORM append-only guard should reject updates"
        except ValueError:
            session.rollback()
        try:
            row = session.get(BiologicalNetworkPromotionExecutionIdempotency, "execution:EXEC-IDEMPOTENCY-IMMUTABLE")
            session.delete(row)
            session.flush()
            assert False, "ORM append-only guard should reject deletes"
        except ValueError:
            session.rollback()
    finally:
        generator.close()

    summary = client.get("/biological-network/promotion-resilience/summary")
    assert summary.status_code == 200
    assert summary.json()["idempotency_key_count"] == 1
    assert summary.json()["execution_counts_by_status"]["completed"] == 1


def test_terminal_execution_with_orphaned_lease_is_cleaned_without_retrying_promotion(client):
    from datetime import datetime, timedelta, timezone
    from medusa.domain.models import BiologicalNetworkPromotionExecutionLease
    _, plan = _prepare_ready(client, "IMPORT-LEASE-ORPHAN", "MAP-LEASE-ORPHAN")
    executed = client.post(f"/biological-network/promotion-plans/{plan['plan_id']}/execute", json={
        "execution_id": "EXEC-LEASE-ORPHAN", "promotion_id": "PROMO-LEASE-ORPHAN",
    })
    assert executed.status_code == 201, executed.text

    override = api_main.app.dependency_overrides[get_session]
    generator = override()
    session = next(generator)
    try:
        session.add(BiologicalNetworkPromotionExecutionLease(
            plan_id=plan["plan_id"], execution_id="EXEC-LEASE-ORPHAN",
            idempotency_key="execution:EXEC-LEASE-ORPHAN",
            acquired_at=datetime.now(timezone.utc) - timedelta(minutes=20),
            lease_expires_at=datetime.now(timezone.utc) - timedelta(minutes=5),
        ))
        session.commit()
    finally:
        generator.close()

    refused = client.post(f"/biological-network/promotion-plans/{plan['plan_id']}/execute", json={
        "execution_id": "EXEC-LEASE-ORPHAN-RETRY", "promotion_id": "PROMO-LEASE-ORPHAN",
    })
    assert refused.status_code == 409
    ledger = client.get("/biological-network/promotion-executions/EXEC-LEASE-ORPHAN")
    assert ledger.json()["status"] == "completed"
    assert ledger.json()["lease"]["present"] is False
    assert client.get("/biological-network/nodes").json()[0]["node_id"] == "CAN-MAP-LEASE-ORPHAN"


def test_ledger_restore_into_separate_database_with_prerequisites(client):
    from copy import deepcopy
    from sqlalchemy import create_engine, event
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    from medusa.database import Base
    from medusa.domain.models import (
        BiologicalNetworkImportBatch, BiologicalNetworkPromotionReadinessEvaluation,
        BiologicalNetworkImportMapping, BiologicalNetworkImportMappingReview,
        BiologicalNetworkImportLicenseReview, BiologicalNetworkImportPromotion,
        BiologicalNetworkProvenanceLineage, BiologicalNetworkNode,
    )

    _, plan = _prepare_ready(client, "IMPORT-LEDGER-RESTORE-TARGET", "MAP-LEDGER-RESTORE-TARGET")
    executed = client.post(f"/biological-network/promotion-plans/{plan['plan_id']}/execute", json={
        "execution_id": "EXEC-LEDGER-RESTORE-TARGET", "promotion_id": "PROMO-LEDGER-RESTORE-TARGET",
    })
    assert executed.status_code == 201, executed.text
    archive = client.get("/biological-network/promotion-ledger/backup").json()

    source_generator = api_main.app.dependency_overrides[get_session]()
    source = next(source_generator)
    target_engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool,
    )
    @event.listens_for(target_engine, "connect")
    def _target_fk(connection, record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()
    Base.metadata.create_all(target_engine)
    TargetSession = sessionmaker(bind=target_engine, autoflush=False, expire_on_commit=False)
    target = TargetSession()
    try:
        import_id = "IMPORT-LEDGER-RESTORE-TARGET"
        mapping_id = "MAP-LEDGER-RESTORE-TARGET"
        for model, source_id in (
            (BiologicalNetworkImportBatch, import_id),
            (BiologicalNetworkPromotionReadinessEvaluation, f"EVAL-{import_id}"),
            (BiologicalNetworkImportMapping, mapping_id),
            (BiologicalNetworkImportLicenseReview, f"LICENSE-{import_id}"),
            (BiologicalNetworkImportPromotion, "PROMO-LEDGER-RESTORE-TARGET"),
            (BiologicalNetworkProvenanceLineage, f"LIN-PROMO-LEDGER-RESTORE-TARGET-{mapping_id}"),
            (BiologicalNetworkNode, f"CAN-{mapping_id}"),
        ):
            original = source.get(model, source_id)
            assert original is not None, (model.__name__, source_id)
            values = {attr.key: deepcopy(getattr(original, attr.key)) for attr in model.__mapper__.column_attrs}
            target.add(model(**values))
        for review in source.query(BiologicalNetworkImportMappingReview).filter_by(mapping_id=mapping_id).all():
            values = {attr.key: deepcopy(getattr(review, attr.key)) for attr in BiologicalNetworkImportMappingReview.__mapper__.column_attrs}
            target.add(BiologicalNetworkImportMappingReview(**values))
        target.commit()

        result = api_main.restore_promotion_ledger(archive, target, Actor("restore-admin", "admin"))
        assert result["status"] == "restored"
        assert result["records_added"]["plans"] == 1
        assert result["records_added"]["events"] == 3
        assert result["records_added"]["idempotency_keys"] == 1
        state = api_main._promotion_execution_state(target, "EXEC-LEDGER-RESTORE-TARGET")
        assert state["status"] == "completed"
        assert state["event_chain_valid"] is True
        again = api_main.restore_promotion_ledger(archive, target, Actor("restore-admin", "admin"))
        assert again["idempotent"] is True
    finally:
        target.close()
        target_engine.dispose()
        source_generator.close()
