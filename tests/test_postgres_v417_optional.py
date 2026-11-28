from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from postgres_test_helpers import assert_postgres_revision_at_least, pg_ident

POSTGRES_URL = os.getenv("MEDUSA_TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not POSTGRES_URL, reason="MEDUSA_TEST_POSTGRES_URL not configured")

TABLES = (
    "biological_evidence_synthesis_protocol_versions",
    "biological_evidence_synthesis_protocol_amendments",
    "biological_evidence_synthesis_analysis_plans",
    "biological_evidence_synthesis_protocol_selections",
    "biological_evidence_synthesis_protocol_selection_snapshots",
)


def _insert_protocol(conn, suffix: str, version: str = "1.0.0") -> str:
    protocol_version_id = f"PG-PROTO-{suffix}"
    conn.execute(text("""
        INSERT INTO biological_evidence_synthesis_protocol_versions
        (protocol_version_id, protocol_id, protocol_version, protocol_title, review_type,
         question_framework, question_json, inclusion_criteria_json, exclusion_criteria_json,
         primary_outcomes_json, secondary_outcomes_json, eligible_study_designs_json,
         target_domains_json, protocol_status, screening_policy, registration_reference,
         registration_date, supersedes_protocol_version_id, protocol_digest, created_by, created_at)
        VALUES (:id, :protocol_id, :version, 'PostgreSQL synthetic protocol fixture',
         'systematic_review', 'PICO', CAST(:question AS json), CAST(:inc AS json), CAST(:exc AS json),
         CAST(:primary AS json), CAST(:secondary AS json), CAST(:designs AS json), CAST(:domains AS json),
         'registered', 'dual_independent_with_adjudication', 'https://example.org/pg-protocol',
         NULL, NULL, :digest, 'pg-test', :created)
    """), {
        "id": protocol_version_id, "protocol_id": f"PG-PROTO-LOGICAL-{suffix}", "version": version,
        "question": '{"population":"synthetic","intervention_or_exposure":"x","comparator":"y","outcome":"z"}',
        "inc": '["synthetic inclusion"]', "exc": '[]', "primary": '["synthetic outcome"]',
        "secondary": '[]', "designs": '["observational"]', "domains": '[]',
        "digest": "a" * 64, "created": datetime.now(timezone.utc),
    })
    return protocol_version_id


def test_postgres_v417_schema_is_at_expected_head():
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            revision = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            assert_postgres_revision_at_least(revision, "0030_synthesis_protocol_governance")
            assert set(TABLES).issubset(set(inspect(conn).get_table_names()))
    finally:
        engine.dispose()


def test_postgres_v417_append_only_triggers_exist_on_all_new_tables():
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


def test_postgres_v417_protocol_version_uniqueness_and_immutable_trigger():
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            outer = conn.begin()
            suffix = uuid.uuid4().hex[:10]
            _insert_protocol(conn, suffix)
            savepoint = conn.begin_nested()
            with pytest.raises(IntegrityError):
                conn.execute(text("""
                    INSERT INTO biological_evidence_synthesis_protocol_versions
                    (protocol_version_id, protocol_id, protocol_version, protocol_title, review_type,
                     question_framework, question_json, inclusion_criteria_json, exclusion_criteria_json,
                     primary_outcomes_json, secondary_outcomes_json, eligible_study_designs_json,
                     target_domains_json, protocol_status, screening_policy, registration_reference,
                     protocol_digest, created_by, created_at)
                    VALUES (:id,:protocol_id,'1.0.0','Duplicate version','systematic_review','PICO',
                    CAST(:question AS json),CAST(:inc AS json),CAST(:exc AS json),CAST(:outcomes AS json),
                    CAST(:secondary AS json),CAST(:designs AS json),CAST(:domains AS json),'registered',
                    'dual_independent_with_adjudication','https://example.org/pg',:digest,'pg-test',:created)
                """), {"id": f"PG-PROTO-DUP-{suffix}", "protocol_id": f"PG-PROTO-LOGICAL-{suffix}",
                      "question": '{"population":"s","intervention_or_exposure":"x","comparator":"y","outcome":"z"}',
                      "inc": '["x"]', "exc": '[]', "outcomes": '["x"]', "secondary": '[]',
                      "designs": '["observational"]', "domains": '[]', "digest": "b" * 64,
                      "created": datetime.now(timezone.utc)})
            savepoint.rollback()
            savepoint = conn.begin_nested()
            with pytest.raises(DBAPIError):
                conn.execute(text("UPDATE biological_evidence_synthesis_protocol_versions SET protocol_title='changed' WHERE protocol_version_id=:id"), {"id": f"PG-PROTO-{suffix}"})
            savepoint.rollback()
            outer.rollback()
    finally:
        engine.dispose()


def test_postgres_v417_analysis_plan_is_unique_per_protocol_version():
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            outer = conn.begin()
            suffix = uuid.uuid4().hex[:10]
            protocol_id = _insert_protocol(conn, suffix)
            def insert_plan(plan_id: str):
                conn.execute(text("""
                    INSERT INTO biological_evidence_synthesis_analysis_plans
                    (plan_id, protocol_version_id, protocol_digest, synthesis_approach,
                     planned_effect_measures_json, statistical_model, heterogeneity_methods_json,
                     missing_data_strategy, missing_data_assumptions, dependence_handling,
                     unit_harmonization, subgroup_plan_json, sensitivity_plan_json,
                     small_study_effects_plan, multiplicity_plan, planned_software,
                     analysis_code_digest, plan_status, plan_digest, created_by, created_at)
                    VALUES (:id,:protocol,:pd,'narrative',CAST('[]' AS json),'not_applicable',
                     CAST('["not_planned"]' AS json),'report_only','Describe missingness.',
                     'not_applicable','not_specified',CAST('[]' AS json),CAST('[]' AS json),
                     'Not planned.','Not specified.','Not specified.',NULL,'finalized',:digest,'pg-test',:created)
                """), {"id": plan_id, "protocol": protocol_id, "pd": "a" * 64,
                      "digest": "c" * 64, "created": datetime.now(timezone.utc)})
            insert_plan(f"PG-PLAN-{suffix}")
            savepoint = conn.begin_nested()
            with pytest.raises(IntegrityError):
                insert_plan(f"PG-PLAN-DUP-{suffix}")
            savepoint.rollback()
            outer.rollback()
    finally:
        engine.dispose()


def test_postgres_v417_protocol_amendment_predecessor_foreign_key_is_enforced():
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            outer = conn.begin()
            with pytest.raises(IntegrityError):
                conn.execute(text("""
                    INSERT INTO biological_evidence_synthesis_protocol_amendments
                    (amendment_id, protocol_id, predecessor_protocol_version_id,
                     successor_protocol_version_id, reason, reason_category,
                     timing_relative_to_results, changed_fields_json, amendment_digest,
                     created_by, created_at)
                    VALUES (:id,'missing-protocol',:missing,:missing,'Test reason',
                    'administrative','before_screening',CAST('["title"]' AS json),:digest,'pg-test',:created)
                """), {"id": f"PG-AMEND-{uuid.uuid4().hex[:10]}", "missing": "DOES-NOT-EXIST",
                      "digest": "d" * 64, "created": datetime.now(timezone.utc)})
            outer.rollback()
    finally:
        engine.dispose()
