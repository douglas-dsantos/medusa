#!/usr/bin/env python3
"""RI9 GMT-backed confounder-specificity audit, multi-dose design optimization, and noise sweep for GSE134986."""

from __future__ import annotations

import argparse
import hashlib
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
import ingest_empirical_audit as ri6_ingest  # noqa: E402
from medusa.transcriptomics.pipeline import parse_gmt_bytes  # noqa: E402

SCHEMA_VERSION = "medusa.gse134986.empirical_ri9_specificity_and_design.v1"
INTEGRATION_RELEASE = "4.98.0-RI9"


def _build_specificity_gmt(
    *,
    work: Path,
    analysis_mode: str,
    base_gmt_bytes: bytes,
    fdr_threshold: float,
    lfc_threshold: float,
) -> tuple[bytes, dict[str, Any]]:
    """Derive empirical 3-KD core & DOX-specificity gene sets from DESeq2 factorial tables."""
    analysis_dir = work / "analysis" / analysis_mode
    symbol_map = ri8_core._load_canonical_symbol_map(work)
    inter_oma1 = ri7_audit._load_de_table(analysis_dir / "factorial_interaction_OMA1_KD.csv")
    inter_dele1 = ri7_audit._load_de_table(analysis_dir / "factorial_interaction_DELE1_KD.csv")
    inter_hri = ri7_audit._load_de_table(analysis_dir / "factorial_interaction_HRI_KD.csv")
    base_oligo = ri7_audit._load_de_table(analysis_dir / "supp_table_2_control_oligomycin_vs_untreated.csv")
    dox_de = ri7_audit._load_de_table(analysis_dir / "supp_table_1_dox50_vs_dox0.csv")

    common_inter = set(inter_oma1) & set(inter_dele1) & set(inter_hri)
    sig_oma1 = ri8_core._significant_gene_set(inter_oma1, fdr_threshold=fdr_threshold, lfc_threshold=lfc_threshold) & common_inter
    sig_dele1 = ri8_core._significant_gene_set(inter_dele1, fdr_threshold=fdr_threshold, lfc_threshold=lfc_threshold) & common_inter
    sig_hri = ri8_core._significant_gene_set(inter_hri, fdr_threshold=fdr_threshold, lfc_threshold=lfc_threshold) & common_inter
    sig_dox = ri8_core._significant_gene_set(dox_de, fdr_threshold=fdr_threshold, lfc_threshold=lfc_threshold)

    shared_all = sig_oma1 & sig_dele1 & sig_hri
    dox_tested = set(dox_de)

    def _to_symbols(gids: set[str]) -> list[str]:
        syms = {symbol_map.get(gid, "").strip().upper() for gid in gids}
        return sorted(s for s in syms if s and not s.startswith("ENSG"))

    core_induced_ids: set[str] = set()
    core_repressed_ids: set[str] = set()
    for gid in shared_all:
        b_row = base_oligo.get(gid)
        direction = ri8_core._classify_core_direction(
            base_lfc=b_row["log2FoldChange"] if b_row else None,
            oma1_lfc=float(inter_oma1[gid]["log2FoldChange"]),
            dele1_lfc=float(inter_dele1[gid]["log2FoldChange"]),
            hri_lfc=float(inter_hri[gid]["log2FoldChange"]),
        )
        if direction == "baseline_induced_attenuated":
            core_induced_ids.add(gid)
        elif direction == "baseline_repressed_buffered":
            core_repressed_ids.add(gid)

    dox_shared_ids = shared_all & sig_dox
    dox_indep_ids = (shared_all & dox_tested) - sig_dox

    derived_defs: list[tuple[str, str, list[str]]] = [
        (
            "OMA1_DELE1_HRI_CORE_ALL",
            "Empirically derived OMA1 x DELE1 x HRI shared factorial interaction core (GSE134986)",
            _to_symbols(shared_all),
        ),
        (
            "OMA1_DELE1_HRI_CORE_INDUCED",
            "Oligomycin-induced & attenuated OMA1-DELE1-HRI core genes (GSE134986)",
            _to_symbols(core_induced_ids),
        ),
        (
            "OMA1_DELE1_HRI_CORE_REPRESSED",
            "Oligomycin-repressed & buffered OMA1-DELE1-HRI core genes (GSE134986)",
            _to_symbols(core_repressed_ids),
        ),
        (
            "OMA1_DELE1_HRI_DOX_SHARED",
            "OMA1-DELE1-HRI core genes shared with DOX response (GSE134986)",
            _to_symbols(dox_shared_ids),
        ),
        (
            "OMA1_DELE1_HRI_DOX_INDEPENDENT",
            "OMA1-DELE1-HRI core genes not significantly altered under DOX confounder (GSE134986)",
            _to_symbols(dox_indep_ids),
        ),
        (
            "OMA1_DELE1_HRI_DOX_INDEP_REPRESSED",
            "DOX-independent oligomycin-repressed OMA1-DELE1-HRI core genes (GSE134986)",
            _to_symbols(dox_indep_ids & core_repressed_ids),
        ),
        (
            "OMA1_ONLY_INTERACTION",
            "Genes significant only in OMA1_KD interaction contrast (GSE134986)",
            _to_symbols(sig_oma1 - sig_dele1 - sig_hri),
        ),
        (
            "DELE1_ONLY_INTERACTION",
            "Genes significant only in DELE1_KD interaction contrast (GSE134986)",
            _to_symbols(sig_dele1 - sig_oma1 - sig_hri),
        ),
        (
            "HRI_ONLY_INTERACTION",
            "Genes significant only in HRI_KD interaction contrast (GSE134986)",
            _to_symbols(sig_hri - sig_oma1 - sig_dele1),
        ),
    ]

    existing = parse_gmt_bytes(base_gmt_bytes)
    lines: list[str] = []
    preserved_names: list[str] = []
    for set_name, entry in existing.items():
        if entry["genes"]:
            desc = entry["description"] or set_name
            lines.append("\t".join([set_name, desc, *entry["genes"]]))
            preserved_names.append(set_name)

    added_summary: dict[str, dict[str, Any]] = {}
    for set_name, desc, genes in derived_defs:
        if set_name in existing or not genes:
            continue
        lines.append("\t".join([set_name, desc, *genes]))
        added_summary[set_name] = {
            "description": desc,
            "gene_count": len(genes),
            "genes": genes,
        }

    gmt_bytes = ("\n".join(lines) + "\n").encode("utf-8")
    return gmt_bytes, {
        "preserved_ri5_sets": preserved_names,
        "derived_ri9_sets": added_summary,
        "gmt_sha256": hashlib.sha256(gmt_bytes).hexdigest(),
    }


