from __future__ import annotations
import os
import pytest
from sqlalchemy import create_engine, inspect, text

from postgres_test_helpers import assert_postgres_revision_at_least, pg_ident

POSTGRES_URL = os.getenv("MEDUSA_TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not POSTGRES_URL, reason="MEDUSA_TEST_POSTGRES_URL not configured")


def test_postgres_v425_schema_revision_and_append_only_triggers():
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            revision = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            assert_postgres_revision_at_least(revision, "0036_dependence_aware_inference")
            assert "biological_evidence_synthesis_dependence_inference_benchmarks" in set(inspect(conn).get_table_names())
            expected_tgname = pg_ident(
                "trg_biological_evidence_synthesis_dependence_inference_benchmarks_no_update_delete"
            )
            trigger_count = conn.execute(text("""
                SELECT COUNT(*) FROM pg_trigger
                WHERE tgrelid = to_regclass('biological_evidence_synthesis_dependence_inference_benchmarks')
                  AND NOT tgisinternal
                  AND tgname = :tgname
            """), {"tgname": expected_tgname}).scalar_one()
            assert trigger_count == 1
    finally:
        engine.dispose()
