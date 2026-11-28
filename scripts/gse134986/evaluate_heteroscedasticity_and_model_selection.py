#!/usr/bin/env python3
"""RI11 empirical heteroscedasticity, lfcSE EIV cross-arm scaling, and H1/H2/H3 hypothesis discrimination for GSE134986."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import shutil
import sys
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
SCRIPT_DIR = Path(__file__).resolve().parent
for candidate in (str(ROOT / "src"), str(SCRIPT_DIR)):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

import audit_concordance as ri7_audit  # noqa: E402
import discover_pathway_core as ri8_core  # noqa: E402
import ingest_empirical_audit as ri6_ingest  # noqa: E402
from medusa.transcriptomics.attenuation import ATTENUATION_ENGINE_VERSION  # noqa: E402
from medusa.transcriptomics.pipeline import parse_gmt_bytes  # noqa: E402

SCHEMA_VERSION = "medusa.gse134986.empirical_ri11_heteroscedasticity_and_model_selection.v1"
INTEGRATION_RELEASE = "4.100.0-RI11"

RI11_CONTRAST_CSVS: tuple[tuple[str, str, str, str], ...] = (
    ("control_oligomycin_vs_untreated", "CONTROL__OLIGOMYCIN", "CONTROL__UNTREATED", "supp_table_2_control_oligomycin_vs_untreated.csv"),
    ("oma1_kd_oligomycin_vs_untreated", "OMA1_KD__OLIGOMYCIN", "OMA1_KD__UNTREATED", "supp_table_5_oma1_kd_oligomycin_vs_untreated.csv"),
    ("dele1_kd_oligomycin_vs_untreated", "DELE1_KD__OLIGOMYCIN", "DELE1_KD__UNTREATED", "supp_table_6_dele1_kd_oligomycin_vs_untreated.csv"),
    ("hri_kd_oligomycin_vs_untreated", "HRI_KD__OLIGOMYCIN", "HRI_KD__UNTREATED", "supp_table_7_hri_kd_oligomycin_vs_untreated.csv"),
    ("factorial_interaction_OMA1_KD", "OMA1_KD__OLIGOMYCIN", "CONTROL__OLIGOMYCIN", "factorial_interaction_OMA1_KD.csv"),
    ("factorial_interaction_DELE1_KD", "DELE1_KD__OLIGOMYCIN", "CONTROL__OLIGOMYCIN", "factorial_interaction_DELE1_KD.csv"),
    ("factorial_interaction_HRI_KD", "HRI_KD__OLIGOMYCIN", "CONTROL__OLIGOMYCIN", "factorial_interaction_HRI_KD.csv"),
)


def _canonical_sha256(payload: Any) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).hexdigest()


def _load_valid_gene_ids(matrix_bytes: bytes) -> set[str]:
    reader = csv.DictReader(io.StringIO(matrix_bytes.decode("utf-8-sig")))
    return {(row.get("gene_id") or "").strip() for row in reader if (row.get("gene_id") or "").strip()}


def _build_lfcse_differential_payload(
    *,
    analysis_dir: Path,
    matrix_gene_ids: set[str],
    base_metadata: dict[str, Any],
    contrast_specs: tuple[tuple[str, str, str, str], ...] = RI11_CONTRAST_CSVS,
) -> tuple[bytes, dict[str, Any], set[str]]:
    """Build combined differential_results.csv preserving DESeq2 lfcSE without altering frozen RI5 bundles."""
    buf = io.StringIO()
    writer = csv.DictWriter(
        buf,
        fieldnames=["gene_id", "contrast_id", "baseMean", "log2FoldChange", "lfcSE", "stat", "pvalue", "padj"],
    )
    writer.writeheader()
    declared_specs: list[dict[str, Any]] = []
    declared_ids: set[str] = set()
    rows_written = 0

    for cid, num_cond, den_cond, filename in contrast_specs:
        fpath = analysis_dir / filename
        if not fpath.is_file():
            continue
        declared_ids.add(cid)
        declared_specs.append({
            "contrast_id": cid,
            "numerator_condition": num_cond,
            "denominator_condition": den_cond,
            "question": f"GSE134986 RI11 contrast {cid} with DESeq2 lfcSE preserved",
        })
        with fpath.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                gid = (row.get("gene_id") or "").strip()
                if gid not in matrix_gene_ids:
                    continue
                lfc_raw = (row.get("log2FoldChange") or "").strip()
                if not lfc_raw or lfc_raw.upper() in {"NA", "NAN", "NULL"}:
                    continue
                writer.writerow({
                    "gene_id": gid,
                    "contrast_id": cid,
                    "baseMean": (row.get("baseMean") or "").strip(),
                    "log2FoldChange": lfc_raw,
                    "lfcSE": (row.get("lfcSE") or "").strip(),
                    "stat": (row.get("stat") or "").strip(),
                    "pvalue": (row.get("pvalue") or "").strip(),
                    "padj": (row.get("padj") or "").strip(),
                })
                rows_written += 1

    if not declared_specs or rows_written == 0:
        raise ValueError(f"No valid differential rows found under {analysis_dir}")

    meta = dict(base_metadata)
    meta["contrasts"] = declared_specs
    meta["allow_unmatched_differential_gene_ids"] = False
    return buf.getvalue().encode("utf-8"), meta, declared_ids


def _build_ri11_scaling_gmt(
    *,
    work: Path,
    analysis_mode: str,
    base_gmt_bytes: bytes,
    fdr_threshold: float,
    lfc_threshold: float,
) -> tuple[bytes, dict[str, Any]]:
    """Construct GMT library adding GSE134986 DELE1+HRI-excluding-OMA1 and 3-KD core sets for RI11 EIV/dispersion."""
    analysis_dir = work / "analysis" / analysis_mode
    symbol_map = ri8_core._load_canonical_symbol_map(work)
    inter_oma1 = ri7_audit._load_de_table(analysis_dir / "factorial_interaction_OMA1_KD.csv")
    inter_dele1 = ri7_audit._load_de_table(analysis_dir / "factorial_interaction_DELE1_KD.csv")
    inter_hri = ri7_audit._load_de_table(analysis_dir / "factorial_interaction_HRI_KD.csv")
    ctrl_de = ri7_audit._load_de_table(analysis_dir / "supp_table_2_control_oligomycin_vs_untreated.csv")

    common = set(inter_oma1) & set(inter_dele1) & set(inter_hri)
    sig_o = ri8_core._significant_gene_set(inter_oma1, fdr_threshold=fdr_threshold, lfc_threshold=lfc_threshold) & common
    sig_d = ri8_core._significant_gene_set(inter_dele1, fdr_threshold=fdr_threshold, lfc_threshold=lfc_threshold) & common
    sig_h = ri8_core._significant_gene_set(inter_hri, fdr_threshold=fdr_threshold, lfc_threshold=lfc_threshold) & common
    sig_ctrl = ri8_core._significant_gene_set(ctrl_de, fdr_threshold=fdr_threshold, lfc_threshold=max(lfc_threshold, 1.0))

    def _to_syms(gids: set[str]) -> list[str]:
        return sorted(
            {
                symbol_map.get(gid, "").strip().upper()
                for gid in gids
                if symbol_map.get(gid, "").strip() and not symbol_map.get(gid, "").strip().upper().startswith("ENSG")
            }
        )

    derived = [
        ("RI11_CORE_3KD_INTERACTION", "Shared OMA1+DELE1+HRI significant interaction core (GSE134986)", _to_syms(sig_o & sig_d & sig_h)),
        ("RI11_DELE1_HRI_EXCLUDING_OMA1", "Significant in DELE1_KD and HRI_KD interactions but above FDR in OMA1_KD (GSE134986)", _to_syms((sig_d & sig_h) - sig_o)),
        ("RI11_CONTROL_OLIGO_SIG_LFC1", "Control oligomycin vs untreated significant genes |LFC|>=1 (GSE134986)", _to_syms(sig_ctrl)),
    ]

    existing = parse_gmt_bytes(base_gmt_bytes)
    lines: list[str] = []
    for set_id, entry in existing.items():
        if entry["genes"]:
            lines.append("\t".join([set_id, entry["description"] or set_id, *entry["genes"]]))
    counts: dict[str, int] = {}
    for set_id, desc, syms in derived:
        counts[set_id] = len(syms)
        if syms:
            lines.append("\t".join([set_id, desc, *syms]))
    return ("\n".join(lines) + "\n").encode("utf-8"), {"derived_sets": counts}


def _check_deseq2_two_group_dispersion(
    *,
    analysis_dir: Path,
    sample_manifest_bytes: bytes,
) -> dict[str, Any]:
    """Cross-check within-genotype untreated vs oligomycin replicate SD directly on DESeq2 normalized_counts tables."""
    s_rows = list(csv.DictReader(io.StringIO(sample_manifest_bytes.decode("utf-8-sig"))))
    cond_by_sample = {r["sample_id"].strip(): r["condition"].strip() for r in s_rows}
    specs = (
        ("CONTROL", "CONTROL__UNTREATED", "CONTROL__OLIGOMYCIN", "supp_table_2_control_oligomycin_vs_untreated_normalized_counts.csv"),
        ("OMA1_KD", "OMA1_KD__UNTREATED", "OMA1_KD__OLIGOMYCIN", "supp_table_5_oma1_kd_oligomycin_vs_untreated_normalized_counts.csv"),
        ("DELE1_KD", "DELE1_KD__UNTREATED", "DELE1_KD__OLIGOMYCIN", "supp_table_6_dele1_kd_oligomycin_vs_untreated_normalized_counts.csv"),
        ("HRI_KD", "HRI_KD__UNTREATED", "HRI_KD__OLIGOMYCIN", "supp_table_7_hri_kd_oligomycin_vs_untreated_normalized_counts.csv"),
    )
    out: dict[str, Any] = {}
    ctrl_untreated_sd: float | None = None
    for genotype, u_cond, o_cond, fname in specs:
        fpath = analysis_dir / fname
        if not fpath.is_file():
            continue
        with fpath.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            u_cols = [c for c in (reader.fieldnames or []) if cond_by_sample.get(c) == u_cond]
            o_cols = [c for c in (reader.fieldnames or []) if cond_by_sample.get(c) == o_cond]
            if len(u_cols) < 2 or len(o_cols) < 2:
                continue
            u_sds: list[float] = []
            o_sds: list[float] = []
            for row in reader:
                u_vals = [float(row[c]) for c in u_cols]
                o_vals = [float(row[c]) for c in o_cols]
                if np.mean(u_vals + o_vals) < 20.0:
                    continue
                u_sds.append(float(np.std(np.log2(np.asarray(u_vals) + 1.0), ddof=1)))
                o_sds.append(float(np.std(np.log2(np.asarray(o_vals) + 1.0), ddof=1)))
        if u_sds and o_sds:
            u_med = float(np.median(u_sds))
            o_med = float(np.median(o_sds))
            if genotype == "CONTROL":
                ctrl_untreated_sd = u_med
            out[genotype] = {
                "expressed_gene_count": len(u_sds),
                "untreated_median_log2_sd": round(u_med, 6),
                "oligomycin_median_log2_sd": round(o_med, 6),
                "untreated_vs_oligomycin_var_ratio": round((u_med / max(o_med, 1e-12)) ** 2, 4),
            }
    if ctrl_untreated_sd and ctrl_untreated_sd > 1e-12:
        for item in out.values():
            item["untreated_var_ratio_vs_control_untreated"] = round(
                (item["untreated_median_log2_sd"] / ctrl_untreated_sd) ** 2, 4
            )
    return out


def evaluate_heteroscedasticity_and_model_selection(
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
    frontier_grid_points: int = 5,
    frontier_max_nfev: int = 20,
    hypothesis_max_nfev: int = 20,
    mc_seeds: list[int] | None = None,
    duration: float = 5.0,
    dt: float = 0.05,
) -> dict[str, Any]:
    """Run live end-to-end RI11 transcriptomics heteroscedasticity/EIV scaling and biological model selection audits."""
    work = workdir.resolve()
    mode_dir = work / "analysis" / analysis_mode
    resolved_zip = (bundle_zip or (work / "api_bundles" / "GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip")).resolve()
    bundle_files = ri6_ingest._read_bundle_zip(resolved_zip)
    base_metadata = json.loads(bundle_files["metadata.json"].decode("utf-8"))
    dataset_id = str(base_metadata["dataset_id"])

    matrix_genes = _load_valid_gene_ids(bundle_files["expression_matrix.csv"])
    diff_bytes, ri11_meta, _declared = _build_lfcse_differential_payload(
        analysis_dir=mode_dir,
        matrix_gene_ids=matrix_genes,
        base_metadata=base_metadata,
    )
    ri11_meta["analysis_id"] = f"{base_metadata['analysis_id']}-RI11"
    ri11_meta["reference_condition"] = "CONTROL__UNTREATED"

    gmt_bytes, gmt_summary = _build_ri11_scaling_gmt(
        work=work,
        analysis_mode=analysis_mode,
        base_gmt_bytes=bundle_files["gene_sets.gmt"],
        fdr_threshold=fdr_threshold,
        lfc_threshold=lfc_threshold,
    )
    if gmt_out_path is not None:
        gmt_out_path.parent.mkdir(parents=True, exist_ok=True)
        gmt_out_path.write_bytes(gmt_bytes)

    deseq2_crosscheck = _check_deseq2_two_group_dispersion(
        analysis_dir=mode_dir,
        sample_manifest_bytes=bundle_files["sample_manifest.csv"],
    )

    iso_root = (output_dir or (work / "logs" / "ri11_isolated_runtime")).resolve()
    iso_root.mkdir(parents=True, exist_ok=True)
    db_path = iso_root / "ri11_isolated.db"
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
        "condition": "GSE134986 RI11 heteroscedasticity, EIV scaling, joint frontier and H1/H2/H3 discrimination",
    }
    base_inputs = {
        "environmental_stress": 0.80,
        "precursor_load": 0.45,
        "protein_synthesis_load": 0.40,
    }
    resolved_seeds = [7, 19] if mc_seeds is None else list(mc_seeds)

    with ri8_core._ri8_isolated_client(db_path, storage_dir) as client:
        tx_status = client.get("/biology/transcriptomics").json()
        bio_status = client.get("/biology/integrated-models").json()

        ds_resp = client.post(
            "/datasets",
            json={
                "dataset_id": dataset_id,
                "name": "GSE134986 HEK293T OMA1-DELE1-HRI RNA-seq (RI11)",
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
            data={"metadata_json": json.dumps(ri11_meta), "ora_all_contrasts": "true"},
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

        disp_resp = client.post(
            "/biology/transcriptomics/replicate-dispersion",
            json={
                "audit_id": "TXV-GSE134986-RI11",
                "analysis_id": analysis_id,
                "reference_condition": "CONTROL__UNTREATED",
                "min_global_mean": min_global_mean,
                "heteroscedastic_variance_ratio_threshold": 1.5,
                "include_uploaded_gene_sets": True,
            },
        )
        if disp_resp.status_code != 201:
            raise RuntimeError(f"Replicate dispersion endpoint failed: {disp_resp.status_code} {disp_resp.text}")
        disp_body = disp_resp.json()
        disp_get = client.get(f"/biology/transcriptomics/audits/{disp_body['audit_id']}").json()

        scale_resp = client.post(
            "/biology/transcriptomics/effect-scaling",
            json={
                "audit_id": "TXS-GSE134986-RI11",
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
                "fdr_threshold": fdr_threshold,
                "absolute_log2_fold_change_threshold": lfc_threshold,
                "include_uploaded_gene_sets": True,
            },
        )
        if scale_resp.status_code != 201:
            raise RuntimeError(f"Effect scaling endpoint failed: {scale_resp.status_code} {scale_resp.text}")
        scale_body = scale_resp.json()
        scale_get = client.get(f"/biology/transcriptomics/audits/{scale_body['audit_id']}").json()

        frontier_resp = client.post(
            "/biology/models/coupled-mqc-mtupr/joint-nuisance-frontier",
            json={
                "run_id": "BIO-RI11-GSE134986-FRONTIER",
                "data_scope": "synthetic_only",
                "context": base_context,
                "inputs": base_inputs,
                "noise_sd": noise_sd,
                "rel_se_threshold": 0.25,
                "run_nonlinear_profiles": True,
                "grid_points": frontier_grid_points,
                "max_nfev": frontier_max_nfev,
                "duration": duration,
                "dt": dt,
            },
        )
        if frontier_resp.status_code != 201:
            raise RuntimeError(f"Joint nuisance frontier endpoint failed: {frontier_resp.status_code} {frontier_resp.text}")
        frontier_body = frontier_resp.json()
        frontier_lineage = client.get(f"/biology/runs/{frontier_body['run_id']}/lineage").json()

        hyp_resp = client.post(
            "/biology/models/coupled-mqc-mtupr/hypothesis-discrimination",
            json={
                "run_id": "BIO-RI11-GSE134986-HYPDISC",
                "data_scope": "synthetic_only",
                "context": base_context,
                "inputs": base_inputs,
                "noise_sd": noise_sd,
                "mc_seeds": resolved_seeds,
                "max_nfev": hypothesis_max_nfev,
                "duration": duration,
                "dt": dt,
            },
        )
        if hyp_resp.status_code != 201:
            raise RuntimeError(f"Hypothesis discrimination endpoint failed: {hyp_resp.status_code} {hyp_resp.text}")
        hyp_body = hyp_resp.json()
        hyp_lineage = client.get(f"/biology/runs/{hyp_body['run_id']}/lineage").json()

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
            "supports_replicate_dispersion_audit": tx_status.get("supports_replicate_dispersion_audit"),
            "supports_cross_arm_effect_scaling_audit": tx_status.get("supports_cross_arm_effect_scaling_audit"),
            "integrated_models_latest_extension": bio_status.get("latest_extension"),
            "supports_joint_nuisance_frontier": bio_status.get("supports_joint_nuisance_frontier"),
            "supports_hypothesis_discrimination": bio_status.get("supports_hypothesis_discrimination"),
        },
        "transcriptomics_replicate_dispersion": {
            "audit_id": disp_body["audit_id"],
            "audit_digest": disp_body["audit_digest"],
            "audit_digest_valid": disp_get["audit_digest_valid"],
            "report": disp_body["report"]["replicate_dispersion"],
            "deseq2_within_genotype_crosscheck": deseq2_crosscheck,
        },
        "transcriptomics_cross_arm_effect_scaling": {
            "audit_id": scale_body["audit_id"],
            "audit_digest": scale_body["audit_digest"],
            "audit_digest_valid": scale_get["audit_digest_valid"],
            "report": scale_body["report"]["effect_scaling"],
        },
        "coupled_joint_nuisance_frontier": {
            "run_id": frontier_body["run_id"],
            "run_digest": frontier_body["run_digest"],
            "digest_valid": frontier_body["digest_valid"],
            "lineage_valid": frontier_lineage["linkage_manifest_valid"],
            "report": frontier_body["joint_nuisance_frontier"],
        },
        "coupled_hypothesis_discrimination": {
            "run_id": hyp_body["run_id"],
            "run_digest": hyp_body["run_digest"],
            "digest_valid": hyp_body["digest_valid"],
            "lineage_valid": hyp_lineage["linkage_manifest_valid"],
            "report": hyp_body["hypothesis_discrimination"],
        },
        "scientific_scope": {
            "statistics_computed_by_medusa": False,
            "parameter_calibration_performed": False,
            "mechanistic_validation_claimed": False,
            "clinical_use_authorized": False,
            "simulated_outputs_are_not_measurements": True,
        },
    }
    report_payload["report_sha256"] = _canonical_sha256(report_payload)

    resolved_report = (
        report_path or (work / "reports" / "empirical_ri11_heteroscedasticity_and_model_selection.json")
    ).resolve()
    resolved_report.parent.mkdir(parents=True, exist_ok=True)
    resolved_report.write_text(json.dumps(report_payload, indent=2, sort_keys=True), encoding="utf-8")
    return report_payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="MEDUSA RI11 empirical heteroscedasticity, lfcSE EIV scaling & H1/H2/H3 discrimination for GSE134986"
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
    parser.add_argument("--frontier-grid-points", type=int, default=5)
    parser.add_argument("--frontier-max-nfev", type=int, default=20)
    parser.add_argument("--hypothesis-max-nfev", type=int, default=20)
    parser.add_argument("--mc-seeds", nargs="+", type=int, default=[7, 19])
    parser.add_argument("--duration", type=float, default=5.0)
    parser.add_argument("--dt", type=float, default=0.05)
    args = parser.parse_args(argv)

    work = Path(args.workdir).resolve()
    gmt_out = Path(args.gmt_out).resolve() if args.gmt_out else (work / "reports" / "ri11_scaling_panels.gmt")
    res = evaluate_heteroscedasticity_and_model_selection(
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
        frontier_grid_points=args.frontier_grid_points,
        frontier_max_nfev=args.frontier_max_nfev,
        hypothesis_max_nfev=args.hypothesis_max_nfev,
        mc_seeds=args.mc_seeds,
        duration=args.duration,
        dt=args.dt,
    )
    disp = res["transcriptomics_replicate_dispersion"]["report"]
    frontier = res["coupled_joint_nuisance_frontier"]["report"]
    hyp = res["coupled_hypothesis_discrimination"]["report"]
    print(
        json.dumps(
            {
                "schema": res["schema"],
                "integration_release": res["integration_release"],
                "report_sha256": res["report_sha256"],
                "max_variance_ratio_condition": disp["max_variance_ratio_condition"],
                "max_median_variance_ratio_vs_reference": disp["max_median_variance_ratio_vs_reference"],
                "elevated_dispersion_conditions": disp["elevated_dispersion_conditions"],
                "homogeneous_partial_attenuation_count": len(
                    res["transcriptomics_cross_arm_effect_scaling"]["report"]["summary"]["homogeneous_partial_attenuation_findings"]
                ),
                "recommended_frontier_unlock": frontier["recommended_frontier_unlock"],
                "recommended_discrimination_design": hyp["recommended_discrimination_design"],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

