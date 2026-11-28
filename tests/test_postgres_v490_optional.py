from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from postgres_test_helpers import assert_postgres_revision_at_least

POSTGRES_URL = os.getenv("MEDUSA_TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not POSTGRES_URL, reason="MEDUSA_TEST_POSTGRES_URL not configured")


def _insert_contract(conn, suffix: str, version: str | None = None):
    contract_id = f"PG-CONTRACT-{suffix}"
    contract_version = version or f"1.0.{suffix}"
    conn.execute(text("""
        INSERT INTO biological_data_contracts
        (contract_id, resource_type, contract_version, status, contract_digest, contract_json,
         supersedes_contract_id, created_by, created_at)
        VALUES (:id, :type, :version, 'draft', :digest, CAST(:contract AS json), NULL, 'pg-test', :created)
    """), {"id": contract_id, "type": "dataset", "version": contract_version,
          "digest": "a" * 64, "contract": '{"contract_format":"medusa-data-contract/1"}',
          "created": datetime.now(timezone.utc)})
    return contract_id


def test_postgres_v490_schema_is_at_expected_head():
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            revision = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            assert_postgres_revision_at_least(revision, "0022_scientific_platform_governance")
            tables = set(__import__("sqlalchemy").inspect(conn).get_table_names())
            assert {"biological_data_contracts", "biological_data_classifications", "biological_governance_assessments"}.issubset(tables)
    finally:
        engine.dispose()


def test_postgres_v490_contract_append_only_triggers():
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            outer = conn.begin()
            contract_id = _insert_contract(conn, uuid.uuid4().hex[:8])
            savepoint = conn.begin_nested()
            with pytest.raises(DBAPIError):
                conn.execute(text("UPDATE biological_data_contracts SET status='active' WHERE contract_id=:id"), {"id": contract_id})
            savepoint.rollback()
            savepoint = conn.begin_nested()
            with pytest.raises(DBAPIError):
                conn.execute(text("DELETE FROM biological_data_contracts WHERE contract_id=:id"), {"id": contract_id})
            savepoint.rollback()
            outer.rollback()
    finally:
        engine.dispose()


def test_postgres_v490_classification_append_only_triggers():
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            outer = conn.begin()
            classification_id = f"PG-CLASS-{uuid.uuid4().hex[:12]}"
            conn.execute(text("""
                INSERT INTO biological_data_classifications
                (classification_id, resource_type, resource_id, classification, access_status, basis,
                 rationale, license_reference, authorization_reference, governance_reference,
                 terms_reviewed, supersedes_classification_id, declared_by, created_at)
                VALUES (:id,'dataset','PG-SYN-DATASET','synthetic','pending','test','test',NULL,NULL,NULL,
                        false,NULL,'pg-test',:created)
            """), {"id": classification_id, "created": datetime.now(timezone.utc)})
            savepoint = conn.begin_nested()
            with pytest.raises(DBAPIError):
                conn.execute(text("UPDATE biological_data_classifications SET rationale='changed' WHERE classification_id=:id"), {"id": classification_id})
            savepoint.rollback()
            savepoint = conn.begin_nested()
            with pytest.raises(DBAPIError):
                conn.execute(text("DELETE FROM biological_data_classifications WHERE classification_id=:id"), {"id": classification_id})
            savepoint.rollback()
            outer.rollback()
    finally:
        engine.dispose()


def test_postgres_v490_governance_assessment_append_only_triggers():
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            outer = conn.begin()
            assessment_id = f"PG-GOV-{uuid.uuid4().hex[:12]}"
            conn.execute(text("""
                INSERT INTO biological_governance_assessments
                (assessment_id, status, report_digest, report_json, created_by, created_at)
                VALUES (:id,'insufficient_data',:digest,CAST(:report AS json),'pg-test',:created)
            """), {"id": assessment_id, "digest": "b" * 64, "report": '{"status":"insufficient_data"}',
                  "created": datetime.now(timezone.utc)})
            savepoint = conn.begin_nested()
            with pytest.raises(DBAPIError):
                conn.execute(text("UPDATE biological_governance_assessments SET status='pass' WHERE assessment_id=:id"), {"id": assessment_id})
            savepoint.rollback()
            savepoint = conn.begin_nested()
            with pytest.raises(DBAPIError):
                conn.execute(text("DELETE FROM biological_governance_assessments WHERE assessment_id=:id"), {"id": assessment_id})
            savepoint.rollback()
            outer.rollback()
    finally:
        engine.dispose()


def test_postgres_v490_contract_resource_version_is_unique():
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            outer = conn.begin()
            suffix = uuid.uuid4().hex[:8]
            version = f"99.99.{int(suffix, 16) % 100000}"
            _insert_contract(conn, suffix, version=version)
            savepoint = conn.begin_nested()
            with pytest.raises(IntegrityError):
                conn.execute(text("""
                    INSERT INTO biological_data_contracts
                    (contract_id, resource_type, contract_version, status, contract_digest, contract_json,
                     supersedes_contract_id, created_by, created_at)
                    VALUES (:id,'dataset',:version,'draft',:digest,CAST(:contract AS json),NULL,'pg-test',:created)
                """), {"id": f"PG-CONTRACT-DUP-{uuid.uuid4().hex[:8]}", "version": version,
                      "digest": "c" * 64, "contract": '{}', "created": datetime.now(timezone.utc)})
            savepoint.rollback()
            outer.rollback()
    finally:
        engine.dispose()


def test_postgres_v490_supersedes_foreign_key_is_enforced():
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            outer = conn.begin()
            with pytest.raises(IntegrityError):
                conn.execute(text("""
                    INSERT INTO biological_data_contracts
                    (contract_id, resource_type, contract_version, status, contract_digest, contract_json,
                     supersedes_contract_id, created_by, created_at)
                    VALUES (:id,'dataset',:version,'draft',:digest,CAST(:contract AS json),:missing,'pg-test',:created)
                """), {"id": f"PG-CONTRACT-FK-{uuid.uuid4().hex[:8]}", "version": f"88.0.{uuid.uuid4().int % 100000}",
                      "digest": "d" * 64, "contract": '{}', "missing": "NOT-A-REAL-CONTRACT",
                      "created": datetime.now(timezone.utc)})
            outer.rollback()
    finally:
        engine.dispose()
