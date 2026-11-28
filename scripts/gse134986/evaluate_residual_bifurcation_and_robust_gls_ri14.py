"""Evaluate GSE134986 residual bifurcation, covariance-aware GLS design, and integer washout robustness (V4.103.0-RI14)."""
from __future__ import annotations

import argparse
import csv
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
from typing import Any

import numpy as np

from medusa.transcriptomics.attenuation import ATTENUATION_ENGINE_VERSION
from medusa.transcriptomics.pipeline import parse_gmt_bytes

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import discover_pathway_core as ri8_core  # noqa: E402
import evaluate_heteroscedasticity_and_model_selection as ri11_eval  # noqa: E402
import evaluate_heteroscedasticity_and_washout_ri12 as ri12_eval  # noqa: E402
import ingest_empirical_audit as ri6_ingest  # noqa: E402

MITO_OXPHOS_MT_GENES: tuple[str, ...] = (
    "MT-ATP6",
    "MT-ATP8",
    "MT-CO1",
    "MT-CO2",
    "MT-CO3",
    "MT-CYB",
    "MT-ND1",
    "MT-ND2",
    "MT-ND3",
    "MT-ND4",
    "MT-ND4L",
    "MT-ND5",
    "MT-ND6",
)

LOSO_FILE_OVERRIDES: dict[str, str] = {
    "factorial_baseline_DELE1_KD_vs_control.csv": "loso_factorial_baseline_DELE1_KD.csv",
    "factorial_interaction_DELE1_KD.csv": "loso_factorial_interaction_DELE1_KD.csv",
    "factorial_interaction_HRI_KD.csv": "loso_factorial_interaction_HRI_KD.csv",
    "factorial_interaction_OMA1_KD.csv": "loso_factorial_interaction_OMA1_KD.csv",
    "supp_table_6_dele1_kd_oligomycin_vs_untreated.csv": "loso_two_group_DELE1_KD.csv",
}


def _build_ri14_orthogonal_gmt(
    *,
    work: Path,
    base_gmt_bytes: bytes,
    analysis_mode: str = "historical-strict",
    fdr_threshold: float = 0.05,
    lfc_threshold: float = 0.5,
) -> tuple[bytes, dict[str, Any]]:
    """Extend the orthogonal RI12/RI13 strata GMT with the canonical 13-gene mtDNA OXPHOS panel."""
    ri12_gmt_bytes, meta = ri12_eval._build_ri12_orthogonal_gmt(
        work=work,
        base_gmt_bytes=base_gmt_bytes,
        analysis_mode=analysis_mode,
        fdr_threshold=fdr_threshold,
        lfc_threshold=lfc_threshold,
    )
    existing = parse_gmt_bytes(ri12_gmt_bytes)
    lines: list[str] = []
    for set_id, entry in existing.items():
        if entry["genes"] and set_id != "MITO_ENCODED_OXPHOS_MT":
            lines.append("\t".join([set_id, entry["description"] or set_id, *entry["genes"]]))
    lines.append(
        "\t".join(
            [
                "MITO_ENCODED_OXPHOS_MT",
                "Canonical 13 human mitochondrial-encoded OXPHOS subunits (ND1-ND6/ND4L, CO1-CO3, ATP6, ATP8, CYB)",
                *MITO_OXPHOS_MT_GENES,
            ]
        )
    )
    meta_out = dict(meta)
    meta_out["mito_oxphos_mt_panel_size"] = len(MITO_OXPHOS_MT_GENES)
    meta_out["total_panel_count"] = len(lines)
    return ("\n".join(lines) + "\n").encode("utf-8"), meta_out


