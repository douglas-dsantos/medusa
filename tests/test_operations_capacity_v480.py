from __future__ import annotations

from datetime import datetime, timedelta, timezone

import medusa.api.main as main
from medusa.database import get_session
from medusa.domain.models import BiologicalAlertOutbox, BiologicalCapacityAssessment, BiologicalRetentionSimulation
from medusa.security import Actor, get_current_actor


def _session_from_override():
    generator = main.app.dependency_overrides[get_session]()
    db = next(generator)
    return generator, db


def test_capacity_summary_and_table_profile_are_descriptive(client):
    summary = client.get("/operations/capacity/summary")
    profile = client.get("/operations/capacity/profile")
    assert summary.status_code == 200, summary.text
    assert profile.status_code == 403  # curator/admin only
    body = summary.json()
    assert body["application_version"] == "4.63.0"
    assert body["database_dialect"] == "sqlite"
    assert body["database_storage"]["database_bytes"] is not None
    assert body["table_profile"]["tables"]
    assert "do not predict production capacity" in body["interpretation"]


def test_curator_capacity_profile_reports_exact_sqlite_counts(client):
    main.app.dependency_overrides[get_current_actor] = lambda: Actor("capacity-curator", "curator")
    response = client.get("/operations/capacity/profile")
    assert response.status_code == 200, response.text
    assert response.json()["database_dialect"] == "sqlite"
    assert all(row["count_accuracy"] == "exact_count" for row in response.json()["tables"])


def test_capacity_assessment_is_digest_bound_and_immutable(client):
    main.app.dependency_overrides[get_current_actor] = lambda: Actor("capacity-curator", "curator")
    created = client.post("/operations/capacity/assessments")
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["report_digest_valid"] is True
    fetched = client.get(f"/operations/capacity/assessments/{body['assessment_id']}")
    assert fetched.status_code == 200
    assert fetched.json()["report_digest_valid"] is True
    assert fetched.json()["immutable"] is True


def test_api_performance_captures_route_templates_not_raw_paths(client):
    first = client.get("/operations/capacity/summary")
    assert first.status_code == 200
    performance = client.get("/operations/capacity/api-performance")
    assert performance.status_code == 200, performance.text
    payload = performance.json()
    assert payload["scope"] == "process_local"
    row = next(x for x in payload["routes"] if x["route"] == "/operations/capacity/summary")
    assert row["request_count_process_lifetime"] >= 1
    assert row["recent_sample_count"] >= 1


def test_prometheus_exposes_bounded_http_route_metrics(client):
    client.get("/operations/capacity/summary")
    response = client.get("/operations/metrics/prometheus")
    assert response.status_code == 200, response.text
    assert "medusa_http_requests_total" in response.text
    assert 'route="/operations/capacity/summary"' in response.text


def test_retention_simulation_is_non_destructive_and_digest_bound(client):
    main.app.dependency_overrides[get_current_actor] = lambda: Actor("retention-admin", "admin")
    generator, db = _session_from_override()
    old = datetime.now(timezone.utc) - timedelta(days=120)
    db.add(BiologicalAlertOutbox(
        alert_id="ALERT-RETENTION-SYN-001", alert_code="synthetic_old_alert", severity="warning",
        resource_id="synthetic-resource", dedupe_key="a" * 64, status="sent",
        payload_json={"synthetic": True}, attempt_count=1, next_attempt_at=old,
        delivered_at=old, created_at=old,
    ))
    db.commit()
    db.close()
    try:
        next(generator)
    except StopIteration:
        pass
    response = client.post("/operations/retention/simulations", json={"older_than_days": 90})
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["candidate_count"] == 1
    assert body["deletion_performed"] is False
    assert body["report_digest_valid"] is True
    fetched = client.get(f"/operations/retention/simulations/{body['simulation_id']}")
    assert fetched.status_code == 200
    assert fetched.json()["report_digest_valid"] is True
    # The original outbox record remains present after the simulation.
    generator, db = _session_from_override()
    try:
        assert db.get(BiologicalAlertOutbox, "ALERT-RETENTION-SYN-001") is not None
    finally:
        db.close()
        try:
            next(generator)
        except StopIteration:
            pass


def test_retention_simulation_rejects_scientific_and_backup_tables(client):
    main.app.dependency_overrides[get_current_actor] = lambda: Actor("retention-admin", "admin")
    response = client.post("/operations/retention/simulations", json={
        "table_name": "biological_network_nodes", "older_than_days": 90
    })
    assert response.status_code == 422
    invalid_days = client.post("/operations/retention/simulations", json={"older_than_days": 0})
    assert invalid_days.status_code == 422


def test_retention_simulation_requires_admin(client):
    response = client.post("/operations/retention/simulations", json={})
    assert response.status_code == 403
