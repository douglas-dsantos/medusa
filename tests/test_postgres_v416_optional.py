from __future__ import annotations

import os
import pytest
from sqlalchemy import create_engine, inspect, text

from postgres_test_helpers import assert_postgres_revision_at_least, pg_ident

POSTGRES_URL = os.getenv("MEDUSA_TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not POSTGRES_URL, reason="MEDUSA_TEST_POSTGRES_URL not configured")

TABLES = (
    "biological_evidence_results",
    "biological_evidence_result_appraisal_links",
    "biological_evidence_synthesis_readiness",
)


def test_postgres_v416_schema_is_at_expected_head():
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            revision = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            assert_postgres_revision_at_least(revision, "0029_result_level_evidence_synthesis")
            assert set(TABLES).issubset(set(inspect(conn).get_table_names()))
    finally:
        engine.dispose()


def test_postgres_v416_new_tables_have_append_only_triggers():
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            names = {row[0] for row in conn.execute(text("""
                SELECT trigger_name FROM information_schema.triggers
                WHERE trigger_name LIKE 'trg_%'
            """))}
            for table in TABLES:
                assert pg_ident(f"trg_{table}_no_update_delete") in names
    finally:
        engine.dispose()


def test_postgres_v416_expected_constraints_exist():
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            inspector = inspect(conn)
            result_checks = {x["name"] for x in inspector.get_check_constraints("biological_evidence_results")}
            readiness_checks = {x["name"] for x in inspector.get_check_constraints("biological_evidence_synthesis_readiness")}
            assert {"ck_bio_result_role", "ck_bio_result_effect_measure", "ck_bio_result_ci_bounds"}.issubset(result_checks)
            assert {"ck_bio_synthesis_result_count", "ck_bio_synthesis_readiness_status"}.issubset(readiness_checks)
    finally:
        engine.dispose()


def test_postgres_v416_appraisal_link_is_unique_per_result_and_assessment():
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            constraints = inspect(conn).get_unique_constraints("biological_evidence_result_appraisal_links")
            names = {x["name"] for x in constraints}
            assert "uq_bio_result_appraisal_link" in names
    finally:
        engine.dispose()
