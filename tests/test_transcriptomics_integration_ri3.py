from __future__ import annotations

import csv
import io
import json

import pytest
from sqlalchemy import select

from medusa.api.main import app
from medusa.database import get_session
from medusa.domain.models import (
    Measurement, TranscriptomicsAnalysis, TranscriptomicsAnalysisLink,
)


def _csv_bytes(headers, rows):
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(headers)
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def _sample_manifest():
    headers = ["sample_id", "condition", "biological_replicate_id", "batch"]
    rows = [
        ["S1", "control", "B1", "L1"],
        ["S2", "control", "B2", "L1"],
        ["S3", "control", "B3", "L2"],
        ["S4", "stress", "B4", "L1"],
        ["S5", "stress", "B5", "L2"],
        ["S6", "stress", "B6", "L2"],
    ]
    return _csv_bytes(headers, rows)


def _expression_matrix():
    symbols = [
        "ATF3", "ASNS", "CHAC1", "DDIT3", "SLC7A11", "TRIB3", "PPP1R15A",
        "ATF5", "HSPD1", "HSPE1", "HSPA9", "LONP1", "CLPP", "DNAJA3",
        "OMA1", "DELE1", "EIF2AK1", "DAP3", "GAPDH", "ACTB",
    ]
    headers = ["gene_id", "gene_symbol", "S1", "S2", "S3", "S4", "S5", "S6"]
    rows = []
    for i, symbol in enumerate(symbols, start=1):
        base = 4.0 + (i % 4) * 0.4
        rows.append([
            f"ENSG{i:011d}", symbol,
            base - 0.2, base, base + 0.2,
            base + 1.0, base + 1.2, base + 0.8,
        ])
    return _csv_bytes(headers, rows)


def _differential_results():
    headers = ["gene_id", "gene_symbol", "contrast_id", "log2FoldChange", "pvalue", "padj"]
    rows = []
    symbols = [
        "ATF3", "ASNS", "CHAC1", "DDIT3", "SLC7A11", "TRIB3", "PPP1R15A",
        "ATF5", "HSPD1", "HSPE1", "HSPA9", "LONP1", "CLPP", "DNAJA3",
        "OMA1", "DELE1", "EIF2AK1", "DAP3", "GAPDH", "ACTB",
    ]
    for i, symbol in enumerate(symbols, start=1):
        significant = symbol in {"ATF3", "ASNS", "CHAC1", "DDIT3"}
        rows.append([
            f"ENSG{i:011d}", symbol, "stress_vs_control",
            1.2 if significant else 0.1,
            0.001 if significant else 0.4,
            0.01 if significant else 0.6,
        ])
    return _csv_bytes(headers, rows)


def _metadata(analysis_id="TX-RI3-TEST-001"):
    return {
        "analysis_id": analysis_id,
        "dataset_id": "DATASET-SYN-001",
        "study_accession": "GSE-SYNTHETIC-RI3",
        "organism": "Homo sapiens",
        "tissue": "synthetic cell culture",
        "cell_type": "HEK293T synthetic fixture",
        "assay": "bulk RNA-seq synthetic test",
        "library_protocol": "synthetic fixture",
        "data_level": "log2_normalized",
        "quantification_method": "salmon",
        "quantification_version": "0.14.1-fixture",
        "genome_assembly": "GRCh38-fixture",
        "annotation_release": "Ensembl-fixture",
        "normalization_method": "synthetic_reference_normalization",
        "transformation_method": "log2_normalized synthetic values",
        "reference_condition": "control",
        "contrasts": [{
            "contrast_id": "stress_vs_control",
            "numerator_condition": "stress",
            "denominator_condition": "control",
            "question": "Synthetic contrast for API contract tests",
        }],
        "differential_method": None,
        "differential_method_version": None,
        "differential_design_formula": None,
        "multiple_testing_method": None,
        "fdr_threshold": 0.05,
        "absolute_log2_fold_change_threshold": 0.0,
        "analysis_plan_status": "predeclared",
        "analysis_plan_reference": "SYNTHETIC-ANALYSIS-PLAN-001",
        "model_version_ids": ["MEDUSA-BIO-MQC-MTUPR-ISR-1.0.0"],
        "evidence_claim_ids": [],
        "variable_context_codes": [],
    }


