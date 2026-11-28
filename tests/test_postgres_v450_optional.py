"""Optional smoke test against an already-migrated PostgreSQL instance."""
import os
import pytest
from sqlalchemy import create_engine, inspect, text

from postgres_test_helpers import assert_postgres_revision_at_least

POSTGRES_URL = os.getenv("MEDUSA_TEST_POSTGRES_URL")


@pytest.mark.skipif(not POSTGRES_URL, reason="MEDUSA_TEST_POSTGRES_URL not configured")
def test_postgres_v450_schema_and_immutable_trigger():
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
            triggers = connection.execute(text("""
                SELECT t.tgname FROM pg_trigger t
                JOIN pg_class c ON c.oid=t.tgrelid
                WHERE NOT t.tgisinternal
                  AND c.relname='biological_network_promotion_execution_idempotency'
            """)).scalars().all()
            assert any("no_update_delete" in name for name in triggers)
    finally:
        engine.dispose()
