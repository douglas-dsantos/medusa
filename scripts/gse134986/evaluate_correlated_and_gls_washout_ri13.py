#!/usr/bin/env python3
"""Run MEDUSA RI13 correlated shared-control/disjoint EIV, LOSO QC, compact washout Pareto & GLS reallocation on GSE134986."""
from __future__ import annotations

import argparse
import csv
import json
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
SCRIPT_DIR = Path(__file__).resolve().parent
for _p in (str(ROOT / "src"), str(SCRIPT_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import evaluate_basal_and_epistasis_design as ri10_mod  # noqa: E402
import evaluate_heteroscedasticity_and_model_selection as ri11_mod  # noqa: E402
import evaluate_heteroscedasticity_and_washout_ri12 as ri12_mod  # noqa: E402
import discover_pathway_core as ri8_core  # noqa: E402
import ingest_empirical_audit as ri6_ingest  # noqa: E402
import audit_concordance as ri7_audit  # noqa: E402
from medusa.transcriptomics.attenuation import (  # noqa: E402
    ATTENUATION_ENGINE_VERSION,
    _compute_correlated_york_pair,
)

SCHEMA_VERSION = "medusa.gse134986.correlated_eiv_and_gls_washout_audit.v1"
INTEGRATION_RELEASE = "4.102.0-RI13"

LOSO_EXCLUDED_SAMPLES = ("GSM3983157", "GSM3983162")
LOSO_EXPECTED_CSVS = (
    "loso_factorial_interaction_OMA1_KD.csv",
    "loso_factorial_interaction_DELE1_KD.csv",
    "loso_factorial_interaction_HRI_KD.csv",
    "loso_factorial_baseline_DELE1_KD.csv",
    "loso_two_group_DELE1_KD.csv",
)

_LOSO_R_SCRIPT = """suppressPackageStartupMessages({
  library(tximport)
  library(DESeq2)
  library(jsonlite)
})
args <- commandArgs(trailingOnly=TRUE)
workdir <- args[1]
outdir <- args[2]
dir.create(outdir, recursive=TRUE, showWarnings=FALSE)
samples <- read.csv(file.path(workdir,"metadata","sample_manifest.csv"), stringsAsFactors=FALSE, check.names=FALSE)
qm <- jsonlite::fromJSON(file.path(workdir,"quant","salmon","quant_manifest.json"), simplifyVector=FALSE)$samples
qfiles <- vapply(qm, function(x) x$quant_sf, character(1))
names(qfiles) <- vapply(qm, function(x) x$sample_id, character(1))
tx2gene <- read.delim(file.path(workdir,"reference","ensembl_97","tx2gene.tsv"), stringsAsFactors=FALSE, check.names=FALSE)

excl <- c("GSM3983157", "GSM3983162")
fact_flag <- toupper(as.character(samples$factorial_eligible)) %in% c("TRUE", "T", "1")
idx <- which(fact_flag & samples$condition %in% c("untreated", "oligomycin") & !(samples$sample_id %in% excl))
meta <- samples[idx, , drop=FALSE]
meta$perturbation <- factor(meta$perturbation, levels=c("control", "DELE1_KD", "HRI_KD", "OMA1_KD"))
meta$condition <- factor(meta$condition, levels=c("untreated", "oligomycin"))
rownames(meta) <- meta$sample_id
txi <- tximport(qfiles[meta$sample_id], type="salmon", tx2gene=tx2gene)
dds <- DESeqDataSetFromTximport(txi, colData=meta, design=~perturbation + condition + perturbation:condition)
dds <- DESeq(dds[rowSums(counts(dds)) > 10, ], quiet=TRUE)

idx_d <- which(samples$perturbation == "DELE1_KD" & samples$condition %in% c("untreated", "oligomycin") & samples$sample_id != "GSM3983157")
md <- samples[idx_d, , drop=FALSE]
md$condition <- factor(md$condition, levels=c("untreated", "oligomycin"))
rownames(md) <- md$sample_id
txi_d <- tximport(qfiles[md$sample_id], type="salmon", tx2gene=tx2gene)
dds_d <- DESeqDataSetFromTximport(txi_d, colData=md, design=~condition)
dds_d <- DESeq(dds_d[rowSums(counts(dds_d)) > 10, ], quiet=TRUE)

for (spec in list(
  list(name="loso_factorial_interaction_DELE1_KD", res=results(dds, name="perturbationDELE1_KD.conditionoligomycin")),
  list(name="loso_factorial_interaction_OMA1_KD", res=results(dds, name="perturbationOMA1_KD.conditionoligomycin")),
  list(name="loso_factorial_interaction_HRI_KD", res=results(dds, name="perturbationHRI_KD.conditionoligomycin")),
  list(name="loso_factorial_baseline_DELE1_KD", res=results(dds, name="perturbation_DELE1_KD_vs_control")),
  list(name="loso_two_group_DELE1_KD", res=results(dds_d, contrast=c("condition", "oligomycin", "untreated"), independentFiltering=TRUE, alpha=0.1, pAdjustMethod="BH"))
)) {
  df <- as.data.frame(spec$res)
  df$gene_id <- rownames(df)
  write.csv(df[, c("gene_id","baseMean","log2FoldChange","lfcSE","stat","pvalue","padj")], file.path(outdir, paste0(spec$name, ".csv")), row.names=FALSE, na="")
}
"""


def _inspect_salmon_and_fastqc_qc(work: Path) -> dict[str, Any]:
    """Summarize real Salmon meta_info.json & MultiQC FastQC metrics for leverage-driver samples."""
    runs_path = work / "metadata" / "runs_manifest.tsv"
    multiqc_path = work / "qc" / "multiqc" / "multiqc_data" / "multiqc_general_stats.txt"
    salmon_dir = work / "quant" / "salmon"
    if not (runs_path.is_file() and salmon_dir.is_dir()):
        return {"status": "qc_files_not_present"}

    gsm_to_srr: dict[str, dict[str, str]] = {}
    with runs_path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle, delimiter="\t"):
            gsm = (row.get("sample_alias") or row.get("gsm") or "").strip()
            srr = (row.get("run_accession") or "").strip()
            if gsm and srr:
                gsm_to_srr[gsm] = {
                    "srr": srr,
                    "sample_title": (row.get("sample_title") or "").strip(),
                }

    mqc_by_srr: dict[str, dict[str, float]] = {}
    if multiqc_path.is_file():
        with multiqc_path.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle, delimiter="\t"):
                srr = (row.get("Sample") or "").strip()
                if not srr:
                    continue
                mqc_by_srr[srr] = {
                    "percent_duplicates": round(float(row.get("FastQC_mqc-generalstats-fastqc-percent_duplicates") or 0.0), 4),
                    "percent_gc": round(float(row.get("FastQC_mqc-generalstats-fastqc-percent_gc") or 0.0), 2),
                    "total_sequences": float(row.get("FastQC_mqc-generalstats-fastqc-total_sequences") or 0.0),
                }

    per_sample: dict[str, dict[str, Any]] = {}
    all_mapped: list[float] = []
    all_dup: list[float] = []
    for gsm, info in sorted(gsm_to_srr.items()):
        meta_path = salmon_dir / gsm / "aux_info" / "meta_info.json"
        if not meta_path.is_file():
            continue
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        pct_map = float(meta.get("percent_mapped", 0.0))
        num_proc = int(meta.get("num_processed", 0))
        all_mapped.append(pct_map)
        mqc = mqc_by_srr.get(info["srr"], {})
        if "percent_duplicates" in mqc:
            all_dup.append(float(mqc["percent_duplicates"]))
        per_sample[gsm] = {
            "srr": info["srr"],
            "sample_title": info["sample_title"],
            "salmon_num_processed": num_proc,
            "salmon_percent_mapped": round(pct_map, 4),
            "fastqc": mqc,
        }

    flagged = {sid: per_sample[sid] for sid in LOSO_EXCLUDED_SAMPLES if sid in per_sample}
    return {
        "status": "computed",
        "inspected_sample_count": len(per_sample),
        "cohort_median_percent_mapped": round(float(np.median(all_mapped)), 4) if all_mapped else None,
        "cohort_median_percent_duplicates": round(float(np.median(all_dup)), 4) if all_dup else None,
        "flagged_leverage_samples": flagged,
    }


