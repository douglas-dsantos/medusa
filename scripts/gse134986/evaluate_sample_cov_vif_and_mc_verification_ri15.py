"""Evaluate GSE134986 sample-covariance VIF/CAMERA localization and Kronecker MC washout verification (V4.104.0-RI15)."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import sys
from typing import Any

import numpy as np

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import discover_pathway_core as ri8_core  # noqa: E402
import evaluate_heteroscedasticity_and_model_selection as ri11_eval  # noqa: E402
import evaluate_heteroscedasticity_and_washout_ri12 as ri12_eval  # noqa: E402
import evaluate_residual_bifurcation_and_robust_gls_ri14 as ri14_eval  # noqa: E402
import ingest_empirical_audit as ri6_ingest  # noqa: E402
from medusa.transcriptomics.attenuation import ATTENUATION_ENGINE_VERSION  # noqa: E402


def _extract_median_welch_and_proxy_r(txc_report: dict[str, Any]) -> tuple[float, float | None]:
    welch_map = txc_report.get("summary", {}).get("welch_vs_deseq_proxy_baseline_all_significant", {})
    proxy_vals: list[float] = []
    welch_vals: list[float] = []
    for item in welch_map.values():
        if isinstance(item, dict) and item.get("status") == "computed":
            if item.get("deseq_proxy_r_median") is not None:
                proxy_vals.append(float(item["deseq_proxy_r_median"]))
            if item.get("sample_welch_r_median") is not None:
                welch_vals.append(float(item["sample_welch_r_median"]))
    rho_proxy = round(float(max(0.05, min(float(np.median(proxy_vals)), 0.75))), 4) if proxy_vals else 0.45
    rho_welch = round(float(np.median(welch_vals)), 4) if welch_vals else None
    return rho_proxy, rho_welch


def run_sample_cov_vif_and_mc_verification_audit(
    *,
    workdir: Path,
    analysis_mode: str = "historical-strict",
    dataset_id: str = "DS-GSE134986",
    analysis_id: str | None = None,
    loso_analysis_id: str | None = None,
    audit_id_txd: str = "TXD-GSE134986-RI15",
    audit_id_txc: str = "TXC-GSE134986-RI15",
    bio_mc_run_id: str = "BIO-RI15-MC-001",
    fdr_threshold: float = 0.05,
    lfc_threshold: float = 0.5,
    z_outlier_threshold: float = 3.0,
    min_global_mean: float = 0.0,
    n_mc_replicates: int = 8,
    mc_seed: int = 1501,
    max_nfev: int = 20,
    dt: float = 0.05,
    pulse_duration: float = 2.0,
    washout_duration: float = 12.0,
    sample_times: list[float] | None = None,
    stress_levels: list[float] | None = None,
    strategies: list[dict[str, Any]] | None = None,
    output_dir: Path | None = None,
    report_path: Path | None = None,
    gmt_out_path: Path | None = None,
) -> dict[str, Any]:
    """Run the end-to-end empirical GSE134986 RI15 sample-covariance VIF and Kronecker MC verification campaign."""
    work = workdir.resolve()
    bundle_zip = work / "api_bundles" / "GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip"
    if not bundle_zip.is_file():
        raise FileNotFoundError(f"Expected RI5 bundle zip not found: {bundle_zip}")

    sha_before = ri6_ingest._sha256_file(bundle_zip)
    bundle_files = ri6_ingest._read_bundle_zip(bundle_zip)
    base_meta = json.loads(bundle_files["metadata.json"].decode("utf-8"))
    valid_gene_ids = ri11_eval._load_valid_gene_ids(bundle_files["expression_matrix.csv"])

    primary_aid = analysis_id or f"TX-GSE134986-{analysis_mode.upper().replace('-', '')}-RI15"
    secondary_loso_aid = loso_analysis_id or f"{primary_aid}-LOSO"
    primary_meta = dict(base_meta)
    primary_meta["analysis_id"] = primary_aid
    primary_meta["dataset_id"] = dataset_id

    primary_diff_bytes, ri15_meta, _ = ri11_eval._build_lfcse_differential_payload(
        analysis_dir=work / "analysis" / analysis_mode,
        matrix_gene_ids=valid_gene_ids,
        base_metadata=primary_meta,
        contrast_specs=ri12_eval.RI12_CONTRAST_CSVS,
    )
    loso_diff_bytes, ri15_loso_meta, _ = ri14_eval._build_loso_merged_differential_payload(
        work=work,
        valid_gene_ids=valid_gene_ids,
        metadata_base=primary_meta,
        loso_analysis_id=secondary_loso_aid,
    )
    loso_sm_bytes, loso_em_bytes = ri14_eval._filter_bundle_samples(
        sample_manifest_bytes=bundle_files["sample_manifest.csv"],
        expression_matrix_bytes=bundle_files["expression_matrix.csv"],
        omit_samples={"GSM3983157", "GSM3983162"},
    )
    gmt_bytes, gmt_meta = ri14_eval._build_ri14_orthogonal_gmt(
        work=work,
        base_gmt_bytes=bundle_files["gene_sets.gmt"],
        analysis_mode=analysis_mode,
        fdr_threshold=fdr_threshold,
        lfc_threshold=lfc_threshold,
    )
    if gmt_out_path is not None:
        gmt_out_path.parent.mkdir(parents=True, exist_ok=True)
        gmt_out_path.write_bytes(gmt_bytes)

    iso_root = (output_dir or (work / "logs" / "ri15_isolated_runtime")).resolve()
    iso_root.mkdir(parents=True, exist_ok=True)
    db_path = iso_root / "ri15_isolated.db"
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
        "condition": "GSE134986 RI15 sample-covariance CAMERA VIF and Kronecker MC washout verification",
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
                "name": "GSE134986 HEK293T OMA1-DELE1-HRI RNA-seq (RI15)",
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

        for aid_meta, sm_b, em_b, diff_b in (
            (ri15_meta, bundle_files["sample_manifest.csv"], bundle_files["expression_matrix.csv"], primary_diff_bytes),
            (ri15_loso_meta, loso_sm_bytes, loso_em_bytes, loso_diff_bytes),
        ):
            up = client.post(
                "/biology/transcriptomics/analyses",
                data={"metadata_json": json.dumps(aid_meta), "ora_all_contrasts": "true"},
                files={
                    "sample_manifest_file": ("sample_manifest.csv", sm_b, "text/csv"),
                    "expression_matrix_file": ("expression_matrix.csv", em_b, "text/csv"),
                    "differential_results_file": ("differential_results.csv", diff_b, "text/csv"),
                    "gene_sets_file": ("gene_sets.gmt", gmt_bytes, "text/plain"),
                },
            )
            if up.status_code != 201:
                raise RuntimeError(f"Transcriptomics upload failed: {up.status_code} {up.text}")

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
            raise RuntimeError(f"TXD failed: {txd_resp.status_code} {txd_resp.text}")
        txd_report = txd_resp.json()["report"]["correlated_disjoint_scaling"]
        emp_var_ratios = ri14_eval._extract_arm_variance_ratios(txd_report)

        txc_resp = client.post(
            "/biology/transcriptomics/correlated-panel-vif-bifurcation",
            json={
                "audit_id": audit_id_txc,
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
                "reference_label": "loso_outlier_removed_omitting_GSM3983157_GSM3983162",
                "reference_condition": "CONTROL__UNTREATED",
                "fdr_threshold": fdr_threshold,
                "z_outlier_threshold": z_outlier_threshold,
                "min_global_mean": min_global_mean,
                "include_uploaded_gene_sets": True,
            },
        )
        if txc_resp.status_code != 201:
            raise RuntimeError(f"Sample-covariance VIF audit failed: {txc_resp.status_code} {txc_resp.text}")
        txc_body = txc_resp.json()
        txc_report = txc_body["report"]["sample_covariance_vif_bifurcation"]
        txc_get = client.get(f"/biology/transcriptomics/audits/{audit_id_txc}").json()
        txc_list = client.get(f"/biology/transcriptomics/audits?analysis_id={primary_aid}").json()

        emp_rho_proxy, emp_rho_welch = _extract_median_welch_and_proxy_r(txc_report)

        mc_payload: dict[str, Any] = {
            "run_id": bio_mc_run_id,
            "context": {**base_context, "condition": "RI15 finite-sample Kronecker MC verification of washout GLS designs"},
            "inputs": base_inputs,
            "arm_variance_ratios": emp_var_ratios,
            "rho_ctrl": emp_rho_proxy,
            "rho_rep": 0.30,
            "pulse_duration": pulse_duration,
            "washout_duration": washout_duration,
            "n_mc_replicates": n_mc_replicates,
            "mc_seed": mc_seed,
            "max_nfev": max_nfev,
            "dt": dt,
        }
        if sample_times is not None:
            mc_payload["sample_times"] = sample_times
        if stress_levels is not None:
            mc_payload["stress_levels"] = stress_levels
        if strategies is not None:
            mc_payload["strategies"] = strategies

        mc_resp = client.post("/biology/models/coupled-mqc-mtupr/correlated-mc-design-verification", json=mc_payload)
        if mc_resp.status_code != 201:
            raise RuntimeError(f"MC design verification failed: {mc_resp.status_code} {mc_resp.text}")
        mc_body = mc_resp.json()
        mc_get = client.get(f"/biology/runs/{bio_mc_run_id}").json()
        mc_lin = client.get(f"/biology/runs/{bio_mc_run_id}/lineage").json()

    sha_after = ri6_ingest._sha256_file(bundle_zip)
    if sha_after != sha_before:
        raise RuntimeError(f"Source bundle modified! before={sha_before}, after={sha_after}")

    report_doc: dict[str, Any] = {
        "schema": "medusa.gse134986.sample_cov_vif_and_mc_verification.v1",
        "integration_release": "4.104.0-RI15",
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
            "supports_sample_covariance_vif_bifurcation_audit": tx_status.get("supports_sample_covariance_vif_bifurcation_audit"),
            "integrated_latest_extension": bio_status.get("latest_extension"),
            "supports_correlated_mc_design_verification": bio_status.get("supports_correlated_mc_design_verification"),
        },
        "extracted_gse134986_empirical_design_parameters": {
            "arm_variance_ratios": emp_var_ratios,
            "empirical_deseq_proxy_r_median": emp_rho_proxy,
            "empirical_sample_welch_r_median": emp_rho_welch,
            "rho_rep_assumed": 0.30,
        },
        "transcriptomics_sample_cov_vif_bifurcation": {
            "audit_id": audit_id_txc,
            "audit_digest": txc_body.get("audit_digest"),
            "audit_digest_valid": bool(txc_get.get("audit_digest_valid")),
            "interpretive_audits_count": len(txc_list.get("items", [])),
            "report": txc_report,
        },
        "coupled_mc_design_verification": {
            "run_id": bio_mc_run_id,
            "run_digest": mc_body.get("run_digest"),
            "digest_valid": bool(mc_body.get("digest_valid") and mc_get.get("digest_valid")),
            "linkage_manifest_valid": bool(mc_lin.get("linkage_manifest_valid")),
            "lineage_links_count": len(mc_lin.get("links", [])) if isinstance(mc_lin, dict) else 0,
            "report": mc_body["correlated_mc_design_verification"],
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
    parser = argparse.ArgumentParser(description="Run GSE134986 RI15 sample-covariance VIF & Kronecker MC verification audit.")
    parser.add_argument("--workdir", type=Path, default=Path("data/GSE134986"))
    parser.add_argument("--mode", default="historical-strict")
    parser.add_argument("--analysis-id", default=None)
    parser.add_argument("--loso-analysis-id", default=None)
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--report", type=Path, default=None)
    parser.add_argument("--gmt-out", type=Path, default=None)
    parser.add_argument("--n-mc-replicates", type=int, default=8)
    parser.add_argument("--mc-seed", type=int, default=1501)
    parser.add_argument("--max-nfev", type=int, default=20)
    parser.add_argument("--dt", type=float, default=0.05)
    parser.add_argument("--compact", action="store_true", help="Compact fast smoke configuration for CI tests")
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    compact_strategies = None
    if args.compact:
        compact_strategies = [
            {
                "strategy_id": "uniform_n12",
                "allocation": {"baseline_stress": 3, "OMA1_KD_probe": 3, "DELE1_KD_probe": 3, "HRI_KD_probe": 3},
                "pulse_duration": 2.0,
                "sample_times": [2.0, 12.0],
            },
            {
                "strategy_id": "cov_minimax_n12",
                "allocation": {"baseline_stress": 2, "OMA1_KD_probe": 1, "DELE1_KD_probe": 8, "HRI_KD_probe": 1},
                "pulse_duration": 2.0,
                "sample_times": [2.0, 12.0],
            },
        ]
    doc = run_sample_cov_vif_and_mc_verification_audit(
        workdir=args.workdir,
        analysis_mode=args.mode,
        analysis_id=args.analysis_id,
        loso_analysis_id=args.loso_analysis_id,
        output_dir=args.output_dir,
        report_path=args.report,
        gmt_out_path=args.gmt_out,
        n_mc_replicates=(3 if args.compact else args.n_mc_replicates),
        mc_seed=args.mc_seed,
        max_nfev=(6 if args.compact else args.max_nfev),
        dt=args.dt,
        sample_times=([2.0, 12.0] if args.compact else None),
        strategies=compact_strategies,
    )
    print(json.dumps({
        "schema": doc["schema"],
        "integration_release": doc["integration_release"],
        "report_sha256": doc["report_sha256"],
        "summary": doc["coupled_mc_design_verification"]["report"]["summary"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
