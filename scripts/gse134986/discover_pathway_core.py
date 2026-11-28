#!/usr/bin/env python3
"""RI8 pathway-core discovery, DOX confounder overlap, and live practical-identifiability audit for GSE134986."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
from typing import Any, Iterator

from scipy.stats import fisher_exact

ROOT = Path(__file__).resolve().parents[2]
SCRIPT_DIR = Path(__file__).resolve().parent
for candidate in (str(ROOT / "src"), str(SCRIPT_DIR)):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

import audit_concordance as ri7_audit  # noqa: E402
import ingest_empirical_audit as ri6_ingest  # noqa: E402
import summarize_deseq2_factorial as factorial_sum  # noqa: E402
from medusa.transcriptomics.pipeline import SIGNATURES  # noqa: E402


SCHEMA_VERSION = "medusa.gse134986.empirical_ri8_pathway_core_and_practical_identifiability.v1"
INTEGRATION_RELEASE = "4.97.0-RI8"


def _load_canonical_symbol_map(work: Path) -> dict[str, str]:
    raw_map = factorial_sum.load_gene_symbols(work / "reference" / "ensembl_97" / "gene_annotation.tsv")
    return {ri7_audit._canonical_gene_id(gid): sym for gid, sym in raw_map.items()}


def _significant_gene_set(
    table: dict[str, dict[str, float | None]],
    *,
    fdr_threshold: float,
    lfc_threshold: float,
) -> set[str]:
    return {
        gid
        for gid, row in table.items()
        if row["padj"] is not None
        and row["padj"] <= fdr_threshold
        and row["log2FoldChange"] is not None
        and abs(row["log2FoldChange"]) >= lfc_threshold
    }


def _classify_core_direction(
    *,
    base_lfc: float | None,
    oma1_lfc: float,
    dele1_lfc: float,
    hri_lfc: float,
) -> str:
    if base_lfc is not None and base_lfc > 0 and oma1_lfc < 0 and dele1_lfc < 0 and hri_lfc < 0:
        return "baseline_induced_attenuated"
    if base_lfc is not None and base_lfc < 0 and oma1_lfc > 0 and dele1_lfc > 0 and hri_lfc > 0:
        return "baseline_repressed_buffered"
    return "mixed_or_discordant_interaction_direction"


def _compute_fisher_overlap(
    universe: set[str],
    group_a: set[str],
    group_b: set[str],
) -> dict[str, Any]:
    a_u = group_a & universe
    b_u = group_b & universe
    both = len(a_u & b_u)
    a_only = len(a_u - b_u)
    b_only = len(b_u - a_u)
    neither = len(universe - a_u - b_u)
    table = [[both, a_only], [b_only, neither]]
    two_sided_or, two_sided_p = fisher_exact(table, alternative="two-sided")
    _, greater_p = fisher_exact(table, alternative="greater")
    odds_val: float | str | None
    if two_sided_or != two_sided_or:
        odds_val = None
    elif two_sided_or == float("inf"):
        odds_val = "inf"
    else:
        odds_val = round(float(two_sided_or), 6)
    return {
        "universe_gene_count": len(universe),
        "group_a_count": len(a_u),
        "group_b_count": len(b_u),
        "overlap_count": both,
        "contingency_table_rows_ab": table,
        "odds_ratio": odds_val,
        "fisher_two_sided_pvalue": round(float(two_sided_p), 8),
        "fisher_enrichment_greater_pvalue": round(float(greater_p), 8),
        "overlapping_gene_ids": sorted(a_u & b_u),
    }


def _symbol_to_gene_ids(symbol_map: dict[str, str], universe: set[str]) -> dict[str, list[str]]:
    sym_to_gids: dict[str, list[str]] = {}
    for gid in universe:
        sym = symbol_map.get(gid)
        if sym:
            sym_to_gids.setdefault(sym.upper(), []).append(gid)
    return sym_to_gids


def analyze_pathway_core_and_dox_overlap(
    work: Path,
    *,
    analysis_mode: str = "historical-strict",
    fdr_threshold: float = 0.05,
    lfc_threshold: float = 0.0,
    top_n: int = 40,
) -> dict[str, Any]:
    """Partition OMA1/DELE1/HRI factorial interaction genes and test DOX confounder overlap."""
    analysis_dir = work / "analysis" / analysis_mode
    if not analysis_dir.is_dir():
        raise FileNotFoundError(f"DESeq2 analysis directory does not exist: {analysis_dir}")

    symbol_map = _load_canonical_symbol_map(work)
    inter_oma1 = ri7_audit._load_de_table(analysis_dir / "factorial_interaction_OMA1_KD.csv")
    inter_dele1 = ri7_audit._load_de_table(analysis_dir / "factorial_interaction_DELE1_KD.csv")
    inter_hri = ri7_audit._load_de_table(analysis_dir / "factorial_interaction_HRI_KD.csv")
    base_oligo = ri7_audit._load_de_table(analysis_dir / "supp_table_2_control_oligomycin_vs_untreated.csv")
    dox_de = ri7_audit._load_de_table(analysis_dir / "supp_table_1_dox50_vs_dox0.csv")

    common_inter_universe = set(inter_oma1) & set(inter_dele1) & set(inter_hri)
    sig_oma1 = _significant_gene_set(inter_oma1, fdr_threshold=fdr_threshold, lfc_threshold=lfc_threshold) & common_inter_universe
    sig_dele1 = _significant_gene_set(inter_dele1, fdr_threshold=fdr_threshold, lfc_threshold=lfc_threshold) & common_inter_universe
    sig_hri = _significant_gene_set(inter_hri, fdr_threshold=fdr_threshold, lfc_threshold=lfc_threshold) & common_inter_universe
    sig_dox = _significant_gene_set(dox_de, fdr_threshold=fdr_threshold, lfc_threshold=lfc_threshold)

    shared_all_three = sig_oma1 & sig_dele1 & sig_hri
    union_any = sig_oma1 | sig_dele1 | sig_hri

    sym_lookup = _symbol_to_gene_ids(symbol_map, common_inter_universe)
    gene_panel_membership: dict[str, list[str]] = {}
    for sig_id, spec in SIGNATURES.items():
        for gene_sym in spec["genes"]:
            for gid in sym_lookup.get(gene_sym.upper(), []):
                gene_panel_membership.setdefault(gid, []).append(sig_id)

    direction_counts: dict[str, int] = {
        "baseline_induced_attenuated": 0,
        "baseline_repressed_buffered": 0,
        "mixed_or_discordant_interaction_direction": 0,
    }
    core_records: list[dict[str, Any]] = []
    for gid in shared_all_three:
        o_row = inter_oma1[gid]
        d_row = inter_dele1[gid]
        h_row = inter_hri[gid]
        b_row = base_oligo.get(gid)
        dox_row = dox_de.get(gid)
        base_lfc = b_row["log2FoldChange"] if b_row else None
        direction = _classify_core_direction(
            base_lfc=base_lfc,
            oma1_lfc=float(o_row["log2FoldChange"]),
            dele1_lfc=float(d_row["log2FoldChange"]),
            hri_lfc=float(h_row["log2FoldChange"]),
        )
        direction_counts[direction] += 1
        max_padj = max(float(o_row["padj"]), float(d_row["padj"]), float(h_row["padj"]))
        mean_abs_inter = (
            abs(float(o_row["log2FoldChange"]))
            + abs(float(d_row["log2FoldChange"]))
            + abs(float(h_row["log2FoldChange"]))
        ) / 3.0
        core_records.append({
            "gene_id": gid,
            "gene_symbol": symbol_map.get(gid, gid),
            "directional_category": direction,
            "panel_memberships": sorted(gene_panel_membership.get(gid, [])),
            "control_oligomycin_log2fc": round(float(base_lfc), 6) if base_lfc is not None else None,
            "control_oligomycin_padj": b_row["padj"] if b_row else None,
            "oma1_interaction_log2fc": round(float(o_row["log2FoldChange"]), 6),
            "oma1_interaction_padj": o_row["padj"],
            "dele1_interaction_log2fc": round(float(d_row["log2FoldChange"]), 6),
            "dele1_interaction_padj": d_row["padj"],
            "hri_interaction_log2fc": round(float(h_row["log2FoldChange"]), 6),
            "hri_interaction_padj": h_row["padj"],
            "dox50_vs_dox0_log2fc": round(float(dox_row["log2FoldChange"]), 6) if dox_row and dox_row["log2FoldChange"] is not None else None,
            "dox50_vs_dox0_padj": dox_row["padj"] if dox_row else None,
            "max_interaction_padj": max_padj,
            "mean_abs_interaction_log2fc": round(mean_abs_inter, 6),
        })

    core_records.sort(key=lambda r: (r["max_interaction_padj"], -r["mean_abs_interaction_log2fc"], r["gene_symbol"]))

    candidate_panel_core_recovery: dict[str, Any] = {}
    for sig_id, spec in SIGNATURES.items():
        gene_details = []
        counts = {"in_shared_all_three": 0, "in_oma1_sig": 0, "in_dele1_sig": 0, "in_hri_sig": 0, "in_any_union": 0}
        for sym in spec["genes"]:
            gids = sym_lookup.get(sym.upper(), [])
            gid = gids[0] if gids else None
            in_shared = bool(gid and gid in shared_all_three)
            in_o = bool(gid and gid in sig_oma1)
            in_d = bool(gid and gid in sig_dele1)
            in_h = bool(gid and gid in sig_hri)
            in_u = bool(gid and gid in union_any)
            if in_shared:
                counts["in_shared_all_three"] += 1
            if in_o:
                counts["in_oma1_sig"] += 1
            if in_d:
                counts["in_dele1_sig"] += 1
            if in_h:
                counts["in_hri_sig"] += 1
            if in_u:
                counts["in_any_union"] += 1
            b_row = base_oligo.get(gid) if gid else None
            gene_details.append({
                "gene_symbol": sym,
                "gene_id": gid,
                "control_oligomycin_log2fc": round(float(b_row["log2FoldChange"]), 6) if b_row and b_row["log2FoldChange"] is not None else None,
                "in_shared_all_three": in_shared,
                "in_oma1_sig": in_o,
                "in_dele1_sig": in_d,
                "in_hri_sig": in_h,
                "in_dox_sig": bool(gid and gid in sig_dox),
            })
        candidate_panel_core_recovery[sig_id] = {
            "candidate_model_proxy": spec["candidate_model_proxy"],
            "panel_size": len(spec["genes"]),
            **counts,
            "genes": gene_details,
        }

    tested_dox_universe = common_inter_universe & set(dox_de)
    non_na_dox_universe = {
        gid
        for gid in tested_dox_universe
        if dox_de[gid]["padj"] is not None
        and inter_oma1[gid]["padj"] is not None
        and inter_dele1[gid]["padj"] is not None
        and inter_hri[gid]["padj"] is not None
    }
    shared_vs_dox = _compute_fisher_overlap(tested_dox_universe, shared_all_three, sig_dox)
    shared_vs_dox["overlapping_gene_symbols"] = [symbol_map.get(g, g) for g in shared_vs_dox["overlapping_gene_ids"]]
    non_na_shared_vs_dox = _compute_fisher_overlap(non_na_dox_universe, shared_all_three, sig_dox)
    non_na_shared_vs_dox["overlapping_gene_symbols"] = [
        symbol_map.get(g, g) for g in non_na_shared_vs_dox["overlapping_gene_ids"]
    ]
    union_vs_dox = _compute_fisher_overlap(tested_dox_universe, union_any, sig_dox)
    union_vs_dox["overlapping_gene_symbols"] = [symbol_map.get(g, g) for g in union_vs_dox["overlapping_gene_ids"]]

    return {
        "analysis_mode": analysis_mode,
        "thresholds": {"fdr_threshold": fdr_threshold, "absolute_log2_fold_change_threshold": lfc_threshold},
        "interaction_universe_gene_count": len(common_inter_universe),
        "per_knockdown_significant_counts": {
            "OMA1_KD": len(sig_oma1),
            "DELE1_KD": len(sig_dele1),
            "HRI_KD": len(sig_hri),
            "shared_all_three": len(shared_all_three),
            "union_any_knockdown": len(union_any),
            "dox50_vs_dox0_total_significant": len(sig_dox),
        },
        "exclusive_partition_counts": {
            "oma1_only": len(sig_oma1 - sig_dele1 - sig_hri),
            "dele1_only": len(sig_dele1 - sig_oma1 - sig_hri),
            "hri_only": len(sig_hri - sig_oma1 - sig_dele1),
            "oma1_dele1_only": len((sig_oma1 & sig_dele1) - sig_hri),
            "oma1_hri_only": len((sig_oma1 & sig_hri) - sig_dele1),
            "dele1_hri_only": len((sig_dele1 & sig_hri) - sig_oma1),
            "shared_all_three": len(shared_all_three),
        },
        "pairwise_intersections": {
            "oma1_and_dele1": len(sig_oma1 & sig_dele1),
            "oma1_and_hri": len(sig_oma1 & sig_hri),
            "dele1_and_hri": len(sig_dele1 & sig_hri),
        },
        "shared_core_direction_breakdown": direction_counts,
        "shared_core_top_genes": core_records[:top_n],
        "shared_core_all_gene_ids": sorted(shared_all_three),
        "candidate_panel_core_recovery": candidate_panel_core_recovery,
        "dox_confounder_overlap": {
            "dox_contrast": "control_dox50_vs_dox0",
            "shared_3kd_core_on_tested_universe": shared_vs_dox,
            "shared_3kd_core_on_non_na_padj_universe": non_na_shared_vs_dox,
            "union_any_kd_on_tested_universe": union_vs_dox,
        },
    }


@contextmanager
def _ri8_isolated_client(db_path: Path, storage_dir: Path) -> Iterator[Any]:
    import medusa.transcriptomics.api as transcriptomics_api

    prev_allow = os.environ.get("MEDUSA_ALLOW_NON_SYNTHETIC_DATA")
    prev_storage = os.environ.get("MEDUSA_TRANSCRIPTOMICS_STORAGE")
    prev_tx_settings = transcriptomics_api.settings
    os.environ["MEDUSA_ALLOW_NON_SYNTHETIC_DATA"] = "true"
    os.environ["MEDUSA_TRANSCRIPTOMICS_STORAGE"] = str(storage_dir)
    transcriptomics_api.settings = replace(prev_tx_settings, allow_non_synthetic_data=True)
    try:
        with ri7_audit._isolated_api_client(db_path) as client:
            yield client
    finally:
        transcriptomics_api.settings = prev_tx_settings
        if prev_allow is None:
            os.environ.pop("MEDUSA_ALLOW_NON_SYNTHETIC_DATA", None)
        else:
            os.environ["MEDUSA_ALLOW_NON_SYNTHETIC_DATA"] = prev_allow
        if prev_storage is None:
            os.environ.pop("MEDUSA_TRANSCRIPTOMICS_STORAGE", None)
        else:
            os.environ["MEDUSA_TRANSCRIPTOMICS_STORAGE"] = prev_storage


def _run_ri8_transcriptomics_coherence_audit(
    client: Any,
    *,
    bundle_path: Path,
    fdr_threshold: float,
) -> dict[str, Any]:
    bundle_files = ri6_ingest._read_bundle_zip(bundle_path)
    metadata = json.loads(bundle_files["metadata.json"].decode("utf-8"))
    dataset_id = metadata["dataset_id"]

    ds_resp = client.post(
        "/datasets",
        json={
            "dataset_id": dataset_id,
            "name": "GSE134986 HEK293T OMA1-DELE1-HRI RNA-seq (RI8)",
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
            "gene_sets_file": ("gene_sets.gmt", bundle_files["gene_sets.gmt"], "text/plain"),
        },
    )
    if upload_resp.status_code != 201:
        raise RuntimeError(f"Transcriptomics upload failed: {upload_resp.status_code} {upload_resp.text}")
    analysis_id = upload_resp.json()["analysis_id"]
    declared_contrasts = {c["contrast_id"] for c in metadata.get("contrasts", [])}

    coherence_by_perturbation: dict[str, Any] = {}
    for spec in ri6_ingest.PERTURBATION_PROBE_SPECS:
        if spec["perturbed_contrast_id"] not in declared_contrasts:
            continue
        summary = ri6_ingest._run_probe_and_audit(
            client,
            analysis_id=analysis_id,
            declared_contrasts=declared_contrasts,
            spec=spec,
            fdr_threshold=fdr_threshold,
        )
        full_audit = client.get(f"/biology/transcriptomics/audits/{summary['audit_id']}").json()
        panels = full_audit["report"]["attenuation_summary"].get("panels", [])
        coherence_by_perturbation[spec["perturbation"]] = {
            "audit_id": summary["audit_id"],
            "audit_digest": summary["audit_digest"],
            "audit_digest_valid": summary["audit_digest_valid"],
            "proxy_check_summary": summary["proxy_check_summary"],
            "qualitative_proxy_checks": summary["qualitative_proxy_checks"],
            "panels": {
                p["signature_id"]: {
                    "classification": p.get("classification"),
                    "directional_attenuation_fraction": p.get("directional_attenuation_fraction"),
                    "matched_gene_count": p.get("matched_gene_count"),
                    "baseline_positive_count": p.get("baseline_positive_count"),
                    "baseline_negative_count": p.get("baseline_negative_count"),
                    "baseline_direction_coherence": p.get("baseline_direction_coherence"),
                    "baseline_dominant_direction": p.get("baseline_dominant_direction"),
                    "coherence_classification": p.get("coherence_classification"),
                }
                for p in panels
            },
        }
    return {
        "bundle_zip": str(bundle_path),
        "bundle_sha256": ri6_ingest._sha256_file(bundle_path),
        "analysis_id": analysis_id,
        "perturbation_audits": coherence_by_perturbation,
    }


def run_live_ri8_api_diagnostics(
    *,
    workdir: Path,
    bundle_zip: Path | None = None,
    ingest_root: Path | None = None,
    fdr_threshold: float = 0.05,
    noise_sd: float = 0.015,
    relative_span: float = 0.50,
    grid_points: int = 9,
    max_nfev: int = 60,
    duration: float = 10.0,
    dt: float = 0.05,
    max_output_points: int = 201,
) -> dict[str, Any]:
    """Execute live RI8 API endpoints against an isolated SQLite DB and verify lineage/digests."""
    work = workdir.resolve()
    root_dir = (ingest_root or (work / "api_ingest")).resolve()
    root_dir.mkdir(parents=True, exist_ok=True)
    db_path = root_dir / "medusa_ri8_practical.sqlite"
    storage_dir = root_dir / "transcriptomics_storage_ri8"
    if db_path.exists():
        db_path.unlink()
    if storage_dir.exists():
        shutil.rmtree(storage_dir)
    storage_dir.mkdir(parents=True, exist_ok=True)

    bundle_path = (bundle_zip or (work / "api_bundles" / "GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip")).resolve()

    base_context = {
        "species": "Homo sapiens",
        "tissue": "HEK293T cultured cell-line model",
        "cell_type": "HEK293T",
        "model_system": "synthetic_in_silico_coupled_ode",
        "condition": "GSE134986 RI8 practical identifiability and assay design ranking",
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

    with _ri8_isolated_client(db_path, storage_dir) as client:
        tx_status = client.get("/biology/transcriptomics").json()
        bio_status = client.get("/biology/integrated-models").json()

        tx_coherence = (
            _run_ri8_transcriptomics_coherence_audit(
                client,
                bundle_path=bundle_path,
                fdr_threshold=fdr_threshold,
            )
            if bundle_path.is_file()
            else {"status": "bundle_not_present_skipped", "bundle_zip": str(bundle_path)}
        )

        prac_resp = client.post(
            "/biology/models/coupled-mqc-mtupr/practical-identifiability",
            json={
                "run_id": "BIO-GSE134986-RI8-PRACTICAL",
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
            },
        )
        if prac_resp.status_code != 201:
            raise RuntimeError(f"Practical identifiability failed: {prac_resp.status_code} {prac_resp.text}")
        prac_body = prac_resp.json()
        prac_lineage = client.get("/biology/runs/BIO-GSE134986-RI8-PRACTICAL/lineage").json()

        rank_resp = client.post(
            "/biology/models/coupled-mqc-mtupr/assay-design-ranking",
            json={
                "run_id": "BIO-GSE134986-RI8-ASSAY-RANK",
                "data_scope": "synthetic_only",
                "context": base_context,
                "inputs": base_inputs,
                "perturbation_scenarios": scenarios,
                "duration": duration,
                "dt": min(dt, 0.01),
                "max_output_points": max_output_points,
            },
        )
        if rank_resp.status_code != 201:
            raise RuntimeError(f"Assay design ranking failed: {rank_resp.status_code} {rank_resp.text}")
        rank_body = rank_resp.json()
        rank_lineage = client.get("/biology/runs/BIO-GSE134986-RI8-ASSAY-RANK/lineage").json()

    return {
        "isolated_sqlite_db": str(db_path),
        "api_catalog_extensions": {
            "transcriptomics_latest_extension": tx_status.get("latest_extension"),
            "supports_panel_coherence_diagnostics": tx_status.get("supports_panel_coherence_diagnostics"),
            "integrated_models_latest_extension": bio_status.get("latest_extension"),
            "supports_practical_identifiability": bio_status.get("supports_practical_identifiability"),
            "supports_assay_design_ranking": bio_status.get("supports_assay_design_ranking"),
        },
        "transcriptomics_coherence_audit": tx_coherence,
        "practical_identifiability_run": {
            "run_id": prac_body["run_id"],
            "run_digest": prac_body["run_digest"],
            "digest_valid": prac_body["digest_valid"],
            "linkage_manifest_valid": prac_lineage.get("linkage_manifest_valid"),
            "practical_identifiability": prac_body["practical_identifiability"],
        },
        "assay_design_ranking_run": {
            "run_id": rank_body["run_id"],
            "run_digest": rank_body["run_digest"],
            "digest_valid": rank_body["digest_valid"],
            "linkage_manifest_valid": rank_lineage.get("linkage_manifest_valid"),
            "assay_design_ranking": rank_body["assay_design_ranking"],
        },
    }


def discover_pathway_core(
    *,
    workdir: Path,
    analysis_mode: str = "historical-strict",
    bundle_zip: Path | None = None,
    output_dir: Path | None = None,
    report_path: Path | None = None,
    fdr_threshold: float = 0.05,
    lfc_threshold: float = 0.0,
    noise_sd: float = 0.015,
    relative_span: float = 0.50,
    grid_points: int = 9,
    max_nfev: int = 60,
    duration: float = 10.0,
    dt: float = 0.05,
    max_output_points: int = 201,
) -> dict[str, Any]:
    """Run RI8 transcriptome-wide pathway-core discovery, DOX overlap check, and live RI8 API audit."""
    work = workdir.resolve()
    core_section = analyze_pathway_core_and_dox_overlap(
        work,
        analysis_mode=analysis_mode,
        fdr_threshold=fdr_threshold,
        lfc_threshold=lfc_threshold,
    )
    api_section = run_live_ri8_api_diagnostics(
        workdir=work,
        bundle_zip=bundle_zip,
        ingest_root=output_dir,
        fdr_threshold=fdr_threshold,
        noise_sd=noise_sd,
        relative_span=relative_span,
        grid_points=grid_points,
        max_nfev=max_nfev,
        duration=duration,
        dt=dt,
        max_output_points=max_output_points,
    )

    payload: dict[str, Any] = {
        "schema": SCHEMA_VERSION,
        "integration_release": INTEGRATION_RELEASE,
        "study": "GSE134986",
        "analysis_mode": analysis_mode,
        "pathway_core_discovery": core_section,
        "live_ri8_api_diagnostics": api_section,
        "scientific_scope": {
            "statistics_computed_by_medusa": False,
            "parameter_calibration_performed": False,
            "mechanistic_validation_claimed": False,
            "clinical_use_authorized": False,
        },
    }
    report_sha = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    payload["report_sha256"] = report_sha

    out_path = (report_path or (work / "reports" / "empirical_ri8_pathway_core_and_practical_identifiability.json")).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_suffix(".json.part")
    tmp_path.write_text(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp_path, out_path)
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="RI8 GSE134986 pathway-core discovery and practical identifiability audit.")
    parser.add_argument("--workdir", type=Path, default=Path("data/GSE134986"))
    parser.add_argument("--mode", choices=["historical-strict", "modern-reanalysis"], default="historical-strict")
    parser.add_argument("--bundle-zip", type=Path, default=None)
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--report", type=Path, default=None)
    parser.add_argument("--fdr", type=float, default=0.05)
    parser.add_argument("--lfc", type=float, default=0.0)
    parser.add_argument("--noise-sd", type=float, default=0.015)
    parser.add_argument("--relative-span", type=float, default=0.50)
    parser.add_argument("--grid-points", type=int, default=9)
    parser.add_argument("--max-nfev", type=int, default=60)
    parser.add_argument("--duration", type=float, default=10.0)
    parser.add_argument("--dt", type=float, default=0.05)
    parser.add_argument("--max-output-points", type=int, default=201)
    args = parser.parse_args(argv)

    result = discover_pathway_core(
        workdir=args.workdir,
        analysis_mode=args.mode,
        bundle_zip=args.bundle_zip,
        output_dir=args.output_dir,
        report_path=args.report,
        fdr_threshold=args.fdr,
        lfc_threshold=args.lfc,
        noise_sd=args.noise_sd,
        relative_span=args.relative_span,
        grid_points=args.grid_points,
        max_nfev=args.max_nfev,
        duration=args.duration,
        dt=args.dt,
        max_output_points=args.max_output_points,
    )
    print(json.dumps({
        "integration_release": result["integration_release"],
        "report_sha256": result["report_sha256"],
        "per_knockdown_significant_counts": result["pathway_core_discovery"]["per_knockdown_significant_counts"],
        "dox_fisher_two_sided_pvalue": result["pathway_core_discovery"]["dox_confounder_overlap"]["shared_3kd_core_on_tested_universe"]["fisher_two_sided_pvalue"],
        "practical_identifiability_bounded": {
            k: v["bounded_parameter_count"]
            for k, v in result["live_ri8_api_diagnostics"]["practical_identifiability_run"]["practical_identifiability"]["designs"].items()
        },
        "top_recommended_single_focus_assay": result["live_ri8_api_diagnostics"]["assay_design_ranking_run"]["assay_design_ranking"]["top_recommended_single_focus_assay"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