def _upload(client, metadata=None, *, sample=None, matrix=None, diff=None, gmt=None):
    files = {
        "sample_manifest_file": ("samples.csv", sample or _sample_manifest(), "text/csv"),
        "expression_matrix_file": ("expression.csv", matrix or _expression_matrix(), "text/csv"),
    }
    if diff is not None:
        files["differential_results_file"] = ("de.csv", diff, "text/csv")
    if gmt is not None:
        files["gene_sets_file"] = ("sets.gmt", gmt, "text/plain")
    return client.post(
        "/biology/transcriptomics/analyses",
        data={"metadata_json": json.dumps(metadata or _metadata())},
        files=files,
    )


@pytest.fixture()
def transcriptomics_setup(synthetic_setup, monkeypatch, tmp_path):
    monkeypatch.setenv("MEDUSA_TRANSCRIPTOMICS_STORAGE", str(tmp_path / "tx-artifacts"))
    return synthetic_setup


def test_transcriptomics_matrix_import_scores_candidate_signatures_and_stays_calibration_blocked(transcriptomics_setup):
    response = _upload(transcriptomics_setup, metadata=_metadata())
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["analysis_id"] == "TX-RI3-TEST-001"
    assert body["analysis_digest_valid"] is True
    assert body["artifact_integrity"]["valid"] is True
    assert body["qc_report"]["sample_count"] == 6
    assert body["qc_report"]["conditions"]["control"]["distinct_biological_replicates"] == 3
    signatures = body["results"]["signature_report"]
    assert signatures["status"] == "candidate_scores_computed"
    assert len(signatures["scores"]) > 0
    gate = body["results"]["calibration_gate"]
    assert gate["status"] == "blocked"
    assert gate["eligible_for_parameter_calibration"] is False
    assert body["results"]["scientific_scope"]["parameter_calibration_performed"] is False
    assert body["statistics_computed_by_medusa"] is False
    assert body["clinical_use_authorized"] is False

    fetched = transcriptomics_setup.get("/biology/transcriptomics/analyses/TX-RI3-TEST-001")
    assert fetched.status_code == 200
    assert fetched.json()["analysis_digest_valid"] is True
    assert fetched.json()["artifact_integrity"]["valid"] is True
    assert transcriptomics_setup.get("/measurements").status_code == 200


def test_differential_results_and_ora_use_measured_gene_universe(transcriptomics_setup):
    metadata = _metadata("TX-RI3-ORA-001")
    metadata.update({
        "gene_set_library_name": "synthetic-panel",
        "gene_set_library_version": "1.0",
        "gene_set_license_reference": "synthetic-test-only",
    })
    gmt = b"ISR_CANDIDATE\tsynthetic description\tATF3\tASNS\tCHAC1\tDDIT3\tACTB\n"
    metadata.update({
        "differential_method": "DESeq2",
        "differential_method_version": "1.20.0-fixture",
        "differential_design_formula": "~ condition",
        "multiple_testing_method": "Benjamini-Hochberg",
    })
    response = _upload(
        transcriptomics_setup,
        metadata=metadata,
        diff=_differential_results(),
        gmt=gmt,
    )
    assert response.status_code == 201, response.text
    body = response.json()
    de = body["results"]["differential_report"]
    assert de["method"] == "DESeq2"
    assert de["total_rows"] == 20
    ora = body["results"]["enrichment_report"]
    assert ora["status"] == "exploratory_ora_completed"
    assert ora["universe_gene_count"] == 20
    assert ora["selected_gene_count"] == 4
    assert ora["results"][0]["overlap_count"] >= 1
    assert ora["multiple_testing"] == "Benjamini-Hochberg across supplied gene sets"


