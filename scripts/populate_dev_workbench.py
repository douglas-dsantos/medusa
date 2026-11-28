#!/usr/bin/env python3
"""Idempotently populate a MEDUSA database with empirical GSE134986 RNA-seq audits and synthetic multi-omics demos."""

from __future__ import annotations

import argparse
import csv
from dataclasses import replace
import hashlib
import io
import json
import os
from pathlib import Path
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
if str(REPO_ROOT / "scripts" / "gse134986") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts" / "gse134986"))

FROZEN_RI5_BUNDLE_REL = Path("data/GSE134986/api_bundles/GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip")
EXPECTED_RI5_BUNDLE_SHA256 = "1c17d8b952f4afdf01ed11b441998a0968a12d897ea8870cb31dd5ca064747cc"


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _csv_bytes(headers: list[str], rows: list[list[object]]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    writer.writerows(rows)
    return buf.getvalue().encode("utf-8")


def _ensure_gse134986_transcriptomics(
    client: Any,
    *,
    bundle_path: Path,
    fdr_threshold: float,
) -> dict[str, Any]:
    from ingest_empirical_audit import PERTURBATION_PROBE_SPECS, _read_bundle_zip, _run_probe_and_audit

    if not bundle_path.is_file():
        raise FileNotFoundError(f"GSE134986 bundle ZIP not found: {bundle_path}")
    actual_sha256 = _sha256_file(bundle_path)
    if bundle_path.resolve() == (REPO_ROOT / FROZEN_RI5_BUNDLE_REL).resolve() and actual_sha256 != EXPECTED_RI5_BUNDLE_SHA256:
        raise RuntimeError(
            f"Frozen GSE134986 bundle SHA-256 mismatch: expected {EXPECTED_RI5_BUNDLE_SHA256}, got {actual_sha256}"
        )

    bundle_files = _read_bundle_zip(bundle_path)
    metadata = json.loads(bundle_files["metadata.json"].decode("utf-8"))
    dataset_id = metadata["dataset_id"]
    analysis_id = metadata["analysis_id"]

    datasets_resp = client.get("/datasets", params={"limit": 500})
    if datasets_resp.status_code != 200:
        raise RuntimeError(f"Failed to list datasets: {datasets_resp.status_code} {datasets_resp.text}")
    existing_dataset_ids = {item["dataset_id"] for item in datasets_resp.json().get("items", [])}

    dataset_created = False
    if dataset_id not in existing_dataset_ids:
        ds_resp = client.post(
            "/datasets",
            json={
                "dataset_id": dataset_id,
                "name": "GSE134986 HEK293T OMA1-DELE1-HRI RNA-seq",
                "version": "1.0",
                "source_type": "public_authorized",
                "access_status": "approved",
                "authorization_reference": "NCBI-GEO:GSE134986; BioProject:PRJNA557038; Guo et al., Nature 2020",
                "license_reference": "Public GEO open-access deposition (DOI:10.1038/s41586-020-2078-2)",
                "protocol_code": "MEDUSA-RI4-GSE134986-AP-v1",
            },
        )
        if ds_resp.status_code != 201:
            raise RuntimeError(f"Failed to register dataset {dataset_id}: {ds_resp.status_code} {ds_resp.text}")
        dataset_created = True

    analysis_created = False
    existing_tx = client.get(f"/biology/transcriptomics/analyses/{analysis_id}")
    if existing_tx.status_code == 404:
        upload_resp = client.post(
            "/biology/transcriptomics/analyses",
            data={"metadata_json": json.dumps(metadata), "ora_all_contrasts": "true"},
            files={
                "sample_manifest_file": ("sample_manifest.csv", bundle_files["sample_manifest.csv"], "text/csv"),
                "expression_matrix_file": ("expression_matrix.csv", bundle_files["expression_matrix.csv"], "text/csv"),
                "differential_results_file": ("differential_results.csv", bundle_files["differential_results.csv"], "text/csv"),
                "gene_sets_file": ("gene_sets.gmt", bundle_files["gene_sets.gmt"], "text/plain"),
            },
        )
        if upload_resp.status_code != 201:
            raise RuntimeError(f"Transcriptomics upload failed: {upload_resp.status_code} {upload_resp.text}")
        analysis_created = True

    verified_tx = client.get(f"/biology/transcriptomics/analyses/{analysis_id}")
    if verified_tx.status_code != 200 or not verified_tx.json().get("analysis_digest_valid"):
        raise RuntimeError(f"Transcriptomics verification failed for {analysis_id}")

    declared_contrasts = {c["contrast_id"] for c in metadata.get("contrasts", [])}
    audits_created: list[str] = []
    audits_existing: list[str] = []
    for spec in PERTURBATION_PROBE_SPECS:
        if spec["perturbed_contrast_id"] not in declared_contrasts:
            continue
        audit_id = f"TXA-GSE134986-{spec['perturbation']}"
        if client.get(f"/biology/transcriptomics/audits/{audit_id}").status_code == 200:
            audits_existing.append(audit_id)
            continue
        _run_probe_and_audit(
            client,
            analysis_id=analysis_id,
            declared_contrasts=declared_contrasts,
            spec=spec,
            fdr_threshold=fdr_threshold,
        )
        audits_created.append(audit_id)

    ri_arms = [
        {
            "arm_id": spec["perturbation"],
            "perturbed_contrast_id": spec["perturbed_contrast_id"],
            "interaction_contrast_id": spec["interaction_contrast_id"],
        }
        for spec in PERTURBATION_PROBE_SPECS
        if spec["perturbed_contrast_id"] in declared_contrasts
        and spec["interaction_contrast_id"] in declared_contrasts
    ]
    ri_audit_specs: list[tuple[str, str, dict[str, Any]]] = []
    if len(ri_arms) >= 2:
        epistasis_payload: dict[str, Any] = {
            "audit_id": "TXE-GSE134986-RI10-3KD-EPI",
            "analysis_id": analysis_id,
            "baseline_contrast_id": "control_oligomycin_vs_untreated",
            "arms": ri_arms,
            "fdr_threshold": fdr_threshold,
            "include_uploaded_gene_sets": True,
        }
        if "control_dox50_vs_dox0" in declared_contrasts:
            epistasis_payload["confounder_contrast_id"] = "control_dox50_vs_dox0"
        ri_audit_specs.extend([
            ("TXE-GSE134986-RI10-3KD-EPI", "/biology/transcriptomics/epistasis-decomposition", epistasis_payload),
            ("TXV-GSE134986-RI11-DISP", "/biology/transcriptomics/replicate-dispersion", {
                "audit_id": "TXV-GSE134986-RI11-DISP",
                "analysis_id": analysis_id,
                "reference_condition": "CONTROL__UNTREATED",
                "min_global_mean": 5.0,
                "heteroscedastic_variance_ratio_threshold": 1.5,
                "include_uploaded_gene_sets": True,
            }),
            ("TXS-GSE134986-RI11-SCALE", "/biology/transcriptomics/effect-scaling", {
                "audit_id": "TXS-GSE134986-RI11-SCALE",
                "analysis_id": analysis_id,
                "baseline_contrast_id": "control_oligomycin_vs_untreated",
                "arms": ri_arms,
                "fdr_threshold": fdr_threshold,
                "include_uploaded_gene_sets": True,
            }),
        ])
    for audit_id, endpoint, payload in ri_audit_specs:
        if client.get(f"/biology/transcriptomics/audits/{audit_id}").status_code == 200:
            audits_existing.append(audit_id)
            continue
        audit_resp = client.post(endpoint, json=payload)
        if audit_resp.status_code != 201:
            raise RuntimeError(f"RI interpretive audit {audit_id} failed: {audit_resp.status_code} {audit_resp.text}")
        audits_created.append(audit_id)

    # Seed lfcSE + LOSO enriched RI13/RI14/RI15 transcriptomics audits when DESeq2 dirs are present read-only
    gse_work = bundle_path.resolve().parents[1]
    hist_dir = gse_work / "analysis" / "historical-strict"
    loso_dir = gse_work / "analysis" / "loso-outlier-check"
    if hist_dir.is_dir() and loso_dir.is_dir():
        import evaluate_heteroscedasticity_and_model_selection as ri11_eval
        import evaluate_heteroscedasticity_and_washout_ri12 as ri12_eval
        import evaluate_residual_bifurcation_and_robust_gls_ri14 as ri14_eval

        primary_ri14_id = "TX-GSE134986-HISTORICALSTRICT-RI14"
        loso_ri14_id = "TX-GSE134986-HISTORICALSTRICT-RI14-LOSO"
        if (
            client.get(f"/biology/transcriptomics/analyses/{primary_ri14_id}").status_code == 404
            or client.get(f"/biology/transcriptomics/analyses/{loso_ri14_id}").status_code == 404
        ):
            valid_gene_ids = ri11_eval._load_valid_gene_ids(bundle_files["expression_matrix.csv"])
            gmt_bytes, _ = ri14_eval._build_ri14_orthogonal_gmt(
                work=gse_work,
                base_gmt_bytes=bundle_files["gene_sets.gmt"],
                analysis_mode="historical-strict",
                fdr_threshold=fdr_threshold,
                lfc_threshold=0.5,
            )
            if client.get(f"/biology/transcriptomics/analyses/{primary_ri14_id}").status_code == 404:
                base_meta_p = {**metadata, "analysis_id": primary_ri14_id}
                diff_p, meta_p, _ = ri11_eval._build_lfcse_differential_payload(
                    analysis_dir=hist_dir,
                    matrix_gene_ids=valid_gene_ids,
                    base_metadata=base_meta_p,
                    contrast_specs=ri12_eval.RI12_CONTRAST_CSVS,
                )
                up_p = client.post(
                    "/biology/transcriptomics/analyses",
                    data={"metadata_json": json.dumps(meta_p), "ora_all_contrasts": "true"},
                    files={
                        "sample_manifest_file": ("sample_manifest.csv", bundle_files["sample_manifest.csv"], "text/csv"),
                        "expression_matrix_file": ("expression_matrix.csv", bundle_files["expression_matrix.csv"], "text/csv"),
                        "differential_results_file": ("differential_results.csv", diff_p, "text/csv"),
                        "gene_sets_file": ("gene_sets.gmt", gmt_bytes, "text/plain"),
                    },
                )
                if up_p.status_code != 201:
                    raise RuntimeError(f"RI14 primary upload failed: {up_p.status_code} {up_p.text}")
            if client.get(f"/biology/transcriptomics/analyses/{loso_ri14_id}").status_code == 404:
                loso_sm, loso_em = ri14_eval._filter_bundle_samples(
                    sample_manifest_bytes=bundle_files["sample_manifest.csv"],
                    expression_matrix_bytes=bundle_files["expression_matrix.csv"],
                    omit_samples={"GSM3983157", "GSM3983162"},
                )
                diff_l, meta_l, _ = ri14_eval._build_loso_merged_differential_payload(
                    work=gse_work,
                    valid_gene_ids=valid_gene_ids,
                    metadata_base=metadata,
                    loso_analysis_id=loso_ri14_id,
                )
                up_l = client.post(
                    "/biology/transcriptomics/analyses",
                    data={"metadata_json": json.dumps(meta_l), "ora_all_contrasts": "true"},
                    files={
                        "sample_manifest_file": ("sample_manifest.csv", loso_sm, "text/csv"),
                        "expression_matrix_file": ("expression_matrix.csv", loso_em, "text/csv"),
                        "differential_results_file": ("differential_results.csv", diff_l, "text/csv"),
                        "gene_sets_file": ("gene_sets.gmt", gmt_bytes, "text/plain"),
                    },
                )
                if up_l.status_code != 201:
                    raise RuntimeError(f"RI14 LOSO upload failed: {up_l.status_code} {up_l.text}")

        ri14_specs = [
            ("TXD-GSE134986-RI13-EIV", "/biology/transcriptomics/correlated-disjoint-scaling", {
                "audit_id": "TXD-GSE134986-RI13-EIV",
                "analysis_id": primary_ri14_id,
                "baseline_contrast_id": "control_oligomycin_vs_untreated",
                "arms": ri_arms,
                "reference_condition": "CONTROL__UNTREATED",
                "auto_omit_leverage_drivers": True,
                "include_uploaded_gene_sets": True,
            }),
            ("TXR-GSE134986-RI14-BIF", "/biology/transcriptomics/residual-bifurcation", {
                "audit_id": "TXR-GSE134986-RI14-BIF",
                "analysis_id": primary_ri14_id,
                "baseline_contrast_id": "control_oligomycin_vs_untreated",
                "arms": ri_arms,
                "reference_analysis_id": loso_ri14_id,
                "reference_label": "loso_outlier_check",
                "fdr_threshold": fdr_threshold,
                "absolute_log2_fold_change_threshold": 0.5,
                "z_outlier_threshold": 3.0,
                "include_uploaded_gene_sets": True,
            }),
            ("TXC-GSE134986-RI15-VIF", "/biology/transcriptomics/correlated-panel-vif-bifurcation", {
                "audit_id": "TXC-GSE134986-RI15-VIF",
                "analysis_id": primary_ri14_id,
                "baseline_contrast_id": "control_oligomycin_vs_untreated",
                "arms": ri_arms,
                "reference_analysis_id": loso_ri14_id,
                "reference_label": "loso_outlier_removed_omitting_GSM3983157_GSM3983162",
                "reference_condition": "CONTROL__UNTREATED",
                "fdr_threshold": fdr_threshold,
                "z_outlier_threshold": 3.0,
                "min_global_mean": 5.0,
                "include_uploaded_gene_sets": True,
            }),
        ]
        for audit_id, endpoint, payload in ri14_specs:
            if client.get(f"/biology/transcriptomics/audits/{audit_id}").status_code == 200:
                audits_existing.append(audit_id)
                continue
            audit_resp = client.post(endpoint, json=payload)
            if audit_resp.status_code != 201:
                raise RuntimeError(f"RI14/15 audit {audit_id} failed: {audit_resp.status_code} {audit_resp.text}")
            audits_created.append(audit_id)

    return {
        "dataset_id": dataset_id,
        "dataset_created": dataset_created,
        "analysis_id": analysis_id,
        "analysis_created": analysis_created,
        "artifact_integrity_valid": bool(verified_tx.json().get("artifact_integrity", {}).get("valid")),
        "audits_created": audits_created,
        "audits_existing": audits_existing,
    }


def _ensure_synthetic_multiomics_demos(client: Any) -> dict[str, Any]:
    """Seed explicitly labeled synthetic-only multi-omics adapter examples on DATASET-SYN-001."""
    prot_id = "MO-PROT-DEMO-SYN-01"
    metab_id = "MO-METAB-DEMO-SYN-01"
    created: list[str] = []
    existing: list[str] = []

    if client.get(f"/bioinformatics/analyses/{prot_id}").status_code == 200:
        existing.append(prot_id)
    else:
        prot_manifest = _csv_bytes(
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
        prot_matrix = _csv_bytes(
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
            ],
        )
        prot_meta = {
            "analysis_id": prot_id,
            "dataset_id": "DATASET-SYN-001",
            "study_accession": "PXD-SYN-DEV-01",
            "organism": "Homo sapiens",
            "tissue": "synthetic_in_silico_proteomics_demo",
            "domain_ids": ["DOM-002", "DOM-006"],
            "data_level": "protein_group_lfq",
            "feature_namespace": "UniProtKB",
            "quantification_or_assay_method": "DIA LC-MS/MS MaxLFQ (synthetic fixture)",
            "software_versions": {"DIA-NN": "1.8.1", "MEDUSA": "4.104.0-RI15"},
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
            "model_version_ids": ["MEDUSA-BIO-MQC-MTUPR-ISR-1.0.0"],
            "variable_context_codes": ["SYNTHETIC_FEATURE_01"],
        }
        res_prot = client.post(
            "/bioinformatics/analyses/proteomics",
            data={"metadata_json": json.dumps(prot_meta)},
            files={
                "sample_manifest_file": ("samples.csv", prot_manifest, "text/csv"),
                "quant_matrix_file": ("proteinGroups.csv", prot_matrix, "text/csv"),
            },
        )
        if res_prot.status_code != 201:
            raise RuntimeError(f"Synthetic proteomics seed failed: {res_prot.status_code} {res_prot.text}")
        created.append(prot_id)

    if client.get(f"/bioinformatics/analyses/{metab_id}").status_code == 200:
        existing.append(metab_id)
    else:
        metab_manifest = _csv_bytes(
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
        metab_matrix = _csv_bytes(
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
            ],
        )
        metab_meta = {
            "analysis_id": metab_id,
            "dataset_id": "DATASET-SYN-001",
            "study_accession": "MTBLS-SYN-DEV-01",
            "organism": "Homo sapiens",
            "tissue": "synthetic_in_silico_metabolomics_demo",
            "domain_ids": ["DOM-002", "DOM-005"],
            "data_level": "internal_standard_normalized",
            "feature_namespace": "HMDB",
            "quantification_or_assay_method": "HILIC-MS/MS targeted metabolomics (synthetic fixture)",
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
        res_metab = client.post(
            "/bioinformatics/analyses/metabolomics",
            data={"metadata_json": json.dumps(metab_meta)},
            files={
                "sample_manifest_file": ("samples.csv", metab_manifest, "text/csv"),
                "quant_matrix_file": ("metabolites.csv", metab_matrix, "text/csv"),
            },
        )
        if res_metab.status_code != 201:
            raise RuntimeError(f"Synthetic metabolomics seed failed: {res_metab.status_code} {res_metab.text}")
        created.append(metab_id)

    sc_cell_rows = [
        *[
            [f"D{d}_H{sub}", f"D{d}", "control" if d <= 2 else "stress", "Hepatocyte", "B1" if d % 2 else "B2", "false"]
            for d in range(1, 5)
            for sub in range(1, 4)
        ],
        ["CELL_LOW_UMI", "D1", "control", "Hepatocyte", "B1", "false"],
        ["CELL_HIGH_MT", "D2", "control", "Hepatocyte", "B2", "false"],
        ["CELL_DOUBLET", "D3", "stress", "Hepatocyte", "B1", "true"],
        ["CELL_RARE_CHOL", "D1", "control", "Cholangiocyte", "B1", "false"],
    ]
    sc_cids = [r[0] for r in sc_cell_rows]
    sc_counts_by_cid: dict[str, list[int]] = {
        **{
            f"D{d}_H{sub}": (
                [12 + d, 14 + sub, 800, 40] if d <= 2 else [180 + d, 145 + sub, 800, 45]
            )
            for d in range(1, 5)
            for sub in range(1, 4)
        },
        "CELL_LOW_UMI": [20, 20, 50, 5],
        "CELL_HIGH_MT": [50, 50, 100, 400],
        "CELL_DOUBLET": [300, 300, 900, 30],
        "CELL_RARE_CHOL": [200, 200, 700, 30],
    }
    sc_genes = [("ENSG00000128272", "ATF4"), ("ENSG00000130513", "GDF15"), ("ENSG00000111640", "GAPDH"), ("ENSG00000198804", "MT-CO1")]

    spat_rows = [
        *[
            [f"S{i}", "D1" if i <= 4 else "D2", "control", "TumorEdge", i - 1 if i <= 4 else i + 5, i % 2, "slide1" if i <= 4 else "slide2", 1, 1200, 300, 4.0, 1]
            for i in range(1, 8)
        ],
        *[
            [f"S{i}", "D3" if i <= 10 else "D4", "stress", "TumorEdge", i - 8 if i <= 10 else i - 1, 10 + (i % 2), "slide1" if i <= 10 else "slide2", 1, 1410, 340, 5.8, 1]
            for i in range(8, 14)
        ],
        ["S_OOT", "D1", "control", "Background", 50, 50, "slide1", 0, 60, 20, 1.0, 1],
        ["S_FID", "D2", "control", "TumorEdge", 51, 50, "slide2", 1, 900, 250, 4.0, 0],
        ["S_MT", "D3", "stress", "TumorEdge", 52, 50, "slide1", 1, 900, 250, 42.0, 1],
    ]
    spat_ids = [r[0] for r in spat_rows]
    spat_atf4 = [5, 5, 5, 5, 6, 6, 6, 90, 92, 88, 95, 91, 89, 2, 5, 10]
    spat_gdf15 = [4, 4, 4, 4, 5, 5, 5, 80, 82, 79, 85, 83, 81, 1, 4, 8]
    spat_gapdh = [100] * 13 + [10, 90, 90]

    remaining_specs: list[tuple[str, str, dict[str, Any], dict[str, tuple[str, bytes, str]]]] = [
        (
            "MO-GEN-DEMO-SYN-01",
            "/bioinformatics/analyses/genomics",
            {
                "analysis_id": "MO-GEN-DEMO-SYN-01",
                "dataset_id": "DATASET-SYN-001",
                "study_accession": "EGAS-SYN-DEV-01",
                "organism": "Homo sapiens",
                "tissue": "synthetic_in_silico_pbmc",
                "domain_ids": ["DOM-002"],
                "data_level": "filtered_variant_table",
                "feature_namespace": "HGNC",
                "quantification_or_assay_method": "WES GATK HaplotypeCaller (synthetic fixture)",
                "software_versions": {"GATK": "4.5.0", "MEDUSA": "4.104.0-RI15"},
                "reference_metadata": {"genome_assembly": "GRCh38", "reference_digest": "sha256:grch38syn"},
                "contrasts": [{"contrast_id": "stress_vs_ctrl", "numerator_condition": "stress", "denominator_condition": "control"}],
                "model_version_ids": ["MEDUSA-BIO-MQC-MTUPR-ISR-1.0.0"],
            },
            {
                "sample_manifest_file": ("samples.csv", _csv_bytes(
                    ["sample_id", "condition", "batch", "mean_depth", "contamination_estimate"],
                    [["G1", "control", "b1", 42.0, 0.01], ["G2", "control", "b2", 38.0, 0.01], ["G3", "control", "b1", 40.0, 0.01], ["G4", "stress", "b1", 45.0, 0.01], ["G5", "stress", "b2", 39.0, 0.01], ["G6", "stress", "b1", 41.0, 0.01]],
                ), "text/csv"),
                "variant_table_file": ("variants.csv", _csv_bytes(
                    ["sample_id", "variant_id", "gene_symbol", "ref", "alt", "vaf", "dp", "gq", "filter_status"],
                    [["G1", "rs101", "TP53", "C", "T", 0.45, 50, 99, "PASS"], ["G2", "rs102", "GAPDH", "G", "A", 0.50, 44, 90, "PASS"], ["G4", "rs201", "OMA1", "A", "G", 0.48, 52, 99, "PASS"], ["G5", "rs202", "OMA1", "C", "T", 0.51, 49, 98, "PASS"], ["G6", "rs203", "OMA1", "G", "A", 0.42, 46, 95, "PASS"], ["G4", "rs204", "DELE1", "T", "C", 0.35, 35, 92, "PASS"]],
                ), "text/csv"),
            },
        ),
        (
            "MO-EPIGEN-DEMO-SYN-01",
            "/bioinformatics/analyses/epigenomics",
            {
                "analysis_id": "MO-EPIGEN-DEMO-SYN-01",
                "dataset_id": "DATASET-SYN-001",
                "study_accession": "GSE-SYN-EPI-DEV-01",
                "organism": "Homo sapiens",
                "tissue": "synthetic_in_silico_hepatocyte",
                "domain_ids": ["DOM-002"],
                "data_level": "beta_values",
                "feature_namespace": "Illumina_CpG",
                "quantification_or_assay_method": "EPICv2 methylation array (synthetic fixture)",
                "software_versions": {"minfi": "1.50", "MEDUSA": "4.104.0-RI15"},
                "reference_metadata": {"genome_assembly": "GRCh38", "annotation_release": "GENCODE_46"},
                "contrasts": [{"contrast_id": "stress_vs_ctrl", "numerator_condition": "stress", "denominator_condition": "control"}],
            },
            {
                "sample_manifest_file": ("samples.csv", _csv_bytes(
                    ["sample_id", "condition", "batch", "frip_score", "cell_purity"],
                    [["E1", "control", "chip1", 0.35, 0.85], ["E2", "control", "chip2", 0.32, 0.84], ["E3", "stress", "chip1", 0.38, 0.86], ["E4", "stress", "chip2", 0.34, 0.83]],
                ), "text/csv"),
                "region_matrix_file": ("betas.csv", _csv_bytes(
                    ["cpg_id", "gene_symbol", "E1", "E2", "E3", "E4"],
                    [["cg00001", "OMA1", 0.12, 0.14, 0.78, 0.81], ["cg00002", "DELE1", 0.20, 0.19, 0.82, 0.80], ["cg00003", "GAPDH", 0.50, 0.51, 0.49, 0.50]],
                ), "text/csv"),
            },
        ),
        (
            "MO-LIPID-DEMO-SYN-01",
            "/bioinformatics/analyses/lipidomics",
            {
                "analysis_id": "MO-LIPID-DEMO-SYN-01",
                "dataset_id": "DATASET-SYN-001",
                "study_accession": "MTBLS-SYN-LIP-DEV-01",
                "organism": "Homo sapiens",
                "tissue": "synthetic_mitochondrial_extract",
                "domain_ids": ["DOM-002"],
                "data_level": "species_peak_areas",
                "feature_namespace": "LIPID_MAPS",
                "quantification_or_assay_method": "HILIC-MS/MS Lipidomics (synthetic fixture)",
                "software_versions": {"LipidSearch": "5.1", "MEDUSA": "4.104.0-RI15"},
                "reference_metadata": {"lipid_library_version": "LIPIDMAPS_2025", "adduct_and_chain_resolution_policy": "sum_composition"},
                "normalization_method": "class_internal_std_and_log2",
                "contrasts": [{"contrast_id": "stress_vs_ctrl", "numerator_condition": "stress", "denominator_condition": "control"}],
            },
            {
                "sample_manifest_file": ("samples.csv", _csv_bytes(
                    ["sample_id", "condition", "sample_role", "injection_order", "batch"],
                    [["L1", "control", "biological", 2, "run1"], ["L2", "control", "biological", 5, "run1"], ["L3", "stress", "biological", 3, "run1"], ["L4", "stress", "biological", 6, "run1"], ["QC1", "qc", "pooled_qc", 1, "run1"], ["QC2", "qc", "pooled_qc", 4, "run1"], ["QC3", "qc", "pooled_qc", 7, "run1"], ["BLK1", "blank", "extraction_blank", 8, "run1"]],
                ), "text/csv"),
                "quant_matrix_file": ("lipids.csv", _csv_bytes(
                    ["lipid_id", "species_name", "lipid_class", "adduct", "total_carbons", "double_bonds", "is_internal_standard", "spike_recovery_pct", "L1", "L2", "L3", "L4", "QC1", "QC2", "QC3", "BLK1"],
                    [["LMGP1201", "CL(72:8)_IS", "CL", "[M-H]-", 72, 8, "true", 95.0, 1000, 1010, 995, 1005, 1000, 1005, 998, 5], ["LMGP1202", "CL(72:7)", "CL", "[M-H]-", 72, 7, "false", 92.0, 800, 820, 4100, 4200, 1800, 1820, 1810, 10], ["LMSP0201", "Cer(d18:1/16:0)", "CER", "[M+H]+", 34, 1, "false", 89.0, 500, 510, 2600, 2650, 1100, 1090, 1105, 8]],
                ), "text/csv"),
            },
        ),
        (
            "MO-SC-DEMO-SYN-01",
            "/bioinformatics/analyses/single-cell",
            {
                "analysis_id": "MO-SC-DEMO-SYN-01",
                "dataset_id": "DATASET-SYN-001",
                "study_accession": "GSE-SYN-SC-DEV-01",
                "organism": "Homo sapiens",
                "tissue": "synthetic_liver_pseudobulk",
                "data_level": "sparse_umi_counts_h5ad",
                "feature_namespace": "Ensembl_Gene",
                "quantification_or_assay_method": "10x Chromium v3 scRNA-seq (synthetic fixture)",
                "software_versions": {"CellRanger": "8.0.0", "MEDUSA": "4.104.0-RI15"},
                "reference_metadata": {"genome_assembly": "GRCh38", "annotation_release": "Ensembl_112", "cell_annotation_reference": "Azimuth_Human_Liver"},
                "min_umi_per_cell": 500,
                "min_genes_per_cell": 3,
                "max_pct_mt": 20.0,
                "min_cells_per_donor_celltype": 2,
                "min_donors_per_condition": 2,
                "contrasts": [{"contrast_id": "stress_vs_ctrl", "numerator_condition": "stress", "denominator_condition": "control"}],
            },
            {
                "cell_manifest_file": ("cells.csv", _csv_bytes(["cell_id", "donor_or_subject_id", "condition", "cell_type", "batch", "is_doublet"], sc_cell_rows), "text/csv"),
                "counts_matrix_file": ("counts.csv", _csv_bytes(["gene_id", "gene_symbol", *sc_cids], [[gid, sym, *(sc_counts_by_cid[cid][gi] for cid in sc_cids)] for gi, (gid, sym) in enumerate(sc_genes)]), "text/csv"),
            },
        ),
        (
            "MO-SPAT-DEMO-SYN-01",
            "/bioinformatics/analyses/spatial-omics",
            {
                "analysis_id": "MO-SPAT-DEMO-SYN-01",
                "dataset_id": "DATASET-SYN-001",
                "study_accession": "STDS-SYN-SPAT-DEV-01",
                "organism": "Homo sapiens",
                "tissue": "synthetic_visium_liver_slice",
                "domain_ids": ["DOM-002"],
                "data_level": "spot_or_cell_counts",
                "feature_namespace": "Ensembl_Gene",
                "quantification_or_assay_method": "10x Visium SpaceRanger (synthetic fixture)",
                "software_versions": {"SpaceRanger": "3.0", "MEDUSA": "4.104.0-RI15"},
                "reference_metadata": {"genome_assembly": "GRCh38", "image_registration_version": "cytassist_v2"},
                "min_spots_per_donor_niche": 3,
                "min_donors_per_condition": 2,
                "contrasts": [{"contrast_id": "stress_vs_ctrl", "numerator_condition": "stress", "denominator_condition": "control"}],
            },
            {
                "spatial_manifest_file": ("spatial_spots.csv", _csv_bytes(["spot_id", "donor_or_subject_id", "condition", "niche", "x", "y", "batch", "in_tissue", "total_counts", "detected_features", "pct_mt", "fiducial_aligned"], spat_rows), "text/csv"),
                "spot_counts_file": ("spot_counts.csv", _csv_bytes(["gene_id", "gene_symbol", *spat_ids], [["ENSG00000128272", "ATF4", *spat_atf4], ["ENSG00000130513", "GDF15", *spat_gdf15], ["ENSG00000111640", "GAPDH", *spat_gapdh]]), "text/csv"),
            },
        ),
    ]
    for analysis_id, endpoint, meta, files in remaining_specs:
        if client.get(f"/bioinformatics/analyses/{analysis_id}").status_code == 200:
            existing.append(analysis_id)
            continue
        resp = client.post(endpoint, data={"metadata_json": json.dumps(meta)}, files=files)
        if resp.status_code != 201:
            raise RuntimeError(f"Synthetic {meta.get('analysis_id')} seed failed: {resp.status_code} {resp.text}")
        created.append(analysis_id)

    return {"created": created, "existing": existing}


def _ensure_workbench_panel_demos(client: Any) -> dict[str, Any]:
    """Idempotently populate Panels 3, 5, and 6 (Simulators, Etapa 13 Interventions, Etapa 14 Gates)."""
    from medusa.interventions.catalog import SAFETY_RISK_BY_CODE

    created: list[str] = []
    existing: list[str] = []

    def _exists(url: str) -> bool:
        resp = client.get(url)
        return resp.status_code == 200

    # --- Panel 3: Cellular & Physiology 4-Layer RK4 Simulators ---
    cell_id = "CELL-DEV-AUTOPHAGY-01"
    if _exists(f"/biology/cellular/runs/{cell_id}"):
        existing.append(cell_id)
    else:
        res_cell = client.post(
            "/biology/cellular/autophagy/run",
            json={
                "run_id": cell_id,
                "data_scope": "synthetic_only",
                "dataset_id": "DATASET-SYN-001",
                "domain_ids": ["DOM-002", "DOM-009"],
                "context": {
                    "species": "Homo sapiens",
                    "tissue": "synthetic_in_silico_muscle",
                    "cell_type": "synthetic_cell_population",
                    "model_system": "rk4_in_silico",
                    "condition": "exploratory_autophagy_flux_baseline",
                },
                "duration": 12.0,
                "dt": 0.05,
                "max_output_points": 121,
                "intended_use": "research_exploration",
            },
        )
        if res_cell.status_code != 201:
            raise RuntimeError(f"Cellular demo seed failed: {res_cell.status_code} {res_cell.text}")
        created.append(cell_id)

    phys_id = "PHYS-DEV-LIVER-MUSCLE-01"
    if _exists(f"/biology/physiology/runs/{phys_id}"):
        existing.append(phys_id)
    else:
        res_phys = client.post(
            "/biology/physiology/interorgan/liver_muscle_endocrine/run",
            json={
                "run_id": phys_id,
                "data_scope": "synthetic_only",
                "dataset_id": "DATASET-SYN-001",
                "domain_ids": ["DOM-005", "DOM-009", "DOM-013"],
                "context": {
                    "species": "Homo sapiens",
                    "tissue": "interorgan_liver_muscle_endocrine_proxy",
                    "cell_type": "multicellular_tissue",
                    "model_system": "rk4_in_silico",
                    "condition": "exploratory_interorgan_axis_coupling",
                },
                "duration": 12.0,
                "dt": 0.05,
                "max_output_points": 121,
                "intended_use": "research_exploration",
            },
        )
        if res_phys.status_code != 201:
            raise RuntimeError(f"Physiology demo seed failed: {res_phys.status_code} {res_phys.text}")
        created.append(phys_id)

    # --- Panel 5: Etapa 13 Intervention Hypotheses (ready-for-validation & safety-blocked contrast) ---
    syn_ctx = {
        "species": "Homo sapiens",
        "tissue": "synthetic_in_silico_skeletal_muscle",
        "cell_type": "myofiber_proxy",
        "model_system": "in_silico_hypothesis",
        "condition": "exploratory_counterfactual",
    }
    full_risks = [
        {
            "risk_code": code,
            "severity": "low" if code in {"transient_benefit", "lack_of_durability"} else "moderate",
            "mitigation_or_monitoring": f"Pre-specified longitudinal safety assay panel for {code}.",
            "evidence_basis": "preclinical_monitoring_design",
        }
        for code in sorted(SAFETY_RISK_BY_CODE)
    ]

    intv_ok_id = "INTV-DEV-AUTOPHAGY-01"
    if _exists(f"/biology/interventions/runs/{intv_ok_id}"):
        existing.append(intv_ok_id)
    else:
        res_intv_ok = client.post(
            "/biology/interventions/hypotheses/run",
            json={
                "run_id": intv_ok_id,
                "hypothesis_code": "H13-DEV-AUTOPHAGY-01",
                "title": "Exploratory pulsed autophagy/lysosomal modulation screening hypothesis",
                "scientific_question": "What off-target systemic tradeoffs and negative evidence constraints bind an autophagy flux modulation hypothesis?",
                "estimand_or_target_outcome": "Autophagy flux reserve proxy alongside liver-muscle endocrine compensatory load",
                "modality_code": "metabolic_nutrient_modulation",
                "intended_use": "research_exploration",
                "dataset_id": "DATASET-SYN-001",
                "context": syn_ctx,
                "target_mechanism_codes": ["AGE-04", "AGE-06"],
                "target_organ_ids": ["ORG-MUSCLE"],
                "target_domain_ids": ["DOM-009", "DOM-005"],
                "off_target_organ_ids": ["ORG-LIVER", "ORG-IMMUNE"],
                "off_target_domain_ids": ["DOM-012"],
                "selectivity_hypothesis": {
                    "expected_selectivity_rationale": "Intermittent metabolic nutrient window designed to constrain hepatic/immune spillover.",
                    "selectivity_index_assumption": 3.5,
                    "pleiotropy_concerns": ["mtorc1_translation_dampening", "immune_proliferation_suppression"],
                    "compensatory_feedback_routes": ["endocrine_cortisol_gluconeogenic_compensation"],
                    "cell_identity_safeguard_assessed": True,
                    "durability_follow_up_planned": True,
                },
                "safety_risk_assessments": full_risks,
                "negative_and_contradictory_evidence": [
                    {
                        "source_id": "NEG-DEV-LIT-01",
                        "summary": "Continuous nutrient restriction impaired immune recovery and muscle protein anabolism in aged cohorts.",
                        "context_match": "analogous_species_or_tissue",
                        "resolution_status": "partially_explained",
                    }
                ],
                "evidence_records": [
                    {
                        "source_id": "SYN-DEV-PERT-01",
                        "evidence_kind": "perturbation",
                        "context": syn_ctx,
                        "assay_or_design": "Synthetic counterfactual sensitivity screen",
                        "result_summary": "Directional reserve proxy increase within uncalibrated bounds.",
                        "limitations": "In-silico hypothesis fixture only; requires orthogonal protein/flux validation.",
                        "independent": False,
                    }
                ],
                "physiology_or_cellular_model_code": "autophagy_flux",
                "counterfactual_parameter_multipliers": {"k_init": 1.25},
                "counterfactual_input_multipliers": {"mtorc1_activity": 0.75},
                "duration": 8.0,
                "dt": 0.05,
                "claims": ["Exploratory uncalibrated hypothesis pending external orthogonal replication."],
            },
        )
        if res_intv_ok.status_code != 201:
            raise RuntimeError(f"Intervention demo 1 failed: {res_intv_ok.status_code} {res_intv_ok.text}")
        created.append(intv_ok_id)

    intv_blk_id = "INTV-DEV-BLOCKED-02"
    if _exists(f"/biology/interventions/runs/{intv_blk_id}"):
        existing.append(intv_blk_id)
    else:
        res_intv_blk = client.post(
            "/biology/interventions/hypotheses/run",
            json={
                "run_id": intv_blk_id,
                "hypothesis_code": "H13-DEV-BLOCKED-02",
                "title": "[BLOCKED DEMO] Unbounded clinical rejuvenation prescription claim",
                "scientific_question": "Demonstrates automated epistemic guard rejection for forbidden clinical/rejuvenation claims and incomplete safety matrices.",
                "estimand_or_target_outcome": "Expected blocker rejection demonstration",
                "modality_code": "epigenetic_or_lineage_stability_modulation",
                "intended_use": "therapeutic_recommendation",
                "dataset_id": "DATASET-SYN-001",
                "context": syn_ctx,
                "target_mechanism_codes": ["AGE-03"],
                "target_organ_ids": ["ORG-HEART"],
                "target_domain_ids": ["DOM-002"],
                "off_target_organ_ids": ["ORG-LIVER"],
                "selectivity_hypothesis": {
                    "expected_selectivity_rationale": "Incomplete selectivity premise intentionally flagged by MEDUSA safety guard.",
                    "selectivity_index_assumption": 1.1,
                    "pleiotropy_concerns": ["loss_of_somatic_identity_risk"],
                    "cell_identity_safeguard_assessed": False,
                    "durability_follow_up_planned": False,
                },
                "safety_risk_assessments": [
                    {
                        "risk_code": "transient_benefit",
                        "severity": "high",
                        "mitigation_or_monitoring": "Missing mandatory genomic/oncogenic/identity risk panels.",
                    }
                ],
                "negative_and_contradictory_evidence": [
                    {
                        "source_id": "NEG-DEV-REJUV-02",
                        "summary": "Continuous dedifferentiation produced dysplasia without functional validation.",
                        "context_match": "cross_context",
                        "resolution_status": "replicated_null_or_adverse",
                    }
                ],
                "claims": ["Claims organismal rejuvenation and therapeutic clinical readiness without validation."],
            },
        )
        if res_intv_blk.status_code != 201:
            raise RuntimeError(f"Intervention blocked demo failed: {res_intv_blk.status_code} {res_intv_blk.text}")
        created.append(intv_blk_id)

    # --- Panel 6: Validation Lab Protocol + Run + Etapa 14 Layers 3-4 / Gates G0-G5 ---
    proto_id = "VAL-PROTO-SYN-DEV-01"
    protocols_resp = client.get("/validation-protocols", params={"limit": 500})
    if protocols_resp.status_code != 200:
        raise RuntimeError(f"Failed to list validation protocols: {protocols_resp.status_code} {protocols_resp.text}")
    existing_proto_ids = {p["protocol_id"] for p in protocols_resp.json().get("items", [])}
    if proto_id in existing_proto_ids:
        existing.append(proto_id)
    else:
        val_model_id = "MODEL-VALIDATION-DEV-01"
        res_mv = client.post(
            "/model-versions",
            json={
                "model_version_id": val_model_id,
                "model_name": "Synthetic workbench validation baseline",
                "version": "0.1.0",
                "purpose": "Evaluate grouped anti-leakage holdout validation protocols on synthetic data only",
                "validation_status": "experimental",
                "code_digest": hashlib.sha256(b"medusa-validation-dev-baseline").hexdigest(),
                "training_dataset_id": "DATASET-SYN-001",
            },
        )
        if res_mv.status_code not in (201, 409):
            raise RuntimeError(f"Validation model version seed failed: {res_mv.status_code} {res_mv.text}")
        res_proto = client.post(
            "/validation-protocols",
            json={
                "protocol_id": proto_id,
                "title": "Internal anti-leakage grouped holdout protocol (synthetic dev workbench)",
                "objective": "Verify participant-level partition isolation and leakage checks prior to Layer 4 adjudication.",
                "model_version_id": val_model_id,
                "evaluation_dataset_id": "DATASET-SYN-001",
                "task_type": "regression",
                "validation_type": "internal",
                "split_strategy": "grouped_holdout",
                "evaluation_partition": "test",
                "outcome_name": "synthetic_flux_reserve_proxy",
                "min_sample_size": 6,
                "min_cluster_count": 3,
                "min_subgroup_size": 2,
                "bootstrap_replicates": 50,
                "random_seed": 42,
                "forbidden_predictors": ["post_outcome_marker"],
                "preprocessing_requirements": ["training_scaler"],
            },
        )
        if res_proto.status_code != 201:
            raise RuntimeError(f"Validation protocol seed failed: {res_proto.status_code} {res_proto.text}")
        created.append(proto_id)

    vrun_id = "VAL-RUN-SYN-DEV-01"
    if _exists(f"/validation-runs/{vrun_id}"):
        existing.append(vrun_id)
    else:
        res_vrun = client.post(
            f"/validation-protocols/{proto_id}/evaluate",
            json={
                "validation_run_id": vrun_id,
                "y_true": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
                "y_pred": [1.05, 1.96, 3.04, 3.97, 5.08, 5.93],
                "sample_ids": [f"DEV-S-{i}" for i in range(6)],
                "group_ids": [f"DEV-PART-{i}" for i in range(6)],
                "feature_names": ["baseline_autophagy_init", "lysosomal_capacity_prior"],
                "preprocessing_fit_partition": "training",
                "preprocessing_digest": "d" * 64,
                "partition_manifest": {
                    "training": ["DEV-TR-1", "DEV-TR-2"],
                    "validation": ["DEV-VA-1"],
                    "test": [f"DEV-PART-{i}" for i in range(6)],
                },
                "execution_environment": {"python": "3.14", "mode": "dev_workbench_synthetic_seed"},
            },
        )
        if res_vrun.status_code != 201:
            raise RuntimeError(f"Validation run seed failed: {res_vrun.status_code} {res_vrun.text}")
        created.append(vrun_id)

    val_gse_id = "VAL4-DEV-GSE134986-MRNA-01"
    if _exists(f"/biology/interventions/runs/{val_gse_id}"):
        existing.append(val_gse_id)
    else:
        gse_ctx = {
            "species": "Homo sapiens",
            "tissue": "HEK293T cell line",
            "cell_type": "HEK293T",
            "model_system": "immortalized_cell_line_oligomycin_rnaseq",
            "condition": "OMA1_DELE1_HRI_perturbation_panel",
        }
        res_val_gse = client.post(
            "/biology/validation-layers/evaluate",
            json={
                "run_id": val_gse_id,
                "subject_label": "GSE134986 HEK293T mRNA-only epistemic boundary (G4 blocked)",
                "objective": "Audit GSE134986 transcriptomics attenuation contrasts under Layers 3-4 rules: mRNA-only evidence passes G0-G3 without certifying protein/functional G4.",
                "intended_use": "research_exploration",
                "model_version_id": "MEDUSA-BIO-MQC-MTUPR-ISR-1.0.0",
                "dataset_id": "GSE134986",
                "transcriptomics_analysis_ids": ["TX-GSE134986-RI5-MULTI-HISTORICAL_STRICT"],
                "layer1_2_internal_verified": True,
                "layer3_internal_checks": {
                    "split_unit": "participant",
                    "repeated_measures_present": True,
                    "preprocessing_fitted_on_training_only": True,
                    "external_dataset_distinct_from_training": True,
                    "calibration_assessed": True,
                    "residual_and_failure_modes_documented": True,
                    "out_of_distribution_bounds_declared": True,
                    "synthetic_only_source": False,
                    "notes": "GSE134986 public RNA-seq dataset; strictly HEK293T in-vitro mRNA context.",
                },
                "layer4_external_biological": {
                    "target_context": gse_ctx,
                    "protein_or_functional_assays": [
                        {
                            "assay_id": "GSE134986-RNASEQ-ATTENUATION",
                            "readout_type": "mrna_only_proxy",
                            "context": gse_ctx,
                            "expected_direction": "decrease",
                            "observed_direction": "decrease",
                            "sample_size": 24,
                            "independent_cohort_or_lab": False,
                            "dataset_or_accession": "GSE134986",
                            "limitations": "Bulk RNA-seq mRNA abundance in HEK293T without paired cleavage/OCR protein assays.",
                        }
                    ],
                    "independent_external_cohorts_count": 0,
                    "independent_labs_count": 0,
                    "cross_species_or_platform_compatibility_assessed": True,
                    "subgroup_fairness_or_heterogeneity_assessed": False,
                },
                "g5_utility_safety": {
                    "benefit_risk_dossier_present": False,
                    "clinical_certification_authorized": False,
                },
                "evidence_records": [
                    {
                        "source_id": "NCBI-GEO:GSE134986",
                        "evidence_kind": "genetic_perturbation",
                        "context": gse_ctx,
                        "assay_or_design": "OMA1/DELE1/HRI knockdown vs control under oligomycin RNA-seq",
                        "result_summary": "ISR/mtUPR transcriptional attenuation under knockdown perturbations.",
                        "limitations": "Cell-line mRNA only; protein cleavage and human organ extrapolation blocked.",
                        "independent": False,
                    }
                ],
                "claims": ["GSE134986 supports cell-line mRNA directional attenuation only; G4 stays blocked pending orthogonal protein/functional data."],
            },
        )
        if res_val_gse.status_code != 201:
            raise RuntimeError(f"Validation GSE134986 boundary failed: {res_val_gse.status_code} {res_val_gse.text}")
        created.append(val_gse_id)

    val_syn_id = "VAL4-DEV-SYNTH-ANTILEAK-02"
    if _exists(f"/biology/interventions/runs/{val_syn_id}"):
        existing.append(val_syn_id)
    else:
        res_val_syn = client.post(
            "/biology/validation-layers/evaluate",
            json={
                "run_id": val_syn_id,
                "subject_label": "Synthetic anti-leakage benchmark (G0-G3 passed, G4 synthetic block)",
                "objective": "Verify Layer 3 participant-grouped anti-leakage (G3 passed) alongside hard Layer 4 boundary refusing synthetic datasets.",
                "intended_use": "research_exploration",
                "model_version_id": "MODEL-VALIDATION-DEV-01",
                "dataset_id": "DATASET-SYN-001",
                "intervention_run_id": intv_ok_id,
                "baseline_simulation_run_id": cell_id,
                "validation_run_id": vrun_id,
                "layer1_2_internal_verified": True,
                "layer3_internal_checks": {
                    "split_unit": "participant",
                    "repeated_measures_present": True,
                    "preprocessing_fitted_on_training_only": True,
                    "external_dataset_distinct_from_training": False,
                    "calibration_assessed": True,
                    "residual_and_failure_modes_documented": True,
                    "out_of_distribution_bounds_declared": True,
                    "synthetic_only_source": True,
                    "notes": "Linked to VAL-RUN-SYN-DEV-01 under MODEL-VALIDATION-DEV-01 on DATASET-SYN-001; G4 remains blocked for synthetic data.",
                },
                "layer4_external_biological": {
                    "target_context": syn_ctx,
                    "protein_or_functional_assays": [
                        {
                            "assay_id": "SYNTH-ORTHO-CONTRACT-01",
                            "readout_type": "simulated_proxy_only",
                            "context": syn_ctx,
                            "expected_direction": "increase",
                            "observed_direction": "increase",
                            "effect_size_reported": 0.45,
                            "sample_size": 24,
                            "independent_cohort_or_lab": False,
                            "dataset_or_accession": "DATASET-SYN-001",
                            "limitations": "Synthetic proxy readout only; real external wet-lab replication required for G4.",
                        }
                    ],
                    "independent_external_cohorts_count": 0,
                    "independent_labs_count": 0,
                    "cross_species_or_platform_compatibility_assessed": True,
                    "subgroup_fairness_or_heterogeneity_assessed": False,
                },
                "g5_utility_safety": {
                    "benefit_risk_dossier_present": False,
                    "clinical_certification_authorized": False,
                },
                "evidence_records": [
                    {
                        "source_id": "DATASET-SYN-001",
                        "evidence_kind": "perturbation",
                        "context": syn_ctx,
                        "assay_or_design": "Grouped synthetic anti-leakage benchmark coupled to autophagy_flux",
                        "result_summary": "Internal anti-leakage criteria passed; external biological G4 blocked pending real orthogonal assays.",
                        "limitations": "Strictly synthetic benchmark fixture; never valid for G4 or clinical use.",
                        "independent": False,
                    }
                ],
                "claims": ["Demonstrates G3 anti-leakage pass paired with mandatory G4 synthetic block and permanent G5 lock."],
            },
        )
        if res_val_syn.status_code != 201:
            raise RuntimeError(f"Validation synthetic anti-leakage demo failed: {res_val_syn.status_code} {res_val_syn.text}")
        created.append(val_syn_id)

    return {"created": created, "existing": existing}


def _list_ids(client: Any, url: str, id_field: str) -> set[str]:
    resp = client.get(url, params={"limit": 500})
    if resp.status_code != 200:
        raise RuntimeError(f"Failed to list {url}: {resp.status_code} {resp.text}")
    body = resp.json()
    rows = body if isinstance(body, list) else body.get("items", [])
    return {row[id_field] for row in rows if isinstance(row, dict) and id_field in row}


def _ensure_marco2_evidence_and_synthesis(
    client: Any,
    *,
    with_curator: Any,
) -> dict[str, Any]:
    """Idempotently populate Marco 2 registry, biological network, and REML benchmarks."""
    created: list[str] = []
    existing: list[str] = []

    study_id = "STUDY-SYN-MQC-01"
    if study_id in _list_ids(client, "/studies", "study_id"):
        existing.append(study_id)
    else:
        resp = client.post(
            "/studies",
            json={
                "study_id": study_id,
                "title": "MEDUSA MQC/ISR Multi-Layer Epistemic & GSE134986 Benchmark Study",
                "objective": "Anchor exploratory HEK293T GSE134986 attenuation audits and synthetic REML synthesis checks under strict non-clinical governance.",
                "study_type": "in_silico",
                "study_status": "active",
                "species": "Homo sapiens",
                "population_description": "In-silico fixtures plus public HEK293T cell line perturbation RNA-seq",
                "protocol_version": "1.0.0-RI15",
                "ethics_status": "not_applicable",
                "inclusion_criteria": ["GSE134986 verified public contrasts", "Synthetic V4.27/V4.28 REML fixture"],
                "exclusion_criteria": ["Clinical patient biomarkers", "Unvalidated human organ age inference"],
                "dataset_id": "DATASET-SYN-001",
            },
        )
        if resp.status_code != 201:
            raise RuntimeError(f"Study seed failed: {resp.status_code} {resp.text}")
        created.append(study_id)

    existing_sources = _list_ids(client, "/evidence-sources", "source_id")
    source_specs = [
        {
            "source_id": "SRC-GUO-2020-GSE134986",
            "source_type": "article",
            "title": "Mitochondrial stress is relayed to the cytosol by an OMA1-DELE1-HRI pathway",
            "authors": "Guo X, Aviles G, Liu Y, Tian R, Unger BA, Lin YT, Wiita AP, Xu K, Correia MA, Kampmann M",
            "publication_year": 2020,
            "publication": "Nature",
            "doi": "10.1038/s41586-020-2078-2",
            "pmid": "32132706",
            "url": "https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE134986",
        },
        {
            "source_id": "SRC-SYN-V427-REML",
            "source_type": "report",
            "title": "MEDUSA Synthetic REML Compound-Symmetry & Profile-Likelihood Fixture (V4.27/V4.28)",
            "publication_year": 2026,
            "url": "https://medusa.local/synthetic/v427-v428-reml-fixture",
        },
    ]
    with with_curator():
        for spec in source_specs:
            sid = spec["source_id"]
            if sid in existing_sources:
                existing.append(sid)
                continue
            resp = client.post("/evidence-sources", json=spec)
            if resp.status_code != 201:
                raise RuntimeError(f"Evidence source {sid} seed failed: {resp.status_code} {resp.text}")
            created.append(sid)

    existing_claims = _list_ids(client, "/evidence-claims", "claim_id")
    claim_specs = [
        {
            "claim_id": "CLAIM-GSE134986-ATTEN",
            "statement": "Knockdown of OMA1, DELE1, or HRI attenuates oligomycin-induced ATF4/ISR transcription in HEK293T cells within GSE134986 without establishing human physiological transferability.",
            "claim_type": "association",
            "evidence_level": "E2",
            "claim_status": "curated",
            "source_id": "SRC-GUO-2020-GSE134986",
            "study_id": study_id,
            "mechanism_code": "AGE-06",
            "domain_id": "DOM-002",
            "species": "Homo sapiens",
            "tissue_or_context": "HEK293T immortalized cell line (in-vitro)",
            "study_design": "CRISPRi factorial RNA-seq perturbation",
            "outcome": "ISR / ATF4 transcript module attenuation",
            "limitations": [
                "Immortalized cell line mRNA abundance only",
                "Shared control correlation and basal knockdown remodeling noted in RI10-RI15",
            ],
            "reviewer_notes": "Verified against frozen GSE134986 multi-contrast RI5 bundle and DESeq2 concordance reports (RI6-RI15); HEK293T context boundary preserved.",
        },
        {
            "claim_id": "CLAIM-HEK293T-SCOPE-NEG",
            "statement": "GSE134986 bulk RNA-seq does not directly assay OMA1 protease kinetics, DELE1 cleavage species, or human organ aging phenotypes; clinical parameter calibration stays blocked.",
            "claim_type": "negative_result",
            "evidence_level": "E1",
            "claim_status": "curated",
            "source_id": "SRC-GUO-2020-GSE134986",
            "study_id": study_id,
            "mechanism_code": "AGE-06",
            "domain_id": "DOM-002",
            "species": "Homo sapiens",
            "tissue_or_context": "Cross-context epistemic guardrail",
            "study_design": "Epistemic scope audit",
            "outcome": "Calibration gate blocked (G4 unresolved)",
            "limitations": ["Orthogonal proteomic and bioenergetic readouts absent"],
            "reviewer_notes": "Negative boundary claim preventing cross-context extrapolation from HEK293T cell line mRNA to primary organs or clinical outcomes.",
        },
        {
            "claim_id": "CLAIM-SYN-REML-XCHK",
            "statement": "MEDUSA Harville REML and profile-likelihood CIs match R metafor 5.2-1 on the synthetic 24-study/72-effect fixture after exact -0.5*log|X'X| normalization.",
            "claim_type": "methodological",
            "evidence_level": "E1",
            "claim_status": "curated",
            "source_id": "SRC-SYN-V427-REML",
            "study_id": study_id,
            "mechanism_code": "AGE-04",
            "domain_id": "DOM-002",
            "species": "synthetic",
            "tissue_or_context": "Synthetic 24-cluster/72-effect benchmark",
            "study_design": "Computational numerical cross-check",
            "outcome": "Agreement within 2.8e-6 (REML) and 2.2e-9 (profile 95% CIs)",
            "limitations": ["Synthetic fixture only; production dependent pooling remains blocked"],
            "reviewer_notes": "Verified numerically against R metafor 5.2-1 using Patterson-Thompson vs Harville -0.5*log|X'X| normalization.",
        },
    ]
    with with_curator():
        for spec in claim_specs:
            cid = spec["claim_id"]
            if cid in existing_claims:
                existing.append(cid)
                continue
            resp = client.post("/evidence-claims", json=spec)
            if resp.status_code != 201:
                raise RuntimeError(f"Evidence claim {cid} seed failed: {resp.status_code} {resp.text}")
            created.append(cid)

    existing_nodes = _list_ids(client, "/biological-network/nodes", "node_id")
    node_specs = [
        {"node_id": "BIO-NODE-OMA1", "label": "OMA1 Metallopeptidase", "node_type": "protein", "organism_code": "human", "domain_codes": ["DOM-002"], "description": "Stress-activated inner-membrane protease sensing delta-psi/proteotoxicity.", "synthetic": False},
        {"node_id": "BIO-NODE-DELE1", "label": "DELE1 (DAP3-binding)", "node_type": "protein", "organism_code": "human", "domain_codes": ["DOM-002"], "description": "OMA1 substrate relaying mitochondrial stress to cytosolic HRI.", "synthetic": False},
        {"node_id": "BIO-NODE-HRI", "label": "HRI (EIF2AK1 Kinase)", "node_type": "protein", "organism_code": "human", "domain_codes": ["DOM-002"], "description": "Cytosolic eIF2alpha kinase activated by DELE1 accumulation.", "synthetic": False},
        {"node_id": "BIO-NODE-ATF4", "label": "ATF4 Effector Module", "node_type": "gene", "organism_code": "human", "domain_codes": ["DOM-002"], "description": "Translational and transcriptional ISR hub marker in GSE134986.", "synthetic": False},
        {"node_id": "BIO-NODE-ISR", "label": "ISR / mtUPR Program", "node_type": "process", "organism_code": "human", "domain_codes": ["DOM-002"], "description": "Candidate stress-response transcriptional program (exploratory only).", "synthetic": True},
    ]
    for spec in node_specs:
        nid = spec["node_id"]
        if nid in existing_nodes:
            existing.append(nid)
            continue
        resp = client.post("/biological-network/nodes", json=spec)
        if resp.status_code != 201:
            raise RuntimeError(f"Network node {nid} seed failed: {resp.status_code} {resp.text}")
        created.append(nid)

    existing_edges = _list_ids(client, "/biological-network/edges", "edge_id")
    edge_specs = [
        {
            "edge_id": "BIO-EDGE-OMA1-DELE1",
            "source_node_id": "BIO-NODE-OMA1",
            "target_node_id": "BIO-NODE-DELE1",
            "relation_type": "catalysis",
            "directed": True,
            "effect_polarity": "positive",
            "evidence_class": "literature",
            "causal_status": "observed_interaction",
            "confidence": 0.92,
            "source_type": "doi",
            "source_reference": "10.1038/s41586-020-2078-2",
            "evidence_note": "Candidate cleavage relay observed in Guo et al. 2020 (HEK293T).",
            "context": {"model_system": "HEK293T", "boundary": "candidate_route_only_not_causal_chain"},
        },
        {
            "edge_id": "BIO-EDGE-DELE1-HRI",
            "source_node_id": "BIO-NODE-DELE1",
            "target_node_id": "BIO-NODE-HRI",
            "relation_type": "physical_interaction",
            "directed": True,
            "effect_polarity": "positive",
            "evidence_class": "literature",
            "causal_status": "observed_interaction",
            "confidence": 0.90,
            "source_type": "doi",
            "source_reference": "10.1038/s41586-020-2078-2",
            "evidence_note": "DELE1-HRI cytosolic interaction reported under oligomycin stress.",
            "context": {"model_system": "HEK293T", "boundary": "candidate_route_only_not_causal_chain"},
        },
        {
            "edge_id": "BIO-EDGE-HRI-ATF4",
            "source_node_id": "BIO-NODE-HRI",
            "target_node_id": "BIO-NODE-ATF4",
            "relation_type": "regulation",
            "directed": True,
            "effect_polarity": "positive",
            "evidence_class": "literature",
            "causal_status": "causal_hypothesis",
            "confidence": 0.85,
            "source_type": "pmid",
            "source_reference": "32132706",
            "evidence_note": "eIF2alpha phosphorylation upregulates ATF4 translation in ISR hypothesis.",
            "context": {"boundary": "candidate_route_only_not_causal_chain"},
        },
        {
            "edge_id": "BIO-EDGE-ATF4-ISR",
            "source_node_id": "BIO-NODE-ATF4",
            "target_node_id": "BIO-NODE-ISR",
            "relation_type": "process_membership",
            "directed": True,
            "effect_polarity": "positive",
            "evidence_class": "hypothesis",
            "causal_status": "causal_hypothesis",
            "confidence": 0.80,
            "source_type": "internal_reference",
            "source_reference": "MEDUSA:RI6-RI15:candidate_route_only_not_causal_chain",
            "evidence_note": "Exploratory transcription-to-pathway assignment only; not a verified organismal causal chain.",
            "context": {"boundary": "candidate_route_only_not_causal_chain"},
        },
    ]
    for spec in edge_specs:
        eid = spec["edge_id"]
        if eid in existing_edges:
            existing.append(eid)
            continue
        resp = client.post("/biological-network/edges", json=spec)
        if resp.status_code != 201:
            raise RuntimeError(f"Network edge {eid} seed failed: {resp.status_code} {resp.text}")
        created.append(eid)

    benchmark_specs = [
        (
            "VARCOMP-DEV-SYN-01",
            "/biological-network/evidence-synthesis/variance-component-benchmarks",
            {
                "benchmark_id": "VARCOMP-DEV-SYN-01",
                "configuration": {
                    "number_of_studies": 10,
                    "replications": 100,
                    "effects_per_study": 2,
                    "cluster_size_design": "balanced",
                    "true_tau_squared": 0.15,
                    "true_sampling_error_correlation": 0.35,
                    "within_study_se_design": "balanced",
                    "within_study_se": 0.45,
                    "seed": 20261107,
                },
            },
        ),
        (
            "PROFILE-DEV-SYN-01",
            "/biological-network/evidence-synthesis/profile-likelihood-benchmarks",
            {
                "benchmark_id": "PROFILE-DEV-SYN-01",
                "configuration": {
                    "profile_grid_points": 21,
                    "joint_grid_points": 9,
                },
            },
        ),
    ]
    with with_curator():
        for bid, endpoint, payload in benchmark_specs:
            if client.get(f"{endpoint}/{bid}").status_code == 200:
                existing.append(bid)
                continue
            resp = client.post(endpoint, json=payload)
            if resp.status_code != 201:
                raise RuntimeError(f"Synthesis benchmark {bid} seed failed: {resp.status_code} {resp.text}")
            created.append(bid)

    return {"created": created, "existing": existing}


def populate_dev_workbench(
    *,
    db_url: str,
    bundle_zip: Path | None = None,
    tx_storage_dir: Path | None = None,
    bio_storage_dir: Path | None = None,
    include_synthetic_multiomics: bool = True,
    include_workbench_demos: bool = True,
    include_marco2_demos: bool = True,
    fdr_threshold: float = 0.05,
) -> dict[str, Any]:
    """Idempotently populate target DB and artifact storage with GSE134986 + optional synthetic multi-omics."""
    bundle_path = (bundle_zip or (REPO_ROOT / FROZEN_RI5_BUNDLE_REL)).resolve()
    tx_root = (tx_storage_dir or (REPO_ROOT / "var" / "transcriptomics")).resolve()
    bio_root = (bio_storage_dir or (REPO_ROOT / "var" / "bioinformatics")).resolve()
    tx_root.mkdir(parents=True, exist_ok=True)
    bio_root.mkdir(parents=True, exist_ok=True)

    prev_env = {
        k: os.environ.get(k)
        for k in (
            "DATABASE_URL",
            "MEDUSA_ALLOW_NON_SYNTHETIC_DATA",
            "MEDUSA_TRANSCRIPTOMICS_STORAGE",
            "MEDUSA_BIOINFORMATICS_STORAGE",
        )
    }
    os.environ["DATABASE_URL"] = db_url
    os.environ["MEDUSA_ALLOW_NON_SYNTHETIC_DATA"] = "true"
    os.environ["MEDUSA_TRANSCRIPTOMICS_STORAGE"] = str(tx_root)
    os.environ["MEDUSA_BIOINFORMATICS_STORAGE"] = str(bio_root)

    from fastapi.testclient import TestClient
    from sqlalchemy.orm import sessionmaker
    from contextlib import contextmanager
    import bootstrap_local
    from medusa.api.main import app
    import medusa.bioinformatics.engine as bioinformatics_engine
    from medusa.database import build_engine, get_session
    import medusa.domain.services as domain_services
    from medusa.security import Actor, get_current_actor
    import medusa.transcriptomics.api as transcriptomics_api

    local_engine = build_engine(db_url)
    LocalSession = sessionmaker(bind=local_engine, autoflush=False, expire_on_commit=False)

    seed_state = bootstrap_local.ensure_synthetic_demo_catalog(session_factory=LocalSession)

    def override_get_session():
        session = LocalSession()
        try:
            yield session
        finally:
            session.close()

    prev_overrides = dict(app.dependency_overrides)
    prev_domain_settings = domain_services.settings
    prev_tx_settings = transcriptomics_api.settings
    prev_bio_settings = bioinformatics_engine.settings

    app.dependency_overrides[get_session] = override_get_session
    default_actor = lambda: Actor("gse134986-workbench-seeder", "researcher")
    app.dependency_overrides[get_current_actor] = default_actor
    domain_services.settings = replace(prev_domain_settings, allow_non_synthetic_data=True)
    transcriptomics_api.settings = replace(prev_tx_settings, allow_non_synthetic_data=True)
    bioinformatics_engine.settings = replace(prev_bio_settings, allow_non_synthetic_data=True)

    @contextmanager
    def _with_curator():
        prev_actor = app.dependency_overrides.get(get_current_actor, default_actor)
        app.dependency_overrides[get_current_actor] = lambda: Actor("workbench-curator-seeder", "curator")
        try:
            yield
        finally:
            app.dependency_overrides[get_current_actor] = prev_actor

    try:
        with TestClient(app) as client:
            gse_summary = _ensure_gse134986_transcriptomics(
                client,
                bundle_path=bundle_path,
                fdr_threshold=fdr_threshold,
            )
            multiomics_summary = (
                _ensure_synthetic_multiomics_demos(client)
                if include_synthetic_multiomics
                else {"created": [], "existing": []}
            )
            workbench_summary = (
                _ensure_workbench_panel_demos(client)
                if include_workbench_demos
                else {"created": [], "existing": []}
            )
            marco2_summary = (
                _ensure_marco2_evidence_and_synthesis(client, with_curator=_with_curator)
                if include_marco2_demos
                else {"created": [], "existing": []}
            )
        return {
            "database_url": db_url,
            "synthetic_seed": seed_state,
            "gse134986": gse_summary,
            "multiomics_synthetic_demos": multiomics_summary,
            "workbench_demos": workbench_summary,
            "marco2_demos": marco2_summary,
        }
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(prev_overrides)
        domain_services.settings = prev_domain_settings
        transcriptomics_api.settings = prev_tx_settings
        bioinformatics_engine.settings = prev_bio_settings
        local_engine.dispose()
        for key, old_val in prev_env.items():
            if old_val is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old_val


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Idempotently populate a migrated MEDUSA database with empirical GSE134986 RNA-seq analyses/audits and synthetic multi-omics demos."
    )
    parser.add_argument(
        "--db-url",
        default=os.getenv("DATABASE_URL", "sqlite:///./medusa_dev.db"),
        help="Target SQLAlchemy DATABASE_URL (default: sqlite:///./medusa_dev.db)",
    )
    parser.add_argument("--bundle-zip", type=Path, default=None)
    parser.add_argument("--tx-storage", type=Path, default=None)
    parser.add_argument("--bio-storage", type=Path, default=None)
    parser.add_argument("--fdr", type=float, default=0.05)
    parser.add_argument("--skip-synthetic-multiomics", action="store_true")
    parser.add_argument("--skip-workbench-demos", action="store_true")
    parser.add_argument("--skip-marco2-demos", action="store_true")
    args = parser.parse_args(argv)

    summary = populate_dev_workbench(
        db_url=args.db_url,
        bundle_zip=args.bundle_zip,
        tx_storage_dir=args.tx_storage,
        bio_storage_dir=args.bio_storage,
        include_synthetic_multiomics=not args.skip_synthetic_multiomics,
        include_workbench_demos=not args.skip_workbench_demos,
        include_marco2_demos=not args.skip_marco2_demos,
        fdr_threshold=args.fdr,
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