def _filter_bundle_samples(
    *,
    sample_manifest_bytes: bytes,
    expression_matrix_bytes: bytes,
    omit_samples: set[str],
) -> tuple[bytes, bytes]:
    """Filter omitted outlier samples out of CSV manifest and expression matrix without mutating source files."""
    sm_reader = csv.DictReader(io.StringIO(sample_manifest_bytes.decode("utf-8-sig")))
    sm_fields = list(sm_reader.fieldnames or [])
    sm_out = io.StringIO()
    sm_writer = csv.DictWriter(sm_out, fieldnames=sm_fields, lineterminator="\n")
    sm_writer.writeheader()
    for row in sm_reader:
        if row["sample_id"].strip() not in omit_samples:
            sm_writer.writerow(row)

    em_reader = csv.DictReader(io.StringIO(expression_matrix_bytes.decode("utf-8-sig")))
    em_fields = [c for c in (em_reader.fieldnames or []) if c.strip() not in omit_samples]
    em_out = io.StringIO()
    em_writer = csv.DictWriter(em_out, fieldnames=em_fields, lineterminator="\n")
    em_writer.writeheader()
    for row in em_reader:
        em_writer.writerow({k: row[k] for k in em_fields})
    return sm_out.getvalue().encode("utf-8"), em_out.getvalue().encode("utf-8")


def _build_loso_merged_differential_payload(
    *,
    work: Path,
    valid_gene_ids: set[str],
    metadata_base: dict[str, Any],
    loso_analysis_id: str,
) -> tuple[bytes, dict[str, Any], set[str]]:
    """Build differential CSV payload combining loso-outlier-check overrides with unchanged historical-strict CSVs."""
    hist_dir = work / "analysis" / "historical-strict"
    loso_dir = work / "analysis" / "loso-outlier-check"
    with tempfile.TemporaryDirectory(prefix="medusa_ri14_loso_") as tmpdir:
        tmp_path = Path(tmpdir)
        for src in hist_dir.glob("*.csv"):
            shutil.copyfile(src, tmp_path / src.name)
        for target_name, loso_name in LOSO_FILE_OVERRIDES.items():
            loso_src = loso_dir / loso_name
            if not loso_src.is_file():
                raise FileNotFoundError(f"Missing expected LOSO CSV: {loso_src}")
            shutil.copyfile(loso_src, tmp_path / target_name)
        loso_meta = dict(metadata_base)
        loso_meta["analysis_id"] = loso_analysis_id
        return ri11_eval._build_lfcse_differential_payload(
            analysis_dir=tmp_path,
            matrix_gene_ids=valid_gene_ids,
            base_metadata=loso_meta,
            contrast_specs=ri12_eval.RI12_CONTRAST_CSVS,
        )


def _extract_arm_variance_ratios(txd_report: dict[str, Any]) -> dict[str, float]:
    """Extract untreated arm heteroscedastic variance ratios vs CONTROL__UNTREATED."""
    cond_map = txd_report.get("loso_matrix_sensitivity", {}).get("condition_full_vs_loso", {})
    arm_to_cond = {
        "OMA1_KD_probe": "OMA1_KD__UNTREATED",
        "DELE1_KD_probe": "DELE1_KD__UNTREATED",
        "HRI_KD_probe": "HRI_KD__UNTREATED",
    }
    ratios: dict[str, float] = {"baseline_stress": 1.0}
    for arm_id, cond_key in arm_to_cond.items():
        val = float(cond_map.get(cond_key, {}).get("full_variance_ratio_vs_reference", 1.0))
        ratios[arm_id] = round(max(0.25, min(val, 10.0)), 6)
    return ratios


def _extract_median_error_correlation(txr_report: dict[str, Any]) -> float:
    """Compute empirical shared-control SE error correlation r_median across interaction EIV pairs."""
    base_part = txr_report.get("partitions", {}).get("baseline_all_significant", {})
    r_vals: list[float] = []
    for pair_data in base_part.get("correlated_interaction_eiv", {}).values():
        err_corr = pair_data.get("error_correlation_summary", {})
        if "r_median" in err_corr and err_corr["r_median"] is not None:
            r_vals.append(float(err_corr["r_median"]))
    if not r_vals:
        return 0.45
    return round(float(max(0.05, min(float(np.median(r_vals)), 0.75))), 4)


