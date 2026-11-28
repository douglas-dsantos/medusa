from __future__ import annotations

import csv
import importlib.util
import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

from medusa.api.main import app
from medusa.bioinformatics.storage import storage_root
from medusa.database import get_session
from medusa.domain.models import AuditEvent
from medusa.security import Actor, get_current_actor

REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_script_module(name: str, rel_path: str):
    path = REPO_ROOT / rel_path
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write_csv(path: Path, headers: list[str], rows: list[list[object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(headers)
        writer.writerows(rows)


def _valid_proteomics_payload() -> dict:
    return {
        "study_accession": "PXD-SYN-0001",
        "dataset_id": "DATASET-PROT-SYN-01",
        "data_scope": "synthetic",
        "modality": "proteomics",
        "epistemological_status": "observed",
        "organism": "Homo sapiens",
        "tissue": "synthetic HeLa lysate",
        "domain_ids": ["DOM-002"],
        "data_level": "protein_group_lfq",
        "feature_namespace": "UniProtKB",
        "quantification_or_assay_method": "DIA LC-MS/MS MaxLFQ",
        "software_versions": {"DIA-NN": "1.8.1", "Python": "3.13"},
        "reference_metadata": {
            "sequence_database_version": "UniProt_2025_01",
            "quantification_method": "MaxLFQ",
        },
        "feature_count": 4200,
        "missing_value_fraction": 0.08,
        "artifact_sha256": "a" * 64,
        "samples": [
            {
                "sample_id": "P1",
                "condition": "control",
                "biological_replicate_id": "BR1",
                "batch": "plex_1",
            },
            {
                "sample_id": "P2",
                "condition": "control",
                "biological_replicate_id": "BR2",
                "batch": "plex_2",
            },
            {
                "sample_id": "P3",
                "condition": "stress",
                "biological_replicate_id": "BR3",
                "batch": "plex_1",
            },
            {
                "sample_id": "P4",
                "condition": "stress",
                "biological_replicate_id": "BR4",
                "batch": "plex_2",
            },
        ],
    }


def test_bioinformatics_modalities_and_rbac(client):
    app.dependency_overrides[get_current_actor] = lambda: Actor("bio-viewer", "viewer")
    res = client.get("/bioinformatics/modalities")
    assert res.status_code == 200
    body = res.json()
    assert body["etapa"] == "Etapa 7 — Bioinformatics Engine"
    assert body["total"] == 8
    assert body["clinical_use_authorized"] is False
    ids = {item["modality_id"] for item in body["items"]}
    assert ids == {
        "genomics",
        "epigenomics",
        "transcriptomics",
        "proteomics",
        "metabolomics",
        "lipidomics",
        "single_cell",
        "spatial_omics",
    }

    tx = client.get("/bioinformatics/modalities/transcriptomics")
    assert tx.status_code == 200
    assert tx.json()["implementation_status"] == "operational_pilot"
    assert tx.json()["pilot_studies"] == ["GSE134986"]

    prot = client.get("/bioinformatics/modalities/proteomics")
    assert prot.status_code == 200
    assert prot.json()["implementation_status"] == "operational_adapter"
    for mod in ("genomics", "epigenomics", "metabolomics", "lipidomics", "single_cell", "spatial_omics"):
        assert client.get(f"/bioinformatics/modalities/{mod}").json()["implementation_status"] == "operational_adapter"

    assert client.get("/bioinformatics/modalities/nonexistent").status_code == 404

    # Viewer cannot run intake validation endpoint
    denied = client.post("/bioinformatics/intake/validate", json=_valid_proteomics_payload())
    assert denied.status_code == 403


def test_bioinformatics_workflows_summary_from_mock_workdir(client, tmp_path, monkeypatch):
    workdir = tmp_path / "GSE134986"
    (workdir / "reports").mkdir(parents=True)
    (workdir / "fair").mkdir(parents=True)
    (workdir / "published_reference").mkdir(parents=True)
    (workdir / "reports" / "research_dossier.json").write_text(
        json.dumps({"status": "partially_verified", "unmet_requirements": ["pmc_supp"]}),
        encoding="utf-8",
    )
    (workdir / "reports" / "mode_comparison_historical-strict_vs_modern-reanalysis.json").write_text(
        json.dumps({"all_contrasts_compared": True}),
        encoding="utf-8",
    )
    (workdir / "fair" / "fair_export_manifest.json").write_text(
        json.dumps({"study": "GSE134986"}),
        encoding="utf-8",
    )
    (workdir / "published_reference" / "comparison_report.json").write_text(
        json.dumps({"comparisons": {"1": {"status": "blocked_by_remote_challenge"}}}),
        encoding="utf-8",
    )
    _write_csv(
        workdir / "analysis" / "historical-strict" / "software_versions.csv",
        ["R", "tximport", "DESeq2"],
        [["3.5.1", "1.8.0", "1.20.0"]],
    )
    _write_csv(
        workdir / "analysis" / "modern-reanalysis" / "software_versions.csv",
        ["R", "tximport", "DESeq2"],
        [["4.5.3", "1.38.2", "1.50.2"]],
    )
    monkeypatch.setenv("MEDUSA_GSE134986_WORKDIR", str(workdir))

    res = client.get("/bioinformatics/workflows")
    assert res.status_code == 200
    body = res.json()
    assert body["total_modalities"] == 8
    assert body["operational_modalities"] == [
        "genomics",
        "epigenomics",
        "transcriptomics",
        "proteomics",
        "metabolomics",
        "lipidomics",
        "single_cell",
        "spatial_omics",
    ]
    assert body["operational_pilots"] == ["transcriptomics"]
    assert body["operational_adapters"] == [
        "genomics",
        "epigenomics",
        "proteomics",
        "metabolomics",
        "lipidomics",
        "single_cell",
        "spatial_omics",
    ]
    assert body["contract_ready_modalities"] == []
    assert body["clinical_use_authorized"] is False
    pilot = body["gse134986_pilot"]
    assert pilot["workdir_present"] is True
    assert pilot["dossier_status"] == "partially_verified"
    assert pilot["mode_comparison_report_present"] is True
    assert pilot["fair_crate_exported"] is True
    assert pilot["published_reference_statuses"] == {"1": "blocked_by_remote_challenge"}
    assert pilot["analysis_modes"]["historical-strict"]["software_versions"]["DESeq2"] == "1.20.0"
    assert pilot["analysis_modes"]["modern-reanalysis"]["software_versions"]["DESeq2"] == "1.50.2"


def test_bioinformatics_intake_validate_success_warnings_and_blocking(client):
    valid_res = client.post("/bioinformatics/intake/validate", json=_valid_proteomics_payload())
    assert valid_res.status_code == 200, valid_res.text
    body = valid_res.json()
    assert body["intake_status"] == "ready_for_downstream_qc"
    assert body["errors"] == []
    assert body["warnings"] == []
    assert body["calibration_gate"]["status"] == "blocked"
    assert body["calibration_gate"]["eligible_for_parameter_calibration"] is False
    assert body["biological_validation_passed"] is False
    assert body["clinical_use_authorized"] is False

    # Confounded batches + normalized transcriptomics + high missingness + bad domain/ref/data_level
    blocked_payload = {
        "study_accession": "GSE-BAD-001",
        "data_scope": "synthetic",
        "modality": "transcriptomics",
        "epistemological_status": "derived",
        "organism": "Homo sapiens",
        "tissue": "kidney",
        "domain_ids": ["DOM-999"],
        "data_level": "unknown_level",
        "feature_namespace": "INVALID_NS",
        "quantification_or_assay_method": "RNA-seq",
        "software_versions": {"Salmon": "0.14.1"},
        "reference_metadata": {},
        "feature_count": 20000,
        "missing_value_fraction": 0.65,
        "samples": [
            {"sample_id": "S1", "condition": "control", "biological_replicate_id": "R1", "batch": "B1"},
            {"sample_id": "S2", "condition": "stress", "biological_replicate_id": "R2", "batch": "B2"},
        ],
    }
    blocked_res = client.post("/bioinformatics/intake/validate", json=blocked_payload)
    assert blocked_res.status_code == 200
    blocked = blocked_res.json()
    assert blocked["intake_status"] == "blocked"
    assert len(blocked["errors"]) >= 4
    assert any("completely confounded" in w for w in blocked["warnings"])
    assert any("<2 distinct biological replicates" in w for w in blocked["warnings"])
    assert any("No artifact_sha256" in w for w in blocked["warnings"])

    # Single-cell without donor_or_subject_id triggers pseudoreplication warning
    sc_payload = {
        "study_accession": "GSE-SC-001",
        "data_scope": "synthetic",
        "modality": "single_cell",
        "epistemological_status": "observed",
        "organism": "Homo sapiens",
        "tissue": "PBMC",
        "domain_ids": ["DOM-002"],
        "data_level": "sparse_umi_counts_h5ad",
        "feature_namespace": "Ensembl_Gene",
        "quantification_or_assay_method": "10x Chromium v3",
        "software_versions": {"CellRanger": "8.0.0"},
        "reference_metadata": {
            "genome_assembly": "GRCh38",
            "annotation_release": "Ensembl_112",
            "cell_annotation_reference": "Azimuth_PBMC",
        },
        "feature_count": 32000,
        "missing_value_fraction": 0.0,
        "artifact_sha256": "b" * 64,
        "samples": [
            {"sample_id": "C1", "condition": "ctrl", "biological_replicate_id": "BR1"},
            {"sample_id": "C2", "condition": "ctrl", "biological_replicate_id": "BR2"},
            {"sample_id": "C3", "condition": "stim", "biological_replicate_id": "BR3"},
            {"sample_id": "C4", "condition": "stim", "biological_replicate_id": "BR4"},
        ],
    }
    sc_res = client.post("/bioinformatics/intake/validate", json=sc_payload)
    assert sc_res.status_code == 200
    assert sc_res.json()["intake_status"] == "ready_for_downstream_qc"
    assert any("donor_or_subject_id" in w for w in sc_res.json()["warnings"])

    # Non-synthetic missing governance fields rejected by Pydantic (422)
    unauth_payload = _valid_proteomics_payload()
    unauth_payload["data_scope"] = "public_authorized"
    assert client.post("/bioinformatics/intake/validate", json=unauth_payload).status_code == 422


def test_compare_analysis_modes_and_pow_placeholder_guard(tmp_path):
    cmp_mod = _load_script_module("compare_analysis_modes", "scripts/gse134986/compare_analysis_modes.py")
    workdir = tmp_path / "gse"
    base_dir = workdir / "analysis" / "historical-strict"
    comp_dir = workdir / "analysis" / "modern-reanalysis"
    _write_csv(base_dir / "software_versions.csv", ["R", "tximport", "DESeq2"], [["3.5.1", "1.8.0", "1.20.0"]])
    _write_csv(comp_dir / "software_versions.csv", ["R", "tximport", "DESeq2"], [["4.5.3", "1.38.2", "1.50.2"]])

    rows_base = [
        ["ENSG0001", 100.0, 2.5, 0.2, 1e-6, 1e-4],
        ["ENSG0002", 80.0, -1.8, 0.2, 1e-4, 0.01],
        ["ENSG0003", 50.0, 0.1, 0.3, 0.8, 0.9],
    ]
    rows_comp = [
        ["ENSG0001", 100.0, 2.55, 0.2, 1e-6, 1e-4],
        ["ENSG0002", 80.0, -1.75, 0.2, 1e-4, 0.01],
        ["ENSG0003", 50.0, 0.12, 0.3, 0.78, 0.89],
    ]
    headers = ["gene_id", "baseMean", "log2FoldChange", "lfcSE", "pvalue", "padj"]
    for filename, _ in cmp_mod.CONTRAST_FILES:
        _write_csv(base_dir / filename, headers, rows_base)
        _write_csv(comp_dir / filename, headers, rows_comp)

    report = cmp_mod.compare_modes(workdir=workdir)
    assert report["all_contrasts_compared"] is True
    assert report["contrasts_compared_count"] == 14
    assert report["min_spearman_rho"] == 1.0
    assert report["min_significant_jaccard"] == 1.0
    assert abs(report["max_abs_log2fc_delta_across_contrasts"] - 0.05) < 1e-9
    assert report["clinical_use_authorized"] is False

    # HTML PoW placeholder should cleanly produce blocked_by_remote_challenge
    supp_mod = _load_script_module("compare_supplementary", "scripts/gse134986/compare_supplementary.py")
    pub_dir = tmp_path / "pub"
    pub_dir.mkdir()
    html_file = pub_dir / "1556365_SuppTable1.csv"
    html_file.write_text("<!DOCTYPE html><html><script>AwsWafIntegration</script></html>", encoding="utf-8")
    assert supp_mod.is_html_placeholder(html_file) is True

    out_report = tmp_path / "comparison_report.json"
    proc = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts/gse134986/compare_supplementary.py"),
            "--published-dir",
            str(pub_dir),
            "--computed-dir",
            str(comp_dir),
            "--out",
            str(out_report),
            "--tables",
            "1",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    parsed = json.loads(out_report.read_text(encoding="utf-8"))
    assert parsed["all_comparisons_completed"] is False
    assert parsed["comparisons"]["1"]["status"] == "blocked_by_remote_challenge"
    assert "blocked_by_remote_challenge" in proc.stdout


def _csv_bytes(headers: list[str], rows: list[list[object]]) -> bytes:
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(headers)
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def test_proteomics_adapter_persistence_mnar_decoys_and_fair_provenance(validation_setup, tmp_path, monkeypatch):
    monkeypatch.setenv("MEDUSA_BIOINFORMATICS_STORAGE", str(tmp_path / "bio-store"))
    client = validation_setup

    manifest = _csv_bytes(
        ["sample_id", "condition", "biological_replicate_id", "batch"],
        [
            ["P1", "control", "BR1", "plex_1"],
            ["P2", "control", "BR2", "plex_2"],
            ["P3", "control", "BR3", "plex_1"],
            ["P4", "stress", "BR4", "plex_2"],
            ["P5", "stress", "BR5", "plex_1"],
            ["P6", "stress", "BR6", "plex_2"],
        ],
    )
    matrix = _csv_bytes(
        ["protein_id", "gene_symbol", "reverse", "potential_contaminant", "P1", "P2", "P3", "P4", "P5", "P6"],
        [
            ["REV__P00001", "DECOY1", "+", "", 50000, 51000, 49000, 52000, 50500, 49800],
            ["CON__KRT1", "KRT1", "", "+", 45000, 46000, 44000, 47000, 45500, 46500],
            ["P18848", "ATF4", "", "", 10000, 10200, 9800, 80000, 82000, 79000],
            ["P08243", "ASNS", "", "", 12000, 11800, 12200, 96000, 94000, 98000],
            ["P35638", "DDIT3", "", "", 8000, 8100, 7900, 64000, 65000, 63000],
            ["P36776", "LONP1", "", "", 15000, 14900, 15100, 45000, 46000, 44500],
            ["P04406", "GAPDH", "", "", 200000, 202000, 198000, 201000, 199000, 200500],
            ["P60709", "ACTB", "", "", 180000, 179000, 181000, 180500, 179500, 180200],
            # Intensity-dependent MNAR gradient (lower abundance -> more dropouts)
            ["Q9MNAR1", "LOW1", "", "", 0, "NA", 0, 1000, "NA", 0],
            ["Q9MNAR2", "LOW2", "", "", 3000, "NA", 0, 3200, "NA", 0],
            ["Q9MNAR3", "MID1", "", "", 10000, 9800, "NA", 10200, 0, "NA"],
            ["Q9MNAR4", "MID2", "", "", 30000, 31000, 29500, 30500, "NA", 0],
            ["Q9MNAR5", "HIGH1", "", "", 90000, 91000, 89000, 92000, 88000, 0],
            ["Q9MNAR6", "HIGH2", "", "", 240000, 242000, 239000, 241000, 238000, "NA"],
        ],
    )
    metadata = {
        "analysis_id": "MO-PROT-TEST-001",
        "dataset_id": "DATASET-SYN-001",
        "study_accession": "PXD-SYN-MARCO3",
        "organism": "Homo sapiens",
        "tissue": "synthetic HEK293T lysate",
        "domain_ids": ["DOM-002", "DOM-006"],
        "data_level": "protein_group_lfq",
        "feature_namespace": "UniProtKB",
        "quantification_or_assay_method": "DIA LC-MS/MS MaxLFQ",
        "software_versions": {"DIA-NN": "1.8.1", "MEDUSA": "4.104.0-RI15-M3"},
        "reference_metadata": {
            "sequence_database_version": "UniProt_2025_01",
            "quantification_method": "MaxLFQ",
        },
        "contrasts": [
            {
                "contrast_id": "stress_vs_ctrl",
                "numerator_condition": "stress",
                "denominator_condition": "control",
            }
        ],
        "fdr_threshold": 0.05,
        "model_version_ids": ["MODEL-VALIDATION-001"],
        "variable_context_codes": ["SYNTHETIC_FEATURE_01"],
    }

    # Viewer cannot create proteomics analysis
    app.dependency_overrides[get_current_actor] = lambda: Actor("bio-viewer", "viewer")
    denied = client.post(
        "/bioinformatics/analyses/proteomics",
        data={"metadata_json": json.dumps(metadata)},
        files={
            "sample_manifest_file": ("samples.csv", manifest, "text/csv"),
            "quant_matrix_file": ("proteinGroups.csv", matrix, "text/csv"),
        },
    )
    assert denied.status_code == 403

    app.dependency_overrides[get_current_actor] = lambda: Actor("bio-researcher", "researcher")
    res = client.post(
        "/bioinformatics/analyses/proteomics",
        data={"metadata_json": json.dumps(metadata)},
        files={
            "sample_manifest_file": ("samples.csv", manifest, "text/csv"),
            "quant_matrix_file": ("proteinGroups.csv", matrix, "text/csv"),
        },
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["analysis_id"] == "MO-PROT-TEST-001"
    assert body["modality"] == "proteomics"
    assert body["analysis_status"] == "completed"
    assert body["analysis_digest_valid"] is True
    assert body["artifact_integrity"]["valid"] is True
    assert body["clinical_use_authorized"] is False

    qc = body["qc_report"]
    assert qc["reverse_decoys_removed"] == 1
    assert qc["contaminants_removed"] == 1
    assert qc["retained_feature_count"] == 12
    assert qc["log2_transformed_by_adapter"] is True
    assert qc["mar_vs_mnar_diagnostic"]["dominant_pattern"] == "intensity_dependent_mnar_signal"
    assert qc["mar_vs_mnar_diagnostic"]["spearman_mean_intensity_vs_detection_rate"] > 0.30
    assert qc["pca_2d"]["status"] == "computed"
    assert qc["replicate_correlations"]["evaluated_sample_pairs"] == 15

    res_rep = body["results"]
    contrast = res_rep["contrasts"]["stress_vs_ctrl"]
    assert contrast["status"] == "completed"
    assert contrast["significant_feature_count"] >= 4
    mqc_syms = {h["gene_symbol"] for h in res_rep["mqc_proteostasis_descriptive_markers"]["stress_vs_ctrl"]}
    assert {"ATF4", "ASNS", "DDIT3", "LONP1"}.issubset(mqc_syms)
    assert res_rep["calibration_gate"]["status"] == "blocked"
    assert res_rep["calibration_gate"]["eligible_for_parameter_calibration"] is False
    assert len(body["links"]) == 2

    # List & Get verify artifact integrity and audit event
    listed = client.get("/bioinformatics/analyses?dataset_id=DATASET-SYN-001&modality=proteomics")
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    fetched = client.get("/bioinformatics/analyses/MO-PROT-TEST-001")
    assert fetched.status_code == 200
    assert fetched.json()["artifact_integrity"]["valid"] is True

    db = next(app.dependency_overrides[get_session]())
    try:
        from sqlalchemy import select
        events = db.scalars(
            select(AuditEvent).where(
                AuditEvent.action == "bioinformatics.analysis_created",
                AuditEvent.resource_id == "MO-PROT-TEST-001",
            )
        ).all()
        assert len(events) == 1
    finally:
        db.close()

    # FAIR PROV-O (JSON-LD & Turtle) and RO-Crate 1.1 integration
    prov_1 = client.get("/fair/bioinformatics/analyses/MO-PROT-TEST-001/prov?format=jsonld")
    assert prov_1.status_code == 200, prov_1.text
    prov_2 = client.get("/fair/bioinformatics/analyses/MO-PROT-TEST-001/prov?format=jsonld")
    assert prov_1.json()["prov_digest"] == prov_2.json()["prov_digest"]
    graph_ids = {n["@id"] for n in prov_1.json()["jsonld"]["@graph"]}
    assert "urn:medusa:multiomics-analysis:MO-PROT-TEST-001" in graph_ids
    assert "urn:medusa:platform-link:MODEL-VALIDATION-001" in graph_ids
    assert "urn:medusa:platform-link:SYNTHETIC_FEATURE_01" in graph_ids

    ttl = client.get("/fair/bioinformatics/analyses/MO-PROT-TEST-001/prov?format=turtle")
    assert ttl.status_code == 200
    assert "urn:medusa:multiomics-analysis:MO-PROT-TEST-001" in ttl.text

    crate = client.get("/fair/bioinformatics/analyses/MO-PROT-TEST-001/ro-crate")
    assert crate.status_code == 200
    by_id = {item["@id"]: item for item in crate.json()["ro_crate_metadata"]["@graph"]}
    assert by_id["./"]["medusaModality"] == "proteomics"
    assert by_id["./"]["medusaCalibrationGateStatus"] == "blocked"

    ds_prov = client.get("/fair/datasets/DATASET-SYN-001/prov?format=jsonld")
    assert ds_prov.status_code == 200
    assert ds_prov.json()["summary"]["multiomics_analysis_count"] >= 1
    ds_crate = client.get("/fair/datasets/DATASET-SYN-001/ro-crate")
    ds_by_id = {item["@id"]: item for item in ds_crate.json()["ro_crate_metadata"]["@graph"]}
    part_ids = {p["@id"] for p in ds_by_id["./"]["hasPart"]}
    assert "records/bioinformatics_proteomics_MO-PROT-TEST-001.json" in part_ids

    # Validation failure before DB insert must clean up artifact dir cleanly
    bad_meta = {**metadata, "analysis_id": "MO-PROT-FAIL-LINK", "model_version_ids": ["MODEL-NONEXISTENT"]}
    bad_res = client.post(
        "/bioinformatics/analyses/proteomics",
        data={"metadata_json": json.dumps(bad_meta)},
        files={
            "sample_manifest_file": ("samples.csv", manifest, "text/csv"),
            "quant_matrix_file": ("proteinGroups.csv", matrix, "text/csv"),
        },
    )
    assert bad_res.status_code == 422
    assert not (storage_root() / "MO-PROT-FAIL-LINK").exists()

    # Non-synthetic dataset blocked when allow_non_synthetic_data is False
    from medusa.domain.models import Dataset

    db = next(app.dependency_overrides[get_session]())
    try:
        db.add(
            Dataset(
                dataset_id="DATASET-PUB-PROT",
                name="Public Proteomics",
                version="1.0",
                source_type="public_authorized",
                access_status="approved",
                authorization_reference="CC-BY-4.0-AUTH",
                license_reference="https://spdx.org/licenses/CC-BY-4.0",
            )
        )
        db.commit()
    finally:
        db.close()

    pub_meta = {**metadata, "analysis_id": "MO-PROT-PUB-BLK", "dataset_id": "DATASET-PUB-PROT"}
    pub_res = client.post(
        "/bioinformatics/analyses/proteomics",
        data={"metadata_json": json.dumps(pub_meta)},
        files={
            "sample_manifest_file": ("samples.csv", manifest, "text/csv"),
            "quant_matrix_file": ("proteinGroups.csv", matrix, "text/csv"),
        },
    )
    assert pub_res.status_code == 403


def test_metabolomics_adapter_qc_rsd_drift_blank_is_and_redox_pools(synthetic_setup, tmp_path, monkeypatch):
    monkeypatch.setenv("MEDUSA_BIOINFORMATICS_STORAGE", str(tmp_path / "bio-store"))
    client = synthetic_setup

    manifest = _csv_bytes(
        ["sample_id", "sample_role", "condition", "biological_replicate_id", "batch", "injection_order"],
        [
            ["M1", "biological", "control", "BR1", "B1", 2],
            ["M2", "biological", "control", "BR2", "B2", 3],
            ["M3", "biological", "control", "BR3", "B1", 4],
            ["M4", "biological", "stress", "BR4", "B2", 6],
            ["M5", "biological", "stress", "BR5", "B1", 7],
            ["M6", "biological", "stress", "BR6", "B2", 8],
            ["QC1", "pooled_qc", "QC", "QC1", "B1", 1],
            ["QC2", "pooled_qc", "QC", "QC2", "B1", 5],
            ["QC3", "pooled_qc", "QC", "QC3", "B2", 9],
            ["BLK1", "extraction_blank", "blank", "BLK1", "B1", 10],
        ],
    )
    matrix = _csv_bytes(
        [
            "feature_id", "metabolite_name", "is_internal_standard",
            "M1", "M2", "M3", "M4", "M5", "M6", "QC1", "QC2", "QC3", "BLK1",
        ],
        [
            ["HMDB_IS_LAC", "13C3-Lactate", "true", 1000, 1020, 980, 1010, 990, 1005, 1000, 1010, 995, 10],
            ["HMDB0000902", "NAD+", "false", 50000, 51000, 49500, 18000, 17500, 18200, 34000, 34200, 33800, 100],
            ["HMDB0001487", "NADH", "false", 10000, 10200, 9900, 24000, 23500, 24500, 17000, 16900, 17100, 50],
            ["HMDB0000125", "GSH", "false", 80000, 81000, 79500, 32000, 31500, 32500, 56000, 55800, 56200, 200],
            ["HMDB0003337", "GSSG", "false", 4000, 4100, 3950, 16000, 15800, 16200, 10000, 9900, 10100, 20],
            # High Pooled QC RSD feature (>0.25)
            ["HMDB_NOISY", "NoisyFeature", "false", 2000, 2100, 1950, 2050, 2000, 1980, 200, 1200, 3500, 10],
            # Extraction blank carryover contamination (blank/bio mean > 0.20)
            ["HMDB_CARRYOVER", "PhthalateContam", "false", 1000, 1050, 980, 1020, 990, 1010, 1000, 990, 1010, 750],
        ],
    )
    metadata = {
        "analysis_id": "MO-METAB-TEST-001",
        "dataset_id": "DATASET-SYN-001",
        "study_accession": "MTBLS-SYN-001",
        "organism": "Homo sapiens",
        "tissue": "synthetic cell extract",
        "domain_ids": ["DOM-002", "DOM-005"],
        "data_level": "internal_standard_normalized",
        "feature_namespace": "HMDB",
        "quantification_or_assay_method": "HILIC-MS/MS targeted metabolomics",
        "software_versions": {"MS-DIAL": "5.1"},
        "reference_metadata": {
            "spectral_library_version": "HMDB_5.0",
            "chromatography_method": "HILIC_neg_pos",
        },
        "normalization_method": "internal_standard_and_log2",
        "internal_standard_feature_id": "HMDB_IS_LAC",
        "qc_rsd_threshold": 0.25,
        "blank_ratio_threshold": 0.20,
        "min_pooled_qc_injections": 3,
        "contrasts": [
            {
                "contrast_id": "stress_vs_ctrl",
                "numerator_condition": "stress",
                "denominator_condition": "control",
            }
        ],
    }

    res = client.post(
        "/bioinformatics/analyses/metabolomics",
        data={"metadata_json": json.dumps(metadata)},
        files={
            "sample_manifest_file": ("samples.csv", manifest, "text/csv"),
            "quant_matrix_file": ("metabolites.csv", matrix, "text/csv"),
        },
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["modality"] == "metabolomics"
    qc = body["qc_report"]
    assert qc["pooled_qc_count"] == 3
    assert qc["extraction_blank_count"] == 1
    assert any(item["feature_id"] == "HMDB_NOISY" for item in qc["pooled_qc_rsd_audit"]["flagged_high_rsd_features"])
    assert any(item["feature_id"] == "HMDB_CARRYOVER" for item in qc["blank_contamination_audit"]["flagged_features"])

    pools = {p["ratio_id"]: p for p in body["results"]["descriptive_redox_and_energy_pools"]}
    assert "NAD_to_NADH" in pools
    assert "GSH_to_GSSG" in pools
    assert pools["NAD_to_NADH"]["mean_ratio_by_condition"]["control"] > pools["NAD_to_NADH"]["mean_ratio_by_condition"]["stress"]
    assert body["results"]["contrasts"]["stress_vs_ctrl"]["status"] == "completed"
    assert body["results"]["calibration_gate"]["status"] == "blocked"
    assert body["clinical_use_authorized"] is False


def test_single_cell_pseudobulk_anti_pseudoreplication_and_qc_filtering(synthetic_setup, tmp_path, monkeypatch):
    monkeypatch.setenv("MEDUSA_BIOINFORMATICS_STORAGE", str(tmp_path / "bio-store"))
    client = synthetic_setup

    cell_rows = []
    count_cols: dict[str, list[int]] = {}
    # 4 donors (2 control, 2 stress) x 3 retained Hepatocyte cells each
    for d_idx, (donor, cond) in enumerate([("D1", "control"), ("D2", "control"), ("D3", "stress"), ("D4", "stress")], 1):
        for c_sub in range(1, 4):
            cid = f"{donor}_H{c_sub}"
            batch = "B1" if d_idx in (1, 3) else "B2"
            cell_rows.append([cid, donor, cond, "Hepatocyte", batch, "false"])
            if cond == "control":
                count_cols[cid] = [10 + d_idx, 12 + c_sub, 800, 40]
            else:
                count_cols[cid] = [180 + d_idx, 140 + c_sub, 800, 45]

    # Filtered low-UMI cell, high-MT% cell, doublet, and rare Cholangiocyte (< min_cells=2)
    cell_rows.extend([
        ["CELL_LOW_UMI", "D1", "control", "Hepatocyte", "B1", "false"],
        ["CELL_HIGH_MT", "D2", "control", "Hepatocyte", "B2", "false"],
        ["CELL_DOUBLET", "D3", "stress", "Hepatocyte", "B1", "true"],
        ["CELL_RARE_CHOL", "D1", "control", "Cholangiocyte", "B1", "false"],
    ])
    count_cols["CELL_LOW_UMI"] = [20, 20, 50, 5]          # total UMI = 95 < 500
    count_cols["CELL_HIGH_MT"] = [50, 50, 100, 400]       # pct_mt = 66.7% > 20%
    count_cols["CELL_DOUBLET"] = [300, 300, 900, 30]      # doublet
    count_cols["CELL_RARE_CHOL"] = [200, 200, 700, 30]    # < min_cells_per_donor_celltype=2

    cell_manifest = _csv_bytes(
        ["cell_id", "donor_or_subject_id", "condition", "cell_type", "batch", "is_doublet"],
        cell_rows,
    )
    all_cids = [r[0] for r in cell_rows]
    genes = [("ENSG0001", "ATF4"), ("ENSG0002", "GDF15"), ("ENSG0003", "GAPDH"), ("ENSG0004", "MT-CO1")]
    counts_rows = [[gid, sym, *(count_cols[cid][g_idx] for cid in all_cids)] for g_idx, (gid, sym) in enumerate(genes)]
    counts_matrix = _csv_bytes(["gene_id", "gene_symbol", *all_cids], counts_rows)

    metadata = {
        "analysis_id": "MO-SC-TEST-001",
        "dataset_id": "DATASET-SYN-001",
        "study_accession": "GSE-SC-SYN-001",
        "organism": "Homo sapiens",
        "tissue": "liver",
        "data_level": "sparse_umi_counts_h5ad",
        "feature_namespace": "Ensembl_Gene",
        "quantification_or_assay_method": "10x Chromium v3 scRNA-seq",
        "software_versions": {"CellRanger": "8.0.0"},
        "reference_metadata": {
            "genome_assembly": "GRCh38",
            "annotation_release": "Ensembl_112",
            "cell_annotation_reference": "Azimuth_Human_Liver",
        },
        "min_umi_per_cell": 500,
        "min_genes_per_cell": 3,
        "max_pct_mt": 20.0,
        "min_cells_per_donor_celltype": 2,
        "min_donors_per_condition": 2,
        "contrasts": [
            {"contrast_id": "stress_vs_ctrl", "numerator_condition": "stress", "denominator_condition": "control"}
        ],
    }

    res = client.post(
        "/bioinformatics/analyses/single-cell",
        data={"metadata_json": json.dumps(metadata)},
        files={
            "cell_manifest_file": ("cells.csv", cell_manifest, "text/csv"),
            "counts_matrix_file": ("counts.csv", counts_matrix, "text/csv"),
        },
    )
    assert res.status_code == 201, res.text
    body = res.json()
    qc = body["qc_report"]
    assert qc["raw_cell_count"] == 16
    assert qc["retained_cell_count"] == 13
    assert qc["filtered_cell_count"] == 3
    assert qc["filter_reason_counts"] == {"low_umi": 1, "high_mito_pct": 1, "doublet": 1}
    assert qc["eligible_donor_celltype_pools"] == 4
    assert len(qc["excluded_low_cell_groups"]) == 1

    res_rep = body["results"]
    assert res_rep["statistical_unit"] == "donor_or_subject_id"
    assert res_rep["pseudoreplication_prevented"] is True
    hep_contrast = res_rep["cell_type_results"]["Hepatocyte"]["contrasts"]["stress_vs_ctrl"]
    # Strictly tested at donor level (2 vs 2), NOT 6 vs 6 cells
    assert hep_contrast["status"] == "completed"
    assert hep_contrast["numerator_sample_count"] == 2
    assert hep_contrast["denominator_sample_count"] == 2
    assert hep_contrast["significant_feature_count"] >= 2

    pb_info = body["artifacts"]["derived_pseudobulk_counts"]
    pb_path = storage_root() / pb_info["relative_path"]
    assert pb_path.is_file()
    with pb_path.open("r", encoding="utf-8", newline="") as handle:
        pb_rows = list(csv.DictReader(handle))
    # D1 retained 3 cells with ATF4 = 11 each -> exact integer sum 33
    assert pb_rows[0]["D1::control::Hepatocyte"] == "33"

    sc_crate = client.get("/fair/bioinformatics/analyses/MO-SC-TEST-001/ro-crate")
    assert sc_crate.status_code == 200
    sc_graph = {n["@id"]: n for n in sc_crate.json()["ro_crate_metadata"]["@graph"]}
    assert sc_graph[pb_info["relative_path"]]["epistemologicalStatus"] == "derived"

    # Anti-pseudoreplication contract errors: log_normalized_cells and missing donor column rejected
    log_norm_meta = {**metadata, "analysis_id": "MO-SC-FAIL-LOG", "data_level": "log_normalized_cells"}
    assert client.post(
        "/bioinformatics/analyses/single-cell",
        data={"metadata_json": json.dumps(log_norm_meta)},
        files={
            "cell_manifest_file": ("cells.csv", cell_manifest, "text/csv"),
            "counts_matrix_file": ("counts.csv", counts_matrix, "text/csv"),
        },
    ).status_code == 422

    bad_manifest = _csv_bytes(["cell_id", "condition", "cell_type"], [["D1_H1", "control", "Hepatocyte"], ["D1_H2", "control", "Hepatocyte"]])
    assert client.post(
        "/bioinformatics/analyses/single-cell",
        data={"metadata_json": json.dumps({**metadata, "analysis_id": "MO-SC-FAIL-NODONOR"})},
        files={
            "cell_manifest_file": ("cells.csv", bad_manifest, "text/csv"),
            "counts_matrix_file": ("counts.csv", counts_matrix, "text/csv"),
        },
    ).status_code == 422


def test_gse134986_import_supplements_fail_closed_and_runs_compare(tmp_path):
    workdir = tmp_path / "gse"
    for mode in ("historical-strict", "modern-reanalysis"):
        calc_dir = workdir / "analysis" / mode
        rows = [[f"ENSG00000000{i:03d}", 100.0, 2.0 if i % 2 == 0 else -1.5, 0.2, 1e-5, 0.001 if i <= 4 else 0.4] for i in range(1, 13)]
        for fname in (
            "supp_table_1_dox50_vs_dox0.csv",
            "supp_table_2_control_oligomycin_vs_untreated.csv",
            "supp_table_5_oma1_kd_oligomycin_vs_untreated.csv",
            "supp_table_6_dele1_kd_oligomycin_vs_untreated.csv",
            "supp_table_7_hri_kd_oligomycin_vs_untreated.csv",
        ):
            _write_csv(calc_dir / fname, ["gene_id", "baseMean", "log2FoldChange", "lfcSE", "pvalue", "padj"], rows)

    workflow_script = REPO_ROOT / "scripts" / "gse134986" / "workflow.py"
    bad_src = tmp_path / "bad_downloads"
    supp_rows = [[f"ENSG00000000{i:03d}", 1.9 if i % 2 == 0 else -1.4, 0.002 if i <= 4 else 0.5] for i in range(1, 13)]
    for tname in (
        "1556365_SuppTable1.csv",
        "1556365_SuppTable2.csv",
        "1556365_SuppTable6.csv",
        "1556365_SuppTable7.csv",
    ):
        _write_csv(bad_src / tname, ["Gene identifier", "log2 fold change", "padj"], supp_rows)
    (bad_src / "1556365_SuppTable5.csv").write_text(
        "<!DOCTYPE html><html><script>AwsWafIntegration</script><div>pow_challenge</div></html>",
        encoding="utf-8",
    )

    bad_proc = subprocess.run(
        [sys.executable, str(workflow_script), "--workdir", str(workdir), "import-supplements", "--source-dir", str(bad_src)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert bad_proc.returncode != 0
    assert not (workdir / "published_reference" / "1556365_SuppTable1.csv").exists()

    good_src = tmp_path / "good_downloads"
    for tname in (
        "1556365_SuppTable1.csv",
        "1556365_SuppTable2.csv",
        "1556365_SuppTable5.csv",
        "1556365_SuppTable6.csv",
        "NIHMS1556365-supplement-1556365_SuppTable7.csv",
    ):
        _write_csv(good_src / tname, ["Gene identifier", "log2 fold change", "padj"], supp_rows)

    good_proc = subprocess.run(
        [sys.executable, str(workflow_script), "--workdir", str(workdir), "import-supplements", "--source-dir", str(good_src)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert good_proc.returncode == 0, f"stderr:\n{good_proc.stderr}\nstdout:\n{good_proc.stdout}"
    manifest = json.loads((workdir / "published_reference" / "supplementary_manifest.json").read_text(encoding="utf-8"))
    assert manifest["source"] == "manual_browser_import"
    assert len(manifest["files"]) == 5
    for report_name in ("comparison_report.json", "comparison_report_modern.json"):
        rep = json.loads((workdir / "published_reference" / report_name).read_text(encoding="utf-8"))
        assert rep["all_comparisons_completed"] is True
        assert all(item["status"] == "compared" for item in rep["comparisons"].values())


def test_compare_supplementary_handles_pmc_supplemental_and_r_blank_headers(tmp_path):
    supp_mod = _load_script_module("compare_supplementary_hdrs", "scripts/gse134986/compare_supplementary.py")

    tbl1 = tmp_path / "1556365_SuppTable1.csv"
    _write_csv(
        tbl1,
        ["Supplemental Table 1", "baseMean", "log2FoldChange", "lfcSE", "stat", "pvalue", "padj", "Gene_symbol"],
        [
            [f"ENSG0000000{i:04d}.1", 100.0, 2.0 if i % 2 == 0 else -1.5, 0.2, 5.0, "NA" if i == 11 else 1e-4, "NA" if i == 11 else 0.01, f"G{i}"]
            for i in range(1, 13)
        ],
    )
    parsed_1 = supp_mod.parse_result(tbl1)
    assert len(parsed_1) == 12
    assert "ENSG00000000001" in parsed_1

    tbl5 = tmp_path / "1556365_SuppTable5.csv"
    _write_csv(
        tbl5,
        ["", "baseMean", "log2FoldChange", "lfcSE", "stat", "pvalue", "padj", "Gene_symbol"],
        [
            [f"ENSG0000000{i:04d}", 120.0, 1.5 if i % 2 == 0 else -1.2, 0.2, 4.0, 1e-3, "NA" if i > 8 else 0.02, f"G{i}"]
            for i in range(1, 13)
        ],
    )
    parsed_5 = supp_mod.parse_result(tbl5)
    assert len(parsed_5) == 12

    garbage_blank = tmp_path / "garbage_blank.csv"
    _write_csv(
        garbage_blank,
        ["", "log2FoldChange", "padj"],
        [[f"NOT_A_GENE_{i}", 1.0, 0.05] for i in range(1, 13)],
    )
    with pytest.raises(ValueError, match="Cannot find any of columns"):
        supp_mod.parse_result(garbage_blank)


def test_genomics_adapter_end_to_end_fair_and_guardrails(validation_setup, tmp_path, monkeypatch):
    monkeypatch.setenv("MEDUSA_BIOINFORMATICS_STORAGE", str(tmp_path / "bio-store-gen"))
    client = validation_setup

    manifest = _csv_bytes(
        ["sample_id", "condition", "batch", "mean_depth", "contamination_estimate"],
        [
            ["G1", "control", "b1", 42.0, 0.01],
            ["G2", "control", "b2", 38.0, 0.01],
            ["G3", "control", "b1", 40.0, 0.01],
            ["G4", "stress", "b1", 45.0, 0.01],
            ["G5", "stress", "b2", 39.0, 0.01],
            ["G6", "stress", "b1", 41.0, 0.01],
        ],
    )
    variants = _csv_bytes(
        ["sample_id", "variant_id", "gene_symbol", "ref", "alt", "vaf", "dp", "gq", "filter_status"],
        [
            ["G1", "rs101", "TP53", "C", "T", 0.45, 50, 99, "PASS"],
            ["G2", "rs102", "GAPDH", "G", "A", 0.50, 44, 90, "PASS"],
            ["G4", "rs201", "OMA1", "A", "G", 0.48, 52, 99, "PASS"],
            ["G5", "rs202", "OMA1", "C", "T", 0.51, 49, 98, "PASS"],
            ["G6", "rs203", "OMA1", "G", "A", 0.42, 46, 95, "PASS"],
            ["G4", "rs204", "DELE1", "T", "C", 0.35, 35, 92, "PASS"],
            # Low VAF & non-PASS rows must be filtered out
            ["G1", "rs301", "ATF4", "A", "C", 0.01, 20, 80, "PASS"],
            ["G4", "rs302", "ACTB", "C", "G", 0.40, 30, 10, "LOWGQ"],
        ],
    )
    metadata = {
        "analysis_id": "MO-GEN-TEST-001",
        "dataset_id": "DATASET-SYN-001",
        "study_accession": "EGAS-SYN-GEN01",
        "organism": "Homo sapiens",
        "tissue": "synthetic PBMC",
        "domain_ids": ["DOM-002"],
        "data_level": "filtered_variant_table",
        "feature_namespace": "HGNC",
        "quantification_or_assay_method": "WES GATK HaplotypeCaller",
        "software_versions": {"GATK": "4.5.0", "MEDUSA": "4.104.0-M3"},
        "reference_metadata": {"genome_assembly": "GRCh38", "reference_digest": "sha256:grch38syn"},
        "contrasts": [
            {"contrast_id": "stress_vs_ctrl", "numerator_condition": "stress", "denominator_condition": "control"}
        ],
        "model_version_ids": ["MODEL-VALIDATION-001"],
    }
    res = client.post(
        "/bioinformatics/analyses/genomics",
        data={"metadata_json": json.dumps(metadata)},
        files={
            "sample_manifest_file": ("samples.csv", manifest, "text/csv"),
            "variant_table_file": ("variants.csv", variants, "text/csv"),
        },
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["modality"] == "genomics"
    assert body["qc_report"]["retained_variant_rows"] == 6
    assert body["qc_report"]["filtered_variant_rows"] == 2
    assert body["results"]["variant_penetrance_or_causality_inferred"] is False
    assert body["results"]["clinical_use_authorized"] is False
    assert "OMA1" in body["results"]["mqc_pathway_gene_carriers"]
    assert "derived_gene_burden" in body["artifacts"]

    crate = client.get("/fair/bioinformatics/analyses/MO-GEN-TEST-001/ro-crate")
    assert crate.status_code == 200
    graph = {n["@id"]: n for n in crate.json()["ro_crate_metadata"]["@graph"]}
    assert graph[body["artifacts"]["derived_gene_burden"]["relative_path"]]["epistemologicalStatus"] == "derived"


def test_epigenomics_adapter_end_to_end_m_values_and_fair(validation_setup, tmp_path, monkeypatch):
    monkeypatch.setenv("MEDUSA_BIOINFORMATICS_STORAGE", str(tmp_path / "bio-store-epi"))
    client = validation_setup

    manifest = _csv_bytes(
        ["sample_id", "condition", "batch", "frip_score", "cell_purity"],
        [
            ["E1", "control", "chip1", 0.35, 0.85],
            ["E2", "control", "chip2", 0.32, 0.84],
            ["E3", "stress", "chip1", 0.38, 0.86],
            ["E4", "stress", "chip2", 0.34, 0.83],
        ],
    )
    matrix = _csv_bytes(
        ["cpg_id", "gene_symbol", "E1", "E2", "E3", "E4"],
        [
            ["cg00001", "OMA1", 0.12, 0.14, 0.78, 0.81],
            ["cg00002", "DELE1", 0.20, 0.19, 0.82, 0.80],
            ["cg00003", "GAPDH", 0.50, 0.51, 0.49, 0.50],
        ],
    )
    metadata = {
        "analysis_id": "MO-EPIGEN-TEST-001",
        "dataset_id": "DATASET-SYN-001",
        "study_accession": "GSE-SYN-EPI01",
        "organism": "Homo sapiens",
        "tissue": "synthetic hepatocyte",
        "domain_ids": ["DOM-002"],
        "data_level": "beta_values",
        "feature_namespace": "Illumina_CpG",
        "quantification_or_assay_method": "EPICv2 methylation array",
        "software_versions": {"minfi": "1.50", "MEDUSA": "4.104.0-M3"},
        "reference_metadata": {"genome_assembly": "GRCh38", "annotation_release": "GENCODE_46"},
        "contrasts": [
            {"contrast_id": "stress_vs_ctrl", "numerator_condition": "stress", "denominator_condition": "control"}
        ],
    }
    res = client.post(
        "/bioinformatics/analyses/epigenomics",
        data={"metadata_json": json.dumps(metadata)},
        files={
            "sample_manifest_file": ("samples.csv", manifest, "text/csv"),
            "region_matrix_file": ("betas.csv", matrix, "text/csv"),
        },
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["qc_report"]["status"] == "qc_passed"
    assert body["qc_report"]["testing_scale"] == "logit2_M_values_from_beta"
    assert body["results"]["epigenetic_clock_age_claims_blocked"] is True
    assert set(body["results"]["mqc_locus_symbols_covered"]) == {"DELE1", "OMA1"}
    assert body["results"]["contrasts"]["stress_vs_ctrl"]["significant_feature_count"] == 2

    bad_matrix = _csv_bytes(
        ["cpg_id", "gene_symbol", "E1", "E2", "E3", "E4"],
        [["cg00001", "OMA1", 1.25, 0.14, 0.78, 0.81], ["cg00002", "GAPDH", 0.5, 0.5, 0.5, 0.5]],
    )
    bad = client.post(
        "/bioinformatics/analyses/epigenomics",
        data={"metadata_json": json.dumps({**metadata, "analysis_id": "MO-EPIGEN-FAIL"})},
        files={
            "sample_manifest_file": ("samples.csv", manifest, "text/csv"),
            "region_matrix_file": ("betas.csv", bad_matrix, "text/csv"),
        },
    )
    assert bad.status_code == 422


def test_lipidomics_adapter_end_to_end_qc_is_and_fair(validation_setup, tmp_path, monkeypatch):
    monkeypatch.setenv("MEDUSA_BIOINFORMATICS_STORAGE", str(tmp_path / "bio-store-lip"))
    client = validation_setup

    manifest = _csv_bytes(
        ["sample_id", "condition", "sample_role", "injection_order", "batch"],
        [
            ["L1", "control", "biological", 2, "run1"],
            ["L2", "control", "biological", 5, "run1"],
            ["L3", "stress", "biological", 3, "run1"],
            ["L4", "stress", "biological", 6, "run1"],
            ["QC1", "qc", "pooled_qc", 1, "run1"],
            ["QC2", "qc", "pooled_qc", 4, "run1"],
            ["QC3", "qc", "pooled_qc", 7, "run1"],
            ["BLK1", "blank", "extraction_blank", 8, "run1"],
        ],
    )
    matrix = _csv_bytes(
        [
            "lipid_id", "species_name", "lipid_class", "adduct", "total_carbons",
            "double_bonds", "is_internal_standard", "spike_recovery_pct",
            "L1", "L2", "L3", "L4", "QC1", "QC2", "QC3", "BLK1",
        ],
        [
            ["LMGP1201", "CL(72:8)_IS", "CL", "[M-H]-", 72, 8, "true", 95.0, 1000, 1010, 995, 1005, 1000, 1005, 998, 5],
            ["LMGP1202", "CL(72:7)", "CL", "[M-H]-", 72, 7, "false", 92.0, 800, 820, 4100, 4200, 1800, 1820, 1810, 10],
            ["LMSP0201", "Cer(d18:1/16:0)", "CER", "[M+H]+", 34, 1, "false", 89.0, 500, 510, 2600, 2650, 1100, 1090, 1105, 8],
        ],
    )
    metadata = {
        "analysis_id": "MO-LIPID-TEST-001",
        "dataset_id": "DATASET-SYN-001",
        "study_accession": "MTBLS-SYN-LIP01",
        "organism": "Homo sapiens",
        "tissue": "synthetic mitochondrial extract",
        "domain_ids": ["DOM-002"],
        "data_level": "species_peak_areas",
        "feature_namespace": "LIPID_MAPS",
        "quantification_or_assay_method": "HILIC-MS/MS Lipidomics",
        "software_versions": {"LipidSearch": "5.1", "MEDUSA": "4.104.0-M3"},
        "reference_metadata": {
            "lipid_library_version": "LIPIDMAPS_2025",
            "adduct_and_chain_resolution_policy": "sum_composition",
        },
        "normalization_method": "class_internal_std_and_log2",
        "contrasts": [
            {"contrast_id": "stress_vs_ctrl", "numerator_condition": "stress", "denominator_condition": "control"}
        ],
    }
    res = client.post(
        "/bioinformatics/analyses/lipidomics",
        data={"metadata_json": json.dumps(metadata)},
        files={
            "sample_manifest_file": ("samples.csv", manifest, "text/csv"),
            "quant_matrix_file": ("lipids.csv", matrix, "text/csv"),
        },
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["qc_report"]["status"] == "qc_passed"
    assert body["qc_report"]["pooled_qc_count"] == 3
    assert body["results"]["membrane_permeability_inference_blocked"] is True
    assert body["results"]["contrasts"]["stress_vs_ctrl"]["significant_feature_count"] >= 2
    assert client.get("/fair/bioinformatics/analyses/MO-LIPID-TEST-001/prov").status_code == 200


def test_spatial_omics_adapter_anti_pseudoreplication_morans_i_and_fair(validation_setup, tmp_path, monkeypatch):
    monkeypatch.setenv("MEDUSA_BIOINFORMATICS_STORAGE", str(tmp_path / "bio-store-spat"))
    client = validation_setup

    spot_rows = [
        # D1 (control) - 4 valid TumorEdge spots
        ["S1", "D1", "control", "TumorEdge", 0, 0, "slide1", 1, 1200, 300, 4.0, 1],
        ["S2", "D1", "control", "TumorEdge", 1, 0, "slide1", 1, 1300, 310, 5.0, 1],
        ["S3", "D1", "control", "TumorEdge", 0, 1, "slide1", 1, 1150, 290, 4.5, 1],
        ["S4", "D1", "control", "TumorEdge", 1, 1, "slide1", 1, 1250, 305, 4.2, 1],
        # D2 (control) - 3 valid TumorEdge spots
        ["S5", "D2", "control", "TumorEdge", 10, 0, "slide2", 1, 1100, 280, 3.0, 1],
        ["S6", "D2", "control", "TumorEdge", 11, 0, "slide2", 1, 1120, 285, 3.2, 1],
        ["S7", "D2", "control", "TumorEdge", 10, 1, "slide2", 1, 1080, 275, 3.5, 1],
        # D3 (stress) - 3 valid TumorEdge spots
        ["S8", "D3", "stress", "TumorEdge", 0, 10, "slide1", 1, 1400, 340, 6.0, 1],
        ["S9", "D3", "stress", "TumorEdge", 1, 10, "slide1", 1, 1450, 350, 5.5, 1],
        ["S10", "D3", "stress", "TumorEdge", 0, 11, "slide1", 1, 1380, 330, 5.8, 1],
        # D4 (stress) - 3 valid TumorEdge spots
        ["S11", "D4", "stress", "TumorEdge", 10, 10, "slide2", 1, 1420, 345, 6.1, 1],
        ["S12", "D4", "stress", "TumorEdge", 11, 10, "slide2", 1, 1410, 340, 5.9, 1],
        ["S13", "D4", "stress", "TumorEdge", 10, 11, "slide2", 1, 1390, 335, 6.2, 1],
        # Filtered QC spots: out-of-tissue, unaligned fiducial, high MT
        ["S_OOT", "D1", "control", "Background", 50, 50, "slide1", 0, 60, 20, 1.0, 1],
        ["S_FID", "D2", "control", "TumorEdge", 51, 50, "slide2", 1, 900, 250, 4.0, 0],
        ["S_MT", "D3", "stress", "TumorEdge", 52, 50, "slide1", 1, 900, 250, 42.0, 1],
    ]
    spatial_manifest = _csv_bytes(
        ["spot_id", "donor_or_subject_id", "condition", "niche", "x", "y", "batch", "in_tissue", "total_counts", "detected_features", "pct_mt", "fiducial_aligned"],
        spot_rows,
    )
    all_spot_ids = [r[0] for r in spot_rows]
    # Strong induction of ATF4 & GDF15 in stress TumorEdge spots while GAPDH stable
    atf4_vals = [5, 5, 5, 5, 6, 6, 6, 90, 92, 88, 95, 91, 89, 2, 5, 10]
    gdf15_vals = [4, 4, 4, 4, 5, 5, 5, 80, 82, 79, 85, 83, 81, 1, 4, 8]
    gapdh_vals = [100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 10, 90, 90]
    spot_counts = _csv_bytes(
        ["gene_id", "gene_symbol", *all_spot_ids],
        [
            ["ENSG00000128272", "ATF4", *atf4_vals],
            ["ENSG00000130513", "GDF15", *gdf15_vals],
            ["ENSG00000111640", "GAPDH", *gapdh_vals],
        ],
    )
    metadata = {
        "analysis_id": "MO-SPAT-TEST-001",
        "dataset_id": "DATASET-SYN-001",
        "study_accession": "STDS-SYN-SPAT01",
        "organism": "Homo sapiens",
        "tissue": "synthetic Visium liver slice",
        "domain_ids": ["DOM-002"],
        "data_level": "spot_or_cell_counts",
        "feature_namespace": "Ensembl_Gene",
        "quantification_or_assay_method": "10x Visium SpaceRanger",
        "software_versions": {"SpaceRanger": "3.0", "MEDUSA": "4.104.0-M3"},
        "reference_metadata": {"genome_assembly": "GRCh38", "image_registration_version": "cytassist_v2"},
        "min_spots_per_donor_niche": 3,
        "min_donors_per_condition": 2,
        "contrasts": [
            {"contrast_id": "stress_vs_ctrl", "numerator_condition": "stress", "denominator_condition": "control"}
        ],
    }
    res = client.post(
        "/bioinformatics/analyses/spatial-omics",
        data={"metadata_json": json.dumps(metadata)},
        files={
            "spatial_manifest_file": ("spatial_spots.csv", spatial_manifest, "text/csv"),
            "spot_counts_file": ("spot_counts.csv", spot_counts, "text/csv"),
        },
    )
    assert res.status_code == 201, res.text
    body = res.json()
    qc = body["qc_report"]
    assert qc["raw_spot_count"] == 16
    assert qc["retained_spot_count"] == 13
    assert qc["filter_reason_counts"] == {"out_of_tissue": 1, "fiducial_unaligned": 1, "high_pct_mt": 1}
    assert qc["descriptive_spatial_autocorrelation_only"] is True
    assert len(qc["descriptive_knn_morans_i"]) >= 2

    res_rep = body["results"]
    assert res_rep["statistical_unit"] == "donor_or_subject_id"
    assert res_rep["pseudoreplication_prevented"] is True
    assert res_rep["paracrine_causality_inferred"] is False
    niche_contrast = res_rep["niche_results"]["TumorEdge"]["contrasts"]["stress_vs_ctrl"]
    # Strictly tested at donor/specimen level (2 vs 2), NOT 6 vs 7 spots
    assert niche_contrast["numerator_sample_count"] == 2
    assert niche_contrast["denominator_sample_count"] == 2
    assert niche_contrast["significant_feature_count"] >= 2

    spat_crate = client.get("/fair/bioinformatics/analyses/MO-SPAT-TEST-001/ro-crate")
    assert spat_crate.status_code == 200
    pb_rel = body["artifacts"]["derived_spatial_pseudobulk_counts"]["relative_path"]
    spat_graph = {n["@id"]: n for n in spat_crate.json()["ro_crate_metadata"]["@graph"]}
    assert spat_graph[pb_rel]["epistemologicalStatus"] == "derived"

