from __future__ import annotations

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
import pytest

from medusa.database import Base
from medusa.domain.models import BiologicalModuleRun, AuditEvent
from medusa.biology.persistence import append_run, verify_run


def test_biology_module_catalog_is_mounted_and_versioned(client):
    response = client.get("/biology/modules")
    assert response.status_code == 200
    body = response.json()
    assert body["core_version"] == "4.63.0"
    assert body["integration_release"] == "4.93.0-RI1"
    assert len(body["modules"]) == 10
    assert body["clinical_use_authorized"] is False


def test_ocr_endpoint_persists_immutable_provenance_and_digest(client):
    response = client.post("/biology/bioenergetics/ocr", json={
        "run_id": "BIO-OCR-INTEGRATION-001",
        "data_scope": "synthetic_only",
        "total_ocr": 100.0,
        "non_mitochondrial_ocr": 20.0,
        "rate_unit": "pmol/min",
        "normalization_denominator": 1000.0,
        "normalization_basis": "cells",
    })
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["result"]["corrected_ocr"] == 80.0
    assert body["result"]["normalized_value"] == 0.08
    assert body["digest_valid"] is True
    assert body["provenance"]["data_scope"] == "synthetic_only"
    assert body["clinical_use_authorized"] is False

    fetched = client.get("/biology/runs/BIO-OCR-INTEGRATION-001")
    assert fetched.status_code == 200
    assert fetched.json()["run_digest"] == body["run_digest"]

    duplicate = client.post("/biology/bioenergetics/ocr", json={
        "run_id": "BIO-OCR-INTEGRATION-001",
        "data_scope": "synthetic_only",
        "total_ocr": 100.0,
        "non_mitochondrial_ocr": 20.0,
        "rate_unit": "pmol/min",
    })
    assert duplicate.status_code == 409


def test_pathway_endpoint_requires_context_matched_evidence(client):
    shared = {"species": "Homo sapiens", "tissue": "unspecified", "cell_type": "HEK293T",
              "model_system": "cell_line", "condition": "synthetic_demo"}
    payload = {
        "run_id": "BIO-PATHWAY-001",
        "nodes": [
            {"node_id": "OMA1", "label": "OMA1", "level": "protein", "context": shared},
            {"node_id": "DELE1", "label": "DELE1", "level": "protein", "context": shared},
        ],
        "edges": [{
            "source": "OMA1", "target": "DELE1", "relation": "modifies",
            "evidence": {
                "source_id": "SYNTHETIC-EVIDENCE-001", "evidence_kind": "observational",
                "context": shared, "assay_or_design": "synthetic fixture",
                "result_summary": "Synthetic descriptive edge", "limitations": "No empirical evidence",
            },
            "direction": "directed", "causal_claim": False,
        }],
    }
    response = client.post("/biology/pathways/validate", json=payload)
    assert response.status_code == 201, response.text
    assert response.json()["result"]["node_count"] == 2
    assert response.json()["result"]["edge_count"] == 1

    invalid = dict(payload)
    invalid["run_id"] = "BIO-PATHWAY-002"
    invalid["edges"] = [dict(payload["edges"][0], causal_claim=True)]
    response = client.post("/biology/pathways/validate", json=invalid)
    assert response.status_code == 422
    assert "causal edge requires" in response.text


def test_mitochondrial_simulation_step_limit_is_enforced(client):
    response = client.post("/biology/mitochondria/simulate", json={
        "initial": {"healthy_pool": 1.0, "damaged_pool": 0.2},
        "rates": {"biogenesis": 0.1, "damage": 0.02, "repair": 0.01,
                   "mitophagy": 0.03, "fission": 0.1, "fusion": 0.1},
        "duration": 100.0,
        "dt": 0.0001,
    })
    assert response.status_code == 422


def test_review_gate_is_exposed_and_blocks_non_research_use(client):
    context = {"species": "Homo sapiens", "tissue": "unspecified", "cell_type": "unspecified",
               "model_system": "synthetic", "condition": "synthetic"}
    response = client.post("/biology/review-gate/assess", json={
        "bundle_id": "bundle-non-research",
        "context": context,
        "evidence": [],
        "observations": [],
        "model_outputs": [],
        "claims": [],
        "intended_use": "clinical_decision_support",
    })
    assert response.status_code == 201, response.text
    result = response.json()["result"]
    assert result["status"] == "blocked"
    assert result["clinical_use_authorized"] is False
    assert "intended_use_outside_research_exploration" in result["blockers"]


