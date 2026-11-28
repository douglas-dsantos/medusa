from datetime import datetime, timezone

from sqlalchemy import select
import pytest

from medusa.domain.models import BiologicalRunLink, BiologicalModuleRun, ModelVersion
from medusa.biology.persistence import verify_run


def _context():
    return {
        "species": "Homo sapiens",
        "tissue": "skeletal muscle",
        "cell_type": "HEK293T synthetic fixture",
        "model_system": "synthetic in_silico",
        "condition": "synthetic demonstration",
    }


def test_integrated_model_catalog_is_explicitly_experimental(client):
    response = client.get("/biology/integrated-models")
    assert response.status_code == 200
    payload = response.json()
    assert payload["integration_release"] == "4.93.0-RI2"
    assert len(payload["models"]) == 3
    assert all(item["validation_status"] == "experimental" for item in payload["models"])
    assert all(len(item["code_digest"]) == 64 for item in payload["models"])
    assert payload["clinical_use_authorized"] is False
    assert "not available" in payload["source_note"]


def test_coupled_mqc_mtupr_model_executes_and_persists_versioned_lineage(client):
    response = client.post("/biology/models/coupled-mqc-mtupr/simulate", json={
        "run_id": "BIO-RI2-COUPLED-001",
        "context": _context(),
        "duration": 2.0,
        "dt": 0.01,
        "max_output_points": 101,
        "inputs": {"environmental_stress": 0.3, "precursor_load": 0.25,
                   "protein_synthesis_load": 0.3},
    })
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["module_code"] == "coupled_mqc_mtupr_isr"
    assert body["module_version"] == "1.0.0"
    assert body["digest_valid"] is True
    assert body["provenance"]["integration_release"] == "4.93.0-RI2"
    assert body["provenance"]["implementation_origin"] == "specification_led_reimplementation"
    result = body["result"]
    assert len(result["trajectory"]) <= 101
    assert result["integration"]["method"] == "fixed_step_RK4"
    assert result["trajectory"][-1]["time"] == pytest.approx(2.0)
    assert result["scientific_scope"]["simulated_outputs_are_not_measurements"] is True

    lineage = client.get("/biology/runs/BIO-RI2-COUPLED-001/lineage")
    assert lineage.status_code == 200, lineage.text
    links = lineage.json()["links"]
    assert lineage.json()["linkage_manifest_valid"] is True
    assert len(lineage.json()["linkage_manifest_sha256"]) == 64
    assert sum(item["link_kind"] == "model_component" for item in links) == 3
    assert {item["model_version_id"] for item in links} == {
        "MEDUSA-BIO-MQC-1.0.0",
        "MEDUSA-BIO-MTUPR-ISR-1.0.0",
        "MEDUSA-BIO-MQC-MTUPR-ISR-1.0.0",
    }


def test_coupled_model_rejects_numerically_unbounded_request(client):
    response = client.post("/biology/models/coupled-mqc-mtupr/simulate", json={
        "context": _context(), "duration": 10.0, "dt": 0.1,
    })
    assert response.status_code == 422


def test_coupled_model_links_data_core_variable_and_synthetic_measurement(synthetic_setup):
    observed = synthetic_setup.post("/measurements", json={
        "measurement_id": "MEA-RI2-INPUT-001",
        "subject_id": "SUBJ-SYN-001",
        "dataset_id": "DATASET-SYN-001",
        "domain_id": "DOM-002",
        "variable_code": "SYNTHETIC_FEATURE_01",
        "value": 0.75,
        "unit": "arbitrary_unit",
        "observed_at": datetime(2026, 1, 1, tzinfo=timezone.utc).isoformat(),
        "method_id": "METHOD-SYN-001",
        "provenance": "observed",
        "quality_status": "valid",
    })
    assert observed.status_code == 201, observed.text
    response = synthetic_setup.post("/biology/models/coupled-mqc-mtupr/simulate", json={
        "run_id": "BIO-RI2-LINKS-001",
        "context": _context(),
        "duration": 1.0,
        "dt": 0.01,
        "output_variable_codes": {"energy_capacity": "SYNTHETIC_FEATURE_01"},
        "input_measurement_ids": ["MEA-RI2-INPUT-001"],
        "measurement_bindings": {"MEA-RI2-INPUT-001": "environmental_stress"},
    })
    assert response.status_code == 201, response.text
    assert response.json()["result"]["effective_inputs"]["environmental_stress"] == pytest.approx(0.75)
    assert response.json()["result"]["measurement_bindings_applied"] == {
        "MEA-RI2-INPUT-001": "environmental_stress"
    }
    lineage = synthetic_setup.get("/biology/runs/BIO-RI2-LINKS-001/lineage").json()
    assert any(x["link_kind"] == "output_variable" and x["variable_code"] == "SYNTHETIC_FEATURE_01" for x in lineage["links"])
    measurement_link = next(x for x in lineage["links"] if x["link_kind"] == "input_measurement")
    assert measurement_link["measurement_id"] == "MEA-RI2-INPUT-001"
    assert measurement_link["relation"] == "applied_synthetic_input"
    assert measurement_link["context"]["applied_to_model_input"] == "environmental_stress"
    # Linking an output proxy is not allowed to create a Measurement implicitly.
    assert synthetic_setup.get("/measurements/MEA-RI2-INPUT-001").status_code == 200
    assert lineage["automatic_evidence_adjudication"] is False


