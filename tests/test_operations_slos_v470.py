from __future__ import annotations

from fastapi.testclient import TestClient

import medusa.api.main as main
from medusa.security import Actor, get_current_actor


def test_prometheus_metrics_use_text_exposition_format(client: TestClient):
    response = client.get("/operations/metrics/prometheus")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/plain")
    body = response.text
    assert 'medusa_build_info{version="4.63.0"} 1' in body
    assert 'medusa_operational_objects_total{object_type="import_batches"}' in body
    assert "medusa_backup_runs_total{status=\"succeeded\"}" in body


def test_slo_policy_defaults_and_admin_update(client: TestClient):
    defaults = client.get("/operations/slo/policy")
    assert defaults.status_code == 200
    assert defaults.json()["configured"] is False
    assert defaults.json()["promotion_success_target"] == 0.95

    app = main.app
    app.dependency_overrides[get_current_actor] = lambda: Actor("slo-admin", "admin")
    updated = client.put("/operations/slo/policy", json={
        "window_hours": 48, "promotion_success_target": 0.98,
        "p95_duration_target_seconds": 240, "backup_max_age_hours": 12,
        "enabled": True,
    })
    assert updated.status_code == 200, updated.text
    assert updated.json()["configured"] is True
    assert updated.json()["window_hours"] == 48
    assert updated.json()["promotion_success_target"] == 0.98
    report = client.get("/operations/slo/report")
    assert report.status_code == 200
    assert report.json()["objectives"]["promotion_success_ratio"]["status"] == "insufficient_data"


def test_slo_policy_rejects_out_of_range_values(client: TestClient):
    main.app.dependency_overrides[get_current_actor] = lambda: Actor("slo-admin", "admin")
    response = client.put("/operations/slo/policy", json={"window_hours": 0})
    assert response.status_code == 422


def test_backup_policy_admin_creation_and_path_confinement(client: TestClient, tmp_path, monkeypatch):
    monkeypatch.setenv("MEDUSA_BACKUP_ROOT", str(tmp_path))
    main.app.dependency_overrides[get_current_actor] = lambda: Actor("backup-admin", "admin")
    response = client.post("/operations/backup-policies", json={
        "policy_id": "daily-local", "interval_hours": 24, "retention_count": 7,
        "backup_dir": str(tmp_path / "medusa"), "enabled": True, "run_immediately": True,
    })
    assert response.status_code == 201, response.text
    assert response.json()["retention_count"] == 7
    assert response.json()["next_run_at"]
    listing = client.get("/operations/backup-policies")
    assert listing.status_code == 200
    assert any(x["policy_id"] == "daily-local" for x in listing.json())

    traversal = client.post("/operations/backup-policies", json={
        "policy_id": "unsafe", "backup_dir": str(tmp_path.parent / "outside")
    })
    assert traversal.status_code == 422


def test_backup_policy_bounds_and_role_protection(client: TestClient, tmp_path, monkeypatch):
    monkeypatch.setenv("MEDUSA_BACKUP_ROOT", str(tmp_path))
    assert client.post("/operations/backup-policies", json={
        "policy_id": "researcher-cannot", "backup_dir": str(tmp_path / "b")
    }).status_code == 403
    main.app.dependency_overrides[get_current_actor] = lambda: Actor("backup-admin", "admin")
    invalid = client.post("/operations/backup-policies", json={
        "policy_id": "bad-retention", "backup_dir": str(tmp_path / "b"), "retention_count": 0
    })
    assert invalid.status_code == 422


def test_alert_enqueue_deduplicates_repeated_operational_alerts(client: TestClient, monkeypatch):
    main.app.dependency_overrides[get_current_actor] = lambda: Actor("ops-curator", "curator")
    fake_alert = {"code": "synthetic_test_alert", "severity": "warning", "resource_id": "test-resource",
                  "message": "Synthetic alert for outbox dedupe test."}
    monkeypatch.setattr(main, "operations_alerts", lambda db, actor: {"alerts": [fake_alert]})
    first = client.post("/operations/alerts/enqueue")
    second = client.post("/operations/alerts/enqueue")
    assert first.status_code == 201, first.text
    assert second.status_code == 201, second.text
    assert first.json()["created"] == 1
    assert second.json()["duplicates_suppressed"] == 1
    pending = client.get("/operations/alerts/outbox?status=pending")
    assert pending.status_code == 200
    assert len([x for x in pending.json() if x["alert_code"] == "synthetic_test_alert"]) == 1


def test_alert_outbox_retry_requires_admin_and_cannot_retry_sent(client: TestClient, monkeypatch):
    main.app.dependency_overrides[get_current_actor] = lambda: Actor("ops-curator", "curator")
    monkeypatch.setattr(main, "operations_alerts", lambda db, actor: {"alerts": [
        {"code": "synthetic_retry", "severity": "warning", "resource_id": "r1", "message": "test"}
    ]})
    queued = client.post("/operations/alerts/enqueue").json()
    row_id = client.get("/operations/alerts/outbox").json()[0]["alert_id"]
    main.app.dependency_overrides[get_current_actor] = lambda: Actor("ops-admin", "admin")
    retried = client.post(f"/operations/alerts/outbox/{row_id}/retry")
    assert retried.status_code == 200, retried.text
    assert retried.json()["status"] == "pending"


def test_alert_outbox_list_role_restriction(client: TestClient):
    assert client.get("/operations/alerts/outbox").status_code == 403


def test_operations_alerts_include_slo_objective_breach(client: TestClient, monkeypatch):
    main.app.dependency_overrides[get_current_actor] = lambda: Actor("ops-curator", "curator")
    monkeypatch.setattr(main, "_operations_slo_report", lambda db: {
        "objectives": {"promotion_success_ratio": {"status": "breached"}}
    })
    response = client.get("/operations/alerts")
    assert response.status_code == 200, response.text
    assert any(x["code"] == "slo_objective_breached" for x in response.json()["alerts"])


def test_operations_alerts_report_failed_scheduled_backup(client: TestClient):
    from datetime import datetime, timedelta, timezone
    from medusa.database import get_session
    from medusa.domain.models import BiologicalBackupPolicy, BiologicalBackupRun

    main.app.dependency_overrides[get_current_actor] = lambda: Actor("ops-curator", "curator")
    session_gen = main.app.dependency_overrides[get_session]()
    db = next(session_gen)
    now = datetime.now(timezone.utc)
    try:
        db.add(BiologicalBackupPolicy(policy_id="alert-policy", enabled=True, interval_hours=24,
            retention_count=4, backup_dir="/tmp/medusa-alert-test", next_run_at=now + timedelta(hours=1),
            created_by="test", updated_by="test"))
        db.flush()
        db.add(BiologicalBackupRun(run_id="BACKUP-FAILED-TEST", policy_id="alert-policy", status="failed",
            scheduled_for=now - timedelta(hours=1), started_at=now - timedelta(hours=1), completed_at=now,
            report_json={}, error_message="synthetic failure", created_by="test"))
        db.commit()
    finally:
        db.close()
    response = client.get("/operations/alerts")
    assert response.status_code == 200, response.text
    assert any(x["code"] == "scheduled_backup_failed" and x["resource_id"] == "BACKUP-FAILED-TEST"
               for x in response.json()["alerts"])
