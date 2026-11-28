from __future__ import annotations

from fastapi.testclient import TestClient

from medusa.api.main import app
from medusa.security import Actor, get_current_actor


def test_observability_summary_is_descriptive_and_nonclinical(client: TestClient):
    response = client.get("/operations/observability/summary")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["application_version"] == "4.63.0"
    assert payload["database_dialect"] == "sqlite"
    assert payload["counts"]["promotion_executions"] == 0
    assert payload["promotion_duration_seconds"]["sample_count"] == 0
    assert "No biological or clinical meaning" in payload["interpretation"]


def test_operational_alerts_and_ledger_scan_are_clear_on_empty_ledger(client: TestClient):
    app.dependency_overrides[get_current_actor] = lambda: Actor("ops-curator", "curator")
    alerts = client.get("/operations/alerts")
    integrity = client.get("/operations/integrity/ledger")
    assert alerts.status_code == 200, alerts.text
    assert alerts.json()["status"] == "clear"
    assert alerts.json()["alert_count"] == 0
    assert integrity.status_code == 200, integrity.text
    assert integrity.json()["status"] == "pass"


def test_ledger_integrity_check_is_persisted_with_digest(client: TestClient):
    app.dependency_overrides[get_current_actor] = lambda: Actor("ops-curator", "curator")
    created = client.post("/operations/integrity/ledger/checks")
    assert created.status_code == 201, created.text
    payload = created.json()
    assert payload["check_type"] == "ledger_integrity"
    assert payload["status"] == "pass"
    assert payload["report_digest_valid"] is True
    rows = client.get("/operations/checks?check_type=ledger_integrity")
    assert rows.status_code == 200, rows.text
    assert any(x["check_id"] == payload["check_id"] for x in rows.json())


def test_alert_and_integrity_endpoints_require_curator(client: TestClient):
    # The fixture's default actor is researcher.
    assert client.get("/operations/alerts").status_code == 403
    assert client.get("/operations/integrity/ledger").status_code == 403
    assert client.post("/operations/integrity/ledger/checks").status_code == 403


def test_external_restore_drill_report_requires_admin_and_is_digest_bound(client: TestClient):
    body = {"check_type": "restore_drill", "status": "pass",
            "report": {"database_engine": "sqlite", "restore_performed": True,
                       "integrity_check": "ok", "alembic_revision": "0019_operational_observability_checks"}}
    assert client.post("/operations/checks", json=body).status_code == 403
    app.dependency_overrides[get_current_actor] = lambda: Actor("ops-admin", "admin")
    response = client.post("/operations/checks", json=body)
    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["check_type"] == "restore_drill"
    assert payload["report_digest_valid"] is True


def test_database_readiness_reports_connection_and_unknown_migration_without_alembic_table(client: TestClient):
    app.dependency_overrides[get_current_actor] = lambda: Actor("ops-curator", "curator")
    response = client.get("/operations/database/readiness")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["database_ping"] == "ok"
    assert payload["database_dialect"] == "sqlite"
    # The FastAPI test fixture creates metadata directly; it does not run Alembic.
    assert payload["schema_current"] is False
    assert payload["status"] == "warning"


def test_external_operational_check_rejects_invalid_type_or_oversized_report(client: TestClient):
    app.dependency_overrides[get_current_actor] = lambda: Actor("ops-admin", "admin")
    invalid = client.post("/operations/checks", json={
        "check_type": "biological_truth", "status": "pass", "report": {}
    })
    assert invalid.status_code == 422
    oversized = client.post("/operations/checks", json={
        "check_type": "backup_verification", "status": "pass", "report": {"payload": "x" * 200_001}
    })
    assert oversized.status_code == 413