def test_coupled_model_links_evidence_without_claiming_automatic_support(client):
    claim = client.post("/evidence-claims", json={
        "claim_id": "CLAIM-RI2-TEST-001",
        "statement": "In the declared synthetic fixture, a candidate mechanism is associated with an abstract stress response.",
        "claim_type": "association",
        "evidence_level": "E1",
        "claim_status": "draft",
        "source_id": "SRC-HALLMARKS-2023",
        "species": "Homo sapiens",
        "tissue_or_context": "skeletal muscle",
        "limitations": ["synthetic test record; not empirical evidence"],
    })
    assert claim.status_code == 201, claim.text
    run = client.post("/biology/models/coupled-mqc-mtupr/simulate", json={
        "run_id": "BIO-RI2-EVIDENCE-001",
        "context": _context(),
        "duration": 1.0,
        "dt": 0.01,
        "evidence_links": [{
            "claim_id": "CLAIM-RI2-TEST-001",
            "relation": "background",
            "rationale": "Included as a provenance fixture only; it does not validate the simulated trajectory.",
        }],
    })
    assert run.status_code == 201, run.text
    lineage = client.get("/biology/runs/BIO-RI2-EVIDENCE-001/lineage").json()
    evidence_link = next(x for x in lineage["links"] if x["link_kind"] == "evidence_context")
    assert evidence_link["claim_id"] == "CLAIM-RI2-TEST-001"
    assert evidence_link["context"]["context_match"] == "match"
    assert lineage["automatic_evidence_adjudication"] is False


def test_model_links_and_module_runs_are_append_only(client):
    response = client.post("/biology/models/coupled-mqc-mtupr/simulate", json={
        "run_id": "BIO-RI2-IMMUTABLE-001", "context": _context(), "duration": 0.5, "dt": 0.01,
    })
    assert response.status_code == 201, response.text
    from medusa.api.main import app
    from medusa.database import get_session
    session_gen = app.dependency_overrides[get_session]()
    db = next(session_gen)
    try:
        row = db.get(BiologicalModuleRun, "BIO-RI2-IMMUTABLE-001")
        assert row and verify_run(row)
        link = db.scalar(select(BiologicalRunLink).where(BiologicalRunLink.run_id == row.run_id).limit(1))
        assert link is not None
        link.relation = "rewritten"
        with pytest.raises(ValueError, match="append-only"):
            db.commit()
        db.rollback()
    finally:
        try:
            next(session_gen)
        except StopIteration:
            pass


def test_measurement_binding_requires_normalized_unit_and_value(synthetic_setup):
    observed = synthetic_setup.post("/measurements", json={
        "measurement_id": "MEA-RI2-INPUT-OUT-OF-RANGE",
        "subject_id": "SUBJ-SYN-001",
        "dataset_id": "DATASET-SYN-001",
        "domain_id": "DOM-002",
        "variable_code": "SYNTHETIC_FEATURE_01",
        "value": 1.5,
        "unit": "arbitrary_unit",
        "observed_at": datetime(2026, 1, 1, tzinfo=timezone.utc).isoformat(),
        "method_id": "METHOD-SYN-001",
        "provenance": "observed",
        "quality_status": "valid",
    })
    assert observed.status_code == 201, observed.text
    response = synthetic_setup.post("/biology/models/coupled-mqc-mtupr/simulate", json={
        "run_id": "BIO-RI2-INPUT-RANGE-001",
        "context": _context(),
        "duration": 1.0,
        "dt": 0.01,
        "input_measurement_ids": ["MEA-RI2-INPUT-OUT-OF-RANGE"],
        "measurement_bindings": {"MEA-RI2-INPUT-OUT-OF-RANGE": "environmental_stress"},
    })
    assert response.status_code == 422
    assert "within [0, 1]" in response.text


def test_unbound_measurement_is_context_only_and_not_consumed(synthetic_setup):
    observed = synthetic_setup.post("/measurements", json={
        "measurement_id": "MEA-RI2-CONTEXT-ONLY-001",
        "subject_id": "SUBJ-SYN-001",
        "dataset_id": "DATASET-SYN-001",
        "domain_id": "DOM-002",
        "variable_code": "SYNTHETIC_FEATURE_01",
        "value": 0.9,
        "unit": "arbitrary_unit",
        "observed_at": datetime(2026, 1, 1, tzinfo=timezone.utc).isoformat(),
        "method_id": "METHOD-SYN-001",
        "provenance": "observed",
        "quality_status": "valid",
    })
    assert observed.status_code == 201, observed.text
    response = synthetic_setup.post("/biology/models/coupled-mqc-mtupr/simulate", json={
        "run_id": "BIO-RI2-CONTEXT-ONLY-001",
        "context": _context(),
        "duration": 0.5,
        "dt": 0.01,
        "input_measurement_ids": ["MEA-RI2-CONTEXT-ONLY-001"],
    })
    assert response.status_code == 201, response.text
    result = response.json()["result"]
    assert result["effective_inputs"]["environmental_stress"] == pytest.approx(0.2)
    lineage = synthetic_setup.get("/biology/runs/BIO-RI2-CONTEXT-ONLY-001/lineage").json()
    item = next(x for x in lineage["links"] if x["link_kind"] == "input_measurement")
    assert item["relation"] == "synthetic_context_reference"
    assert item["context"]["applied_to_model_input"] is None
