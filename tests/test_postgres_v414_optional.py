from __future__ import annotations

import os

import pytest
from sqlalchemy import create_engine, inspect, text

from postgres_test_helpers import assert_postgres_revision_at_least, pg_ident

POSTGRES_URL = os.getenv("MEDUSA_TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not POSTGRES_URL, reason="MEDUSA_TEST_POSTGRES_URL not configured")

TABLES = (
    "biological_ontology_release_records",
    "biological_context_ontology_release_uses",
    "biological_cohort_stage_details",
    "biological_cohort_visit_missingness",
    "biological_study_quality_assessments",
)


def test_postgres_v414_schema_is_at_expected_head():
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            revision = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            assert_postgres_revision_at_least(revision, "0027_evidence_harmonization_quality_signals")
            assert set(TABLES).issubset(set(inspect(conn).get_table_names()))
    finally:
        engine.dispose()


def test_postgres_v414_all_new_tables_have_append_only_triggers():
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            rows = conn.execute(text("""
                SELECT event_object_table, trigger_name
                FROM information_schema.triggers
                WHERE trigger_name LIKE 'trg_%'
            """)).all()
            names = {row[1] for row in rows}
            for table in TABLES:
                assert pg_ident(f"trg_{table}_no_update_delete") in names
    finally:
        engine.dispose()


def test_postgres_v414_expected_constraints_and_uniqueness_exist():
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            inspector = inspect(conn)
            stage_checks = {item["name"] for item in inspector.get_check_constraints("biological_cohort_stage_details")}
            visit_checks = {item["name"] for item in inspector.get_check_constraints("biological_cohort_visit_missingness")}
            assert {"ck_biocohort_stage_counts", "ck_biocohort_stage_unit"}.issubset(stage_checks)
            assert {"ck_biocohort_visit_missing_counts", "ck_biocohort_visit_missing_reason"}.issubset(visit_checks)
            missingness_columns = {item["name"] for item in inspector.get_columns("biological_cohort_visit_missingness")}
            assert "not_assessed_n" in missingness_columns
            uniques = {item["name"] for item in inspector.get_unique_constraints("biological_ontology_release_records")}
            assert "uq_bioontology_release_version" in uniques
    finally:
        engine.dispose()


def test_postgres_v414_study_quality_has_no_aggregate_score_column():
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            columns = {item["name"] for item in inspect(conn).get_columns("biological_study_quality_assessments")}
            assert "signals_json" in columns
            assert "report_digest" in columns
            assert "overall_score" not in columns
            assert "composite_quality_score" not in columns
    finally:
        engine.dispose()
