"""Optional live PostgreSQL checks; run with MEDUSA_TEST_POSTGRES_URL."""
from __future__ import annotations

import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from postgres_test_helpers import assert_postgres_revision_at_least

POSTGRES_URL = os.getenv("MEDUSA_TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not POSTGRES_URL, reason="MEDUSA_TEST_POSTGRES_URL not configured")


def test_postgres_v460_schema_head_and_immutable_operational_check_trigger():
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            tables = set(inspect(connection).get_table_names())
            required = {
                "biological_network_promotion_execution_plans",
                "biological_network_promotion_execution_events",
                "biological_network_promotion_execution_idempotency",
                "biological_network_promotion_execution_leases",
                "biological_operational_checks",
            }
            assert required.issubset(tables)
            revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            assert_postgres_revision_at_least(revision, "0021_operational_capacity_assessments")
            trigger_names = connection.execute(text("""
                SELECT t.tgname FROM pg_trigger t
                JOIN pg_class c ON c.oid=t.tgrelid
                WHERE NOT t.tgisinternal AND c.relname='biological_operational_checks'
            """)).scalars().all()
            assert any("no_update_delete" in name for name in trigger_names)
            constraints = inspect(connection).get_unique_constraints("biological_network_promotion_execution_leases")
            names = {x.get("name") for x in constraints}
            assert "uq_biopromo_lease_execution" in names
    finally:
        engine.dispose()


def test_postgres_unique_constraint_serializes_concurrent_duplicate_claims():
    """Verify PostgreSQL blocks a second duplicate key until the first transaction resolves."""
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    table_name = f"medusa_v460_probe_{uuid.uuid4().hex[:12]}"
    try:
        with engine.begin() as connection:
            connection.execute(text(f'CREATE TABLE "{table_name}" (claim_key TEXT PRIMARY KEY)'))

        def competing_insert():
            try:
                with engine.begin() as connection:
                    connection.execute(text(f'INSERT INTO "{table_name}" (claim_key) VALUES (:key)'), {"key": "same-plan"})
                return "inserted"
            except IntegrityError:
                return "rejected_duplicate"

        with engine.connect() as first:
            transaction = first.begin()
            first.execute(text(f'INSERT INTO "{table_name}" (claim_key) VALUES (:key)'), {"key": "same-plan"})
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(competing_insert)
                time.sleep(0.25)
                transaction.commit()
                result = future.result(timeout=10)
        assert result == "rejected_duplicate"
    finally:
        with engine.begin() as connection:
            connection.execute(text(f'DROP TABLE IF EXISTS "{table_name}"'))
        engine.dispose()
