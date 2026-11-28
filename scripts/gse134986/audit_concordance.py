#!/usr/bin/env python3
"""Cross-quantification concordance, knockdown QC, and RI7 identifiability audit for GSE134986."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
from typing import Any, Iterator

import numpy as np
from scipy.stats import spearmanr

ROOT = Path(__file__).resolve().parents[2]
SCRIPT_DIR = Path(__file__).resolve().parent
for candidate in (str(ROOT / "src"), str(SCRIPT_DIR)):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

import ingest_empirical_audit as ri6_ingest  # noqa: E402

NORM_COUNT_FILES: tuple[str, ...] = (
    "supp_table_1_dox50_vs_dox0_normalized_counts.csv",
    "supp_table_2_control_oligomycin_vs_untreated_normalized_counts.csv",
    "supp_table_5_oma1_kd_oligomycin_vs_untreated_normalized_counts.csv",
    "supp_table_6_dele1_kd_oligomycin_vs_untreated_normalized_counts.csv",
    "supp_table_7_hri_kd_oligomycin_vs_untreated_normalized_counts.csv",
)

KNOCKDOWN_AUDIT_SPECS: tuple[dict[str, str], ...] = (
    {
        "perturbation": "OMA1_KD",
        "target_gene_id": "ENSG00000162600",
        "target_gene_symbol": "OMA1",
        "baseline_file": "factorial_baseline_OMA1_KD_vs_control.csv",
        "interaction_file": "factorial_interaction_OMA1_KD.csv",
        "kd_oligo_file": "supp_table_5_oma1_kd_oligomycin_vs_untreated.csv",
    },
    {
        "perturbation": "DELE1_KD",
        "target_gene_id": "ENSG00000081791",
        "target_gene_symbol": "DELE1",
        "baseline_file": "factorial_baseline_DELE1_KD_vs_control.csv",
        "interaction_file": "factorial_interaction_DELE1_KD.csv",
        "kd_oligo_file": "supp_table_6_dele1_kd_oligomycin_vs_untreated.csv",
    },
    {
        "perturbation": "HRI_KD",
        "target_gene_id": "ENSG00000086232",
        "target_gene_symbol": "EIF2AK1",
        "baseline_file": "factorial_baseline_HRI_KD_vs_control.csv",
        "interaction_file": "factorial_interaction_HRI_KD.csv",
        "kd_oligo_file": "supp_table_7_hri_kd_oligomycin_vs_untreated.csv",
    },
)


def _canonical_gene_id(value: str) -> str:
    clean = (value or "").strip()
    match = re.fullmatch(r"(ENS[A-Z]*G\d+)(?:\.\d+)?", clean)
    return match.group(1) if match else clean


def _safe_float(raw: str | None) -> float | None:
    if raw is None or raw.strip() in {"", "NA", "NaN", "nan", "NULL", "null"}:
        return None
    try:
        val = float(raw)
    except ValueError:
        return None
    return val if math.isfinite(val) else None


def _safe_pearson(xs: np.ndarray, ys: np.ndarray) -> float | None:
    if len(xs) < 3 or np.std(xs) <= 1e-12 or np.std(ys) <= 1e-12:
        return None
    val = float(np.corrcoef(xs, ys)[0, 1])
    return val if math.isfinite(val) else None


def _safe_spearman(xs: np.ndarray, ys: np.ndarray) -> float | None:
    if len(xs) < 3 or np.std(xs) <= 1e-12 or np.std(ys) <= 1e-12:
        return None
    val = float(spearmanr(xs, ys).statistic)
    return val if math.isfinite(val) else None


def _read_sample_manifest(work: Path) -> list[dict[str, str]]:
    path = work / "metadata" / "sample_manifest.csv"
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _load_wide_matrix(path: Path) -> tuple[list[str], list[str], dict[str, int], np.ndarray]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError(f"Empty CSV header in {path}")
        sample_cols = [c for c in reader.fieldnames if c not in {"gene_id", "gene_symbol"}]
        gene_ids: list[str] = []
        gene_index: dict[str, int] = {}
        rows_data: list[list[float]] = []
        for row in reader:
            gid = _canonical_gene_id(row.get("gene_id") or "")
            if not gid or gid in gene_index:
                continue
            vals: list[float] = []
            valid = True
            for col in sample_cols:
                num = _safe_float(row.get(col))
                if num is None:
                    valid = False
                    break
                vals.append(num)
            if not valid:
                continue
            gene_index[gid] = len(gene_ids)
            gene_ids.append(gid)
            rows_data.append(vals)
    mat = np.asarray(rows_data, dtype=float) if rows_data else np.zeros((0, len(sample_cols)), dtype=float)
    return gene_ids, sample_cols, gene_index, mat


def _load_de_table(path: Path) -> dict[str, dict[str, float | None]]:
    out: dict[str, dict[str, float | None]] = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            gid = _canonical_gene_id(row.get("gene_id") or "")
            lfc = _safe_float(row.get("log2FoldChange"))
            if not gid or lfc is None:
                continue
            out[gid] = {
                "baseMean": _safe_float(row.get("baseMean")),
                "log2FoldChange": lfc,
                "pvalue": _safe_float(row.get("pvalue")),
                "padj": _safe_float(row.get("padj")),
            }
    return out


def audit_geo_vs_deseq2_samples(
    work: Path,
    *,
    analysis_mode: str,
    manifest_rows: list[dict[str, str]],
) -> dict[str, Any]:
    """Compare GEO submitter normalized counts against Salmon->tximport->DESeq2 counts per GSM."""
    geo_path = work / "processed" / "combined_normalized_counts.csv"
    geo_genes, geo_samples, geo_idx, geo_mat = _load_wide_matrix(geo_path)
    geo_col_idx = {gsm: idx for idx, gsm in enumerate(geo_samples)}
    manifest_by_id = {row["sample_id"]: row for row in manifest_rows}

    analysis_dir = work / "analysis" / analysis_mode
    per_sample: dict[str, dict[str, Any]] = {}
    deseq2_only_union: set[str] = set()
    deseq2_gene_union: set[str] = set()
    geo_gene_set = set(geo_genes)

    for filename in NORM_COUNT_FILES:
        file_path = analysis_dir / filename
        if not file_path.is_file():
            continue
        d_genes, d_samples, d_idx, d_mat = _load_wide_matrix(file_path)
        deseq2_gene_union.update(d_genes)
        deseq2_only_union.update(set(d_genes) - geo_gene_set)

        common_genes = [g for g in d_genes if g in geo_idx]
        if not common_genes:
            continue
        g_rows = np.asarray([geo_idx[g] for g in common_genes], dtype=int)
        d_rows = np.asarray([d_idx[g] for g in common_genes], dtype=int)

        for col_i, gsm in enumerate(d_samples):
            if gsm not in geo_col_idx:
                continue
            g_vec = geo_mat[g_rows, geo_col_idx[gsm]]
            d_vec = d_mat[d_rows, col_i]
            rho = _safe_spearman(g_vec, d_vec)
            pearson_log2 = _safe_pearson(np.log2(np.maximum(g_vec, 0.0) + 1.0), np.log2(np.maximum(d_vec, 0.0) + 1.0))
            meta = manifest_by_id.get(gsm, {})
            per_sample[gsm] = {
                "source_table": filename,
                "perturbation": meta.get("perturbation"),
                "condition": meta.get("condition"),
                "sample_title": meta.get("sample_title"),
                "common_gene_count": len(common_genes),
                "deseq2_only_gene_count": len(set(d_genes) - geo_gene_set),
                "geo_only_gene_count": len(geo_gene_set - set(d_genes)),
                "spearman_rho": round(rho, 6) if rho is not None else None,
                "log2_pearson_r": round(pearson_log2, 6) if pearson_log2 is not None else None,
            }

    rhos = [v["spearman_rho"] for v in per_sample.values() if v["spearman_rho"] is not None]
    pearsons = [v["log2_pearson_r"] for v in per_sample.values() if v["log2_pearson_r"] is not None]
    return {
        "geo_matrix_gene_count": len(geo_genes),
        "deseq2_pairwise_gene_union_count": len(deseq2_gene_union),
        "deseq2_only_outside_geo_matrix_union_count": len(deseq2_only_union),
        "samples_compared_count": len(per_sample),
        "spearman_rho_summary": {
            "min": round(min(rhos), 6) if rhos else None,
            "median": round(float(np.median(rhos)), 6) if rhos else None,
            "max": round(max(rhos), 6) if rhos else None,
        },
        "log2_pearson_r_summary": {
            "min": round(min(pearsons), 6) if pearsons else None,
            "median": round(float(np.median(pearsons)), 6) if pearsons else None,
            "max": round(max(pearsons), 6) if pearsons else None,
        },
        "per_sample": per_sample,
    }


def audit_sample_qc_and_pca(work: Path, *, manifest_rows: list[dict[str, str]]) -> dict[str, Any]:
    """Compute descriptive inter/intra-replicate correlations and SVD/PCA projections."""
    log2_path = work / "processed" / "combined_log2_normalized_expression.csv"
    genes, samples, _, mat = _load_wide_matrix(log2_path)
    if len(samples) < 2 or len(genes) < 3:
        return {"status": "insufficient_matrix_dimensions", "sample_count": len(samples), "gene_count": len(genes)}

    manifest_by_id = {row["sample_id"]: row for row in manifest_rows}
    corr = np.corrcoef(mat.T)
    intra: list[float] = []
    inter: list[float] = []
    for i in range(len(samples)):
        mi = manifest_by_id.get(samples[i], {})
        ci = (mi.get("perturbation"), mi.get("condition"))
        for j in range(i + 1, len(samples)):
            val = float(corr[i, j])
            if not math.isfinite(val):
                continue
            mj = manifest_by_id.get(samples[j], {})
            cj = (mj.get("perturbation"), mj.get("condition"))
            if ci == cj:
                intra.append(val)
            else:
                inter.append(val)

    centered = mat - mat.mean(axis=1, keepdims=True)
    u, svals, _ = np.linalg.svd(centered.T, full_matrices=False)
    var = svals**2
    total_var = float(np.sum(var))
    explained = [round(float(v / total_var), 6) if total_var > 0 else 0.0 for v in var[:3]]
    scores = u[:, :3] * svals[:3]
    sample_pca = [
        {
            "sample_id": gsm,
            "perturbation": manifest_by_id.get(gsm, {}).get("perturbation"),
            "condition": manifest_by_id.get(gsm, {}).get("condition"),
            "pc1": round(float(scores[idx, 0]), 4) if scores.shape[1] >= 1 else 0.0,
            "pc2": round(float(scores[idx, 1]), 4) if scores.shape[1] >= 2 else 0.0,
            "pc3": round(float(scores[idx, 2]), 4) if scores.shape[1] >= 3 else 0.0,
        }
        for idx, gsm in enumerate(samples)
    ]
    return {
        "status": "descriptive_qc_completed",
        "sample_count": len(samples),
        "gene_count": len(genes),
        "samples_excluded_automatically": 0,
        "intra_group_pearson_r": {
            "pair_count": len(intra),
            "min": round(min(intra), 6) if intra else None,
            "mean": round(float(np.mean(intra)), 6) if intra else None,
            "max": round(max(intra), 6) if intra else None,
        },
        "inter_group_pearson_r": {
            "pair_count": len(inter),
            "min": round(min(inter), 6) if inter else None,
            "mean": round(float(np.mean(inter)), 6) if inter else None,
            "max": round(max(inter), 6) if inter else None,
        },
        "pca_variance_explained_top3": explained,
        "sample_pca_coordinates": sample_pca,
    }


def audit_target_knockdowns_and_factorial_consistency(
    work: Path,
    *,
    analysis_mode: str,
    manifest_rows: list[dict[str, str]],
    fdr_threshold: float = 0.05,
) -> dict[str, Any]:
    """Check target mRNA knockdown efficiency, DOX stratum separation, and delta-LFC vs interaction concordance."""
    log2_path = work / "processed" / "combined_log2_normalized_expression.csv"
    _, samples, gene_idx, mat = _load_wide_matrix(log2_path)
    col_idx = {gsm: idx for idx, gsm in enumerate(samples)}
    analysis_dir = work / "analysis" / analysis_mode

    ctrl_oligo_gsms = [
        row["sample_id"]
        for row in manifest_rows
        if row.get("perturbation") == "control" and row.get("condition") in {"untreated", "oligomycin"} and row["sample_id"] in col_idx
    ]
    dox_gsms = [
        row["sample_id"]
        for row in manifest_rows
        if row.get("condition") in {"dox_0", "dox_50"}
    ]
    ctrl_oligo_de = _load_de_table(analysis_dir / "supp_table_2_control_oligomycin_vs_untreated.csv")

    knockdowns: dict[str, Any] = {}
    for spec in KNOCKDOWN_AUDIT_SPECS:
        pert = spec["perturbation"]
        gid = spec["target_gene_id"]
        kd_gsms = [
            row["sample_id"]
            for row in manifest_rows
            if row.get("perturbation") == pert and row.get("condition") in {"untreated", "oligomycin"} and row["sample_id"] in col_idx
        ]
        geo_ctrl_vals = [float(mat[gene_idx[gid], col_idx[g]]) for g in ctrl_oligo_gsms] if gid in gene_idx else []
        geo_kd_vals = [float(mat[gene_idx[gid], col_idx[g]]) for g in kd_gsms] if gid in gene_idx else []
        ctrl_mean = float(np.mean(geo_ctrl_vals)) if geo_ctrl_vals else None
        kd_mean = float(np.mean(geo_kd_vals)) if geo_kd_vals else None
        geo_delta = (kd_mean - ctrl_mean) if (ctrl_mean is not None and kd_mean is not None) else None

        base_de = _load_de_table(analysis_dir / spec["baseline_file"])
        target_row = base_de.get(gid)

        kd_oligo_de = _load_de_table(analysis_dir / spec["kd_oligo_file"])
        inter_de = _load_de_table(analysis_dir / spec["interaction_file"])
        common_genes = sorted(set(ctrl_oligo_de) & set(kd_oligo_de) & set(inter_de))
        delta_arr = np.asarray([kd_oligo_de[g]["log2FoldChange"] - ctrl_oligo_de[g]["log2FoldChange"] for g in common_genes], dtype=float)
        inter_arr = np.asarray([inter_de[g]["log2FoldChange"] for g in common_genes], dtype=float)
        sp_rho = _safe_spearman(delta_arr, inter_arr)
        pr_r = _safe_pearson(delta_arr, inter_arr)
        nonzero = (np.abs(delta_arr) > 1e-12) & (np.abs(inter_arr) > 1e-12)
        sign_agree = float(np.mean((delta_arr[nonzero] > 0) == (inter_arr[nonzero] > 0))) if np.any(nonzero) else None

        padj_val = target_row["padj"] if target_row else None
        pval_val = target_row["pvalue"] if target_row else None
        if target_row is None:
            padj_status = "target_missing"
            sig_de = False
        elif padj_val is not None:
            padj_status = "adjusted_pvalue_significant" if padj_val <= fdr_threshold else "not_significant"
            sig_de = padj_val <= fdr_threshold
        elif pval_val is not None and pval_val <= fdr_threshold:
            padj_status = "padj_na_cooks_or_filtered_with_significant_raw_pvalue"
            sig_de = True
        else:
            padj_status = "padj_na_and_not_significant"
            sig_de = False

        depleted_de = bool(target_row and target_row["log2FoldChange"] < -1.0 and sig_de)
        depleted_geo = bool(geo_delta is not None and geo_delta < -1.0)
        knockdowns[pert] = {
            "target_gene_id": gid,
            "target_gene_symbol": spec["target_gene_symbol"],
            "geo_mean_log2_control": round(ctrl_mean, 4) if ctrl_mean is not None else None,
            "geo_mean_log2_kd": round(kd_mean, 4) if kd_mean is not None else None,
            "geo_delta_log2": round(geo_delta, 4) if geo_delta is not None else None,
            "deseq2_factorial_baseline_log2fc": round(target_row["log2FoldChange"], 4) if target_row else None,
            "deseq2_factorial_baseline_pvalue": pval_val,
            "deseq2_factorial_baseline_padj": padj_val,
            "deseq2_padj_status": padj_status,
            "target_mrna_depletion_verified": depleted_de and depleted_geo,
            "pairwise_delta_vs_factorial_interaction": {
                "common_gene_count": len(common_genes),
                "spearman_rho": round(sp_rho, 6) if sp_rho is not None else None,
                "pearson_r": round(pr_r, 6) if pr_r is not None else None,
                "nonzero_sign_concordance": round(sign_agree, 6) if sign_agree is not None else None,
            },
        }

    dox_de = _load_de_table(analysis_dir / "supp_table_1_dox50_vs_dox0.csv")
    dox_sig = sum(1 for row in dox_de.values() if row["padj"] is not None and row["padj"] <= fdr_threshold)
    return {
        "knockdowns": knockdowns,
        "dox_control_stratum": {
            "contrast_id": "control_dox50_vs_dox0",
            "sample_count": len(dox_gsms),
            "disjoint_from_oligomycin_factorial": set(dox_gsms).isdisjoint(set(ctrl_oligo_gsms)),
            "gene_count": len(dox_de),
            "significant_gene_count_fdr05": dox_sig,
        },
    }


@contextmanager
def _isolated_api_client(db_path: Path) -> Iterator[Any]:
    ri6_ingest._init_isolated_sqlite_db(db_path)
    prev_db = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path}"

    from dataclasses import replace
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import sessionmaker
    from medusa.api.main import app
    from medusa.database import build_engine, get_session
    from medusa.domain.research_services import seed_core_sources, seed_mechanisms
    from medusa.domain.services import seed_domains
    import medusa.domain.services as domain_services
    from medusa.security import Actor, get_current_actor

    engine = build_engine(f"sqlite:///{db_path}")
    LocalSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with LocalSession() as session:
        seed_domains(session)
        seed_mechanisms(session)
        seed_core_sources(session)

    def override_session():
        session = LocalSession()
        try:
            yield session
        finally:
            session.close()

    prev_overrides = dict(app.dependency_overrides)
    prev_domain_settings = domain_services.settings
    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_current_actor] = lambda: Actor("ri7-concordance-workflow", "researcher")
    domain_services.settings = replace(prev_domain_settings, allow_non_synthetic_data=True)
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(prev_overrides)
        domain_services.settings = prev_domain_settings
        engine.dispose()
        if prev_db is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = prev_db


def run_ri7_coupled_diagnostics(
    *,
    ingest_root: Path,
    envelope_samples: int = 24,
    relative_spread: float = 0.20,
) -> dict[str, Any]:
    """Run live API RI7 identifiability audit and per-knockdown sensitivity envelopes."""
    ingest_root.mkdir(parents=True, exist_ok=True)
    db_path = ingest_root / "medusa_ri7_identifiability.sqlite"
    if db_path.exists():
        db_path.unlink()

    base_context = {
        "species": "Homo sapiens",
        "tissue": "HEK293T cultured cell-line model",
        "cell_type": "HEK293T",
        "model_system": "synthetic_in_silico_coupled_ode",
        "condition": "GSE134986 multi-layer identifiability and envelope diagnostic",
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

    with _isolated_api_client(db_path) as client:
        ident_resp = client.post(
            "/biology/models/coupled-mqc-mtupr/identifiability-audit",
            json={
                "run_id": "BIO-GSE134986-RI7-IDENT",
                "data_scope": "synthetic_only",
                "context": base_context,
                "inputs": base_inputs,
                "perturbation_scenarios": scenarios,
                "compare_layers": True,
                "duration": 10.0,
                "dt": 0.01,
                "max_output_points": 201,
            },
        )
        if ident_resp.status_code != 201:
            raise RuntimeError(f"Identifiability audit failed: {ident_resp.status_code} {ident_resp.text}")
        ident_body = ident_resp.json()
        ident_lineage = client.get("/biology/runs/BIO-GSE134986-RI7-IDENT/lineage")
        if ident_lineage.status_code != 200 or not ident_lineage.json().get("digest_valid"):
            raise RuntimeError("Identifiability run lineage verification failed")

        envelopes: dict[str, Any] = {}
        for spec in ri6_ingest.PERTURBATION_PROBE_SPECS:
            pert = spec["perturbation"]
            run_id = f"BIO-GSE134986-RI7-ENV-{pert}"
            env_resp = client.post(
                "/biology/models/coupled-mqc-mtupr/sensitivity-envelope",
                json={
                    "run_id": run_id,
                    "perturbation_label": f"GSE134986_{pert}_envelope",
                    "data_scope": "synthetic_only",
                    "context": {**base_context, "condition": spec["condition_label"]},
                    "inputs": base_inputs,
                    "modifiers": spec["modifiers"],
                    "relative_spread": relative_spread,
                    "sample_count": envelope_samples,
                    "seed": 2026,
                    "duration": 10.0,
                    "dt": 0.01,
                    "max_output_points": 201,
                },
            )
            if env_resp.status_code != 201:
                raise RuntimeError(f"Sensitivity envelope failed for {pert}: {env_resp.status_code} {env_resp.text}")
            env_body = env_resp.json()
            lineage = client.get(f"/biology/runs/{run_id}/lineage")
            if lineage.status_code != 200 or not lineage.json().get("digest_valid"):
                raise RuntimeError(f"Envelope run lineage verification failed for {run_id}")
            envelopes[pert] = {
                "run_id": env_body["run_id"],
                "run_digest": env_body["run_digest"],
                "digest_valid": env_body["digest_valid"],
                "linkage_manifest_valid": lineage.json()["linkage_manifest_valid"],
                "proxy_envelopes": env_body["envelope"]["proxy_envelopes"],
            }

    return {
        "isolated_sqlite_db": str(db_path),
        "identifiability_run_id": ident_body["run_id"],
        "identifiability_run_digest": ident_body["run_digest"],
        "identifiability_digest_valid": ident_body["digest_valid"],
        "identifiability_linkage_valid": ident_lineage.json()["linkage_manifest_valid"],
        "identifiability": ident_body["identifiability"],
        "sensitivity_envelopes": envelopes,
    }


def audit_concordance(
    *,
    workdir: Path,
    analysis_mode: str = "historical-strict",
    output_dir: Path | None = None,
    report_path: Path | None = None,
    fdr_threshold: float = 0.05,
    envelope_samples: int = 24,
    relative_spread: float = 0.20,
) -> dict[str, Any]:
    """Execute RI7 cross-quantification concordance, knockdown QC, and identifiability audit."""
    work = workdir.resolve()
    manifest_rows = _read_sample_manifest(work)
    geo_deseq = audit_geo_vs_deseq2_samples(work, analysis_mode=analysis_mode, manifest_rows=manifest_rows)
    sample_qc = audit_sample_qc_and_pca(work, manifest_rows=manifest_rows)
    kd_factorial = audit_target_knockdowns_and_factorial_consistency(
        work, analysis_mode=analysis_mode, manifest_rows=manifest_rows, fdr_threshold=fdr_threshold
    )
    ri7_coupled = run_ri7_coupled_diagnostics(
        ingest_root=(output_dir or (work / "api_ingest")).resolve(),
        envelope_samples=envelope_samples,
        relative_spread=relative_spread,
    )

    payload = {
        "schema": "medusa.gse134986.empirical_ri7_concordance_and_identifiability.v1",
        "integration_release": "4.96.0-RI7",
        "study": "GSE134986",
        "analysis_mode": analysis_mode,
        "geo_vs_deseq2_concordance": geo_deseq,
        "sample_qc_and_pca": sample_qc,
        "knockdowns_and_factorial_consistency": kd_factorial,
        "coupled_model_identifiability_and_envelopes": ri7_coupled,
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

    out_path = (report_path or (work / "reports" / "empirical_ri7_concordance_and_identifiability.json")).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_suffix(".json.part")
    tmp_path.write_text(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp_path, out_path)
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit GSE134986 GEO/DESeq2 concordance, knockdown QC, and RI7 model identifiability.")
    parser.add_argument("--workdir", type=Path, default=Path("data/GSE134986"))
    parser.add_argument("--mode", choices=["historical-strict", "modern-reanalysis"], default="historical-strict")
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--report", type=Path, default=None)
    parser.add_argument("--fdr", type=float, default=0.05)
    parser.add_argument("--envelope-samples", type=int, default=24)
    parser.add_argument("--relative-spread", type=float, default=0.20)
    args = parser.parse_args(argv)

    result = audit_concordance(
        workdir=args.workdir,
        analysis_mode=args.mode,
        output_dir=args.output_dir,
        report_path=args.report,
        fdr_threshold=args.fdr,
        envelope_samples=args.envelope_samples,
        relative_spread=args.relative_spread,
    )
    print(json.dumps({
        "integration_release": result["integration_release"],
        "samples_compared_count": result["geo_vs_deseq2_concordance"]["samples_compared_count"],
        "spearman_rho_summary": result["geo_vs_deseq2_concordance"]["spearman_rho_summary"],
        "deseq2_only_outside_geo_matrix_union_count": result["geo_vs_deseq2_concordance"]["deseq2_only_outside_geo_matrix_union_count"],
        "knockdown_verified": {
            k: v["target_mrna_depletion_verified"]
            for k, v in result["knockdowns_and_factorial_consistency"]["knockdowns"].items()
        },
        "identifiability_ranks": result["coupled_model_identifiability_and_envelopes"]["identifiability"]["comparative_summary"]["rank_by_design"],
        "report_sha256": result["report_sha256"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
