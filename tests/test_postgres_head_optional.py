"""Optional PostgreSQL schema/trigger check at Alembic head (0044)."""
from __future__ import annotations

import os
import uuid

import pytest
from sqlalchemy import create_engine, inspect, text

POSTGRES_URL = os.getenv("MEDUSA_TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not POSTGRES_URL, reason="MEDUSA_TEST_POSTGRES_URL not configured")


def test_postgres_head_0044_schema_and_trigger_identifier_fit():
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            assert revision == "0044_multiomics_bioinformatics_registry"
            tables = set(inspect(connection).get_table_names())
            assert "transcriptomics_interpretive_audits" in tables
            assert "multiomics_analyses" in tables
            assert "multiomics_analysis_links" in tables

            for tbl, trg in (
                ("transcriptomics_interpretive_audits", "trg_tx_interpretive_audits_no_update_delete"),
                ("multiomics_analyses", "trg_multiomics_analyses_no_update_delete"),
                ("multiomics_analysis_links", "trg_multiomics_links_no_update_delete"),
            ):
                trigger_names = connection.execute(
                    text("""
                        SELECT tgname FROM pg_trigger
                        WHERE tgrelid = to_regclass(:tbl)
                          AND NOT tgisinternal
                    """),
                    {"tbl": tbl},
                ).scalars().all()
                assert trg in trigger_names
                assert len(trg) <= 63
    finally:
        engine.dispose()


def test_postgres_head_0044_append_only_trigger_blocks_update_and_delete():
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    suffix = uuid.uuid4().hex[:10]
    ds_id = f"DS-PG-{suffix}"
    tx_id = f"TX-PG-{suffix}"
    audit_id = f"TXA-PG-{suffix}"
    try:
        with engine.connect() as connection:
            tx = connection.begin()
            connection.execute(text(
                "INSERT INTO datasets (dataset_id, name, version, source_type, access_status, created_at) "
                "VALUES (:ds, 'pg probe', '1', 'synthetic', 'approved', now())"
            ), {"ds": ds_id})
            connection.execute(text("""
                INSERT INTO transcriptomics_analyses
                (analysis_id, dataset_id, analysis_status, data_scope, metadata_json, sample_manifest_json,
                 qc_report_json, result_report_json, artifact_manifest_json, analysis_digest, created_by, created_at)
                VALUES (:tx, :ds, 'completed', 'synthetic', '{}'::json, '[]'::json,
                        '{}'::json, '{}'::json, '{}'::json, :dig, 'pytest', now())
            """), {"tx": tx_id, "ds": ds_id, "dig": "a" * 64})
            connection.execute(text("""
                INSERT INTO transcriptomics_interpretive_audits
                (audit_id, analysis_id, dataset_id, data_scope, audit_status,
                 baseline_contrast_id, perturbed_contrast_id, request_json, report_json, audit_digest, created_by, created_at)
                VALUES (:aid, :tx, :ds, 'synthetic', 'completed', 'base', 'pert',
                        '{}'::json, '{}'::json, :dig, 'pytest', now())
            """), {"aid": audit_id, "tx": tx_id, "ds": ds_id, "dig": "b" * 64})

            mv_id = f"pg_mv_{tx_id}"[:150]
            run_id = f"pg_run_{tx_id}"[:110]
            blink_id = f"pg_blink_{tx_id}"[:110]
            tlink_id = f"pg_tlink_{tx_id}"[:110]

            connection.execute(text("""
                INSERT INTO model_versions (
                    model_version_id, model_name, version, purpose, validation_status, created_at
                ) VALUES (
                    :mvid, 'pg_test_model', '1.0.0', 'pg append-only trigger check', 'experimental', NOW()
                )
            """), {"mvid": mv_id})

            connection.execute(text("""
                INSERT INTO biological_module_runs (
                    run_id, module_code, module_version, input_json, result_json, provenance_json,
                    run_digest, run_status, data_scope, created_by, created_at
                ) VALUES (
                    :rid, 'coupled_mqc_mtupr', '1.0.0', CAST(:empty_obj AS json), CAST(:empty_obj AS json),
                    CAST(:empty_obj AS json), :dig, 'completed', 'synthetic_only', 'pg_head_test', NOW()
                )
            """), {"rid": run_id, "empty_obj": "{}", "dig": "c" * 64})

            connection.execute(text("""
                INSERT INTO biological_run_links (
                    link_id, run_id, link_kind, model_version_id, relation,
                    link_context_json, created_by, created_at
                ) VALUES (
                    :blid, :rid, 'model_component', :mvid, 'identifiability_context',
                    CAST(:empty_obj AS json), 'pg_head_test', NOW()
                )
            """), {"blid": blink_id, "rid": run_id, "mvid": mv_id, "empty_obj": "{}"})

            connection.execute(text("""
                INSERT INTO transcriptomics_analysis_links (
                    link_id, analysis_id, link_kind, model_version_id, relation,
                    context_json, rationale, created_by, created_at
                ) VALUES (
                    :tlid, :tx, 'model_component', :mvid, 'model_context',
                    CAST(:empty_obj AS json), 'pg trigger check', 'pg_head_test', NOW()
                )
            """), {"tlid": tlink_id, "tx": tx_id, "mvid": mv_id, "empty_obj": "{}"})

            mo_id = f"MO-PG-{suffix}"
            molink_id = f"pg_molink_{suffix}"
            connection.execute(text("""
                INSERT INTO multiomics_analyses
                (analysis_id, dataset_id, modality, analysis_status, data_scope, study_accession,
                 metadata_json, sample_manifest_json, qc_report_json, result_report_json,
                 artifact_manifest_json, analysis_digest, created_by, created_at)
                VALUES (:moid, :ds, 'proteomics', 'completed', 'synthetic', 'PXD-PG-001',
                        '{}'::json, '[]'::json, '{}'::json, '{}'::json, '{}'::json, :dig, 'pg_head_test', NOW())
            """), {"moid": mo_id, "ds": ds_id, "dig": "d" * 64})

            connection.execute(text("""
                INSERT INTO multiomics_analysis_links (
                    link_id, analysis_id, link_kind, model_version_id, relation,
                    context_json, rationale, created_by, created_at
                ) VALUES (
                    :molid, :moid, 'model_component', :mvid, 'candidate_proxy_mapping',
                    CAST(:empty_obj AS json), 'pg trigger check', 'pg_head_test', NOW()
                )
            """), {"molid": molink_id, "moid": mo_id, "mvid": mv_id, "empty_obj": "{}"})

            installed_triggers = {
                row[0]
                for row in connection.execute(text(
                    "SELECT DISTINCT trigger_name FROM information_schema.triggers WHERE trigger_schema = 'public'"
                )).fetchall()
            }
            for expected_trg in (
                "trg_biological_module_runs_no_update_delete",
                "trg_biological_run_links_no_update_delete",
                "trg_transcriptomics_analyses_no_update_delete",
                "trg_transcriptomics_analysis_links_no_update_delete",
                "trg_tx_interpretive_audits_no_update_delete",
                "trg_multiomics_analyses_no_update_delete",
                "trg_multiomics_links_no_update_delete",
            ):
                assert expected_trg in installed_triggers

            for update_sql, delete_sql, params in (
                (
                    "UPDATE transcriptomics_interpretive_audits SET audit_status='blocked' WHERE audit_id=:aid",
                    "DELETE FROM transcriptomics_interpretive_audits WHERE audit_id=:aid",
                    {"aid": audit_id},
                ),
                (
                    "UPDATE transcriptomics_analyses SET analysis_status='blocked' WHERE analysis_id=:tx",
                    "DELETE FROM transcriptomics_analyses WHERE analysis_id=:tx",
                    {"tx": tx_id},
                ),
                (
                    "UPDATE transcriptomics_analysis_links SET relation='mutated' WHERE link_id=:tlid",
                    "DELETE FROM transcriptomics_analysis_links WHERE link_id=:tlid",
                    {"tlid": tlink_id},
                ),
                (
                    "UPDATE biological_module_runs SET run_status='blocked' WHERE run_id=:rid",
                    "DELETE FROM biological_module_runs WHERE run_id=:rid",
                    {"rid": run_id},
                ),
                (
                    "UPDATE biological_run_links SET relation='mutated' WHERE link_id=:blid",
                    "DELETE FROM biological_run_links WHERE link_id=:blid",
                    {"blid": blink_id},
                ),
                (
                    "UPDATE multiomics_analyses SET analysis_status='blocked' WHERE analysis_id=:moid",
                    "DELETE FROM multiomics_analyses WHERE analysis_id=:moid",
                    {"moid": mo_id},
                ),
                (
                    "UPDATE multiomics_analysis_links SET relation='mutated' WHERE link_id=:molid",
                    "DELETE FROM multiomics_analysis_links WHERE link_id=:molid",
                    {"molid": molink_id},
                ),
            ):
                sp_upd = connection.begin_nested()
                with pytest.raises(Exception):
                    connection.execute(text(update_sql), params)
                sp_upd.rollback()

                sp_del = connection.begin_nested()
                with pytest.raises(Exception):
                    connection.execute(text(delete_sql), params)
                sp_del.rollback()

            tx.rollback()
    finally:
        engine.dispose()
