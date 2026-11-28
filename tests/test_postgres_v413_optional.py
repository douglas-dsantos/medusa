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

TABLES = (
    "biological_context_ontology_mappings",
    "biological_context_ontology_mapping_reviews",
    "biological_cohort_flow_records",
    "biological_cohort_comparability_assessments",
)


def test_postgres_v413_schema_is_at_expected_head():
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            revision = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            assert_postgres_revision_at_least(revision, "0027_evidence_harmonization_quality_signals")
            tables = set(inspect(conn).get_table_names())
            assert set(TABLES).issubset(tables)
    finally:
        engine.dispose()


def test_postgres_v413_all_new_tables_have_append_only_triggers():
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


def test_postgres_v413_flow_constraints_exist():
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            checks = {c["name"] for c in inspect(conn).get_check_constraints("biological_cohort_flow_records")}
            assert {"ck_biocohort_screened", "ck_biocohort_eligible", "ck_biocohort_temporal_design",
                    "ck_biocohort_missingness_mechanism"}.issubset(checks)
    finally:
        engine.dispose()


def test_postgres_v413_flow_append_only_trigger_blocks_update_and_delete():
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            outer = conn.begin()
            evidence_id = conn.execute(text("SELECT evidence_id FROM biological_network_evidence LIMIT 1")).scalar()
            now_utc = datetime.now(timezone.utc)
            if evidence_id is None:
                suffix = uuid.uuid4().hex[:10]
                src_node_id = f"PG-SRC-{suffix}"
                dst_node_id = f"PG-DST-{suffix}"
                edge_id = f"PG-EDGE-{suffix}"
                evidence_id = f"PG-EVID-{suffix}"
                for nid in (src_node_id, dst_node_id):
                    conn.execute(text("""
                        INSERT INTO biological_network_nodes
                        (node_id,label,node_type,organism_code,identifiers,domain_codes,description,synthetic,created_by,created_at)
                        VALUES (:nid,:nid,'gene','synthetic','[]'::json,'[]'::json,'pg v413 fixture',true,'pg-test',:created)
                    """), {"nid": nid, "created": now_utc})
                conn.execute(text("""
                    INSERT INTO biological_network_edges
                    (edge_id,source_node_id,target_node_id,relation_type,directed,effect_polarity,evidence_class,
                     causal_status,source_type,source_reference,evidence_note,context,created_by,created_at)
                    VALUES (:eid,:src,:dst,'association',true,'unknown','hypothesis',
                            'unknown','internal_reference','pg-v413-synthetic','pg v413 fixture','{}'::json,'pg-test',:created)
                """), {"eid": edge_id, "src": src_node_id, "dst": dst_node_id, "created": now_utc})
                conn.execute(text("""
                    INSERT INTO biological_network_evidence
                    (evidence_id,edge_id,source_type,source_reference,evidence_class,evidence_direction,
                     evidence_level,study_design,claim_scope,domain_codes,mechanism_codes,study_context,limitations,created_by,created_at)
                    VALUES (:evid,:eid,'internal_reference','pg-v413-synthetic','hypothesis','unclear',
                            'E0','in_silico','unknown','[]'::json,'[]'::json,'{}'::json,'[]'::json,'pg-test',:created)
                """), {"evid": evidence_id, "eid": edge_id, "created": now_utc})
            flow_id = f"PG-FLOW-{uuid.uuid4().hex[:10]}"
            conn.execute(text("""
                INSERT INTO biological_cohort_flow_records
                (flow_id,evidence_id,cohort_code,temporal_design,screened_n,eligible_n,enrolled_n,baseline_n,
                 followed_up_n,completed_n,analyzed_n,missingness_by_variable,missingness_mechanism,
                 missingness_basis,denominator_notes,flow_digest,created_by,created_at)
                VALUES (:flow,:evidence,:cohort,'longitudinal',100,95,90,90,85,80,78,'{}'::json,
                        'not_reported','','synthetic PG test',:digest,'pg-test',:created)
            """), {"flow": flow_id, "evidence": evidence_id, "cohort": flow_id,
                  "digest": "a" * 64, "created": now_utc})
            for statement in (
                "UPDATE biological_cohort_flow_records SET completed_n=79 WHERE flow_id=:id",
                "DELETE FROM biological_cohort_flow_records WHERE flow_id=:id",
            ):
                savepoint = conn.begin_nested()
                with pytest.raises(DBAPIError):
                    conn.execute(text(statement), {"id": flow_id})
                savepoint.rollback()
            outer.rollback()
    finally:
        engine.dispose()


def test_postgres_v413_life_stage_mapping_requires_taxon():
    from sqlalchemy.exc import IntegrityError
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            outer = conn.begin()
            mapping_id = f"PG-LIFE-MAP-{uuid.uuid4().hex[:10]}"
            with pytest.raises(IntegrityError):
                conn.execute(text("""
                    INSERT INTO biological_context_ontology_mappings
                    (mapping_id,mapping_kind,source_namespace,source_identifier,source_label,
                     target_namespace,target_identifier,target_label,mapping_relation,taxon_id,
                     source_reference,mapping_digest,created_by,created_at)
                    VALUES (:id,'life_stage','MEDUSA_LIFE_STAGE','adult','adult',
                            'TEST_STAGE','adult-human','adult human','exact',NULL,
                            'synthetic-test',:digest,'pg-test',:created)
                """), {"id": mapping_id, "digest": "d" * 64, "created": datetime.now(timezone.utc)})
            outer.rollback()
    finally:
        engine.dispose()
