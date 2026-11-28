"""Optional PostgreSQL capacity/schema checks; requires a disposable migrated database."""
from __future__ import annotations

import os
import uuid

import pytest
from sqlalchemy import create_engine, inspect, text

from postgres_test_helpers import assert_postgres_revision_at_least

POSTGRES_URL = os.getenv("MEDUSA_TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not POSTGRES_URL, reason="MEDUSA_TEST_POSTGRES_URL not configured")


def test_postgres_v480_capacity_schema_and_report_tables():
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            assert connection.execute(text("SELECT 1")).scalar_one() == 1
            assert connection.execute(text("SELECT pg_database_size(current_database())")).scalar_one() > 0
            revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            assert_postgres_revision_at_least(revision, "0021_operational_capacity_assessments")
            tables = set(inspect(connection).get_table_names())
            assert {"biological_capacity_assessments", "biological_retention_simulations"}.issubset(tables)
            # Planner estimates must be available without exposing SQL or relation names from user input.
            estimate = connection.execute(text(
                "SELECT GREATEST(c.reltuples, 0)::bigint FROM pg_class c WHERE c.oid = to_regclass(:name)"
            ), {"name": "biological_alert_outbox"}).scalar_one_or_none()
            assert estimate is not None
    finally:
        engine.dispose()


def test_postgres_v480_immutable_report_trigger_blocks_update_and_delete():
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    probe = f"V480-PG-PROBE-{uuid.uuid4().hex[:12]}"
    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            connection.execute(text("""
                INSERT INTO biological_capacity_assessments
                (assessment_id, status, report_digest, report_json, created_by, created_at)
                VALUES (:id, 'pass', :digest, '{}'::json, 'pytest', now())
            """), {"id": probe, "digest": "0" * 64})
            update_savepoint = connection.begin_nested()
            with pytest.raises(Exception):
                connection.execute(text("UPDATE biological_capacity_assessments SET status='warning' WHERE assessment_id=:id"), {"id": probe})
            update_savepoint.rollback()
            delete_savepoint = connection.begin_nested()
            with pytest.raises(Exception):
                connection.execute(text("DELETE FROM biological_capacity_assessments WHERE assessment_id=:id"), {"id": probe})
            delete_savepoint.rollback()
            transaction.rollback()  # Remove the probe insert without mutating an append-only row.
    finally:
        engine.dispose()