def test_biology_run_orm_is_append_only_and_audited():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    try:
        with Session(engine, expire_on_commit=False) as db:
            row = append_run(db, module_code="test_module", module_version="1.0.0",
                input_payload={"x": 1}, result_payload={"y": 2}, actor_id="tester",
                run_id="BIO-IMMUTABLE-001")
            assert verify_run(row)
            audit = db.scalars(select(AuditEvent).where(AuditEvent.resource_id == row.run_id)).first()
            assert audit is not None
            row.result_json = {"y": 3}
            with pytest.raises(ValueError, match="append-only"):
                db.commit()
            db.rollback()
            assert db.get(BiologicalModuleRun, "BIO-IMMUTABLE-001").result_json == {"y": 2}
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_remaining_biological_module_endpoints_are_mounted(client):
    context = {"species":"Homo sapiens", "tissue":"unspecified", "cell_type":"HEK293T",
               "model_system":"synthetic fixture", "condition":"synthetic"}
    evidence = {"source_id":"SYN-EV-001", "evidence_kind":"genetic_perturbation", "context":context,
                "assay_or_design":"synthetic perturbation fixture", "result_summary":"synthetic result",
                "limitations":"not empirical"}

    nutrient = client.post("/biology/nutrient-sensing/interpret", json={
        "energy_status":"low", "nutrient_status":"high", "growth_factor_status":"high"})
    assert nutrient.status_code == 201, nutrient.text
    assert nutrient.json()["result"]["ampk_state"] == "elevated_proxy"

    ocr_redox = client.post("/biology/bioenergetics/redox", json={"measurements":[{
        "code":"REDOX_SYN", "value":0.7, "unit":"a.u.", "assay":"synthetic assay",
        "biological_compartment":"matrix", "context_note":"synthetic context"}]})
    assert ocr_redox.status_code == 201, ocr_redox.text
    assert ocr_redox.json()["result"]["status"] == "descriptive_only"

    mito = client.post("/biology/mitochondria/simulate", json={
        "initial":{"healthy_pool":1.0,"damaged_pool":0.2,"fragmentation_proxy":0.4},
        "rates":{"biogenesis":0.1,"damage":0.02,"repair":0.01,"mitophagy":0.03,"fission":0.1,"fusion":0.1},
        "duration":1.0,"dt":0.1})
    assert mito.status_code == 201, mito.text
    assert mito.json()["result"]["point_count"] == 11

    prot = client.post("/biology/proteostasis/summarize", json={
        "misfolded_protein_burden_proxy":0.4,"chaperone_capacity_proxy":0.7,
        "degradation_capacity_proxy":0.5,"synthesis_load_proxy":0.6,"flux_evidence":"static_marker"})
    assert prot.status_code == 201, prot.text
    assert prot.json()["result"]["flux_status"] == "flux_not_established"

    sen = client.post("/biology/senescence/evaluate", json={
        "persistent_cell_cycle_arrest":"positive","p53_response":"positive","p21":"positive",
        "p16":"unknown","rb_pathway_suppression_of_e2f":"unknown","persistent_damage_response":"positive",
        "senescence_associated_beta_gal":"positive","lamin_b1_loss":"unknown","sasps_detected":"unknown"})
    assert sen.status_code == 201, sen.text
    assert sen.json()["result"]["interpretation"].startswith("senescence_compatible")

    sasp = client.post("/biology/sasp/describe", json={"context":context,"factors":[{
        "analyte":"IL6","value":1.2,"unit":"pg/mL","factor_class":"cytokine","assay":"synthetic ELISA",
        "evidence":evidence}]})
    assert sasp.status_code == 201, sasp.text
    assert sasp.json()["result"]["factor_count"] == 1

    ev = client.post("/biology/extracellular-vesicles/review", json={
        "source_context":context,"recipient_context":context,"isolation_method":"synthetic isolation",
        "characterization_methods":["size distribution","marker panel"],"cargo_detected":True,
        "uptake_evidence":True,"functional_readout":True,"perturbation_or_depletion_control":True,
        "contaminant_controls":True,"evidence":[evidence]})
    assert ev.status_code == 201, ev.text
    assert ev.json()["result"]["evidence_level"] == "functional_transfer_supported_within_declared_context"

    interorgan = client.post("/biology/interorgan/routes", json={
        "signals":[{"sender_organ":"liver","receiver_organ":"muscle","mediator":"candidate factor",
            "source_context":context,"receiver_context":context,"evidence":evidence}],
        "origin":"liver","destination":"muscle"})
    assert interorgan.status_code == 201, interorgan.text
    assert len(interorgan.json()["result"]["candidate_routes"]) == 1

    listing = client.get("/biology/runs?limit=100")
    assert listing.status_code == 200, listing.text
    assert len(listing.json()["items"]) >= 8


def test_module_execution_requires_research_role(client):
    from medusa.api.main import app
    from medusa.security import Actor, get_current_actor

    app.dependency_overrides[get_current_actor] = lambda: Actor("read-only-user", "viewer")
    try:
        response = client.post("/biology/nutrient-sensing/interpret", json={
            "energy_status":"low","nutrient_status":"adequate","growth_factor_status":"adequate"})
        assert response.status_code == 403
    finally:
        app.dependency_overrides[get_current_actor] = lambda: Actor("test-researcher", "researcher")
