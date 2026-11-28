#!/usr/bin/env python3
"""RI10 basal-vs-stress epistasis decomposition, minimal assay budget, and mode discriminability for GSE134986."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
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
import build_api_bundles as ri5_bundles  # noqa: E402
import discover_pathway_core as ri8_core  # noqa: E402
import evaluate_specificity_and_design as ri9_design  # noqa: E402
import ingest_empirical_audit as ri6_ingest  # noqa: E402
from medusa.transcriptomics.pipeline import parse_gmt_bytes  # noqa: E402

SCHEMA_VERSION = "medusa.gse134986.empirical_ri10_basal_epistasis_and_budget.v1"
INTEGRATION_RELEASE = "4.99.0-RI10"


def _augment_bundle_with_basal_contrasts(
    *,
    work: Path,
    analysis_mode: str,
    bundle_files: dict[str, bytes],
    metadata: dict[str, Any],
) -> tuple[bytes, dict[str, Any], list[str]]:
    """Append basal untreated KD vs control contrasts from DESeq2 CSVs to an in-memory bundle."""
    analysis_dir = work / "analysis" / analysis_mode
    symbol_map = ri8_core._load_canonical_symbol_map(work)
    existing_ids = {c["contrast_id"] for c in metadata.get("contrasts", [])}

    diff_text = bundle_files["differential_results.csv"].decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(diff_text))
    fieldnames = list(reader.fieldnames or ["gene_id", "gene_symbol", "contrast_id", "log2FoldChange", "pvalue", "padj"])
    rows = list(reader)

    new_metadata = json.loads(json.dumps(metadata))
    new_metadata["analysis_id"] = f"TX-GSE134986-RI10-BASAL-{analysis_mode.upper().replace('-', '_')}"
    added_contrasts: list[str] = []

    for spec in ri5_bundles.FACTORIAL_BASELINE_SPECS:
        cid = spec["contrast_id"]
        csv_path = analysis_dir / spec["computed"]
        if cid in existing_ids or not csv_path.is_file():
            continue
        extra_rows = ri5_bundles._collect_annotated_contrast_rows(csv_path, cid, symbol_map)
        if not extra_rows:
            continue
        rows.extend(extra_rows)
        new_metadata["contrasts"].append({
            "contrast_id": cid,
            "numerator_condition": spec["numerator"],
            "denominator_condition": spec["denominator"],
            "question": spec["question"],
        })
        existing_ids.add(cid)
        added_contrasts.append(cid)

    out_buf = io.StringIO()
    writer = csv.DictWriter(out_buf, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return out_buf.getvalue().encode("utf-8"), new_metadata, added_contrasts


def _build_ri10_epistasis_gmt(
    *,
    work: Path,
    analysis_mode: str,
    base_gmt_bytes: bytes,
    fdr_threshold: float,
    lfc_threshold: float,
) -> tuple[bytes, dict[str, Any]]:
    """Build combined RI9 specificity + RI10 basal-vs-stress epistasis GMT."""
    ri9_gmt_bytes, ri9_summary = ri9_design._build_specificity_gmt(
        work=work,
        analysis_mode=analysis_mode,
        base_gmt_bytes=base_gmt_bytes,
        fdr_threshold=fdr_threshold,
        lfc_threshold=lfc_threshold,
    )
    analysis_dir = work / "analysis" / analysis_mode
    symbol_map = ri8_core._load_canonical_symbol_map(work)

    base_oligo = ri7_audit._load_de_table(analysis_dir / "supp_table_2_control_oligomycin_vs_untreated.csv")
    inter_oma1 = ri7_audit._load_de_table(analysis_dir / "factorial_interaction_OMA1_KD.csv")
    inter_dele1 = ri7_audit._load_de_table(analysis_dir / "factorial_interaction_DELE1_KD.csv")
    inter_hri = ri7_audit._load_de_table(analysis_dir / "factorial_interaction_HRI_KD.csv")

    basal_tables: dict[str, dict[str, dict[str, float | None]]] = {}
    for kd, fname in (
        ("OMA1_KD", "factorial_baseline_OMA1_KD_vs_control.csv"),
        ("DELE1_KD", "factorial_baseline_DELE1_KD_vs_control.csv"),
        ("HRI_KD", "factorial_baseline_HRI_KD_vs_control.csv"),
    ):
        fpath = analysis_dir / fname
        if fpath.is_file():
            basal_tables[kd] = ri7_audit._load_de_table(fpath)

    common = set(base_oligo) & set(inter_oma1) & set(inter_dele1) & set(inter_hri)
    for tbl in basal_tables.values():
        common &= set(tbl)

    sig_base = ri8_core._significant_gene_set(base_oligo, fdr_threshold=fdr_threshold, lfc_threshold=lfc_threshold) & common
    sig_oma1 = ri8_core._significant_gene_set(inter_oma1, fdr_threshold=fdr_threshold, lfc_threshold=lfc_threshold) & common
    sig_dele1 = ri8_core._significant_gene_set(inter_dele1, fdr_threshold=fdr_threshold, lfc_threshold=lfc_threshold) & common
    sig_hri = ri8_core._significant_gene_set(inter_hri, fdr_threshold=fdr_threshold, lfc_threshold=lfc_threshold) & common
    core_3kd = sig_oma1 & sig_dele1 & sig_hri

    sig_basal = {
        kd: ri8_core._significant_gene_set(tbl, fdr_threshold=fdr_threshold, lfc_threshold=lfc_threshold) & common
        for kd, tbl in basal_tables.items()
    }
    dele1_basal = sig_basal.get("DELE1_KD", set())
    any_kd_basal = set().union(*sig_basal.values()) if sig_basal else set()

    def _to_symbols(gids: set[str]) -> list[str]:
        syms = {symbol_map.get(gid, "").strip().upper() for gid in gids}
        return sorted(s for s in syms if s and not s.startswith("ENSG"))

    derived_ri10_defs = [
        (
            "DELE1_HRI_NON_OMA1_OVERLAP",
            "Genes FDR-significant in DELE1_KD and HRI_KD interaction contrasts but above FDR cutoff in OMA1_KD (GSE134986)",
            _to_symbols((sig_dele1 & sig_hri) - sig_oma1),
        ),
        (
            "DELE1_BASAL_KNOCKDOWN_REMODELED",
            "Genes significantly shifted in unstressed untreated DELE1_KD vs control (GSE134986)",
            _to_symbols(dele1_basal),
        ),
        (
            "DELE1_BASAL_AND_INTERACTION_PRESHIFTED",
            "DELE1_KD interaction genes also basally shifted in unstressed DELE1_KD (GSE134986)",
            _to_symbols(sig_dele1 & dele1_basal),
        ),
        (
            "DELE1_DE_NOVO_STRESS_SENSITIZED",
            "DELE1_KD interaction genes non-significant in control oligomycin and unstressed DELE1_KD (GSE134986)",
            _to_symbols(sig_dele1 - sig_base - dele1_basal),
        ),
        (
            "CORE_BASAL_SHIFTED_ANY_KD",
            "3-KD interaction core genes significantly altered at unstressed baseline in >=1 knockdown arm (GSE134986)",
            _to_symbols(core_3kd & any_kd_basal),
        ),
    ]

    parsed = parse_gmt_bytes(ri9_gmt_bytes)
    lines = ["\t".join([name, entry["description"] or name, *entry["genes"]]) for name, entry in parsed.items() if entry["genes"]]
    added_ri10: dict[str, dict[str, Any]] = {}
    for set_name, desc, genes in derived_ri10_defs:
        if set_name in parsed or not genes:
            continue
        lines.append("\t".join([set_name, desc, *genes]))
        added_ri10[set_name] = {
            "description": desc,
            "gene_count": len(genes),
            "genes": genes,
        }

    gmt_bytes = ("\n".join(lines) + "\n").encode("utf-8")
    return gmt_bytes, {
        "ri9_derived_sets": list(ri9_summary["derived_ri9_sets"]),
        "derived_ri10_sets": added_ri10,
        "gmt_sha256": hashlib.sha256(gmt_bytes).hexdigest(),
    }


def _summarize_ora_hits(ora_report: dict[str, Any], target_sets: set[str]) -> dict[str, dict[str, Any]]:
    by_contrast: dict[str, dict[str, Any]] = {}
    for cid, c_data in ora_report.get("contrast_results", {}).items():
        hits = {}
        for row in c_data.get("results", []):
            name = row.get("gene_set") or row.get("gene_set_id")
            if name in target_sets:
                hits[name] = {
                    "overlap_count": row.get("overlap_count"),
                    "gene_set_size_in_universe": row.get("gene_set_size_in_universe"),
                    "pvalue": row.get("pvalue"),
                    "padj_bh": row.get("padj_bh"),
                }
        if hits:
            by_contrast[cid] = hits
    return by_contrast


def evaluate_basal_and_epistasis_design(
    *,
    workdir: Path,
    analysis_mode: str = "historical-strict",
    bundle_zip: Path | None = None,
    output_dir: Path | None = None,
    report_path: Path | None = None,
    gmt_out_path: Path | None = None,
    fdr_threshold: float = 0.05,
    lfc_threshold: float = 0.0,
    subthreshold_padj_cutoff: float = 0.20,
    target_parameters: list[str] | None = None,
    nuisance_parameters: list[str] | None = None,
    noise_sd: float = 0.015,
    relative_span: float = 0.65,
    grid_points: int = 7,
    max_nfev: int = 30,
    duration: float = 10.0,
    dt: float = 0.05,
    max_output_points: int = 201,
    evaluate_k1_profiles: bool = True,
    max_pair_profiles: int = 2,
) -> dict[str, Any]:
    """Execute end-to-end RI10 basal-vs-stress epistasis decomposition, minimal budget, and mode discriminability."""
    work = workdir.resolve()
    bundle_path = (bundle_zip or (work / "api_bundles" / "GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip")).resolve()
    bundle_files = ri6_ingest._read_bundle_zip(bundle_path)
    base_metadata = json.loads(bundle_files["metadata.json"].decode("utf-8"))

    diff_bytes, metadata, added_basal_contrasts = _augment_bundle_with_basal_contrasts(
        work=work,
        analysis_mode=analysis_mode,
        bundle_files=bundle_files,
        metadata=base_metadata,
    )
    dataset_id = metadata["dataset_id"]
    declared_contrasts = {c["contrast_id"] for c in metadata.get("contrasts", [])}

    gmt_bytes, gmt_summary = _build_ri10_epistasis_gmt(
        work=work,
        analysis_mode=analysis_mode,
        base_gmt_bytes=bundle_files["gene_sets.gmt"],
        fdr_threshold=fdr_threshold,
        lfc_threshold=lfc_threshold,
    )
    resolved_gmt_out = (gmt_out_path or (work / "reports" / "ri10_basal_stress_panels.gmt")).resolve()
    resolved_gmt_out.parent.mkdir(parents=True, exist_ok=True)
    resolved_gmt_out.write_bytes(gmt_bytes)

    root_dir = (output_dir or (work / "api_ingest")).resolve()
    root_dir.mkdir(parents=True, exist_ok=True)
    db_path = root_dir / "medusa_ri10_epistasis.sqlite"
    storage_dir = root_dir / "transcriptomics_storage_ri10"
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
        "condition": "GSE134986 RI10 minimal budget and perturbation mode discriminability",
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
                "name": "GSE134986 HEK293T OMA1-DELE1-HRI RNA-seq (RI10)",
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
                "differential_results_file": ("differential_results.csv", diff_bytes, "text/csv"),
                "gene_sets_file": ("gene_sets.gmt", gmt_bytes, "text/plain"),
            },
        )
        if upload_resp.status_code != 201:
            raise RuntimeError(f"Transcriptomics upload failed: {upload_resp.status_code} {upload_resp.text}")
        upload_body = upload_resp.json()
        analysis_id = upload_body["analysis_id"]
        ora_summary = _summarize_ora_hits(
            upload_body.get("results", {}).get("enrichment_report") or upload_body.get("results", {}).get("ora") or {},
            set(gmt_summary["derived_ri10_sets"]),
        )

        basal_audits: dict[str, Any] = {}
        epistasis_arms: list[dict[str, Any]] = []
        for spec in ri6_ingest.PERTURBATION_PROBE_SPECS:
            pert = spec["perturbation"]
            basal_cid = f"factorial_baseline_{pert}_vs_control"
            if spec["perturbed_contrast_id"] not in declared_contrasts:
                continue
            resolved_basal = basal_cid if basal_cid in declared_contrasts else None
            summary = ri6_ingest._run_probe_and_audit(
                client,
                analysis_id=analysis_id,
                declared_contrasts=declared_contrasts,
                spec=spec,
                fdr_threshold=fdr_threshold,
                include_uploaded_gene_sets=True,
                confounder_contrast_id=confounder_id,
                basal_perturbation_contrast_id=resolved_basal,
                audit_id_suffix="-RI10",
            )
            full_audit = client.get(f"/biology/transcriptomics/audits/{summary['audit_id']}").json()
            atten_summary = full_audit["report"]["attenuation_summary"]
            basal_audits[pert] = {
                "audit_id": summary["audit_id"],
                "audit_digest": summary["audit_digest"],
                "audit_digest_valid": summary["audit_digest_valid"],
                "basal_perturbation_contrast_id": atten_summary.get("basal_perturbation_contrast_id"),
                "basal_perturbation_decomposition": atten_summary.get("basal_perturbation_decomposition"),
                "proxy_check_summary": summary["proxy_check_summary"],
            }
            if spec["interaction_contrast_id"] in declared_contrasts:
                arm_entry = {
                    "arm_id": pert,
                    "perturbed_contrast_id": spec["perturbed_contrast_id"],
                    "interaction_contrast_id": spec["interaction_contrast_id"],
                }
                if resolved_basal is not None:
                    arm_entry["basal_perturbation_contrast_id"] = resolved_basal
                epistasis_arms.append(arm_entry)

        epistasis_payload: dict[str, Any] = {
            "audit_id": "TXE-GSE134986-RI10-3KD-EPISTASIS",
            "analysis_id": analysis_id,
            "baseline_contrast_id": "control_oligomycin_vs_untreated",
            "arms": epistasis_arms,
            "fdr_threshold": fdr_threshold,
            "absolute_log2_fold_change_threshold": lfc_threshold,
            "subthreshold_padj_cutoff": subthreshold_padj_cutoff,
            "include_uploaded_gene_sets": True,
        }
        if confounder_id is not None:
            epistasis_payload["confounder_contrast_id"] = confounder_id

        epi_resp = client.post("/biology/transcriptomics/epistasis-decomposition", json=epistasis_payload)
        if epi_resp.status_code != 201:
            raise RuntimeError(f"Epistasis decomposition failed: {epi_resp.status_code} {epi_resp.text}")
        epi_body = epi_resp.json()

        budget_payload: dict[str, Any] = {
            "run_id": "BIO-GSE134986-RI10-MIN-BUDGET",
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
            "evaluate_k1_profiles": evaluate_k1_profiles,
            "max_pair_profiles": max_pair_profiles,
        }
        if target_parameters is not None:
            budget_payload["target_parameters"] = target_parameters
        if nuisance_parameters is not None:
            budget_payload["nuisance_parameters"] = nuisance_parameters

        budget_resp = client.post("/biology/models/coupled-mqc-mtupr/minimal-assay-budget", json=budget_payload)
        if budget_resp.status_code != 201:
            raise RuntimeError(f"Minimal budget search failed: {budget_resp.status_code} {budget_resp.text}")
        budget_body = budget_resp.json()
        budget_lineage = client.get("/biology/runs/BIO-GSE134986-RI10-MIN-BUDGET/lineage").json()

        disc_payload: dict[str, Any] = {
            "run_id": "BIO-GSE134986-RI10-MODE-DISC",
            "data_scope": "synthetic_only",
            "context": base_context,
            "inputs": base_inputs,
            "noise_sd": noise_sd,
            "duration": duration,
            "dt": dt,
            "max_output_points": max_output_points,
        }
        disc_resp = client.post("/biology/models/coupled-mqc-mtupr/perturbation-mode-discriminability", json=disc_payload)
        if disc_resp.status_code != 201:
            raise RuntimeError(f"Mode discriminability audit failed: {disc_resp.status_code} {disc_resp.text}")
        disc_body = disc_resp.json()
        disc_lineage = client.get("/biology/runs/BIO-GSE134986-RI10-MODE-DISC/lineage").json()

    report: dict[str, Any] = {
        "schema": SCHEMA_VERSION,
        "integration_release": INTEGRATION_RELEASE,
        "study": "GSE134986",
        "analysis_mode": analysis_mode,
        "bundle_zip": str(bundle_path),
        "bundle_sha256": ri6_ingest._sha256_file(bundle_path),
        "added_basal_knockdown_contrasts": added_basal_contrasts,
        "derived_gmt_path": str(resolved_gmt_out),
        "derived_gmt_summary": gmt_summary,
        "live_ri10_api_audit": {
            "isolated_sqlite_db": str(db_path),
            "api_catalog_extensions": {
                "transcriptomics_latest_extension": tx_status.get("latest_extension"),
                "supports_basal_perturbation_decomposition": tx_status.get("supports_basal_perturbation_decomposition"),
                "supports_epistasis_decomposition": tx_status.get("supports_epistasis_decomposition"),
                "integrated_models_latest_extension": bio_status.get("latest_extension"),
                "supports_minimal_assay_budget": bio_status.get("supports_minimal_assay_budget"),
                "supports_perturbation_mode_discriminability": bio_status.get("supports_perturbation_mode_discriminability"),
            },
            "transcriptomics_analysis_id": analysis_id,
            "derived_ri10_ora_enrichment": ora_summary,
            "per_knockdown_basal_audits": basal_audits,
            "epistasis_decomposition_audit": {
                "audit_id": epi_body["audit_id"],
                "audit_digest": epi_body["audit_digest"],
                "audit_digest_valid": epi_body["audit_digest_valid"],
                "report": epi_body["report"],
            },
            "minimal_assay_budget_run": {
                "run_id": budget_body["run_id"],
                "integration_release": budget_body["integration_release"],
                "run_digest": budget_body["run_digest"],
                "digest_valid": budget_body["digest_valid"],
                "linkage_manifest_valid": budget_lineage.get("linkage_manifest_valid"),
                "minimal_assay_budget": budget_body["minimal_assay_budget"],
            },
            "mode_discriminability_run": {
                "run_id": disc_body["run_id"],
                "integration_release": disc_body["integration_release"],
                "run_digest": disc_body["run_digest"],
                "digest_valid": disc_body["digest_valid"],
                "linkage_manifest_valid": disc_lineage.get("linkage_manifest_valid"),
                "mode_discriminability": disc_body["mode_discriminability"],
            },
        },
        "calibration_gate": {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": (
                "RI10 quantifies basal knockdown remodeling, quantitative cross-arm penetrance, minimal in silico wet-lab budgets, "
                "and forward mode SNR only; empirical calibration remains blocked."
            ),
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

    out_path = (report_path or (work / "reports" / "empirical_ri10_basal_epistasis_and_budget.json")).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Run RI10 GSE134986 basal epistasis decomposition and minimal budget search")
    parser.add_argument("--workdir", default="data/GSE134986")
    parser.add_argument("--mode", choices=["historical-strict", "modern-reanalysis"], default="historical-strict")
    parser.add_argument("--bundle-zip", default=None)
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--report", default=None)
    parser.add_argument("--gmt-out", default=None)
    parser.add_argument("--fdr", type=float, default=0.05)
    parser.add_argument("--lfc", type=float, default=0.0)
    parser.add_argument("--subthreshold-padj", type=float, default=0.20)
    parser.add_argument("--target-parameters", nargs="+", default=None)
    parser.add_argument("--noise-sd", type=float, default=0.015)
    parser.add_argument("--relative-span", type=float, default=0.65)
    parser.add_argument("--grid-points", type=int, default=7)
    parser.add_argument("--max-nfev", type=int, default=30)
    parser.add_argument("--duration", type=float, default=10.0)
    parser.add_argument("--dt", type=float, default=0.05)
    parser.add_argument("--skip-k1-profiles", action="store_true")
    parser.add_argument("--max-pair-profiles", type=int, default=2)
    args = parser.parse_args()

    result = evaluate_basal_and_epistasis_design(
        workdir=Path(args.workdir),
        analysis_mode=args.mode,
        bundle_zip=Path(args.bundle_zip) if args.bundle_zip else None,
        output_dir=Path(args.output_dir) if args.output_dir else None,
        report_path=Path(args.report) if args.report else None,
        gmt_out_path=Path(args.gmt_out) if args.gmt_out else None,
        fdr_threshold=args.fdr,
        lfc_threshold=args.lfc,
        subthreshold_padj_cutoff=args.subthreshold_padj,
        target_parameters=args.target_parameters,
        nuisance_parameters=args.target_parameters,
        noise_sd=args.noise_sd,
        relative_span=args.relative_span,
        grid_points=args.grid_points,
        max_nfev=args.max_nfev,
        duration=args.duration,
        dt=args.dt,
        evaluate_k1_profiles=not args.skip_k1_profiles,
        max_pair_profiles=args.max_pair_profiles,
    )
    print(json.dumps({
        "integration_release": result["integration_release"],
        "minimum_budget_design": result["live_ri10_api_audit"]["minimal_assay_budget_run"]["minimal_assay_budget"]["minimum_budget_design"],
        "partitions_summary": [
            {
                "partition_id": p["partition_id"],
                "gene_count": p["gene_count"],
                "any_present_arm_basal_significant_count": p["any_present_arm_basal_significant_count"],
                "missing_arm_subthreshold_penetrance": p["missing_arm_subthreshold_penetrance"],
            }
            for p in result["live_ri10_api_audit"]["epistasis_decomposition_audit"]["report"]["combinatorial_epistasis_partitions"]
        ],
    }, indent=2))


if __name__ == "__main__":
    main()

