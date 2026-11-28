from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import DBAPIError

from postgres_test_helpers import assert_postgres_revision_at_least, pg_ident

POSTGRES_URL = os.getenv("MEDUSA_TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not POSTGRES_URL, reason="MEDUSA_TEST_POSTGRES_URL not configured")


def test_postgres_v412_schema_is_at_expected_head():
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            revision = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            assert_postgres_revision_at_least(revision, "0025_temporal_contextual_evidence")
            tables = set(inspect(conn).get_table_names())
            assert {"biological_evidence_contexts", "biological_context_stratification_assessments"}.issubset(tables)
    finally:
        engine.dispose()


def test_postgres_v412_stratification_assessment_is_append_only():
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            outer = conn.begin()
            assessment_id = f"PG-CTX-ASSESS-{uuid.uuid4().hex[:10]}"
            conn.execute(text("""
                INSERT INTO biological_context_stratification_assessments
                (assessment_id,status,filters_json,report_json,report_digest,created_by,created_at)
                VALUES (:id,'insufficient_data','{}','{}',:digest,'pg-test',:created)
            """), {"id": assessment_id, "digest": "a" * 64, "created": datetime.now(timezone.utc)})
            savepoint = conn.begin_nested()
            with pytest.raises(DBAPIError):
                conn.execute(text("UPDATE biological_context_stratification_assessments SET status='descriptive' WHERE assessment_id=:id"), {"id": assessment_id})
            savepoint.rollback()
            savepoint = conn.begin_nested()
            with pytest.raises(DBAPIError):
                conn.execute(text("DELETE FROM biological_context_stratification_assessments WHERE assessment_id=:id"), {"id": assessment_id})
            savepoint.rollback()
            outer.rollback()
    finally:
        engine.dispose()


def test_postgres_v412_context_tables_have_age_and_temporal_constraints():
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            constraints = {x["name"] for x in inspect(conn).get_check_constraints("biological_evidence_contexts")}
            assert {"ck_bioevctx_age_range", "ck_bioevctx_age_unit_required", "ck_bioevctx_time_unit_required", "ck_bioevctx_period_range", "ck_bioevctx_temporal_design"}.issubset(constraints)
            indexes = {x["name"] for x in inspect(conn).get_indexes("biological_evidence_contexts")}
            assert {"ix_bioevctx_taxon_domain", "ix_bioevctx_tissue_lifestage", "ix_bioevctx_evidence_time"}.issubset(indexes)
    finally:
        engine.dispose()


def test_postgres_v412_immutable_triggers_are_installed():
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            expected = (
                pg_ident("trg_biological_evidence_contexts_no_update_delete"),
                pg_ident("trg_biological_context_stratification_assessments_no_update_delete"),
            )
            rows = conn.execute(text("""
                SELECT event_object_table, trigger_name
                FROM information_schema.triggers
                WHERE trigger_name IN (:trg_ctx, :trg_assess)
            """), {"trg_ctx": expected[0], "trg_assess": expected[1]}).all()
            names = {x[1] for x in rows}
            for name in expected:
                assert name in names
    finally:
        engine.dispose()
