from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone
from pathlib import Path

from medusa.api.main import app
from medusa.database import get_session
from medusa.domain.models import AuditEvent, BiologicalDomainModel, Dataset, MeasurementMethod, ResearchSubject, VariableDefinition
from medusa.fair.ro_crate import RO_CRATE_CONTEXT, RO_CRATE_PROFILE, export_gse134986_fair_crate
from medusa.security import Actor, get_current_actor


def _csv_bytes(headers, rows) -> bytes:
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(headers)
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def _create_tx_analysis(client, tmp_path, monkeypatch, analysis_id="TX-FAIR-001"):
    monkeypatch.setenv("MEDUSA_TRANSCRIPTOMICS_STORAGE", str(tmp_path / "tx-store"))
    samples = _csv_bytes(
        ["sample_id", "condition", "biological_replicate_id"],
        [
            ["S1", "control", "B1"],
            ["S2", "control", "B2"],
            ["S3", "control", "B3"],
            ["S4", "stress", "B4"],
            ["S5", "stress", "B5"],
            ["S6", "stress", "B6"],
        ],
    )
    matrix = _csv_bytes(
        ["gene_id", "gene_symbol", "S1", "S2", "S3", "S4", "S5", "S6"],
        [
            ["ENSG00000000001", "ATF3", 4.0, 4.1, 3.9, 5.2, 5.1, 5.3],
            ["ENSG00000000002", "ASNS", 4.2, 4.0, 4.1, 5.0, 5.2, 4.9],
            ["ENSG00000000003", "GAPDH", 6.0, 6.1, 5.9, 6.0, 6.1, 6.0],
        ],
    )
    metadata = {
        "analysis_id": analysis_id,
        "dataset_id": "DATASET-SYN-001",
        "study_accession": "GSE-SYN-FAIR",
        "organism": "Homo sapiens",
        "tissue": "synthetic cell culture",
        "cell_type": "HEK293T",
        "assay": "bulk RNA-seq",
        "data_level": "log2_normalized",
        "quantification_method": "salmon",
        "quantification_version": "0.14.1",
        "normalization_method": "synthetic_deseq2_median",
        "transformation_method": "log2(x+1)",
        "reference_condition": "control",
        "contrasts": [
            {
                "contrast_id": "stress_vs_control",
                "numerator_condition": "stress",
                "denominator_condition": "control",
            }
        ],
        "analysis_plan_status": "predeclared",
        "analysis_plan_reference": "SYN-PLAN-FAIR",
        "model_version_ids": [],
        "evidence_claim_ids": [],
        "variable_context_codes": [],
    }
    res = client.post(
        "/biology/transcriptomics/analyses",
        data={"metadata_json": json.dumps(metadata)},
        files={
            "sample_manifest_file": ("samples.csv", samples, "text/csv"),
            "expression_matrix_file": ("expr.csv", matrix, "text/csv"),
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


def test_fair_status_and_dataset_prov_jsonld_and_turtle(synthetic_setup):
    client = synthetic_setup
    status_res = client.get("/fair/status")
    assert status_res.status_code == 200
    assert status_res.json()["ro_crate_profile"] == RO_CRATE_PROFILE
    assert status_res.json()["clinical_use_authorized"] is False

    prov_res = client.get("/fair/datasets/DATASET-SYN-001/prov?format=jsonld")
    assert prov_res.status_code == 200
    body = prov_res.json()
    assert body["dataset_id"] == "DATASET-SYN-001"
    assert body["clinical_use_authorized"] is False
    assert body["jsonld"]["@context"]["prov"] == "http://www.w3.org/ns/prov#"
    graph_ids = {node["@id"] for node in body["jsonld"]["@graph"]}
    assert "urn:medusa:dataset:DATASET-SYN-001" in graph_ids

    # Deterministic digest on repeated calls
    prov_res_2 = client.get("/fair/datasets/DATASET-SYN-001/prov?format=jsonld")
    assert prov_res_2.json()["prov_digest"] == body["prov_digest"]

    ttl_res = client.get("/fair/datasets/DATASET-SYN-001/prov?format=turtle")
    assert ttl_res.status_code == 200
    assert ttl_res.headers["content-type"].startswith("text/turtle")
    assert "@prefix prov: <http://www.w3.org/ns/prov#> ." in ttl_res.text
    assert "<urn:medusa:dataset:DATASET-SYN-001>" in ttl_res.text

    assert client.get("/fair/datasets/DATASET-DOES-NOT-EXIST/prov").status_code == 404


def test_dataset_ro_crate_export_records_audit_and_enforces_rbac(synthetic_setup):
    client = synthetic_setup
    crate_res = client.get("/fair/datasets/DATASET-SYN-001/ro-crate")
    assert crate_res.status_code == 200
    body = crate_res.json()
    meta = body["ro_crate_metadata"]
    assert meta["@context"] == RO_CRATE_CONTEXT
    by_id = {item["@id"]: item for item in meta["@graph"]}
    assert by_id["ro-crate-metadata.json"]["conformsTo"]["@id"] == RO_CRATE_PROFILE
    assert by_id["./"]["@type"] == "Dataset"
    assert by_id["./"]["medusaClinicalUseAuthorized"] is False
    part_ids = {item["@id"] for item in by_id["./"]["hasPart"]}
    assert {"prov_o.jsonld", "prov_o.ttl"}.issubset(part_ids)

    # Export logs AuditEvent and forbids viewer
    app.dependency_overrides[get_current_actor] = lambda: Actor("fair-viewer", "viewer")
    assert client.post("/fair/datasets/DATASET-SYN-001/ro-crate/export").status_code == 403

    app.dependency_overrides[get_current_actor] = lambda: Actor("fair-researcher", "researcher")
    export_res = client.post(
        "/fair/datasets/DATASET-SYN-001/ro-crate/export",
        json={"export_label": "m1-fair-check", "include_prov_o": True},
    )
    assert export_res.status_code == 201, export_res.text
    assert export_res.json()["crate_digest"] == body["crate_digest"]

    db_gen = app.dependency_overrides[get_session]()
    db = next(db_gen)
    try:
        from sqlalchemy import select

        events = db.scalars(
            select(AuditEvent).where(
                AuditEvent.action == "fair.ro_crate_exported",
                AuditEvent.resource_id == "DATASET-SYN-001",
            )
        ).all()
        assert len(events) >= 1
    finally:
        db.close()


def test_restricted_dataset_prov_redacts_subject_ids(synthetic_setup):
    client = synthetic_setup
    db = next(app.dependency_overrides[get_session]())
    try:
        assert db.get(BiologicalDomainModel, "DOM-002") is not None
        assert db.get(VariableDefinition, "SYNTHETIC_FEATURE_01") is not None
        assert db.get(MeasurementMethod, "METHOD-SYN-001") is not None
        ds = Dataset(
            dataset_id="DATASET-RESTR-001",
            name="Restricted Dataset",
            version="1.0",
            source_type="restricted_pseudonymized",
            access_status="approved",
            authorization_reference="IRB-2026-001",
            license_reference="https://medusa.research.local/restricted",
        )
        db.add(ds)
        db.flush()
        db.add(
            ResearchSubject(
                subject_id="SUBJ-PRIVATE-XYZ",
                dataset_id="DATASET-RESTR-001",
                pseudonymization_method="hmac_sha256",
            )
        )
        db.flush()
        from medusa.domain.models import Measurement

        db.add(
            Measurement(
                measurement_id="MEAS-RESTR-001",
                subject_id="SUBJ-PRIVATE-XYZ",
                dataset_id="DATASET-RESTR-001",
                domain_id="DOM-002",
                variable_code="SYNTHETIC_FEATURE_01",
                value=1.25,
                unit="arbitrary_unit",
                observed_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
                method_id="METHOD-SYN-001",
                provenance="observed",
                quality_status="valid",
            )
        )
        db.commit()
    finally:
        db.close()

    res = client.get("/fair/datasets/DATASET-RESTR-001/prov?format=jsonld")
    assert res.status_code == 200
    dumped = json.dumps(res.json())
    assert "SUBJ-PRIVATE-XYZ" not in dumped
    assert "redacted_pseudonymized_subject" in dumped
    assert res.json()["summary"]["access_condition"] == "restricted_pseudonymized_requires_governance_approval"


def test_transcriptomics_prov_and_ro_crate(synthetic_setup, monkeypatch, tmp_path):
    client = synthetic_setup
    created = _create_tx_analysis(client, tmp_path, monkeypatch, analysis_id="TX-FAIR-901")
    assert created["analysis_digest_valid"] is True

    prov = client.get("/fair/transcriptomics/analyses/TX-FAIR-901/prov?format=jsonld")
    assert prov.status_code == 200
    assert prov.json()["analysis_id"] == "TX-FAIR-901"
    ids = {node["@id"] for node in prov.json()["jsonld"]["@graph"]}
    assert "urn:medusa:transcriptomics-analysis:TX-FAIR-901" in ids

    crate = client.get("/fair/transcriptomics/analyses/TX-FAIR-901/ro-crate")
    assert crate.status_code == 200
    meta = crate.json()["ro_crate_metadata"]
    by_id = {item["@id"]: item for item in meta["@graph"]}
    assert by_id["./"]["medusaCalibrationGateStatus"] == "blocked"
    assert by_id["./"]["medusaAnalysisId"] == "TX-FAIR-901"


def test_gse134986_fair_export_and_endpoints(synthetic_setup, monkeypatch, tmp_path):
    workdir = tmp_path / "gse"
    for rel in (
        "metadata",
        "processed",
        "reference/ensembl_97",
        "quant/salmon",
        "published_reference",
        "analysis/historical-strict",
        "analysis/modern-reanalysis",
        "api_bundles",
        "reports",
    ):
        (workdir / rel).mkdir(parents=True, exist_ok=True)

    (workdir / "reports" / "research_dossier.json").write_text(
        json.dumps({"study": "GSE134986", "bioproject": "PRJNA557038", "sra_study": "SRP216602"}),
        encoding="utf-8",
    )
    (workdir / "quant" / "salmon" / "quant_manifest.json").write_text(
        json.dumps({"version": "salmon 0.14.1", "option_noLengthCorrection": True, "samples": []}),
        encoding="utf-8",
    )
    (workdir / "analysis" / "historical-strict" / "software_versions.csv").write_text(
        "R,tximport,DESeq2\n3.5.1,1.8.0,1.20.0\n", encoding="utf-8"
    )
    (workdir / "analysis" / "modern-reanalysis" / "software_versions.csv").write_text(
        "R,tximport,DESeq2\n4.4.3,1.34.0,1.46.0\n", encoding="utf-8"
    )
    (workdir / "published_reference" / "1556365_SuppTable1.csv").write_text(
        "<html><body><script>challenge</script></body></html>", encoding="utf-8"
    )

    manifest = export_gse134986_fair_crate(workdir)
    assert (workdir / "fair" / "ro-crate-metadata.json").is_file()
    assert (workdir / "fair" / "prov_o.jsonld").is_file()
    assert (workdir / "fair" / "prov_o.ttl").is_file()
    assert (workdir / "fair" / "fair_export_manifest.json").is_file()
    assert set(manifest["modes_included"]) == {"historical-strict", "modern-reanalysis"}
    assert manifest["clinical_use_authorized"] is False

    monkeypatch.setenv("MEDUSA_GSE134986_WORKDIR", str(workdir))
    res = synthetic_setup.get("/fair/gse134986/ro-crate?mode=all")
    assert res.status_code == 200
    by_id = {item["@id"]: item for item in res.json()["ro_crate_metadata"]["@graph"]}
    assert by_id["published_reference/1556365_SuppTable1.csv"]["accessCondition"] == "blocked_by_remote_pow_html"
    assert by_id["./"]["medusaClinicalUseAuthorized"] is False

    ttl = synthetic_setup.get("/fair/gse134986/prov?format=turtle")
    assert ttl.status_code == 200
    assert "urn:medusa:study:GSE134986" in ttl.text


def test_model_run_prov_endpoint_covers_activity_and_version_agent(validation_setup):
    meas = validation_setup.post(
        "/measurements",
        json={
            "measurement_id": "MEAS-FAIR-IN-001",
            "subject_id": "SUBJ-SYN-001",
            "dataset_id": "DATASET-SYN-001",
            "domain_id": "DOM-002",
            "variable_code": "SYNTHETIC_FEATURE_01",
            "value": 2.5,
            "unit": "arbitrary_unit",
            "observed_at": "2026-11-01T10:00:00Z",
            "method_id": "METHOD-SYN-001",
            "provenance": "observed",
            "quality_status": "valid",
        },
    )
    assert meas.status_code == 201, meas.text

    created_run = validation_setup.post(
        "/model-runs",
        json={
            "run_id": "RUN-FAIR-001",
            "model_version_id": "MODEL-VALIDATION-001",
            "dataset_id": "DATASET-SYN-001",
            "parameters": {"alpha": 0.05},
            "environment_manifest": {
                "python": "3.14",
                "platform": "linux",
                "dependencies": {"fastapi": "0.162.6"},
            },
            "input_measurement_ids": ["MEAS-FAIR-IN-001"],
        },
    )
    assert created_run.status_code == 201, created_run.text

    res = validation_setup.get("/fair/model-runs/RUN-FAIR-001/prov?format=jsonld")
    assert res.status_code == 200
    body = res.json()
    assert body["run_id"] == "RUN-FAIR-001"
    ids = {node["@id"] for node in body["jsonld"]["@graph"]}
    assert "urn:medusa:model-run:RUN-FAIR-001" in ids
    assert "urn:medusa:model-version:MODEL-VALIDATION-001" in ids
    assert "urn:medusa:measurement:MEAS-FAIR-IN-001" in ids
    assert validation_setup.get("/fair/model-runs/RUN-MISSING/prov").status_code == 404