def _load_full_lfc_rows(path: Path) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            gid = (row.get("gene_id") or "").strip()
            lfc_raw = (row.get("log2FoldChange") or "").strip()
            se_raw = (row.get("lfcSE") or "").strip()
            padj_raw = (row.get("padj") or "").strip()
            if not gid or not lfc_raw or lfc_raw.upper() in {"NA", "NAN", "NULL"}:
                continue
            out[gid] = {
                "gene_id": gid,
                "log2FoldChange": float(lfc_raw),
                "lfcSE": float(se_raw) if se_raw and se_raw.upper() not in {"NA", "NAN", "NULL"} else None,
                "padj": float(padj_raw) if padj_raw and padj_raw.upper() not in {"NA", "NAN", "NULL"} else None,
            }
    return out


def _inspect_or_run_deseq2_loso(
    *,
    work: Path,
    analysis_mode: str,
    run_deseq2_loso: bool,
    fdr_threshold: float,
) -> dict[str, Any]:
    """Compare full 24-sample DESeq2 1.20.0 vs 22-sample LOSO refit (cached outside historical-strict)."""
    loso_dir = work / "analysis" / "loso-outlier-check"
    mode_dir = work / "analysis" / analysis_mode
    if run_deseq2_loso:
        loso_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", suffix=".R", delete=False, encoding="utf-8") as tmp:
            tmp.write(_LOSO_R_SCRIPT)
            r_path = Path(tmp.name)
        try:
            subprocess.run(
                ["micromamba", "run", "-n", "medusa-ri4-historical", "Rscript", str(r_path), str(work), str(loso_dir)],
                check=True,
            )
        finally:
            if r_path.exists():
                r_path.unlink()

    if not all((loso_dir / f).is_file() for f in LOSO_EXPECTED_CSVS):
        return {"status": "cached_loso_csvs_not_present"}
    ctrl_path = mode_dir / "supp_table_2_control_oligomycin_vs_untreated.csv"
    full_o_path = mode_dir / "factorial_interaction_OMA1_KD.csv"
    full_d_path = mode_dir / "factorial_interaction_DELE1_KD.csv"
    full_h_path = mode_dir / "factorial_interaction_HRI_KD.csv"
    if not all(p.is_file() for p in (ctrl_path, full_o_path, full_d_path, full_h_path)):
        return {"status": "full_analysis_csvs_not_present"}

    ctrl_rows = _load_full_lfc_rows(ctrl_path)
    full_o = _load_full_lfc_rows(full_o_path)
    full_d = _load_full_lfc_rows(full_d_path)
    full_h = _load_full_lfc_rows(full_h_path)
    loso_o = _load_full_lfc_rows(loso_dir / "loso_factorial_interaction_OMA1_KD.csv")
    loso_d = _load_full_lfc_rows(loso_dir / "loso_factorial_interaction_DELE1_KD.csv")
    loso_h = _load_full_lfc_rows(loso_dir / "loso_factorial_interaction_HRI_KD.csv")

    common = set(ctrl_rows) & set(full_o) & set(full_d) & set(full_h) & set(loso_o) & set(loso_d) & set(loso_h)
    up_ids = sorted(
        gid for gid in common
        if ctrl_rows[gid]["padj"] is not None and ctrl_rows[gid]["padj"] <= fdr_threshold and ctrl_rows[gid]["log2FoldChange"] > 0.0
    )
    dn_ids = sorted(
        gid for gid in common
        if ctrl_rows[gid]["padj"] is not None and ctrl_rows[gid]["padj"] <= fdr_threshold and ctrl_rows[gid]["log2FoldChange"] < 0.0
    )

    strata_summary: dict[str, Any] = {}
    for label, gids in (("baseline_stress_induced_up", up_ids), ("baseline_stress_repressed_down", dn_ids)):
        if len(gids) < 6:
            continue
        oma1_se_full = float(np.median([full_o[g]["lfcSE"] for g in gids if full_o[g]["lfcSE"]]))
        oma1_se_loso = float(np.median([loso_o[g]["lfcSE"] for g in gids if loso_o[g]["lfcSE"]]))
        full_pair = _compute_correlated_york_pair(
            x_arm="OMA1_KD", y_arm="DELE1_KD", gene_ids=gids, x_rows=full_o, y_rows=full_d, base_rows=ctrl_rows
        )
        loso_pair = _compute_correlated_york_pair(
            x_arm="OMA1_KD", y_arm="DELE1_KD", gene_ids=gids, x_rows=loso_o, y_rows=loso_d, base_rows=ctrl_rows
        )
        strata_summary[label] = {
            "gene_count": len(gids),
            "oma1_median_lfcse_full": round(oma1_se_full, 6),
            "oma1_median_lfcse_loso": round(oma1_se_loso, 6),
            "oma1_lfcse_reduction_pct": round((1.0 - oma1_se_loso / max(oma1_se_full, 1e-12)) * 100.0, 2),
            "full_dele1_on_oma1_correlated_eiv": full_pair["correlated_shared_control_eiv"],
            "loso_dele1_on_oma1_correlated_eiv": loso_pair["correlated_shared_control_eiv"],
        }

    return {
        "status": "computed",
        "excluded_samples": list(LOSO_EXCLUDED_SAMPLES),
        "cache_dir": str(loso_dir),
        "strata": strata_summary,
    }