def _summarize_ora_for_derived_sets(
    ora_report: dict[str, Any],
    derived_names: set[str],
) -> dict[str, dict[str, Any]]:
    by_contrast: dict[str, Any] = {}
    contrast_results = ora_report.get("contrast_results", {})
    for contrast_id, c_data in contrast_results.items():
        hits = {}
        for row in c_data.get("results", []):
            gs_name = row.get("gene_set_id")
            if gs_name in derived_names:
                hits[gs_name] = {
                    "overlap_count": row.get("overlap_count"),
                    "gene_set_size": row.get("gene_set_size"),
                    "pvalue": row.get("pvalue"),
                    "padj": row.get("padj"),
                    "odds_ratio": row.get("odds_ratio"),
                }
        if hits:
            by_contrast[contrast_id] = hits
    return by_contrast


def evaluate_specificity_and_design(
    *,
    workdir: Path,
    analysis_mode: str = "historical-strict",
    bundle_zip: Path | None = None,
    output_dir: Path | None = None,
    report_path: Path | None = None,
    gmt_out_path: Path | None = None,
    fdr_threshold: float = 0.05,
    lfc_threshold: float = 0.0,
    target_parameters: list[str] | None = None,
    nuisance_parameters: list[str] | None = None,
    noise_sd: float = 0.015,
    noise_sd_levels: list[float] | None = None,
    relative_span: float = 0.65,
    grid_points: int = 7,
    max_nfev: int = 30,
    duration: float = 10.0,
    dt: float = 0.05,
    max_output_points: int = 201,
) -> dict[str, Any]:
    """Run live RI9 GMT + confounder specificity audit and multi-dose/noise design optimization."""
    work = workdir.resolve()
    bundle_path = (bundle_zip or (work / "api_bundles" / "GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip")).resolve()
    bundle_files = ri6_ingest._read_bundle_zip(bundle_path)
    metadata = json.loads(bundle_files["metadata.json"].decode("utf-8"))
    dataset_id = metadata["dataset_id"]
    declared_contrasts = {c["contrast_id"] for c in metadata.get("contrasts", [])}

    gmt_bytes, gmt_summary = _build_specificity_gmt(
        work=work,
        analysis_mode=analysis_mode,
        base_gmt_bytes=bundle_files["gene_sets.gmt"],
        fdr_threshold=fdr_threshold,
        lfc_threshold=lfc_threshold,
    )
    resolved_gmt_out = (gmt_out_path or (work / "reports" / "ri9_specificity_panels.gmt")).resolve()
    resolved_gmt_out.parent.mkdir(parents=True, exist_ok=True)
    resolved_gmt_out.write_bytes(gmt_bytes)

    root_dir = (output_dir or (work / "api_ingest")).resolve()
    root_dir.mkdir(parents=True, exist_ok=True)
    db_path = root_dir / "medusa_ri9_design.sqlite"
    storage_dir = root_dir / "transcriptomics_storage_ri9"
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
        "condition": "GSE134986 RI9 multi-dose design optimization and noise sweep",
    }
    base_inputs = {
        "environmental_stress": 0.80,
        "precursor_load": 0.45,
        "protein_synthesis_load": 0.40,
    }
    scenarios = [{"label": "baseline_stress", "modifiers": {}}] + [
        {"label": f"{spec['perturbation']}_probe", "modifiers": spec["modifiers"]}
        for spec in ri6_ingest.PERTURBATION_PROBE_SPECS
    ]

    confounder_id = "control_dox50_vs_dox0" if "control_dox50_vs_dox0" in declared_contrasts else None

    with ri8_core._ri8_isolated_client(db_path, storage_dir) as client:
        tx_status = client.get("/biology/transcriptomics").json()
        bio_status = client.get("/biology/integrated-models").json()

        ds_resp = client.post(
            "/datasets",
            json={
                "dataset_id": dataset_id,
                "name": "GSE134986 HEK293T OMA1-DELE1-HRI RNA-seq (RI9)",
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
            data={"metadata_json": json.dumps(metadata), "ora_all_contrasts": "true"},
            files={
                "sample_manifest_file": ("sample_manifest.csv", bundle_files["sample_manifest.csv"], "text/csv"),
                "expression_matrix_file": ("expression_matrix.csv", bundle_files["expression_matrix.csv"], "text/csv"),
                "differential_results_file": ("differential_results.csv", bundle_files["differential_results.csv"], "text/csv"),
                "gene_sets_file": ("gene_sets.gmt", gmt_bytes, "text/plain"),
            },
        )
        if upload_resp.status_code != 201:
            raise RuntimeError(f"Transcriptomics upload failed: {upload_resp.status_code} {upload_resp.text}")
        upload_body = upload_resp.json()
        analysis_id = upload_body["analysis_id"]
        ora_summary = _summarize_ora_for_derived_sets(
            upload_body.get("results", {}).get("ora", {}),
            set(gmt_summary["derived_ri9_sets"]),
        )

        specificity_audits: dict[str, Any] = {}
        for spec in ri6_ingest.PERTURBATION_PROBE_SPECS:
            if spec["perturbed_contrast_id"] not in declared_contrasts:
                continue
            summary = ri6_ingest._run_probe_and_audit(
                client,
                analysis_id=analysis_id,
                declared_contrasts=declared_contrasts,
                spec=spec,
                fdr_threshold=fdr_threshold,
                include_uploaded_gene_sets=True,
                confounder_contrast_id=confounder_id,
                audit_id_suffix="-RI9",
            )
            full_audit = client.get(f"/biology/transcriptomics/audits/{summary['audit_id']}").json()
            atten_summary = full_audit["report"]["attenuation_summary"]
            specificity_audits[spec["perturbation"]] = {
                "audit_id": summary["audit_id"],
                "audit_digest": summary["audit_digest"],
                "audit_digest_valid": summary["audit_digest_valid"],
                "confounder_contrast_id": atten_summary.get("confounder_contrast_id"),
                "confounder_specificity": atten_summary.get("confounder_specificity"),
                "proxy_check_summary": summary["proxy_check_summary"],
                "panels": {
                    p["signature_id"]: {
                        "panel_source": p.get("panel_source"),
                        "matched_gene_count": p.get("matched_gene_count"),
                        "classification": p.get("classification"),
                        "coherence_classification": p.get("coherence_classification"),
                        "directional_attenuation_fraction": p.get("directional_attenuation_fraction"),
                        "mean_baseline_log2fc": p.get("mean_baseline_log2fc"),
                        "mean_perturbed_log2fc": p.get("mean_perturbed_log2fc"),
                        "confounder_overlap": p.get("confounder_overlap"),
                    }
                    for p in atten_summary.get("panels", [])
                },
            }

        design_payload: dict[str, Any] = {
            "run_id": "BIO-GSE134986-RI9-DESIGN-OPT",
            "data_scope": "synthetic_only",
            "context": base_context,
            "inputs": base_inputs,
            "perturbation_scenarios": scenarios,
            "noise_sd": noise_sd,
            "relative_span": relative_span,
            "grid_points": grid_points,
            "max_nfev": max_nfev,
            "duration": duration,
            "dt": dt,
            "max_output_points": max_output_points,
        }
        if target_parameters is not None:
            design_payload["target_parameters"] = target_parameters
        if nuisance_parameters is not None:
            design_payload["nuisance_parameters"] = nuisance_parameters

        design_resp = client.post("/biology/models/coupled-mqc-mtupr/design-optimization", json=design_payload)
        if design_resp.status_code != 201:
            raise RuntimeError(f"Design optimization failed: {design_resp.status_code} {design_resp.text}")
        design_body = design_resp.json()
        design_lineage = client.get("/biology/runs/BIO-GSE134986-RI9-DESIGN-OPT/lineage").json()

        sweep_payload: dict[str, Any] = {
            "run_id": "BIO-GSE134986-RI9-NOISE-SWEEP",
            "data_scope": "synthetic_only",
            "context": base_context,
            "inputs": base_inputs,
            "perturbation_scenarios": scenarios,
            "relative_span": relative_span,
            "grid_points": grid_points,
            "max_nfev": max_nfev,
            "duration": duration,
            "dt": dt,
            "max_output_points": max_output_points,
        }
        if target_parameters is not None:
            sweep_payload["target_parameters"] = target_parameters
        if nuisance_parameters is not None:
            sweep_payload["nuisance_parameters"] = nuisance_parameters
        if noise_sd_levels is not None:
            sweep_payload["noise_sd_levels"] = noise_sd_levels

        sweep_resp = client.post("/biology/models/coupled-mqc-mtupr/noise-breakdown-sweep", json=sweep_payload)
        if sweep_resp.status_code != 201:
            raise RuntimeError(f"Noise sweep failed: {sweep_resp.status_code} {sweep_resp.text}")
        sweep_body = sweep_resp.json()
        sweep_lineage = client.get("/biology/runs/BIO-GSE134986-RI9-NOISE-SWEEP/lineage").json()

    report: dict[str, Any] = {
        "schema": SCHEMA_VERSION,
        "integration_release": INTEGRATION_RELEASE,
        "study": "GSE134986",
        "analysis_mode": analysis_mode,
        "bundle_zip": str(bundle_path),
        "bundle_sha256": ri6_ingest._sha256_file(bundle_path),
        "derived_gmt_path": str(resolved_gmt_out),
        "derived_gmt_summary": gmt_summary,
        "live_ri9_api_audit": {
            "isolated_sqlite_db": str(db_path),
            "api_catalog_extensions": {
                "transcriptomics_latest_extension": tx_status.get("latest_extension"),
                "supports_uploaded_gmt_attenuation_panels": tx_status.get("supports_uploaded_gmt_attenuation_panels"),
                "supports_confounder_specificity_audit": tx_status.get("supports_confounder_specificity_audit"),
                "integrated_models_latest_extension": bio_status.get("latest_extension"),
                "supports_design_optimization": bio_status.get("supports_design_optimization"),
                "supports_noise_breakdown_sweep": bio_status.get("supports_noise_breakdown_sweep"),
            },
            "transcriptomics_analysis_id": analysis_id,
            "derived_set_ora_enrichment": ora_summary,
            "specificity_audits": specificity_audits,
            "design_optimization_run": {
                "run_id": design_body["run_id"],
                "integration_release": design_body["integration_release"],
                "run_digest": design_body["run_digest"],
                "digest_valid": design_body["digest_valid"],
                "linkage_manifest_valid": design_lineage.get("linkage_manifest_valid"),
                "design_optimization": design_body["design_optimization"],
            },
            "noise_breakdown_sweep_run": {
                "run_id": sweep_body["run_id"],
                "integration_release": sweep_body["integration_release"],
                "run_digest": sweep_body["run_digest"],
                "digest_valid": sweep_body["digest_valid"],
                "linkage_manifest_valid": sweep_lineage.get("linkage_manifest_valid"),
                "noise_breakdown_sweep": sweep_body["noise_breakdown_sweep"],
            },
        },
        "calibration_gate": {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": "RI9 quantifies transcript confounder specificity and in silico dose/noise design bounds only; empirical calibration remains blocked.",
        },
        "scientific_scope": {
            "statistics_computed_by_medusa": False,
            "parameter_calibration_performed": False,
            "mechanistic_validation_claimed": False,
            "clinical_use_authorized": False,
        },
    }
    basis = json.dumps(report, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    report["report_sha256"] = hashlib.sha256(basis).hexdigest()

    out_path = (report_path or (work / "reports" / "empirical_ri9_specificity_and_design.json")).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Run RI9 GSE134986 specificity audit and experimental design optimization")
    parser.add_argument("--workdir", default="data/GSE134986")
    parser.add_argument("--mode", choices=["historical-strict", "modern-reanalysis"], default="historical-strict")
    parser.add_argument("--bundle-zip", default=None)
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--report", default=None)
    parser.add_argument("--gmt-out", default=None)
    parser.add_argument("--fdr", type=float, default=0.05)
    parser.add_argument("--lfc", type=float, default=0.0)
    parser.add_argument("--target-parameters", nargs="+", default=None)
    parser.add_argument("--noise-sd", type=float, default=0.015)
    parser.add_argument("--noise-levels", nargs="+", type=float, default=None)
    parser.add_argument("--relative-span", type=float, default=0.65)
    parser.add_argument("--grid-points", type=int, default=7)
    parser.add_argument("--max-nfev", type=int, default=30)
    parser.add_argument("--duration", type=float, default=10.0)
    parser.add_argument("--dt", type=float, default=0.05)
    args = parser.parse_args()

    result = evaluate_specificity_and_design(
        workdir=Path(args.workdir),
        analysis_mode=args.mode,
        bundle_zip=Path(args.bundle_zip) if args.bundle_zip else None,
        output_dir=Path(args.output_dir) if args.output_dir else None,
        report_path=Path(args.report) if args.report else None,
        gmt_out_path=Path(args.gmt_out) if args.gmt_out else None,
        fdr_threshold=args.fdr,
        lfc_threshold=args.lfc,
        target_parameters=args.target_parameters,
        nuisance_parameters=args.target_parameters,
        noise_sd=args.noise_sd,
        noise_sd_levels=args.noise_levels,
        relative_span=args.relative_span,
        grid_points=args.grid_points,
        max_nfev=args.max_nfev,
        duration=args.duration,
        dt=args.dt,
    )
    print(json.dumps(result["derived_gmt_summary"]["derived_ri9_sets"], indent=2))
    print(json.dumps(result["live_ri9_api_audit"]["design_optimization_run"]["design_optimization"]["multi_stress_practical_identifiability"]["comparative_summary"], indent=2))


if __name__ == "__main__":
    main()