def run_residual_bifurcation_and_robust_gls_audit(
    *,
    workdir: Path,
    analysis_mode: str = "historical-strict",
    dataset_id: str = "DS-GSE134986",
    analysis_id: str | None = None,
    loso_analysis_id: str | None = None,
    audit_id_txd: str = "TXD-GSE134986-RI14",
    audit_id_txr: str = "TXR-GSE134986-RI14",
    bio_cov_run_id: str = "BIO-RI14-COV-001",
    bio_int_run_id: str = "BIO-RI14-INT-001",
    fdr_threshold: float = 0.05,
    lfc_threshold: float = 0.5,
    z_outlier_threshold: float = 3.0,
    max_nfev: int = 14,
    dt: float = 0.05,
    optimize_temporal_schedule: bool = True,
    replicate_budgets: list[int] | None = None,
    corner_regimes: list[dict[str, Any]] | None = None,
    analyzed_parameters: list[str] | None = None,
    sample_times: list[float] | None = None,
    stress_levels: list[float] | None = None,
    pulse_duration: float = 3.0,
    washout_duration: float = 12.0,
    output_dir: Path | None = None,
    report_path: Path | None = None,
    gmt_out_path: Path | None = None,
) -> dict[str, Any]:
    """Run the end-to-end empirical GSE134986 RI14 pipeline via isolated TestClient."""
    work = workdir.resolve()
    bundle_zip = work / "api_bundles" / "GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip"
    if not bundle_zip.is_file():
        raise FileNotFoundError(f"Expected RI5 bundle zip not found: {bundle_zip}")

    sha_before = ri6_ingest._sha256_file(bundle_zip)
    bundle_files = ri6_ingest._read_bundle_zip(bundle_zip)
    base_meta = json.loads(bundle_files["metadata.json"].decode("utf-8"))
    valid_gene_ids = ri11_eval._load_valid_gene_ids(bundle_files["expression_matrix.csv"])

    primary_aid = analysis_id or f"TX-GSE134986-{analysis_mode.upper().replace('-', '')}-RI14"
    secondary_loso_aid = loso_analysis_id or f"{primary_aid}-LOSO"
    primary_meta = dict(base_meta)
    primary_meta["analysis_id"] = primary_aid
    primary_meta["dataset_id"] = dataset_id

    primary_diff_bytes, ri14_meta, _ = ri11_eval._build_lfcse_differential_payload(
        analysis_dir=work / "analysis" / analysis_mode,
        matrix_gene_ids=valid_gene_ids,
        base_metadata=primary_meta,
        contrast_specs=ri12_eval.RI12_CONTRAST_CSVS,
    )
    loso_diff_bytes, ri14_loso_meta, _ = _build_loso_merged_differential_payload(
        work=work,
        valid_gene_ids=valid_gene_ids,
        metadata_base=primary_meta,
        loso_analysis_id=secondary_loso_aid,
    )

    loso_sm_bytes, loso_em_bytes = _filter_bundle_samples(
        sample_manifest_bytes=bundle_files["sample_manifest.csv"],
        expression_matrix_bytes=bundle_files["expression_matrix.csv"],
        omit_samples={"GSM3983157", "GSM3983162"},
    )

    gmt_bytes, gmt_meta = _build_ri14_orthogonal_gmt(
        work=work,
        base_gmt_bytes=bundle_files["gene_sets.gmt"],
        analysis_mode=analysis_mode,
        fdr_threshold=fdr_threshold,
        lfc_threshold=lfc_threshold,
    )
    if gmt_out_path is not None:
        gmt_out_path.parent.mkdir(parents=True, exist_ok=True)
        gmt_out_path.write_bytes(gmt_bytes)

    iso_root = (output_dir or (work / "logs" / "ri14_isolated_runtime")).resolve()
    iso_root.mkdir(parents=True, exist_ok=True)
    db_path = iso_root / "ri14_isolated.db"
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
        "condition": "GSE134986 RI14 residual bifurcation, covariance-aware GLS, and integer washout design",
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
                "name": "GSE134986 HEK293T OMA1-DELE1-HRI RNA-seq (RI14)",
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

        up_primary = client.post(
            "/biology/transcriptomics/analyses",
            data={"metadata_json": json.dumps(ri14_meta), "ora_all_contrasts": "true"},
            files={
                "sample_manifest_file": ("sample_manifest.csv", bundle_files["sample_manifest.csv"], "text/csv"),
                "expression_matrix_file": ("expression_matrix.csv", bundle_files["expression_matrix.csv"], "text/csv"),
                "differential_results_file": ("differential_results.csv", primary_diff_bytes, "text/csv"),
                "gene_sets_file": ("gene_sets.gmt", gmt_bytes, "text/plain"),
            },
        )
        if up_primary.status_code != 201:
            raise RuntimeError(f"Primary transcriptomics upload failed: {up_primary.status_code} {up_primary.text}")

        up_loso = client.post(
            "/biology/transcriptomics/analyses",
            data={"metadata_json": json.dumps(ri14_loso_meta), "ora_all_contrasts": "true"},
            files={
                "sample_manifest_file": ("sample_manifest.csv", loso_sm_bytes, "text/csv"),
                "expression_matrix_file": ("expression_matrix.csv", loso_em_bytes, "text/csv"),
                "differential_results_file": ("differential_results.csv", loso_diff_bytes, "text/csv"),
                "gene_sets_file": ("gene_sets.gmt", gmt_bytes, "text/plain"),
            },
        )
        if up_loso.status_code != 201:
            raise RuntimeError(f"LOSO transcriptomics upload failed: {up_loso.status_code} {up_loso.text}")

        txd_resp = client.post(
            "/biology/transcriptomics/correlated-disjoint-scaling",
            json={
                "audit_id": audit_id_txd,
                "analysis_id": primary_aid,
                "baseline_contrast_id": "control_oligomycin_vs_untreated",
                "arms": [
                    {
                        "arm_id": "OMA1_KD",
                        "interaction_contrast_id": "factorial_interaction_OMA1_KD",
                        "perturbed_contrast_id": "oma1_kd_oligomycin_vs_untreated",
                        "basal_perturbation_contrast_id": "oma1_kd_basal_vs_control",
                    },
                    {
                        "arm_id": "DELE1_KD",
                        "interaction_contrast_id": "factorial_interaction_DELE1_KD",
                        "perturbed_contrast_id": "dele1_kd_oligomycin_vs_untreated",
                        "basal_perturbation_contrast_id": "dele1_kd_basal_vs_control",
                    },
                    {
                        "arm_id": "HRI_KD",
                        "interaction_contrast_id": "factorial_interaction_HRI_KD",
                        "perturbed_contrast_id": "hri_kd_oligomycin_vs_untreated",
                        "basal_perturbation_contrast_id": "hri_kd_basal_vs_control",
                    },
                ],
                "reference_condition": "CONTROL__UNTREATED",
                "auto_omit_leverage_drivers": True,
                "include_uploaded_gene_sets": True,
            },
        )
        if txd_resp.status_code != 201:
            raise RuntimeError(f"Correlated/disjoint scaling failed: {txd_resp.status_code} {txd_resp.text}")
        txd_body = txd_resp.json()
        txd_report = txd_body["report"]["correlated_disjoint_scaling"]
        emp_var_ratios = _extract_arm_variance_ratios(txd_report)

        txr_resp = client.post(
            "/biology/transcriptomics/residual-bifurcation",
            json={
                "audit_id": audit_id_txr,
                "analysis_id": primary_aid,
                "baseline_contrast_id": "control_oligomycin_vs_untreated",
                "arms": [
                    {
                        "arm_id": "OMA1_KD",
                        "interaction_contrast_id": "factorial_interaction_OMA1_KD",
                        "perturbed_contrast_id": "oma1_kd_oligomycin_vs_untreated",
                    },
                    {
                        "arm_id": "DELE1_KD",
                        "interaction_contrast_id": "factorial_interaction_DELE1_KD",
                        "perturbed_contrast_id": "dele1_kd_oligomycin_vs_untreated",
                    },
                    {
                        "arm_id": "HRI_KD",
                        "interaction_contrast_id": "factorial_interaction_HRI_KD",
                        "perturbed_contrast_id": "hri_kd_oligomycin_vs_untreated",
                    },
                ],
                "reference_analysis_id": secondary_loso_aid,
                "reference_label": "loso_outlier_check",
                "fdr_threshold": fdr_threshold,
                "absolute_log2_fold_change_threshold": lfc_threshold,
                "z_outlier_threshold": z_outlier_threshold,
                "top_drivers_limit": 10,
                "include_uploaded_gene_sets": True,
            },
        )
        if txr_resp.status_code != 201:
            raise RuntimeError(f"Residual bifurcation endpoint failed: {txr_resp.status_code} {txr_resp.text}")
        txr_body = txr_resp.json()
        txr_get = client.get(f"/biology/transcriptomics/audits/{audit_id_txr}").json()
        txr_list = client.get(f"/biology/transcriptomics/analyses/{primary_aid}/interpretive-audits").json()
        txr_report = txr_body["report"]["residual_bifurcation"]
        emp_rho_ctrl = _extract_median_error_correlation(txr_report)

        cov_payload: dict[str, Any] = {
            "run_id": bio_cov_run_id,
            "data_scope": "synthetic_only",
            "context": base_context,
            "inputs": base_inputs,
            "arm_variance_ratios": emp_var_ratios,
            "rho_ctrl": emp_rho_ctrl,
            "rho_rep": 0.30,
            "noise_sd": 0.015,
            "pulse_duration": pulse_duration,
            "washout_duration": washout_duration,
            "optimize_temporal_schedule": optimize_temporal_schedule,
            "max_nfev": max_nfev,
            "dt": dt,
        }
        if analyzed_parameters is not None:
            cov_payload["analyzed_parameters"] = analyzed_parameters
        if sample_times is not None:
            cov_payload["sample_times"] = sample_times
        if stress_levels is not None:
            cov_payload["stress_levels"] = stress_levels

        cov_resp = client.post("/biology/models/coupled-mqc-mtupr/covariance-aware-gls-design", json=cov_payload)
        if cov_resp.status_code != 201:
            raise RuntimeError(f"Covariance-aware GLS design failed: {cov_resp.status_code} {cov_resp.text}")
        cov_body = cov_resp.json()
        cov_get = client.get(f"/biology/runs/{bio_cov_run_id}").json()
        cov_lin = client.get(f"/biology/runs/{bio_cov_run_id}/lineage").json()

        int_payload: dict[str, Any] = {
            "run_id": bio_int_run_id,
            "data_scope": "synthetic_only",
            "context": base_context,
            "inputs": base_inputs,
            "arm_variance_ratios": emp_var_ratios,
            "rho_ctrl": emp_rho_ctrl,
            "rho_rep": 0.30,
            "noise_sd": 0.015,
            "pulse_duration": pulse_duration,
            "washout_duration": washout_duration,
            "max_nfev": max_nfev,
            "dt": dt,
        }
        if analyzed_parameters is not None:
            int_payload["analyzed_parameters"] = analyzed_parameters
        if sample_times is not None:
            int_payload["sample_times"] = sample_times
        if stress_levels is not None:
            int_payload["stress_levels"] = stress_levels
        if replicate_budgets is not None:
            int_payload["replicate_budgets"] = replicate_budgets
        if corner_regimes is not None:
            int_payload["corner_regimes"] = corner_regimes

        int_resp = client.post("/biology/models/coupled-mqc-mtupr/integer-robust-washout-design", json=int_payload)
        if int_resp.status_code != 201:
            raise RuntimeError(f"Integer robust washout design failed: {int_resp.status_code} {int_resp.text}")
        int_body = int_resp.json()
        int_get = client.get(f"/biology/runs/{bio_int_run_id}").json()
        int_lin = client.get(f"/biology/runs/{bio_int_run_id}/lineage").json()

    sha_after = ri6_ingest._sha256_file(bundle_zip)
    if sha_after != sha_before:
        raise RuntimeError(f"Source bundle modified! before={sha_before}, after={sha_after}")

    report_doc: dict[str, Any] = {
        "schema": "medusa.gse134986.residual_bifurcation_and_robust_gls_audit.v1",
        "integration_release": "4.103.0-RI14",
        "attenuation_engine_version": ATTENUATION_ENGINE_VERSION,
        "study": {
            "dataset_id": dataset_id,
            "primary_analysis_id": primary_aid,
            "loso_reference_analysis_id": secondary_loso_aid,
            "analysis_mode": analysis_mode,
            "loso_omitted_samples": ["GSM3983157", "GSM3983162"],
        },
        "bundle_source_sha256_unmodified": sha_after,
        "derived_gmt_summary": gmt_meta,
        "api_catalog_extensions": {
            "transcriptomics_latest_extension": tx_status.get("latest_extension"),
            "supports_residual_bifurcation_audit": tx_status.get("supports_residual_bifurcation_audit"),
            "integrated_latest_extension": bio_status.get("latest_extension"),
            "supports_covariance_aware_gls_design": bio_status.get("supports_covariance_aware_gls_design"),
            "supports_integer_robust_washout_design": bio_status.get("supports_integer_robust_washout_design"),
        },
        "extracted_gse134986_empirical_design_parameters": {
            "arm_variance_ratios": emp_var_ratios,
            "empirical_rho_ctrl_r_median": emp_rho_ctrl,
            "rho_rep_assumed": 0.30,
        },
        "transcriptomics_correlated_disjoint_scaling": {
            "audit_id": audit_id_txd,
            "audit_digest_valid": bool(txd_body.get("audit_digest_valid")),
            "loso_auto_detected_leverage_drivers": txd_report.get("loso_matrix_sensitivity", {}).get("auto_detected_leverage_drivers", []),
        },
        "transcriptomics_residual_bifurcation": {
            "audit_id": audit_id_txr,
            "audit_digest": txr_body.get("audit_digest"),
            "audit_digest_valid": bool(txr_get.get("audit_digest_valid")),
            "interpretive_audits_count": len(txr_list.get("items", [])),
            "report": txr_report,
        },
        "coupled_covariance_aware_gls_design": {
            "run_id": bio_cov_run_id,
            "run_digest": cov_body.get("run_digest"),
            "digest_valid": bool(cov_body.get("digest_valid") and cov_get.get("digest_valid")),
            "linkage_manifest_valid": bool(cov_lin.get("linkage_manifest_valid")),
            "lineage_links_count": len(cov_lin.get("links", [])) if isinstance(cov_lin, dict) else 0,
            "report": cov_body["covariance_aware_gls_design"],
        },
        "coupled_integer_robust_washout_design": {
            "run_id": bio_int_run_id,
            "run_digest": int_body.get("run_digest"),
            "digest_valid": bool(int_body.get("digest_valid") and int_get.get("digest_valid")),
            "linkage_manifest_valid": bool(int_lin.get("linkage_manifest_valid")),
            "lineage_links_count": len(int_lin.get("links", [])) if isinstance(int_lin, dict) else 0,
            "report": int_body["integer_robust_washout_design"],
        },
        "scientific_boundaries": {
            "calibration_gate_status": "blocked",
            "eligible_for_parameter_calibration": False,
            "statistics_computed_by_medusa": False,
            "parameter_calibration_performed": False,
            "mechanistic_validation_claimed": False,
            "clinical_use_authorized": False,
            "simulated_outputs_are_not_measurements": True,
        },
    }
    report_doc["report_sha256"] = ri11_eval._canonical_sha256(report_doc)
    if report_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report_doc, indent=2) + "\n", encoding="utf-8")
    return report_doc


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run GSE134986 RI14 residual bifurcation & covariance-aware GLS washout audit.")
    parser.add_argument("--workdir", type=Path, default=Path("data/GSE134986"))
    parser.add_argument("--mode", default="historical-strict")
    parser.add_argument("--analysis-id", default=None)
    parser.add_argument("--loso-analysis-id", default=None)
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--report", type=Path, default=None)
    parser.add_argument("--gmt-out", type=Path, default=None)
    parser.add_argument("--max-nfev", type=int, default=14)
    parser.add_argument("--dt", type=float, default=0.05)
    parser.add_argument("--no-optimize-temporal", action="store_true")
    parser.add_argument("--compact", action="store_true", help="Compact fast smoke configuration for CI tests")
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    kwargs: dict[str, Any] = {}
    if args.compact:
        from medusa.biology.integrated.covariance_robust_washout_design import (
            DEFAULT_ANALYZED_PARAMETERS,
            DEFAULT_UNCERTAINTY_CORNER_REGIMES,
        )

        kwargs.update({
            "analyzed_parameters": list(DEFAULT_ANALYZED_PARAMETERS[:4]),
            "pulse_duration": 3.0,
            "washout_duration": 9.0,
            "sample_times": [2.0, 12.0],
            "stress_levels": [0.8],
            "optimize_temporal_schedule": False,
            "replicate_budgets": [8],
            "corner_regimes": [dict(DEFAULT_UNCERTAINTY_CORNER_REGIMES[0])],
        })
        if args.max_nfev == 14:
            args.max_nfev = 6

    rep = run_residual_bifurcation_and_robust_gls_audit(
        workdir=args.workdir,
        analysis_mode=args.mode,
        analysis_id=args.analysis_id,
        loso_analysis_id=args.loso_analysis_id,
        max_nfev=args.max_nfev,
        dt=args.dt,
        optimize_temporal_schedule=(False if args.no_optimize_temporal else kwargs.pop("optimize_temporal_schedule", True)),
        output_dir=args.output_dir,
        report_path=args.report,
        gmt_out_path=args.gmt_out,
        **kwargs,
    )
    txr_sum = rep["transcriptomics_residual_bifurcation"]["report"]["summary"]
    cov_sum = rep["coupled_covariance_aware_gls_design"]["report"]["summary"]
    int_sum = rep["coupled_integer_robust_washout_design"]["report"]["summary"]
    print(
        json.dumps(
            {
                "integration_release": rep["integration_release"],
                "empirical_rho_ctrl_r_median": rep["extracted_gse134986_empirical_design_parameters"]["empirical_rho_ctrl_r_median"],
                "arm_variance_ratios": rep["extracted_gse134986_empirical_design_parameters"]["arm_variance_ratios"],
                "diffuse_regime_count": len(txr_sum.get("diffuse_polygenic_bifurcation_pairs", [])),
                "outlier_regime_count": len(txr_sum.get("outlier_driven_residual_pairs", [])),
                "weak_instrument_warning_count": len(txr_sum.get("weak_x_instrument_slope_warnings", [])),
                "cov_joint_optimal_schedule_id": cov_sum.get("joint_optimal_schedule_id"),
                "cov_joint_optimal_min_kl": cov_sum.get("joint_optimal_min_kl"),
                "min_robust_integer_budget_11_of_11": int_sum.get("minimum_robust_integer_budget_11_of_11"),
                "min_robust_integer_budget_strong": int_sum.get("minimum_robust_integer_budget_strong_discrimination"),
                "reference_n12_allocation": int_sum.get("reference_n12_allocation"),
                "report_sha256": rep["report_sha256"],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
