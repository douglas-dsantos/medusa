#!/usr/bin/env python3
"""RI12 replicate LOSO dispersion leverage, orthogonal affine EIV scaling, and washout-recovery design for GSE134986."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
SCRIPT_DIR = Path(__file__).resolve().parent
for candidate in (str(ROOT / "src"), str(SCRIPT_DIR)):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

import audit_concordance as ri7_audit  # noqa: E402
import discover_pathway_core as ri8_core  # noqa: E402
import evaluate_heteroscedasticity_and_model_selection as ri11_mod  # noqa: E402
import ingest_empirical_audit as ri6_ingest  # noqa: E402
from medusa.transcriptomics.attenuation import ATTENUATION_ENGINE_VERSION  # noqa: E402
from medusa.transcriptomics.pipeline import parse_gmt_bytes  # noqa: E402

SCHEMA_VERSION = "medusa.gse134986.empirical_ri12_heteroscedasticity_and_washout.v1"
INTEGRATION_RELEASE = "4.101.0-RI12"

RI12_CONTRAST_CSVS: tuple[tuple[str, str, str, str], ...] = ri11_mod.RI11_CONTRAST_CSVS + (
    ("oma1_kd_basal_vs_control", "OMA1_KD__UNTREATED", "CONTROL__UNTREATED", "factorial_baseline_OMA1_KD_vs_control.csv"),
    ("dele1_kd_basal_vs_control", "DELE1_KD__UNTREATED", "CONTROL__UNTREATED", "factorial_baseline_DELE1_KD_vs_control.csv"),
    ("hri_kd_basal_vs_control", "HRI_KD__UNTREATED", "CONTROL__UNTREATED", "factorial_baseline_HRI_KD_vs_control.csv"),
)


def _build_ri12_orthogonal_gmt(
    *,
    work: Path,
    analysis_mode: str,
    base_gmt_bytes: bytes,
    fdr_threshold: float,
    lfc_threshold: float,
) -> tuple[bytes, dict[str, Any]]:
    """Construct orthogonal baseline-stratified GMT library adding zero arm-selection bias."""
    analysis_dir = work / "analysis" / analysis_mode
    symbol_map = ri8_core._load_canonical_symbol_map(work)
    ctrl_de = ri7_audit._load_de_table(analysis_dir / "supp_table_2_control_oligomycin_vs_untreated.csv")
    sig_ctrl = ri8_core._significant_gene_set(ctrl_de, fdr_threshold=fdr_threshold, lfc_threshold=lfc_threshold)

    basal_path = analysis_dir / "factorial_baseline_DELE1_KD_vs_control.csv"
    sig_dele1_basal: set[str] = set()
    if basal_path.is_file():
        basal_de = ri7_audit._load_de_table(basal_path)
        sig_dele1_basal = ri8_core._significant_gene_set(basal_de, fdr_threshold=fdr_threshold, lfc_threshold=lfc_threshold)

    ctrl_up = {gid for gid in sig_ctrl if float(ctrl_de[gid]["log2FoldChange"]) > 0.0}
    ctrl_dn = {gid for gid in sig_ctrl if float(ctrl_de[gid]["log2FoldChange"]) < 0.0}
    ctrl_no_basal = sig_ctrl - sig_dele1_basal

    def _to_syms(gids: set[str]) -> list[str]:
        return sorted({symbol_map[gid] for gid in gids if gid in symbol_map and symbol_map[gid]})

    extra_sets = {
        "CTRL_UP_ORTHOGONAL_SIG": ("GSE134986 baseline stress upregulated (padj<=FDR, LFC>0)", _to_syms(ctrl_up)),
        "CTRL_DN_ORTHOGONAL_SIG": ("GSE134986 baseline stress repressed (padj<=FDR, LFC<0)", _to_syms(ctrl_dn)),
        "CTRL_SIG_EXCLUDING_DELE1_BASAL": ("GSE134986 stress sig excluding DELE1_KD basal DEG", _to_syms(ctrl_no_basal)),
    }
    base_text = base_gmt_bytes.decode("utf-8").strip()
    lines = [base_text] if base_text else []
    for name, (desc, syms) in extra_sets.items():
        if len(syms) >= 3:
            lines.append("\t".join([name, desc, *syms]))
    gmt_bytes = ("\n".join(lines) + "\n").encode("utf-8")
    parsed = parse_gmt_bytes(gmt_bytes)
    summary = {
        "panel_count": len(parsed),
        "derived_panel_sizes": {k: len(v[1]) for k, v in extra_sets.items()},
    }
    return gmt_bytes, summary


def evaluate_heteroscedasticity_and_washout(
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
    extreme_deviation_log2: float = 4.0,
    noise_sd: float = 0.015,
    frontier_grid_points: int = 5,
    frontier_max_nfev: int = 20,
    hypothesis_max_nfev: int = 20,
    mc_seeds: list[int] | None = None,
    dt: float = 0.05,
) -> dict[str, Any]:
    work = Path(workdir).resolve()
    mode_dir = work / "analysis" / analysis_mode
    resolved_zip = (bundle_zip or (work / "api_bundles" / "GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip")).resolve()
    bundle_files = ri6_ingest._read_bundle_zip(resolved_zip)
    base_metadata = json.loads(bundle_files["metadata.json"].decode("utf-8"))
    dataset_id = str(base_metadata["dataset_id"])

    matrix_genes = ri11_mod._load_valid_gene_ids(bundle_files["expression_matrix.csv"])
    diff_bytes, ri12_meta, _declared = ri11_mod._build_lfcse_differential_payload(
        analysis_dir=mode_dir,
        matrix_gene_ids=matrix_genes,
        base_metadata=base_metadata,
        contrast_specs=RI12_CONTRAST_CSVS,
    )
    ri12_meta["analysis_id"] = f"{base_metadata['analysis_id']}-RI12"
    ri12_meta["reference_condition"] = "CONTROL__UNTREATED"

    gmt_bytes, gmt_summary = _build_ri12_orthogonal_gmt(
        work=work,
        analysis_mode=analysis_mode,
        base_gmt_bytes=bundle_files["gene_sets.gmt"],
        fdr_threshold=fdr_threshold,
        lfc_threshold=lfc_threshold,
    )
    if gmt_out_path is not None:
        gmt_out_path.parent.mkdir(parents=True, exist_ok=True)
        gmt_out_path.write_bytes(gmt_bytes)

    iso_root = (output_dir or (work / "logs" / "ri12_isolated_runtime")).resolve()
    iso_root.mkdir(parents=True, exist_ok=True)
    db_path = iso_root / "ri12_isolated.db"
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
        "condition": "GSE134986 RI12 LOSO leverage, orthogonal affine EIV scaling, and washout-recovery design",
    }
    base_inputs = {
        "environmental_stress": 0.80,
        "precursor_load": 0.45,
        "protein_synthesis_load": 0.40,
    }
    resolved_seeds = [7, 19] if mc_seeds is None else list(mc_seeds)
    basal_ref = "dele1_kd_basal_vs_control" if "dele1_kd_basal_vs_control" in _declared else None

    with ri8_core._ri8_isolated_client(db_path, storage_dir) as client:
        tx_status = client.get("/biology/transcriptomics").json()
        bio_status = client.get("/biology/integrated-models").json()

        ds_resp = client.post(
            "/datasets",
            json={
                "dataset_id": dataset_id,
                "name": "GSE134986 HEK293T OMA1-DELE1-HRI RNA-seq (RI12)",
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
            data={"metadata_json": json.dumps(ri12_meta), "ora_all_contrasts": "true"},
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

        lev_resp = client.post(
            "/biology/transcriptomics/replicate-leverage",
            json={
                "audit_id": "TXL-GSE134986-RI12",
                "analysis_id": analysis_id,
                "reference_condition": "CONTROL__UNTREATED",
                "min_global_mean": min_global_mean,
                "heteroscedastic_variance_ratio_threshold": 1.5,
                "extreme_deviation_log2_threshold": extreme_deviation_log2,
                "top_outlier_genes_limit": 10,
                "include_uploaded_gene_sets": True,
            },
        )
        if lev_resp.status_code != 201:
            raise RuntimeError(f"Replicate leverage endpoint failed: {lev_resp.status_code} {lev_resp.text}")
        lev_body = lev_resp.json()
        lev_get = client.get(f"/biology/transcriptomics/audits/{lev_body['audit_id']}").json()

        aff_resp = client.post(
            "/biology/transcriptomics/affine-scaling",
            json={
                "audit_id": "TXF-GSE134986-RI12",
                "analysis_id": analysis_id,
                "baseline_contrast_id": "control_oligomycin_vs_untreated",
                "basal_perturbation_contrast_id": basal_ref,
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
                "fdr_threshold": fdr_threshold,
                "absolute_log2_fold_change_threshold": lfc_threshold,
                "include_uploaded_gene_sets": True,
            },
        )
        if aff_resp.status_code != 201:
            raise RuntimeError(f"Affine scaling endpoint failed: {aff_resp.status_code} {aff_resp.text}")
        aff_body = aff_resp.json()
        aff_get = client.get(f"/biology/transcriptomics/audits/{aff_body['audit_id']}").json()

        wf_resp = client.post(
            "/biology/models/coupled-mqc-mtupr/washout-recovery-frontier",
            json={
                "run_id": "BIO-RI12-GSE134986-WASHOUT-FRONTIER",
                "data_scope": "synthetic_only",
                "context": base_context,
                "inputs": base_inputs,
                "noise_sd": noise_sd,
                "rel_se_threshold": 0.25,
                "run_nonlinear_profiles": True,
                "grid_points": frontier_grid_points,
                "max_nfev": frontier_max_nfev,
                "dt": dt,
            },
        )
        if wf_resp.status_code != 201:
            raise RuntimeError(f"Washout frontier endpoint failed: {wf_resp.status_code} {wf_resp.text}")
        wf_body = wf_resp.json()
        wf_lineage = client.get(f"/biology/runs/{wf_body['run_id']}/lineage").json()

        wh_resp = client.post(
            "/biology/models/coupled-mqc-mtupr/washout-hypothesis-discrimination",
            json={
                "run_id": "BIO-RI12-GSE134986-WASHOUT-HYPDISC",
                "data_scope": "synthetic_only",
                "context": base_context,
                "inputs": base_inputs,
                "noise_sd": noise_sd,
                "mc_seeds": resolved_seeds,
                "max_nfev": hypothesis_max_nfev,
                "dt": dt,
            },
        )
        if wh_resp.status_code != 201:
            raise RuntimeError(f"Washout discrimination endpoint failed: {wh_resp.status_code} {wh_resp.text}")
        wh_body = wh_resp.json()
        wh_lineage = client.get(f"/biology/runs/{wh_body['run_id']}/lineage").json()

    report_payload: dict[str, Any] = {
        "schema": SCHEMA_VERSION,
        "integration_release": INTEGRATION_RELEASE,
        "study": "GSE134986",
        "analysis_mode": analysis_mode,
        "attenuation_engine_version": ATTENUATION_ENGINE_VERSION,
        "bundle_source_sha256_unmodified": ri6_ingest._sha256_file(resolved_zip),
        "derived_gmt_summary": gmt_summary,
        "api_catalog_extensions": {
            "transcriptomics_latest_extension": tx_status.get("latest_extension"),
            "supports_replicate_leverage_audit": tx_status.get("supports_replicate_leverage_audit"),
            "supports_selection_free_affine_scaling_audit": tx_status.get("supports_selection_free_affine_scaling_audit"),
            "integrated_models_latest_extension": bio_status.get("latest_extension"),
            "supports_washout_recovery_frontier": bio_status.get("supports_washout_recovery_frontier"),
            "supports_washout_hypothesis_discrimination": bio_status.get("supports_washout_hypothesis_discrimination"),
        },
        "transcriptomics_replicate_leverage": {
            "audit_id": lev_body["audit_id"],
            "audit_digest": lev_body["audit_digest"],
            "persisted_get_matches": (
                lev_get.get("audit_digest") == lev_body.get("audit_digest")
                and lev_get.get("audit_digest_valid") is True
            ),
            "report": lev_body["report"]["replicate_leverage"],
        },
        "transcriptomics_affine_scaling": {
            "audit_id": aff_body["audit_id"],
            "audit_digest": aff_body["audit_digest"],
            "persisted_get_matches": (
                aff_get.get("audit_digest") == aff_body.get("audit_digest")
                and aff_get.get("audit_digest_valid") is True
            ),
            "report": aff_body["report"]["affine_scaling"],
        },
        "coupled_washout_recovery_frontier": {
            "run_id": wf_body["run_id"],
            "run_digest": wf_body["run_digest"],
            "digest_valid": wf_body["digest_valid"],
            "lineage_run_id": wf_lineage.get("run_id"),
            "report": wf_body["washout_recovery_frontier"],
        },
        "coupled_washout_hypothesis_discrimination": {
            "run_id": wh_body["run_id"],
            "run_digest": wh_body["run_digest"],
            "digest_valid": wh_body["digest_valid"],
            "lineage_run_id": wh_lineage.get("run_id"),
            "report": wh_body["washout_hypothesis_discrimination"],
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
        report_path or (work / "reports" / "empirical_ri12_heteroscedasticity_and_washout.json")
    ).resolve()
    resolved_report.parent.mkdir(parents=True, exist_ok=True)
    resolved_report.write_text(json.dumps(report_payload, indent=2, sort_keys=True), encoding="utf-8")
    return report_payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="MEDUSA RI12 LOSO leverage, orthogonal affine EIV scaling & washout-recovery design for GSE134986"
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
    parser.add_argument("--extreme-deviation-log2", type=float, default=4.0)
    parser.add_argument("--noise-sd", type=float, default=0.015)
    parser.add_argument("--frontier-grid-points", type=int, default=5)
    parser.add_argument("--frontier-max-nfev", type=int, default=20)
    parser.add_argument("--hypothesis-max-nfev", type=int, default=20)
    parser.add_argument("--mc-seeds", nargs="+", type=int, default=[7, 19])
    parser.add_argument("--dt", type=float, default=0.05)
    args = parser.parse_args(argv)

    work = Path(args.workdir).resolve()
    gmt_out = Path(args.gmt_out).resolve() if args.gmt_out else (work / "reports" / "ri12_orthogonal_strata_panels.gmt")
    res = evaluate_heteroscedasticity_and_washout(
        workdir=work,
        analysis_mode=args.mode,
        bundle_zip=Path(args.bundle_zip).resolve() if args.bundle_zip else None,
        output_dir=Path(args.output_dir).resolve() if args.output_dir else None,
        report_path=Path(args.report).resolve() if args.report else None,
        gmt_out_path=gmt_out,
        fdr_threshold=args.fdr,
        lfc_threshold=args.lfc,
        min_global_mean=args.min_global_mean,
        extreme_deviation_log2=args.extreme_deviation_log2,
        noise_sd=args.noise_sd,
        frontier_grid_points=args.frontier_grid_points,
        frontier_max_nfev=args.frontier_max_nfev,
        hypothesis_max_nfev=args.hypothesis_max_nfev,
        mc_seeds=args.mc_seeds,
        dt=args.dt,
    )
    lev = res["transcriptomics_replicate_leverage"]["report"]["summary"]
    wf = res["coupled_washout_recovery_frontier"]["report"]["summary"]
    wh = res["coupled_washout_hypothesis_discrimination"]["report"]["summary"]
    print(
        json.dumps(
            {
                "schema": res["schema"],
                "integration_release": res["integration_release"],
                "report_sha256": res["report_sha256"],
                "single_replicate_dispersion_drivers": lev["single_replicate_dispersion_drivers"],
                "concordant_basal_panel_shifts": lev["concordant_basal_panel_shifts"],
                "minimum_equal_budget_11_of_11_schedule": wf["minimum_equal_budget_11_of_11_schedule"],
                "equal_budget_washout_min_ncp_gain_over_sustained": wh["equal_budget_washout_min_ncp_gain_over_sustained"],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

