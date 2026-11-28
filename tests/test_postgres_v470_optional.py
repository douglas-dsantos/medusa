"""Optional live PostgreSQL schema and compare-and-swap concurrency checks."""
from __future__ import annotations

import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, inspect, text

from postgres_test_helpers import assert_postgres_revision_at_least

POSTGRES_URL = os.getenv("MEDUSA_TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not POSTGRES_URL, reason="MEDUSA_TEST_POSTGRES_URL not configured")


def test_postgres_v470_schema_and_atomic_backup_schedule_claim():
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    policy_id = f"v470-probe-{uuid.uuid4().hex[:12]}"
    old = datetime.now(timezone.utc) - timedelta(minutes=1)
    new = old + timedelta(hours=24)
    try:
        with engine.connect() as connection:
            tables = set(inspect(connection).get_table_names())
            required = {"biological_operational_slo_policies", "biological_backup_policies",
                        "biological_backup_runs", "biological_alert_outbox"}
            assert required.issubset(tables)
            revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            assert_postgres_revision_at_least(revision, "0021_operational_capacity_assessments")
        with engine.begin() as connection:
            connection.execute(text("""
                INSERT INTO biological_backup_policies
                (policy_id, enabled, interval_hours, retention_count, backup_dir, next_run_at,
                 last_run_at, created_by, updated_by, created_at, updated_at)
                VALUES (:id, TRUE, 24, 3, '/tmp/medusa-pg-probe', :old, NULL,
                        'test', 'test', :old, :old)
            """), {"id": policy_id, "old": old})

        def competing_claim():
            with engine.begin() as connection:
                return connection.execute(text("""
                    UPDATE biological_backup_policies
                    SET next_run_at=:new
                    WHERE policy_id=:id AND next_run_at=:old
                """), {"id": policy_id, "old": old, "new": new}).rowcount

        with engine.connect() as first:
            transaction = first.begin()
            changed = first.execute(text("""
                UPDATE biological_backup_policies SET next_run_at=:new
                WHERE policy_id=:id AND next_run_at=:old
            """), {"id": policy_id, "old": old, "new": new}).rowcount
            assert changed == 1
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(competing_claim)
                time.sleep(0.2)
                transaction.commit()
                assert future.result(timeout=10) == 0
    finally:
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM biological_backup_policies WHERE policy_id=:id"), {"id": policy_id})
        engine.dispose()