def test_raw_counts_are_qc_only_and_no_transformed_signature_score_is_claimed(transcriptomics_setup):
    metadata = _metadata("TX-RI3-COUNTS-001")
    metadata.update({
        "data_level": "raw_counts",
        "reference_condition": None,
        "normalization_method": None,
        "transformation_method": None,
    })
    headers = ["gene_id", "gene_symbol", "S1", "S2", "S3", "S4", "S5", "S6"]
    rows = [[f"ENSG{i:011d}", f"GENE{i}", 10+i, 11+i, 9+i, 30+i, 31+i, 29+i] for i in range(1, 6)]
    response = _upload(transcriptomics_setup, metadata=metadata, matrix=_csv_bytes(headers, rows))
    assert response.status_code == 201, response.text
    result = response.json()["results"]
    assert result["signature_report"]["status"] == "not_computed_incompatible_data_level"
    assert result["differential_report"]["statistics_computed_by_medusa"] is False


def test_rejects_mismatched_sample_columns(transcriptomics_setup):
    matrix = _csv_bytes(["gene_id", "gene_symbol", "S1", "S2"], [["G1", "ATF3", 1, 2]])
    response = _upload(transcriptomics_setup, metadata=_metadata("TX-RI3-BAD-SAMPLE-001"), matrix=matrix)
    assert response.status_code == 422
    assert "sample columns mismatch" in response.text


def test_rejects_duplicate_gene_ids(transcriptomics_setup):
    matrix = _csv_bytes(
        ["gene_id", "gene_symbol", "S1", "S2", "S3", "S4", "S5", "S6"],
        [["G1", "ATF3", 1, 2, 3, 4, 5, 6], ["G1", "ASNS", 2, 3, 4, 5, 6, 7]],
    )
    response = _upload(transcriptomics_setup, metadata=_metadata("TX-RI3-DUP-GENE-001"), matrix=matrix)
    assert response.status_code == 422
    assert "duplicate gene_id" in response.text


def test_rejects_fractional_raw_counts(transcriptomics_setup):
    metadata = _metadata("TX-RI3-FRACTIONAL-001")
    metadata.update({"data_level": "raw_counts", "reference_condition": None,
                     "normalization_method": None, "transformation_method": None})
    matrix = _csv_bytes(
        ["gene_id", "gene_symbol", "S1", "S2", "S3", "S4", "S5", "S6"],
        [["G1", "ATF3", 1.5, 2, 3, 4, 5, 6]],
    )
    response = _upload(transcriptomics_setup, metadata=metadata, matrix=matrix)
    assert response.status_code == 422
    assert "raw_counts must be integer-valued" in response.text


def test_rejects_invalid_differential_result_without_design_metadata(transcriptomics_setup):
    metadata = _metadata("TX-RI3-DE-NO-METHOD-001")
    metadata["differential_method"] = None
    response = _upload(transcriptomics_setup, metadata=metadata, diff=_differential_results())
    assert response.status_code == 422
    assert "require differential_method" in response.text


def test_public_dataset_ingestion_is_disabled_by_default(client):
    response = client.post("/datasets", json={
        "dataset_id": "DATASET-PUBLIC-BLOCKED",
        "name": "Public GEO dataset pending authorization",
        "version": "1.0",
        "source_type": "public_authorized",
        "access_status": "approved",
        "authorization_reference": "GEO-ACCESSION-REFERENCE",
        "license_reference": "PUBLIC-TERMS-REVIEW",
    })
    assert response.status_code == 403


def test_analysis_links_are_context_only_and_append_only(transcriptomics_setup):
    response = _upload(transcriptomics_setup, metadata=_metadata("TX-RI3-LINKS-001"))
    assert response.status_code == 201, response.text
    from medusa.api.main import app
    session_gen = app.dependency_overrides[get_session]()
    db = next(session_gen)
    try:
        row = db.get(TranscriptomicsAnalysis, "TX-RI3-LINKS-001")
        assert row is not None
        link = db.scalar(select(TranscriptomicsAnalysisLink).where(
            TranscriptomicsAnalysisLink.analysis_id == row.analysis_id
        ).limit(1))
        assert link is not None
        link.rationale = "tampered rationale"
        with pytest.raises(ValueError, match="append-only"):
            db.commit()
        db.rollback()
        row.analysis_status = "failed"
        with pytest.raises(ValueError, match="append-only"):
            db.commit()
        db.rollback()
    finally:
        try:
            next(session_gen)
        except StopIteration:
            pass


