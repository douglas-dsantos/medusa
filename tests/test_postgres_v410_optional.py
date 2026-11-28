"""Optional PostgreSQL integration checks for V4.10.0; requires a disposable migrated DB."""
from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import DBAPIError

from postgres_test_helpers import assert_postgres_revision_at_least

POSTGRES_URL = os.getenv("MEDUSA_TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not POSTGRES_URL, reason="MEDUSA_TEST_POSTGRES_URL not configured")


def test_postgres_v410_schema_and_evidence_contract_constraints():
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            assert conn.execute(text("SELECT 1")).scalar_one() == 1
            revision = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            assert_postgres_revision_at_least(revision, "0023_scientific_knowledge_graph_evidence")
            inspector = inspect(conn)
            columns = {item["name"] for item in inspector.get_columns("biological_network_evidence")}
            assert {"study_design", "claim_scope", "causal_inference_basis", "domain_codes", "mechanism_codes"}.issubset(columns)
            checks = {item["name"] for item in inspector.get_check_constraints("biological_network_evidence")}
            assert {"ck_bionevidence_study_design", "ck_bionevidence_claim_scope",
                    "ck_bionevidence_causal_scope", "ck_bionevidence_causal_basis_scope"}.issubset(checks)
            assert "biological_knowledge_graph_assessments" in set(inspector.get_table_names())
    finally:
        engine.dispose()


def test_postgres_v410_causal_evidence_check_constraint_rejects_observational_design():
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            transaction = conn.begin()
            suffix = uuid.uuid4().hex[:10]
            node_a, node_b, edge = f"PG-KG-A-{suffix}", f"PG-KG-B-{suffix}", f"PG-KG-E-{suffix}"
            for node in (node_a, node_b):
                conn.execute(text("""
                    INSERT INTO biological_network_nodes
                    (node_id,label,node_type,organism_code,taxon_id,identifiers,domain_codes,description,synthetic,created_by,created_at)
                    VALUES (:id,'Synthetic test node','gene','synthetic',NULL,'[]'::json,'[]'::json,'PG integration test',true,'pytest',:created)
                """), {"id": node, "created": datetime.now(timezone.utc)})
            conn.execute(text("""
                INSERT INTO biological_network_edges
                (edge_id,source_node_id,target_node_id,relation_type,directed,effect_polarity,evidence_class,causal_status,confidence,source_type,source_reference,evidence_note,context,created_by,created_at)
                VALUES (:edge,:a,:b,'physical_interaction',true,'unknown','experimental','association_only',NULL,'internal_reference','pg-test','PG integration test','{}'::json,'pytest',:created)
            """), {"edge": edge, "a": node_a, "b": node_b, "created": datetime.now(timezone.utc)})
            savepoint = conn.begin_nested()
            with pytest.raises(DBAPIError):
                conn.execute(text("""
                    INSERT INTO biological_network_evidence
                    (evidence_id,edge_id,source_type,source_reference,evidence_class,evidence_direction,evidence_level,
                     study_design,claim_scope,causal_inference_basis,domain_codes,mechanism_codes,study_context,limitations,source_release,created_by,created_at)
                    VALUES (:id,:edge,'doi','10.0000/pg-test','experimental','supports','E1','observational','causal_evidence',
                            'Unsupported causal wording in an observational study.','[]'::json,'[]'::json,'{}'::json,'[]'::json,NULL,'pytest',:created)
                """), {"id": f"PG-KG-EVID-{suffix}", "edge": edge, "created": datetime.now(timezone.utc)})
            savepoint.rollback()
            transaction.rollback()
    finally:
        engine.dispose()


def test_postgres_v410_knowledge_graph_assessment_is_append_only():
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            transaction = conn.begin()
            assessment_id = f"PG-KG-ASSESS-{uuid.uuid4().hex[:12]}"
            conn.execute(text("""
                INSERT INTO biological_knowledge_graph_assessments
                (assessment_id,status,report_digest,report_json,created_by,created_at)
                VALUES (:id,'insufficient_data',:digest,'{}'::json,'pytest',:created)
            """), {"id": assessment_id, "digest": "a" * 64, "created": datetime.now(timezone.utc)})
            savepoint = conn.begin_nested()
            with pytest.raises(DBAPIError):
                conn.execute(text("UPDATE biological_knowledge_graph_assessments SET status='pass' WHERE assessment_id=:id"), {"id": assessment_id})
            savepoint.rollback()
            savepoint = conn.begin_nested()
            with pytest.raises(DBAPIError):
                conn.execute(text("DELETE FROM biological_knowledge_graph_assessments WHERE assessment_id=:id"), {"id": assessment_id})
            savepoint.rollback()
            transaction.rollback()
    finally:
        engine.dispose()