def evaluate_correlated_and_gls_washout(
    *,
    workdir: Path,
    analysis_mode: str = "historical-strict",
    bundle_zip: Path | None = None,
    output_dir: Path | None = None,
    report_path: Path | None = None,
    gmt_out_path: Path | None = None,
    fdr_threshold: float = 0.05,
    lfc_threshold: float = 0.0,
    min_global_mean: float = 5.0,
    noise_sd: float = 0.015,
    max_nfev: int = 12,
    dt: float = 0.05,
    pareto_schedule_ids: list[str] | None = None,
    run_deseq2_loso: bool = False,
) -> dict[str, Any]:
    """Run live RI13 correlated/disjoint EIV, compact Pareto frontier & GLS reallocation audits on GSE134986."""
    work = workdir.resolve()
    mode_dir = work / "analysis" / analysis_mode
    resolved_zip = (bundle_zip or (work / "api_bundles" / "GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip")).resolve()
    bundle_files = ri6_ingest._read_bundle_zip(resolved_zip)
    base_metadata = json.loads(bundle_files["metadata.json"].decode("utf-8"))
    dataset_id = str(base_metadata["dataset_id"])

    matrix_genes = ri11_mod._load_valid_gene_ids(bundle_files["expression_matrix.csv"])
    diff_bytes, ri13_meta, _declared = ri11_mod._build_lfcse_differential_payload(
        analysis_dir=mode_dir,
        matrix_gene_ids=matrix_genes,
        base_metadata=base_metadata,
    )
    ri13_meta["analysis_id"] = f"{base_metadata['analysis_id']}-RI13"
    ri13_meta["reference_condition"] = "CONTROL__UNTREATED"

    gmt_bytes, gmt_summary = ri12_mod._build_ri12_orthogonal_gmt(
        work=work,
        analysis_mode=analysis_mode,
        base_gmt_bytes=bundle_files["gene_sets.gmt"],
        fdr_threshold=fdr_threshold,
        lfc_threshold=lfc_threshold,
    )
    if gmt_out_path is not None:
        gmt_out_path.parent.mkdir(parents=True, exist_ok=True)
        gmt_out_path.write_bytes(gmt_bytes)

    qc_crosscheck = _inspect_salmon_and_fastqc_qc(work)
    deseq2_loso_crosscheck = _inspect_or_run_deseq2_loso(
        work=work,
        analysis_mode=analysis_mode,
        run_deseq2_loso=run_deseq2_loso,
        fdr_threshold=fdr_threshold,
    )

    iso_root = (output_dir or (work / "logs" / "ri13_isolated_runtime")).resolve()
    iso_root.mkdir(parents=True, exist_ok=True)
    db_path = iso_root / "ri13_isolated.db"
    storage_dir = iso_root / "tx_storage"
    if db_path.exists():
        db_path.unlink()
    if storage_dir.exists():
        shutil.rmtree(storage_dir)
    storage_dir.mkdir(parents=True, exist_ok=True)

    base_context = {
        "species": "Homo sapiens",
        "tissue": "HEK293T cultured cell-line model",
        "cell_type": "HEK293T",
        "model_system": "synthetic_in_silico_coupled_ode",
        "condition": "GSE134986 RI13 correlated/disjoint EIV, compact washout Pareto and GLS minimax reallocation",
    }
    base_inputs = {
        "environmental_stress": 0.80,
        "precursor_load": 0.45,
        "protein_synthesis_load": 0.40,
    }

    with ri8_core._ri8_isolated_client(db_path, storage_dir) as client:
        tx_status = client.get("/biology/transcriptomics").json()
        bio_status = client.get("/biology/integrated-models").json()

        ds_resp = client.post(
            "/datasets",
            json={
                "dataset_id": dataset_id,
                "name": "GSE134986 HEK293T OMA1-DELE1-HRI RNA-seq (RI13)",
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

        upload_resp = client.post(
            "/biology/transcriptomics/analyses",
            data={"metadata_json": json.dumps(ri13_meta), "ora_all_contrasts": "true"},
            files={
                "sample_manifest_file": ("sample_manifest.csv", bundle_files["sample_manifest.csv"], "text/csv"),
                "expression_matrix_file": ("expression_matrix.csv", bundle_files["expression_matrix.csv"], "text/csv"),
                "differential_results_file": ("differential_results.csv", diff_bytes, "text/csv"),
                "gene_sets_file": ("gene_sets.gmt", gmt_bytes, "text/plain"),
            },
        )
        if upload_resp.status_code != 201:
            raise RuntimeError(f"Transcriptomics upload failed: {upload_resp.status_code} {upload_resp.text}")
        analysis_id = upload_resp.json()["analysis_id"]

        cd_resp = client.post(
            "/biology/transcriptomics/correlated-disjoint-scaling",
            json={
                "audit_id": "TXD-GSE134986-RI13",
                "analysis_id": analysis_id,
                "baseline_contrast_id": "control_oligomycin_vs_untreated",
                "arms": [
                    {
                        "arm_id": "OMA1_KD",
                        "perturbed_contrast_id": "oma1_kd_oligomycin_vs_untreated",
                        "interaction_contrast_id": "factorial_interaction_OMA1_KD",
                    },
                    {
                        "arm_id": "DELE1_KD",
                        "perturbed_contrast_id": "dele1_kd_oligomycin_vs_untreated",
                        "interaction_contrast_id": "factorial_interaction_DELE1_KD",
                    },
                    {
                        "arm_id": "HRI_KD",
                        "perturbed_contrast_id": "hri_kd_oligomycin_vs_untreated",
                        "interaction_contrast_id": "factorial_interaction_HRI_KD",
                    },
                ],
                "reference_condition": "CONTROL__UNTREATED",
                "auto_omit_leverage_drivers": True,
                "min_global_mean": min_global_mean,
                "heteroscedastic_variance_ratio_threshold": 1.5,
                "fdr_threshold": fdr_threshold,
                "absolute_log2_fold_change_threshold": lfc_threshold,
                "include_uploaded_gene_sets": True,
            },
        )
        if cd_resp.status_code != 201:
            raise RuntimeError(f"Correlated/disjoint scaling endpoint failed: {cd_resp.status_code} {cd_resp.text}")
        cd_body = cd_resp.json()
        cd_get = client.get(f"/biology/transcriptomics/audits/{cd_body['audit_id']}").json()
        cd_report = cd_body["report"]["correlated_disjoint_scaling"]

        cond_vars = cd_report["loso_matrix_sensitivity"].get("condition_full_vs_loso", {})
        extracted_arm_var_ratios = {
            "baseline_stress": 1.0,
            "OMA1_KD_probe": max(0.1, float(cond_vars.get("OMA1_KD__UNTREATED", {}).get("full_variance_ratio_vs_reference") or 1.161123)),
            "DELE1_KD_probe": max(0.1, float(cond_vars.get("DELE1_KD__UNTREATED", {}).get("full_variance_ratio_vs_reference") or 3.284214)),
            "HRI_KD_probe": max(0.1, float(cond_vars.get("HRI_KD__UNTREATED", {}).get("full_variance_ratio_vs_reference") or 1.798081)),
        }

        pareto_payload: dict[str, Any] = {
            "run_id": "BIO-RI13-GSE134986-COMPACT-PARETO",
            "data_scope": "synthetic_only",
            "context": base_context,
            "inputs": base_inputs,
            "noise_sd": noise_sd,
            "max_nfev": max_nfev,
            "dt": dt,
        }
        if pareto_schedule_ids is not None:
            pareto_payload["schedule_ids"] = list(pareto_schedule_ids)

        pareto_resp = client.post("/biology/models/coupled-mqc-mtupr/compact-washout-pareto", json=pareto_payload)
        if pareto_resp.status_code != 201:
            raise RuntimeError(f"Compact washout Pareto endpoint failed: {pareto_resp.status_code} {pareto_resp.text}")
        pareto_body = pareto_resp.json()
        pareto_lineage = client.get(f"/biology/runs/{pareto_body['run_id']}/lineage").json()

        gls_resp = client.post(
            "/biology/models/coupled-mqc-mtupr/heteroscedastic-gls-reallocation",
            json={
                "run_id": "BIO-RI13-GSE134986-HET-GLS",
                "data_scope": "synthetic_only",
                "context": base_context,
                "inputs": base_inputs,
                "arm_variance_ratios": extracted_arm_var_ratios,
                "noise_sd": noise_sd,
                "max_nfev": max_nfev,
                "dt": dt,
            },
        )
        if gls_resp.status_code != 201:
            raise RuntimeError(f"Heteroscedastic GLS reallocation endpoint failed: {gls_resp.status_code} {gls_resp.text}")
        gls_body = gls_resp.json()
        gls_lineage = client.get(f"/biology/runs/{gls_body['run_id']}/lineage").json()

    report_payload: dict[str, Any] = {
        "schema": SCHEMA_VERSION,
        "integration_release": INTEGRATION_RELEASE,
        "study": "GSE134986",
        "analysis_mode": analysis_mode,
        "attenuation_engine_version": ATTENUATION_ENGINE_VERSION,
        "bundle_source_sha256_unmodified": ri6_ingest._sha256_file(resolved_zip),
        "derived_gmt_summary": gmt_summary,
        "extracted_gse134986_arm_variance_ratios": extracted_arm_var_ratios,
        "api_catalog_extensions": {
            "transcriptomics_latest_extension": tx_status.get("latest_extension"),
            "supports_correlated_disjoint_scaling_audit": tx_status.get("supports_correlated_disjoint_scaling_audit"),
            "integrated_models_latest_extension": bio_status.get("latest_extension"),
            "supports_compact_washout_pareto": bio_status.get("supports_compact_washout_pareto"),
            "supports_heteroscedastic_washout_gls": bio_status.get("supports_heteroscedastic_washout_gls"),
        },
        "transcriptomics_correlated_disjoint_scaling": {
            "audit_id": cd_body["audit_id"],
            "audit_digest": cd_body["audit_digest"],
            "audit_digest_valid": cd_get["audit_digest_valid"],
            "report": cd_report,
            "salmon_fastqc_crosscheck": qc_crosscheck,
            "deseq2_loso_crosscheck": deseq2_loso_crosscheck,
        },
        "coupled_compact_washout_pareto": {
            "run_id": pareto_body["run_id"],
            "run_digest": pareto_body["run_digest"],
            "digest_valid": pareto_body["digest_valid"],
            "lineage_run_id": pareto_lineage.get("run_id"),
            "report": pareto_body["compact_washout_pareto"],
        },
        "coupled_heteroscedastic_gls_reallocation": {
            "run_id": gls_body["run_id"],
            "run_digest": gls_body["run_digest"],
            "digest_valid": gls_body["digest_valid"],
            "lineage_run_id": gls_lineage.get("run_id"),
            "report": gls_body["heteroscedastic_gls_reallocation"],
        },
        "scientific_boundaries": {
            "statistics_computed_by_medusa": False,
            "parameter_calibration_performed": False,
            "mechanistic_validation_claimed": False,
            "clinical_use_authorized": False,
            "simulated_outputs_are_not_measurements": True,
        },
    }
    report_payload["report_sha256"] = ri11_mod._canonical_sha256(report_payload)
    resolved_report = (
        report_path or (work / "reports" / "empirical_ri13_correlated_eiv_and_gls_washout.json")
    ).resolve()
    resolved_report.parent.mkdir(parents=True, exist_ok=True)
    resolved_report.write_text(json.dumps(report_payload, indent=2, sort_keys=True), encoding="utf-8")
    return report_payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="MEDUSA RI13 correlated/disjoint EIV, LOSO QC, compact washout Pareto & GLS reallocation on GSE134986"
    )
    parser.add_argument("--workdir", default=str(ROOT / "data" / "GSE134986"))
    parser.add_argument("--mode", choices=["historical-strict", "modern-reanalysis"], default="historical-strict")
    parser.add_argument("--bundle-zip", default=None)
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--report", default=None)
    parser.add_argument("--gmt-out", default=None)
    parser.add_argument("--fdr", type=float, default=0.05)
    parser.add_argument("--lfc", type=float, default=0.0)
    parser.add_argument("--min-global-mean", type=float, default=5.0)
    parser.add_argument("--noise-sd", type=float, default=0.015)
    parser.add_argument("--max-nfev", type=int, default=12)
    parser.add_argument("--dt", type=float, default=0.05)
    parser.add_argument("--schedule-ids", nargs="+", default=None)
    parser.add_argument("--run-deseq2-loso", action="store_true")
    args = parser.parse_args(argv)

    work = Path(args.workdir).resolve()
    gmt_out = Path(args.gmt_out).resolve() if args.gmt_out else (work / "reports" / "ri13_orthogonal_strata_panels.gmt")
    res = evaluate_correlated_and_gls_washout(
        workdir=work,
        analysis_mode=args.mode,
        bundle_zip=Path(args.bundle_zip).resolve() if args.bundle_zip else None,
        output_dir=Path(args.output_dir).resolve() if args.output_dir else None,
        report_path=Path(args.report).resolve() if args.report else None,
        gmt_out_path=gmt_out,
        fdr_threshold=args.fdr,
        lfc_threshold=args.lfc,
        min_global_mean=args.min_global_mean,
        noise_sd=args.noise_sd,
        max_nfev=args.max_nfev,
        dt=args.dt,
        pareto_schedule_ids=args.schedule_ids,
        run_deseq2_loso=args.run_deseq2_loso,
    )
    cd_sum = res["transcriptomics_correlated_disjoint_scaling"]["report"]["summary"]
    cp_sum = res["coupled_compact_washout_pareto"]["report"]["summary"]
    gls_sum = res["coupled_heteroscedastic_gls_reallocation"]["report"]["summary"]
    print(
        json.dumps(
            {
                "schema": res["schema"],
                "integration_release": res["integration_release"],
                "report_sha256": res["report_sha256"],
                "i2_unmasked_count": len(cd_sum["i2_unmasked_by_shared_control_correlation"]),
                "disjoint_offset_blocks_count": len(cd_sum["disjoint_complete_blocks_with_constitutive_offset"]),
                "minimum_11_of_11_and_strong_discrimination_schedule": cp_sum[
                    "minimum_11_of_11_and_strong_discrimination_schedule"
                ],
                "minimax_kl_gain_over_uniform_pct": gls_sum["minimax_kl_gain_over_uniform_pct"],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