def test_analysis_is_not_automatically_converted_into_data_core_measurements(transcriptomics_setup):
    response = _upload(transcriptomics_setup, metadata=_metadata("TX-RI3-NO-MEASUREMENTS-001"))
    assert response.status_code == 201, response.text
    from medusa.api.main import app
    session_gen = app.dependency_overrides[get_session]()
    db = next(session_gen)
    try:
        count = len(db.scalars(select(Measurement)).all())
        assert count == 0
    finally:
        try:
            next(session_gen)
        except StopIteration:
            pass


def test_missing_gmt_license_metadata_is_rejected(transcriptomics_setup):
    metadata = _metadata("TX-RI3-GMT-LICENSE-001")
    metadata["gene_set_library_name"] = "unlicensed-panel"
    metadata["gene_set_library_version"] = None
    response = _upload(transcriptomics_setup, metadata=metadata, gmt=b"SET\tdesc\tATF3\tASNS\n")
    assert response.status_code == 422


def test_sample_manifest_duplicate_ids_are_rejected(transcriptomics_setup):
    sample = _csv_bytes(
        ["sample_id", "condition", "biological_replicate_id"],
        [["S1", "control", "B1"], ["S1", "stress", "B2"]],
    )
    response = _upload(transcriptomics_setup, metadata=_metadata("TX-RI3-DUP-SAMPLE-001"), sample=sample)
    assert response.status_code == 422
    assert "sample_id values must be unique" in response.text


def test_analysis_list_endpoint_returns_compact_registry(transcriptomics_setup):
    response = _upload(transcriptomics_setup, metadata=_metadata("TX-RI3-LIST-001"))
    assert response.status_code == 201, response.text
    listing = transcriptomics_setup.get("/biology/transcriptomics/analyses")
    assert listing.status_code == 200
    assert listing.json()["total_returned"] == 1
    assert listing.json()["items"][0]["analysis_id"] == "TX-RI3-LIST-001"


def test_public_authorized_dataset_requires_explicit_toggle_and_license(transcriptomics_setup, monkeypatch):
    from dataclasses import replace
    import medusa.transcriptomics.api as transcriptomics_api
    from medusa.api.main import app
    session_gen = app.dependency_overrides[get_session]()
    db = next(session_gen)
    try:
        from medusa.domain.models import Dataset
        db.add(Dataset(
            dataset_id="DATASET-PUBLIC-RI3-001",
            name="Public authorized synthetic fixture label",
            version="1.0",
            source_type="public_authorized",
            access_status="approved",
            authorization_reference="TEST-AUTHORIZATION-REF",
            license_reference="TEST-LICENSE-REF",
        ))
        db.commit()
    finally:
        try:
            next(session_gen)
        except StopIteration:
            pass
    monkeypatch.setattr(
        transcriptomics_api,
        "settings",
        replace(transcriptomics_api.settings, allow_non_synthetic_data=True),
    )
    metadata = _metadata("TX-RI3-PUBLIC-APPROVED-001")
    metadata["dataset_id"] = "DATASET-PUBLIC-RI3-001"
    response = _upload(transcriptomics_setup, metadata=metadata)
    assert response.status_code == 201, response.text
    assert response.json()["data_scope"] == "public_authorized"
    assert response.json()["results"]["calibration_gate"]["status"] == "blocked"


def test_corrupted_stored_artifact_is_detected_on_read(transcriptomics_setup, monkeypatch, tmp_path):
    response = _upload(transcriptomics_setup, metadata=_metadata("TX-RI3-TAMPER-001"))
    assert response.status_code == 201, response.text
    root = tmp_path / "tx-artifacts"
    matrix_path = root / "TX-RI3-TAMPER-001" / "expression_matrix.csv"
    matrix_path.write_bytes(matrix_path.read_bytes() + b"\n")
    fetched = transcriptomics_setup.get("/biology/transcriptomics/analyses/TX-RI3-TAMPER-001")
    assert fetched.status_code == 200
    body = fetched.json()
    assert body["analysis_digest_valid"] is True
    assert body["artifact_integrity"]["valid"] is False
    assert body["artifact_integrity"]["items"]["expression_matrix"]["digest_valid"] is False
