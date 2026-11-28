"""Optional PostgreSQL 16 integration tests covering Marcos 5, 6 and 7 contracts.

Run against a migrated PostgreSQL database by exporting ``MEDUSA_TEST_POSTGRES_URL``.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
import os
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

from medusa.api.main import app
from medusa.database import get_session
from medusa.domain.models import AuditEvent, UserAccount
from medusa.domain.research_services import seed_core_sources, seed_mechanisms
from medusa.domain.services import new_id, seed_domains
from medusa.security import Actor, get_current_actor, hash_password
from postgres_test_helpers import assert_postgres_revision_at_least, pg_ident

POSTGRES_URL = os.getenv("MEDUSA_TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not POSTGRES_URL, reason="MEDUSA_TEST_POSTGRES_URL not configured")

_REQUIRED_M5_M6_TABLES = {
    "biological_module_runs",
    "biological_run_links",
    "model_versions",
    "validation_protocols",
    "validation_runs",
    "transcriptomics_analyses",
    "multiomics_analyses",
    "audit_events",
}


@contextmanager
def _pg_test_client(actor: Actor | None = None) -> Iterator[tuple[TestClient, object]]:
    """Bind TestClient(app) to an outer-rolled-back PostgreSQL transaction using SAVEPOINTs."""
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    conn = engine.connect()
    outer_tx = conn.begin()
    PgTestSession = sessionmaker(
        bind=conn,
        autoflush=False,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    )

    with PgTestSession() as seed_session:
        seed_domains(seed_session)
        seed_mechanisms(seed_session)
        seed_core_sources(seed_session)

    def _override_get_session() -> Iterator[Session]:
        session = PgTestSession()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_session] = _override_get_session
    if actor is not None:
        app.dependency_overrides[get_current_actor] = lambda: actor

    try:
        with TestClient(app) as client:
            yield client, conn
    finally:
        app.dependency_overrides.clear()
        outer_tx.rollback()
        conn.close()
        engine.dispose()


def test_postgres_marco5_6_7_schema_head_and_triggers() -> None:
    engine = create_engine(POSTGRES_URL, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            revision = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            assert_postgres_revision_at_least(revision, "0044_multiomics_bioinformatics_registry")
            tables = set(inspect(conn).get_table_names())
            missing = _REQUIRED_M5_M6_TABLES - tables
            assert not missing, f"Missing expected PostgreSQL tables: {sorted(missing)}"

            triggers = conn.execute(
                text(
                    """
                    SELECT c.relname, t.tgname
                    FROM pg_trigger t
                    JOIN pg_class c ON c.oid = t.tgrelid
                    WHERE NOT t.tgisinternal
                      AND c.relname IN ('biological_module_runs', 'biological_run_links')
                    """
                )
            ).all()
            found = {(row[0], row[1]) for row in triggers}
            assert ("biological_module_runs", pg_ident("trg_biological_module_runs_no_update_delete")) in found
            assert ("biological_run_links", pg_ident("trg_biological_run_links_no_update_delete")) in found
    finally:
        engine.dispose()


def test_postgres_marco5_physiology_and_run_links_append_only() -> None:
    suffix = uuid.uuid4().hex[:8].upper()
    dataset_id = f"DATASET-PG-M5-{suffix}"
    run_id = f"ORG-PG-BRAIN-{suffix}"

    with _pg_test_client(Actor("pg-m5-researcher", "researcher")) as (client, conn):
        ds_res = client.post(
            "/datasets",
            json={
                "dataset_id": dataset_id,
                "name": "PostgreSQL Marco 5 synthetic cohort",
                "version": "1.0",
                "source_type": "synthetic",
                "access_status": "approved",
            },
        )
        assert ds_res.status_code == 201, ds_res.text

        phys_res = client.post(
            "/biology/physiology/organs/brain/run",
            json={
                "run_id": run_id,
                "dataset_id": dataset_id,
                "context": {
                    "species": "Homo sapiens",
                    "tissue": "cerebral_cortex",
                    "cell_type": "neuron_glia_proxy",
                    "model_system": "synthetic_in_silico",
                    "condition": "pg_m5_validation",
                },
                "duration": 3.0,
                "dt": 0.05,
                "inputs": {
                    "metabolic_stress_load": 0.65,
                    "inflammatory_injury_drive": 0.45,
                    "vascular_nutrient_supply": 0.55,
                    "compensatory_gain": 0.85,
                    "reparative_support": 0.35,
                },
            },
        )
        assert phys_res.status_code == 201, phys_res.text
        body = phys_res.json()
        assert body["run_id"] == run_id
        assert body["digest_valid"] is True
        assert body["clinical_use_authorized"] is False

        det = client.get(f"/biology/physiology/runs/{run_id}")
        assert det.status_code == 200, det.text
        lin = client.get(f"/biology/physiology/runs/{run_id}/lineage")
        assert lin.status_code == 200, lin.text
        assert lin.json()["linkage_manifest_valid"] is True
        assert lin.json()["link_count"] >= 1

        crate = client.get(f"/fair/physiology/runs/{run_id}/ro-crate")
        assert crate.status_code == 200, crate.text
        assert crate.json()["clinical_use_authorized"] is False
        prov = client.get(f"/fair/physiology/runs/{run_id}/prov?format=turtle")
        assert prov.status_code == 200, prov.text
        assert "prov:Entity" in prov.text

        # PostgreSQL append-only triggers must forbid UPDATE and DELETE on persisted M5 rows.
        for sql in (
            "UPDATE biological_module_runs SET run_status = 'blocked' WHERE run_id = :run_id",
            "DELETE FROM biological_module_runs WHERE run_id = :run_id",
            "UPDATE biological_run_links SET link_kind = 'output_variable' WHERE run_id = :run_id",
            "DELETE FROM biological_run_links WHERE run_id = :run_id",
        ):
            sp = conn.begin_nested()
            with pytest.raises(DBAPIError):
                conn.execute(text(sql), {"run_id": run_id})
            sp.rollback()


def test_postgres_marco6_interventions_validation_and_triggers() -> None:
    suffix = uuid.uuid4().hex[:8].upper()
    dataset_id = f"DATASET-PG-M6-{suffix}"
    model_id = f"MODEL-PG-M6-{suffix}"
    hyp_run_id = f"INTV-PG-{suffix}"
    val_run_id = f"VAL4-PG-{suffix}"

    risk_codes = (
        "loss_of_cell_identity",
        "genomic_instability",
        "tumorigenicity_abnormal_proliferation",
        "immune_reaction",
        "fibrosis",
        "ectopic_tissue",
        "arrhythmogenesis",
        "organ_toxicity",
        "impaired_barrier_or_vascular_integration",
        "transient_benefit",
        "lack_of_durability",
    )
    ctx = {
        "species": "Mus musculus",
        "tissue": "skeletal muscle",
        "cell_type": "myofiber_and_progenitor_proxy",
        "model_system": "synthetic_in_silico",
        "condition": "pg_m6_validation",
    }

    with _pg_test_client(Actor("pg-m6-researcher", "researcher")) as (client, conn):
        assert (
            client.post(
                "/datasets",
                json={
                    "dataset_id": dataset_id,
                    "name": "PostgreSQL Marco 6 cohort",
                    "version": "1.0",
                    "source_type": "synthetic",
                    "access_status": "approved",
                },
            ).status_code
            == 201
        )
        assert (
            client.post(
                "/model-versions",
                json={
                    "model_version_id": model_id,
                    "model_name": "PG M6 baseline model",
                    "version": "0.1.0",
                    "purpose": "PostgreSQL trigger and gate G0-G5 contract verification",
                    "validation_status": "experimental",
                    "code_digest": "b" * 64,
                    "training_dataset_id": dataset_id,
                },
            ).status_code
            == 201
        )

        hyp_res = client.post(
            "/biology/interventions/hypotheses/run",
            json={
                "run_id": hyp_run_id,
                "hypothesis_code": "H13-PG-M6-01",
                "title": "PostgreSQL M6 selectivity screen",
                "scientific_question": "Verify PostgreSQL append-only storage of intervention hypotheses.",
                "estimand_or_target_outcome": "Counterfactual progenitor proxy trend.",
                "modality_code": "epigenetic_or_lineage_stability_modulation",
                "intended_use": "research_exploration",
                "context": ctx,
                "target_mechanism_codes": ["AGE-03"],
                "target_organ_ids": ["ORG-MUSCLE"],
                "target_domain_ids": ["DOM-008"],
                "off_target_organ_ids": ["ORG-LIVER"],
                "selectivity_hypothesis": {
                    "expected_selectivity_rationale": "Tissue-restricted kinetic shift.",
                    "selectivity_index_assumption": 3.5,
                    "pleiotropy_concerns": ["ecm_shift"],
                    "compensatory_feedback_routes": ["cori_feedback"],
                    "cell_identity_safeguard_assessed": True,
                    "durability_follow_up_planned": True,
                },
                "safety_risk_assessments": [
                    {
                        "risk_code": rc,
                        "severity": "low",
                        "mitigation_or_monitoring": f"Preclinical safety assay panel for {rc}.",
                        "evidence_basis": "preclinical_monitoring_design",
                    }
                    for rc in risk_codes
                ],
                "negative_and_contradictory_evidence": [
                    {
                        "source_id": "NEG-PG-01",
                        "summary": "Continuous activation risked identity drift.",
                        "context_match": "analogous_species_or_tissue",
                        "resolution_status": "partially_explained",
                    }
                ],
                "dataset_id": dataset_id,
                "physiology_or_cellular_model_code": "epigenetic_remodeling",
                "duration": 4.0,
                "dt": 0.05,
            },
        )
        assert hyp_res.status_code == 201, hyp_res.text
        assert hyp_res.json()["clinical_use_authorized"] is False

        val_res = client.post(
            "/biology/validation-layers/evaluate",
            json={
                "run_id": val_run_id,
                "subject_label": "PostgreSQL Layer 3-4 validation check",
                "objective": "Verify Layer 3-4 gates and PostgreSQL immutability.",
                "intended_use": "research_exploration",
                "model_version_id": model_id,
                "dataset_id": dataset_id,
                "intervention_run_id": hyp_run_id,
                "layer1_2_internal_verified": True,
                "layer3_internal_checks": {
                    "split_unit": "participant",
                    "repeated_measures_present": True,
                    "preprocessing_fitted_on_training_only": True,
                    "external_dataset_distinct_from_training": True,
                    "calibration_assessed": True,
                    "residual_and_failure_modes_documented": True,
                    "out_of_distribution_bounds_declared": True,
                    "synthetic_only_source": True,
                },
                "layer4_external_biological": {
                    "target_context": ctx,
                    "protein_or_functional_assays": [],
                    "independent_external_cohorts_count": 0,
                    "independent_labs_count": 0,
                },
                "g5_utility_safety": {
                    "benefit_risk_dossier_present": True,
                    "clinical_certification_authorized": True,
                },
            },
        )
        assert val_res.status_code == 201, val_res.text
        v_result = val_res.json()["result"]
        assert v_result["clinical_use_authorized"] is False
        assert v_result["promotion_gates"]["G4"]["status"] == "blocked"
        assert v_result["promotion_gates"]["G5"]["status"] == "blocked"

        lin = client.get(f"/biology/interventions/runs/{val_run_id}/lineage")
        assert lin.status_code == 200, lin.text
        assert lin.json()["link_count"] >= 1

        fair_prov = client.get(f"/fair/interventions/runs/{val_run_id}/prov?format=jsonld")
        assert fair_prov.status_code == 200, fair_prov.text
        assert fair_prov.json()["clinical_use_authorized"] is False

        for target_id in (hyp_run_id, val_run_id):
            sp = conn.begin_nested()
            with pytest.raises(DBAPIError):
                conn.execute(
                    text("DELETE FROM biological_module_runs WHERE run_id = :run_id"),
                    {"run_id": target_id},
                )
            sp.rollback()
            sp = conn.begin_nested()
            with pytest.raises(DBAPIError):
                conn.execute(
                    text("UPDATE biological_run_links SET link_kind = 'output_variable' WHERE run_id = :run_id"),
                    {"run_id": target_id},
                )
            sp.rollback()


def test_postgres_marco7_cors_and_auth_roundtrip(monkeypatch: pytest.MonkeyPatch) -> None:
    suffix = uuid.uuid4().hex[:8].lower()
    username = f"pg.operator.{suffix}"
    password = f"MedusaPG-{suffix}-StrongKey!"
    monkeypatch.setenv("MEDUSA_JWT_SECRET_KEY", "medusa-postgres-m7-test-jwt-secret-key-at-least-32-chars")

    with _pg_test_client(actor=None) as (client, conn):
        # Insert real UserAccount inside the rolled-back PG transaction and test real JWT flow.
        with Session(bind=conn, autoflush=False, expire_on_commit=False, join_transaction_mode="create_savepoint") as db:
            db.add(
                UserAccount(
                    username=username,
                    password_hash=hash_password(password),
                    role="researcher",
                    is_active=True,
                )
            )
            db.add(
                AuditEvent(
                    event_id=new_id("AUD"),
                    actor_id="pg-m7-test",
                    action="auth.account_created",
                    resource_type="user_account",
                    resource_id=username,
                    reason="PostgreSQL Marco 7 auth & CORS verification",
                    details={"role": "researcher"},
                )
            )
            db.commit()

        preflight = client.options(
            "/auth/token",
            headers={
                "Origin": "http://127.0.0.1:5173",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "Authorization,Content-Type",
            },
        )
        assert preflight.status_code == 200
        assert preflight.headers.get("access-control-allow-origin") == "http://127.0.0.1:5173"

        login = client.post("/auth/token", json={"username": username, "password": password})
        assert login.status_code == 200, login.text
        token = login.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}", "Origin": "http://127.0.0.1:5173"}

        me = client.get("/auth/me", headers=headers)
        assert me.status_code == 200
        assert me.json() == {"username": username, "role": "researcher"}

        atlas = client.get("/biology/organs/atlas", headers=headers)
        assert atlas.status_code == 200
        assert atlas.json()["total_organs"] == 8
        assert atlas.json()["epistemic_limits"]["clinical_use_authorized"] is False

        catalog = client.get("/biology/interventions/catalog", headers=headers)
        assert catalog.status_code == 200
        assert catalog.json()["clinical_use_authorized"] is False

        ri_reports = client.get("/biology/transcriptomics/gse134986/ri-reports", headers=headers)
        assert ri_reports.status_code == 200
        ri_payload = ri_reports.json()
        assert ri_payload["available_report_count"] == 10
        assert ri_payload["bundle"]["frozen_integrity_verified"] is True
        assert ri_payload["epistemic_boundaries"]["clinical_use_authorized"] is False

        vc_list = client.get("/biological-network/evidence-synthesis/variance-component-benchmarks", headers=headers)
        assert vc_list.status_code == 200
        assert "items" in vc_list.json()

        pl_list = client.get("/biological-network/evidence-synthesis/profile-likelihood-benchmarks", headers=headers)
        assert pl_list.status_code == 200
        assert "items" in pl_list.json()

        r_checks = client.get("/biological-network/evidence-synthesis/r-reference-checks", headers=headers)
        assert r_checks.status_code == 200
        assert r_checks.json()["clinical_use_authorized"] is False
        assert r_checks.json()["summary"]["total_scripts"] == 8

