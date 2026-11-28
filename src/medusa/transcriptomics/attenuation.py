"""Cross-contrast transcriptomics attenuation and qualitative cross-layer audit helpers."""
from __future__ import annotations

import hashlib
import math
from typing import Any

import numpy as np
from scipy.stats import binomtest, fisher_exact, spearmanr
from scipy.stats import t as student_t

from .pipeline import (
    SIGNATURES,
    canonical_json,
    parse_gmt_and_run_ora,
)

ATTENUATION_ENGINE_VERSION = "0.9.0-ri15"

UNMEASURED_MECHANISTIC_LAYERS = [
    "OMA1 protease activation and DELE1 cleavage",
    "DELE1 cytosolic accumulation and EIF2AK1 (HRI) dimerization/activation",
    "eIF2alpha Ser51 phosphorylation kinetics and translational attenuation flux",
    "ATF4/CHOP protein abundance, nuclear translocation, and promoter occupancy",
    "Cellular oxygen consumption rate (OCR), ATP/ADP ratio, and membrane potential",
    "Mitophagy clearance flux and mitochondrial morphology kinetics",
]


def _safe_spearman(xs: list[float], ys: list[float]) -> dict[str, Any]:
    if len(xs) < 3 or len(ys) < 3 or len(xs) != len(ys):
        return {"n": min(len(xs), len(ys)), "rho": None, "pvalue": None, "status": "insufficient_matched_genes"}
    arr_x = np.asarray(xs, dtype=float)
    arr_y = np.asarray(ys, dtype=float)
    if np.std(arr_x) <= 1e-12 or np.std(arr_y) <= 1e-12:
        return {"n": len(xs), "rho": None, "pvalue": None, "status": "constant_vector"}
    res = spearmanr(arr_x, arr_y)
    rho = float(res.statistic)
    pval = float(res.pvalue)
    return {
        "n": len(xs),
        "rho": rho if math.isfinite(rho) else None,
        "pvalue": pval if math.isfinite(pval) else None,
        "status": "computed" if math.isfinite(rho) else "non_finite",
    }


def _row_significant(row: dict[str, Any], fdr_threshold: float, lfc_threshold: float) -> bool:
    padj = row.get("padj")
    lfc = row.get("log2FoldChange")
    return (
        padj is not None
        and lfc is not None
        and float(padj) <= fdr_threshold
        and abs(float(lfc)) >= lfc_threshold
    )


def evaluate_multi_contrast_ora(
    data: bytes,
    differential_report: dict[str, Any],
    contrast_ids: list[str],
    universe_symbols: set[str],
    fdr_threshold: float,
    lfc_threshold: float,
) -> dict[str, Any]:
    """Run exploratory GMT ORA independently for every declared contrast present in DE results."""
    rows_by_contrast = differential_report.get("rows_by_contrast", {})
    ordered = [cid for cid in contrast_ids if cid in rows_by_contrast]
    if not ordered:
        raise ValueError("No declared contrasts with imported differential results were available for ORA")
    by_contrast: dict[str, Any] = {}
    for cid in ordered:
        by_contrast[cid] = parse_gmt_and_run_ora(
            data, differential_report, cid, universe_symbols, fdr_threshold, lfc_threshold
        )
    first = next(iter(by_contrast.values()))
    return {
        "status": "multi_contrast_exploratory_ora_completed",
        "method": first["method"],
        "multiple_testing": "Benjamini-Hochberg within each contrast across supplied gene sets",
        "contrasts_tested": ordered,
        "contrast_count": len(ordered),
        "contrast_results": by_contrast,
        "limitations": [
            *first["limitations"],
            "Per-contrast BH adjustment is computed separately per contrast and is not adjusted across contrasts.",
        ],
    }


def _fisher_overlap_summary(universe: set[str], group_a: set[str], group_b: set[str]) -> dict[str, Any]:
    """Compute 2x2 Fisher exact overlap statistics for two gene sets within a shared universe."""
    a_u = group_a & universe
    b_u = group_b & universe
    both = len(a_u & b_u)
    a_only = len(a_u - b_u)
    b_only = len(b_u - a_u)
    neither = len(universe - a_u - b_u)
    table = [[both, a_only], [b_only, neither]]
    two_or, two_p = fisher_exact(table, alternative="two-sided")
    _, greater_p = fisher_exact(table, alternative="greater")
    odds_val: float | str | None
    if math.isnan(two_or):
        odds_val = None
    elif math.isinf(two_or):
        odds_val = "inf"
    else:
        odds_val = round(float(two_or), 6)
    return {
        "universe_count": len(universe),
        "group_a_count": len(a_u),
        "group_b_count": len(b_u),
        "overlap_count": both,
        "odds_ratio": odds_val,
        "fisher_p_two_sided": round(float(two_p), 12),
        "fisher_p_greater": round(float(greater_p), 12),
        "contingency_table_2x2": table,
    }


def _classify_basal_stress_stratum(
    *,
    baseline_sig: bool,
    interaction_sig: bool | None,
    basal_sig: bool,
) -> str:
    """Classify a gene by stress baseline, unstressed basal knockdown shift, and interaction significance."""
    if interaction_sig is None:
        if baseline_sig and basal_sig:
            return "baseline_and_basal_shifted"
        if baseline_sig:
            return "baseline_stress_only"
        if basal_sig:
            return "basal_perturbation_only"
        return "non_significant_in_baseline_and_basal"
    if baseline_sig and interaction_sig and not basal_sig:
        return "pure_stress_attenuation"
    if basal_sig and interaction_sig and baseline_sig:
        return "basal_knockdown_pre_shifted_with_baseline_and_interaction"
    if basal_sig and interaction_sig and not baseline_sig:
        return "basal_knockdown_pre_shifted_interaction_without_baseline"
    if (not baseline_sig) and (not basal_sig) and interaction_sig:
        return "de_novo_stress_sensitized"
    if baseline_sig and (not basal_sig) and (not interaction_sig):
        return "stress_response_only_no_interaction"
    if basal_sig and (not interaction_sig):
        return "basal_shift_only_no_interaction"
    return "non_significant_across_contrasts"


def _summarize_panel_attenuation(
    *,
    panel_id: str,
    spec: dict[str, Any],
    base_by_gene: dict[str, dict[str, Any]],
    pert_by_gene: dict[str, dict[str, Any]],
    interaction_by_gene: dict[str, dict[str, Any]] | None,
    confounder_by_gene: dict[str, dict[str, Any]] | None = None,
    confounder_sig_ids: set[str] | None = None,
    spec_universe_ids: set[str] | None = None,
    basal_by_gene: dict[str, dict[str, Any]] | None = None,
    common_ids: list[str],
    fdr_threshold: float,
    lfc_threshold: float,
) -> dict[str, Any]:
    target_genes = {g.strip().upper() for g in spec.get("genes", []) if g.strip()}
    matched_rows = []
    for gid in common_ids:
        b = base_by_gene[gid]
        p = pert_by_gene[gid]
        sym = (b.get("gene_symbol") or p.get("gene_symbol") or "").strip().upper()
        if sym not in target_genes:
            continue
        b_lfc = float(b["log2FoldChange"])
        p_lfc = float(p["log2FoldChange"])
        inter = interaction_by_gene.get(gid) if interaction_by_gene else None
        base_sig = _row_significant(b, fdr_threshold, lfc_threshold)
        inter_sig = (
            _row_significant(inter, fdr_threshold, lfc_threshold)
            if (interaction_by_gene is not None and inter is not None)
            else (False if interaction_by_gene is not None else None)
        )
        row_entry: dict[str, Any] = {
            "gene_id": gid,
            "gene_symbol": sym,
            "baseline_log2FoldChange": b_lfc,
            "baseline_padj": b.get("padj"),
            "baseline_significant": base_sig,
            "perturbed_log2FoldChange": p_lfc,
            "perturbed_padj": p.get("padj"),
            "perturbed_significant": _row_significant(p, fdr_threshold, lfc_threshold),
            "delta_log2FoldChange": p_lfc - b_lfc,
            "interaction_log2FoldChange": float(inter["log2FoldChange"]) if inter else None,
            "interaction_padj": inter.get("padj") if inter else None,
        }
        if confounder_by_gene is not None:
            conf_row = confounder_by_gene.get(gid)
            row_entry["confounder_log2FoldChange"] = (
                float(conf_row["log2FoldChange"]) if conf_row and conf_row.get("log2FoldChange") is not None else None
            )
            row_entry["confounder_padj"] = conf_row.get("padj") if conf_row else None
            row_entry["confounder_significant"] = (
                _row_significant(conf_row, fdr_threshold, lfc_threshold) if conf_row else False
            )
        if basal_by_gene is not None:
            basal_row = basal_by_gene.get(gid)
            basal_sig = _row_significant(basal_row, fdr_threshold, lfc_threshold) if basal_row else False
            row_entry["basal_perturbation_log2FoldChange"] = (
                float(basal_row["log2FoldChange"]) if basal_row and basal_row.get("log2FoldChange") is not None else None
            )
            row_entry["basal_perturbation_padj"] = basal_row.get("padj") if basal_row else None
            row_entry["basal_perturbation_significant"] = basal_sig
            row_entry["factorial_stratum"] = _classify_basal_stress_stratum(
                baseline_sig=base_sig,
                interaction_sig=inter_sig,
                basal_sig=basal_sig,
            )
        matched_rows.append(row_entry)

    if not matched_rows:
        out_empty: dict[str, Any] = {
            "signature_id": panel_id,
            "label": spec.get("label", panel_id),
            "panel_source": spec.get("panel_source", "builtin_candidate_signature"),
            "candidate_model_proxy": spec.get("candidate_model_proxy"),
            "matched_gene_count": 0,
            "baseline_significant_count": 0,
            "perturbed_significant_count": 0,
            "baseline_positive_count": 0,
            "baseline_negative_count": 0,
            "baseline_direction_coherence": None,
            "baseline_dominant_direction": "none",
            "mean_baseline_log2fc": None,
            "mean_perturbed_log2fc": None,
            "mean_abs_ratio_perturbed_to_baseline": None,
            "directional_attenuation_fraction": None,
            "classification": "no_panel_genes_matched",
            "coherence_classification": "no_panel_genes_matched",
            "genes": [],
            "limitation": spec.get("limitation", ""),
        }
        if confounder_by_gene is not None:
            out_empty["confounder_overlap"] = {
                "matched_in_confounder_count": 0,
                "confounder_significant_count": 0,
                "baseline_and_confounder_significant_count": 0,
                "baseline_only_specific_count": 0,
                "same_direction_as_baseline_count": 0,
                "opposite_direction_from_baseline_count": 0,
                "mean_confounder_log2fc": None,
                "fisher_overlap_against_common_universe": None,
                "specificity_classification": "no_panel_genes_matched",
            }
        if basal_by_gene is not None:
            out_empty["basal_perturbation_overlap"] = {
                "matched_in_basal_count": 0,
                "basal_significant_count": 0,
                "mean_basal_perturbation_log2fc": None,
                "mean_abs_basal_perturbation_log2fc": None,
                "fraction_interacting_genes_basally_shifted": None,
                "stratum_counts": {},
            }
        return out_empty

    base_lfcs = [r["baseline_log2FoldChange"] for r in matched_rows]
    pert_lfcs = [r["perturbed_log2FoldChange"] for r in matched_rows]
    mean_base = float(np.mean(base_lfcs))
    mean_pert = float(np.mean(pert_lfcs))
    mean_abs_base = float(np.mean(np.abs(base_lfcs)))
    mean_abs_pert = float(np.mean(np.abs(pert_lfcs)))
    abs_ratio = (mean_abs_pert / mean_abs_base) if mean_abs_base > 1e-12 else None

    pos_count = sum(1 for val in base_lfcs if val > 0)
    neg_count = sum(1 for val in base_lfcs if val < 0)
    coherence = float(max(pos_count, neg_count) / len(matched_rows))
    if coherence >= 0.70 and pos_count > neg_count:
        dominant_direction = "upregulated"
    elif coherence >= 0.70 and neg_count > pos_count:
        dominant_direction = "downregulated"
    else:
        dominant_direction = "mixed"

    # Measure aligned response retention relative to the dominant baseline shift direction.
    if abs(mean_base) > 0.15:
        retention = mean_pert / mean_base
        attenuation_frac = 1.0 - retention
        if attenuation_frac >= 0.20:
            classification = "attenuated_toward_baseline"
        elif attenuation_frac <= -0.20:
            classification = "amplified_beyond_baseline"
        else:
            classification = "preserved_directionally"
    else:
        attenuation_frac = None
        classification = "insufficient_baseline_shift"

    if classification == "attenuated_toward_baseline":
        if attenuation_frac is not None and attenuation_frac > 1.15:
            coherence_classification = "overshoot_or_baseline_reversal"
        elif dominant_direction == "upregulated":
            coherence_classification = "coherent_induction_attenuated"
        elif dominant_direction == "downregulated":
            coherence_classification = "coherent_repression_attenuated"
        else:
            coherence_classification = "heterogeneous_baseline_direction_attenuated"
    else:
        coherence_classification = classification

    matched_rows.sort(key=lambda r: (-abs(r["baseline_log2FoldChange"]), r["gene_symbol"]))
    out: dict[str, Any] = {
        "signature_id": panel_id,
        "label": spec.get("label", panel_id),
        "panel_source": spec.get("panel_source", "builtin_candidate_signature"),
        "candidate_model_proxy": spec.get("candidate_model_proxy"),
        "matched_gene_count": len(matched_rows),
        "baseline_significant_count": sum(1 for r in matched_rows if r["baseline_significant"]),
        "perturbed_significant_count": sum(1 for r in matched_rows if r["perturbed_significant"]),
        "baseline_positive_count": pos_count,
        "baseline_negative_count": neg_count,
        "baseline_direction_coherence": round(coherence, 6),
        "baseline_dominant_direction": dominant_direction,
        "mean_baseline_log2fc": mean_base,
        "mean_perturbed_log2fc": mean_pert,
        "mean_abs_baseline_log2fc": mean_abs_base,
        "mean_abs_perturbed_log2fc": mean_abs_pert,
        "mean_abs_ratio_perturbed_to_baseline": abs_ratio,
        "directional_attenuation_fraction": attenuation_frac,
        "classification": classification,
        "coherence_classification": coherence_classification,
        "genes": matched_rows,
        "limitation": spec.get("limitation", ""),
    }
    if interaction_by_gene is not None:
        opposed = sum(
            1 for r in matched_rows
            if r["interaction_log2FoldChange"] is not None
            and r["baseline_log2FoldChange"] != 0
            and (r["interaction_log2FoldChange"] * r["baseline_log2FoldChange"] < 0)
        )
        sig_inter = sum(
            1 for r in matched_rows
            if r["interaction_padj"] is not None and float(r["interaction_padj"]) <= fdr_threshold
        )
        out["interaction_opposed_baseline_direction_count"] = opposed
        out["interaction_significant_count"] = sig_inter

    if confounder_by_gene is not None and confounder_sig_ids is not None and spec_universe_ids is not None:
        conf_lfcs = [r["confounder_log2FoldChange"] for r in matched_rows if r.get("confounder_log2FoldChange") is not None]
        base_sig_count = out["baseline_significant_count"]
        conf_sig_count = sum(1 for r in matched_rows if r.get("confounder_significant"))
        both_sig_count = sum(1 for r in matched_rows if r["baseline_significant"] and r.get("confounder_significant"))
        base_only_count = sum(1 for r in matched_rows if r["baseline_significant"] and not r.get("confounder_significant"))
        same_dir_count = sum(
            1 for r in matched_rows
            if r["baseline_significant"]
            and r.get("confounder_significant")
            and r.get("confounder_log2FoldChange") is not None
            and r["baseline_log2FoldChange"] * float(r["confounder_log2FoldChange"]) > 0
        )
        opp_dir_count = sum(
            1 for r in matched_rows
            if r["baseline_significant"]
            and r.get("confounder_significant")
            and r.get("confounder_log2FoldChange") is not None
            and r["baseline_log2FoldChange"] * float(r["confounder_log2FoldChange"]) < 0
        )
        panel_ids_in_universe = {r["gene_id"] for r in matched_rows} & spec_universe_ids
        fisher_panel = (
            _fisher_overlap_summary(spec_universe_ids, panel_ids_in_universe, confounder_sig_ids)
            if spec_universe_ids and panel_ids_in_universe
            else None
        )
        if base_sig_count == 0 and conf_sig_count == 0:
            spec_cls = "non_significant_in_baseline_and_confounder"
        elif base_sig_count == 0 and conf_sig_count > 0:
            spec_cls = "confounder_only_no_baseline_shift"
        elif both_sig_count == 0:
            spec_cls = "baseline_dominant_confounder_depleted"
        elif both_sig_count / max(base_sig_count, 1) >= 0.50:
            spec_cls = "shared_with_confounder"
        else:
            spec_cls = "partially_shared_with_confounder"
        out["confounder_overlap"] = {
            "matched_in_confounder_count": len(conf_lfcs),
            "confounder_significant_count": conf_sig_count,
            "baseline_and_confounder_significant_count": both_sig_count,
            "baseline_only_specific_count": base_only_count,
            "same_direction_as_baseline_count": same_dir_count,
            "opposite_direction_from_baseline_count": opp_dir_count,
            "mean_confounder_log2fc": round(float(np.mean(conf_lfcs)), 6) if conf_lfcs else None,
            "fisher_overlap_against_common_universe": fisher_panel,
            "specificity_classification": spec_cls,
        }
    if basal_by_gene is not None:
        basal_lfcs = [
            r["basal_perturbation_log2FoldChange"]
            for r in matched_rows
            if r.get("basal_perturbation_log2FoldChange") is not None
        ]
        stratum_counts: dict[str, int] = {}
        for r in matched_rows:
            st = str(r.get("factorial_stratum") or "unknown")
            stratum_counts[st] = stratum_counts.get(st, 0) + 1
        inter_total = (
            stratum_counts.get("pure_stress_attenuation", 0)
            + stratum_counts.get("basal_knockdown_pre_shifted_with_baseline_and_interaction", 0)
            + stratum_counts.get("basal_knockdown_pre_shifted_interaction_without_baseline", 0)
            + stratum_counts.get("de_novo_stress_sensitized", 0)
        )
        inter_basal = (
            stratum_counts.get("basal_knockdown_pre_shifted_with_baseline_and_interaction", 0)
            + stratum_counts.get("basal_knockdown_pre_shifted_interaction_without_baseline", 0)
        )
        out["basal_perturbation_overlap"] = {
            "matched_in_basal_count": len(basal_lfcs),
            "basal_significant_count": sum(1 for r in matched_rows if r.get("basal_perturbation_significant")),
            "mean_basal_perturbation_log2fc": round(float(np.mean(basal_lfcs)), 6) if basal_lfcs else None,
            "mean_abs_basal_perturbation_log2fc": (
                round(float(np.mean(np.abs(basal_lfcs))), 6) if basal_lfcs else None
            ),
            "fraction_interacting_genes_basally_shifted": (
                round(inter_basal / inter_total, 6) if inter_total > 0 else None
            ),
            "stratum_counts": dict(sorted(stratum_counts.items())),
        }
    return out


def evaluate_perturbation_attenuation(
    *,
    differential_report: dict[str, Any],
    baseline_contrast_id: str,
    perturbed_contrast_id: str,
    interaction_contrast_id: str | None = None,
    confounder_contrast_id: str | None = None,
    basal_perturbation_contrast_id: str | None = None,
    fdr_threshold: float = 0.05,
    lfc_threshold: float = 0.0,
    gene_panels: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Compare baseline-stress and perturbed-stress DE contrasts descriptively across gene panels."""
    if baseline_contrast_id == perturbed_contrast_id:
        raise ValueError("baseline_contrast_id and perturbed_contrast_id must be distinct")
    rows_by_contrast = differential_report.get("rows_by_contrast", {})
    for cid in (baseline_contrast_id, perturbed_contrast_id):
        if cid not in rows_by_contrast:
            raise ValueError(f"Contrast '{cid}' was not found in imported differential results")
    interaction_by_gene: dict[str, dict[str, Any]] | None = None
    if interaction_contrast_id:
        if interaction_contrast_id not in rows_by_contrast:
            raise ValueError(f"Interaction contrast '{interaction_contrast_id}' was not found in imported differential results")
        interaction_by_gene = {row["gene_id"]: row for row in rows_by_contrast[interaction_contrast_id]}

    base_by_gene = {row["gene_id"]: row for row in rows_by_contrast[baseline_contrast_id]}
    pert_by_gene = {row["gene_id"]: row for row in rows_by_contrast[perturbed_contrast_id]}
    common_ids = sorted(set(base_by_gene) & set(pert_by_gene))
    if not common_ids:
        raise ValueError("No overlapping gene_id rows exist between the compared contrasts")

    confounder_by_gene: dict[str, dict[str, Any]] | None = None
    confounder_sig_ids: set[str] | None = None
    spec_universe_ids: set[str] | None = None
    global_confounder_summary: dict[str, Any] | None = None
    if confounder_contrast_id:
        if confounder_contrast_id in {baseline_contrast_id, perturbed_contrast_id}:
            raise ValueError("confounder_contrast_id must differ from baseline_contrast_id and perturbed_contrast_id")
        if confounder_contrast_id not in rows_by_contrast:
            raise ValueError(f"Confounder contrast '{confounder_contrast_id}' was not found in imported differential results")
        confounder_by_gene = {row["gene_id"]: row for row in rows_by_contrast[confounder_contrast_id]}
        spec_universe_ids = set(common_ids) & set(confounder_by_gene)
        if not spec_universe_ids:
            raise ValueError("No overlapping gene_id rows exist with the supplied confounder contrast")
        confounder_sig_ids = {
            gid for gid in spec_universe_ids
            if _row_significant(confounder_by_gene[gid], fdr_threshold, lfc_threshold)
        }
        base_sig_in_spec = {
            gid for gid in spec_universe_ids
            if _row_significant(base_by_gene[gid], fdr_threshold, lfc_threshold)
        }
        global_fisher = _fisher_overlap_summary(spec_universe_ids, base_sig_in_spec, confounder_sig_ids)
        shared_ids = base_sig_in_spec & confounder_sig_ids
        same_dir_global = sum(
            1 for gid in shared_ids
            if float(base_by_gene[gid]["log2FoldChange"]) * float(confounder_by_gene[gid]["log2FoldChange"]) > 0
        )
        global_confounder_summary = {
            "confounder_contrast_id": confounder_contrast_id,
            "shared_universe_count": len(spec_universe_ids),
            "baseline_significant_in_universe": len(base_sig_in_spec),
            "confounder_significant_in_universe": len(confounder_sig_ids),
            "shared_significant_count": len(shared_ids),
            "shared_same_direction_count": same_dir_global,
            "shared_opposite_direction_count": len(shared_ids) - same_dir_global,
            "fisher_overlap": global_fisher,
        }

    basal_by_gene: dict[str, dict[str, Any]] | None = None
    global_basal_summary: dict[str, Any] | None = None
    if basal_perturbation_contrast_id:
        taken = {
            cid for cid in (
                baseline_contrast_id,
                perturbed_contrast_id,
                interaction_contrast_id,
                confounder_contrast_id,
            )
            if cid
        }
        if basal_perturbation_contrast_id in taken:
            raise ValueError("basal_perturbation_contrast_id must differ from baseline, perturbed, interaction, and confounder contrasts")
        if basal_perturbation_contrast_id not in rows_by_contrast:
            raise ValueError(f"Basal perturbation contrast '{basal_perturbation_contrast_id}' was not found in imported differential results")
        basal_by_gene = {row["gene_id"]: row for row in rows_by_contrast[basal_perturbation_contrast_id]}
        basal_universe = sorted(
            (set(common_ids) & set(basal_by_gene))
            & (set(interaction_by_gene) if interaction_by_gene is not None else set(common_ids))
        )
        if not basal_universe:
            raise ValueError("No overlapping gene_id rows exist with the supplied basal perturbation contrast")
        stratum_counts: dict[str, int] = {}
        basal_lfcs_u: list[float] = []
        base_lfcs_u: list[float] = []
        basal_sig_set: set[str] = set()
        for gid in basal_universe:
            b_row = base_by_gene[gid]
            basal_row = basal_by_gene[gid]
            inter_row = interaction_by_gene[gid] if interaction_by_gene is not None else None
            b_sig = _row_significant(b_row, fdr_threshold, lfc_threshold)
            basal_sig = _row_significant(basal_row, fdr_threshold, lfc_threshold)
            if basal_sig:
                basal_sig_set.add(gid)
            inter_sig = (
                _row_significant(inter_row, fdr_threshold, lfc_threshold)
                if inter_row is not None
                else None
            )
            st = _classify_basal_stress_stratum(
                baseline_sig=b_sig,
                interaction_sig=inter_sig,
                basal_sig=basal_sig,
            )
            stratum_counts[st] = stratum_counts.get(st, 0) + 1
            basal_lfcs_u.append(float(basal_row["log2FoldChange"]))
            base_lfcs_u.append(float(b_row["log2FoldChange"]))
        inter_sig_total = (
            stratum_counts.get("pure_stress_attenuation", 0)
            + stratum_counts.get("basal_knockdown_pre_shifted_with_baseline_and_interaction", 0)
            + stratum_counts.get("basal_knockdown_pre_shifted_interaction_without_baseline", 0)
            + stratum_counts.get("de_novo_stress_sensitized", 0)
        )
        inter_with_basal = (
            stratum_counts.get("basal_knockdown_pre_shifted_with_baseline_and_interaction", 0)
            + stratum_counts.get("basal_knockdown_pre_shifted_interaction_without_baseline", 0)
        )
        global_basal_summary = {
            "basal_perturbation_contrast_id": basal_perturbation_contrast_id,
            "shared_universe_count": len(basal_universe),
            "basal_significant_count": len(basal_sig_set),
            "mean_abs_basal_log2fc": round(float(np.mean(np.abs(basal_lfcs_u))), 6),
            "spearman_basal_vs_baseline": _safe_spearman(basal_lfcs_u, base_lfcs_u),
            "interaction_significant_total": inter_sig_total if interaction_by_gene is not None else None,
            "interaction_significant_basally_shifted_count": (
                inter_with_basal if interaction_by_gene is not None else None
            ),
            "interaction_significant_basally_shifted_fraction": (
                round(inter_with_basal / inter_sig_total, 6)
                if interaction_by_gene is not None and inter_sig_total > 0
                else None
            ),
            "stratum_counts": dict(sorted(stratum_counts.items())),
        }

    base_sig_ids = [gid for gid in common_ids if _row_significant(base_by_gene[gid], fdr_threshold, lfc_threshold)]
    sig_reduced_mag = 0
    sig_lost_fdr = 0
    sig_reversed_sign = 0
    for gid in base_sig_ids:
        b = base_by_gene[gid]
        p = pert_by_gene[gid]
        b_lfc = float(b["log2FoldChange"])
        p_lfc = float(p["log2FoldChange"])
        if abs(p_lfc) < abs(b_lfc):
            sig_reduced_mag += 1
        if not _row_significant(p, fdr_threshold, lfc_threshold):
            sig_lost_fdr += 1
        if b_lfc * p_lfc < 0:
            sig_reversed_sign += 1

    all_base_lfc = [float(base_by_gene[g]["log2FoldChange"]) for g in common_ids]
    all_pert_lfc = [float(pert_by_gene[g]["log2FoldChange"]) for g in common_ids]
    same_sign = sum(1 for a, b in zip(all_base_lfc, all_pert_lfc) if (a > 0 and b > 0) or (a < 0 and b < 0))
    nonzero_pairs = sum(1 for a, b in zip(all_base_lfc, all_pert_lfc) if a != 0 and b != 0)

    panels = gene_panels if gene_panels is not None else SIGNATURES
    panel_reports = [
        _summarize_panel_attenuation(
            panel_id=pid,
            spec=spec,
            base_by_gene=base_by_gene,
            pert_by_gene=pert_by_gene,
            interaction_by_gene=interaction_by_gene,
            confounder_by_gene=confounder_by_gene,
            confounder_sig_ids=confounder_sig_ids,
            spec_universe_ids=spec_universe_ids,
            basal_by_gene=basal_by_gene,
            common_ids=common_ids,
            fdr_threshold=fdr_threshold,
            lfc_threshold=lfc_threshold,
        )
        for pid, spec in panels.items()
    ]

    report_out: dict[str, Any] = {
        "engine_version": ATTENUATION_ENGINE_VERSION,
        "status": "descriptive_attenuation_computed",
        "baseline_contrast_id": baseline_contrast_id,
        "perturbed_contrast_id": perturbed_contrast_id,
        "interaction_contrast_id": interaction_contrast_id,
        "thresholds": {"fdr_threshold": fdr_threshold, "absolute_log2_fold_change_threshold": lfc_threshold},
        "global_comparison": {
            "common_gene_count": len(common_ids),
            "sign_concordance_fraction": (same_sign / nonzero_pairs) if nonzero_pairs else None,
            "spearman_all_genes": _safe_spearman(all_base_lfc, all_pert_lfc),
            "baseline_significant_gene_count": len(base_sig_ids),
            "spearman_baseline_significant": _safe_spearman(
                [float(base_by_gene[g]["log2FoldChange"]) for g in base_sig_ids],
                [float(pert_by_gene[g]["log2FoldChange"]) for g in base_sig_ids],
            ),
            "baseline_significant_reduced_magnitude_count": sig_reduced_mag,
            "baseline_significant_lost_significance_count": sig_lost_fdr,
            "baseline_significant_reversed_sign_count": sig_reversed_sign,
        },
        "panels": panel_reports,
        "scientific_scope": {
            "statistics_computed_by_medusa": False,
            "parameter_calibration_performed": False,
            "mechanistic_validation_claimed": False,
            "clinical_use_authorized": False,
        },
        "interpretation": (
            "Descriptive comparison of externally computed differential-expression contrasts. "
            "Attenuation metrics summarize fold-change changes and adjusted-p overlaps; "
            "they do not prove pathway causality, protein activity, or parameter validity."
        ),
    }
    if global_confounder_summary is not None:
        report_out["confounder_contrast_id"] = confounder_contrast_id
        report_out["confounder_specificity"] = global_confounder_summary
    if global_basal_summary is not None:
        report_out["basal_perturbation_contrast_id"] = basal_perturbation_contrast_id
        report_out["basal_perturbation_decomposition"] = global_basal_summary
    return report_out


def _extract_state_dict(run_payload: dict[str, Any], key: str) -> dict[str, Any]:
    """Extract a named ODE state snapshot from a persisted run wrapper or raw simulation payload."""
    if isinstance(run_payload.get(key), dict):
        return run_payload[key]
    if isinstance(run_payload.get("result"), dict) and isinstance(run_payload["result"].get(key), dict):
        return run_payload["result"][key]
    if isinstance(run_payload.get("summary"), dict) and isinstance(run_payload["summary"].get(key), dict):
        return run_payload["summary"][key]
    return {}


def _extract_final_state(run_payload: dict[str, Any]) -> dict[str, Any]:
    """Extract final ODE state values from a persisted run wrapper or raw simulation payload."""
    return _extract_state_dict(run_payload, "final_state")


def audit_cross_layer_concordance(
    *,
    analysis_id: str,
    dataset_id: str,
    data_scope: str,
    attenuation_report: dict[str, Any],
    baseline_run: dict[str, Any] | None = None,
    perturbed_run: dict[str, Any] | None = None,
    baseline_run_id: str | None = None,
    perturbed_run_id: str | None = None,
) -> dict[str, Any]:
    """Produce a qualitative, non-calibrating concordance audit between transcript panels and ODE proxy runs."""
    proxy_checks: list[dict[str, Any]] = []
    if baseline_run is not None and perturbed_run is not None:
        base_init = _extract_state_dict(baseline_run, "initial_state")
        base_final = _extract_final_state(baseline_run)
        pert_final = _extract_final_state(perturbed_run)
        for panel in attenuation_report.get("panels", []):
            proxy = panel.get("candidate_model_proxy")
            if not proxy or proxy not in base_final or proxy not in pert_final:
                continue
            sim_base = float(base_final[proxy])
            sim_pert = float(pert_final[proxy])
            sim_delta = sim_pert - sim_base
            sim_stress_delta = (float(base_final[proxy]) - float(base_init[proxy])) if proxy in base_init else None
            classification = panel.get("classification")
            coherence_cls = panel.get("coherence_classification")
            if classification == "attenuated_toward_baseline" and sim_delta < -1e-6:
                consistency = "directionally_consistent_attenuation"
            elif classification == "amplified_beyond_baseline" and sim_delta > 1e-6:
                consistency = "directionally_consistent_amplification"
            elif classification in {"preserved_directionally", "insufficient_baseline_shift"}:
                consistency = "not_strongly_differentiated"
            else:
                consistency = "directionally_discordant_or_ambiguous"

            mean_base_lfc = panel.get("mean_baseline_log2fc")
            coherence_val = panel.get("baseline_direction_coherence")
            polarity_aligned: bool | None = None
            if (
                mean_base_lfc is not None
                and sim_stress_delta is not None
                and abs(sim_stress_delta) > 1e-6
                and coherence_val is not None
            ):
                polarity_aligned = bool((float(mean_base_lfc) * sim_stress_delta > 0.0) and float(coherence_val) >= 0.70)

            proxy_checks.append({
                "signature_id": panel["signature_id"],
                "candidate_model_proxy": proxy,
                "transcript_panel_classification": classification,
                "coherence_classification": coherence_cls,
                "baseline_direction_coherence": coherence_val,
                "baseline_dominant_direction": panel.get("baseline_dominant_direction"),
                "directional_attenuation_fraction": panel.get("directional_attenuation_fraction"),
                "simulated_baseline_final": sim_base,
                "simulated_perturbed_final": sim_pert,
                "simulated_delta": sim_delta,
                "simulated_baseline_stress_delta": sim_stress_delta,
                "empirical_baseline_polarity_aligned_with_proxy": polarity_aligned,
                "baseline_reversal_or_overshoot": coherence_cls == "overshoot_or_baseline_reversal",
                "qualitative_status": consistency,
            })

    consistent_count = sum(1 for item in proxy_checks if str(item["qualitative_status"]).startswith("directionally_consistent"))
    discordant_count = sum(1 for item in proxy_checks if item["qualitative_status"] == "directionally_discordant_or_ambiguous")
    coherent_aligned_count = sum(
        1
        for item in proxy_checks
        if str(item["qualitative_status"]).startswith("directionally_consistent")
        and item.get("empirical_baseline_polarity_aligned_with_proxy") is not False
        and not item.get("baseline_reversal_or_overshoot")
    )
    polarity_discordant_count = sum(
        1
        for item in proxy_checks
        if item.get("empirical_baseline_polarity_aligned_with_proxy") is False
        or item.get("baseline_reversal_or_overshoot")
    )
    has_paired_runs = baseline_run is not None and perturbed_run is not None
    return {
        "schema": "medusa.transcriptomics.interpretive_audit.v1",
        "engine_version": ATTENUATION_ENGINE_VERSION,
        "analysis_id": analysis_id,
        "dataset_id": dataset_id,
        "data_scope": data_scope,
        "model_linkage": {
            "baseline_run_id": baseline_run_id,
            "perturbed_run_id": perturbed_run_id,
            "paired_ode_comparison_evaluated": has_paired_runs,
            "note": (
                "Simulated runs come from synthetic_only mathematical ODE surrogates; "
                "comparison checks sign/direction only and never calibrates ODE parameters."
            ),
        },
        "attenuation_summary": attenuation_report,
        "qualitative_proxy_checks": proxy_checks,
        "proxy_check_summary": {
            "evaluated_count": len(proxy_checks),
            "directionally_consistent_count": consistent_count,
            "discordant_or_ambiguous_count": discordant_count,
            "coherent_aligned_consistent_count": coherent_aligned_count,
            "heterogeneous_or_polarity_discordant_count": polarity_discordant_count,
        },
        "unmeasured_mechanistic_layers": list(UNMEASURED_MECHANISTIC_LAYERS),
        "calibration_gate": {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": "Cross-layer transcriptomics audit is interpretive only; paired proteomic/bioenergetic readouts and identifiability verification are required before any calibration.",
        },
        "scientific_scope": {
            "statistics_computed_by_medusa": False,
            "parameter_calibration_performed": False,
            "mechanistic_validation_claimed": False,
            "clinical_use_authorized": False,
        },
    }



SAMPLE_COVARIANCE_VIF_BIFURCATION_SCHEMA = "medusa.transcriptomics.sample_covariance_vif_bifurcation.v1"


def _build_within_condition_residual_unit_matrix(*, expr_ctx: dict[str, Any]) -> dict[str, Any]:
    """Build pooled within-condition normalized residual vectors and replicate variances per gene."""
    by_condition: dict[str, list[dict[str, Any]]] = expr_ctx["by_condition"]
    filtered_mat: np.ndarray = expr_ctx["filtered_mat"]
    expressed_gene_ids: list[str] = expr_ctx["expressed_gene_ids"]
    sample_col_idx: dict[str, int] = expr_ctx["sample_col_idx"]

    replicated_conds = [cond for cond in expr_ctx["sorted_conditions"] if len(by_condition[cond]) >= 2]
    if not replicated_conds:
        raise ValueError("Expression matrix requires at least one condition with >= 2 replicates for residual covariance")

    residual_blocks: list[np.ndarray] = []
    cond_stats: dict[str, dict[str, Any]] = {}
    total_samples = 0
    for cond in replicated_conds:
        cols = [sample_col_idx[str(s["sample_id"])] for s in by_condition[cond]]
        n_c = len(cols)
        block = filtered_mat[:, cols]
        means = np.mean(block, axis=1, keepdims=True)
        residual_blocks.append(block - means)
        var_vec = np.var(block, axis=1, ddof=1)
        cond_stats[cond] = {"n": n_c, "var": var_vec}
        total_samples += n_c

    df_res = total_samples - len(replicated_conds)
    if df_res < 2:
        raise ValueError("Pooled within-condition residual degrees of freedom must be >= 2")

    res_mat = np.hstack(residual_blocks)
    norms = np.linalg.norm(res_mat, axis=1)
    valid_mask = np.isfinite(norms) & (norms > 1e-12)
    valid_indices = np.flatnonzero(valid_mask)
    if valid_indices.size < 6:
        raise ValueError("Fewer than 6 genes exhibit non-zero within-condition expression variance")

    u_unit = res_mat[valid_indices, :] / norms[valid_indices, None]
    gene_to_unit_row = {expressed_gene_ids[int(g_idx)]: int(u_row) for u_row, g_idx in enumerate(valid_indices)}
    gene_to_full_row = {gid: int(idx) for idx, gid in enumerate(expressed_gene_ids)}
    return {
        "replicated_conditions": replicated_conds,
        "replicated_condition_count": len(replicated_conds),
        "replicated_sample_count": total_samples,
        "within_condition_df": df_res,
        "expressed_gene_count": len(expressed_gene_ids),
        "valid_variance_gene_count": int(valid_indices.size),
        "zero_variance_genes_excluded": int(len(expressed_gene_ids) - int(valid_indices.size)),
        "u_unit": u_unit,
        "gene_to_unit_row": gene_to_unit_row,
        "gene_to_full_row": gene_to_full_row,
        "cond_stats": cond_stats,
    }


def _compute_panel_vif_and_camera(
    *,
    gene_ids: list[str],
    z_by_gene: dict[str, float],
    row_lookup: dict[str, dict[str, Any]],
    panel_map: dict[str, dict[str, Any]],
    res_ctx: dict[str, Any],
    fdr_threshold: float,
) -> list[dict[str, Any]]:
    """Compute exact O(m*N) inter-gene VIF and CAMERA competitive statistics for residual localization panels."""
    valid_gene_ids = [gid for gid in gene_ids if gid in z_by_gene]
    n = len(valid_gene_ids)
    if n < 6:
        return []
    z_vec = np.asarray([float(z_by_gene[gid]) for gid in valid_gene_ids], dtype=float)
    panel_indices, _ = _match_gene_panel_memberships(gene_ids=valid_gene_ids, row_lookup=row_lookup, panel_map=panel_map)
    if not panel_indices:
        return []

    u_unit: np.ndarray = res_ctx["u_unit"]
    gene_to_unit_row: dict[str, int] = res_ctx["gene_to_unit_row"]
    df_res = int(res_ctx["within_condition_df"])
    all_idx_set = set(range(n))

    rows: list[dict[str, Any]] = []
    p_naive: list[float] = []
    p_vif_self: list[float] = []
    p_camera: list[float] = []
    for pid, idxs in panel_indices.items():
        m = len(idxs)
        z_p = z_vec[idxs]
        mean_p = float(np.mean(z_p))
        naive_z = math.sqrt(m) * mean_p
        naive_p = float(math.erfc(abs(naive_z) / math.sqrt(2.0)))

        unit_rows = [gene_to_unit_row[valid_gene_ids[i]] for i in idxs if valid_gene_ids[i] in gene_to_unit_row]
        m_corr = len(unit_rows)
        if m_corr >= 2:
            u_sum = np.sum(u_unit[unit_rows, :], axis=0)
            vif_raw = float(np.dot(u_sum, u_sum)) / float(m_corr)
            mean_rho = (vif_raw - 1.0) / float(m_corr - 1)
            vif_eff = max(1.0, vif_raw)
        else:
            vif_raw = 1.0
            mean_rho = 0.0
            vif_eff = 1.0

        vif_self_z = naive_z / math.sqrt(vif_eff)
        vif_self_p = float(math.erfc(abs(vif_self_z) / math.sqrt(2.0)))

        comp_idxs = sorted(all_idx_set - set(idxs))
        if len(comp_idxs) >= 2:
            z_c = z_vec[comp_idxs]
            mean_c = float(np.mean(z_c))
            ss_p = float(np.sum((z_p - mean_p) ** 2))
            ss_c = float(np.sum((z_c - mean_c) ** 2))
            s_pooled = math.sqrt(max((ss_p + ss_c) / float(max(n - 2, 1)), 1e-12))
            se_cam = s_pooled * math.sqrt((vif_eff / float(m)) + (1.0 / float(len(comp_idxs))))
            camera_t = (mean_p - mean_c) / max(se_cam, 1e-12)
            camera_p = float(2.0 * student_t.sf(abs(camera_t), df=df_res))
        else:
            s_pooled = None
            camera_t = None
            camera_p = 1.0

        rows.append({
            "panel_id": pid,
            "panel_source": str((panel_map.get(pid) or {}).get("panel_source", "custom")),
            "matched_gene_count": m,
            "expression_matched_gene_count": m_corr,
            "mean_standardized_residual_z": round(mean_p, 4),
            "mean_intergene_correlation": round(mean_rho, 6),
            "variance_inflation_factor_raw": round(vif_raw, 4),
            "variance_inflation_factor_effective": round(vif_eff, 4),
            "naive_z_score": round(naive_z, 4),
            "naive_p_two_sided": round(naive_p, 10),
            "vif_self_contained_z_score": round(vif_self_z, 4),
            "vif_self_contained_p_two_sided": round(vif_self_p, 10),
            "pooled_within_partition_sd": (round(s_pooled, 4) if s_pooled is not None else None),
            "camera_t_stat": (round(camera_t, 4) if camera_t is not None else None),
            "camera_df": df_res,
            "camera_p_two_sided": round(camera_p, 10),
        })
        p_naive.append(naive_p)
        p_vif_self.append(vif_self_p)
        p_camera.append(camera_p)

    q_naive = _benjamini_hochberg(p_naive)
    q_vif_self = _benjamini_hochberg(p_vif_self)
    q_camera = _benjamini_hochberg(p_camera)
    for row, qn, qv, qc in zip(rows, q_naive, q_vif_self, q_camera):
        row["naive_padj_bh"] = round(qn, 10)
        row["vif_self_contained_padj_bh"] = round(qv, 10)
        row["camera_padj_bh"] = round(qc, 10)
        n_sig = qn <= fdr_threshold
        v_sig = qv <= fdr_threshold
        c_sig = (row["camera_t_stat"] is not None) and (qc <= fdr_threshold)
        row["naive_significant"] = n_sig
        row["vif_self_contained_significant"] = v_sig
        row["camera_significant"] = c_sig
        if c_sig and v_sig:
            cls = "survives_vif_and_camera"
        elif v_sig:
            cls = "survives_vif_self_only"
        elif n_sig:
            cls = "coexpression_inflated_naive_only"
        else:
            cls = "not_significant"
        row["coexpression_inflation_classification"] = cls

    rows.sort(
        key=lambda item: (
            item["camera_padj_bh"],
            -abs(float(item["camera_t_stat"] or 0.0)),
            -abs(float(item["vif_self_contained_z_score"])),
            item["panel_id"],
        )
    )
    return rows


def _resolve_baseline_control_pair(conds: list[str], preferred_ref: str | None) -> tuple[str, str] | None:
    if preferred_ref and preferred_ref in conds:
        base_prefix = preferred_ref.split("__")[0].strip().upper()
        siblings = [c for c in conds if c.split("__")[0].strip().upper() == base_prefix and "DOX" not in c.upper()]
        if len(siblings) == 2:
            untreated = [c for c in siblings if "UNTREAT" in c.upper() or "CTRL" in c.upper() or "BASAL" in c.upper()]
            treated = [c for c in siblings if c not in untreated]
            if untreated and treated:
                return untreated[0], treated[0]
            return sorted(siblings)[0], sorted(siblings)[1]
    ctrl_cands = [c for c in conds if c.upper().startswith("CONTROL__") and "DOX" not in c.upper()]
    if len(ctrl_cands) == 2:
        untreated = [c for c in ctrl_cands if "UNTREAT" in c.upper()]
        treated = [c for c in ctrl_cands if c not in untreated]
        if untreated and treated:
            return untreated[0], treated[0]
    return None


def _compare_sample_welch_vs_deseq_proxy_r(
    *,
    x_arm: str,
    y_arm: str,
    gene_ids: list[str],
    x_rows: dict[str, dict[str, Any]],
    y_rows: dict[str, dict[str, Any]],
    ctrl_rows: dict[str, dict[str, Any]],
    res_ctx: dict[str, Any],
    preferred_ref: str | None,
) -> dict[str, Any]:
    """Compare DESeq2 diagonal-SE shared-control correlation proxy against empirical sample-matrix Welch correlation."""
    conds: list[str] = res_ctx["replicated_conditions"]
    cond_stats: dict[str, dict[str, Any]] = res_ctx["cond_stats"]
    gene_to_full_row: dict[str, int] = res_ctx["gene_to_full_row"]
    base_pair = _resolve_baseline_control_pair(conds, preferred_ref)
    if base_pair is None:
        return {"status": "skipped_baseline_condition_pair_unmatched"}
    base_u, base_t = base_pair
    x_conds = _match_arm_conditions(x_arm, conds, base_u)
    y_conds = _match_arm_conditions(y_arm, conds, base_u)
    if len(x_conds) != 2 or len(y_conds) != 2:
        return {
            "status": "skipped_arm_condition_pair_unmatched",
            "x_matched_conditions": x_conds,
            "y_matched_conditions": y_conds,
        }

    matched_gids = [gid for gid in gene_ids if gid in gene_to_full_row]
    if len(matched_gids) < 6:
        return {"status": "insufficient_matched_genes", "matched_gene_count": len(matched_gids)}

    sx_arr, ok_x = _extract_valid_lfcse(x_rows, matched_gids)
    sy_arr, ok_y = _extract_valid_lfcse(y_rows, matched_gids)
    sc_arr, ok_c = _extract_valid_lfcse(ctrl_rows, matched_gids)
    if not (ok_x and ok_y and ok_c and sx_arr is not None and sy_arr is not None and sc_arr is not None):
        return {"status": "missing_lfcse"}

    row_idxs = np.asarray([gene_to_full_row[gid] for gid in matched_gids], dtype=int)
    v_base = (
        cond_stats[base_u]["var"][row_idxs] / float(cond_stats[base_u]["n"])
        + cond_stats[base_t]["var"][row_idxs] / float(cond_stats[base_t]["n"])
    )
    v_x_arm = sum(cond_stats[c]["var"][row_idxs] / float(cond_stats[c]["n"]) for c in x_conds)
    v_y_arm = sum(cond_stats[c]["var"][row_idxs] / float(cond_stats[c]["n"]) for c in y_conds)
    v_x_int = np.maximum(v_base + v_x_arm, 1e-12)
    v_y_int = np.maximum(v_base + v_y_arm, 1e-12)

    r_welch = np.clip(v_base / np.sqrt(v_x_int * v_y_int), 0.0, 0.95)
    r_proxy = np.clip((sc_arr ** 2) / np.maximum(sx_arr * sy_arr, 1e-18), 0.0, 0.95)

    n_base_inv = (1.0 / float(cond_stats[base_u]["n"])) + (1.0 / float(cond_stats[base_t]["n"]))
    n_x_inv = n_base_inv + sum(1.0 / float(cond_stats[c]["n"]) for c in x_conds)
    n_y_inv = n_base_inv + sum(1.0 / float(cond_stats[c]["n"]) for c in y_conds)
    r_homoscedastic_design = float(n_base_inv / math.sqrt(n_x_inv * n_y_inv))

    x_val = np.asarray([float(x_rows[gid]["log2FoldChange"]) for gid in matched_gids], dtype=float)
    y_val = np.asarray([float(y_rows[gid]["log2FoldChange"]) for gid in matched_gids], dtype=float)
    fe_proxy = _york_affine_fit(x_val, y_val, sx_arr, sy_arr, _validate_york_correlation(x_val, r_proxy))
    fe_welch = _york_affine_fit(x_val, y_val, sx_arr, sy_arr, _validate_york_correlation(x_val, r_welch))
    sp = _safe_spearman(r_proxy.tolist(), r_welch.tolist())
    return {
        "status": "computed",
        "matched_gene_count": len(matched_gids),
        "baseline_conditions": [base_u, base_t],
        "x_conditions": x_conds,
        "y_conditions": y_conds,
        "deseq_proxy_r_median": round(float(np.median(r_proxy)), 6),
        "sample_welch_r_median": round(float(np.median(r_welch)), 6),
        "homoscedastic_balanced_design_r": round(r_homoscedastic_design, 6),
        "median_abs_r_difference": round(float(np.median(np.abs(r_welch - r_proxy))), 6),
        "spearman_proxy_vs_welch_r": sp.get("rho"),
        "proxy_york_affine_slope": round(float(fe_proxy["slope"]), 6),
        "welch_york_affine_slope": round(float(fe_welch["slope"]), 6),
        "proxy_york_i2_percent": round(float(fe_proxy["i2_percent"]), 2),
        "welch_york_i2_percent": round(float(fe_welch["i2_percent"]), 2),
    }


def evaluate_sample_covariance_vif_bifurcation(
    *,
    samples: list[dict[str, Any]],
    genes: list[dict[str, Any]],
    matrix: dict[str, list[float]],
    data_level: str,
    differential_report: dict[str, Any],
    baseline_contrast_id: str,
    arms: list[dict[str, Any]],
    fdr_threshold: float = 0.05,
    absolute_log2_fold_change_threshold: float = 0.0,
    z_outlier_threshold: float = 3.0,
    top_drivers_limit: int = 15,
    min_global_mean: float = 0.0,
    reference_condition: str | None = None,
    gene_panels: dict[str, dict[str, Any]] | None = None,
    reference_differential_report: dict[str, Any] | None = None,
    reference_label: str | None = None,
) -> dict[str, Any]:
    """Adjust RI14 DL-York residual localization for within-condition inter-gene correlation (CAMERA VIF) and audit SE correlation proxies."""
    if not (0.0 < fdr_threshold < 1.0):
        raise ValueError("fdr_threshold must lie within (0, 1)")
    if min_global_mean < 0.0 or not math.isfinite(min_global_mean):
        raise ValueError("min_global_mean must be finite and >= 0")

    expr_ctx = _prepare_log2_expression_context(
        samples=samples,
        genes=genes,
        matrix=matrix,
        data_level=data_level,
        reference_condition=reference_condition,
        min_global_mean=min_global_mean,
    )
    res_ctx = _build_within_condition_residual_unit_matrix(expr_ctx=expr_ctx)

    panel_map = gene_panels or {pid: {**spec, "panel_source": "builtin_candidate_signature"} for pid, spec in SIGNATURES.items()}
    rows_by_contrast = _normalize_contrast_gene_maps(differential_report.get("rows_by_contrast") or {})
    if baseline_contrast_id not in rows_by_contrast:
        raise ValueError(f"Unknown baseline_contrast_id: {baseline_contrast_id}")
    if len(arms) < 2:
        raise ValueError("At least two perturbation arms are required")

    arm_ids = [str(arm["arm_id"]) for arm in arms]
    int_tables = {str(arm["arm_id"]): rows_by_contrast[str(arm["interaction_contrast_id"])] for arm in arms if str(arm["interaction_contrast_id"]) in rows_by_contrast}
    if len(int_tables) != len(arms):
        missing = [str(arm["interaction_contrast_id"]) for arm in arms if str(arm["interaction_contrast_id"]) not in rows_by_contrast]
        raise ValueError(f"Unknown interaction_contrast_id(s): {missing}")

    req_contrasts = [str(arm["interaction_contrast_id"]) for arm in arms]
    pert_tables: dict[str, dict[str, dict[str, Any]]] = {}
    for arm in arms:
        pcid = arm.get("perturbed_stress_contrast_id") or arm.get("perturbed_contrast_id")
        if pcid:
            if str(pcid) not in rows_by_contrast:
                raise ValueError(f"Unknown perturbed_stress_contrast_id '{pcid}' for arm '{arm['arm_id']}'")
            pert_tables[str(arm["arm_id"])] = rows_by_contrast[str(pcid)]
            req_contrasts.append(str(pcid))

    partitions, common_ids = _partition_baseline_genes_for_arms(
        rows_by_contrast=rows_by_contrast,
        baseline_contrast_id=baseline_contrast_id,
        required_contrasts=req_contrasts,
        fdr_threshold=fdr_threshold,
        lfc_threshold=absolute_log2_fold_change_threshold,
    )
    if len(partitions["baseline_all_significant"]) < 6:
        raise ValueError("Fewer than 6 baseline-significant genes share valid log2FC and lfcSE across declared contrasts")

    base_rows = rows_by_contrast[baseline_contrast_id]
    partition_reports: dict[str, dict[str, Any]] = {}
    surviving_camera_events: list[dict[str, Any]] = []
    inflated_naive_only_events: list[dict[str, Any]] = []
    welch_vs_proxy_summary: dict[str, dict[str, Any]] = {}
    max_vif_observed = 1.0

    for part_id, gene_ids in partitions.items():
        if len(gene_ids) < 6:
            continue
        corr_pairs: dict[str, dict[str, Any]] = {}
        for x_arm in arm_ids:
            for y_arm in arm_ids:
                if x_arm == y_arm:
                    continue
                pair_key = f"{y_arm}__on__{x_arm}"
                raw_pair = _analyze_correlated_residual_pair(
                    x_label=x_arm,
                    y_label=y_arm,
                    gene_ids=gene_ids,
                    x_rows=int_tables[x_arm],
                    y_rows=int_tables[y_arm],
                    ctrl_rows=base_rows,
                    correlated_errors=True,
                    z_threshold=z_outlier_threshold,
                    top_drivers_limit=top_drivers_limit,
                    panel_map=panel_map,
                )
                z_map = raw_pair.pop("_internal_z_by_gene", {})
                vif_panels = _compute_panel_vif_and_camera(
                    gene_ids=gene_ids,
                    z_by_gene=z_map,
                    row_lookup=int_tables[x_arm],
                    panel_map=panel_map,
                    res_ctx=res_ctx,
                    fdr_threshold=fdr_threshold,
                )
                for p_row in vif_panels:
                    max_vif_observed = max(max_vif_observed, float(p_row["variance_inflation_factor_effective"]))
                    ev = {
                        "partition_id": part_id,
                        "pair_id": pair_key,
                        "panel_id": p_row["panel_id"],
                        "matched_gene_count": p_row["matched_gene_count"],
                        "mean_intergene_correlation": p_row["mean_intergene_correlation"],
                        "variance_inflation_factor_effective": p_row["variance_inflation_factor_effective"],
                        "naive_padj_bh": p_row["naive_padj_bh"],
                        "vif_self_contained_padj_bh": p_row["vif_self_contained_padj_bh"],
                        "camera_padj_bh": p_row["camera_padj_bh"],
                        "camera_t_stat": p_row["camera_t_stat"],
                    }
                    if p_row["coexpression_inflation_classification"] == "survives_vif_and_camera":
                        surviving_camera_events.append(ev)
                    elif p_row["coexpression_inflation_classification"] == "coexpression_inflated_naive_only":
                        inflated_naive_only_events.append(ev)

                welch_cmp = _compare_sample_welch_vs_deseq_proxy_r(
                    x_arm=x_arm,
                    y_arm=y_arm,
                    gene_ids=gene_ids,
                    x_rows=int_tables[x_arm],
                    y_rows=int_tables[y_arm],
                    ctrl_rows=base_rows,
                    res_ctx=res_ctx,
                    preferred_ref=reference_condition,
                )
                if part_id == "baseline_all_significant" and welch_cmp.get("status") == "computed":
                    welch_vs_proxy_summary[pair_key] = welch_cmp

                corr_pairs[pair_key] = {
                    "x_arm": x_arm,
                    "y_arm": y_arm,
                    "gene_count": len(gene_ids),
                    "status": raw_pair.get("status"),
                    "residual_regime": raw_pair.get("residual_regime"),
                    "affine_i2_percent": (raw_pair.get("fixed_effects_york") or {}).get("affine_i2_percent"),
                    "excess_sigma_iso": (raw_pair.get("random_effects_dl_york") or {}).get("excess_sigma_iso"),
                    "welch_vs_deseq_proxy_correlation": welch_cmp,
                    "vif_camera_panel_localization": vif_panels,
                }
        partition_reports[part_id] = {
            "partition_id": part_id,
            "gene_count": len(gene_ids),
            "correlated_interaction_pairs": corr_pairs,
        }

    ref_comparison: dict[str, Any] = {"status": "not_requested"}
    if reference_differential_report is not None:
        ref_rows = _normalize_contrast_gene_maps(reference_differential_report.get("rows_by_contrast") or {})
        part_id = "baseline_all_significant"
        if baseline_contrast_id in ref_rows and all(c in ref_rows for c in req_contrasts) and part_id in partition_reports:
            ref_parts, _ = _partition_baseline_genes_for_arms(
                rows_by_contrast=ref_rows,
                baseline_contrast_id=baseline_contrast_id,
                required_contrasts=req_contrasts,
                fdr_threshold=fdr_threshold,
                lfc_threshold=absolute_log2_fold_change_threshold,
            )
            ref_base = ref_rows[baseline_contrast_id]
            pair_comp: dict[str, Any] = {}
            if len(ref_parts.get(part_id, [])) >= 6:
                for x_arm in arm_ids:
                    for y_arm in arm_ids:
                        if x_arm == y_arm:
                            continue
                        pair_key = f"{y_arm}__on__{x_arm}"
                        x_cid = str(next(a["interaction_contrast_id"] for a in arms if a["arm_id"] == x_arm))
                        y_cid = str(next(a["interaction_contrast_id"] for a in arms if a["arm_id"] == y_arm))
                        r_res = _analyze_correlated_residual_pair(
                            x_label=x_arm,
                            y_label=y_arm,
                            gene_ids=ref_parts[part_id],
                            x_rows=ref_rows[x_cid],
                            y_rows=ref_rows[y_cid],
                            ctrl_rows=ref_base,
                            correlated_errors=True,
                            z_threshold=z_outlier_threshold,
                            top_drivers_limit=top_drivers_limit,
                            panel_map=panel_map,
                        )
                        rz = r_res.pop("_internal_z_by_gene", {})
                        r_panels = _compute_panel_vif_and_camera(
                            gene_ids=ref_parts[part_id],
                            z_by_gene=rz,
                            row_lookup=ref_rows[x_cid],
                            panel_map=panel_map,
                            res_ctx=res_ctx,
                            fdr_threshold=fdr_threshold,
                        )
                        pri_panels = partition_reports[part_id]["correlated_interaction_pairs"][pair_key]["vif_camera_panel_localization"]
                        pri_cam = {p["panel_id"] for p in pri_panels if p["camera_significant"]}
                        ref_cam = {p["panel_id"] for p in r_panels if p["camera_significant"]}
                        pri_naive = {p["panel_id"] for p in pri_panels if p["naive_significant"]}
                        ref_naive = {p["panel_id"] for p in r_panels if p["naive_significant"]}
                        pair_comp[pair_key] = {
                            "primary_naive_significant_panels": sorted(pri_naive),
                            "reference_naive_significant_panels": sorted(ref_naive),
                            "primary_camera_significant_panels": sorted(pri_cam),
                            "reference_camera_significant_panels": sorted(ref_cam),
                            "camera_panel_jaccard": round(len(pri_cam & ref_cam) / max(len(pri_cam | ref_cam), 1), 4)
                            if (pri_cam or ref_cam) else 1.0,
                        }
                ref_comparison = {
                    "status": "computed",
                    "reference_label": reference_label or "secondary_reference",
                    "correlated_interaction_pairs": pair_comp,
                }
            else:
                ref_comparison = {"status": "insufficient_reference_genes"}
        else:
            ref_comparison = {"status": "missing_matching_contrasts_in_reference"}

    return {
        "schema": SAMPLE_COVARIANCE_VIF_BIFURCATION_SCHEMA,
        "engine_version": ATTENUATION_ENGINE_VERSION,
        "baseline_contrast_id": baseline_contrast_id,
        "arm_order": arm_ids,
        "shared_universe_gene_count": len(common_ids),
        "sample_covariance_context": {
            "dispersion_scale": expr_ctx["dispersion_scale"],
            "replicated_condition_count": res_ctx["replicated_condition_count"],
            "replicated_sample_count": res_ctx["replicated_sample_count"],
            "within_condition_df": res_ctx["within_condition_df"],
            "expressed_gene_count": res_ctx["expressed_gene_count"],
            "valid_variance_gene_count": res_ctx["valid_variance_gene_count"],
            "zero_variance_genes_excluded": res_ctx["zero_variance_genes_excluded"],
        },
        "thresholds": {
            "fdr_threshold": fdr_threshold,
            "absolute_log2_fold_change_threshold": absolute_log2_fold_change_threshold,
            "z_outlier_threshold": z_outlier_threshold,
            "min_global_mean": min_global_mean,
        },
        "partitions": partition_reports,
        "reference_comparison": ref_comparison,
        "summary": {
            "max_observed_vif_across_panels": round(max_vif_observed, 4),
            "camera_vif_surviving_event_count": len(surviving_camera_events),
            "coexpression_inflated_naive_only_event_count": len(inflated_naive_only_events),
            "surviving_camera_vif_events": surviving_camera_events,
            "coexpression_inflated_naive_only_events": inflated_naive_only_events,
            "welch_vs_deseq_proxy_baseline_all_significant": welch_vs_proxy_summary,
        },
        "limitations": [
            "Within-condition inter-gene residual correlation and VIF use sample-level normalized expression matrices across replicated conditions and assume approximate exchangeability across biological replicates.",
            "CAMERA competitive t-tests adjust panel variance for inter-gene correlation and overdispersed background residuals relative to an exploratory gene universe and do not perform mechanistic model calibration.",
            "Empirical Welch shared-control variance ratios reflect unshrunk sample replicate dispersion rather than DESeq2 moderated dispersion shrinking.",
        ],
        "calibration_gate": {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": "Sample-covariance VIF/CAMERA localization and Welch SE diagnostics are descriptive/auditing analyses without MQC/mtUPR parameter fitting.",
        },
        "scientific_scope": {
            "statistics_computed_by_medusa": False,
            "parameter_calibration_performed": False,
            "mechanistic_validation_claimed": False,
            "clinical_use_authorized": False,
        },
    }


def audit_report_digest(basis: dict[str, Any]) -> str:
    return hashlib.sha256(canonical_json(basis).encode("utf-8")).hexdigest()


def _summarize_missing_arm_penetrance(
    *,
    part_ids: list[str],
    present_arms: list[str],
    missing_arm: str,
    inter_tables: dict[str, dict[str, dict[str, Any]]],
    fdr_threshold: float,
    lfc_threshold: float,
    subthreshold_padj_cutoff: float,
) -> dict[str, Any]:
    """Quantify whether genes absent from one arm's FDR cutoff still share same-sign quantitative response."""
    agreed: list[tuple[str, float, float, float | None]] = []
    for gid in part_ids:
        p_lfcs = [float(inter_tables[arm][gid]["log2FoldChange"]) for arm in present_arms]
        pos = sum(1 for val in p_lfcs if val > 0)
        neg = sum(1 for val in p_lfcs if val < 0)
        if pos == len(present_arms):
            consensus_sign = 1.0
        elif neg == len(present_arms):
            consensus_sign = -1.0
        else:
            continue
        m_row = inter_tables[missing_arm][gid]
        m_lfc = float(m_row["log2FoldChange"])
        m_padj = float(m_row["padj"]) if m_row.get("padj") is not None else None
        agreed.append((gid, consensus_sign * np.sign(m_lfc), m_lfc, m_padj))

    n_agreed = len(agreed)
    same_sign = sum(1 for _, sign_match, _, _ in agreed if sign_match > 0)
    opp_sign = sum(1 for _, sign_match, _, _ in agreed if sign_match < 0)
    binom_p = float(binomtest(same_sign, n=same_sign + opp_sign, p=0.5, alternative="two-sided").pvalue) if (same_sign + opp_sign) > 0 else None
    same_frac = (same_sign / (same_sign + opp_sign)) if (same_sign + opp_sign) > 0 else None

    all_m_lfcs = [float(inter_tables[missing_arm][gid]["log2FoldChange"]) for gid in part_ids]
    all_primary_mean_abs = [
        float(np.mean([abs(float(inter_tables[arm][gid]["log2FoldChange"])) for arm in present_arms]))
        for gid in part_ids
    ]
    sub_padj_count = sum(
        1
        for gid in part_ids
        if inter_tables[missing_arm][gid].get("padj") is not None
        and float(inter_tables[missing_arm][gid]["padj"]) <= subthreshold_padj_cutoff
        and abs(float(inter_tables[missing_arm][gid]["log2FoldChange"])) >= lfc_threshold
    )
    same_sign_and_sub = sum(
        1
        for _, sign_match, _, m_padj in agreed
        if sign_match > 0 and m_padj is not None and m_padj <= subthreshold_padj_cutoff
    )

    ref_arm = present_arms[0]
    corr = _safe_spearman(
        [float(inter_tables[ref_arm][gid]["log2FoldChange"]) for gid in part_ids],
        all_m_lfcs,
    )
    if same_frac is not None and (same_sign + opp_sign) >= 5 and same_frac >= 0.80 and binom_p is not None and binom_p <= 0.001:
        cls = "predominantly_quantitative_subthreshold_penetrance"
    elif same_frac is not None and same_frac >= 0.65 and (binom_p is None or binom_p <= 0.05):
        cls = "partially_concordant_subthreshold_penetrance"
    else:
        cls = "arm_selective_or_qualitatively_divergent"

    return {
        "missing_arm": missing_arm,
        "partition_gene_count": len(part_ids),
        "present_arms_consensus_sign_count": n_agreed,
        "same_sign_in_missing_arm_count": same_sign,
        "opposite_sign_in_missing_arm_count": opp_sign,
        "same_sign_fraction": round(same_frac, 6) if same_frac is not None else None,
        "two_sided_binomial_sign_test_pvalue": round(binom_p, 12) if binom_p is not None else None,
        "subthreshold_padj_cutoff": subthreshold_padj_cutoff,
        "missing_arm_subthreshold_padj_count": sub_padj_count,
        "missing_arm_same_sign_and_subthreshold_count": same_sign_and_sub,
        "mean_abs_interaction_log2fc_missing_arm": round(float(np.mean(np.abs(all_m_lfcs))), 6),
        "mean_abs_interaction_log2fc_present_arms": round(float(np.mean(all_primary_mean_abs)), 6),
        "spearman_interaction_vs_first_present_arm": corr,
        "penetrance_classification": cls,
    }


def evaluate_multi_arm_epistasis_decomposition(
    *,
    analysis_id: str,
    dataset_id: str,
    data_scope: str,
    differential_report: dict[str, Any],
    baseline_contrast_id: str,
    arms: list[dict[str, Any]],
    confounder_contrast_id: str | None = None,
    fdr_threshold: float = 0.05,
    lfc_threshold: float = 0.0,
    subthreshold_padj_cutoff: float = 0.20,
    gene_panels: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Decompose multi-arm perturbation epistasis into basal pre-shifts, stress strata, and quantitative penetrance."""
    if not (2 <= len(arms) <= 6):
        raise ValueError("Epistasis decomposition requires between 2 and 6 perturbation arms")
    if not (fdr_threshold <= subthreshold_padj_cutoff < 1.0):
        raise ValueError("subthreshold_padj_cutoff must lie within [fdr_threshold, 1.0)")

    rows_by_contrast = differential_report.get("rows_by_contrast", {})
    if baseline_contrast_id not in rows_by_contrast:
        raise ValueError(f"Baseline contrast '{baseline_contrast_id}' was not found in imported differential results")
    base_by_gene = {row["gene_id"]: row for row in rows_by_contrast[baseline_contrast_id]}

    confounder_by_gene: dict[str, dict[str, Any]] | None = None
    if confounder_contrast_id:
        if confounder_contrast_id == baseline_contrast_id:
            raise ValueError("confounder_contrast_id must differ from baseline_contrast_id")
        if confounder_contrast_id not in rows_by_contrast:
            raise ValueError(f"Confounder contrast '{confounder_contrast_id}' was not found in imported differential results")
        confounder_by_gene = {row["gene_id"]: row for row in rows_by_contrast[confounder_contrast_id]}

    arm_ids: list[str] = []
    pert_tables: dict[str, dict[str, dict[str, Any]]] = {}
    inter_tables: dict[str, dict[str, dict[str, Any]]] = {}
    basal_tables: dict[str, dict[str, dict[str, Any]]] = {}
    used_cids: set[str] = {c for c in (baseline_contrast_id, confounder_contrast_id) if c}

    common_set = set(base_by_gene)
    if confounder_by_gene is not None:
        common_set &= set(confounder_by_gene)

    for item in arms:
        aid = str(item["arm_id"]).strip()
        if not aid or aid in arm_ids:
            raise ValueError(f"arm_id values must be non-empty and unique (got '{aid}')")
        arm_ids.append(aid)
        p_cid = item["perturbed_contrast_id"]
        i_cid = item["interaction_contrast_id"]
        b_cid = item.get("basal_perturbation_contrast_id")
        for label, cid in (("perturbed", p_cid), ("interaction", i_cid)):
            if cid not in rows_by_contrast:
                raise ValueError(f"Arm '{aid}' {label} contrast '{cid}' was not found in imported differential results")
            if cid in used_cids:
                raise ValueError(f"Contrast '{cid}' is duplicated across roles or arms")
            used_cids.add(cid)
        pert_tables[aid] = {row["gene_id"]: row for row in rows_by_contrast[p_cid]}
        inter_tables[aid] = {row["gene_id"]: row for row in rows_by_contrast[i_cid]}
        common_set &= set(pert_tables[aid]) & set(inter_tables[aid])
        if b_cid:
            if b_cid not in rows_by_contrast:
                raise ValueError(f"Arm '{aid}' basal contrast '{b_cid}' was not found in imported differential results")
            if b_cid in used_cids:
                raise ValueError(f"Contrast '{b_cid}' is duplicated across roles or arms")
            used_cids.add(b_cid)
            basal_tables[aid] = {row["gene_id"]: row for row in rows_by_contrast[b_cid]}
            common_set &= set(basal_tables[aid])

    common_ids = sorted(common_set)
    if not common_ids:
        raise ValueError("No overlapping gene_id rows exist across all declared contrasts")

    symbol_by_gene = {
        gid: ((base_by_gene[gid].get("gene_symbol") or "").strip().upper() or gid)
        for gid in common_ids
    }
    base_sig = {gid for gid in common_ids if _row_significant(base_by_gene[gid], fdr_threshold, lfc_threshold)}
    conf_sig = (
        {gid for gid in common_ids if _row_significant(confounder_by_gene[gid], fdr_threshold, lfc_threshold)}
        if confounder_by_gene is not None
        else set()
    )
    inter_sig: dict[str, set[str]] = {
        aid: {gid for gid in common_ids if _row_significant(inter_tables[aid][gid], fdr_threshold, lfc_threshold)}
        for aid in arm_ids
    }
    basal_sig: dict[str, set[str]] = {
        aid: {gid for gid in common_ids if _row_significant(basal_tables[aid][gid], fdr_threshold, lfc_threshold)}
        for aid in basal_tables
    }

    per_arm_summary: dict[str, Any] = {}
    for item in arms:
        aid = item["arm_id"]
        other_union: set[str] = set()
        for other_id in arm_ids:
            if other_id != aid:
                other_union |= inter_sig[other_id]
        exclusive_ids = sorted(inter_sig[aid] - other_union)

        strata: dict[str, int] | None = None
        if aid in basal_tables:
            strata = {}
            for gid in common_ids:
                st = _classify_basal_stress_stratum(
                    baseline_sig=(gid in base_sig),
                    interaction_sig=(gid in inter_sig[aid]),
                    basal_sig=(gid in basal_sig[aid]),
                )
                strata[st] = strata.get(st, 0) + 1

        excl_basal = sum(1 for gid in exclusive_ids if gid in basal_sig.get(aid, set())) if aid in basal_tables else None
        per_arm_summary[aid] = {
            "arm_id": aid,
            "perturbed_contrast_id": item["perturbed_contrast_id"],
            "interaction_contrast_id": item["interaction_contrast_id"],
            "basal_perturbation_contrast_id": item.get("basal_perturbation_contrast_id"),
            "interaction_significant_count": len(inter_sig[aid]),
            "basal_significant_count": len(basal_sig[aid]) if aid in basal_sig else None,
            "stratum_counts": dict(sorted(strata.items())) if strata is not None else None,
            "arm_exclusive_interaction_summary": {
                "exclusive_count": len(exclusive_ids),
                "exclusive_baseline_significant_count": sum(1 for gid in exclusive_ids if gid in base_sig),
                "exclusive_basal_significant_count": excl_basal,
                "exclusive_confounder_significant_count": (
                    sum(1 for gid in exclusive_ids if gid in conf_sig) if confounder_by_gene is not None else None
                ),
                "mean_abs_baseline_log2fc": (
                    round(float(np.mean([abs(float(base_by_gene[g]["log2FoldChange"])) for g in exclusive_ids])), 6)
                    if exclusive_ids else None
                ),
                "mean_abs_interaction_log2fc": (
                    round(float(np.mean([abs(float(inter_tables[aid][g]["log2FoldChange"])) for g in exclusive_ids])), 6)
                    if exclusive_ids else None
                ),
                "mean_abs_basal_log2fc": (
                    round(float(np.mean([abs(float(basal_tables[aid][g]["log2FoldChange"])) for g in exclusive_ids])), 6)
                    if (exclusive_ids and aid in basal_tables) else None
                ),
            },
        }

    # Enumerate all combinatorial non-empty epistasis partitions
    union_inter = sorted(set().union(*inter_sig.values()))
    partitions_by_mask: dict[tuple[str, ...], list[str]] = {}
    for gid in union_inter:
        key = tuple(aid for aid in arm_ids if gid in inter_sig[aid])
        partitions_by_mask.setdefault(key, []).append(gid)

    partition_reports: list[dict[str, Any]] = []
    for present_key in sorted(partitions_by_mask, key=lambda k: (-len(k), -len(partitions_by_mask[k]), k)):
        present_arms = list(present_key)
        missing_arms = [aid for aid in arm_ids if aid not in present_key]
        part_ids = partitions_by_mask[present_key]
        ordered_part_ids = sorted(
            part_ids,
            key=lambda g: (-max(abs(float(inter_tables[aid][g]["log2FoldChange"])) for aid in present_arms), symbol_by_gene[g]),
        )
        per_arm_basal_in_part = {
            aid: sum(1 for gid in part_ids if gid in basal_sig[aid])
            for aid in basal_sig
        }
        any_present_basal = (
            sum(1 for gid in part_ids if any(gid in basal_sig.get(aid, set()) for aid in present_arms))
            if basal_tables
            else None
        )
        penetrance_rows = [
            _summarize_missing_arm_penetrance(
                part_ids=part_ids,
                present_arms=present_arms,
                missing_arm=miss,
                inter_tables=inter_tables,
                fdr_threshold=fdr_threshold,
                lfc_threshold=lfc_threshold,
                subthreshold_padj_cutoff=subthreshold_padj_cutoff,
            )
            for miss in missing_arms
        ]
        part_entry: dict[str, Any] = {
            "partition_id": "+".join(present_arms),
            "present_arms": present_arms,
            "missing_arms": missing_arms,
            "arm_cardinality": len(present_arms),
            "gene_count": len(part_ids),
            "baseline_significant_count": sum(1 for gid in part_ids if gid in base_sig),
            "any_present_arm_basal_significant_count": any_present_basal,
            "per_arm_basal_significant_counts": per_arm_basal_in_part,
            "sample_gene_symbols": [symbol_by_gene[gid] for gid in ordered_part_ids[:30]],
            "missing_arm_subthreshold_penetrance": penetrance_rows,
        }
        if confounder_by_gene is not None:
            conf_in_part = sum(1 for gid in part_ids if gid in conf_sig)
            part_entry["confounder_significant_count"] = conf_in_part
            part_entry["confounder_independent_count"] = len(part_ids) - conf_in_part
        partition_reports.append(part_entry)

    panels = gene_panels if gene_panels is not None else SIGNATURES
    panel_profiles: list[dict[str, Any]] = []
    for pid, spec in panels.items():
        targets = {g.strip().upper() for g in spec.get("genes", []) if g.strip()}
        matched = [gid for gid in common_ids if symbol_by_gene[gid] in targets]
        panel_profiles.append({
            "signature_id": pid,
            "panel_source": spec.get("panel_source", "builtin_candidate_signature"),
            "matched_gene_count": len(matched),
            "baseline_significant_count": sum(1 for gid in matched if gid in base_sig),
            "per_arm_interaction_significant_counts": {
                aid: sum(1 for gid in matched if gid in inter_sig[aid]) for aid in arm_ids
            },
            "per_arm_basal_significant_counts": {
                aid: sum(1 for gid in matched if gid in basal_sig[aid]) for aid in basal_sig
            },
            "per_arm_mean_basal_log2fc": {
                aid: round(float(np.mean([float(basal_tables[aid][gid]["log2FoldChange"]) for gid in matched])), 6)
                if matched else None
                for aid in basal_tables
            },
        })

    return {
        "schema": "medusa.transcriptomics.multi_arm_epistasis_decomposition.v1",
        "engine_version": ATTENUATION_ENGINE_VERSION,
        "analysis_id": analysis_id,
        "dataset_id": dataset_id,
        "data_scope": data_scope,
        "baseline_contrast_id": baseline_contrast_id,
        "confounder_contrast_id": confounder_contrast_id,
        "arm_order": arm_ids,
        "thresholds": {
            "fdr_threshold": fdr_threshold,
            "absolute_log2_fold_change_threshold": lfc_threshold,
            "subthreshold_padj_cutoff": subthreshold_padj_cutoff,
        },
        "shared_universe_gene_count": len(common_ids),
        "baseline_significant_in_universe": len(base_sig),
        "union_interaction_significant_count": len(union_inter),
        "per_arm_factorial_decomposition": per_arm_summary,
        "combinatorial_epistasis_partitions": partition_reports,
        "panel_profiles": panel_profiles,
        "unmeasured_mechanistic_layers": list(UNMEASURED_MECHANISTIC_LAYERS),
        "calibration_gate": {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": (
                "Multi-arm basal-vs-stress epistasis decomposition is strictly descriptive; "
                "calibrated mechanistic kinetics require time-resolved multi-layer measurements."
            ),
        },
        "scientific_scope": {
            "statistics_computed_by_medusa": False,
            "parameter_calibration_performed": False,
            "mechanistic_validation_claimed": False,
            "clinical_use_authorized": False,
        },
    }



SAMPLE_COVARIANCE_VIF_BIFURCATION_SCHEMA = "medusa.transcriptomics.sample_covariance_vif_bifurcation.v1"


def _build_within_condition_residual_unit_matrix(*, expr_ctx: dict[str, Any]) -> dict[str, Any]:
    """Build pooled within-condition normalized residual vectors and replicate variances per gene."""
    by_condition: dict[str, list[dict[str, Any]]] = expr_ctx["by_condition"]
    filtered_mat: np.ndarray = expr_ctx["filtered_mat"]
    expressed_gene_ids: list[str] = expr_ctx["expressed_gene_ids"]
    sample_col_idx: dict[str, int] = expr_ctx["sample_col_idx"]

    replicated_conds = [cond for cond in expr_ctx["sorted_conditions"] if len(by_condition[cond]) >= 2]
    if not replicated_conds:
        raise ValueError("Expression matrix requires at least one condition with >= 2 replicates for residual covariance")

    residual_blocks: list[np.ndarray] = []
    cond_stats: dict[str, dict[str, Any]] = {}
    total_samples = 0
    for cond in replicated_conds:
        cols = [sample_col_idx[str(s["sample_id"])] for s in by_condition[cond]]
        n_c = len(cols)
        block = filtered_mat[:, cols]
        means = np.mean(block, axis=1, keepdims=True)
        residual_blocks.append(block - means)
        var_vec = np.var(block, axis=1, ddof=1)
        cond_stats[cond] = {"n": n_c, "var": var_vec}
        total_samples += n_c

    df_res = total_samples - len(replicated_conds)
    if df_res < 2:
        raise ValueError("Pooled within-condition residual degrees of freedom must be >= 2")

    res_mat = np.hstack(residual_blocks)
    norms = np.linalg.norm(res_mat, axis=1)
    valid_mask = np.isfinite(norms) & (norms > 1e-12)
    valid_indices = np.flatnonzero(valid_mask)
    if valid_indices.size < 6:
        raise ValueError("Fewer than 6 genes exhibit non-zero within-condition expression variance")

    u_unit = res_mat[valid_indices, :] / norms[valid_indices, None]
    gene_to_unit_row = {expressed_gene_ids[int(g_idx)]: int(u_row) for u_row, g_idx in enumerate(valid_indices)}
    gene_to_full_row = {gid: int(idx) for idx, gid in enumerate(expressed_gene_ids)}
    return {
        "replicated_conditions": replicated_conds,
        "replicated_condition_count": len(replicated_conds),
        "replicated_sample_count": total_samples,
        "within_condition_df": df_res,
        "expressed_gene_count": len(expressed_gene_ids),
        "valid_variance_gene_count": int(valid_indices.size),
        "zero_variance_genes_excluded": int(len(expressed_gene_ids) - int(valid_indices.size)),
        "u_unit": u_unit,
        "gene_to_unit_row": gene_to_unit_row,
        "gene_to_full_row": gene_to_full_row,
        "cond_stats": cond_stats,
    }


def _compute_panel_vif_and_camera(
    *,
    gene_ids: list[str],
    z_by_gene: dict[str, float],
    row_lookup: dict[str, dict[str, Any]],
    panel_map: dict[str, dict[str, Any]],
    res_ctx: dict[str, Any],
    fdr_threshold: float,
) -> list[dict[str, Any]]:
    """Compute exact O(m*N) inter-gene VIF and CAMERA competitive statistics for residual localization panels."""
    valid_gene_ids = [gid for gid in gene_ids if gid in z_by_gene]
    n = len(valid_gene_ids)
    if n < 6:
        return []
    z_vec = np.asarray([float(z_by_gene[gid]) for gid in valid_gene_ids], dtype=float)
    panel_indices, _ = _match_gene_panel_memberships(gene_ids=valid_gene_ids, row_lookup=row_lookup, panel_map=panel_map)
    if not panel_indices:
        return []

    u_unit: np.ndarray = res_ctx["u_unit"]
    gene_to_unit_row: dict[str, int] = res_ctx["gene_to_unit_row"]
    df_res = int(res_ctx["within_condition_df"])
    all_idx_set = set(range(n))

    rows: list[dict[str, Any]] = []
    p_naive: list[float] = []
    p_vif_self: list[float] = []
    p_camera: list[float] = []
    for pid, idxs in panel_indices.items():
        m = len(idxs)
        z_p = z_vec[idxs]
        mean_p = float(np.mean(z_p))
        naive_z = math.sqrt(m) * mean_p
        naive_p = float(math.erfc(abs(naive_z) / math.sqrt(2.0)))

        unit_rows = [gene_to_unit_row[valid_gene_ids[i]] for i in idxs if valid_gene_ids[i] in gene_to_unit_row]
        m_corr = len(unit_rows)
        if m_corr >= 2:
            u_sum = np.sum(u_unit[unit_rows, :], axis=0)
            vif_raw = float(np.dot(u_sum, u_sum)) / float(m_corr)
            mean_rho = (vif_raw - 1.0) / float(m_corr - 1)
            vif_eff = max(1.0, vif_raw)
        else:
            vif_raw = 1.0
            mean_rho = 0.0
            vif_eff = 1.0

        vif_self_z = naive_z / math.sqrt(vif_eff)
        vif_self_p = float(math.erfc(abs(vif_self_z) / math.sqrt(2.0)))

        comp_idxs = sorted(all_idx_set - set(idxs))
        if len(comp_idxs) >= 2:
            z_c = z_vec[comp_idxs]
            mean_c = float(np.mean(z_c))
            ss_p = float(np.sum((z_p - mean_p) ** 2))
            ss_c = float(np.sum((z_c - mean_c) ** 2))
            s_pooled = math.sqrt(max((ss_p + ss_c) / float(max(n - 2, 1)), 1e-12))
            se_cam = s_pooled * math.sqrt((vif_eff / float(m)) + (1.0 / float(len(comp_idxs))))
            camera_t = (mean_p - mean_c) / max(se_cam, 1e-12)
            camera_p = float(2.0 * student_t.sf(abs(camera_t), df=df_res))
        else:
            s_pooled = None
            camera_t = None
            camera_p = 1.0

        rows.append({
            "panel_id": pid,
            "panel_source": str((panel_map.get(pid) or {}).get("panel_source", "custom")),
            "matched_gene_count": m,
            "expression_matched_gene_count": m_corr,
            "mean_standardized_residual_z": round(mean_p, 4),
            "mean_intergene_correlation": round(mean_rho, 6),
            "variance_inflation_factor_raw": round(vif_raw, 4),
            "variance_inflation_factor_effective": round(vif_eff, 4),
            "naive_z_score": round(naive_z, 4),
            "naive_p_two_sided": round(naive_p, 10),
            "vif_self_contained_z_score": round(vif_self_z, 4),
            "vif_self_contained_p_two_sided": round(vif_self_p, 10),
            "pooled_within_partition_sd": (round(s_pooled, 4) if s_pooled is not None else None),
            "camera_t_stat": (round(camera_t, 4) if camera_t is not None else None),
            "camera_df": df_res,
            "camera_p_two_sided": round(camera_p, 10),
        })
        p_naive.append(naive_p)
        p_vif_self.append(vif_self_p)
        p_camera.append(camera_p)

    q_naive = _benjamini_hochberg(p_naive)
    q_vif_self = _benjamini_hochberg(p_vif_self)
    q_camera = _benjamini_hochberg(p_camera)
    for row, qn, qv, qc in zip(rows, q_naive, q_vif_self, q_camera):
        row["naive_padj_bh"] = round(qn, 10)
        row["vif_self_contained_padj_bh"] = round(qv, 10)
        row["camera_padj_bh"] = round(qc, 10)
        n_sig = qn <= fdr_threshold
        v_sig = qv <= fdr_threshold
        c_sig = (row["camera_t_stat"] is not None) and (qc <= fdr_threshold)
        row["naive_significant"] = n_sig
        row["vif_self_contained_significant"] = v_sig
        row["camera_significant"] = c_sig
        if c_sig and v_sig:
            cls = "survives_vif_and_camera"
        elif v_sig:
            cls = "survives_vif_self_only"
        elif n_sig:
            cls = "coexpression_inflated_naive_only"
        else:
            cls = "not_significant"
        row["coexpression_inflation_classification"] = cls

    rows.sort(
        key=lambda item: (
            item["camera_padj_bh"],
            -abs(float(item["camera_t_stat"] or 0.0)),
            -abs(float(item["vif_self_contained_z_score"])),
            item["panel_id"],
        )
    )
    return rows


def _resolve_baseline_control_pair(conds: list[str], preferred_ref: str | None) -> tuple[str, str] | None:
    if preferred_ref and preferred_ref in conds:
        base_prefix = preferred_ref.split("__")[0].strip().upper()
        siblings = [c for c in conds if c.split("__")[0].strip().upper() == base_prefix and "DOX" not in c.upper()]
        if len(siblings) == 2:
            untreated = [c for c in siblings if "UNTREAT" in c.upper() or "CTRL" in c.upper() or "BASAL" in c.upper()]
            treated = [c for c in siblings if c not in untreated]
            if untreated and treated:
                return untreated[0], treated[0]
            return sorted(siblings)[0], sorted(siblings)[1]
    ctrl_cands = [c for c in conds if c.upper().startswith("CONTROL__") and "DOX" not in c.upper()]
    if len(ctrl_cands) == 2:
        untreated = [c for c in ctrl_cands if "UNTREAT" in c.upper()]
        treated = [c for c in ctrl_cands if c not in untreated]
        if untreated and treated:
            return untreated[0], treated[0]
    return None


def _compare_sample_welch_vs_deseq_proxy_r(
    *,
    x_arm: str,
    y_arm: str,
    gene_ids: list[str],
    x_rows: dict[str, dict[str, Any]],
    y_rows: dict[str, dict[str, Any]],
    ctrl_rows: dict[str, dict[str, Any]],
    res_ctx: dict[str, Any],
    preferred_ref: str | None,
) -> dict[str, Any]:
    """Compare DESeq2 diagonal-SE shared-control correlation proxy against empirical sample-matrix Welch correlation."""
    conds: list[str] = res_ctx["replicated_conditions"]
    cond_stats: dict[str, dict[str, Any]] = res_ctx["cond_stats"]
    gene_to_full_row: dict[str, int] = res_ctx["gene_to_full_row"]
    base_pair = _resolve_baseline_control_pair(conds, preferred_ref)
    if base_pair is None:
        return {"status": "skipped_baseline_condition_pair_unmatched"}
    base_u, base_t = base_pair
    x_conds = _match_arm_conditions(x_arm, conds, base_u)
    y_conds = _match_arm_conditions(y_arm, conds, base_u)
    if len(x_conds) != 2 or len(y_conds) != 2:
        return {
            "status": "skipped_arm_condition_pair_unmatched",
            "x_matched_conditions": x_conds,
            "y_matched_conditions": y_conds,
        }

    matched_gids = [gid for gid in gene_ids if gid in gene_to_full_row]
    if len(matched_gids) < 6:
        return {"status": "insufficient_matched_genes", "matched_gene_count": len(matched_gids)}

    sx_arr, ok_x = _extract_valid_lfcse(x_rows, matched_gids)
    sy_arr, ok_y = _extract_valid_lfcse(y_rows, matched_gids)
    sc_arr, ok_c = _extract_valid_lfcse(ctrl_rows, matched_gids)
    if not (ok_x and ok_y and ok_c and sx_arr is not None and sy_arr is not None and sc_arr is not None):
        return {"status": "missing_lfcse"}

    row_idxs = np.asarray([gene_to_full_row[gid] for gid in matched_gids], dtype=int)
    v_base = (
        cond_stats[base_u]["var"][row_idxs] / float(cond_stats[base_u]["n"])
        + cond_stats[base_t]["var"][row_idxs] / float(cond_stats[base_t]["n"])
    )
    v_x_arm = sum(cond_stats[c]["var"][row_idxs] / float(cond_stats[c]["n"]) for c in x_conds)
    v_y_arm = sum(cond_stats[c]["var"][row_idxs] / float(cond_stats[c]["n"]) for c in y_conds)
    v_x_int = np.maximum(v_base + v_x_arm, 1e-12)
    v_y_int = np.maximum(v_base + v_y_arm, 1e-12)

    r_welch = np.clip(v_base / np.sqrt(v_x_int * v_y_int), 0.0, 0.95)
    r_proxy = np.clip((sc_arr ** 2) / np.maximum(sx_arr * sy_arr, 1e-18), 0.0, 0.95)

    n_base_inv = (1.0 / float(cond_stats[base_u]["n"])) + (1.0 / float(cond_stats[base_t]["n"]))
    n_x_inv = n_base_inv + sum(1.0 / float(cond_stats[c]["n"]) for c in x_conds)
    n_y_inv = n_base_inv + sum(1.0 / float(cond_stats[c]["n"]) for c in y_conds)
    r_homoscedastic_design = float(n_base_inv / math.sqrt(n_x_inv * n_y_inv))

    x_val = np.asarray([float(x_rows[gid]["log2FoldChange"]) for gid in matched_gids], dtype=float)
    y_val = np.asarray([float(y_rows[gid]["log2FoldChange"]) for gid in matched_gids], dtype=float)
    fe_proxy = _york_affine_fit(x_val, y_val, sx_arr, sy_arr, _validate_york_correlation(x_val, r_proxy))
    fe_welch = _york_affine_fit(x_val, y_val, sx_arr, sy_arr, _validate_york_correlation(x_val, r_welch))
    sp = _safe_spearman(r_proxy.tolist(), r_welch.tolist())
    return {
        "status": "computed",
        "matched_gene_count": len(matched_gids),
        "baseline_conditions": [base_u, base_t],
        "x_conditions": x_conds,
        "y_conditions": y_conds,
        "deseq_proxy_r_median": round(float(np.median(r_proxy)), 6),
        "sample_welch_r_median": round(float(np.median(r_welch)), 6),
        "homoscedastic_balanced_design_r": round(r_homoscedastic_design, 6),
        "median_abs_r_difference": round(float(np.median(np.abs(r_welch - r_proxy))), 6),
        "spearman_proxy_vs_welch_r": sp.get("rho"),
        "proxy_york_affine_slope": round(float(fe_proxy["slope"]), 6),
        "welch_york_affine_slope": round(float(fe_welch["slope"]), 6),
        "proxy_york_i2_percent": round(float(fe_proxy["i2_percent"]), 2),
        "welch_york_i2_percent": round(float(fe_welch["i2_percent"]), 2),
    }


def evaluate_sample_covariance_vif_bifurcation(
    *,
    samples: list[dict[str, Any]],
    genes: list[dict[str, Any]],
    matrix: dict[str, list[float]],
    data_level: str,
    differential_report: dict[str, Any],
    baseline_contrast_id: str,
    arms: list[dict[str, Any]],
    fdr_threshold: float = 0.05,
    absolute_log2_fold_change_threshold: float = 0.0,
    z_outlier_threshold: float = 3.0,
    top_drivers_limit: int = 15,
    min_global_mean: float = 0.0,
    reference_condition: str | None = None,
    gene_panels: dict[str, dict[str, Any]] | None = None,
    reference_differential_report: dict[str, Any] | None = None,
    reference_label: str | None = None,
) -> dict[str, Any]:
    """Adjust RI14 DL-York residual localization for within-condition inter-gene correlation (CAMERA VIF) and audit SE correlation proxies."""
    if not (0.0 < fdr_threshold < 1.0):
        raise ValueError("fdr_threshold must lie within (0, 1)")
    if min_global_mean < 0.0 or not math.isfinite(min_global_mean):
        raise ValueError("min_global_mean must be finite and >= 0")

    expr_ctx = _prepare_log2_expression_context(
        samples=samples,
        genes=genes,
        matrix=matrix,
        data_level=data_level,
        reference_condition=reference_condition,
        min_global_mean=min_global_mean,
    )
    res_ctx = _build_within_condition_residual_unit_matrix(expr_ctx=expr_ctx)

    panel_map = gene_panels or {pid: {**spec, "panel_source": "builtin_candidate_signature"} for pid, spec in SIGNATURES.items()}
    rows_by_contrast = _normalize_contrast_gene_maps(differential_report.get("rows_by_contrast") or {})
    if baseline_contrast_id not in rows_by_contrast:
        raise ValueError(f"Unknown baseline_contrast_id: {baseline_contrast_id}")
    if len(arms) < 2:
        raise ValueError("At least two perturbation arms are required")

    arm_ids = [str(arm["arm_id"]) for arm in arms]
    int_tables = {str(arm["arm_id"]): rows_by_contrast[str(arm["interaction_contrast_id"])] for arm in arms if str(arm["interaction_contrast_id"]) in rows_by_contrast}
    if len(int_tables) != len(arms):
        missing = [str(arm["interaction_contrast_id"]) for arm in arms if str(arm["interaction_contrast_id"]) not in rows_by_contrast]
        raise ValueError(f"Unknown interaction_contrast_id(s): {missing}")

    req_contrasts = [str(arm["interaction_contrast_id"]) for arm in arms]
    pert_tables: dict[str, dict[str, dict[str, Any]]] = {}
    for arm in arms:
        pcid = arm.get("perturbed_stress_contrast_id") or arm.get("perturbed_contrast_id")
        if pcid:
            if str(pcid) not in rows_by_contrast:
                raise ValueError(f"Unknown perturbed_stress_contrast_id '{pcid}' for arm '{arm['arm_id']}'")
            pert_tables[str(arm["arm_id"])] = rows_by_contrast[str(pcid)]
            req_contrasts.append(str(pcid))

    partitions, common_ids = _partition_baseline_genes_for_arms(
        rows_by_contrast=rows_by_contrast,
        baseline_contrast_id=baseline_contrast_id,
        required_contrasts=req_contrasts,
        fdr_threshold=fdr_threshold,
        lfc_threshold=absolute_log2_fold_change_threshold,
    )
    if len(partitions["baseline_all_significant"]) < 6:
        raise ValueError("Fewer than 6 baseline-significant genes share valid log2FC and lfcSE across declared contrasts")

    base_rows = rows_by_contrast[baseline_contrast_id]
    partition_reports: dict[str, dict[str, Any]] = {}
    surviving_camera_events: list[dict[str, Any]] = []
    inflated_naive_only_events: list[dict[str, Any]] = []
    welch_vs_proxy_summary: dict[str, dict[str, Any]] = {}
    max_vif_observed = 1.0

    for part_id, gene_ids in partitions.items():
        if len(gene_ids) < 6:
            continue
        corr_pairs: dict[str, dict[str, Any]] = {}
        for x_arm in arm_ids:
            for y_arm in arm_ids:
                if x_arm == y_arm:
                    continue
                pair_key = f"{y_arm}__on__{x_arm}"
                raw_pair = _analyze_correlated_residual_pair(
                    x_label=x_arm,
                    y_label=y_arm,
                    gene_ids=gene_ids,
                    x_rows=int_tables[x_arm],
                    y_rows=int_tables[y_arm],
                    ctrl_rows=base_rows,
                    correlated_errors=True,
                    z_threshold=z_outlier_threshold,
                    top_drivers_limit=top_drivers_limit,
                    panel_map=panel_map,
                )
                z_map = raw_pair.pop("_internal_z_by_gene", {})
                vif_panels = _compute_panel_vif_and_camera(
                    gene_ids=gene_ids,
                    z_by_gene=z_map,
                    row_lookup=int_tables[x_arm],
                    panel_map=panel_map,
                    res_ctx=res_ctx,
                    fdr_threshold=fdr_threshold,
                )
                for p_row in vif_panels:
                    max_vif_observed = max(max_vif_observed, float(p_row["variance_inflation_factor_effective"]))
                    ev = {
                        "partition_id": part_id,
                        "pair_id": pair_key,
                        "panel_id": p_row["panel_id"],
                        "matched_gene_count": p_row["matched_gene_count"],
                        "mean_intergene_correlation": p_row["mean_intergene_correlation"],
                        "variance_inflation_factor_effective": p_row["variance_inflation_factor_effective"],
                        "naive_padj_bh": p_row["naive_padj_bh"],
                        "vif_self_contained_padj_bh": p_row["vif_self_contained_padj_bh"],
                        "camera_padj_bh": p_row["camera_padj_bh"],
                        "camera_t_stat": p_row["camera_t_stat"],
                    }
                    if p_row["coexpression_inflation_classification"] == "survives_vif_and_camera":
                        surviving_camera_events.append(ev)
                    elif p_row["coexpression_inflation_classification"] == "coexpression_inflated_naive_only":
                        inflated_naive_only_events.append(ev)

                welch_cmp = _compare_sample_welch_vs_deseq_proxy_r(
                    x_arm=x_arm,
                    y_arm=y_arm,
                    gene_ids=gene_ids,
                    x_rows=int_tables[x_arm],
                    y_rows=int_tables[y_arm],
                    ctrl_rows=base_rows,
                    res_ctx=res_ctx,
                    preferred_ref=reference_condition,
                )
                if part_id == "baseline_all_significant" and welch_cmp.get("status") == "computed":
                    welch_vs_proxy_summary[pair_key] = welch_cmp

                corr_pairs[pair_key] = {
                    "x_arm": x_arm,
                    "y_arm": y_arm,
                    "gene_count": len(gene_ids),
                    "status": raw_pair.get("status"),
                    "residual_regime": raw_pair.get("residual_regime"),
                    "affine_i2_percent": (raw_pair.get("fixed_effects_york") or {}).get("affine_i2_percent"),
                    "excess_sigma_iso": (raw_pair.get("random_effects_dl_york") or {}).get("excess_sigma_iso"),
                    "welch_vs_deseq_proxy_correlation": welch_cmp,
                    "vif_camera_panel_localization": vif_panels,
                }
        partition_reports[part_id] = {
            "partition_id": part_id,
            "gene_count": len(gene_ids),
            "correlated_interaction_pairs": corr_pairs,
        }

    ref_comparison: dict[str, Any] = {"status": "not_requested"}
    if reference_differential_report is not None:
        ref_rows = _normalize_contrast_gene_maps(reference_differential_report.get("rows_by_contrast") or {})
        part_id = "baseline_all_significant"
        if baseline_contrast_id in ref_rows and all(c in ref_rows for c in req_contrasts) and part_id in partition_reports:
            ref_parts, _ = _partition_baseline_genes_for_arms(
                rows_by_contrast=ref_rows,
                baseline_contrast_id=baseline_contrast_id,
                required_contrasts=req_contrasts,
                fdr_threshold=fdr_threshold,
                lfc_threshold=absolute_log2_fold_change_threshold,
            )
            ref_base = ref_rows[baseline_contrast_id]
            pair_comp: dict[str, Any] = {}
            if len(ref_parts.get(part_id, [])) >= 6:
                for x_arm in arm_ids:
                    for y_arm in arm_ids:
                        if x_arm == y_arm:
                            continue
                        pair_key = f"{y_arm}__on__{x_arm}"
                        x_cid = str(next(a["interaction_contrast_id"] for a in arms if a["arm_id"] == x_arm))
                        y_cid = str(next(a["interaction_contrast_id"] for a in arms if a["arm_id"] == y_arm))
                        r_res = _analyze_correlated_residual_pair(
                            x_label=x_arm,
                            y_label=y_arm,
                            gene_ids=ref_parts[part_id],
                            x_rows=ref_rows[x_cid],
                            y_rows=ref_rows[y_cid],
                            ctrl_rows=ref_base,
                            correlated_errors=True,
                            z_threshold=z_outlier_threshold,
                            top_drivers_limit=top_drivers_limit,
                            panel_map=panel_map,
                        )
                        rz = r_res.pop("_internal_z_by_gene", {})
                        r_panels = _compute_panel_vif_and_camera(
                            gene_ids=ref_parts[part_id],
                            z_by_gene=rz,
                            row_lookup=ref_rows[x_cid],
                            panel_map=panel_map,
                            res_ctx=res_ctx,
                            fdr_threshold=fdr_threshold,
                        )
                        pri_panels = partition_reports[part_id]["correlated_interaction_pairs"][pair_key]["vif_camera_panel_localization"]
                        pri_cam = {p["panel_id"] for p in pri_panels if p["camera_significant"]}
                        ref_cam = {p["panel_id"] for p in r_panels if p["camera_significant"]}
                        pri_naive = {p["panel_id"] for p in pri_panels if p["naive_significant"]}
                        ref_naive = {p["panel_id"] for p in r_panels if p["naive_significant"]}
                        pair_comp[pair_key] = {
                            "primary_naive_significant_panels": sorted(pri_naive),
                            "reference_naive_significant_panels": sorted(ref_naive),
                            "primary_camera_significant_panels": sorted(pri_cam),
                            "reference_camera_significant_panels": sorted(ref_cam),
                            "camera_panel_jaccard": round(len(pri_cam & ref_cam) / max(len(pri_cam | ref_cam), 1), 4)
                            if (pri_cam or ref_cam) else 1.0,
                        }
                ref_comparison = {
                    "status": "computed",
                    "reference_label": reference_label or "secondary_reference",
                    "correlated_interaction_pairs": pair_comp,
                }
            else:
                ref_comparison = {"status": "insufficient_reference_genes"}
        else:
            ref_comparison = {"status": "missing_matching_contrasts_in_reference"}

    return {
        "schema": SAMPLE_COVARIANCE_VIF_BIFURCATION_SCHEMA,
        "engine_version": ATTENUATION_ENGINE_VERSION,
        "baseline_contrast_id": baseline_contrast_id,
        "arm_order": arm_ids,
        "shared_universe_gene_count": len(common_ids),
        "sample_covariance_context": {
            "dispersion_scale": expr_ctx["dispersion_scale"],
            "replicated_condition_count": res_ctx["replicated_condition_count"],
            "replicated_sample_count": res_ctx["replicated_sample_count"],
            "within_condition_df": res_ctx["within_condition_df"],
            "expressed_gene_count": res_ctx["expressed_gene_count"],
            "valid_variance_gene_count": res_ctx["valid_variance_gene_count"],
            "zero_variance_genes_excluded": res_ctx["zero_variance_genes_excluded"],
        },
        "thresholds": {
            "fdr_threshold": fdr_threshold,
            "absolute_log2_fold_change_threshold": absolute_log2_fold_change_threshold,
            "z_outlier_threshold": z_outlier_threshold,
            "min_global_mean": min_global_mean,
        },
        "partitions": partition_reports,
        "reference_comparison": ref_comparison,
        "summary": {
            "max_observed_vif_across_panels": round(max_vif_observed, 4),
            "camera_vif_surviving_event_count": len(surviving_camera_events),
            "coexpression_inflated_naive_only_event_count": len(inflated_naive_only_events),
            "surviving_camera_vif_events": surviving_camera_events,
            "coexpression_inflated_naive_only_events": inflated_naive_only_events,
            "welch_vs_deseq_proxy_baseline_all_significant": welch_vs_proxy_summary,
        },
        "limitations": [
            "Within-condition inter-gene residual correlation and VIF use sample-level normalized expression matrices across replicated conditions and assume approximate exchangeability across biological replicates.",
            "CAMERA competitive t-tests adjust panel variance for inter-gene correlation and overdispersed background residuals relative to an exploratory gene universe and do not perform mechanistic model calibration.",
            "Empirical Welch shared-control variance ratios reflect unshrunk sample replicate dispersion rather than DESeq2 moderated dispersion shrinking.",
        ],
        "calibration_gate": {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": "Sample-covariance VIF/CAMERA localization and Welch SE diagnostics are descriptive/auditing analyses without MQC/mtUPR parameter fitting.",
        },
        "scientific_scope": {
            "statistics_computed_by_medusa": False,
            "parameter_calibration_performed": False,
            "mechanistic_validation_claimed": False,
            "clinical_use_authorized": False,
        },
    }


def _safe_pearson(xs: np.ndarray, ys: np.ndarray) -> float | None:
    if xs.size < 3 or ys.size < 3 or xs.size != ys.size:
        return None
    if float(np.std(xs)) <= 1e-12 or float(np.std(ys)) <= 1e-12:
        return None
    val = float(np.corrcoef(xs, ys)[0, 1])
    return round(val, 6) if math.isfinite(val) else None


def _summarize_panel_dispersion(
    *,
    sds: np.ndarray,
    ref_sds: np.ndarray,
    expressed_symbols: list[str | None],
    gene_panels: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    symbol_indices: dict[str, list[int]] = {}
    for idx, sym in enumerate(expressed_symbols):
        if sym:
            symbol_indices.setdefault(sym, []).append(idx)
    out: dict[str, dict[str, Any]] = {}
    for panel_id, spec in sorted(gene_panels.items()):
        idxs: list[int] = []
        seen_idx: set[int] = set()
        for gene_sym in spec.get("genes", ()):
            for idx in symbol_indices.get(str(gene_sym).strip().upper(), ()):
                if idx not in seen_idx:
                    seen_idx.add(idx)
                    idxs.append(idx)
        if not idxs:
            out[panel_id] = {
                "matched_expressed_genes": 0,
                "median_within_condition_sd": None,
                "variance_ratio_vs_reference": None,
            }
            continue
        p_sd = sds[idxs]
        r_sd = ref_sds[idxs]
        med_sd = float(np.median(p_sd))
        ref_med = float(np.median(r_sd))
        var_ratio = (med_sd / ref_med) ** 2 if ref_med > 1e-12 else None
        out[panel_id] = {
            "matched_expressed_genes": len(idxs),
            "median_within_condition_sd": round(med_sd, 6),
            "variance_ratio_vs_reference": round(var_ratio, 6) if var_ratio is not None else None,
        }
    return out


def _prepare_log2_expression_context(
    *,
    samples: list[dict[str, Any]],
    genes: list[dict[str, Any]],
    matrix: dict[str, list[float]],
    data_level: str,
    reference_condition: str | None,
    min_global_mean: float,
) -> dict[str, Any]:
    if not samples or not genes:
        raise ValueError("samples and genes must be non-empty for replicate dispersion audit")
    if min_global_mean < 0.0 or not math.isfinite(min_global_mean):
        raise ValueError("min_global_mean must be finite and >= 0")

    by_condition: dict[str, list[dict[str, Any]]] = {}
    for item in samples:
        by_condition.setdefault(str(item["condition"]), []).append(item)
    sorted_conditions = sorted(by_condition)
    ref_cond = reference_condition or sorted_conditions[0]
    if ref_cond not in by_condition:
        raise ValueError(f"Unknown reference_condition for replicate dispersion audit: {ref_cond}")
    if len(by_condition[ref_cond]) < 2:
        raise ValueError(f"Reference condition '{ref_cond}' requires at least 2 replicates for dispersion estimation")

    sample_ids = [str(item["sample_id"]) for item in samples]
    n_genes = len(genes)
    raw_mat = np.column_stack([np.asarray(matrix[sid], dtype=float) for sid in sample_ids])
    if raw_mat.shape != (n_genes, len(sample_ids)):
        raise ValueError("Expression matrix dimensions do not match parsed genes and samples")

    already_log = data_level in {"log2_normalized", "vst", "rlog"}
    work_mat = raw_mat if already_log else np.log2(np.maximum(raw_mat, 0.0) + 1.0)
    dispersion_scale = f"native_{data_level}" if already_log else f"log2({data_level}+1)"

    global_means = np.mean(work_mat, axis=1)
    expressed_mask = global_means >= float(min_global_mean)
    if not np.any(expressed_mask):
        raise ValueError(f"No genes satisfy min_global_mean >= {min_global_mean} on {dispersion_scale} scale")

    filtered_mat = work_mat[expressed_mask, :]
    expressed_indices = np.flatnonzero(expressed_mask)
    expressed_gene_ids = [str(genes[idx]["gene_id"]) for idx in expressed_indices]
    expressed_symbols = [
        (genes[idx].get("gene_symbol") or "").strip().upper() or None
        for idx in expressed_indices
    ]
    sample_col_idx = {sid: idx for idx, sid in enumerate(sample_ids)}
    ref_cols = [sample_col_idx[str(s["sample_id"])] for s in by_condition[ref_cond]]
    ref_sds = np.std(filtered_mat[:, ref_cols], axis=1, ddof=1)
    ref_means = np.mean(filtered_mat[:, ref_cols], axis=1)
    return {
        "by_condition": by_condition,
        "sorted_conditions": sorted_conditions,
        "ref_cond": ref_cond,
        "ref_cols": ref_cols,
        "dispersion_scale": dispersion_scale,
        "total_gene_count": n_genes,
        "filtered_mat": filtered_mat,
        "expressed_gene_ids": expressed_gene_ids,
        "expressed_symbols": expressed_symbols,
        "sample_col_idx": sample_col_idx,
        "ref_sds": ref_sds,
        "ref_means": ref_means,
    }


def evaluate_condition_replicate_dispersion(
    *,
    samples: list[dict[str, Any]],
    genes: list[dict[str, Any]],
    matrix: dict[str, list[float]],
    data_level: str,
    reference_condition: str | None = None,
    min_global_mean: float = 5.0,
    heteroscedastic_variance_ratio_threshold: float = 1.5,
    gene_panels: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Quantify condition-wise within-group replicate dispersion across normalized expression matrices."""
    if heteroscedastic_variance_ratio_threshold <= 1.0 or not math.isfinite(heteroscedastic_variance_ratio_threshold):
        raise ValueError("heteroscedastic_variance_ratio_threshold must be > 1.0")

    ctx = _prepare_log2_expression_context(
        samples=samples,
        genes=genes,
        matrix=matrix,
        data_level=data_level,
        reference_condition=reference_condition,
        min_global_mean=min_global_mean,
    )
    by_condition = ctx["by_condition"]
    sorted_conditions = ctx["sorted_conditions"]
    ref_cond = ctx["ref_cond"]
    dispersion_scale = ctx["dispersion_scale"]
    n_genes = ctx["total_gene_count"]
    filtered_mat = ctx["filtered_mat"]
    expressed_symbols = ctx["expressed_symbols"]
    sample_col_idx = ctx["sample_col_idx"]
    ref_sds = ctx["ref_sds"]

    def _cond_sds(cond: str) -> np.ndarray | None:
        cols = [sample_col_idx[str(s["sample_id"])] for s in by_condition[cond]]
        if len(cols) < 2:
            return None
        return np.std(filtered_mat[:, cols], axis=1, ddof=1)

    ref_med_sd = float(np.median(ref_sds))
    ref_q90_sd = float(np.quantile(ref_sds, 0.90))

    panels = gene_panels if gene_panels is not None else SIGNATURES
    condition_reports: dict[str, dict[str, Any]] = {}
    elevated_conditions: list[str] = []
    worst_cond = ref_cond
    worst_ratio = 1.0

    for cond in sorted_conditions:
        group = by_condition[cond]
        distinct_bio = len({str(item["biological_replicate_id"]) for item in group})
        sds = _cond_sds(cond)
        if sds is None:
            condition_reports[cond] = {
                "condition": cond,
                "is_reference": cond == ref_cond,
                "sample_count": len(group),
                "distinct_biological_replicates": distinct_bio,
                "df_replicate": 0,
                "dispersion_status": "insufficient_replicates",
                "heteroscedasticity_flag": "insufficient_replicates",
                "median_within_condition_sd": None,
                "iqr_within_condition_sd": None,
                "p90_within_condition_sd": None,
                "mean_within_condition_sd": None,
                "median_variance_ratio_vs_reference": None,
                "p90_variance_ratio_vs_reference": None,
                "fraction_genes_exceeding_ref_p90": None,
                "panel_dispersion": {},
            }
            continue
        med_sd = float(np.median(sds))
        iqr_sd = float(np.quantile(sds, 0.75) - np.quantile(sds, 0.25))
        q90_sd = float(np.quantile(sds, 0.90))
        mean_sd = float(np.mean(sds))
        med_var_ratio = (med_sd / ref_med_sd) ** 2 if ref_med_sd > 1e-12 else None
        q90_var_ratio = (q90_sd / ref_q90_sd) ** 2 if ref_q90_sd > 1e-12 else None
        frac_above_ref_p90 = float(np.mean(sds > ref_q90_sd))

        if med_var_ratio is not None and med_var_ratio >= heteroscedastic_variance_ratio_threshold:
            hflag = "elevated_dispersion"
            if cond != ref_cond:
                elevated_conditions.append(cond)
        elif med_var_ratio is not None and med_var_ratio < 0.70 and distinct_bio < 3:
            hflag = "reduced_dispersion_low_df"
        else:
            hflag = "comparable_to_reference"

        if cond != ref_cond and med_var_ratio is not None and med_var_ratio > worst_ratio:
            worst_ratio = med_var_ratio
            worst_cond = cond

        condition_reports[cond] = {
            "condition": cond,
            "is_reference": cond == ref_cond,
            "sample_count": len(group),
            "distinct_biological_replicates": distinct_bio,
            "df_replicate": len(group) - 1,
            "dispersion_status": "computed",
            "heteroscedasticity_flag": hflag,
            "median_within_condition_sd": round(med_sd, 6),
            "iqr_within_condition_sd": round(iqr_sd, 6),
            "p90_within_condition_sd": round(q90_sd, 6),
            "mean_within_condition_sd": round(mean_sd, 6),
            "median_variance_ratio_vs_reference": round(med_var_ratio, 6) if med_var_ratio is not None else None,
            "p90_variance_ratio_vs_reference": round(q90_var_ratio, 6) if q90_var_ratio is not None else None,
            "fraction_genes_exceeding_ref_p90": round(frac_above_ref_p90, 6),
            "panel_dispersion": _summarize_panel_dispersion(
                sds=sds,
                ref_sds=ref_sds,
                expressed_symbols=expressed_symbols,
                gene_panels=panels,
            ),
        }

    return {
        "schema": "medusa.transcriptomics.replicate_dispersion_audit.v1",
        "engine_version": ATTENUATION_ENGINE_VERSION,
        "reference_condition": ref_cond,
        "data_level": data_level,
        "dispersion_scale": dispersion_scale,
        "min_global_mean": float(min_global_mean),
        "heteroscedastic_variance_ratio_threshold": float(heteroscedastic_variance_ratio_threshold),
        "total_gene_count": n_genes,
        "expressed_gene_count": int(filtered_mat.shape[0]),
        "condition_count": len(condition_reports),
        "conditions": condition_reports,
        "max_variance_ratio_condition": worst_cond,
        "max_median_variance_ratio_vs_reference": round(worst_ratio, 6),
        "elevated_dispersion_conditions": sorted(elevated_conditions),
        "limitations": [
            "Within-condition replicate standard deviations summarize descriptive variability in the imported matrix.",
            "Condition-wise heteroscedasticity flags do not refit dispersion parameters or perform differential testing in MEDUSA.",
        ],
        "calibration_gate": {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": "Descriptive replicate-dispersion audit cannot calibrate dynamical parameters or replace external count-model dispersion.",
        },
        "scientific_scope": {
            "statistics_computed_by_medusa": False,
            "descriptive_replicate_qc_only": True,
            "parameter_calibration_performed": False,
            "mechanistic_validation_claimed": False,
            "clinical_use_authorized": False,
        },
    }


def _validate_york_correlation(x: np.ndarray, r: np.ndarray) -> np.ndarray:
    r_arr = np.asarray(r, dtype=float)
    if r_arr.shape != x.shape:
        raise ValueError("Error correlation vector r must have length matching x and y")
    if not np.all(np.isfinite(r_arr)):
        raise ValueError("Error correlation vector r must be finite")
    if np.any(np.abs(r_arr) >= 1.0):
        raise ValueError("Error correlation values in r must lie strictly in (-1, 1)")
    return r_arr


def _york_origin_fit(
    x: np.ndarray,
    y: np.ndarray,
    sx: np.ndarray,
    sy: np.ndarray,
    r: np.ndarray | None = None,
) -> dict[str, float]:
    """Fit through-origin errors-in-variables regression y = b * x with optional error correlation."""
    if r is None:
        w0 = 1.0 / (sy ** 2)
        b = float(np.sum(w0 * x * y) / max(float(np.sum(w0 * (x ** 2))), 1e-12))
        for _ in range(30):
            w = 1.0 / (sy ** 2 + (b ** 2) * (sx ** 2))
            denom = max(float(np.sum(w * (x ** 2))), 1e-12)
            b_new = float(np.sum(w * x * y) / denom)
            if abs(b_new - b) <= 1e-10:
                b = b_new
                break
            b = b_new
        w = 1.0 / (sy ** 2 + (b ** 2) * (sx ** 2))
        se_b = float(1.0 / math.sqrt(max(float(np.sum(w * (x ** 2))), 1e-12)))
        q = float(np.sum(w * ((y - b * x) ** 2)))
        df = len(x) - 1
        q_per_df = q / df
        i2 = max(0.0, (q - df) / max(q, 1e-12)) * 100.0
        return {
            "slope": b,
            "slope_se": se_b,
            "cochran_q": q,
            "degrees_of_freedom": df,
            "q_per_df": q_per_df,
            "i2_percent": i2,
        }

    r_arr = _validate_york_correlation(x, r)
    var_x = sx ** 2
    var_y = sy ** 2
    cov_xy = r_arr * sx * sy
    w0 = 1.0 / np.maximum(var_y, 1e-12)
    b = float(np.sum(w0 * x * y) / max(float(np.sum(w0 * (x ** 2))), 1e-12))
    for _ in range(60):
        w = 1.0 / np.maximum(var_y + (b ** 2) * var_x - 2.0 * b * cov_xy, 1e-12)
        beta = w * (x * var_y + b * y * var_x - (b * x + y) * cov_xy)
        denom = float(np.sum(w * beta * x))
        if abs(denom) <= 1e-12:
            denom = max(float(np.sum(w * (x ** 2))), 1e-12)
            b_new = float(np.sum(w * x * y) / denom)
        else:
            b_new = float(np.sum(w * beta * y) / denom)
        if abs(b_new - b) <= 1e-10:
            b = b_new
            break
        b = 0.5 * b + 0.5 * b_new if abs(b_new - b) > 5.0 else b_new
    w = 1.0 / np.maximum(var_y + (b ** 2) * var_x - 2.0 * b * cov_xy, 1e-12)
    beta = w * (x * var_y + b * y * var_x - (b * x + y) * cov_xy)
    info_b = float(np.sum(w * (beta ** 2)))
    if info_b <= 1e-12:
        info_b = max(float(np.sum(w * (x ** 2))), 1e-12)
    se_b = float(1.0 / math.sqrt(info_b))
    q = float(np.sum(w * ((y - b * x) ** 2)))
    df = max(len(x) - 1, 1)
    q_per_df = q / df
    i2 = max(0.0, (q - df) / max(q, 1e-12)) * 100.0
    return {
        "slope": b,
        "slope_se": se_b,
        "cochran_q": q,
        "degrees_of_freedom": df,
        "q_per_df": q_per_df,
        "i2_percent": i2,
    }


def _york_affine_fit(
    x: np.ndarray,
    y: np.ndarray,
    sx: np.ndarray,
    sy: np.ndarray,
    r: np.ndarray | None = None,
) -> dict[str, float]:
    """Fit affine errors-in-variables regression y = a + b * x via York (2004) IRLS."""
    xc = x - float(np.mean(x))
    yc = y - float(np.mean(y))
    denom_ols = float(np.sum(xc ** 2))
    b = float(np.sum(xc * yc) / denom_ols) if denom_ols > 1e-12 else 0.0
    var_x = sx ** 2
    var_y = sy ** 2
    x_bar = float(np.mean(x))
    y_bar = float(np.mean(y))
    beta = np.zeros_like(x)
    if r is None:
        w = 1.0 / np.maximum(var_y + (b ** 2) * var_x, 1e-12)
        for _ in range(40):
            w = 1.0 / np.maximum(var_y + (b ** 2) * var_x, 1e-12)
            w_sum = max(float(np.sum(w)), 1e-12)
            x_bar = float(np.sum(w * x) / w_sum)
            y_bar = float(np.sum(w * y) / w_sum)
            u = x - x_bar
            v = y - y_bar
            beta = w * (u * var_y + b * v * var_x)
            denom = float(np.sum(w * beta * u))
            if abs(denom) <= 1e-12:
                denom = max(float(np.sum(w * (u ** 2))), 1e-12)
                b_new = float(np.sum(w * u * v) / denom)
            else:
                b_new = float(np.sum(w * beta * v) / denom)
            if abs(b_new - b) <= 1e-10:
                b = b_new
                break
            b = b_new
        w = 1.0 / np.maximum(var_y + (b ** 2) * var_x, 1e-12)
        w_sum = max(float(np.sum(w)), 1e-12)
        x_bar = float(np.sum(w * x) / w_sum)
        y_bar = float(np.sum(w * y) / w_sum)
        u = x - x_bar
        v = y - y_bar
        beta = w * (u * var_y + b * v * var_x)
    else:
        r_arr = _validate_york_correlation(x, r)
        cov_xy = r_arr * sx * sy
        w = 1.0 / np.maximum(var_y + (b ** 2) * var_x - 2.0 * b * cov_xy, 1e-12)
        for _ in range(60):
            w = 1.0 / np.maximum(var_y + (b ** 2) * var_x - 2.0 * b * cov_xy, 1e-12)
            w_sum = max(float(np.sum(w)), 1e-12)
            x_bar = float(np.sum(w * x) / w_sum)
            y_bar = float(np.sum(w * y) / w_sum)
            u = x - x_bar
            v = y - y_bar
            beta = w * (u * var_y + b * v * var_x - (b * u + v) * cov_xy)
            denom = float(np.sum(w * beta * u))
            if abs(denom) <= 1e-12:
                denom = max(float(np.sum(w * (u ** 2))), 1e-12)
                b_new = float(np.sum(w * u * v) / denom)
            else:
                b_new = float(np.sum(w * beta * v) / denom)
            if abs(b_new - b) <= 1e-10:
                b = b_new
                break
            b = 0.5 * b + 0.5 * b_new if abs(b_new - b) > 5.0 else b_new
        w = 1.0 / np.maximum(var_y + (b ** 2) * var_x - 2.0 * b * cov_xy, 1e-12)
        w_sum = max(float(np.sum(w)), 1e-12)
        x_bar = float(np.sum(w * x) / w_sum)
        y_bar = float(np.sum(w * y) / w_sum)
        u = x - x_bar
        v = y - y_bar
        beta = w * (u * var_y + b * v * var_x - (b * u + v) * cov_xy)
    a = float(y_bar - b * x_bar)
    x_adj = x_bar + beta
    x_adj_bar = float(np.sum(w * x_adj) / w_sum)
    u_adj = x_adj - x_adj_bar
    info_b = float(np.sum(w * (u_adj ** 2)))
    if info_b <= 1e-12:
        info_b = max(float(np.sum(w * (u ** 2))), 1e-12)
    se_b = float(1.0 / math.sqrt(info_b))
    se_a = float(math.sqrt(max((1.0 / w_sum) + (x_adj_bar ** 2) * (se_b ** 2), 1e-12)))
    q = float(np.sum(w * ((y - a - b * x) ** 2)))
    df = max(len(x) - 2, 1)
    q_per_df = q / df
    i2 = max(0.0, (q - df) / max(q, 1e-12)) * 100.0
    return {
        "intercept": a,
        "intercept_se": se_a,
        "intercept_z": a / se_a if se_a > 1e-12 else 0.0,
        "slope": b,
        "slope_se": se_b,
        "cochran_q": q,
        "degrees_of_freedom": df,
        "q_per_df": q_per_df,
        "i2_percent": i2,
    }


def _compute_york_eiv_scaling(
    *,
    x_arm: str,
    y_arm: str,
    gene_ids: list[str],
    x_rows: dict[str, dict[str, Any]],
    y_rows: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Compute through-origin errors-in-variables (York/Deming) slope, Cochran Q/I2, and signal-vs-SE ratios."""
    n = len(gene_ids)
    if n < 3:
        return {
            "x_arm": x_arm,
            "y_arm": y_arm,
            "gene_count": n,
            "eiv_status": "insufficient_genes",
            "lfcse_available": False,
            "slope": None,
            "slope_se": None,
            "ci95_lower": None,
            "ci95_upper": None,
            "z_vs_unity": None,
            "cochran_q": None,
            "degrees_of_freedom": 0,
            "q_per_df": None,
            "i2_percent": None,
            "median_lfcse_x": None,
            "median_lfcse_y": None,
            "lfcse_ratio_y_over_x": None,
            "median_abs_wald_z_x": None,
            "median_abs_wald_z_y": None,
            "same_sign_fraction": None,
            "pearson_r": None,
            "spearman_rho": None,
            "scaling_classification": "insufficient_genes",
        }

    x = np.asarray([float(x_rows[gid]["log2FoldChange"]) for gid in gene_ids], dtype=float)
    y = np.asarray([float(y_rows[gid]["log2FoldChange"]) for gid in gene_ids], dtype=float)
    raw_sx = [x_rows[gid].get("lfcSE") for gid in gene_ids]
    raw_sy = [y_rows[gid].get("lfcSE") for gid in gene_ids]
    has_lfcse = all(val is not None and math.isfinite(float(val)) and float(val) > 0.0 for val in (*raw_sx, *raw_sy))
    x_norm2 = float(np.sum(x ** 2))
    same_sign = float(np.mean((x * y) > 0.0)) if np.any(x != 0) else 0.0
    pearson = _safe_pearson(x, y)
    spearman = _safe_spearman(x.tolist(), y.tolist()).get("rho")

    if x_norm2 <= 1e-12:
        return {
            "x_arm": x_arm,
            "y_arm": y_arm,
            "gene_count": n,
            "eiv_status": "degenerate_zero_predictor_norm",
            "lfcse_available": has_lfcse,
            "slope": None,
            "slope_se": None,
            "ci95_lower": None,
            "ci95_upper": None,
            "z_vs_unity": None,
            "cochran_q": None,
            "degrees_of_freedom": n - 1,
            "q_per_df": None,
            "i2_percent": None,
            "median_lfcse_x": None,
            "median_lfcse_y": None,
            "lfcse_ratio_y_over_x": None,
            "median_abs_wald_z_x": None,
            "median_abs_wald_z_y": None,
            "same_sign_fraction": round(same_sign, 6),
            "pearson_r": pearson,
            "spearman_rho": round(float(spearman), 6) if spearman is not None else None,
            "scaling_classification": "degenerate_zero_predictor",
        }

    if has_lfcse:
        sx = np.asarray([float(v) for v in raw_sx], dtype=float)
        sy = np.asarray([float(v) for v in raw_sy], dtype=float)
        fit = _york_origin_fit(x, y, sx, sy)
        b = fit["slope"]
        se_b = fit["slope_se"]
        q = fit["cochran_q"]
        df = int(fit["degrees_of_freedom"])
        q_per_df = fit["q_per_df"]
        i2 = fit["i2_percent"]
        z_vs_one = (b - 1.0) / se_b if se_b > 1e-12 else 0.0
        med_sx = float(np.median(sx))
        med_sy = float(np.median(sy))
        lfcse_ratio = med_sy / med_sx if med_sx > 1e-12 else None
        med_zx = float(np.median(np.abs(x) / sx))
        med_zy = float(np.median(np.abs(y) / sy))
        eiv_status = "eiv_york_weighted"
    else:
        b = float(np.sum(x * y) / x_norm2)
        resid = y - b * x
        sigma2 = float(np.sum(resid ** 2)) / max(n - 1, 1)
        se_b = math.sqrt(max(sigma2, 1e-12) / x_norm2)
        q = None
        df = n - 1
        q_per_df = None
        i2 = None
        z_vs_one = (b - 1.0) / se_b if se_b > 1e-12 else 0.0
        med_sx = None
        med_sy = None
        lfcse_ratio = None
        med_zx = None
        med_zy = None
        eiv_status = "ols_fallback_no_lfcse"

    if i2 is not None and b < 0.85 and i2 >= 50.0:
        classification = "heterogeneous_partial_or_bimodal_attenuation"
    elif b < 0.85 and z_vs_one <= -2.0 and (i2 is None or i2 < 50.0):
        classification = "homogeneous_partial_attenuation"
    elif 0.85 <= b <= 1.15 and abs(z_vs_one) < 2.0 and (i2 is None or i2 < 50.0):
        classification = "unit_collinear_1to1"
    else:
        classification = "divergent_or_amplified_scaling"

    return {
        "x_arm": x_arm,
        "y_arm": y_arm,
        "gene_count": n,
        "eiv_status": eiv_status,
        "lfcse_available": has_lfcse,
        "slope": round(b, 6),
        "slope_se": round(se_b, 6),
        "ci95_lower": round(b - 1.96 * se_b, 6),
        "ci95_upper": round(b + 1.96 * se_b, 6),
        "z_vs_unity": round(z_vs_one, 4),
        "cochran_q": round(q, 4) if q is not None else None,
        "degrees_of_freedom": df,
        "q_per_df": round(q_per_df, 4) if q_per_df is not None else None,
        "i2_percent": round(i2, 2) if i2 is not None else None,
        "median_lfcse_x": round(med_sx, 6) if med_sx is not None else None,
        "median_lfcse_y": round(med_sy, 6) if med_sy is not None else None,
        "lfcse_ratio_y_over_x": round(lfcse_ratio, 6) if lfcse_ratio is not None else None,
        "median_abs_wald_z_x": round(med_zx, 4) if med_zx is not None else None,
        "median_abs_wald_z_y": round(med_zy, 4) if med_zy is not None else None,
        "same_sign_fraction": round(same_sign, 6),
        "pearson_r": pearson,
        "spearman_rho": round(float(spearman), 6) if spearman is not None else None,
        "scaling_classification": classification,
    }


def evaluate_cross_arm_effect_scaling(
    *,
    differential_report: dict[str, Any],
    baseline_contrast_id: str,
    arms: list[dict[str, Any]],
    fdr_threshold: float = 0.05,
    lfc_threshold: float = 0.0,
    gene_panels: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Audit lfcSE-aware cross-arm effect-size scaling, SE symmetry, and EIV heterogeneity across partitions."""
    if len(arms) < 2 or len(arms) > 6:
        raise ValueError("Cross-arm effect scaling requires between 2 and 6 perturbation arms")
    rows_by_contrast = differential_report.get("rows_by_contrast", {})
    if baseline_contrast_id not in rows_by_contrast:
        raise ValueError(f"Unknown baseline_contrast_id: {baseline_contrast_id}")
    base_by_gene = {row["gene_id"]: row for row in rows_by_contrast[baseline_contrast_id]}

    arm_ids: list[str] = []
    inter_tables: dict[str, dict[str, dict[str, Any]]] = {}
    common_ids = set(base_by_gene)
    for item in arms:
        aid = str(item["arm_id"])
        i_cid = str(item["interaction_contrast_id"])
        if aid in inter_tables:
            raise ValueError(f"Duplicate arm_id: {aid}")
        if i_cid not in rows_by_contrast:
            raise ValueError(f"Unknown interaction contrast_id for arm '{aid}': {i_cid}")
        arm_ids.append(aid)
        inter_tables[aid] = {row["gene_id"]: row for row in rows_by_contrast[i_cid]}
        common_ids &= set(inter_tables[aid])

    if not common_ids:
        raise ValueError("No overlapping gene_ids across baseline and arm interaction contrasts")

    symbol_by_gene = {
        gid: ((base_by_gene[gid].get("gene_symbol") or "").strip().upper() or gid)
        for gid in common_ids
    }
    base_sig = {gid for gid in common_ids if _row_significant(base_by_gene[gid], fdr_threshold, lfc_threshold)}
    inter_sig = {
        aid: {gid for gid in common_ids if _row_significant(inter_tables[aid][gid], fdr_threshold, lfc_threshold)}
        for aid in arm_ids
    }

    partitions: dict[str, list[str]] = {
        "all_arms_shared_significant": sorted(set.intersection(*(inter_sig[a] for a in arm_ids))),
        "baseline_significant_universe": sorted(base_sig),
    }
    if len(arm_ids) >= 3:
        for omitted in arm_ids:
            present = [a for a in arm_ids if a != omitted]
            shared_others = set.intersection(*(inter_sig[a] for a in present)) - inter_sig[omitted]
            partitions[f"{'+'.join(present)}_excluding_{omitted}"] = sorted(shared_others)

    panels = gene_panels if gene_panels is not None else SIGNATURES
    by_sym: dict[str, list[str]] = {}
    for gid, sym in symbol_by_gene.items():
        by_sym.setdefault(sym, []).append(gid)
    for panel_id, spec in sorted(panels.items()):
        p_ids = sorted(
            {
                gid
                for sym in spec.get("genes", ())
                for gid in by_sym.get(str(sym).strip().upper(), ())
            }
        )
        partitions[f"panel:{panel_id}"] = p_ids

    partition_reports: dict[str, dict[str, Any]] = {}
    homogeneous_attenuation_findings: list[dict[str, Any]] = []
    heterogeneous_divergence_findings: list[dict[str, Any]] = []
    unit_collinear_findings: list[dict[str, Any]] = []

    for part_id, gene_ids in partitions.items():
        pair_results: dict[str, dict[str, Any]] = {}
        for x_arm in arm_ids:
            for y_arm in arm_ids:
                if x_arm == y_arm:
                    continue
                key = f"{y_arm}__on__{x_arm}"
                res = _compute_york_eiv_scaling(
                    x_arm=x_arm,
                    y_arm=y_arm,
                    gene_ids=gene_ids,
                    x_rows=inter_tables[x_arm],
                    y_rows=inter_tables[y_arm],
                )
                pair_results[key] = res
                finding = {
                    "partition_id": part_id,
                    "pair_key": key,
                    "x_arm": x_arm,
                    "y_arm": y_arm,
                    "gene_count": res["gene_count"],
                    "slope": res["slope"],
                    "slope_se": res["slope_se"],
                    "i2_percent": res["i2_percent"],
                    "lfcse_ratio_y_over_x": res["lfcse_ratio_y_over_x"],
                }
                if res["scaling_classification"] == "homogeneous_partial_attenuation":
                    homogeneous_attenuation_findings.append(finding)
                elif res["scaling_classification"] == "heterogeneous_partial_or_bimodal_attenuation":
                    heterogeneous_divergence_findings.append(finding)
                elif res["scaling_classification"] == "unit_collinear_1to1":
                    unit_collinear_findings.append(finding)

        partition_reports[part_id] = {
            "partition_id": part_id,
            "gene_count": len(gene_ids),
            "pairwise_eiv_scaling": pair_results,
        }

    return {
        "schema": "medusa.transcriptomics.cross_arm_effect_scaling_audit.v1",
        "engine_version": ATTENUATION_ENGINE_VERSION,
        "baseline_contrast_id": baseline_contrast_id,
        "arm_order": arm_ids,
        "shared_universe_gene_count": len(common_ids),
        "thresholds": {
            "fdr_threshold": fdr_threshold,
            "absolute_log2_fold_change_threshold": lfc_threshold,
        },
        "partitions": partition_reports,
        "summary": {
            "homogeneous_partial_attenuation_findings": homogeneous_attenuation_findings,
            "heterogeneous_divergence_findings": heterogeneous_divergence_findings,
            "unit_collinear_1to1_findings": unit_collinear_findings,
        },
        "limitations": [
            "Errors-in-variables (York/Deming) regression and Cochran Q/I2 summarize imported DESeq2 log2FoldChange and lfcSE estimates only.",
            "Uniform sub-unity scaling with near-zero I2 is compatible with incomplete perturbation efficacy or upstream buffering and cannot distinguish those mechanisms without protein/cleavage assays.",
        ],
        "calibration_gate": {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": "Cross-arm EIV effect scaling audits imported summary statistics and does not calibrate ODE parameters.",
        },
        "scientific_scope": {
            "statistics_computed_by_medusa": False,
            "parameter_calibration_performed": False,
            "mechanistic_validation_claimed": False,
            "clinical_use_authorized": False,
        },
    }



SAMPLE_COVARIANCE_VIF_BIFURCATION_SCHEMA = "medusa.transcriptomics.sample_covariance_vif_bifurcation.v1"


def _build_within_condition_residual_unit_matrix(*, expr_ctx: dict[str, Any]) -> dict[str, Any]:
    """Build pooled within-condition normalized residual vectors and replicate variances per gene."""
    by_condition: dict[str, list[dict[str, Any]]] = expr_ctx["by_condition"]
    filtered_mat: np.ndarray = expr_ctx["filtered_mat"]
    expressed_gene_ids: list[str] = expr_ctx["expressed_gene_ids"]
    sample_col_idx: dict[str, int] = expr_ctx["sample_col_idx"]

    replicated_conds = [cond for cond in expr_ctx["sorted_conditions"] if len(by_condition[cond]) >= 2]
    if not replicated_conds:
        raise ValueError("Expression matrix requires at least one condition with >= 2 replicates for residual covariance")

    residual_blocks: list[np.ndarray] = []
    cond_stats: dict[str, dict[str, Any]] = {}
    total_samples = 0
    for cond in replicated_conds:
        cols = [sample_col_idx[str(s["sample_id"])] for s in by_condition[cond]]
        n_c = len(cols)
        block = filtered_mat[:, cols]
        means = np.mean(block, axis=1, keepdims=True)
        residual_blocks.append(block - means)
        var_vec = np.var(block, axis=1, ddof=1)
        cond_stats[cond] = {"n": n_c, "var": var_vec}
        total_samples += n_c

    df_res = total_samples - len(replicated_conds)
    if df_res < 2:
        raise ValueError("Pooled within-condition residual degrees of freedom must be >= 2")

    res_mat = np.hstack(residual_blocks)
    norms = np.linalg.norm(res_mat, axis=1)
    valid_mask = np.isfinite(norms) & (norms > 1e-12)
    valid_indices = np.flatnonzero(valid_mask)
    if valid_indices.size < 6:
        raise ValueError("Fewer than 6 genes exhibit non-zero within-condition expression variance")

    u_unit = res_mat[valid_indices, :] / norms[valid_indices, None]
    gene_to_unit_row = {expressed_gene_ids[int(g_idx)]: int(u_row) for u_row, g_idx in enumerate(valid_indices)}
    gene_to_full_row = {gid: int(idx) for idx, gid in enumerate(expressed_gene_ids)}
    return {
        "replicated_conditions": replicated_conds,
        "replicated_condition_count": len(replicated_conds),
        "replicated_sample_count": total_samples,
        "within_condition_df": df_res,
        "expressed_gene_count": len(expressed_gene_ids),
        "valid_variance_gene_count": int(valid_indices.size),
        "zero_variance_genes_excluded": int(len(expressed_gene_ids) - int(valid_indices.size)),
        "u_unit": u_unit,
        "gene_to_unit_row": gene_to_unit_row,
        "gene_to_full_row": gene_to_full_row,
        "cond_stats": cond_stats,
    }


def _compute_panel_vif_and_camera(
    *,
    gene_ids: list[str],
    z_by_gene: dict[str, float],
    row_lookup: dict[str, dict[str, Any]],
    panel_map: dict[str, dict[str, Any]],
    res_ctx: dict[str, Any],
    fdr_threshold: float,
) -> list[dict[str, Any]]:
    """Compute exact O(m*N) inter-gene VIF and CAMERA competitive statistics for residual localization panels."""
    valid_gene_ids = [gid for gid in gene_ids if gid in z_by_gene]
    n = len(valid_gene_ids)
    if n < 6:
        return []
    z_vec = np.asarray([float(z_by_gene[gid]) for gid in valid_gene_ids], dtype=float)
    panel_indices, _ = _match_gene_panel_memberships(gene_ids=valid_gene_ids, row_lookup=row_lookup, panel_map=panel_map)
    if not panel_indices:
        return []

    u_unit: np.ndarray = res_ctx["u_unit"]
    gene_to_unit_row: dict[str, int] = res_ctx["gene_to_unit_row"]
    df_res = int(res_ctx["within_condition_df"])
    all_idx_set = set(range(n))

    rows: list[dict[str, Any]] = []
    p_naive: list[float] = []
    p_vif_self: list[float] = []
    p_camera: list[float] = []
    for pid, idxs in panel_indices.items():
        m = len(idxs)
        z_p = z_vec[idxs]
        mean_p = float(np.mean(z_p))
        naive_z = math.sqrt(m) * mean_p
        naive_p = float(math.erfc(abs(naive_z) / math.sqrt(2.0)))

        unit_rows = [gene_to_unit_row[valid_gene_ids[i]] for i in idxs if valid_gene_ids[i] in gene_to_unit_row]
        m_corr = len(unit_rows)
        if m_corr >= 2:
            u_sum = np.sum(u_unit[unit_rows, :], axis=0)
            vif_raw = float(np.dot(u_sum, u_sum)) / float(m_corr)
            mean_rho = (vif_raw - 1.0) / float(m_corr - 1)
            vif_eff = max(1.0, vif_raw)
        else:
            vif_raw = 1.0
            mean_rho = 0.0
            vif_eff = 1.0

        vif_self_z = naive_z / math.sqrt(vif_eff)
        vif_self_p = float(math.erfc(abs(vif_self_z) / math.sqrt(2.0)))

        comp_idxs = sorted(all_idx_set - set(idxs))
        if len(comp_idxs) >= 2:
            z_c = z_vec[comp_idxs]
            mean_c = float(np.mean(z_c))
            ss_p = float(np.sum((z_p - mean_p) ** 2))
            ss_c = float(np.sum((z_c - mean_c) ** 2))
            s_pooled = math.sqrt(max((ss_p + ss_c) / float(max(n - 2, 1)), 1e-12))
            se_cam = s_pooled * math.sqrt((vif_eff / float(m)) + (1.0 / float(len(comp_idxs))))
            camera_t = (mean_p - mean_c) / max(se_cam, 1e-12)
            camera_p = float(2.0 * student_t.sf(abs(camera_t), df=df_res))
        else:
            s_pooled = None
            camera_t = None
            camera_p = 1.0

        rows.append({
            "panel_id": pid,
            "panel_source": str((panel_map.get(pid) or {}).get("panel_source", "custom")),
            "matched_gene_count": m,
            "expression_matched_gene_count": m_corr,
            "mean_standardized_residual_z": round(mean_p, 4),
            "mean_intergene_correlation": round(mean_rho, 6),
            "variance_inflation_factor_raw": round(vif_raw, 4),
            "variance_inflation_factor_effective": round(vif_eff, 4),
            "naive_z_score": round(naive_z, 4),
            "naive_p_two_sided": round(naive_p, 10),
            "vif_self_contained_z_score": round(vif_self_z, 4),
            "vif_self_contained_p_two_sided": round(vif_self_p, 10),
            "pooled_within_partition_sd": (round(s_pooled, 4) if s_pooled is not None else None),
            "camera_t_stat": (round(camera_t, 4) if camera_t is not None else None),
            "camera_df": df_res,
            "camera_p_two_sided": round(camera_p, 10),
        })
        p_naive.append(naive_p)
        p_vif_self.append(vif_self_p)
        p_camera.append(camera_p)

    q_naive = _benjamini_hochberg(p_naive)
    q_vif_self = _benjamini_hochberg(p_vif_self)
    q_camera = _benjamini_hochberg(p_camera)
    for row, qn, qv, qc in zip(rows, q_naive, q_vif_self, q_camera):
        row["naive_padj_bh"] = round(qn, 10)
        row["vif_self_contained_padj_bh"] = round(qv, 10)
        row["camera_padj_bh"] = round(qc, 10)
        n_sig = qn <= fdr_threshold
        v_sig = qv <= fdr_threshold
        c_sig = (row["camera_t_stat"] is not None) and (qc <= fdr_threshold)
        row["naive_significant"] = n_sig
        row["vif_self_contained_significant"] = v_sig
        row["camera_significant"] = c_sig
        if c_sig and v_sig:
            cls = "survives_vif_and_camera"
        elif v_sig:
            cls = "survives_vif_self_only"
        elif n_sig:
            cls = "coexpression_inflated_naive_only"
        else:
            cls = "not_significant"
        row["coexpression_inflation_classification"] = cls

    rows.sort(
        key=lambda item: (
            item["camera_padj_bh"],
            -abs(float(item["camera_t_stat"] or 0.0)),
            -abs(float(item["vif_self_contained_z_score"])),
            item["panel_id"],
        )
    )
    return rows


def _resolve_baseline_control_pair(conds: list[str], preferred_ref: str | None) -> tuple[str, str] | None:
    if preferred_ref and preferred_ref in conds:
        base_prefix = preferred_ref.split("__")[0].strip().upper()
        siblings = [c for c in conds if c.split("__")[0].strip().upper() == base_prefix and "DOX" not in c.upper()]
        if len(siblings) == 2:
            untreated = [c for c in siblings if "UNTREAT" in c.upper() or "CTRL" in c.upper() or "BASAL" in c.upper()]
            treated = [c for c in siblings if c not in untreated]
            if untreated and treated:
                return untreated[0], treated[0]
            return sorted(siblings)[0], sorted(siblings)[1]
    ctrl_cands = [c for c in conds if c.upper().startswith("CONTROL__") and "DOX" not in c.upper()]
    if len(ctrl_cands) == 2:
        untreated = [c for c in ctrl_cands if "UNTREAT" in c.upper()]
        treated = [c for c in ctrl_cands if c not in untreated]
        if untreated and treated:
            return untreated[0], treated[0]
    return None


def _compare_sample_welch_vs_deseq_proxy_r(
    *,
    x_arm: str,
    y_arm: str,
    gene_ids: list[str],
    x_rows: dict[str, dict[str, Any]],
    y_rows: dict[str, dict[str, Any]],
    ctrl_rows: dict[str, dict[str, Any]],
    res_ctx: dict[str, Any],
    preferred_ref: str | None,
) -> dict[str, Any]:
    """Compare DESeq2 diagonal-SE shared-control correlation proxy against empirical sample-matrix Welch correlation."""
    conds: list[str] = res_ctx["replicated_conditions"]
    cond_stats: dict[str, dict[str, Any]] = res_ctx["cond_stats"]
    gene_to_full_row: dict[str, int] = res_ctx["gene_to_full_row"]
    base_pair = _resolve_baseline_control_pair(conds, preferred_ref)
    if base_pair is None:
        return {"status": "skipped_baseline_condition_pair_unmatched"}
    base_u, base_t = base_pair
    x_conds = _match_arm_conditions(x_arm, conds, base_u)
    y_conds = _match_arm_conditions(y_arm, conds, base_u)
    if len(x_conds) != 2 or len(y_conds) != 2:
        return {
            "status": "skipped_arm_condition_pair_unmatched",
            "x_matched_conditions": x_conds,
            "y_matched_conditions": y_conds,
        }

    matched_gids = [gid for gid in gene_ids if gid in gene_to_full_row]
    if len(matched_gids) < 6:
        return {"status": "insufficient_matched_genes", "matched_gene_count": len(matched_gids)}

    sx_arr, ok_x = _extract_valid_lfcse(x_rows, matched_gids)
    sy_arr, ok_y = _extract_valid_lfcse(y_rows, matched_gids)
    sc_arr, ok_c = _extract_valid_lfcse(ctrl_rows, matched_gids)
    if not (ok_x and ok_y and ok_c and sx_arr is not None and sy_arr is not None and sc_arr is not None):
        return {"status": "missing_lfcse"}

    row_idxs = np.asarray([gene_to_full_row[gid] for gid in matched_gids], dtype=int)
    v_base = (
        cond_stats[base_u]["var"][row_idxs] / float(cond_stats[base_u]["n"])
        + cond_stats[base_t]["var"][row_idxs] / float(cond_stats[base_t]["n"])
    )
    v_x_arm = sum(cond_stats[c]["var"][row_idxs] / float(cond_stats[c]["n"]) for c in x_conds)
    v_y_arm = sum(cond_stats[c]["var"][row_idxs] / float(cond_stats[c]["n"]) for c in y_conds)
    v_x_int = np.maximum(v_base + v_x_arm, 1e-12)
    v_y_int = np.maximum(v_base + v_y_arm, 1e-12)

    r_welch = np.clip(v_base / np.sqrt(v_x_int * v_y_int), 0.0, 0.95)
    r_proxy = np.clip((sc_arr ** 2) / np.maximum(sx_arr * sy_arr, 1e-18), 0.0, 0.95)

    n_base_inv = (1.0 / float(cond_stats[base_u]["n"])) + (1.0 / float(cond_stats[base_t]["n"]))
    n_x_inv = n_base_inv + sum(1.0 / float(cond_stats[c]["n"]) for c in x_conds)
    n_y_inv = n_base_inv + sum(1.0 / float(cond_stats[c]["n"]) for c in y_conds)
    r_homoscedastic_design = float(n_base_inv / math.sqrt(n_x_inv * n_y_inv))

    x_val = np.asarray([float(x_rows[gid]["log2FoldChange"]) for gid in matched_gids], dtype=float)
    y_val = np.asarray([float(y_rows[gid]["log2FoldChange"]) for gid in matched_gids], dtype=float)
    fe_proxy = _york_affine_fit(x_val, y_val, sx_arr, sy_arr, _validate_york_correlation(x_val, r_proxy))
    fe_welch = _york_affine_fit(x_val, y_val, sx_arr, sy_arr, _validate_york_correlation(x_val, r_welch))
    sp = _safe_spearman(r_proxy.tolist(), r_welch.tolist())
    return {
        "status": "computed",
        "matched_gene_count": len(matched_gids),
        "baseline_conditions": [base_u, base_t],
        "x_conditions": x_conds,
        "y_conditions": y_conds,
        "deseq_proxy_r_median": round(float(np.median(r_proxy)), 6),
        "sample_welch_r_median": round(float(np.median(r_welch)), 6),
        "homoscedastic_balanced_design_r": round(r_homoscedastic_design, 6),
        "median_abs_r_difference": round(float(np.median(np.abs(r_welch - r_proxy))), 6),
        "spearman_proxy_vs_welch_r": sp.get("rho"),
        "proxy_york_affine_slope": round(float(fe_proxy["slope"]), 6),
        "welch_york_affine_slope": round(float(fe_welch["slope"]), 6),
        "proxy_york_i2_percent": round(float(fe_proxy["i2_percent"]), 2),
        "welch_york_i2_percent": round(float(fe_welch["i2_percent"]), 2),
    }


def evaluate_sample_covariance_vif_bifurcation(
    *,
    samples: list[dict[str, Any]],
    genes: list[dict[str, Any]],
    matrix: dict[str, list[float]],
    data_level: str,
    differential_report: dict[str, Any],
    baseline_contrast_id: str,
    arms: list[dict[str, Any]],
    fdr_threshold: float = 0.05,
    absolute_log2_fold_change_threshold: float = 0.0,
    z_outlier_threshold: float = 3.0,
    top_drivers_limit: int = 15,
    min_global_mean: float = 0.0,
    reference_condition: str | None = None,
    gene_panels: dict[str, dict[str, Any]] | None = None,
    reference_differential_report: dict[str, Any] | None = None,
    reference_label: str | None = None,
) -> dict[str, Any]:
    """Adjust RI14 DL-York residual localization for within-condition inter-gene correlation (CAMERA VIF) and audit SE correlation proxies."""
    if not (0.0 < fdr_threshold < 1.0):
        raise ValueError("fdr_threshold must lie within (0, 1)")
    if min_global_mean < 0.0 or not math.isfinite(min_global_mean):
        raise ValueError("min_global_mean must be finite and >= 0")

    expr_ctx = _prepare_log2_expression_context(
        samples=samples,
        genes=genes,
        matrix=matrix,
        data_level=data_level,
        reference_condition=reference_condition,
        min_global_mean=min_global_mean,
    )
    res_ctx = _build_within_condition_residual_unit_matrix(expr_ctx=expr_ctx)

    panel_map = gene_panels or {pid: {**spec, "panel_source": "builtin_candidate_signature"} for pid, spec in SIGNATURES.items()}
    rows_by_contrast = _normalize_contrast_gene_maps(differential_report.get("rows_by_contrast") or {})
    if baseline_contrast_id not in rows_by_contrast:
        raise ValueError(f"Unknown baseline_contrast_id: {baseline_contrast_id}")
    if len(arms) < 2:
        raise ValueError("At least two perturbation arms are required")

    arm_ids = [str(arm["arm_id"]) for arm in arms]
    int_tables = {str(arm["arm_id"]): rows_by_contrast[str(arm["interaction_contrast_id"])] for arm in arms if str(arm["interaction_contrast_id"]) in rows_by_contrast}
    if len(int_tables) != len(arms):
        missing = [str(arm["interaction_contrast_id"]) for arm in arms if str(arm["interaction_contrast_id"]) not in rows_by_contrast]
        raise ValueError(f"Unknown interaction_contrast_id(s): {missing}")

    req_contrasts = [str(arm["interaction_contrast_id"]) for arm in arms]
    pert_tables: dict[str, dict[str, dict[str, Any]]] = {}
    for arm in arms:
        pcid = arm.get("perturbed_stress_contrast_id") or arm.get("perturbed_contrast_id")
        if pcid:
            if str(pcid) not in rows_by_contrast:
                raise ValueError(f"Unknown perturbed_stress_contrast_id '{pcid}' for arm '{arm['arm_id']}'")
            pert_tables[str(arm["arm_id"])] = rows_by_contrast[str(pcid)]
            req_contrasts.append(str(pcid))

    partitions, common_ids = _partition_baseline_genes_for_arms(
        rows_by_contrast=rows_by_contrast,
        baseline_contrast_id=baseline_contrast_id,
        required_contrasts=req_contrasts,
        fdr_threshold=fdr_threshold,
        lfc_threshold=absolute_log2_fold_change_threshold,
    )
    if len(partitions["baseline_all_significant"]) < 6:
        raise ValueError("Fewer than 6 baseline-significant genes share valid log2FC and lfcSE across declared contrasts")

    base_rows = rows_by_contrast[baseline_contrast_id]
    partition_reports: dict[str, dict[str, Any]] = {}
    surviving_camera_events: list[dict[str, Any]] = []
    inflated_naive_only_events: list[dict[str, Any]] = []
    welch_vs_proxy_summary: dict[str, dict[str, Any]] = {}
    max_vif_observed = 1.0

    for part_id, gene_ids in partitions.items():
        if len(gene_ids) < 6:
            continue
        corr_pairs: dict[str, dict[str, Any]] = {}
        for x_arm in arm_ids:
            for y_arm in arm_ids:
                if x_arm == y_arm:
                    continue
                pair_key = f"{y_arm}__on__{x_arm}"
                raw_pair = _analyze_correlated_residual_pair(
                    x_label=x_arm,
                    y_label=y_arm,
                    gene_ids=gene_ids,
                    x_rows=int_tables[x_arm],
                    y_rows=int_tables[y_arm],
                    ctrl_rows=base_rows,
                    correlated_errors=True,
                    z_threshold=z_outlier_threshold,
                    top_drivers_limit=top_drivers_limit,
                    panel_map=panel_map,
                )
                z_map = raw_pair.pop("_internal_z_by_gene", {})
                vif_panels = _compute_panel_vif_and_camera(
                    gene_ids=gene_ids,
                    z_by_gene=z_map,
                    row_lookup=int_tables[x_arm],
                    panel_map=panel_map,
                    res_ctx=res_ctx,
                    fdr_threshold=fdr_threshold,
                )
                for p_row in vif_panels:
                    max_vif_observed = max(max_vif_observed, float(p_row["variance_inflation_factor_effective"]))
                    ev = {
                        "partition_id": part_id,
                        "pair_id": pair_key,
                        "panel_id": p_row["panel_id"],
                        "matched_gene_count": p_row["matched_gene_count"],
                        "mean_intergene_correlation": p_row["mean_intergene_correlation"],
                        "variance_inflation_factor_effective": p_row["variance_inflation_factor_effective"],
                        "naive_padj_bh": p_row["naive_padj_bh"],
                        "vif_self_contained_padj_bh": p_row["vif_self_contained_padj_bh"],
                        "camera_padj_bh": p_row["camera_padj_bh"],
                        "camera_t_stat": p_row["camera_t_stat"],
                    }
                    if p_row["coexpression_inflation_classification"] == "survives_vif_and_camera":
                        surviving_camera_events.append(ev)
                    elif p_row["coexpression_inflation_classification"] == "coexpression_inflated_naive_only":
                        inflated_naive_only_events.append(ev)

                welch_cmp = _compare_sample_welch_vs_deseq_proxy_r(
                    x_arm=x_arm,
                    y_arm=y_arm,
                    gene_ids=gene_ids,
                    x_rows=int_tables[x_arm],
                    y_rows=int_tables[y_arm],
                    ctrl_rows=base_rows,
                    res_ctx=res_ctx,
                    preferred_ref=reference_condition,
                )
                if part_id == "baseline_all_significant" and welch_cmp.get("status") == "computed":
                    welch_vs_proxy_summary[pair_key] = welch_cmp

                corr_pairs[pair_key] = {
                    "x_arm": x_arm,
                    "y_arm": y_arm,
                    "gene_count": len(gene_ids),
                    "status": raw_pair.get("status"),
                    "residual_regime": raw_pair.get("residual_regime"),
                    "affine_i2_percent": (raw_pair.get("fixed_effects_york") or {}).get("affine_i2_percent"),
                    "excess_sigma_iso": (raw_pair.get("random_effects_dl_york") or {}).get("excess_sigma_iso"),
                    "welch_vs_deseq_proxy_correlation": welch_cmp,
                    "vif_camera_panel_localization": vif_panels,
                }
        partition_reports[part_id] = {
            "partition_id": part_id,
            "gene_count": len(gene_ids),
            "correlated_interaction_pairs": corr_pairs,
        }

    ref_comparison: dict[str, Any] = {"status": "not_requested"}
    if reference_differential_report is not None:
        ref_rows = _normalize_contrast_gene_maps(reference_differential_report.get("rows_by_contrast") or {})
        part_id = "baseline_all_significant"
        if baseline_contrast_id in ref_rows and all(c in ref_rows for c in req_contrasts) and part_id in partition_reports:
            ref_parts, _ = _partition_baseline_genes_for_arms(
                rows_by_contrast=ref_rows,
                baseline_contrast_id=baseline_contrast_id,
                required_contrasts=req_contrasts,
                fdr_threshold=fdr_threshold,
                lfc_threshold=absolute_log2_fold_change_threshold,
            )
            ref_base = ref_rows[baseline_contrast_id]
            pair_comp: dict[str, Any] = {}
            if len(ref_parts.get(part_id, [])) >= 6:
                for x_arm in arm_ids:
                    for y_arm in arm_ids:
                        if x_arm == y_arm:
                            continue
                        pair_key = f"{y_arm}__on__{x_arm}"
                        x_cid = str(next(a["interaction_contrast_id"] for a in arms if a["arm_id"] == x_arm))
                        y_cid = str(next(a["interaction_contrast_id"] for a in arms if a["arm_id"] == y_arm))
                        r_res = _analyze_correlated_residual_pair(
                            x_label=x_arm,
                            y_label=y_arm,
                            gene_ids=ref_parts[part_id],
                            x_rows=ref_rows[x_cid],
                            y_rows=ref_rows[y_cid],
                            ctrl_rows=ref_base,
                            correlated_errors=True,
                            z_threshold=z_outlier_threshold,
                            top_drivers_limit=top_drivers_limit,
                            panel_map=panel_map,
                        )
                        rz = r_res.pop("_internal_z_by_gene", {})
                        r_panels = _compute_panel_vif_and_camera(
                            gene_ids=ref_parts[part_id],
                            z_by_gene=rz,
                            row_lookup=ref_rows[x_cid],
                            panel_map=panel_map,
                            res_ctx=res_ctx,
                            fdr_threshold=fdr_threshold,
                        )
                        pri_panels = partition_reports[part_id]["correlated_interaction_pairs"][pair_key]["vif_camera_panel_localization"]
                        pri_cam = {p["panel_id"] for p in pri_panels if p["camera_significant"]}
                        ref_cam = {p["panel_id"] for p in r_panels if p["camera_significant"]}
                        pri_naive = {p["panel_id"] for p in pri_panels if p["naive_significant"]}
                        ref_naive = {p["panel_id"] for p in r_panels if p["naive_significant"]}
                        pair_comp[pair_key] = {
                            "primary_naive_significant_panels": sorted(pri_naive),
                            "reference_naive_significant_panels": sorted(ref_naive),
                            "primary_camera_significant_panels": sorted(pri_cam),
                            "reference_camera_significant_panels": sorted(ref_cam),
                            "camera_panel_jaccard": round(len(pri_cam & ref_cam) / max(len(pri_cam | ref_cam), 1), 4)
                            if (pri_cam or ref_cam) else 1.0,
                        }
                ref_comparison = {
                    "status": "computed",
                    "reference_label": reference_label or "secondary_reference",
                    "correlated_interaction_pairs": pair_comp,
                }
            else:
                ref_comparison = {"status": "insufficient_reference_genes"}
        else:
            ref_comparison = {"status": "missing_matching_contrasts_in_reference"}

    return {
        "schema": SAMPLE_COVARIANCE_VIF_BIFURCATION_SCHEMA,
        "engine_version": ATTENUATION_ENGINE_VERSION,
        "baseline_contrast_id": baseline_contrast_id,
        "arm_order": arm_ids,
        "shared_universe_gene_count": len(common_ids),
        "sample_covariance_context": {
            "dispersion_scale": expr_ctx["dispersion_scale"],
            "replicated_condition_count": res_ctx["replicated_condition_count"],
            "replicated_sample_count": res_ctx["replicated_sample_count"],
            "within_condition_df": res_ctx["within_condition_df"],
            "expressed_gene_count": res_ctx["expressed_gene_count"],
            "valid_variance_gene_count": res_ctx["valid_variance_gene_count"],
            "zero_variance_genes_excluded": res_ctx["zero_variance_genes_excluded"],
        },
        "thresholds": {
            "fdr_threshold": fdr_threshold,
            "absolute_log2_fold_change_threshold": absolute_log2_fold_change_threshold,
            "z_outlier_threshold": z_outlier_threshold,
            "min_global_mean": min_global_mean,
        },
        "partitions": partition_reports,
        "reference_comparison": ref_comparison,
        "summary": {
            "max_observed_vif_across_panels": round(max_vif_observed, 4),
            "camera_vif_surviving_event_count": len(surviving_camera_events),
            "coexpression_inflated_naive_only_event_count": len(inflated_naive_only_events),
            "surviving_camera_vif_events": surviving_camera_events,
            "coexpression_inflated_naive_only_events": inflated_naive_only_events,
            "welch_vs_deseq_proxy_baseline_all_significant": welch_vs_proxy_summary,
        },
        "limitations": [
            "Within-condition inter-gene residual correlation and VIF use sample-level normalized expression matrices across replicated conditions and assume approximate exchangeability across biological replicates.",
            "CAMERA competitive t-tests adjust panel variance for inter-gene correlation and overdispersed background residuals relative to an exploratory gene universe and do not perform mechanistic model calibration.",
            "Empirical Welch shared-control variance ratios reflect unshrunk sample replicate dispersion rather than DESeq2 moderated dispersion shrinking.",
        ],
        "calibration_gate": {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": "Sample-covariance VIF/CAMERA localization and Welch SE diagnostics are descriptive/auditing analyses without MQC/mtUPR parameter fitting.",
        },
        "scientific_scope": {
            "statistics_computed_by_medusa": False,
            "parameter_calibration_performed": False,
            "mechanistic_validation_claimed": False,
            "clinical_use_authorized": False,
        },
    }


def _summarize_panel_replicate_concordance(
    *,
    filtered_mat: np.ndarray,
    ref_means: np.ndarray,
    expressed_symbols: list[str | None],
    by_condition: dict[str, list[dict[str, Any]]],
    sorted_conditions: list[str],
    ref_cond: str,
    sample_col_idx: dict[str, int],
    gene_panels: dict[str, dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """Summarize replicate-resolved panel mean shifts vs reference to verify whether basal remodeling is multi-replicate."""
    symbol_index: dict[str, list[int]] = {}
    for row_idx, sym in enumerate(expressed_symbols):
        if sym is not None:
            symbol_index.setdefault(sym, []).append(row_idx)

    panel_reports: dict[str, dict[str, Any]] = {}
    concordant_findings: list[dict[str, Any]] = []
    for panel_id, spec in sorted(gene_panels.items()):
        p_rows = sorted(
            {
                row_idx
                for sym in spec.get("genes", ())
                for row_idx in symbol_index.get(str(sym).strip().upper(), ())
            }
        )
        if not p_rows:
            panel_reports[panel_id] = {
                "expressed_gene_count": 0,
                "status": "no_expressed_panel_genes",
                "conditions": {},
            }
            continue
        cond_map: dict[str, dict[str, Any]] = {}
        ref_panel = ref_means[p_rows]
        for cond in sorted_conditions:
            if cond == ref_cond:
                continue
            group = by_condition[cond]
            shifts: dict[str, float] = {}
            shift_vals: list[float] = []
            for item in group:
                sid = str(item["sample_id"])
                col = sample_col_idx[sid]
                delta = float(np.mean(filtered_mat[p_rows, col] - ref_panel))
                shifts[sid] = round(delta, 6)
                shift_vals.append(delta)
            arr = np.asarray(shift_vals, dtype=float)
            mean_shift = float(np.mean(arr))
            sd_shift = float(np.std(arr, ddof=1)) if len(arr) >= 2 else 0.0
            same_sign = bool(
                len(arr) >= 2 and (np.all(arr > 0.0) or np.all(arr < 0.0))
            )
            concordant = bool(
                len(p_rows) >= 3
                and len(arr) >= 2
                and same_sign
                and abs(mean_shift) >= 0.25
                and sd_shift <= 0.35 * max(abs(mean_shift), 1e-6)
            )
            entry = {
                "sample_count": len(arr),
                "replicate_mean_shifts_vs_reference": shifts,
                "condition_mean_shift": round(mean_shift, 6),
                "replicate_shift_sd": round(sd_shift, 6),
                "all_replicates_same_sign": same_sign,
                "concordant_basal_shift": concordant,
            }
            cond_map[cond] = entry
            if concordant:
                concordant_findings.append(
                    {
                        "panel_id": panel_id,
                        "condition": cond,
                        "expressed_gene_count": len(p_rows),
                        "condition_mean_shift": entry["condition_mean_shift"],
                        "replicate_shift_sd": entry["replicate_shift_sd"],
                    }
                )
        panel_reports[panel_id] = {
            "expressed_gene_count": len(p_rows),
            "status": "computed",
            "conditions": cond_map,
        }
    return panel_reports, concordant_findings


def evaluate_replicate_dispersion_leverage(
    *,
    samples: list[dict[str, Any]],
    genes: list[dict[str, Any]],
    matrix: dict[str, list[float]],
    data_level: str,
    reference_condition: str | None = None,
    min_global_mean: float = 5.0,
    heteroscedastic_variance_ratio_threshold: float = 1.5,
    extreme_deviation_log2_threshold: float = 4.0,
    top_outlier_genes_limit: int = 10,
    gene_panels: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run Leave-One-Sample-Out jackknife dispersion leverage and panel concordance diagnostics."""
    if heteroscedastic_variance_ratio_threshold <= 1.0 or not math.isfinite(heteroscedastic_variance_ratio_threshold):
        raise ValueError("heteroscedastic_variance_ratio_threshold must be > 1.0")
    if extreme_deviation_log2_threshold <= 0.0 or not math.isfinite(extreme_deviation_log2_threshold):
        raise ValueError("extreme_deviation_log2_threshold must be finite and > 0")
    if top_outlier_genes_limit < 1 or top_outlier_genes_limit > 50:
        raise ValueError("top_outlier_genes_limit must be between 1 and 50")

    ctx = _prepare_log2_expression_context(
        samples=samples,
        genes=genes,
        matrix=matrix,
        data_level=data_level,
        reference_condition=reference_condition,
        min_global_mean=min_global_mean,
    )
    by_condition = ctx["by_condition"]
    sorted_conditions = ctx["sorted_conditions"]
    ref_cond = ctx["ref_cond"]
    dispersion_scale = ctx["dispersion_scale"]
    n_genes = ctx["total_gene_count"]
    filtered_mat = ctx["filtered_mat"]
    expressed_gene_ids = ctx["expressed_gene_ids"]
    expressed_symbols = ctx["expressed_symbols"]
    sample_col_idx = ctx["sample_col_idx"]
    ref_sds = ctx["ref_sds"]
    ref_means = ctx["ref_means"]

    ref_med_sd = float(np.median(ref_sds))
    ref_q90_sd = float(np.quantile(ref_sds, 0.90))
    panels = gene_panels if gene_panels is not None else SIGNATURES

    condition_reports: dict[str, dict[str, Any]] = {}
    single_rep_drivers: list[dict[str, Any]] = []
    diffuse_heteroscedastic: list[str] = []

    for cond in sorted_conditions:
        group = by_condition[cond]
        distinct_bio = len({str(item["biological_replicate_id"]) for item in group})
        cols = [sample_col_idx[str(item["sample_id"])] for item in group]
        if len(cols) < 3:
            full_med_sd = (
                float(np.median(np.std(filtered_mat[:, cols], axis=1, ddof=1)))
                if len(cols) == 2
                else None
            )
            full_ratio = (
                (full_med_sd / ref_med_sd) ** 2
                if full_med_sd is not None and ref_med_sd > 1e-12
                else None
            )
            condition_reports[cond] = {
                "condition": cond,
                "is_reference": cond == ref_cond,
                "sample_count": len(group),
                "distinct_biological_replicates": distinct_bio,
                "leverage_status": "insufficient_replicates_for_loso",
                "dispersion_leverage_class": "insufficient_replicates_for_loso",
                "full_median_within_condition_sd": round(full_med_sd, 6) if full_med_sd is not None else None,
                "full_median_variance_ratio_vs_reference": round(full_ratio, 6) if full_ratio is not None else None,
                "leave_one_sample_out": {},
                "dominant_leverage_sample": None,
            }
            continue

        full_sds = np.std(filtered_mat[:, cols], axis=1, ddof=1)
        full_med_sd = float(np.median(full_sds))
        full_var_ratio = (full_med_sd / ref_med_sd) ** 2 if ref_med_sd > 1e-12 else None

        loo_reports: dict[str, dict[str, Any]] = {}
        best_driver: dict[str, Any] | None = None
        best_drop = -math.inf

        for item in group:
            sid = str(item["sample_id"])
            drop_col = sample_col_idx[sid]
            keep_cols = [c for c in cols if c != drop_col]
            loo_mat = filtered_mat[:, keep_cols]
            loo_mean = np.mean(loo_mat, axis=1)
            loo_sds = np.std(loo_mat, axis=1, ddof=1)
            loo_med_sd = float(np.median(loo_sds))
            loo_var_ratio = (loo_med_sd / ref_med_sd) ** 2 if ref_med_sd > 1e-12 else None
            var_drop_frac = 1.0 - (loo_med_sd / full_med_sd) ** 2 if full_med_sd > 1e-12 else 0.0
            dev = filtered_mat[:, drop_col] - loo_mean
            dev_rms = float(np.sqrt(np.mean(dev ** 2)))
            corr_other = _safe_pearson(filtered_mat[:, drop_col], loo_mean)

            extreme_idx = np.flatnonzero(np.abs(dev) >= extreme_deviation_log2_threshold)
            sorted_ext = sorted(extreme_idx.tolist(), key=lambda i: -abs(float(dev[i])))
            top_outliers = [
                {
                    "gene_id": expressed_gene_ids[idx],
                    "gene_symbol": expressed_symbols[idx],
                    "deviation_from_other_replicates_log2": round(float(dev[idx]), 6),
                    "sample_value": round(float(filtered_mat[idx, drop_col]), 6),
                    "other_replicates_mean": round(float(loo_mean[idx]), 6),
                }
                for idx in sorted_ext[:top_outlier_genes_limit]
            ]

            loo_entry = {
                "omitted_sample_id": sid,
                "omitted_biological_replicate_id": str(item["biological_replicate_id"]),
                "remaining_sample_count": len(keep_cols),
                "loo_median_within_condition_sd": round(loo_med_sd, 6),
                "loo_median_variance_ratio_vs_reference": round(loo_var_ratio, 6) if loo_var_ratio is not None else None,
                "variance_reduction_fraction": round(var_drop_frac, 6),
                "deviation_rms_vs_other_replicates": round(dev_rms, 6),
                "pearson_r_with_other_replicates_mean": corr_other,
                "extreme_deviation_gene_count": len(sorted_ext),
                "top_extreme_deviation_genes": top_outliers,
            }
            loo_reports[sid] = loo_entry
            if var_drop_frac > best_drop:
                best_drop = var_drop_frac
                best_driver = loo_entry

        assert best_driver is not None
        best_loo_ratio = best_driver["loo_median_variance_ratio_vs_reference"]
        is_elevated = (
            full_var_ratio is not None
            and full_var_ratio >= heteroscedastic_variance_ratio_threshold
        )
        if (
            is_elevated
            and best_loo_ratio is not None
            and best_loo_ratio < heteroscedastic_variance_ratio_threshold
            and best_driver["variance_reduction_fraction"] >= 0.35
        ):
            lev_class = "single_replicate_dispersion_driver"
            if cond != ref_cond:
                single_rep_drivers.append(
                    {
                        "condition": cond,
                        "omitted_sample_id": best_driver["omitted_sample_id"],
                        "full_variance_ratio_vs_reference": round(float(full_var_ratio), 6),
                        "loo_variance_ratio_vs_reference": best_loo_ratio,
                        "variance_reduction_fraction": best_driver["variance_reduction_fraction"],
                        "extreme_deviation_gene_count": best_driver["extreme_deviation_gene_count"],
                    }
                )
        elif is_elevated:
            lev_class = "multi_replicate_diffuse_heteroscedasticity"
            if cond != ref_cond:
                diffuse_heteroscedastic.append(cond)
        elif best_driver["variance_reduction_fraction"] >= 0.45 and best_driver["extreme_deviation_gene_count"] >= 1:
            lev_class = "single_replicate_outlier_within_nominal_variance"
        else:
            lev_class = "homogeneous_across_replicates"

        condition_reports[cond] = {
            "condition": cond,
            "is_reference": cond == ref_cond,
            "sample_count": len(group),
            "distinct_biological_replicates": distinct_bio,
            "leverage_status": "computed",
            "dispersion_leverage_class": lev_class,
            "full_median_within_condition_sd": round(full_med_sd, 6),
            "full_median_variance_ratio_vs_reference": round(full_var_ratio, 6) if full_var_ratio is not None else None,
            "leave_one_sample_out": loo_reports,
            "dominant_leverage_sample": best_driver,
        }

    panel_concordance, concordant_findings = _summarize_panel_replicate_concordance(
        filtered_mat=filtered_mat,
        ref_means=ref_means,
        expressed_symbols=expressed_symbols,
        by_condition=by_condition,
        sorted_conditions=sorted_conditions,
        ref_cond=ref_cond,
        sample_col_idx=sample_col_idx,
        gene_panels=panels,
    )

    return {
        "schema": "medusa.transcriptomics.replicate_leverage_audit.v1",
        "engine_version": ATTENUATION_ENGINE_VERSION,
        "reference_condition": ref_cond,
        "dispersion_scale": dispersion_scale,
        "expressed_gene_count": int(filtered_mat.shape[0]),
        "total_gene_count": n_genes,
        "thresholds": {
            "min_global_mean": min_global_mean,
            "heteroscedastic_variance_ratio_threshold": heteroscedastic_variance_ratio_threshold,
            "extreme_deviation_log2_threshold": extreme_deviation_log2_threshold,
            "top_outlier_genes_limit": top_outlier_genes_limit,
        },
        "reference_summary": {
            "sample_count": len(by_condition[ref_cond]),
            "median_within_condition_sd": round(ref_med_sd, 6),
            "p90_within_condition_sd": round(ref_q90_sd, 6),
        },
        "conditions": condition_reports,
        "panel_replicate_concordance": panel_concordance,
        "summary": {
            "single_replicate_dispersion_drivers": single_rep_drivers,
            "multi_replicate_diffuse_heteroscedastic_conditions": diffuse_heteroscedastic,
            "concordant_basal_panel_shifts": concordant_findings,
        },
        "limitations": [
            "Leave-One-Sample-Out jackknife dispersion leverage audits sample-level variance inflation and dropout outliers on imported expression matrices.",
            "Conforming replicate-resolved basal shifts are separated from single-sample variance drivers, but causality cannot be assigned without raw sequencing QC or batch metadata.",
        ],
        "calibration_gate": {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": "Replicate dispersion leverage auditing is a QC diagnostic on imported expression data and does not calibrate ODE parameters.",
        },
        "scientific_scope": {
            "statistics_computed_by_medusa": False,
            "parameter_calibration_performed": False,
            "mechanistic_validation_claimed": False,
            "clinical_use_authorized": False,
        },
    }



SAMPLE_COVARIANCE_VIF_BIFURCATION_SCHEMA = "medusa.transcriptomics.sample_covariance_vif_bifurcation.v1"


def _build_within_condition_residual_unit_matrix(*, expr_ctx: dict[str, Any]) -> dict[str, Any]:
    """Build pooled within-condition normalized residual vectors and replicate variances per gene."""
    by_condition: dict[str, list[dict[str, Any]]] = expr_ctx["by_condition"]
    filtered_mat: np.ndarray = expr_ctx["filtered_mat"]
    expressed_gene_ids: list[str] = expr_ctx["expressed_gene_ids"]
    sample_col_idx: dict[str, int] = expr_ctx["sample_col_idx"]

    replicated_conds = [cond for cond in expr_ctx["sorted_conditions"] if len(by_condition[cond]) >= 2]
    if not replicated_conds:
        raise ValueError("Expression matrix requires at least one condition with >= 2 replicates for residual covariance")

    residual_blocks: list[np.ndarray] = []
    cond_stats: dict[str, dict[str, Any]] = {}
    total_samples = 0
    for cond in replicated_conds:
        cols = [sample_col_idx[str(s["sample_id"])] for s in by_condition[cond]]
        n_c = len(cols)
        block = filtered_mat[:, cols]
        means = np.mean(block, axis=1, keepdims=True)
        residual_blocks.append(block - means)
        var_vec = np.var(block, axis=1, ddof=1)
        cond_stats[cond] = {"n": n_c, "var": var_vec}
        total_samples += n_c

    df_res = total_samples - len(replicated_conds)
    if df_res < 2:
        raise ValueError("Pooled within-condition residual degrees of freedom must be >= 2")

    res_mat = np.hstack(residual_blocks)
    norms = np.linalg.norm(res_mat, axis=1)
    valid_mask = np.isfinite(norms) & (norms > 1e-12)
    valid_indices = np.flatnonzero(valid_mask)
    if valid_indices.size < 6:
        raise ValueError("Fewer than 6 genes exhibit non-zero within-condition expression variance")

    u_unit = res_mat[valid_indices, :] / norms[valid_indices, None]
    gene_to_unit_row = {expressed_gene_ids[int(g_idx)]: int(u_row) for u_row, g_idx in enumerate(valid_indices)}
    gene_to_full_row = {gid: int(idx) for idx, gid in enumerate(expressed_gene_ids)}
    return {
        "replicated_conditions": replicated_conds,
        "replicated_condition_count": len(replicated_conds),
        "replicated_sample_count": total_samples,
        "within_condition_df": df_res,
        "expressed_gene_count": len(expressed_gene_ids),
        "valid_variance_gene_count": int(valid_indices.size),
        "zero_variance_genes_excluded": int(len(expressed_gene_ids) - int(valid_indices.size)),
        "u_unit": u_unit,
        "gene_to_unit_row": gene_to_unit_row,
        "gene_to_full_row": gene_to_full_row,
        "cond_stats": cond_stats,
    }


def _compute_panel_vif_and_camera(
    *,
    gene_ids: list[str],
    z_by_gene: dict[str, float],
    row_lookup: dict[str, dict[str, Any]],
    panel_map: dict[str, dict[str, Any]],
    res_ctx: dict[str, Any],
    fdr_threshold: float,
) -> list[dict[str, Any]]:
    """Compute exact O(m*N) inter-gene VIF and CAMERA competitive statistics for residual localization panels."""
    valid_gene_ids = [gid for gid in gene_ids if gid in z_by_gene]
    n = len(valid_gene_ids)
    if n < 6:
        return []
    z_vec = np.asarray([float(z_by_gene[gid]) for gid in valid_gene_ids], dtype=float)
    panel_indices, _ = _match_gene_panel_memberships(gene_ids=valid_gene_ids, row_lookup=row_lookup, panel_map=panel_map)
    if not panel_indices:
        return []

    u_unit: np.ndarray = res_ctx["u_unit"]
    gene_to_unit_row: dict[str, int] = res_ctx["gene_to_unit_row"]
    df_res = int(res_ctx["within_condition_df"])
    all_idx_set = set(range(n))

    rows: list[dict[str, Any]] = []
    p_naive: list[float] = []
    p_vif_self: list[float] = []
    p_camera: list[float] = []
    for pid, idxs in panel_indices.items():
        m = len(idxs)
        z_p = z_vec[idxs]
        mean_p = float(np.mean(z_p))
        naive_z = math.sqrt(m) * mean_p
        naive_p = float(math.erfc(abs(naive_z) / math.sqrt(2.0)))

        unit_rows = [gene_to_unit_row[valid_gene_ids[i]] for i in idxs if valid_gene_ids[i] in gene_to_unit_row]
        m_corr = len(unit_rows)
        if m_corr >= 2:
            u_sum = np.sum(u_unit[unit_rows, :], axis=0)
            vif_raw = float(np.dot(u_sum, u_sum)) / float(m_corr)
            mean_rho = (vif_raw - 1.0) / float(m_corr - 1)
            vif_eff = max(1.0, vif_raw)
        else:
            vif_raw = 1.0
            mean_rho = 0.0
            vif_eff = 1.0

        vif_self_z = naive_z / math.sqrt(vif_eff)
        vif_self_p = float(math.erfc(abs(vif_self_z) / math.sqrt(2.0)))

        comp_idxs = sorted(all_idx_set - set(idxs))
        if len(comp_idxs) >= 2:
            z_c = z_vec[comp_idxs]
            mean_c = float(np.mean(z_c))
            ss_p = float(np.sum((z_p - mean_p) ** 2))
            ss_c = float(np.sum((z_c - mean_c) ** 2))
            s_pooled = math.sqrt(max((ss_p + ss_c) / float(max(n - 2, 1)), 1e-12))
            se_cam = s_pooled * math.sqrt((vif_eff / float(m)) + (1.0 / float(len(comp_idxs))))
            camera_t = (mean_p - mean_c) / max(se_cam, 1e-12)
            camera_p = float(2.0 * student_t.sf(abs(camera_t), df=df_res))
        else:
            s_pooled = None
            camera_t = None
            camera_p = 1.0

        rows.append({
            "panel_id": pid,
            "panel_source": str((panel_map.get(pid) or {}).get("panel_source", "custom")),
            "matched_gene_count": m,
            "expression_matched_gene_count": m_corr,
            "mean_standardized_residual_z": round(mean_p, 4),
            "mean_intergene_correlation": round(mean_rho, 6),
            "variance_inflation_factor_raw": round(vif_raw, 4),
            "variance_inflation_factor_effective": round(vif_eff, 4),
            "naive_z_score": round(naive_z, 4),
            "naive_p_two_sided": round(naive_p, 10),
            "vif_self_contained_z_score": round(vif_self_z, 4),
            "vif_self_contained_p_two_sided": round(vif_self_p, 10),
            "pooled_within_partition_sd": (round(s_pooled, 4) if s_pooled is not None else None),
            "camera_t_stat": (round(camera_t, 4) if camera_t is not None else None),
            "camera_df": df_res,
            "camera_p_two_sided": round(camera_p, 10),
        })
        p_naive.append(naive_p)
        p_vif_self.append(vif_self_p)
        p_camera.append(camera_p)

    q_naive = _benjamini_hochberg(p_naive)
    q_vif_self = _benjamini_hochberg(p_vif_self)
    q_camera = _benjamini_hochberg(p_camera)
    for row, qn, qv, qc in zip(rows, q_naive, q_vif_self, q_camera):
        row["naive_padj_bh"] = round(qn, 10)
        row["vif_self_contained_padj_bh"] = round(qv, 10)
        row["camera_padj_bh"] = round(qc, 10)
        n_sig = qn <= fdr_threshold
        v_sig = qv <= fdr_threshold
        c_sig = (row["camera_t_stat"] is not None) and (qc <= fdr_threshold)
        row["naive_significant"] = n_sig
        row["vif_self_contained_significant"] = v_sig
        row["camera_significant"] = c_sig
        if c_sig and v_sig:
            cls = "survives_vif_and_camera"
        elif v_sig:
            cls = "survives_vif_self_only"
        elif n_sig:
            cls = "coexpression_inflated_naive_only"
        else:
            cls = "not_significant"
        row["coexpression_inflation_classification"] = cls

    rows.sort(
        key=lambda item: (
            item["camera_padj_bh"],
            -abs(float(item["camera_t_stat"] or 0.0)),
            -abs(float(item["vif_self_contained_z_score"])),
            item["panel_id"],
        )
    )
    return rows


def _resolve_baseline_control_pair(conds: list[str], preferred_ref: str | None) -> tuple[str, str] | None:
    if preferred_ref and preferred_ref in conds:
        base_prefix = preferred_ref.split("__")[0].strip().upper()
        siblings = [c for c in conds if c.split("__")[0].strip().upper() == base_prefix and "DOX" not in c.upper()]
        if len(siblings) == 2:
            untreated = [c for c in siblings if "UNTREAT" in c.upper() or "CTRL" in c.upper() or "BASAL" in c.upper()]
            treated = [c for c in siblings if c not in untreated]
            if untreated and treated:
                return untreated[0], treated[0]
            return sorted(siblings)[0], sorted(siblings)[1]
    ctrl_cands = [c for c in conds if c.upper().startswith("CONTROL__") and "DOX" not in c.upper()]
    if len(ctrl_cands) == 2:
        untreated = [c for c in ctrl_cands if "UNTREAT" in c.upper()]
        treated = [c for c in ctrl_cands if c not in untreated]
        if untreated and treated:
            return untreated[0], treated[0]
    return None


def _compare_sample_welch_vs_deseq_proxy_r(
    *,
    x_arm: str,
    y_arm: str,
    gene_ids: list[str],
    x_rows: dict[str, dict[str, Any]],
    y_rows: dict[str, dict[str, Any]],
    ctrl_rows: dict[str, dict[str, Any]],
    res_ctx: dict[str, Any],
    preferred_ref: str | None,
) -> dict[str, Any]:
    """Compare DESeq2 diagonal-SE shared-control correlation proxy against empirical sample-matrix Welch correlation."""
    conds: list[str] = res_ctx["replicated_conditions"]
    cond_stats: dict[str, dict[str, Any]] = res_ctx["cond_stats"]
    gene_to_full_row: dict[str, int] = res_ctx["gene_to_full_row"]
    base_pair = _resolve_baseline_control_pair(conds, preferred_ref)
    if base_pair is None:
        return {"status": "skipped_baseline_condition_pair_unmatched"}
    base_u, base_t = base_pair
    x_conds = _match_arm_conditions(x_arm, conds, base_u)
    y_conds = _match_arm_conditions(y_arm, conds, base_u)
    if len(x_conds) != 2 or len(y_conds) != 2:
        return {
            "status": "skipped_arm_condition_pair_unmatched",
            "x_matched_conditions": x_conds,
            "y_matched_conditions": y_conds,
        }

    matched_gids = [gid for gid in gene_ids if gid in gene_to_full_row]
    if len(matched_gids) < 6:
        return {"status": "insufficient_matched_genes", "matched_gene_count": len(matched_gids)}

    sx_arr, ok_x = _extract_valid_lfcse(x_rows, matched_gids)
    sy_arr, ok_y = _extract_valid_lfcse(y_rows, matched_gids)
    sc_arr, ok_c = _extract_valid_lfcse(ctrl_rows, matched_gids)
    if not (ok_x and ok_y and ok_c and sx_arr is not None and sy_arr is not None and sc_arr is not None):
        return {"status": "missing_lfcse"}

    row_idxs = np.asarray([gene_to_full_row[gid] for gid in matched_gids], dtype=int)
    v_base = (
        cond_stats[base_u]["var"][row_idxs] / float(cond_stats[base_u]["n"])
        + cond_stats[base_t]["var"][row_idxs] / float(cond_stats[base_t]["n"])
    )
    v_x_arm = sum(cond_stats[c]["var"][row_idxs] / float(cond_stats[c]["n"]) for c in x_conds)
    v_y_arm = sum(cond_stats[c]["var"][row_idxs] / float(cond_stats[c]["n"]) for c in y_conds)
    v_x_int = np.maximum(v_base + v_x_arm, 1e-12)
    v_y_int = np.maximum(v_base + v_y_arm, 1e-12)

    r_welch = np.clip(v_base / np.sqrt(v_x_int * v_y_int), 0.0, 0.95)
    r_proxy = np.clip((sc_arr ** 2) / np.maximum(sx_arr * sy_arr, 1e-18), 0.0, 0.95)

    n_base_inv = (1.0 / float(cond_stats[base_u]["n"])) + (1.0 / float(cond_stats[base_t]["n"]))
    n_x_inv = n_base_inv + sum(1.0 / float(cond_stats[c]["n"]) for c in x_conds)
    n_y_inv = n_base_inv + sum(1.0 / float(cond_stats[c]["n"]) for c in y_conds)
    r_homoscedastic_design = float(n_base_inv / math.sqrt(n_x_inv * n_y_inv))

    x_val = np.asarray([float(x_rows[gid]["log2FoldChange"]) for gid in matched_gids], dtype=float)
    y_val = np.asarray([float(y_rows[gid]["log2FoldChange"]) for gid in matched_gids], dtype=float)
    fe_proxy = _york_affine_fit(x_val, y_val, sx_arr, sy_arr, _validate_york_correlation(x_val, r_proxy))
    fe_welch = _york_affine_fit(x_val, y_val, sx_arr, sy_arr, _validate_york_correlation(x_val, r_welch))
    sp = _safe_spearman(r_proxy.tolist(), r_welch.tolist())
    return {
        "status": "computed",
        "matched_gene_count": len(matched_gids),
        "baseline_conditions": [base_u, base_t],
        "x_conditions": x_conds,
        "y_conditions": y_conds,
        "deseq_proxy_r_median": round(float(np.median(r_proxy)), 6),
        "sample_welch_r_median": round(float(np.median(r_welch)), 6),
        "homoscedastic_balanced_design_r": round(r_homoscedastic_design, 6),
        "median_abs_r_difference": round(float(np.median(np.abs(r_welch - r_proxy))), 6),
        "spearman_proxy_vs_welch_r": sp.get("rho"),
        "proxy_york_affine_slope": round(float(fe_proxy["slope"]), 6),
        "welch_york_affine_slope": round(float(fe_welch["slope"]), 6),
        "proxy_york_i2_percent": round(float(fe_proxy["i2_percent"]), 2),
        "welch_york_i2_percent": round(float(fe_welch["i2_percent"]), 2),
    }


def evaluate_sample_covariance_vif_bifurcation(
    *,
    samples: list[dict[str, Any]],
    genes: list[dict[str, Any]],
    matrix: dict[str, list[float]],
    data_level: str,
    differential_report: dict[str, Any],
    baseline_contrast_id: str,
    arms: list[dict[str, Any]],
    fdr_threshold: float = 0.05,
    absolute_log2_fold_change_threshold: float = 0.0,
    z_outlier_threshold: float = 3.0,
    top_drivers_limit: int = 15,
    min_global_mean: float = 0.0,
    reference_condition: str | None = None,
    gene_panels: dict[str, dict[str, Any]] | None = None,
    reference_differential_report: dict[str, Any] | None = None,
    reference_label: str | None = None,
) -> dict[str, Any]:
    """Adjust RI14 DL-York residual localization for within-condition inter-gene correlation (CAMERA VIF) and audit SE correlation proxies."""
    if not (0.0 < fdr_threshold < 1.0):
        raise ValueError("fdr_threshold must lie within (0, 1)")
    if min_global_mean < 0.0 or not math.isfinite(min_global_mean):
        raise ValueError("min_global_mean must be finite and >= 0")

    expr_ctx = _prepare_log2_expression_context(
        samples=samples,
        genes=genes,
        matrix=matrix,
        data_level=data_level,
        reference_condition=reference_condition,
        min_global_mean=min_global_mean,
    )
    res_ctx = _build_within_condition_residual_unit_matrix(expr_ctx=expr_ctx)

    panel_map = gene_panels or {pid: {**spec, "panel_source": "builtin_candidate_signature"} for pid, spec in SIGNATURES.items()}
    rows_by_contrast = _normalize_contrast_gene_maps(differential_report.get("rows_by_contrast") or {})
    if baseline_contrast_id not in rows_by_contrast:
        raise ValueError(f"Unknown baseline_contrast_id: {baseline_contrast_id}")
    if len(arms) < 2:
        raise ValueError("At least two perturbation arms are required")

    arm_ids = [str(arm["arm_id"]) for arm in arms]
    int_tables = {str(arm["arm_id"]): rows_by_contrast[str(arm["interaction_contrast_id"])] for arm in arms if str(arm["interaction_contrast_id"]) in rows_by_contrast}
    if len(int_tables) != len(arms):
        missing = [str(arm["interaction_contrast_id"]) for arm in arms if str(arm["interaction_contrast_id"]) not in rows_by_contrast]
        raise ValueError(f"Unknown interaction_contrast_id(s): {missing}")

    req_contrasts = [str(arm["interaction_contrast_id"]) for arm in arms]
    pert_tables: dict[str, dict[str, dict[str, Any]]] = {}
    for arm in arms:
        pcid = arm.get("perturbed_stress_contrast_id") or arm.get("perturbed_contrast_id")
        if pcid:
            if str(pcid) not in rows_by_contrast:
                raise ValueError(f"Unknown perturbed_stress_contrast_id '{pcid}' for arm '{arm['arm_id']}'")
            pert_tables[str(arm["arm_id"])] = rows_by_contrast[str(pcid)]
            req_contrasts.append(str(pcid))

    partitions, common_ids = _partition_baseline_genes_for_arms(
        rows_by_contrast=rows_by_contrast,
        baseline_contrast_id=baseline_contrast_id,
        required_contrasts=req_contrasts,
        fdr_threshold=fdr_threshold,
        lfc_threshold=absolute_log2_fold_change_threshold,
    )
    if len(partitions["baseline_all_significant"]) < 6:
        raise ValueError("Fewer than 6 baseline-significant genes share valid log2FC and lfcSE across declared contrasts")

    base_rows = rows_by_contrast[baseline_contrast_id]
    partition_reports: dict[str, dict[str, Any]] = {}
    surviving_camera_events: list[dict[str, Any]] = []
    inflated_naive_only_events: list[dict[str, Any]] = []
    welch_vs_proxy_summary: dict[str, dict[str, Any]] = {}
    max_vif_observed = 1.0

    for part_id, gene_ids in partitions.items():
        if len(gene_ids) < 6:
            continue
        corr_pairs: dict[str, dict[str, Any]] = {}
        for x_arm in arm_ids:
            for y_arm in arm_ids:
                if x_arm == y_arm:
                    continue
                pair_key = f"{y_arm}__on__{x_arm}"
                raw_pair = _analyze_correlated_residual_pair(
                    x_label=x_arm,
                    y_label=y_arm,
                    gene_ids=gene_ids,
                    x_rows=int_tables[x_arm],
                    y_rows=int_tables[y_arm],
                    ctrl_rows=base_rows,
                    correlated_errors=True,
                    z_threshold=z_outlier_threshold,
                    top_drivers_limit=top_drivers_limit,
                    panel_map=panel_map,
                )
                z_map = raw_pair.pop("_internal_z_by_gene", {})
                vif_panels = _compute_panel_vif_and_camera(
                    gene_ids=gene_ids,
                    z_by_gene=z_map,
                    row_lookup=int_tables[x_arm],
                    panel_map=panel_map,
                    res_ctx=res_ctx,
                    fdr_threshold=fdr_threshold,
                )
                for p_row in vif_panels:
                    max_vif_observed = max(max_vif_observed, float(p_row["variance_inflation_factor_effective"]))
                    ev = {
                        "partition_id": part_id,
                        "pair_id": pair_key,
                        "panel_id": p_row["panel_id"],
                        "matched_gene_count": p_row["matched_gene_count"],
                        "mean_intergene_correlation": p_row["mean_intergene_correlation"],
                        "variance_inflation_factor_effective": p_row["variance_inflation_factor_effective"],
                        "naive_padj_bh": p_row["naive_padj_bh"],
                        "vif_self_contained_padj_bh": p_row["vif_self_contained_padj_bh"],
                        "camera_padj_bh": p_row["camera_padj_bh"],
                        "camera_t_stat": p_row["camera_t_stat"],
                    }
                    if p_row["coexpression_inflation_classification"] == "survives_vif_and_camera":
                        surviving_camera_events.append(ev)
                    elif p_row["coexpression_inflation_classification"] == "coexpression_inflated_naive_only":
                        inflated_naive_only_events.append(ev)

                welch_cmp = _compare_sample_welch_vs_deseq_proxy_r(
                    x_arm=x_arm,
                    y_arm=y_arm,
                    gene_ids=gene_ids,
                    x_rows=int_tables[x_arm],
                    y_rows=int_tables[y_arm],
                    ctrl_rows=base_rows,
                    res_ctx=res_ctx,
                    preferred_ref=reference_condition,
                )
                if part_id == "baseline_all_significant" and welch_cmp.get("status") == "computed":
                    welch_vs_proxy_summary[pair_key] = welch_cmp

                corr_pairs[pair_key] = {
                    "x_arm": x_arm,
                    "y_arm": y_arm,
                    "gene_count": len(gene_ids),
                    "status": raw_pair.get("status"),
                    "residual_regime": raw_pair.get("residual_regime"),
                    "affine_i2_percent": (raw_pair.get("fixed_effects_york") or {}).get("affine_i2_percent"),
                    "excess_sigma_iso": (raw_pair.get("random_effects_dl_york") or {}).get("excess_sigma_iso"),
                    "welch_vs_deseq_proxy_correlation": welch_cmp,
                    "vif_camera_panel_localization": vif_panels,
                }
        partition_reports[part_id] = {
            "partition_id": part_id,
            "gene_count": len(gene_ids),
            "correlated_interaction_pairs": corr_pairs,
        }

    ref_comparison: dict[str, Any] = {"status": "not_requested"}
    if reference_differential_report is not None:
        ref_rows = _normalize_contrast_gene_maps(reference_differential_report.get("rows_by_contrast") or {})
        part_id = "baseline_all_significant"
        if baseline_contrast_id in ref_rows and all(c in ref_rows for c in req_contrasts) and part_id in partition_reports:
            ref_parts, _ = _partition_baseline_genes_for_arms(
                rows_by_contrast=ref_rows,
                baseline_contrast_id=baseline_contrast_id,
                required_contrasts=req_contrasts,
                fdr_threshold=fdr_threshold,
                lfc_threshold=absolute_log2_fold_change_threshold,
            )
            ref_base = ref_rows[baseline_contrast_id]
            pair_comp: dict[str, Any] = {}
            if len(ref_parts.get(part_id, [])) >= 6:
                for x_arm in arm_ids:
                    for y_arm in arm_ids:
                        if x_arm == y_arm:
                            continue
                        pair_key = f"{y_arm}__on__{x_arm}"
                        x_cid = str(next(a["interaction_contrast_id"] for a in arms if a["arm_id"] == x_arm))
                        y_cid = str(next(a["interaction_contrast_id"] for a in arms if a["arm_id"] == y_arm))
                        r_res = _analyze_correlated_residual_pair(
                            x_label=x_arm,
                            y_label=y_arm,
                            gene_ids=ref_parts[part_id],
                            x_rows=ref_rows[x_cid],
                            y_rows=ref_rows[y_cid],
                            ctrl_rows=ref_base,
                            correlated_errors=True,
                            z_threshold=z_outlier_threshold,
                            top_drivers_limit=top_drivers_limit,
                            panel_map=panel_map,
                        )
                        rz = r_res.pop("_internal_z_by_gene", {})
                        r_panels = _compute_panel_vif_and_camera(
                            gene_ids=ref_parts[part_id],
                            z_by_gene=rz,
                            row_lookup=ref_rows[x_cid],
                            panel_map=panel_map,
                            res_ctx=res_ctx,
                            fdr_threshold=fdr_threshold,
                        )
                        pri_panels = partition_reports[part_id]["correlated_interaction_pairs"][pair_key]["vif_camera_panel_localization"]
                        pri_cam = {p["panel_id"] for p in pri_panels if p["camera_significant"]}
                        ref_cam = {p["panel_id"] for p in r_panels if p["camera_significant"]}
                        pri_naive = {p["panel_id"] for p in pri_panels if p["naive_significant"]}
                        ref_naive = {p["panel_id"] for p in r_panels if p["naive_significant"]}
                        pair_comp[pair_key] = {
                            "primary_naive_significant_panels": sorted(pri_naive),
                            "reference_naive_significant_panels": sorted(ref_naive),
                            "primary_camera_significant_panels": sorted(pri_cam),
                            "reference_camera_significant_panels": sorted(ref_cam),
                            "camera_panel_jaccard": round(len(pri_cam & ref_cam) / max(len(pri_cam | ref_cam), 1), 4)
                            if (pri_cam or ref_cam) else 1.0,
                        }
                ref_comparison = {
                    "status": "computed",
                    "reference_label": reference_label or "secondary_reference",
                    "correlated_interaction_pairs": pair_comp,
                }
            else:
                ref_comparison = {"status": "insufficient_reference_genes"}
        else:
            ref_comparison = {"status": "missing_matching_contrasts_in_reference"}

    return {
        "schema": SAMPLE_COVARIANCE_VIF_BIFURCATION_SCHEMA,
        "engine_version": ATTENUATION_ENGINE_VERSION,
        "baseline_contrast_id": baseline_contrast_id,
        "arm_order": arm_ids,
        "shared_universe_gene_count": len(common_ids),
        "sample_covariance_context": {
            "dispersion_scale": expr_ctx["dispersion_scale"],
            "replicated_condition_count": res_ctx["replicated_condition_count"],
            "replicated_sample_count": res_ctx["replicated_sample_count"],
            "within_condition_df": res_ctx["within_condition_df"],
            "expressed_gene_count": res_ctx["expressed_gene_count"],
            "valid_variance_gene_count": res_ctx["valid_variance_gene_count"],
            "zero_variance_genes_excluded": res_ctx["zero_variance_genes_excluded"],
        },
        "thresholds": {
            "fdr_threshold": fdr_threshold,
            "absolute_log2_fold_change_threshold": absolute_log2_fold_change_threshold,
            "z_outlier_threshold": z_outlier_threshold,
            "min_global_mean": min_global_mean,
        },
        "partitions": partition_reports,
        "reference_comparison": ref_comparison,
        "summary": {
            "max_observed_vif_across_panels": round(max_vif_observed, 4),
            "camera_vif_surviving_event_count": len(surviving_camera_events),
            "coexpression_inflated_naive_only_event_count": len(inflated_naive_only_events),
            "surviving_camera_vif_events": surviving_camera_events,
            "coexpression_inflated_naive_only_events": inflated_naive_only_events,
            "welch_vs_deseq_proxy_baseline_all_significant": welch_vs_proxy_summary,
        },
        "limitations": [
            "Within-condition inter-gene residual correlation and VIF use sample-level normalized expression matrices across replicated conditions and assume approximate exchangeability across biological replicates.",
            "CAMERA competitive t-tests adjust panel variance for inter-gene correlation and overdispersed background residuals relative to an exploratory gene universe and do not perform mechanistic model calibration.",
            "Empirical Welch shared-control variance ratios reflect unshrunk sample replicate dispersion rather than DESeq2 moderated dispersion shrinking.",
        ],
        "calibration_gate": {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": "Sample-covariance VIF/CAMERA localization and Welch SE diagnostics are descriptive/auditing analyses without MQC/mtUPR parameter fitting.",
        },
        "scientific_scope": {
            "statistics_computed_by_medusa": False,
            "parameter_calibration_performed": False,
            "mechanistic_validation_claimed": False,
            "clinical_use_authorized": False,
        },
    }


def _compute_affine_vs_origin_eiv_pair(
    *,
    x_arm: str,
    y_arm: str,
    gene_ids: list[str],
    x_rows: dict[str, dict[str, Any]],
    y_rows: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Compare through-origin and affine York EIV models on an orthogonally stratified gene set."""
    n = len(gene_ids)
    if n < 4:
        return {
            "x_arm": x_arm,
            "y_arm": y_arm,
            "gene_count": n,
            "eiv_status": "insufficient_genes",
            "lfcse_available": False,
            "origin_slope": None,
            "origin_slope_se": None,
            "origin_cochran_q": None,
            "origin_i2_percent": None,
            "affine_intercept": None,
            "affine_intercept_se": None,
            "intercept_z": None,
            "affine_slope": None,
            "affine_slope_se": None,
            "affine_cochran_q": None,
            "affine_q_per_df": None,
            "affine_i2_percent": None,
            "delta_chi2_intercept": None,
            "delta_i2_percent": None,
            "pearson_r": None,
            "spearman_rho": None,
            "model_classification": "insufficient_genes",
        }

    x = np.asarray([float(x_rows[gid]["log2FoldChange"]) for gid in gene_ids], dtype=float)
    y = np.asarray([float(y_rows[gid]["log2FoldChange"]) for gid in gene_ids], dtype=float)
    raw_sx = [x_rows[gid].get("lfcSE") for gid in gene_ids]
    raw_sy = [y_rows[gid].get("lfcSE") for gid in gene_ids]
    has_lfcse = all(val is not None and math.isfinite(float(val)) and float(val) > 0.0 for val in (*raw_sx, *raw_sy))
    pearson = _safe_pearson(x, y)
    spearman = _safe_spearman(x.tolist(), y.tolist()).get("rho")

    if float(np.sum((x - float(np.mean(x))) ** 2)) <= 1e-12:
        return {
            "x_arm": x_arm,
            "y_arm": y_arm,
            "gene_count": n,
            "eiv_status": "degenerate_zero_predictor_variance",
            "lfcse_available": has_lfcse,
            "origin_slope": None,
            "origin_slope_se": None,
            "origin_cochran_q": None,
            "origin_i2_percent": None,
            "affine_intercept": None,
            "affine_intercept_se": None,
            "intercept_z": None,
            "affine_slope": None,
            "affine_slope_se": None,
            "affine_cochran_q": None,
            "affine_q_per_df": None,
            "affine_i2_percent": None,
            "delta_chi2_intercept": None,
            "delta_i2_percent": None,
            "pearson_r": pearson,
            "spearman_rho": round(float(spearman), 6) if spearman is not None else None,
            "model_classification": "degenerate_zero_predictor_variance",
        }

    if has_lfcse:
        sx = np.asarray([float(v) for v in raw_sx], dtype=float)
        sy = np.asarray([float(v) for v in raw_sy], dtype=float)
        origin_fit = _york_origin_fit(x, y, sx, sy)
        affine_fit = _york_affine_fit(x, y, sx, sy)
        b0 = origin_fit["slope"]
        se_b0 = origin_fit["slope_se"]
        q0 = origin_fit["cochran_q"]
        i2_0 = origin_fit["i2_percent"]
        a1 = affine_fit["intercept"]
        se_a1 = affine_fit["intercept_se"]
        z_a = affine_fit["intercept_z"]
        b1 = affine_fit["slope"]
        se_b1 = affine_fit["slope_se"]
        q1 = affine_fit["cochran_q"]
        q1_df = affine_fit["q_per_df"]
        i2_1 = affine_fit["i2_percent"]
        delta_chi2 = max(0.0, q0 - q1)
        delta_i2 = i2_0 - i2_1
        z_unity0 = (b0 - 1.0) / se_b0 if se_b0 > 1e-12 else 0.0
        eiv_status = "eiv_york_weighted"
        if delta_chi2 >= 10.83 and abs(z_a) >= 3.0 and i2_1 < 25.0:
            mclass = "affine_offset_dominant"
        elif delta_chi2 >= 10.83 and abs(z_a) >= 3.0:
            mclass = "affine_with_residual_heterogeneity"
        elif b1 < 0.85 and abs(z_a) < 3.0 and i2_0 < 25.0:
            mclass = "through_origin_homogeneous_partial"
        elif 0.85 <= b0 <= 1.15 and abs(z_unity0) < 2.0 and abs(z_a) < 3.0 and i2_0 < 25.0:
            mclass = "through_origin_unit_collinear"
        else:
            mclass = "residual_heterogeneous_non_affine"
    else:
        b0 = float(np.sum(x * y) / max(float(np.sum(x ** 2)), 1e-12))
        sigma0 = math.sqrt(max(float(np.sum((y - b0 * x) ** 2)) / max(n - 1, 1), 1e-12))
        se_b0 = sigma0 / math.sqrt(max(float(np.sum(x ** 2)), 1e-12))
        xc = x - float(np.mean(x))
        yc = y - float(np.mean(y))
        b1 = float(np.sum(xc * yc) / float(np.sum(xc ** 2)))
        a1 = float(np.mean(y)) - b1 * float(np.mean(x))
        rss1 = float(np.sum((y - a1 - b1 * x) ** 2))
        sigma1_2 = max(rss1 / max(n - 2, 1), 1e-12)
        se_b1 = math.sqrt(sigma1_2 / float(np.sum(xc ** 2)))
        se_a1 = math.sqrt(sigma1_2 * ((1.0 / n) + (float(np.mean(x)) ** 2) / float(np.sum(xc ** 2))))
        z_a = a1 / se_a1 if se_a1 > 1e-12 else 0.0
        q0 = q1 = q1_df = i2_0 = i2_1 = delta_chi2 = delta_i2 = None
        z_unity0 = (b0 - 1.0) / se_b0 if se_b0 > 1e-12 else 0.0
        eiv_status = "ols_fallback_no_lfcse"
        if abs(z_a) >= 3.0:
            mclass = "affine_offset_dominant"
        elif b1 < 0.85 and abs(z_a) < 3.0:
            mclass = "through_origin_homogeneous_partial"
        elif 0.85 <= b0 <= 1.15 and abs(z_unity0) < 2.0 and abs(z_a) < 3.0:
            mclass = "through_origin_unit_collinear"
        else:
            mclass = "residual_heterogeneous_non_affine"

    return {
        "x_arm": x_arm,
        "y_arm": y_arm,
        "gene_count": n,
        "eiv_status": eiv_status,
        "lfcse_available": has_lfcse,
        "origin_slope": round(b0, 6),
        "origin_slope_se": round(se_b0, 6),
        "origin_cochran_q": round(q0, 4) if q0 is not None else None,
        "origin_i2_percent": round(i2_0, 2) if i2_0 is not None else None,
        "affine_intercept": round(a1, 6),
        "affine_intercept_se": round(se_a1, 6),
        "intercept_z": round(z_a, 4),
        "affine_slope": round(b1, 6),
        "affine_slope_se": round(se_b1, 6),
        "affine_cochran_q": round(q1, 4) if q1 is not None else None,
        "affine_q_per_df": round(q1_df, 4) if q1_df is not None else None,
        "affine_i2_percent": round(i2_1, 2) if i2_1 is not None else None,
        "delta_chi2_intercept": round(delta_chi2, 4) if delta_chi2 is not None else None,
        "delta_i2_percent": round(delta_i2, 2) if delta_i2 is not None else None,
        "pearson_r": pearson,
        "spearman_rho": round(float(spearman), 6) if spearman is not None else None,
        "model_classification": mclass,
    }


def evaluate_selection_free_affine_scaling(
    *,
    differential_report: dict[str, Any],
    baseline_contrast_id: str,
    arms: list[dict[str, Any]],
    basal_perturbation_contrast_id: str | None = None,
    fdr_threshold: float = 0.05,
    lfc_threshold: float = 0.0,
    gene_panels: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Audit through-origin vs affine York EIV models on orthogonally conditioned gene strata."""
    if len(arms) < 2 or len(arms) > 6:
        raise ValueError("Selection-free affine scaling requires between 2 and 6 perturbation arms")
    rows_by_contrast = differential_report.get("rows_by_contrast", {})
    if baseline_contrast_id not in rows_by_contrast:
        raise ValueError(f"Unknown baseline_contrast_id: {baseline_contrast_id}")
    if basal_perturbation_contrast_id is not None and basal_perturbation_contrast_id not in rows_by_contrast:
        raise ValueError(f"Unknown basal_perturbation_contrast_id: {basal_perturbation_contrast_id}")

    base_by_gene = {row["gene_id"]: row for row in rows_by_contrast[baseline_contrast_id]}
    arm_ids: list[str] = []
    inter_tables: dict[str, dict[str, dict[str, Any]]] = {}
    common_ids = set(base_by_gene)
    for item in arms:
        aid = str(item["arm_id"])
        i_cid = str(item["interaction_contrast_id"])
        if aid in inter_tables:
            raise ValueError(f"Duplicate arm_id: {aid}")
        if i_cid not in rows_by_contrast:
            raise ValueError(f"Unknown interaction contrast_id for arm '{aid}': {i_cid}")
        arm_ids.append(aid)
        inter_tables[aid] = {row["gene_id"]: row for row in rows_by_contrast[i_cid]}
        common_ids &= set(inter_tables[aid])

    basal_by_gene: dict[str, dict[str, Any]] | None = None
    if basal_perturbation_contrast_id is not None:
        basal_by_gene = {row["gene_id"]: row for row in rows_by_contrast[basal_perturbation_contrast_id]}
        common_ids &= set(basal_by_gene)

    if not common_ids:
        raise ValueError("No overlapping gene_ids across baseline, basal, and arm interaction contrasts")

    base_sig = sorted(gid for gid in common_ids if _row_significant(base_by_gene[gid], fdr_threshold, lfc_threshold))
    strata: dict[str, list[str]] = {
        "baseline_all_significant": base_sig,
        "baseline_stress_induced_up": [
            gid for gid in base_sig if float(base_by_gene[gid]["log2FoldChange"]) > 0.0
        ],
        "baseline_stress_repressed_down": [
            gid for gid in base_sig if float(base_by_gene[gid]["log2FoldChange"]) < 0.0
        ],
    }
    if len(base_sig) >= 8:
        ordered_mag = sorted(base_sig, key=lambda gid: abs(float(base_by_gene[gid]["log2FoldChange"])))
        quartile_names = (
            "baseline_abs_lfc_q1_smallest",
            "baseline_abs_lfc_q2",
            "baseline_abs_lfc_q3",
            "baseline_abs_lfc_q4_largest",
        )
        chunk_edges = np.linspace(0, len(ordered_mag), 5, dtype=int)
        for q_idx, q_name in enumerate(quartile_names):
            strata[q_name] = sorted(ordered_mag[int(chunk_edges[q_idx]) : int(chunk_edges[q_idx + 1])])

    if basal_by_gene is not None:
        basal_sig_set = {
            gid for gid in common_ids if _row_significant(basal_by_gene[gid], fdr_threshold, lfc_threshold)
        }
        base_sig_set = set(base_sig)
        strata["baseline_sig_excluding_basal_sig"] = sorted(base_sig_set - basal_sig_set)
        strata["baseline_and_basal_shared_sig"] = sorted(base_sig_set & basal_sig_set)

    panels = gene_panels if gene_panels is not None else SIGNATURES
    by_sym: dict[str, list[str]] = {}
    for gid in common_ids:
        sym = (base_by_gene[gid].get("gene_symbol") or "").strip().upper() or gid
        by_sym.setdefault(sym, []).append(gid)
    for panel_id, spec in sorted(panels.items()):
        strata[f"panel:{panel_id}"] = sorted(
            {
                gid
                for sym in spec.get("genes", ())
                for gid in by_sym.get(str(sym).strip().upper(), ())
            }
        )

    partition_reports: dict[str, dict[str, Any]] = {}
    affine_findings: list[dict[str, Any]] = []
    origin_homogeneous_findings: list[dict[str, Any]] = []
    unit_collinear_findings: list[dict[str, Any]] = []
    residual_heterogeneous_findings: list[dict[str, Any]] = []

    for part_id, gene_ids in strata.items():
        pair_results: dict[str, dict[str, Any]] = {}
        for x_arm in arm_ids:
            for y_arm in arm_ids:
                if x_arm == y_arm:
                    continue
                key = f"{y_arm}__on__{x_arm}"
                res = _compute_affine_vs_origin_eiv_pair(
                    x_arm=x_arm,
                    y_arm=y_arm,
                    gene_ids=gene_ids,
                    x_rows=inter_tables[x_arm],
                    y_rows=inter_tables[y_arm],
                )
                pair_results[key] = res
                summary_item = {
                    "partition_id": part_id,
                    "pair_key": key,
                    "x_arm": x_arm,
                    "y_arm": y_arm,
                    "gene_count": res["gene_count"],
                    "origin_slope": res["origin_slope"],
                    "origin_i2_percent": res["origin_i2_percent"],
                    "affine_intercept": res["affine_intercept"],
                    "affine_slope": res["affine_slope"],
                    "affine_i2_percent": res["affine_i2_percent"],
                    "delta_chi2_intercept": res["delta_chi2_intercept"],
                    "intercept_z": res["intercept_z"],
                }
                mclass = res["model_classification"]
                if mclass in {"affine_offset_dominant", "affine_with_residual_heterogeneity"}:
                    affine_findings.append(summary_item)
                elif mclass == "through_origin_homogeneous_partial":
                    origin_homogeneous_findings.append(summary_item)
                elif mclass == "through_origin_unit_collinear":
                    unit_collinear_findings.append(summary_item)
                elif mclass == "residual_heterogeneous_non_affine":
                    residual_heterogeneous_findings.append(summary_item)

        partition_reports[part_id] = {
            "partition_id": part_id,
            "gene_count": len(gene_ids),
            "pairwise_affine_vs_origin": pair_results,
        }

    return {
        "schema": "medusa.transcriptomics.selection_free_affine_scaling_audit.v1",
        "engine_version": ATTENUATION_ENGINE_VERSION,
        "conditioning_design": "orthogonal_baseline_and_panel_stratification",
        "baseline_contrast_id": baseline_contrast_id,
        "basal_perturbation_contrast_id": basal_perturbation_contrast_id,
        "arm_order": arm_ids,
        "shared_universe_gene_count": len(common_ids),
        "thresholds": {
            "fdr_threshold": fdr_threshold,
            "absolute_log2_fold_change_threshold": lfc_threshold,
        },
        "partitions": partition_reports,
        "summary": {
            "affine_offset_findings": affine_findings,
            "through_origin_homogeneous_findings": origin_homogeneous_findings,
            "unit_collinear_findings": unit_collinear_findings,
            "residual_heterogeneous_findings": residual_heterogeneous_findings,
        },
        "limitations": [
            "Partitions depend solely on orthogonal predictors (baseline stress significance/polarity/magnitude, optional basal knockdown contrast, or prior GMT panels), avoiding collider/selection bias in arm-vs-arm EIV fits.",
            "A significant affine intercept separates global basal/baseline shift differences between perturbations from proportional interaction attenuation, but does not establish whether the offset arises from biological constitutive tone or batch normalization.",
        ],
        "calibration_gate": {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": "Selection-free affine EIV scaling audits imported summary statistics and does not calibrate ODE parameters.",
        },
        "scientific_scope": {
            "statistics_computed_by_medusa": False,
            "parameter_calibration_performed": False,
            "mechanistic_validation_claimed": False,
            "clinical_use_authorized": False,
        },
    }



SAMPLE_COVARIANCE_VIF_BIFURCATION_SCHEMA = "medusa.transcriptomics.sample_covariance_vif_bifurcation.v1"


def _build_within_condition_residual_unit_matrix(*, expr_ctx: dict[str, Any]) -> dict[str, Any]:
    """Build pooled within-condition normalized residual vectors and replicate variances per gene."""
    by_condition: dict[str, list[dict[str, Any]]] = expr_ctx["by_condition"]
    filtered_mat: np.ndarray = expr_ctx["filtered_mat"]
    expressed_gene_ids: list[str] = expr_ctx["expressed_gene_ids"]
    sample_col_idx: dict[str, int] = expr_ctx["sample_col_idx"]

    replicated_conds = [cond for cond in expr_ctx["sorted_conditions"] if len(by_condition[cond]) >= 2]
    if not replicated_conds:
        raise ValueError("Expression matrix requires at least one condition with >= 2 replicates for residual covariance")

    residual_blocks: list[np.ndarray] = []
    cond_stats: dict[str, dict[str, Any]] = {}
    total_samples = 0
    for cond in replicated_conds:
        cols = [sample_col_idx[str(s["sample_id"])] for s in by_condition[cond]]
        n_c = len(cols)
        block = filtered_mat[:, cols]
        means = np.mean(block, axis=1, keepdims=True)
        residual_blocks.append(block - means)
        var_vec = np.var(block, axis=1, ddof=1)
        cond_stats[cond] = {"n": n_c, "var": var_vec}
        total_samples += n_c

    df_res = total_samples - len(replicated_conds)
    if df_res < 2:
        raise ValueError("Pooled within-condition residual degrees of freedom must be >= 2")

    res_mat = np.hstack(residual_blocks)
    norms = np.linalg.norm(res_mat, axis=1)
    valid_mask = np.isfinite(norms) & (norms > 1e-12)
    valid_indices = np.flatnonzero(valid_mask)
    if valid_indices.size < 6:
        raise ValueError("Fewer than 6 genes exhibit non-zero within-condition expression variance")

    u_unit = res_mat[valid_indices, :] / norms[valid_indices, None]
    gene_to_unit_row = {expressed_gene_ids[int(g_idx)]: int(u_row) for u_row, g_idx in enumerate(valid_indices)}
    gene_to_full_row = {gid: int(idx) for idx, gid in enumerate(expressed_gene_ids)}
    return {
        "replicated_conditions": replicated_conds,
        "replicated_condition_count": len(replicated_conds),
        "replicated_sample_count": total_samples,
        "within_condition_df": df_res,
        "expressed_gene_count": len(expressed_gene_ids),
        "valid_variance_gene_count": int(valid_indices.size),
        "zero_variance_genes_excluded": int(len(expressed_gene_ids) - int(valid_indices.size)),
        "u_unit": u_unit,
        "gene_to_unit_row": gene_to_unit_row,
        "gene_to_full_row": gene_to_full_row,
        "cond_stats": cond_stats,
    }


def _compute_panel_vif_and_camera(
    *,
    gene_ids: list[str],
    z_by_gene: dict[str, float],
    row_lookup: dict[str, dict[str, Any]],
    panel_map: dict[str, dict[str, Any]],
    res_ctx: dict[str, Any],
    fdr_threshold: float,
) -> list[dict[str, Any]]:
    """Compute exact O(m*N) inter-gene VIF and CAMERA competitive statistics for residual localization panels."""
    valid_gene_ids = [gid for gid in gene_ids if gid in z_by_gene]
    n = len(valid_gene_ids)
    if n < 6:
        return []
    z_vec = np.asarray([float(z_by_gene[gid]) for gid in valid_gene_ids], dtype=float)
    panel_indices, _ = _match_gene_panel_memberships(gene_ids=valid_gene_ids, row_lookup=row_lookup, panel_map=panel_map)
    if not panel_indices:
        return []

    u_unit: np.ndarray = res_ctx["u_unit"]
    gene_to_unit_row: dict[str, int] = res_ctx["gene_to_unit_row"]
    df_res = int(res_ctx["within_condition_df"])
    all_idx_set = set(range(n))

    rows: list[dict[str, Any]] = []
    p_naive: list[float] = []
    p_vif_self: list[float] = []
    p_camera: list[float] = []
    for pid, idxs in panel_indices.items():
        m = len(idxs)
        z_p = z_vec[idxs]
        mean_p = float(np.mean(z_p))
        naive_z = math.sqrt(m) * mean_p
        naive_p = float(math.erfc(abs(naive_z) / math.sqrt(2.0)))

        unit_rows = [gene_to_unit_row[valid_gene_ids[i]] for i in idxs if valid_gene_ids[i] in gene_to_unit_row]
        m_corr = len(unit_rows)
        if m_corr >= 2:
            u_sum = np.sum(u_unit[unit_rows, :], axis=0)
            vif_raw = float(np.dot(u_sum, u_sum)) / float(m_corr)
            mean_rho = (vif_raw - 1.0) / float(m_corr - 1)
            vif_eff = max(1.0, vif_raw)
        else:
            vif_raw = 1.0
            mean_rho = 0.0
            vif_eff = 1.0

        vif_self_z = naive_z / math.sqrt(vif_eff)
        vif_self_p = float(math.erfc(abs(vif_self_z) / math.sqrt(2.0)))

        comp_idxs = sorted(all_idx_set - set(idxs))
        if len(comp_idxs) >= 2:
            z_c = z_vec[comp_idxs]
            mean_c = float(np.mean(z_c))
            ss_p = float(np.sum((z_p - mean_p) ** 2))
            ss_c = float(np.sum((z_c - mean_c) ** 2))
            s_pooled = math.sqrt(max((ss_p + ss_c) / float(max(n - 2, 1)), 1e-12))
            se_cam = s_pooled * math.sqrt((vif_eff / float(m)) + (1.0 / float(len(comp_idxs))))
            camera_t = (mean_p - mean_c) / max(se_cam, 1e-12)
            camera_p = float(2.0 * student_t.sf(abs(camera_t), df=df_res))
        else:
            s_pooled = None
            camera_t = None
            camera_p = 1.0

        rows.append({
            "panel_id": pid,
            "panel_source": str((panel_map.get(pid) or {}).get("panel_source", "custom")),
            "matched_gene_count": m,
            "expression_matched_gene_count": m_corr,
            "mean_standardized_residual_z": round(mean_p, 4),
            "mean_intergene_correlation": round(mean_rho, 6),
            "variance_inflation_factor_raw": round(vif_raw, 4),
            "variance_inflation_factor_effective": round(vif_eff, 4),
            "naive_z_score": round(naive_z, 4),
            "naive_p_two_sided": round(naive_p, 10),
            "vif_self_contained_z_score": round(vif_self_z, 4),
            "vif_self_contained_p_two_sided": round(vif_self_p, 10),
            "pooled_within_partition_sd": (round(s_pooled, 4) if s_pooled is not None else None),
            "camera_t_stat": (round(camera_t, 4) if camera_t is not None else None),
            "camera_df": df_res,
            "camera_p_two_sided": round(camera_p, 10),
        })
        p_naive.append(naive_p)
        p_vif_self.append(vif_self_p)
        p_camera.append(camera_p)

    q_naive = _benjamini_hochberg(p_naive)
    q_vif_self = _benjamini_hochberg(p_vif_self)
    q_camera = _benjamini_hochberg(p_camera)
    for row, qn, qv, qc in zip(rows, q_naive, q_vif_self, q_camera):
        row["naive_padj_bh"] = round(qn, 10)
        row["vif_self_contained_padj_bh"] = round(qv, 10)
        row["camera_padj_bh"] = round(qc, 10)
        n_sig = qn <= fdr_threshold
        v_sig = qv <= fdr_threshold
        c_sig = (row["camera_t_stat"] is not None) and (qc <= fdr_threshold)
        row["naive_significant"] = n_sig
        row["vif_self_contained_significant"] = v_sig
        row["camera_significant"] = c_sig
        if c_sig and v_sig:
            cls = "survives_vif_and_camera"
        elif v_sig:
            cls = "survives_vif_self_only"
        elif n_sig:
            cls = "coexpression_inflated_naive_only"
        else:
            cls = "not_significant"
        row["coexpression_inflation_classification"] = cls

    rows.sort(
        key=lambda item: (
            item["camera_padj_bh"],
            -abs(float(item["camera_t_stat"] or 0.0)),
            -abs(float(item["vif_self_contained_z_score"])),
            item["panel_id"],
        )
    )
    return rows


def _resolve_baseline_control_pair(conds: list[str], preferred_ref: str | None) -> tuple[str, str] | None:
    if preferred_ref and preferred_ref in conds:
        base_prefix = preferred_ref.split("__")[0].strip().upper()
        siblings = [c for c in conds if c.split("__")[0].strip().upper() == base_prefix and "DOX" not in c.upper()]
        if len(siblings) == 2:
            untreated = [c for c in siblings if "UNTREAT" in c.upper() or "CTRL" in c.upper() or "BASAL" in c.upper()]
            treated = [c for c in siblings if c not in untreated]
            if untreated and treated:
                return untreated[0], treated[0]
            return sorted(siblings)[0], sorted(siblings)[1]
    ctrl_cands = [c for c in conds if c.upper().startswith("CONTROL__") and "DOX" not in c.upper()]
    if len(ctrl_cands) == 2:
        untreated = [c for c in ctrl_cands if "UNTREAT" in c.upper()]
        treated = [c for c in ctrl_cands if c not in untreated]
        if untreated and treated:
            return untreated[0], treated[0]
    return None


def _compare_sample_welch_vs_deseq_proxy_r(
    *,
    x_arm: str,
    y_arm: str,
    gene_ids: list[str],
    x_rows: dict[str, dict[str, Any]],
    y_rows: dict[str, dict[str, Any]],
    ctrl_rows: dict[str, dict[str, Any]],
    res_ctx: dict[str, Any],
    preferred_ref: str | None,
) -> dict[str, Any]:
    """Compare DESeq2 diagonal-SE shared-control correlation proxy against empirical sample-matrix Welch correlation."""
    conds: list[str] = res_ctx["replicated_conditions"]
    cond_stats: dict[str, dict[str, Any]] = res_ctx["cond_stats"]
    gene_to_full_row: dict[str, int] = res_ctx["gene_to_full_row"]
    base_pair = _resolve_baseline_control_pair(conds, preferred_ref)
    if base_pair is None:
        return {"status": "skipped_baseline_condition_pair_unmatched"}
    base_u, base_t = base_pair
    x_conds = _match_arm_conditions(x_arm, conds, base_u)
    y_conds = _match_arm_conditions(y_arm, conds, base_u)
    if len(x_conds) != 2 or len(y_conds) != 2:
        return {
            "status": "skipped_arm_condition_pair_unmatched",
            "x_matched_conditions": x_conds,
            "y_matched_conditions": y_conds,
        }

    matched_gids = [gid for gid in gene_ids if gid in gene_to_full_row]
    if len(matched_gids) < 6:
        return {"status": "insufficient_matched_genes", "matched_gene_count": len(matched_gids)}

    sx_arr, ok_x = _extract_valid_lfcse(x_rows, matched_gids)
    sy_arr, ok_y = _extract_valid_lfcse(y_rows, matched_gids)
    sc_arr, ok_c = _extract_valid_lfcse(ctrl_rows, matched_gids)
    if not (ok_x and ok_y and ok_c and sx_arr is not None and sy_arr is not None and sc_arr is not None):
        return {"status": "missing_lfcse"}

    row_idxs = np.asarray([gene_to_full_row[gid] for gid in matched_gids], dtype=int)
    v_base = (
        cond_stats[base_u]["var"][row_idxs] / float(cond_stats[base_u]["n"])
        + cond_stats[base_t]["var"][row_idxs] / float(cond_stats[base_t]["n"])
    )
    v_x_arm = sum(cond_stats[c]["var"][row_idxs] / float(cond_stats[c]["n"]) for c in x_conds)
    v_y_arm = sum(cond_stats[c]["var"][row_idxs] / float(cond_stats[c]["n"]) for c in y_conds)
    v_x_int = np.maximum(v_base + v_x_arm, 1e-12)
    v_y_int = np.maximum(v_base + v_y_arm, 1e-12)

    r_welch = np.clip(v_base / np.sqrt(v_x_int * v_y_int), 0.0, 0.95)
    r_proxy = np.clip((sc_arr ** 2) / np.maximum(sx_arr * sy_arr, 1e-18), 0.0, 0.95)

    n_base_inv = (1.0 / float(cond_stats[base_u]["n"])) + (1.0 / float(cond_stats[base_t]["n"]))
    n_x_inv = n_base_inv + sum(1.0 / float(cond_stats[c]["n"]) for c in x_conds)
    n_y_inv = n_base_inv + sum(1.0 / float(cond_stats[c]["n"]) for c in y_conds)
    r_homoscedastic_design = float(n_base_inv / math.sqrt(n_x_inv * n_y_inv))

    x_val = np.asarray([float(x_rows[gid]["log2FoldChange"]) for gid in matched_gids], dtype=float)
    y_val = np.asarray([float(y_rows[gid]["log2FoldChange"]) for gid in matched_gids], dtype=float)
    fe_proxy = _york_affine_fit(x_val, y_val, sx_arr, sy_arr, _validate_york_correlation(x_val, r_proxy))
    fe_welch = _york_affine_fit(x_val, y_val, sx_arr, sy_arr, _validate_york_correlation(x_val, r_welch))
    sp = _safe_spearman(r_proxy.tolist(), r_welch.tolist())
    return {
        "status": "computed",
        "matched_gene_count": len(matched_gids),
        "baseline_conditions": [base_u, base_t],
        "x_conditions": x_conds,
        "y_conditions": y_conds,
        "deseq_proxy_r_median": round(float(np.median(r_proxy)), 6),
        "sample_welch_r_median": round(float(np.median(r_welch)), 6),
        "homoscedastic_balanced_design_r": round(r_homoscedastic_design, 6),
        "median_abs_r_difference": round(float(np.median(np.abs(r_welch - r_proxy))), 6),
        "spearman_proxy_vs_welch_r": sp.get("rho"),
        "proxy_york_affine_slope": round(float(fe_proxy["slope"]), 6),
        "welch_york_affine_slope": round(float(fe_welch["slope"]), 6),
        "proxy_york_i2_percent": round(float(fe_proxy["i2_percent"]), 2),
        "welch_york_i2_percent": round(float(fe_welch["i2_percent"]), 2),
    }


def evaluate_sample_covariance_vif_bifurcation(
    *,
    samples: list[dict[str, Any]],
    genes: list[dict[str, Any]],
    matrix: dict[str, list[float]],
    data_level: str,
    differential_report: dict[str, Any],
    baseline_contrast_id: str,
    arms: list[dict[str, Any]],
    fdr_threshold: float = 0.05,
    absolute_log2_fold_change_threshold: float = 0.0,
    z_outlier_threshold: float = 3.0,
    top_drivers_limit: int = 15,
    min_global_mean: float = 0.0,
    reference_condition: str | None = None,
    gene_panels: dict[str, dict[str, Any]] | None = None,
    reference_differential_report: dict[str, Any] | None = None,
    reference_label: str | None = None,
) -> dict[str, Any]:
    """Adjust RI14 DL-York residual localization for within-condition inter-gene correlation (CAMERA VIF) and audit SE correlation proxies."""
    if not (0.0 < fdr_threshold < 1.0):
        raise ValueError("fdr_threshold must lie within (0, 1)")
    if min_global_mean < 0.0 or not math.isfinite(min_global_mean):
        raise ValueError("min_global_mean must be finite and >= 0")

    expr_ctx = _prepare_log2_expression_context(
        samples=samples,
        genes=genes,
        matrix=matrix,
        data_level=data_level,
        reference_condition=reference_condition,
        min_global_mean=min_global_mean,
    )
    res_ctx = _build_within_condition_residual_unit_matrix(expr_ctx=expr_ctx)

    panel_map = gene_panels or {pid: {**spec, "panel_source": "builtin_candidate_signature"} for pid, spec in SIGNATURES.items()}
    rows_by_contrast = _normalize_contrast_gene_maps(differential_report.get("rows_by_contrast") or {})
    if baseline_contrast_id not in rows_by_contrast:
        raise ValueError(f"Unknown baseline_contrast_id: {baseline_contrast_id}")
    if len(arms) < 2:
        raise ValueError("At least two perturbation arms are required")

    arm_ids = [str(arm["arm_id"]) for arm in arms]
    int_tables = {str(arm["arm_id"]): rows_by_contrast[str(arm["interaction_contrast_id"])] for arm in arms if str(arm["interaction_contrast_id"]) in rows_by_contrast}
    if len(int_tables) != len(arms):
        missing = [str(arm["interaction_contrast_id"]) for arm in arms if str(arm["interaction_contrast_id"]) not in rows_by_contrast]
        raise ValueError(f"Unknown interaction_contrast_id(s): {missing}")

    req_contrasts = [str(arm["interaction_contrast_id"]) for arm in arms]
    pert_tables: dict[str, dict[str, dict[str, Any]]] = {}
    for arm in arms:
        pcid = arm.get("perturbed_stress_contrast_id") or arm.get("perturbed_contrast_id")
        if pcid:
            if str(pcid) not in rows_by_contrast:
                raise ValueError(f"Unknown perturbed_stress_contrast_id '{pcid}' for arm '{arm['arm_id']}'")
            pert_tables[str(arm["arm_id"])] = rows_by_contrast[str(pcid)]
            req_contrasts.append(str(pcid))

    partitions, common_ids = _partition_baseline_genes_for_arms(
        rows_by_contrast=rows_by_contrast,
        baseline_contrast_id=baseline_contrast_id,
        required_contrasts=req_contrasts,
        fdr_threshold=fdr_threshold,
        lfc_threshold=absolute_log2_fold_change_threshold,
    )
    if len(partitions["baseline_all_significant"]) < 6:
        raise ValueError("Fewer than 6 baseline-significant genes share valid log2FC and lfcSE across declared contrasts")

    base_rows = rows_by_contrast[baseline_contrast_id]
    partition_reports: dict[str, dict[str, Any]] = {}
    surviving_camera_events: list[dict[str, Any]] = []
    inflated_naive_only_events: list[dict[str, Any]] = []
    welch_vs_proxy_summary: dict[str, dict[str, Any]] = {}
    max_vif_observed = 1.0

    for part_id, gene_ids in partitions.items():
        if len(gene_ids) < 6:
            continue
        corr_pairs: dict[str, dict[str, Any]] = {}
        for x_arm in arm_ids:
            for y_arm in arm_ids:
                if x_arm == y_arm:
                    continue
                pair_key = f"{y_arm}__on__{x_arm}"
                raw_pair = _analyze_correlated_residual_pair(
                    x_label=x_arm,
                    y_label=y_arm,
                    gene_ids=gene_ids,
                    x_rows=int_tables[x_arm],
                    y_rows=int_tables[y_arm],
                    ctrl_rows=base_rows,
                    correlated_errors=True,
                    z_threshold=z_outlier_threshold,
                    top_drivers_limit=top_drivers_limit,
                    panel_map=panel_map,
                )
                z_map = raw_pair.pop("_internal_z_by_gene", {})
                vif_panels = _compute_panel_vif_and_camera(
                    gene_ids=gene_ids,
                    z_by_gene=z_map,
                    row_lookup=int_tables[x_arm],
                    panel_map=panel_map,
                    res_ctx=res_ctx,
                    fdr_threshold=fdr_threshold,
                )
                for p_row in vif_panels:
                    max_vif_observed = max(max_vif_observed, float(p_row["variance_inflation_factor_effective"]))
                    ev = {
                        "partition_id": part_id,
                        "pair_id": pair_key,
                        "panel_id": p_row["panel_id"],
                        "matched_gene_count": p_row["matched_gene_count"],
                        "mean_intergene_correlation": p_row["mean_intergene_correlation"],
                        "variance_inflation_factor_effective": p_row["variance_inflation_factor_effective"],
                        "naive_padj_bh": p_row["naive_padj_bh"],
                        "vif_self_contained_padj_bh": p_row["vif_self_contained_padj_bh"],
                        "camera_padj_bh": p_row["camera_padj_bh"],
                        "camera_t_stat": p_row["camera_t_stat"],
                    }
                    if p_row["coexpression_inflation_classification"] == "survives_vif_and_camera":
                        surviving_camera_events.append(ev)
                    elif p_row["coexpression_inflation_classification"] == "coexpression_inflated_naive_only":
                        inflated_naive_only_events.append(ev)

                welch_cmp = _compare_sample_welch_vs_deseq_proxy_r(
                    x_arm=x_arm,
                    y_arm=y_arm,
                    gene_ids=gene_ids,
                    x_rows=int_tables[x_arm],
                    y_rows=int_tables[y_arm],
                    ctrl_rows=base_rows,
                    res_ctx=res_ctx,
                    preferred_ref=reference_condition,
                )
                if part_id == "baseline_all_significant" and welch_cmp.get("status") == "computed":
                    welch_vs_proxy_summary[pair_key] = welch_cmp

                corr_pairs[pair_key] = {
                    "x_arm": x_arm,
                    "y_arm": y_arm,
                    "gene_count": len(gene_ids),
                    "status": raw_pair.get("status"),
                    "residual_regime": raw_pair.get("residual_regime"),
                    "affine_i2_percent": (raw_pair.get("fixed_effects_york") or {}).get("affine_i2_percent"),
                    "excess_sigma_iso": (raw_pair.get("random_effects_dl_york") or {}).get("excess_sigma_iso"),
                    "welch_vs_deseq_proxy_correlation": welch_cmp,
                    "vif_camera_panel_localization": vif_panels,
                }
        partition_reports[part_id] = {
            "partition_id": part_id,
            "gene_count": len(gene_ids),
            "correlated_interaction_pairs": corr_pairs,
        }

    ref_comparison: dict[str, Any] = {"status": "not_requested"}
    if reference_differential_report is not None:
        ref_rows = _normalize_contrast_gene_maps(reference_differential_report.get("rows_by_contrast") or {})
        part_id = "baseline_all_significant"
        if baseline_contrast_id in ref_rows and all(c in ref_rows for c in req_contrasts) and part_id in partition_reports:
            ref_parts, _ = _partition_baseline_genes_for_arms(
                rows_by_contrast=ref_rows,
                baseline_contrast_id=baseline_contrast_id,
                required_contrasts=req_contrasts,
                fdr_threshold=fdr_threshold,
                lfc_threshold=absolute_log2_fold_change_threshold,
            )
            ref_base = ref_rows[baseline_contrast_id]
            pair_comp: dict[str, Any] = {}
            if len(ref_parts.get(part_id, [])) >= 6:
                for x_arm in arm_ids:
                    for y_arm in arm_ids:
                        if x_arm == y_arm:
                            continue
                        pair_key = f"{y_arm}__on__{x_arm}"
                        x_cid = str(next(a["interaction_contrast_id"] for a in arms if a["arm_id"] == x_arm))
                        y_cid = str(next(a["interaction_contrast_id"] for a in arms if a["arm_id"] == y_arm))
                        r_res = _analyze_correlated_residual_pair(
                            x_label=x_arm,
                            y_label=y_arm,
                            gene_ids=ref_parts[part_id],
                            x_rows=ref_rows[x_cid],
                            y_rows=ref_rows[y_cid],
                            ctrl_rows=ref_base,
                            correlated_errors=True,
                            z_threshold=z_outlier_threshold,
                            top_drivers_limit=top_drivers_limit,
                            panel_map=panel_map,
                        )
                        rz = r_res.pop("_internal_z_by_gene", {})
                        r_panels = _compute_panel_vif_and_camera(
                            gene_ids=ref_parts[part_id],
                            z_by_gene=rz,
                            row_lookup=ref_rows[x_cid],
                            panel_map=panel_map,
                            res_ctx=res_ctx,
                            fdr_threshold=fdr_threshold,
                        )
                        pri_panels = partition_reports[part_id]["correlated_interaction_pairs"][pair_key]["vif_camera_panel_localization"]
                        pri_cam = {p["panel_id"] for p in pri_panels if p["camera_significant"]}
                        ref_cam = {p["panel_id"] for p in r_panels if p["camera_significant"]}
                        pri_naive = {p["panel_id"] for p in pri_panels if p["naive_significant"]}
                        ref_naive = {p["panel_id"] for p in r_panels if p["naive_significant"]}
                        pair_comp[pair_key] = {
                            "primary_naive_significant_panels": sorted(pri_naive),
                            "reference_naive_significant_panels": sorted(ref_naive),
                            "primary_camera_significant_panels": sorted(pri_cam),
                            "reference_camera_significant_panels": sorted(ref_cam),
                            "camera_panel_jaccard": round(len(pri_cam & ref_cam) / max(len(pri_cam | ref_cam), 1), 4)
                            if (pri_cam or ref_cam) else 1.0,
                        }
                ref_comparison = {
                    "status": "computed",
                    "reference_label": reference_label or "secondary_reference",
                    "correlated_interaction_pairs": pair_comp,
                }
            else:
                ref_comparison = {"status": "insufficient_reference_genes"}
        else:
            ref_comparison = {"status": "missing_matching_contrasts_in_reference"}

    return {
        "schema": SAMPLE_COVARIANCE_VIF_BIFURCATION_SCHEMA,
        "engine_version": ATTENUATION_ENGINE_VERSION,
        "baseline_contrast_id": baseline_contrast_id,
        "arm_order": arm_ids,
        "shared_universe_gene_count": len(common_ids),
        "sample_covariance_context": {
            "dispersion_scale": expr_ctx["dispersion_scale"],
            "replicated_condition_count": res_ctx["replicated_condition_count"],
            "replicated_sample_count": res_ctx["replicated_sample_count"],
            "within_condition_df": res_ctx["within_condition_df"],
            "expressed_gene_count": res_ctx["expressed_gene_count"],
            "valid_variance_gene_count": res_ctx["valid_variance_gene_count"],
            "zero_variance_genes_excluded": res_ctx["zero_variance_genes_excluded"],
        },
        "thresholds": {
            "fdr_threshold": fdr_threshold,
            "absolute_log2_fold_change_threshold": absolute_log2_fold_change_threshold,
            "z_outlier_threshold": z_outlier_threshold,
            "min_global_mean": min_global_mean,
        },
        "partitions": partition_reports,
        "reference_comparison": ref_comparison,
        "summary": {
            "max_observed_vif_across_panels": round(max_vif_observed, 4),
            "camera_vif_surviving_event_count": len(surviving_camera_events),
            "coexpression_inflated_naive_only_event_count": len(inflated_naive_only_events),
            "surviving_camera_vif_events": surviving_camera_events,
            "coexpression_inflated_naive_only_events": inflated_naive_only_events,
            "welch_vs_deseq_proxy_baseline_all_significant": welch_vs_proxy_summary,
        },
        "limitations": [
            "Within-condition inter-gene residual correlation and VIF use sample-level normalized expression matrices across replicated conditions and assume approximate exchangeability across biological replicates.",
            "CAMERA competitive t-tests adjust panel variance for inter-gene correlation and overdispersed background residuals relative to an exploratory gene universe and do not perform mechanistic model calibration.",
            "Empirical Welch shared-control variance ratios reflect unshrunk sample replicate dispersion rather than DESeq2 moderated dispersion shrinking.",
        ],
        "calibration_gate": {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": "Sample-covariance VIF/CAMERA localization and Welch SE diagnostics are descriptive/auditing analyses without MQC/mtUPR parameter fitting.",
        },
        "scientific_scope": {
            "statistics_computed_by_medusa": False,
            "parameter_calibration_performed": False,
            "mechanistic_validation_claimed": False,
            "clinical_use_authorized": False,
        },
    }


def _extract_valid_lfcse(rows: dict[str, dict[str, Any]], gene_ids: list[str]) -> tuple[np.ndarray | None, bool]:
    raw = [rows[gid].get("lfcSE") for gid in gene_ids]
    ok = all(val is not None and math.isfinite(float(val)) and float(val) > 0.0 for val in raw)
    if not ok:
        return None, False
    return np.asarray([float(val) for val in raw], dtype=float), True


def _match_arm_conditions(arm_id: str, sorted_conditions: list[str], ref_cond: str) -> list[str]:
    prefix = arm_id.strip().upper()
    ref_base = ref_cond.split("__")[0].strip().upper()
    if prefix == ref_base:
        return [c for c in sorted_conditions if c.split("__")[0].strip().upper() == ref_base]
    matched = [
        c
        for c in sorted_conditions
        if c.strip().upper() == prefix
        or c.strip().upper().startswith(f"{prefix}__")
        or c.strip().upper().startswith(f"{prefix}_")
    ]
    return matched


def _summarize_r_vector(r_vec: np.ndarray) -> dict[str, float]:
    return {
        "median_r": round(float(np.median(r_vec)), 6),
        "mean_r": round(float(np.mean(r_vec)), 6),
        "p10_r": round(float(np.quantile(r_vec, 0.10)), 6),
        "p90_r": round(float(np.quantile(r_vec, 0.90)), 6),
    }


def _compute_correlated_york_pair(
    *,
    x_arm: str,
    y_arm: str,
    gene_ids: list[str],
    x_rows: dict[str, dict[str, Any]],
    y_rows: dict[str, dict[str, Any]],
    base_rows: dict[str, dict[str, Any]],
    het_mult_x: float = 1.0,
    het_mult_y: float = 1.0,
    het_mult_ctrl: float = 1.0,
) -> dict[str, Any]:
    """Compare uncorrelated, shared-control correlated, and heteroscedastic York EIV models."""
    n = len(gene_ids)
    if n < 4:
        return {
            "x_arm": x_arm,
            "y_arm": y_arm,
            "gene_count": n,
            "status": "insufficient_genes",
            "lfcse_available": False,
        }
    x = np.asarray([float(x_rows[gid]["log2FoldChange"]) for gid in gene_ids], dtype=float)
    y = np.asarray([float(y_rows[gid]["log2FoldChange"]) for gid in gene_ids], dtype=float)
    sx, ok_x = _extract_valid_lfcse(x_rows, gene_ids)
    sy, ok_y = _extract_valid_lfcse(y_rows, gene_ids)
    sb, ok_b = _extract_valid_lfcse(base_rows, gene_ids)
    has_lfcse = ok_x and ok_y and ok_b
    if not has_lfcse or sx is None or sy is None or sb is None:
        return {
            "x_arm": x_arm,
            "y_arm": y_arm,
            "gene_count": n,
            "status": "lfcse_unavailable",
            "lfcse_available": False,
            "pearson_r": _safe_pearson(x, y),
            "spearman_rho": _safe_spearman(x.tolist(), y.tolist()).get("rho"),
        }
    if float(np.sum((x - float(np.mean(x))) ** 2)) <= 1e-12:
        return {
            "x_arm": x_arm,
            "y_arm": y_arm,
            "gene_count": n,
            "status": "degenerate_zero_predictor_variance",
            "lfcse_available": True,
        }

    var_ctrl = sb ** 2
    r_ctrl = np.clip(var_ctrl / np.maximum(sx * sy, 1e-12), 0.0, 0.95)
    sx_het = sx * het_mult_x
    sy_het = sy * het_mult_y
    r_het = np.clip((var_ctrl * (het_mult_ctrl ** 2)) / np.maximum(sx_het * sy_het, 1e-12), 0.0, 0.95)

    uncorr_o = _york_origin_fit(x, y, sx, sy)
    uncorr_a = _york_affine_fit(x, y, sx, sy)
    corr_o = _york_origin_fit(x, y, sx, sy, r=r_ctrl)
    corr_a = _york_affine_fit(x, y, sx, sy, r=r_ctrl)
    het_o = _york_origin_fit(x, y, sx_het, sy_het, r=r_het)
    het_a = _york_affine_fit(x, y, sx_het, sy_het, r=r_het)

    def _pack(fit_o: dict[str, float], fit_a: dict[str, float]) -> dict[str, Any]:
        dchi2 = max(0.0, float(fit_o["cochran_q"]) - float(fit_a["cochran_q"]))
        return {
            "origin_slope": round(fit_o["slope"], 6),
            "origin_slope_se": round(fit_o["slope_se"], 6),
            "origin_cochran_q": round(fit_o["cochran_q"], 4),
            "origin_i2_percent": round(fit_o["i2_percent"], 2),
            "affine_intercept": round(fit_a["intercept"], 6),
            "affine_intercept_se": round(fit_a["intercept_se"], 6),
            "intercept_z": round(fit_a["intercept_z"], 4),
            "affine_slope": round(fit_a["slope"], 6),
            "affine_slope_se": round(fit_a["slope_se"], 6),
            "affine_cochran_q": round(fit_a["cochran_q"], 4),
            "affine_q_per_df": round(fit_a["q_per_df"], 4),
            "affine_i2_percent": round(fit_a["i2_percent"], 2),
            "delta_chi2_intercept": round(dchi2, 4),
        }

    p_uncorr = _pack(uncorr_o, uncorr_a)
    p_corr = _pack(corr_o, corr_a)
    p_het = _pack(het_o, het_a)

    i2_unmask = bool(p_uncorr["affine_i2_percent"] < 15.0 and p_corr["affine_i2_percent"] >= 20.0)
    if i2_unmask and p_corr["delta_chi2_intercept"] >= 10.83 and abs(p_corr["intercept_z"]) >= 3.0:
        rclass = "correlated_i2_unmasked_with_affine_offset"
    elif i2_unmask:
        rclass = "correlated_i2_unmasked_proportional"
    elif p_corr["delta_chi2_intercept"] >= 10.83 and abs(p_corr["intercept_z"]) >= 3.0:
        rclass = "correlated_affine_offset_dominant"
    elif p_corr["affine_slope"] < 0.85 and abs(p_corr["intercept_z"]) < 3.0 and p_corr["affine_i2_percent"] < 25.0:
        rclass = "correlated_homogeneous_partial"
    elif 0.85 <= p_corr["origin_slope"] <= 1.15 and p_corr["affine_i2_percent"] < 25.0:
        rclass = "correlated_unit_collinear"
    else:
        rclass = "correlated_heterogeneous_mixed"

    return {
        "x_arm": x_arm,
        "y_arm": y_arm,
        "gene_count": n,
        "status": "computed",
        "lfcse_available": True,
        "pearson_r": _safe_pearson(x, y),
        "spearman_rho": _safe_spearman(x.tolist(), y.tolist()).get("rho"),
        "shared_control_error_correlation": _summarize_r_vector(r_ctrl),
        "heteroscedastic_se_multipliers": {
            "x_arm": round(het_mult_x, 6),
            "y_arm": round(het_mult_y, 6),
            "baseline_ctrl": round(het_mult_ctrl, 6),
        },
        "uncorrelated_eiv": p_uncorr,
        "correlated_shared_control_eiv": p_corr,
        "correlated_heteroscedastic_eiv": p_het,
        "i2_shift_corr_minus_uncorr_percent": round(p_corr["affine_i2_percent"] - p_uncorr["affine_i2_percent"], 2),
        "origin_i2_shift_corr_minus_uncorr_percent": round(p_corr["origin_i2_percent"] - p_uncorr["origin_i2_percent"], 2),
        "slope_shift_corr_minus_uncorr": round(p_corr["affine_slope"] - p_uncorr["affine_slope"], 6),
        "intercept_shift_corr_minus_uncorr": round(p_corr["affine_intercept"] - p_uncorr["affine_intercept"], 6),
        "masking_resolved_by_correlation": i2_unmask,
        "regime_classification": rclass,
    }


def _compute_disjoint_york_pair(
    *,
    x_label: str,
    y_label: str,
    gene_ids: list[str],
    x_rows: dict[str, dict[str, Any]],
    y_rows: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Fit sample-disjoint two-group stress EIV regression (r = 0 identically)."""
    res = _compute_affine_vs_origin_eiv_pair(
        x_arm=x_label,
        y_arm=y_label,
        gene_ids=gene_ids,
        x_rows=x_rows,
        y_rows=y_rows,
    )
    if res.get("eiv_status") != "eiv_york_weighted":
        res["disjoint_classification"] = res.get("eiv_status", "unavailable")
        res["shared_sample_overlap"] = 0
        return res
    slope = float(res["affine_slope"])
    i2 = float(res["affine_i2_percent"])
    z_a = abs(float(res["intercept_z"]))
    dchi2 = float(res["delta_chi2_intercept"])
    if abs(slope) <= 0.25 and dchi2 >= 10.83 and z_a >= 3.0:
        dclass = "complete_stress_block_with_constitutive_offset"
    elif abs(slope) <= 0.25 and z_a < 3.0 and i2 < 25.0:
        dclass = "complete_stress_block_homogeneous"
    elif abs(slope) <= 0.25:
        dclass = "complete_stress_block_heterogeneous"
    elif 0.25 < slope < 0.85:
        dclass = "partial_stress_attenuation_disjoint"
    elif 0.85 <= slope <= 1.15:
        dclass = "unblocked_stress_response_disjoint"
    else:
        dclass = "divergent_or_inverted_disjoint_stress"
    res["shared_sample_overlap"] = 0
    res["disjoint_classification"] = dclass
    return res


def _evaluate_loso_matrix_sensitivity(
    *,
    samples: list[dict[str, Any]],
    genes: list[dict[str, Any]],
    matrix: dict[str, list[float]],
    data_level: str,
    arm_ids: list[str],
    reference_condition: str | None,
    omitted_sample_ids: list[str] | None,
    auto_omit_leverage_drivers: bool,
    min_global_mean: float,
    heteroscedastic_variance_ratio_threshold: float,
    gene_panels: dict[str, dict[str, Any]] | None,
) -> dict[str, Any]:
    """Compare full vs post-LOSO replicate dispersion and compute empirical contrast SE multipliers."""
    sample_by_id = {str(s["sample_id"]): s for s in samples}
    explicit_omit = [str(sid) for sid in (omitted_sample_ids or [])]
    for sid in explicit_omit:
        if sid not in sample_by_id:
            raise ValueError(f"Unknown omitted_sample_id: {sid}")

    full_disp = evaluate_condition_replicate_dispersion(
        samples=samples,
        genes=genes,
        matrix=matrix,
        data_level=data_level,
        reference_condition=reference_condition,
        min_global_mean=min_global_mean,
        heteroscedastic_variance_ratio_threshold=heteroscedastic_variance_ratio_threshold,
        gene_panels=gene_panels,
    )
    full_lev = evaluate_replicate_dispersion_leverage(
        samples=samples,
        genes=genes,
        matrix=matrix,
        data_level=data_level,
        reference_condition=reference_condition,
        min_global_mean=min_global_mean,
        heteroscedastic_variance_ratio_threshold=heteroscedastic_variance_ratio_threshold,
        gene_panels=gene_panels,
    )
    auto_drivers = [
        str(d["omitted_sample_id"])
        for d in full_lev["summary"]["single_replicate_dispersion_drivers"]
        if full_disp["conditions"].get(str(d["condition"]), {}).get("sample_count", 0) >= 3
    ]
    effective_omit = sorted(set(explicit_omit) | (set(auto_drivers) if auto_omit_leverage_drivers else set()))

    kept_samples = [s for s in samples if str(s["sample_id"]) not in set(effective_omit)]
    kept_cond_counts: dict[str, int] = {}
    for s in kept_samples:
        c = str(s["condition"])
        kept_cond_counts[c] = kept_cond_counts.get(c, 0) + 1
    ref_cond = str(full_disp["reference_condition"])
    if kept_cond_counts.get(ref_cond, 0) < 2:
        raise ValueError(f"Reference condition '{ref_cond}' would retain fewer than 2 replicates after LOSO omission")
    for s in samples:
        sid = str(s["sample_id"])
        if sid in set(effective_omit):
            cond = str(s["condition"])
            if kept_cond_counts.get(cond, 0) < 2:
                raise ValueError(f"Omitting '{sid}' leaves fewer than 2 replicates in condition '{cond}'")

    kept_matrix = {str(s["sample_id"]): matrix[str(s["sample_id"])] for s in kept_samples}
    loso_disp = evaluate_condition_replicate_dispersion(
        samples=kept_samples,
        genes=genes,
        matrix=kept_matrix,
        data_level=data_level,
        reference_condition=ref_cond,
        min_global_mean=min_global_mean,
        heteroscedastic_variance_ratio_threshold=heteroscedastic_variance_ratio_threshold,
        gene_panels=gene_panels,
    )

    sorted_conds = sorted(full_disp["conditions"])
    full_ratios = {
        c: float(full_disp["conditions"][c]["median_variance_ratio_vs_reference"])
        for c in sorted_conds
        if full_disp["conditions"][c]["median_variance_ratio_vs_reference"] is not None
    }
    loso_ratios = {
        c: float(loso_disp["conditions"][c]["median_variance_ratio_vs_reference"])
        for c in sorted_conds
        if loso_disp["conditions"][c]["median_variance_ratio_vs_reference"] is not None
    }
    pooled_full_mean = max(float(np.mean(list(full_ratios.values()))), 1e-6)
    pooled_loso_mean = max(float(np.mean(list(loso_ratios.values()))), 1e-6)

    cond_comparison: dict[str, dict[str, Any]] = {}
    for cond in sorted_conds:
        fc = full_disp["conditions"][cond]
        lc = loso_disp["conditions"][cond]
        fv = fc["median_variance_ratio_vs_reference"]
        lv = lc["median_variance_ratio_vs_reference"]
        drop = (float(fv) - float(lv)) / max(float(fv), 1e-12) if fv is not None and lv is not None else None
        cond_comparison[cond] = {
            "full_sample_count": fc["sample_count"],
            "loso_sample_count": lc["sample_count"],
            "omitted_samples": [str(s["sample_id"]) for s in samples if str(s["condition"]) == cond and str(s["sample_id"]) in set(effective_omit)],
            "full_median_within_condition_sd": fc["median_within_condition_sd"],
            "loso_median_within_condition_sd": lc["median_within_condition_sd"],
            "full_variance_ratio_vs_reference": fv,
            "loso_variance_ratio_vs_reference": lv,
            "variance_reduction_fraction": round(drop, 6) if drop is not None else None,
            "full_flag": fc["heteroscedasticity_flag"],
            "loso_flag": lc["heteroscedasticity_flag"],
        }

    ref_base = ref_cond.split("__")[0].strip()
    ctrl_conds = _match_arm_conditions(ref_base, sorted_conds, ref_cond)
    ctrl_full_var = float(np.mean([full_ratios.get(c, 1.0) for c in ctrl_conds])) if ctrl_conds else 1.0
    ctrl_loso_var = float(np.mean([loso_ratios.get(c, 1.0) for c in ctrl_conds])) if ctrl_conds else 1.0
    ctrl_mult_full = math.sqrt(max(ctrl_full_var / pooled_full_mean, 0.25))

    arm_multipliers: dict[str, float] = {}
    arm_summary: dict[str, dict[str, float]] = {}
    for aid in arm_ids:
        a_conds = _match_arm_conditions(aid, sorted_conds, ref_cond)
        comb = a_conds + ctrl_conds if a_conds else []
        a_full_var = float(np.mean([full_ratios.get(c, pooled_full_mean) for c in comb])) if comb else pooled_full_mean
        a_loso_var = float(np.mean([loso_ratios.get(c, pooled_loso_mean) for c in comb])) if comb else pooled_loso_mean
        mult_full = math.sqrt(max(a_full_var / pooled_full_mean, 0.25))
        mult_loso = math.sqrt(max(a_loso_var / pooled_full_mean, 0.25))
        arm_multipliers[aid] = mult_full
        arm_summary[aid] = {
            "matched_condition_count": float(len(a_conds)),
            "full_contrast_se_multiplier_vs_pooled": round(mult_full, 6),
            "loso_contrast_se_multiplier_vs_pooled": round(mult_loso, 6),
            "loso_to_full_se_ratio": round(mult_loso / max(mult_full, 1e-6), 6),
        }

    return {
        "status": "computed",
        "reference_condition": ref_cond,
        "explicit_omitted_sample_ids": explicit_omit,
        "auto_detected_leverage_drivers": auto_drivers,
        "effective_omitted_sample_ids": effective_omit,
        "full_sample_count": len(samples),
        "loso_sample_count": len(kept_samples),
        "full_pooled_mean_variance_ratio": round(pooled_full_mean, 6),
        "loso_pooled_mean_variance_ratio": round(pooled_loso_mean, 6),
        "baseline_ctrl_se_multiplier_vs_pooled": round(ctrl_mult_full, 6),
        "ctrl_full_to_loso_variance_ratio": round(ctrl_loso_var / max(ctrl_full_var, 1e-6), 6),
        "arm_se_multipliers": arm_multipliers,
        "arm_dispersion_summary": arm_summary,
        "condition_full_vs_loso": cond_comparison,
    }


def evaluate_correlated_disjoint_eiv_audit(
    *,
    differential_report: dict[str, Any],
    baseline_contrast_id: str,
    arms: list[dict[str, Any]],
    samples: list[dict[str, Any]] | None = None,
    genes: list[dict[str, Any]] | None = None,
    matrix: dict[str, list[float]] | None = None,
    data_level: str | None = None,
    reference_condition: str | None = None,
    omitted_sample_ids: list[str] | None = None,
    auto_omit_leverage_drivers: bool = True,
    min_global_mean: float = 5.0,
    heteroscedastic_variance_ratio_threshold: float = 1.5,
    fdr_threshold: float = 0.05,
    absolute_log2_fold_change_threshold: float = 0.0,
    gene_panels: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Audit shared-control correlated York EIV, sample-disjoint stress scaling, and LOSO leverage."""
    if len(arms) < 2 or len(arms) > 6:
        raise ValueError("Correlated/disjoint scaling audit requires between 2 and 6 perturbation arms")
    rows_by_contrast = differential_report.get("rows_by_contrast", {})
    if baseline_contrast_id not in rows_by_contrast:
        raise ValueError(f"Unknown baseline_contrast_id: {baseline_contrast_id}")

    base_rows = {row["gene_id"]: row for row in rows_by_contrast[baseline_contrast_id]}
    arm_ids: list[str] = []
    inter_tables: dict[str, dict[str, dict[str, Any]]] = {}
    pert_tables: dict[str, dict[str, dict[str, Any]]] = {}
    common_ids = set(base_rows)
    for item in arms:
        aid = str(item["arm_id"])
        i_cid = str(item["interaction_contrast_id"])
        p_cid = str(item["perturbed_contrast_id"])
        if aid in inter_tables:
            raise ValueError(f"Duplicate arm_id: {aid}")
        if i_cid not in rows_by_contrast:
            raise ValueError(f"Unknown interaction contrast_id for arm '{aid}': {i_cid}")
        if p_cid not in rows_by_contrast:
            raise ValueError(f"Unknown perturbed contrast_id for arm '{aid}': {p_cid}")
        arm_ids.append(aid)
        inter_tables[aid] = {row["gene_id"]: row for row in rows_by_contrast[i_cid]}
        pert_tables[aid] = {row["gene_id"]: row for row in rows_by_contrast[p_cid]}
        common_ids &= set(inter_tables[aid]) & set(pert_tables[aid])

    if not common_ids:
        raise ValueError("No overlapping gene_ids across baseline, interaction, and perturbed contrasts")

    loso_section: dict[str, Any]
    arm_multipliers: dict[str, float] = {aid: 1.0 for aid in arm_ids}
    ctrl_multiplier = 1.0
    if samples is not None and genes is not None and matrix is not None and data_level is not None:
        loso_section = _evaluate_loso_matrix_sensitivity(
            samples=samples,
            genes=genes,
            matrix=matrix,
            data_level=data_level,
            arm_ids=arm_ids,
            reference_condition=reference_condition,
            omitted_sample_ids=omitted_sample_ids,
            auto_omit_leverage_drivers=auto_omit_leverage_drivers,
            min_global_mean=min_global_mean,
            heteroscedastic_variance_ratio_threshold=heteroscedastic_variance_ratio_threshold,
            gene_panels=gene_panels,
        )
        arm_multipliers = loso_section["arm_se_multipliers"]
        ctrl_multiplier = float(loso_section["baseline_ctrl_se_multiplier_vs_pooled"])
    else:
        loso_section = {
            "status": "expression_matrix_not_provided",
            "effective_omitted_sample_ids": [],
            "arm_se_multipliers": arm_multipliers,
            "baseline_ctrl_se_multiplier_vs_pooled": 1.0,
        }

    base_sig = sorted(
        gid for gid in common_ids if _row_significant(base_rows[gid], fdr_threshold, absolute_log2_fold_change_threshold)
    )
    strata: dict[str, list[str]] = {
        "baseline_all_significant": base_sig,
        "baseline_stress_induced_up": [
            gid for gid in base_sig if float(base_rows[gid]["log2FoldChange"]) > 0.0
        ],
        "baseline_stress_repressed_down": [
            gid for gid in base_sig if float(base_rows[gid]["log2FoldChange"]) < 0.0
        ],
    }
    if len(base_sig) >= 8:
        ordered_mag = sorted(base_sig, key=lambda gid: abs(float(base_rows[gid]["log2FoldChange"])))
        edges = np.linspace(0, len(ordered_mag), 5, dtype=int)
        for q_idx, q_name in enumerate(
            ("baseline_abs_lfc_q1_smallest", "baseline_abs_lfc_q2", "baseline_abs_lfc_q3", "baseline_abs_lfc_q4_largest")
        ):
            strata[q_name] = sorted(ordered_mag[int(edges[q_idx]) : int(edges[q_idx + 1])])

    panels = gene_panels if gene_panels is not None else SIGNATURES
    by_sym: dict[str, list[str]] = {}
    for gid in common_ids:
        sym = (base_rows[gid].get("gene_symbol") or "").strip().upper() or gid
        by_sym.setdefault(sym, []).append(gid)
    for panel_id, spec in sorted(panels.items()):
        strata[f"panel:{panel_id}"] = sorted(
            {gid for sym in spec.get("genes", ()) for gid in by_sym.get(str(sym).strip().upper(), ())}
        )

    partition_reports: dict[str, dict[str, Any]] = {}
    i2_unmasked_findings: list[dict[str, Any]] = []
    disjoint_offset_findings: list[dict[str, Any]] = []
    disjoint_homogeneous_blocks: list[dict[str, Any]] = []

    for part_id, gene_ids in strata.items():
        corr_pairs: dict[str, dict[str, Any]] = {}
        for x_arm in arm_ids:
            for y_arm in arm_ids:
                if x_arm == y_arm:
                    continue
                key = f"{y_arm}__on__{x_arm}"
                res = _compute_correlated_york_pair(
                    x_arm=x_arm,
                    y_arm=y_arm,
                    gene_ids=gene_ids,
                    x_rows=inter_tables[x_arm],
                    y_rows=inter_tables[y_arm],
                    base_rows=base_rows,
                    het_mult_x=arm_multipliers.get(x_arm, 1.0),
                    het_mult_y=arm_multipliers.get(y_arm, 1.0),
                    het_mult_ctrl=ctrl_multiplier,
                )
                corr_pairs[key] = res
                if res.get("masking_resolved_by_correlation"):
                    i2_unmasked_findings.append(
                        {
                            "partition_id": part_id,
                            "pair_key": key,
                            "gene_count": res["gene_count"],
                            "uncorrelated_i2_percent": res["uncorrelated_eiv"]["affine_i2_percent"],
                            "correlated_i2_percent": res["correlated_shared_control_eiv"]["affine_i2_percent"],
                            "correlated_slope": res["correlated_shared_control_eiv"]["affine_slope"],
                            "correlated_intercept": res["correlated_shared_control_eiv"]["affine_intercept"],
                            "regime_classification": res["regime_classification"],
                        }
                    )

        reciprocal_checks: dict[str, dict[str, Any]] = {}
        for i, arm_a in enumerate(arm_ids):
            for arm_b in arm_ids[i + 1 :]:
                k_ab = f"{arm_b}__on__{arm_a}"
                k_ba = f"{arm_a}__on__{arm_b}"
                p_ab = corr_pairs.get(k_ab, {})
                p_ba = corr_pairs.get(k_ba, {})
                if p_ab.get("status") != "computed" or p_ba.get("status") != "computed":
                    continue
                b_ab_u = p_ab["uncorrelated_eiv"]["affine_slope"]
                b_ba_u = p_ba["uncorrelated_eiv"]["affine_slope"]
                b_ab_c = p_ab["correlated_shared_control_eiv"]["affine_slope"]
                b_ba_c = p_ba["correlated_shared_control_eiv"]["affine_slope"]
                a_ab_c = p_ab["correlated_shared_control_eiv"]["affine_intercept"]
                a_ba_c = p_ba["correlated_shared_control_eiv"]["affine_intercept"]
                a_diff = (a_ba_c + (a_ab_c / b_ab_c)) if abs(b_ab_c) > 1e-6 else None
                reciprocal_checks[f"{arm_a}__{arm_b}"] = {
                    "uncorrelated_slope_product": round(b_ab_u * b_ba_u, 6),
                    "correlated_affine_slope_product": round(b_ab_c * b_ba_c, 6),
                    "correlated_affine_intercept_consistency_diff": round(a_diff, 6) if a_diff is not None else None,
                }

        disjoint_vs_base: dict[str, dict[str, Any]] = {}
        for aid in arm_ids:
            dres = _compute_disjoint_york_pair(
                x_label=baseline_contrast_id,
                y_label=f"{aid}_perturbed_stress",
                gene_ids=gene_ids,
                x_rows=base_rows,
                y_rows=pert_tables[aid],
            )
            disjoint_vs_base[aid] = dres
            dclass = dres.get("disjoint_classification")
            item_sum = {
                "partition_id": part_id,
                "arm_id": aid,
                "gene_count": dres["gene_count"],
                "affine_intercept": dres["affine_intercept"],
                "affine_slope": dres["affine_slope"],
                "affine_i2_percent": dres["affine_i2_percent"],
                "intercept_z": dres["intercept_z"],
                "disjoint_classification": dclass,
            }
            if dclass == "complete_stress_block_with_constitutive_offset":
                disjoint_offset_findings.append(item_sum)
            elif dclass == "complete_stress_block_homogeneous":
                disjoint_homogeneous_blocks.append(item_sum)

        disjoint_pairwise_arms: dict[str, dict[str, Any]] = {}
        for x_arm in arm_ids:
            for y_arm in arm_ids:
                if x_arm == y_arm:
                    continue
                d_key = f"{y_arm}_stress__on__{x_arm}_stress"
                disjoint_pairwise_arms[d_key] = _compute_disjoint_york_pair(
                    x_label=f"{x_arm}_stress",
                    y_label=f"{y_arm}_stress",
                    gene_ids=gene_ids,
                    x_rows=pert_tables[x_arm],
                    y_rows=pert_tables[y_arm],
                )

        partition_reports[part_id] = {
            "partition_id": part_id,
            "gene_count": len(gene_ids),
            "correlated_interaction_eiv": corr_pairs,
            "reciprocal_symmetry_checks": reciprocal_checks,
            "disjoint_perturbed_vs_baseline": disjoint_vs_base,
            "disjoint_pairwise_arms": disjoint_pairwise_arms,
        }

    return {
        "schema": "medusa.transcriptomics.correlated_disjoint_scaling_audit.v1",
        "engine_version": ATTENUATION_ENGINE_VERSION,
        "baseline_contrast_id": baseline_contrast_id,
        "arm_order": arm_ids,
        "shared_universe_gene_count": len(common_ids),
        "thresholds": {
            "fdr_threshold": fdr_threshold,
            "absolute_log2_fold_change_threshold": absolute_log2_fold_change_threshold,
            "min_global_mean": min_global_mean,
            "heteroscedastic_variance_ratio_threshold": heteroscedastic_variance_ratio_threshold,
        },
        "loso_matrix_sensitivity": loso_section,
        "partitions": partition_reports,
        "summary": {
            "i2_unmasked_by_shared_control_correlation": i2_unmasked_findings,
            "disjoint_complete_blocks_with_constitutive_offset": disjoint_offset_findings,
            "disjoint_homogeneous_complete_blocks": disjoint_homogeneous_blocks,
        },
        "limitations": [
            "Shared-control interaction error correlation r_i = min(0.95, lfcSE_ctrl^2 / (lfcSE_x * lfcSE_y)) approximates covariance induced by subtracting the shared baseline stress contrast; exact per-gene DESeq2 design covariance requires the fitted GLM variance-covariance matrix.",
            "Sample-disjoint two-group stress contrasts have zero sample overlap (r_i = 0) and separate true downstream stress decoupling from factorial shared-reference coupling, but do not directly resolve constitutive steady-state batch vs biology.",
            "Matrix-level LOSO sensitivity quantifies replicate dispersion impact on empirical variance weights without recomputing negative-binomial GLM moderated dispersions in MEDUSA.",
        ],
        "calibration_gate": {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": "Correlated EIV, disjoint stress scaling, and LOSO diagnostics audit imported statistics/matrices only and do not calibrate ODE parameters.",
        },
        "scientific_scope": {
            "statistics_computed_by_medusa": False,
            "parameter_calibration_performed": False,
            "mechanistic_validation_claimed": False,
            "clinical_use_authorized": False,
        },
    }



SAMPLE_COVARIANCE_VIF_BIFURCATION_SCHEMA = "medusa.transcriptomics.sample_covariance_vif_bifurcation.v1"


def _build_within_condition_residual_unit_matrix(*, expr_ctx: dict[str, Any]) -> dict[str, Any]:
    """Build pooled within-condition normalized residual vectors and replicate variances per gene."""
    by_condition: dict[str, list[dict[str, Any]]] = expr_ctx["by_condition"]
    filtered_mat: np.ndarray = expr_ctx["filtered_mat"]
    expressed_gene_ids: list[str] = expr_ctx["expressed_gene_ids"]
    sample_col_idx: dict[str, int] = expr_ctx["sample_col_idx"]

    replicated_conds = [cond for cond in expr_ctx["sorted_conditions"] if len(by_condition[cond]) >= 2]
    if not replicated_conds:
        raise ValueError("Expression matrix requires at least one condition with >= 2 replicates for residual covariance")

    residual_blocks: list[np.ndarray] = []
    cond_stats: dict[str, dict[str, Any]] = {}
    total_samples = 0
    for cond in replicated_conds:
        cols = [sample_col_idx[str(s["sample_id"])] for s in by_condition[cond]]
        n_c = len(cols)
        block = filtered_mat[:, cols]
        means = np.mean(block, axis=1, keepdims=True)
        residual_blocks.append(block - means)
        var_vec = np.var(block, axis=1, ddof=1)
        cond_stats[cond] = {"n": n_c, "var": var_vec}
        total_samples += n_c

    df_res = total_samples - len(replicated_conds)
    if df_res < 2:
        raise ValueError("Pooled within-condition residual degrees of freedom must be >= 2")

    res_mat = np.hstack(residual_blocks)
    norms = np.linalg.norm(res_mat, axis=1)
    valid_mask = np.isfinite(norms) & (norms > 1e-12)
    valid_indices = np.flatnonzero(valid_mask)
    if valid_indices.size < 6:
        raise ValueError("Fewer than 6 genes exhibit non-zero within-condition expression variance")

    u_unit = res_mat[valid_indices, :] / norms[valid_indices, None]
    gene_to_unit_row = {expressed_gene_ids[int(g_idx)]: int(u_row) for u_row, g_idx in enumerate(valid_indices)}
    gene_to_full_row = {gid: int(idx) for idx, gid in enumerate(expressed_gene_ids)}
    return {
        "replicated_conditions": replicated_conds,
        "replicated_condition_count": len(replicated_conds),
        "replicated_sample_count": total_samples,
        "within_condition_df": df_res,
        "expressed_gene_count": len(expressed_gene_ids),
        "valid_variance_gene_count": int(valid_indices.size),
        "zero_variance_genes_excluded": int(len(expressed_gene_ids) - int(valid_indices.size)),
        "u_unit": u_unit,
        "gene_to_unit_row": gene_to_unit_row,
        "gene_to_full_row": gene_to_full_row,
        "cond_stats": cond_stats,
    }


def _compute_panel_vif_and_camera(
    *,
    gene_ids: list[str],
    z_by_gene: dict[str, float],
    row_lookup: dict[str, dict[str, Any]],
    panel_map: dict[str, dict[str, Any]],
    res_ctx: dict[str, Any],
    fdr_threshold: float,
) -> list[dict[str, Any]]:
    """Compute exact O(m*N) inter-gene VIF and CAMERA competitive statistics for residual localization panels."""
    valid_gene_ids = [gid for gid in gene_ids if gid in z_by_gene]
    n = len(valid_gene_ids)
    if n < 6:
        return []
    z_vec = np.asarray([float(z_by_gene[gid]) for gid in valid_gene_ids], dtype=float)
    panel_indices, _ = _match_gene_panel_memberships(gene_ids=valid_gene_ids, row_lookup=row_lookup, panel_map=panel_map)
    if not panel_indices:
        return []

    u_unit: np.ndarray = res_ctx["u_unit"]
    gene_to_unit_row: dict[str, int] = res_ctx["gene_to_unit_row"]
    df_res = int(res_ctx["within_condition_df"])
    all_idx_set = set(range(n))

    rows: list[dict[str, Any]] = []
    p_naive: list[float] = []
    p_vif_self: list[float] = []
    p_camera: list[float] = []
    for pid, idxs in panel_indices.items():
        m = len(idxs)
        z_p = z_vec[idxs]
        mean_p = float(np.mean(z_p))
        naive_z = math.sqrt(m) * mean_p
        naive_p = float(math.erfc(abs(naive_z) / math.sqrt(2.0)))

        unit_rows = [gene_to_unit_row[valid_gene_ids[i]] for i in idxs if valid_gene_ids[i] in gene_to_unit_row]
        m_corr = len(unit_rows)
        if m_corr >= 2:
            u_sum = np.sum(u_unit[unit_rows, :], axis=0)
            vif_raw = float(np.dot(u_sum, u_sum)) / float(m_corr)
            mean_rho = (vif_raw - 1.0) / float(m_corr - 1)
            vif_eff = max(1.0, vif_raw)
        else:
            vif_raw = 1.0
            mean_rho = 0.0
            vif_eff = 1.0

        vif_self_z = naive_z / math.sqrt(vif_eff)
        vif_self_p = float(math.erfc(abs(vif_self_z) / math.sqrt(2.0)))

        comp_idxs = sorted(all_idx_set - set(idxs))
        if len(comp_idxs) >= 2:
            z_c = z_vec[comp_idxs]
            mean_c = float(np.mean(z_c))
            ss_p = float(np.sum((z_p - mean_p) ** 2))
            ss_c = float(np.sum((z_c - mean_c) ** 2))
            s_pooled = math.sqrt(max((ss_p + ss_c) / float(max(n - 2, 1)), 1e-12))
            se_cam = s_pooled * math.sqrt((vif_eff / float(m)) + (1.0 / float(len(comp_idxs))))
            camera_t = (mean_p - mean_c) / max(se_cam, 1e-12)
            camera_p = float(2.0 * student_t.sf(abs(camera_t), df=df_res))
        else:
            s_pooled = None
            camera_t = None
            camera_p = 1.0

        rows.append({
            "panel_id": pid,
            "panel_source": str((panel_map.get(pid) or {}).get("panel_source", "custom")),
            "matched_gene_count": m,
            "expression_matched_gene_count": m_corr,
            "mean_standardized_residual_z": round(mean_p, 4),
            "mean_intergene_correlation": round(mean_rho, 6),
            "variance_inflation_factor_raw": round(vif_raw, 4),
            "variance_inflation_factor_effective": round(vif_eff, 4),
            "naive_z_score": round(naive_z, 4),
            "naive_p_two_sided": round(naive_p, 10),
            "vif_self_contained_z_score": round(vif_self_z, 4),
            "vif_self_contained_p_two_sided": round(vif_self_p, 10),
            "pooled_within_partition_sd": (round(s_pooled, 4) if s_pooled is not None else None),
            "camera_t_stat": (round(camera_t, 4) if camera_t is not None else None),
            "camera_df": df_res,
            "camera_p_two_sided": round(camera_p, 10),
        })
        p_naive.append(naive_p)
        p_vif_self.append(vif_self_p)
        p_camera.append(camera_p)

    q_naive = _benjamini_hochberg(p_naive)
    q_vif_self = _benjamini_hochberg(p_vif_self)
    q_camera = _benjamini_hochberg(p_camera)
    for row, qn, qv, qc in zip(rows, q_naive, q_vif_self, q_camera):
        row["naive_padj_bh"] = round(qn, 10)
        row["vif_self_contained_padj_bh"] = round(qv, 10)
        row["camera_padj_bh"] = round(qc, 10)
        n_sig = qn <= fdr_threshold
        v_sig = qv <= fdr_threshold
        c_sig = (row["camera_t_stat"] is not None) and (qc <= fdr_threshold)
        row["naive_significant"] = n_sig
        row["vif_self_contained_significant"] = v_sig
        row["camera_significant"] = c_sig
        if c_sig and v_sig:
            cls = "survives_vif_and_camera"
        elif v_sig:
            cls = "survives_vif_self_only"
        elif n_sig:
            cls = "coexpression_inflated_naive_only"
        else:
            cls = "not_significant"
        row["coexpression_inflation_classification"] = cls

    rows.sort(
        key=lambda item: (
            item["camera_padj_bh"],
            -abs(float(item["camera_t_stat"] or 0.0)),
            -abs(float(item["vif_self_contained_z_score"])),
            item["panel_id"],
        )
    )
    return rows


def _resolve_baseline_control_pair(conds: list[str], preferred_ref: str | None) -> tuple[str, str] | None:
    if preferred_ref and preferred_ref in conds:
        base_prefix = preferred_ref.split("__")[0].strip().upper()
        siblings = [c for c in conds if c.split("__")[0].strip().upper() == base_prefix and "DOX" not in c.upper()]
        if len(siblings) == 2:
            untreated = [c for c in siblings if "UNTREAT" in c.upper() or "CTRL" in c.upper() or "BASAL" in c.upper()]
            treated = [c for c in siblings if c not in untreated]
            if untreated and treated:
                return untreated[0], treated[0]
            return sorted(siblings)[0], sorted(siblings)[1]
    ctrl_cands = [c for c in conds if c.upper().startswith("CONTROL__") and "DOX" not in c.upper()]
    if len(ctrl_cands) == 2:
        untreated = [c for c in ctrl_cands if "UNTREAT" in c.upper()]
        treated = [c for c in ctrl_cands if c not in untreated]
        if untreated and treated:
            return untreated[0], treated[0]
    return None


def _compare_sample_welch_vs_deseq_proxy_r(
    *,
    x_arm: str,
    y_arm: str,
    gene_ids: list[str],
    x_rows: dict[str, dict[str, Any]],
    y_rows: dict[str, dict[str, Any]],
    ctrl_rows: dict[str, dict[str, Any]],
    res_ctx: dict[str, Any],
    preferred_ref: str | None,
) -> dict[str, Any]:
    """Compare DESeq2 diagonal-SE shared-control correlation proxy against empirical sample-matrix Welch correlation."""
    conds: list[str] = res_ctx["replicated_conditions"]
    cond_stats: dict[str, dict[str, Any]] = res_ctx["cond_stats"]
    gene_to_full_row: dict[str, int] = res_ctx["gene_to_full_row"]
    base_pair = _resolve_baseline_control_pair(conds, preferred_ref)
    if base_pair is None:
        return {"status": "skipped_baseline_condition_pair_unmatched"}
    base_u, base_t = base_pair
    x_conds = _match_arm_conditions(x_arm, conds, base_u)
    y_conds = _match_arm_conditions(y_arm, conds, base_u)
    if len(x_conds) != 2 or len(y_conds) != 2:
        return {
            "status": "skipped_arm_condition_pair_unmatched",
            "x_matched_conditions": x_conds,
            "y_matched_conditions": y_conds,
        }

    matched_gids = [gid for gid in gene_ids if gid in gene_to_full_row]
    if len(matched_gids) < 6:
        return {"status": "insufficient_matched_genes", "matched_gene_count": len(matched_gids)}

    sx_arr, ok_x = _extract_valid_lfcse(x_rows, matched_gids)
    sy_arr, ok_y = _extract_valid_lfcse(y_rows, matched_gids)
    sc_arr, ok_c = _extract_valid_lfcse(ctrl_rows, matched_gids)
    if not (ok_x and ok_y and ok_c and sx_arr is not None and sy_arr is not None and sc_arr is not None):
        return {"status": "missing_lfcse"}

    row_idxs = np.asarray([gene_to_full_row[gid] for gid in matched_gids], dtype=int)
    v_base = (
        cond_stats[base_u]["var"][row_idxs] / float(cond_stats[base_u]["n"])
        + cond_stats[base_t]["var"][row_idxs] / float(cond_stats[base_t]["n"])
    )
    v_x_arm = sum(cond_stats[c]["var"][row_idxs] / float(cond_stats[c]["n"]) for c in x_conds)
    v_y_arm = sum(cond_stats[c]["var"][row_idxs] / float(cond_stats[c]["n"]) for c in y_conds)
    v_x_int = np.maximum(v_base + v_x_arm, 1e-12)
    v_y_int = np.maximum(v_base + v_y_arm, 1e-12)

    r_welch = np.clip(v_base / np.sqrt(v_x_int * v_y_int), 0.0, 0.95)
    r_proxy = np.clip((sc_arr ** 2) / np.maximum(sx_arr * sy_arr, 1e-18), 0.0, 0.95)

    n_base_inv = (1.0 / float(cond_stats[base_u]["n"])) + (1.0 / float(cond_stats[base_t]["n"]))
    n_x_inv = n_base_inv + sum(1.0 / float(cond_stats[c]["n"]) for c in x_conds)
    n_y_inv = n_base_inv + sum(1.0 / float(cond_stats[c]["n"]) for c in y_conds)
    r_homoscedastic_design = float(n_base_inv / math.sqrt(n_x_inv * n_y_inv))

    x_val = np.asarray([float(x_rows[gid]["log2FoldChange"]) for gid in matched_gids], dtype=float)
    y_val = np.asarray([float(y_rows[gid]["log2FoldChange"]) for gid in matched_gids], dtype=float)
    fe_proxy = _york_affine_fit(x_val, y_val, sx_arr, sy_arr, _validate_york_correlation(x_val, r_proxy))
    fe_welch = _york_affine_fit(x_val, y_val, sx_arr, sy_arr, _validate_york_correlation(x_val, r_welch))
    sp = _safe_spearman(r_proxy.tolist(), r_welch.tolist())
    return {
        "status": "computed",
        "matched_gene_count": len(matched_gids),
        "baseline_conditions": [base_u, base_t],
        "x_conditions": x_conds,
        "y_conditions": y_conds,
        "deseq_proxy_r_median": round(float(np.median(r_proxy)), 6),
        "sample_welch_r_median": round(float(np.median(r_welch)), 6),
        "homoscedastic_balanced_design_r": round(r_homoscedastic_design, 6),
        "median_abs_r_difference": round(float(np.median(np.abs(r_welch - r_proxy))), 6),
        "spearman_proxy_vs_welch_r": sp.get("rho"),
        "proxy_york_affine_slope": round(float(fe_proxy["slope"]), 6),
        "welch_york_affine_slope": round(float(fe_welch["slope"]), 6),
        "proxy_york_i2_percent": round(float(fe_proxy["i2_percent"]), 2),
        "welch_york_i2_percent": round(float(fe_welch["i2_percent"]), 2),
    }


def evaluate_sample_covariance_vif_bifurcation(
    *,
    samples: list[dict[str, Any]],
    genes: list[dict[str, Any]],
    matrix: dict[str, list[float]],
    data_level: str,
    differential_report: dict[str, Any],
    baseline_contrast_id: str,
    arms: list[dict[str, Any]],
    fdr_threshold: float = 0.05,
    absolute_log2_fold_change_threshold: float = 0.0,
    z_outlier_threshold: float = 3.0,
    top_drivers_limit: int = 15,
    min_global_mean: float = 0.0,
    reference_condition: str | None = None,
    gene_panels: dict[str, dict[str, Any]] | None = None,
    reference_differential_report: dict[str, Any] | None = None,
    reference_label: str | None = None,
) -> dict[str, Any]:
    """Adjust RI14 DL-York residual localization for within-condition inter-gene correlation (CAMERA VIF) and audit SE correlation proxies."""
    if not (0.0 < fdr_threshold < 1.0):
        raise ValueError("fdr_threshold must lie within (0, 1)")
    if min_global_mean < 0.0 or not math.isfinite(min_global_mean):
        raise ValueError("min_global_mean must be finite and >= 0")

    expr_ctx = _prepare_log2_expression_context(
        samples=samples,
        genes=genes,
        matrix=matrix,
        data_level=data_level,
        reference_condition=reference_condition,
        min_global_mean=min_global_mean,
    )
    res_ctx = _build_within_condition_residual_unit_matrix(expr_ctx=expr_ctx)

    panel_map = gene_panels or {pid: {**spec, "panel_source": "builtin_candidate_signature"} for pid, spec in SIGNATURES.items()}
    rows_by_contrast = _normalize_contrast_gene_maps(differential_report.get("rows_by_contrast") or {})
    if baseline_contrast_id not in rows_by_contrast:
        raise ValueError(f"Unknown baseline_contrast_id: {baseline_contrast_id}")
    if len(arms) < 2:
        raise ValueError("At least two perturbation arms are required")

    arm_ids = [str(arm["arm_id"]) for arm in arms]
    int_tables = {str(arm["arm_id"]): rows_by_contrast[str(arm["interaction_contrast_id"])] for arm in arms if str(arm["interaction_contrast_id"]) in rows_by_contrast}
    if len(int_tables) != len(arms):
        missing = [str(arm["interaction_contrast_id"]) for arm in arms if str(arm["interaction_contrast_id"]) not in rows_by_contrast]
        raise ValueError(f"Unknown interaction_contrast_id(s): {missing}")

    req_contrasts = [str(arm["interaction_contrast_id"]) for arm in arms]
    pert_tables: dict[str, dict[str, dict[str, Any]]] = {}
    for arm in arms:
        pcid = arm.get("perturbed_stress_contrast_id") or arm.get("perturbed_contrast_id")
        if pcid:
            if str(pcid) not in rows_by_contrast:
                raise ValueError(f"Unknown perturbed_stress_contrast_id '{pcid}' for arm '{arm['arm_id']}'")
            pert_tables[str(arm["arm_id"])] = rows_by_contrast[str(pcid)]
            req_contrasts.append(str(pcid))

    partitions, common_ids = _partition_baseline_genes_for_arms(
        rows_by_contrast=rows_by_contrast,
        baseline_contrast_id=baseline_contrast_id,
        required_contrasts=req_contrasts,
        fdr_threshold=fdr_threshold,
        lfc_threshold=absolute_log2_fold_change_threshold,
    )
    if len(partitions["baseline_all_significant"]) < 6:
        raise ValueError("Fewer than 6 baseline-significant genes share valid log2FC and lfcSE across declared contrasts")

    base_rows = rows_by_contrast[baseline_contrast_id]
    partition_reports: dict[str, dict[str, Any]] = {}
    surviving_camera_events: list[dict[str, Any]] = []
    inflated_naive_only_events: list[dict[str, Any]] = []
    welch_vs_proxy_summary: dict[str, dict[str, Any]] = {}
    max_vif_observed = 1.0

    for part_id, gene_ids in partitions.items():
        if len(gene_ids) < 6:
            continue
        corr_pairs: dict[str, dict[str, Any]] = {}
        for x_arm in arm_ids:
            for y_arm in arm_ids:
                if x_arm == y_arm:
                    continue
                pair_key = f"{y_arm}__on__{x_arm}"
                raw_pair = _analyze_correlated_residual_pair(
                    x_label=x_arm,
                    y_label=y_arm,
                    gene_ids=gene_ids,
                    x_rows=int_tables[x_arm],
                    y_rows=int_tables[y_arm],
                    ctrl_rows=base_rows,
                    correlated_errors=True,
                    z_threshold=z_outlier_threshold,
                    top_drivers_limit=top_drivers_limit,
                    panel_map=panel_map,
                )
                z_map = raw_pair.pop("_internal_z_by_gene", {})
                vif_panels = _compute_panel_vif_and_camera(
                    gene_ids=gene_ids,
                    z_by_gene=z_map,
                    row_lookup=int_tables[x_arm],
                    panel_map=panel_map,
                    res_ctx=res_ctx,
                    fdr_threshold=fdr_threshold,
                )
                for p_row in vif_panels:
                    max_vif_observed = max(max_vif_observed, float(p_row["variance_inflation_factor_effective"]))
                    ev = {
                        "partition_id": part_id,
                        "pair_id": pair_key,
                        "panel_id": p_row["panel_id"],
                        "matched_gene_count": p_row["matched_gene_count"],
                        "mean_intergene_correlation": p_row["mean_intergene_correlation"],
                        "variance_inflation_factor_effective": p_row["variance_inflation_factor_effective"],
                        "naive_padj_bh": p_row["naive_padj_bh"],
                        "vif_self_contained_padj_bh": p_row["vif_self_contained_padj_bh"],
                        "camera_padj_bh": p_row["camera_padj_bh"],
                        "camera_t_stat": p_row["camera_t_stat"],
                    }
                    if p_row["coexpression_inflation_classification"] == "survives_vif_and_camera":
                        surviving_camera_events.append(ev)
                    elif p_row["coexpression_inflation_classification"] == "coexpression_inflated_naive_only":
                        inflated_naive_only_events.append(ev)

                welch_cmp = _compare_sample_welch_vs_deseq_proxy_r(
                    x_arm=x_arm,
                    y_arm=y_arm,
                    gene_ids=gene_ids,
                    x_rows=int_tables[x_arm],
                    y_rows=int_tables[y_arm],
                    ctrl_rows=base_rows,
                    res_ctx=res_ctx,
                    preferred_ref=reference_condition,
                )
                if part_id == "baseline_all_significant" and welch_cmp.get("status") == "computed":
                    welch_vs_proxy_summary[pair_key] = welch_cmp

                corr_pairs[pair_key] = {
                    "x_arm": x_arm,
                    "y_arm": y_arm,
                    "gene_count": len(gene_ids),
                    "status": raw_pair.get("status"),
                    "residual_regime": raw_pair.get("residual_regime"),
                    "affine_i2_percent": (raw_pair.get("fixed_effects_york") or {}).get("affine_i2_percent"),
                    "excess_sigma_iso": (raw_pair.get("random_effects_dl_york") or {}).get("excess_sigma_iso"),
                    "welch_vs_deseq_proxy_correlation": welch_cmp,
                    "vif_camera_panel_localization": vif_panels,
                }
        partition_reports[part_id] = {
            "partition_id": part_id,
            "gene_count": len(gene_ids),
            "correlated_interaction_pairs": corr_pairs,
        }

    ref_comparison: dict[str, Any] = {"status": "not_requested"}
    if reference_differential_report is not None:
        ref_rows = _normalize_contrast_gene_maps(reference_differential_report.get("rows_by_contrast") or {})
        part_id = "baseline_all_significant"
        if baseline_contrast_id in ref_rows and all(c in ref_rows for c in req_contrasts) and part_id in partition_reports:
            ref_parts, _ = _partition_baseline_genes_for_arms(
                rows_by_contrast=ref_rows,
                baseline_contrast_id=baseline_contrast_id,
                required_contrasts=req_contrasts,
                fdr_threshold=fdr_threshold,
                lfc_threshold=absolute_log2_fold_change_threshold,
            )
            ref_base = ref_rows[baseline_contrast_id]
            pair_comp: dict[str, Any] = {}
            if len(ref_parts.get(part_id, [])) >= 6:
                for x_arm in arm_ids:
                    for y_arm in arm_ids:
                        if x_arm == y_arm:
                            continue
                        pair_key = f"{y_arm}__on__{x_arm}"
                        x_cid = str(next(a["interaction_contrast_id"] for a in arms if a["arm_id"] == x_arm))
                        y_cid = str(next(a["interaction_contrast_id"] for a in arms if a["arm_id"] == y_arm))
                        r_res = _analyze_correlated_residual_pair(
                            x_label=x_arm,
                            y_label=y_arm,
                            gene_ids=ref_parts[part_id],
                            x_rows=ref_rows[x_cid],
                            y_rows=ref_rows[y_cid],
                            ctrl_rows=ref_base,
                            correlated_errors=True,
                            z_threshold=z_outlier_threshold,
                            top_drivers_limit=top_drivers_limit,
                            panel_map=panel_map,
                        )
                        rz = r_res.pop("_internal_z_by_gene", {})
                        r_panels = _compute_panel_vif_and_camera(
                            gene_ids=ref_parts[part_id],
                            z_by_gene=rz,
                            row_lookup=ref_rows[x_cid],
                            panel_map=panel_map,
                            res_ctx=res_ctx,
                            fdr_threshold=fdr_threshold,
                        )
                        pri_panels = partition_reports[part_id]["correlated_interaction_pairs"][pair_key]["vif_camera_panel_localization"]
                        pri_cam = {p["panel_id"] for p in pri_panels if p["camera_significant"]}
                        ref_cam = {p["panel_id"] for p in r_panels if p["camera_significant"]}
                        pri_naive = {p["panel_id"] for p in pri_panels if p["naive_significant"]}
                        ref_naive = {p["panel_id"] for p in r_panels if p["naive_significant"]}
                        pair_comp[pair_key] = {
                            "primary_naive_significant_panels": sorted(pri_naive),
                            "reference_naive_significant_panels": sorted(ref_naive),
                            "primary_camera_significant_panels": sorted(pri_cam),
                            "reference_camera_significant_panels": sorted(ref_cam),
                            "camera_panel_jaccard": round(len(pri_cam & ref_cam) / max(len(pri_cam | ref_cam), 1), 4)
                            if (pri_cam or ref_cam) else 1.0,
                        }
                ref_comparison = {
                    "status": "computed",
                    "reference_label": reference_label or "secondary_reference",
                    "correlated_interaction_pairs": pair_comp,
                }
            else:
                ref_comparison = {"status": "insufficient_reference_genes"}
        else:
            ref_comparison = {"status": "missing_matching_contrasts_in_reference"}

    return {
        "schema": SAMPLE_COVARIANCE_VIF_BIFURCATION_SCHEMA,
        "engine_version": ATTENUATION_ENGINE_VERSION,
        "baseline_contrast_id": baseline_contrast_id,
        "arm_order": arm_ids,
        "shared_universe_gene_count": len(common_ids),
        "sample_covariance_context": {
            "dispersion_scale": expr_ctx["dispersion_scale"],
            "replicated_condition_count": res_ctx["replicated_condition_count"],
            "replicated_sample_count": res_ctx["replicated_sample_count"],
            "within_condition_df": res_ctx["within_condition_df"],
            "expressed_gene_count": res_ctx["expressed_gene_count"],
            "valid_variance_gene_count": res_ctx["valid_variance_gene_count"],
            "zero_variance_genes_excluded": res_ctx["zero_variance_genes_excluded"],
        },
        "thresholds": {
            "fdr_threshold": fdr_threshold,
            "absolute_log2_fold_change_threshold": absolute_log2_fold_change_threshold,
            "z_outlier_threshold": z_outlier_threshold,
            "min_global_mean": min_global_mean,
        },
        "partitions": partition_reports,
        "reference_comparison": ref_comparison,
        "summary": {
            "max_observed_vif_across_panels": round(max_vif_observed, 4),
            "camera_vif_surviving_event_count": len(surviving_camera_events),
            "coexpression_inflated_naive_only_event_count": len(inflated_naive_only_events),
            "surviving_camera_vif_events": surviving_camera_events,
            "coexpression_inflated_naive_only_events": inflated_naive_only_events,
            "welch_vs_deseq_proxy_baseline_all_significant": welch_vs_proxy_summary,
        },
        "limitations": [
            "Within-condition inter-gene residual correlation and VIF use sample-level normalized expression matrices across replicated conditions and assume approximate exchangeability across biological replicates.",
            "CAMERA competitive t-tests adjust panel variance for inter-gene correlation and overdispersed background residuals relative to an exploratory gene universe and do not perform mechanistic model calibration.",
            "Empirical Welch shared-control variance ratios reflect unshrunk sample replicate dispersion rather than DESeq2 moderated dispersion shrinking.",
        ],
        "calibration_gate": {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": "Sample-covariance VIF/CAMERA localization and Welch SE diagnostics are descriptive/auditing analyses without MQC/mtUPR parameter fitting.",
        },
        "scientific_scope": {
            "statistics_computed_by_medusa": False,
            "parameter_calibration_performed": False,
            "mechanistic_validation_claimed": False,
            "clinical_use_authorized": False,
        },
    }


RESIDUAL_BIFURCATION_SCHEMA = "medusa.transcriptomics.correlated_residual_bifurcation.v1"


def _benjamini_hochberg(pvalues: list[float]) -> list[float]:
    m = len(pvalues)
    if m == 0:
        return []
    order = sorted(range(m), key=lambda idx: float(pvalues[idx]))
    adjusted = [1.0] * m
    prev = 1.0
    for rank_rev, idx in enumerate(reversed(order), start=1):
        rank = m - rank_rev + 1
        val = min(prev, float(pvalues[idx]) * m / max(rank, 1))
        val = min(max(val, 0.0), 1.0)
        adjusted[idx] = val
        prev = val
    return adjusted


def _weighted_signal_i2(vals: np.ndarray, ses: np.ndarray) -> dict[str, Any]:
    n = int(vals.size)
    if n < 3:
        return {"gene_count": n, "cochran_q": None, "q_per_df": None, "i2_percent": None, "weak_signal_flag": True}
    w = 1.0 / np.maximum(ses ** 2, 1e-18)
    w_sum = float(np.sum(w))
    mu = float(np.sum(w * vals) / max(w_sum, 1e-18))
    q_val = float(np.sum(w * ((vals - mu) ** 2)))
    df = max(n - 1, 1)
    i2 = max(0.0, (q_val - df) / max(q_val, 1e-18)) * 100.0 if q_val > 0.0 else 0.0
    return {
        "gene_count": n,
        "weighted_mean": round(mu, 6),
        "cochran_q": round(q_val, 4),
        "q_per_df": round(q_val / df, 4),
        "i2_percent": round(i2, 2),
        "weak_signal_flag": bool(i2 < 25.0),
    }


def _match_gene_panel_memberships(
    *,
    gene_ids: list[str],
    row_lookup: dict[str, dict[str, Any]],
    panel_map: dict[str, dict[str, Any]],
) -> tuple[dict[str, list[int]], dict[str, list[str]]]:
    token_to_indices: dict[str, list[int]] = {}
    for idx, gid in enumerate(gene_ids):
        row_g = row_lookup.get(gid) or {}
        sym = str(row_g.get("gene_symbol") or row_g.get("symbol") or gid).strip().upper()
        gid_up = str(gid).strip().upper()
        token_to_indices.setdefault(gid_up, []).append(idx)
        if sym != gid_up:
            token_to_indices.setdefault(sym, []).append(idx)

    panel_indices: dict[str, list[int]] = {}
    gene_to_panels: dict[str, list[str]] = {gid: [] for gid in gene_ids}
    for pid, spec in sorted(panel_map.items()):
        matched_set: set[int] = set()
        for raw_gene in spec.get("genes", ()):
            tok = str(raw_gene).strip().upper()
            for idx in token_to_indices.get(tok, ()):
                matched_set.add(idx)
        if len(matched_set) >= 3:
            ordered_idx = sorted(matched_set)
            panel_indices[pid] = ordered_idx
            for idx in ordered_idx:
                gene_to_panels[gene_ids[idx]].append(pid)
    return panel_indices, gene_to_panels


def _analyze_correlated_residual_pair(
    *,
    x_label: str,
    y_label: str,
    gene_ids: list[str],
    x_rows: dict[str, dict[str, Any]],
    y_rows: dict[str, dict[str, Any]],
    ctrl_rows: dict[str, dict[str, Any]] | None,
    correlated_errors: bool,
    z_threshold: float,
    top_drivers_limit: int,
    panel_map: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    n = len(gene_ids)
    if n < 6:
        return {"x_arm": x_label, "y_arm": y_label, "gene_count": n, "status": "insufficient_genes"}

    sx_arr, ok_x = _extract_valid_lfcse(x_rows, gene_ids)
    sy_arr, ok_y = _extract_valid_lfcse(y_rows, gene_ids)
    if not ok_x or not ok_y or sx_arr is None or sy_arr is None:
        return {"x_arm": x_label, "y_arm": y_label, "gene_count": n, "status": "missing_lfcse"}

    x = np.asarray([float(x_rows[gid]["log2FoldChange"]) for gid in gene_ids], dtype=float)
    y = np.asarray([float(y_rows[gid]["log2FoldChange"]) for gid in gene_ids], dtype=float)
    if correlated_errors and ctrl_rows is not None:
        sc_arr, ok_c = _extract_valid_lfcse(ctrl_rows, gene_ids)
        if not ok_c or sc_arr is None:
            return {"x_arm": x_label, "y_arm": y_label, "gene_count": n, "status": "missing_control_lfcse"}
        r_raw = np.minimum(0.95, (sc_arr ** 2) / np.maximum(sx_arr * sy_arr, 1e-18))
    else:
        r_raw = np.zeros(n, dtype=float)
    r = _validate_york_correlation(x, r_raw)

    fe_aff = _york_affine_fit(x, y, sx_arr, sy_arr, r)
    fe_org = _york_origin_fit(x, y, sx_arr, sy_arr, r)
    alpha = float(fe_aff["intercept"])
    beta = float(fe_aff["slope"])
    v_meas = np.maximum(sy_arr ** 2 + (beta ** 2) * (sx_arr ** 2) - 2.0 * beta * r * sx_arr * sy_arr, 1e-18)
    z_vec = (y - alpha - beta * x) / np.sqrt(v_meas)
    q_vec = z_vec ** 2
    q_total = float(np.sum(q_vec))

    # Fixed-effects vertical DL excess dispersion + reciprocal-symmetric isotropic RE York fit
    w_fe = 1.0 / v_meas
    s1 = float(np.sum(w_fe))
    s2 = float(np.sum(w_fe ** 2))
    c_dl = max(s1 - s2 / max(s1, 1e-18), 1e-18)
    df = max(n - 2, 1)
    tau2_vert = max(0.0, (float(fe_aff["cochran_q"]) - df) / c_dl)
    tau2_iso = tau2_vert / max(1.0 + beta ** 2, 1e-18)
    re_aff = dict(fe_aff)
    b_re = beta
    for _ in range(5):
        if tau2_iso <= 1e-15:
            tau2_iso = 0.0
            re_aff = dict(fe_aff)
            b_re = beta
            break
        sx_re = np.sqrt(sx_arr ** 2 + tau2_iso)
        sy_re = np.sqrt(sy_arr ** 2 + tau2_iso)
        r_re = _validate_york_correlation(x, r * (sx_arr * sy_arr) / np.maximum(sx_re * sy_re, 1e-18))
        re_aff = _york_affine_fit(x, y, sx_re, sy_re, r_re)
        b_re = float(re_aff["slope"])
        a_re = float(re_aff["intercept"])
        v0 = np.maximum(sy_arr ** 2 + (b_re ** 2) * (sx_arr ** 2) - 2.0 * b_re * r * sx_arr * sy_arr, 1e-18)
        w0 = 1.0 / v0
        q0 = float(np.sum(w0 * ((y - a_re - b_re * x) ** 2)))
        c0 = max(float(np.sum(w0)) - float(np.sum(w0 ** 2)) / max(float(np.sum(w0)), 1e-18), 1e-18)
        tau2_iso = max(0.0, (q0 - df) / (c0 * max(1.0 + b_re ** 2, 1e-18)))

    if tau2_iso > 0.0:
        sx_re = np.sqrt(sx_arr ** 2 + tau2_iso)
        sy_re = np.sqrt(sy_arr ** 2 + tau2_iso)
        r_re = _validate_york_correlation(x, r * (sx_arr * sy_arr) / np.maximum(sx_re * sy_re, 1e-18))
        re_aff = _york_affine_fit(x, y, sx_re, sy_re, r_re)
    else:
        re_aff = dict(fe_aff)

    # Trimming audits: threshold outliers and top-5% |z_i|
    keep_thresh = np.abs(z_vec) < float(z_threshold)
    n_outliers_thresh = int(np.sum(~keep_thresh))
    thresh_summary: dict[str, Any] = {
        "z_threshold": float(z_threshold),
        "outlier_count": n_outliers_thresh,
        "retained_count": int(np.sum(keep_thresh)),
        "trimmed_status": "no_outliers_above_threshold",
        "trimmed_i2_percent": round(float(fe_aff["i2_percent"]), 2),
        "trimmed_q_per_df": round(float(fe_aff["q_per_df"]), 4),
        "trimmed_slope": round(beta, 6),
        "trimmed_intercept": round(alpha, 6),
        "fraction_q_explained_by_outliers": 0.0,
    }
    if n_outliers_thresh >= 1 and int(np.sum(keep_thresh)) >= max(6, n // 2):
        t_fit = _york_affine_fit(x[keep_thresh], y[keep_thresh], sx_arr[keep_thresh], sy_arr[keep_thresh], r[keep_thresh])
        q_drop = max(0.0, 1.0 - float(t_fit["cochran_q"]) / max(float(fe_aff["cochran_q"]), 1e-18))
        thresh_summary.update({
            "trimmed_status": "computed",
            "trimmed_i2_percent": round(float(t_fit["i2_percent"]), 2),
            "trimmed_q_per_df": round(float(t_fit["q_per_df"]), 4),
            "trimmed_slope": round(float(t_fit["slope"]), 6),
            "trimmed_intercept": round(float(t_fit["intercept"]), 6),
            "fraction_q_explained_by_outliers": round(q_drop, 6),
        })

    k_top5 = max(1, int(round(0.05 * n)))
    top5_summary: dict[str, Any] = {"trimmed_count": k_top5, "trimmed_status": "insufficient_sample_size"}
    if n >= 20 and (n - k_top5) >= 6:
        keep_top5 = np.argsort(np.abs(z_vec))[:-k_top5]
        t5 = _york_affine_fit(x[keep_top5], y[keep_top5], sx_arr[keep_top5], sy_arr[keep_top5], r[keep_top5])
        v5 = np.maximum(sy_arr[keep_top5] ** 2 + (float(t5["slope"]) ** 2) * (sx_arr[keep_top5] ** 2) - 2.0 * float(t5["slope"]) * r[keep_top5] * sx_arr[keep_top5] * sy_arr[keep_top5], 1e-18)
        w5 = 1.0 / v5
        c5 = max(float(np.sum(w5)) - float(np.sum(w5 ** 2)) / max(float(np.sum(w5)), 1e-18), 1e-18)
        tau2_5 = max(0.0, (float(t5["cochran_q"]) - max(int(keep_top5.size) - 2, 1)) / c5)
        top5_summary = {
            "trimmed_count": k_top5,
            "retained_count": int(keep_top5.size),
            "trimmed_status": "computed",
            "trimmed_i2_percent": round(float(t5["i2_percent"]), 2),
            "trimmed_q_per_df": round(float(t5["q_per_df"]), 4),
            "trimmed_slope": round(float(t5["slope"]), 6),
            "trimmed_intercept": round(float(t5["intercept"]), 6),
            "trimmed_excess_tau2_vert": round(tau2_5, 6),
            "fraction_q_explained_by_top5pct": round(max(0.0, 1.0 - float(t5["cochran_q"]) / max(float(fe_aff["cochran_q"]), 1e-18)), 6),
        }

    fe_i2 = float(fe_aff["i2_percent"])
    t_i2 = float(thresh_summary["trimmed_i2_percent"])
    t5_i2 = top5_summary.get("trimmed_i2_percent")
    t5_drop = float(top5_summary.get("fraction_q_explained_by_top5pct", 0.0))
    if fe_i2 < 20.0:
        regime = "homogeneous_no_excess_bifurcation"
    elif (n_outliers_thresh >= 1 and t_i2 < 20.0 and float(thresh_summary["fraction_q_explained_by_outliers"]) >= 0.40) or (
        t5_i2 is not None and float(t5_i2) < 20.0 and t5_drop >= 0.45
    ):
        regime = "outlier_driven_residual"
    elif t5_i2 is not None and float(t5_i2) >= 25.0:
        regime = "diffuse_polygenic_bifurcation"
    else:
        regime = "mixed_outlier_and_bifurcation"

    x_sig = _weighted_signal_i2(x, sx_arr)
    y_sig = _weighted_signal_i2(y, sy_arr)
    panel_indices, gene_to_panels = _match_gene_panel_memberships(gene_ids=gene_ids, row_lookup=x_rows, panel_map=panel_map)

    top_order = np.argsort(np.abs(z_vec))[::-1][:top_drivers_limit]
    top_drivers = [
        {
            "gene_id": gene_ids[int(idx)],
            "symbol": str(x_rows[gene_ids[int(idx)]].get("gene_symbol") or x_rows[gene_ids[int(idx)]].get("symbol") or gene_ids[int(idx)]),
            "x_lfc": round(float(x[int(idx)]), 6),
            "y_lfc": round(float(y[int(idx)]), 6),
            "x_se": round(float(sx_arr[int(idx)]), 6),
            "y_se": round(float(sy_arr[int(idx)]), 6),
            "r_i": round(float(r[int(idx)]), 6),
            "standardized_residual_z": round(float(z_vec[int(idx)]), 4),
            "q_contribution": round(float(q_vec[int(idx)]), 4),
            "q_share_percent": round(float(q_vec[int(idx)] / max(q_total, 1e-18)) * 100.0, 2),
            "matched_panels": gene_to_panels.get(gene_ids[int(idx)], []),
        }
        for idx in top_order
    ]

    raw_panel_rows: list[dict[str, Any]] = []
    pvals_panel: list[float] = []
    for pid, idxs in panel_indices.items():
        z_p = z_vec[idxs]
        q_p = q_vec[idxs]
        m_p = len(idxs)
        mean_z = float(np.mean(z_p))
        loc_z = math.sqrt(m_p) * mean_z
        p_val = float(math.erfc(abs(loc_z) / math.sqrt(2.0)))
        sum_q_p = float(np.sum(q_p))
        local_i2 = max(0.0, (sum_q_p - m_p) / max(sum_q_p, 1e-18)) * 100.0
        top_local = sorted(idxs, key=lambda i: abs(float(z_vec[i])), reverse=True)[:3]
        raw_panel_rows.append({
            "panel_id": pid,
            "panel_source": str((panel_map.get(pid) or {}).get("panel_source", "custom")),
            "matched_gene_count": m_p,
            "mean_standardized_residual_z": round(mean_z, 4),
            "median_standardized_residual_z": round(float(np.median(z_p)), 4),
            "localization_z_score": round(loc_z, 4),
            "localization_p_two_sided": round(p_val, 10),
            "mean_q_per_gene": round(float(np.mean(q_p)), 4),
            "panel_local_i2_percent": round(local_i2, 2),
            "fraction_abs_z_ge_2": round(float(np.mean(np.abs(z_p) >= 2.0)), 4),
            "positive_residual_fraction": round(float(np.mean(z_p > 0.0)), 4),
            "top_panel_genes": [
                {
                    "gene_id": gene_ids[i],
                    "symbol": str(x_rows[gene_ids[i]].get("gene_symbol") or x_rows[gene_ids[i]].get("symbol") or gene_ids[i]),
                    "standardized_residual_z": round(float(z_vec[i]), 4),
                }
                for i in top_local
            ],
        })
        pvals_panel.append(p_val)

    bh_qvals = _benjamini_hochberg(pvals_panel)
    for row_p, q_bh in zip(raw_panel_rows, bh_qvals):
        row_p["localization_padj_bh"] = round(q_bh, 10)
    raw_panel_rows.sort(key=lambda item: (-abs(float(item["localization_z_score"])), -float(item["mean_q_per_gene"]), item["panel_id"]))

    return {
        "x_arm": x_label,
        "y_arm": y_label,
        "gene_count": n,
        "correlated_errors": correlated_errors,
        "status": "computed",
        "r_median": round(float(np.median(r)), 6),
        "x_signal_diagnostics": x_sig,
        "y_signal_diagnostics": y_sig,
        "weak_x_instrument_slope_instability": bool(x_sig["weak_signal_flag"]),
        "fixed_effects_york": {
            "affine_intercept": round(alpha, 6),
            "affine_intercept_se": round(float(fe_aff["intercept_se"]), 6),
            "intercept_z": round(float(fe_aff["intercept_z"]), 4),
            "affine_slope": round(beta, 6),
            "affine_slope_se": round(float(fe_aff["slope_se"]), 6),
            "affine_cochran_q": round(float(fe_aff["cochran_q"]), 4),
            "affine_q_per_df": round(float(fe_aff["q_per_df"]), 4),
            "affine_i2_percent": round(fe_i2, 2),
            "origin_slope": round(float(fe_org["slope"]), 6),
            "origin_i2_percent": round(float(fe_org["i2_percent"]), 2),
        },
        "random_effects_dl_york": {
            "excess_tau2_vert": round(tau2_vert, 6),
            "excess_sigma_vert": round(math.sqrt(tau2_vert), 6),
            "excess_tau2_iso": round(tau2_iso, 6),
            "excess_sigma_iso": round(math.sqrt(tau2_iso), 6),
            "re_affine_intercept": round(float(re_aff["intercept"]), 6),
            "re_affine_intercept_se": round(float(re_aff["intercept_se"]), 6),
            "re_intercept_z": round(float(re_aff["intercept_z"]), 4),
            "re_affine_slope": round(float(re_aff["slope"]), 6),
            "re_affine_slope_se": round(float(re_aff["slope_se"]), 6),
            "re_q_per_df": round(float(re_aff["q_per_df"]), 4),
            "re_i2_percent": round(float(re_aff["i2_percent"]), 2),
            "se_inflation_re_over_fe_slope": round(float(re_aff["slope_se"]) / max(float(fe_aff["slope_se"]), 1e-12), 4),
            "se_inflation_re_over_fe_intercept": round(float(re_aff["intercept_se"]) / max(float(fe_aff["intercept_se"]), 1e-12), 4),
        },
        "residual_distribution": {
            "fraction_abs_z_ge_2": round(float(np.mean(np.abs(z_vec) >= 2.0)), 4),
            "count_abs_z_ge_threshold": n_outliers_thresh,
            "max_abs_z": round(float(np.max(np.abs(z_vec))), 4),
            "median_abs_z": round(float(np.median(np.abs(z_vec))), 4),
            "iqr_z": round(float(np.percentile(z_vec, 75) - np.percentile(z_vec, 25)), 4),
        },
        "outlier_trimming": {
            "threshold_trim": thresh_summary,
            "top5pct_trim": top5_summary,
        },
        "residual_regime": regime,
        "top_residual_drivers": top_drivers,
        "panel_residual_localization": raw_panel_rows,
        "_internal_z_by_gene": {gid: float(z_vec[i]) for i, gid in enumerate(gene_ids)},
    }


def _partition_baseline_genes_for_arms(
    *,
    rows_by_contrast: dict[str, dict[str, dict[str, Any]]],
    baseline_contrast_id: str,
    required_contrasts: list[str],
    fdr_threshold: float,
    lfc_threshold: float,
) -> tuple[dict[str, list[str]], list[str]]:
    base_rows = rows_by_contrast[baseline_contrast_id]
    common_ids = sorted(
        gid
        for gid, brow in base_rows.items()
        if brow.get("log2FoldChange") is not None
        and math.isfinite(float(brow["log2FoldChange"]))
        and brow.get("lfcSE") is not None
        and float(brow["lfcSE"]) > 0.0
        and all(
            rows_by_contrast[cid].get(gid, {}).get("log2FoldChange") is not None
            and math.isfinite(float(rows_by_contrast[cid][gid]["log2FoldChange"]))
            and rows_by_contrast[cid][gid].get("lfcSE") is not None
            and float(rows_by_contrast[cid][gid]["lfcSE"]) > 0.0
            for cid in required_contrasts
        )
    )
    sig_ids = [gid for gid in common_ids if _row_significant(base_rows[gid], fdr_threshold, lfc_threshold)]
    up_ids = [gid for gid in sig_ids if float(base_rows[gid]["log2FoldChange"]) > 0.0]
    down_ids = [gid for gid in sig_ids if float(base_rows[gid]["log2FoldChange"]) < 0.0]
    partitions = {
        "baseline_all_significant": sig_ids,
        "baseline_stress_induced_up": up_ids,
        "baseline_stress_repressed_down": down_ids,
    }
    if len(sig_ids) >= 16:
        sorted_mag = sorted(sig_ids, key=lambda gid: abs(float(base_rows[gid]["log2FoldChange"])))
        q_edges = np.linspace(0, len(sorted_mag), 5, dtype=int)
        for qi, label in enumerate(
            ("baseline_abs_lfc_q1_smallest", "baseline_abs_lfc_q2", "baseline_abs_lfc_q3", "baseline_abs_lfc_q4_largest")
        ):
            partitions[label] = sorted_mag[int(q_edges[qi]) : int(q_edges[qi + 1])]
    return partitions, common_ids


def _normalize_contrast_gene_maps(rows_by_contrast: dict[str, Any]) -> dict[str, dict[str, dict[str, Any]]]:
    """Normalize rows_by_contrast entries from API list[dict] or mapping dict[gene_id, row]."""
    normalized: dict[str, dict[str, dict[str, Any]]] = {}
    for cid, entries in rows_by_contrast.items():
        if isinstance(entries, dict):
            normalized[str(cid)] = dict(entries)
        elif isinstance(entries, list):
            normalized[str(cid)] = {str(row["gene_id"]): row for row in entries if isinstance(row, dict) and row.get("gene_id") is not None}
    return normalized


def evaluate_correlated_residual_bifurcation_audit(
    *,
    differential_report: dict[str, Any],
    baseline_contrast_id: str,
    arms: list[dict[str, Any]],
    fdr_threshold: float = 0.05,
    absolute_log2_fold_change_threshold: float = 0.0,
    z_outlier_threshold: float = 3.0,
    top_drivers_limit: int = 15,
    gene_panels: dict[str, dict[str, Any]] | None = None,
    reference_differential_report: dict[str, Any] | None = None,
    reference_label: str | None = None,
) -> dict[str, Any]:
    """Decompose excess EIV heterogeneity into outlier-driven vs polygenic bifurcation and localize residual modules."""
    if not (0.0 < fdr_threshold < 1.0):
        raise ValueError("fdr_threshold must lie within (0, 1)")
    if absolute_log2_fold_change_threshold < 0.0:
        raise ValueError("absolute_log2_fold_change_threshold must be non-negative")
    if not (1.5 <= z_outlier_threshold <= 10.0):
        raise ValueError("z_outlier_threshold must lie within [1.5, 10.0]")
    if not (3 <= top_drivers_limit <= 50):
        raise ValueError("top_drivers_limit must lie within [3, 50]")

    rows_by_contrast = _normalize_contrast_gene_maps(differential_report.get("rows_by_contrast") or {})
    if baseline_contrast_id not in rows_by_contrast:
        raise ValueError(f"Unknown baseline_contrast_id: {baseline_contrast_id}")
    if len(arms) < 2:
        raise ValueError("At least two perturbation arms are required")

    arm_ids: list[str] = []
    int_tables: dict[str, dict[str, dict[str, Any]]] = {}
    pert_tables: dict[str, dict[str, dict[str, Any]]] = {}
    req_contrasts: list[str] = []
    for arm in arms:
        aid = str(arm["arm_id"])
        icid = str(arm["interaction_contrast_id"])
        if icid not in rows_by_contrast:
            raise ValueError(f"Unknown interaction_contrast_id '{icid}' for arm '{aid}'")
        arm_ids.append(aid)
        int_tables[aid] = rows_by_contrast[icid]
        req_contrasts.append(icid)
        pcid = arm.get("perturbed_stress_contrast_id") or arm.get("perturbed_contrast_id")
        if pcid:
            if str(pcid) not in rows_by_contrast:
                raise ValueError(f"Unknown perturbed_stress_contrast_id '{pcid}' for arm '{aid}'")
            pert_tables[aid] = rows_by_contrast[str(pcid)]
            req_contrasts.append(str(pcid))

    base_rows = rows_by_contrast[baseline_contrast_id]
    panel_map = gene_panels or {pid: {**spec, "panel_source": "builtin_candidate_signature"} for pid, spec in SIGNATURES.items()}
    partitions, common_ids = _partition_baseline_genes_for_arms(
        rows_by_contrast=rows_by_contrast,
        baseline_contrast_id=baseline_contrast_id,
        required_contrasts=req_contrasts,
        fdr_threshold=fdr_threshold,
        lfc_threshold=absolute_log2_fold_change_threshold,
    )
    if len(partitions["baseline_all_significant"]) < 6:
        raise ValueError("Fewer than 6 baseline-significant genes share valid log2FC and lfcSE across declared contrasts")

    disjoint_arms = [aid for aid in arm_ids if aid in pert_tables]
    partition_reports: dict[str, dict[str, Any]] = {}
    diffuse_findings: list[dict[str, Any]] = []
    outlier_findings: list[dict[str, Any]] = []
    weak_instrument_warnings: list[dict[str, Any]] = []
    internal_z_lookup: dict[tuple[str, str, str], dict[str, float]] = {}

    for part_id, gene_ids in partitions.items():
        if len(gene_ids) < 6:
            continue
        corr_pairs: dict[str, dict[str, Any]] = {}
        for x_arm in arm_ids:
            for y_arm in arm_ids:
                if x_arm == y_arm:
                    continue
                key = f"{y_arm}__on__{x_arm}"
                res = _analyze_correlated_residual_pair(
                    x_label=x_arm,
                    y_label=y_arm,
                    gene_ids=gene_ids,
                    x_rows=int_tables[x_arm],
                    y_rows=int_tables[y_arm],
                    ctrl_rows=base_rows,
                    correlated_errors=True,
                    z_threshold=z_outlier_threshold,
                    top_drivers_limit=top_drivers_limit,
                    panel_map=panel_map,
                )
                internal_z_lookup[(part_id, "correlated_interaction_eiv", key)] = res.pop("_internal_z_by_gene", {})
                corr_pairs[key] = res
                if res.get("status") == "computed":
                    item = {
                        "partition_id": part_id,
                        "regime_domain": "correlated_interaction_eiv",
                        "pair_id": key,
                        "fe_i2_percent": res["fixed_effects_york"]["affine_i2_percent"],
                        "top5pct_trimmed_i2_percent": res["outlier_trimming"]["top5pct_trim"].get("trimmed_i2_percent"),
                        "excess_sigma_iso": res["random_effects_dl_york"]["excess_sigma_iso"],
                        "residual_regime": res["residual_regime"],
                    }
                    if res["residual_regime"] == "diffuse_polygenic_bifurcation":
                        diffuse_findings.append(item)
                    elif res["residual_regime"] == "outlier_driven_residual":
                        outlier_findings.append(item)
                    if res.get("weak_x_instrument_slope_instability"):
                        weak_instrument_warnings.append({
                            "partition_id": part_id,
                            "regime_domain": "correlated_interaction_eiv",
                            "pair_id": key,
                            "x_i2_signal_percent": res["x_signal_diagnostics"]["i2_percent"],
                        })

        disjoint_pairs: dict[str, dict[str, Any]] = {}
        if len(disjoint_arms) >= 2:
            for x_arm in disjoint_arms:
                for y_arm in disjoint_arms:
                    if x_arm == y_arm:
                        continue
                    key = f"{y_arm}_stress__on__{x_arm}_stress"
                    res = _analyze_correlated_residual_pair(
                        x_label=f"{x_arm}_stress",
                        y_label=f"{y_arm}_stress",
                        gene_ids=gene_ids,
                        x_rows=pert_tables[x_arm],
                        y_rows=pert_tables[y_arm],
                        ctrl_rows=None,
                        correlated_errors=False,
                        z_threshold=z_outlier_threshold,
                        top_drivers_limit=top_drivers_limit,
                        panel_map=panel_map,
                    )
                    internal_z_lookup[(part_id, "disjoint_pairwise_arms", key)] = res.pop("_internal_z_by_gene", {})
                    disjoint_pairs[key] = res
                    if res.get("status") == "computed":
                        item = {
                            "partition_id": part_id,
                            "regime_domain": "disjoint_pairwise_arms",
                            "pair_id": key,
                            "fe_i2_percent": res["fixed_effects_york"]["affine_i2_percent"],
                            "top5pct_trimmed_i2_percent": res["outlier_trimming"]["top5pct_trim"].get("trimmed_i2_percent"),
                            "excess_sigma_iso": res["random_effects_dl_york"]["excess_sigma_iso"],
                            "residual_regime": res["residual_regime"],
                        }
                        if res["residual_regime"] == "diffuse_polygenic_bifurcation":
                            diffuse_findings.append(item)
                        elif res["residual_regime"] == "outlier_driven_residual":
                            outlier_findings.append(item)
                        if res.get("weak_x_instrument_slope_instability"):
                            weak_instrument_warnings.append({
                                "partition_id": part_id,
                                "regime_domain": "disjoint_pairwise_arms",
                                "pair_id": key,
                                "x_i2_signal_percent": res["x_signal_diagnostics"]["i2_percent"],
                            })

        partition_reports[part_id] = {
            "partition_id": part_id,
            "gene_count": len(gene_ids),
            "correlated_interaction_eiv": corr_pairs,
            "disjoint_pairwise_arms": disjoint_pairs,
        }

    ref_comparison: dict[str, Any] = {"status": "not_requested"}
    if reference_differential_report is not None:
        ref_rows = _normalize_contrast_gene_maps(reference_differential_report.get("rows_by_contrast") or {})
        if baseline_contrast_id in ref_rows and all(c in ref_rows for c in req_contrasts):
            ref_parts, _ = _partition_baseline_genes_for_arms(
                rows_by_contrast=ref_rows,
                baseline_contrast_id=baseline_contrast_id,
                required_contrasts=req_contrasts,
                fdr_threshold=fdr_threshold,
                lfc_threshold=absolute_log2_fold_change_threshold,
            )
            pair_diffs: dict[str, Any] = {}
            part_id = "baseline_all_significant"
            if part_id in partition_reports and len(ref_parts.get(part_id, [])) >= 6:
                ref_base = ref_rows[baseline_contrast_id]
                for x_arm in arm_ids:
                    for y_arm in arm_ids:
                        if x_arm == y_arm:
                            continue
                        key = f"{y_arm}__on__{x_arm}"
                        r_res = _analyze_correlated_residual_pair(
                            x_label=x_arm,
                            y_label=y_arm,
                            gene_ids=ref_parts[part_id],
                            x_rows=ref_rows[str(next(a["interaction_contrast_id"] for a in arms if a["arm_id"] == x_arm))],
                            y_rows=ref_rows[str(next(a["interaction_contrast_id"] for a in arms if a["arm_id"] == y_arm))],
                            ctrl_rows=ref_base,
                            correlated_errors=True,
                            z_threshold=z_outlier_threshold,
                            top_drivers_limit=top_drivers_limit,
                            panel_map=panel_map,
                        )
                        ref_z_map = r_res.pop("_internal_z_by_gene", {})
                        pri_z_map = internal_z_lookup.get((part_id, "correlated_interaction_eiv", key), {})
                        shared_g = sorted(set(pri_z_map) & set(ref_z_map))
                        sp = _safe_spearman([pri_z_map[g] for g in shared_g], [ref_z_map[g] for g in shared_g])
                        pri_top = {d["gene_id"] for d in partition_reports[part_id]["correlated_interaction_eiv"][key]["top_residual_drivers"]}
                        ref_top = {d["gene_id"] for d in r_res.get("top_residual_drivers", [])}
                        union_sz = len(pri_top | ref_top)
                        pair_diffs[key] = {
                            "primary_fe_i2_percent": partition_reports[part_id]["correlated_interaction_eiv"][key]["fixed_effects_york"]["affine_i2_percent"],
                            "reference_fe_i2_percent": r_res["fixed_effects_york"]["affine_i2_percent"],
                            "primary_excess_sigma_iso": partition_reports[part_id]["correlated_interaction_eiv"][key]["random_effects_dl_york"]["excess_sigma_iso"],
                            "reference_excess_sigma_iso": r_res["random_effects_dl_york"]["excess_sigma_iso"],
                            "standardized_residual_spearman_rho": sp.get("rho"),
                            "top_driver_jaccard": round(len(pri_top & ref_top) / max(union_sz, 1), 4),
                            "reference_residual_regime": r_res.get("residual_regime"),
                        }
            ref_comparison = {
                "status": "computed",
                "reference_label": reference_label or "secondary_reference",
                "baseline_all_significant_gene_count": len(ref_parts.get("baseline_all_significant", [])),
                "correlated_interaction_pairs": pair_diffs,
            }
        else:
            ref_comparison = {"status": "missing_matching_contrasts_in_reference"}

    return {
        "schema": RESIDUAL_BIFURCATION_SCHEMA,
        "engine_version": ATTENUATION_ENGINE_VERSION,
        "baseline_contrast_id": baseline_contrast_id,
        "arm_order": arm_ids,
        "shared_universe_gene_count": len(common_ids),
        "thresholds": {
            "fdr_threshold": fdr_threshold,
            "absolute_log2_fold_change_threshold": absolute_log2_fold_change_threshold,
            "z_outlier_threshold": z_outlier_threshold,
            "top_drivers_limit": top_drivers_limit,
        },
        "partitions": partition_reports,
        "reference_comparison": ref_comparison,
        "summary": {
            "diffuse_polygenic_bifurcation_pairs": diffuse_findings,
            "outlier_driven_residual_pairs": outlier_findings,
            "weak_x_instrument_slope_warnings": weak_instrument_warnings,
        },
        "limitations": [
            "Isotropic correlated DerSimonian-Laird tau^2 quantifies excess biological dispersion around a reciprocal-symmetric York linear backbone and is strictly descriptive.",
            "Shared-control interaction correlation r_i = min(0.95, lfcSE_ctrl^2 / (lfcSE_x * lfcSE_y)) is a diagonal-variance proxy rather than the exact DESeq2 GLM residual covariance matrix.",
            "Panel residual localization scores (sqrt(m)*mean_z and BH q-values) depend on gene-level independence approximations and serve as exploratory stratification only.",
        ],
        "calibration_gate": {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": "Residual bifurcation, random-effects DL-EIV, and panel localization analyze imported DE tables without parameter fitting.",
        },
        "scientific_scope": {
            "statistics_computed_by_medusa": False,
            "parameter_calibration_performed": False,
            "mechanistic_validation_claimed": False,
            "clinical_use_authorized": False,
        },
    }


SAMPLE_COVARIANCE_VIF_BIFURCATION_SCHEMA = "medusa.transcriptomics.sample_covariance_vif_bifurcation.v1"


def _build_within_condition_residual_unit_matrix(*, expr_ctx: dict[str, Any]) -> dict[str, Any]:
    """Build pooled within-condition normalized residual vectors and replicate variances per gene."""
    by_condition: dict[str, list[dict[str, Any]]] = expr_ctx["by_condition"]
    filtered_mat: np.ndarray = expr_ctx["filtered_mat"]
    expressed_gene_ids: list[str] = expr_ctx["expressed_gene_ids"]
    sample_col_idx: dict[str, int] = expr_ctx["sample_col_idx"]

    replicated_conds = [cond for cond in expr_ctx["sorted_conditions"] if len(by_condition[cond]) >= 2]
    if not replicated_conds:
        raise ValueError("Expression matrix requires at least one condition with >= 2 replicates for residual covariance")

    residual_blocks: list[np.ndarray] = []
    cond_stats: dict[str, dict[str, Any]] = {}
    total_samples = 0
    for cond in replicated_conds:
        cols = [sample_col_idx[str(s["sample_id"])] for s in by_condition[cond]]
        n_c = len(cols)
        block = filtered_mat[:, cols]
        means = np.mean(block, axis=1, keepdims=True)
        residual_blocks.append(block - means)
        var_vec = np.var(block, axis=1, ddof=1)
        cond_stats[cond] = {"n": n_c, "var": var_vec}
        total_samples += n_c

    df_res = total_samples - len(replicated_conds)
    if df_res < 2:
        raise ValueError("Pooled within-condition residual degrees of freedom must be >= 2")

    res_mat = np.hstack(residual_blocks)
    norms = np.linalg.norm(res_mat, axis=1)
    valid_mask = np.isfinite(norms) & (norms > 1e-12)
    valid_indices = np.flatnonzero(valid_mask)
    if valid_indices.size < 6:
        raise ValueError("Fewer than 6 genes exhibit non-zero within-condition expression variance")

    u_unit = res_mat[valid_indices, :] / norms[valid_indices, None]
    gene_to_unit_row = {expressed_gene_ids[int(g_idx)]: int(u_row) for u_row, g_idx in enumerate(valid_indices)}
    gene_to_full_row = {gid: int(idx) for idx, gid in enumerate(expressed_gene_ids)}
    return {
        "replicated_conditions": replicated_conds,
        "replicated_condition_count": len(replicated_conds),
        "replicated_sample_count": total_samples,
        "within_condition_df": df_res,
        "expressed_gene_count": len(expressed_gene_ids),
        "valid_variance_gene_count": int(valid_indices.size),
        "zero_variance_genes_excluded": int(len(expressed_gene_ids) - int(valid_indices.size)),
        "u_unit": u_unit,
        "gene_to_unit_row": gene_to_unit_row,
        "gene_to_full_row": gene_to_full_row,
        "cond_stats": cond_stats,
    }


def _compute_panel_vif_and_camera(
    *,
    gene_ids: list[str],
    z_by_gene: dict[str, float],
    row_lookup: dict[str, dict[str, Any]],
    panel_map: dict[str, dict[str, Any]],
    res_ctx: dict[str, Any],
    fdr_threshold: float,
) -> list[dict[str, Any]]:
    """Compute exact O(m*N) inter-gene VIF and CAMERA competitive statistics for residual localization panels."""
    valid_gene_ids = [gid for gid in gene_ids if gid in z_by_gene]
    n = len(valid_gene_ids)
    if n < 6:
        return []
    z_vec = np.asarray([float(z_by_gene[gid]) for gid in valid_gene_ids], dtype=float)
    panel_indices, _ = _match_gene_panel_memberships(gene_ids=valid_gene_ids, row_lookup=row_lookup, panel_map=panel_map)
    if not panel_indices:
        return []

    u_unit: np.ndarray = res_ctx["u_unit"]
    gene_to_unit_row: dict[str, int] = res_ctx["gene_to_unit_row"]
    df_res = int(res_ctx["within_condition_df"])
    all_idx_set = set(range(n))

    rows: list[dict[str, Any]] = []
    p_naive: list[float] = []
    p_vif_self: list[float] = []
    p_camera: list[float] = []
    for pid, idxs in panel_indices.items():
        m = len(idxs)
        z_p = z_vec[idxs]
        mean_p = float(np.mean(z_p))
        naive_z = math.sqrt(m) * mean_p
        naive_p = float(math.erfc(abs(naive_z) / math.sqrt(2.0)))

        unit_rows = [gene_to_unit_row[valid_gene_ids[i]] for i in idxs if valid_gene_ids[i] in gene_to_unit_row]
        m_corr = len(unit_rows)
        if m_corr >= 2:
            u_sum = np.sum(u_unit[unit_rows, :], axis=0)
            vif_raw = float(np.dot(u_sum, u_sum)) / float(m_corr)
            mean_rho = (vif_raw - 1.0) / float(m_corr - 1)
            vif_eff = max(1.0, vif_raw)
        else:
            vif_raw = 1.0
            mean_rho = 0.0
            vif_eff = 1.0

        vif_self_z = naive_z / math.sqrt(vif_eff)
        vif_self_p = float(math.erfc(abs(vif_self_z) / math.sqrt(2.0)))

        comp_idxs = sorted(all_idx_set - set(idxs))
        if len(comp_idxs) >= 2:
            z_c = z_vec[comp_idxs]
            mean_c = float(np.mean(z_c))
            ss_p = float(np.sum((z_p - mean_p) ** 2))
            ss_c = float(np.sum((z_c - mean_c) ** 2))
            s_pooled = math.sqrt(max((ss_p + ss_c) / float(max(n - 2, 1)), 1e-12))
            se_cam = s_pooled * math.sqrt((vif_eff / float(m)) + (1.0 / float(len(comp_idxs))))
            camera_t = (mean_p - mean_c) / max(se_cam, 1e-12)
            camera_p = float(2.0 * student_t.sf(abs(camera_t), df=df_res))
        else:
            s_pooled = None
            camera_t = None
            camera_p = 1.0

        rows.append({
            "panel_id": pid,
            "panel_source": str((panel_map.get(pid) or {}).get("panel_source", "custom")),
            "matched_gene_count": m,
            "expression_matched_gene_count": m_corr,
            "mean_standardized_residual_z": round(mean_p, 4),
            "mean_intergene_correlation": round(mean_rho, 6),
            "variance_inflation_factor_raw": round(vif_raw, 4),
            "variance_inflation_factor_effective": round(vif_eff, 4),
            "naive_z_score": round(naive_z, 4),
            "naive_p_two_sided": round(naive_p, 10),
            "vif_self_contained_z_score": round(vif_self_z, 4),
            "vif_self_contained_p_two_sided": round(vif_self_p, 10),
            "pooled_within_partition_sd": (round(s_pooled, 4) if s_pooled is not None else None),
            "camera_t_stat": (round(camera_t, 4) if camera_t is not None else None),
            "camera_df": df_res,
            "camera_p_two_sided": round(camera_p, 10),
        })
        p_naive.append(naive_p)
        p_vif_self.append(vif_self_p)
        p_camera.append(camera_p)

    q_naive = _benjamini_hochberg(p_naive)
    q_vif_self = _benjamini_hochberg(p_vif_self)
    q_camera = _benjamini_hochberg(p_camera)
    for row, qn, qv, qc in zip(rows, q_naive, q_vif_self, q_camera):
        row["naive_padj_bh"] = round(qn, 10)
        row["vif_self_contained_padj_bh"] = round(qv, 10)
        row["camera_padj_bh"] = round(qc, 10)
        n_sig = qn <= fdr_threshold
        v_sig = qv <= fdr_threshold
        c_sig = (row["camera_t_stat"] is not None) and (qc <= fdr_threshold)
        row["naive_significant"] = n_sig
        row["vif_self_contained_significant"] = v_sig
        row["camera_significant"] = c_sig
        if c_sig and v_sig:
            cls = "survives_vif_and_camera"
        elif v_sig:
            cls = "survives_vif_self_only"
        elif n_sig:
            cls = "coexpression_inflated_naive_only"
        else:
            cls = "not_significant"
        row["coexpression_inflation_classification"] = cls

    rows.sort(
        key=lambda item: (
            item["camera_padj_bh"],
            -abs(float(item["camera_t_stat"] or 0.0)),
            -abs(float(item["vif_self_contained_z_score"])),
            item["panel_id"],
        )
    )
    return rows


def _resolve_baseline_control_pair(conds: list[str], preferred_ref: str | None) -> tuple[str, str] | None:
    if preferred_ref and preferred_ref in conds:
        base_prefix = preferred_ref.split("__")[0].strip().upper()
        siblings = [c for c in conds if c.split("__")[0].strip().upper() == base_prefix and "DOX" not in c.upper()]
        if len(siblings) == 2:
            untreated = [c for c in siblings if "UNTREAT" in c.upper() or "CTRL" in c.upper() or "BASAL" in c.upper()]
            treated = [c for c in siblings if c not in untreated]
            if untreated and treated:
                return untreated[0], treated[0]
            return sorted(siblings)[0], sorted(siblings)[1]
    ctrl_cands = [c for c in conds if c.upper().startswith("CONTROL__") and "DOX" not in c.upper()]
    if len(ctrl_cands) == 2:
        untreated = [c for c in ctrl_cands if "UNTREAT" in c.upper()]
        treated = [c for c in ctrl_cands if c not in untreated]
        if untreated and treated:
            return untreated[0], treated[0]
    return None


def _compare_sample_welch_vs_deseq_proxy_r(
    *,
    x_arm: str,
    y_arm: str,
    gene_ids: list[str],
    x_rows: dict[str, dict[str, Any]],
    y_rows: dict[str, dict[str, Any]],
    ctrl_rows: dict[str, dict[str, Any]],
    res_ctx: dict[str, Any],
    preferred_ref: str | None,
) -> dict[str, Any]:
    """Compare DESeq2 diagonal-SE shared-control correlation proxy against empirical sample-matrix Welch correlation."""
    conds: list[str] = res_ctx["replicated_conditions"]
    cond_stats: dict[str, dict[str, Any]] = res_ctx["cond_stats"]
    gene_to_full_row: dict[str, int] = res_ctx["gene_to_full_row"]
    base_pair = _resolve_baseline_control_pair(conds, preferred_ref)
    if base_pair is None:
        return {"status": "skipped_baseline_condition_pair_unmatched"}
    base_u, base_t = base_pair
    x_conds = _match_arm_conditions(x_arm, conds, base_u)
    y_conds = _match_arm_conditions(y_arm, conds, base_u)
    if len(x_conds) != 2 or len(y_conds) != 2:
        return {
            "status": "skipped_arm_condition_pair_unmatched",
            "x_matched_conditions": x_conds,
            "y_matched_conditions": y_conds,
        }

    matched_gids = [gid for gid in gene_ids if gid in gene_to_full_row]
    if len(matched_gids) < 6:
        return {"status": "insufficient_matched_genes", "matched_gene_count": len(matched_gids)}

    sx_arr, ok_x = _extract_valid_lfcse(x_rows, matched_gids)
    sy_arr, ok_y = _extract_valid_lfcse(y_rows, matched_gids)
    sc_arr, ok_c = _extract_valid_lfcse(ctrl_rows, matched_gids)
    if not (ok_x and ok_y and ok_c and sx_arr is not None and sy_arr is not None and sc_arr is not None):
        return {"status": "missing_lfcse"}

    row_idxs = np.asarray([gene_to_full_row[gid] for gid in matched_gids], dtype=int)
    v_base = (
        cond_stats[base_u]["var"][row_idxs] / float(cond_stats[base_u]["n"])
        + cond_stats[base_t]["var"][row_idxs] / float(cond_stats[base_t]["n"])
    )
    v_x_arm = sum(cond_stats[c]["var"][row_idxs] / float(cond_stats[c]["n"]) for c in x_conds)
    v_y_arm = sum(cond_stats[c]["var"][row_idxs] / float(cond_stats[c]["n"]) for c in y_conds)
    v_x_int = np.maximum(v_base + v_x_arm, 1e-12)
    v_y_int = np.maximum(v_base + v_y_arm, 1e-12)

    r_welch = np.clip(v_base / np.sqrt(v_x_int * v_y_int), 0.0, 0.95)
    r_proxy = np.clip((sc_arr ** 2) / np.maximum(sx_arr * sy_arr, 1e-18), 0.0, 0.95)

    n_base_inv = (1.0 / float(cond_stats[base_u]["n"])) + (1.0 / float(cond_stats[base_t]["n"]))
    n_x_inv = n_base_inv + sum(1.0 / float(cond_stats[c]["n"]) for c in x_conds)
    n_y_inv = n_base_inv + sum(1.0 / float(cond_stats[c]["n"]) for c in y_conds)
    r_homoscedastic_design = float(n_base_inv / math.sqrt(n_x_inv * n_y_inv))

    x_val = np.asarray([float(x_rows[gid]["log2FoldChange"]) for gid in matched_gids], dtype=float)
    y_val = np.asarray([float(y_rows[gid]["log2FoldChange"]) for gid in matched_gids], dtype=float)
    fe_proxy = _york_affine_fit(x_val, y_val, sx_arr, sy_arr, _validate_york_correlation(x_val, r_proxy))
    fe_welch = _york_affine_fit(x_val, y_val, sx_arr, sy_arr, _validate_york_correlation(x_val, r_welch))
    sp = _safe_spearman(r_proxy.tolist(), r_welch.tolist())
    return {
        "status": "computed",
        "matched_gene_count": len(matched_gids),
        "baseline_conditions": [base_u, base_t],
        "x_conditions": x_conds,
        "y_conditions": y_conds,
        "deseq_proxy_r_median": round(float(np.median(r_proxy)), 6),
        "sample_welch_r_median": round(float(np.median(r_welch)), 6),
        "homoscedastic_balanced_design_r": round(r_homoscedastic_design, 6),
        "median_abs_r_difference": round(float(np.median(np.abs(r_welch - r_proxy))), 6),
        "spearman_proxy_vs_welch_r": sp.get("rho"),
        "proxy_york_affine_slope": round(float(fe_proxy["slope"]), 6),
        "welch_york_affine_slope": round(float(fe_welch["slope"]), 6),
        "proxy_york_i2_percent": round(float(fe_proxy["i2_percent"]), 2),
        "welch_york_i2_percent": round(float(fe_welch["i2_percent"]), 2),
    }


def evaluate_sample_covariance_vif_bifurcation(
    *,
    samples: list[dict[str, Any]],
    genes: list[dict[str, Any]],
    matrix: dict[str, list[float]],
    data_level: str,
    differential_report: dict[str, Any],
    baseline_contrast_id: str,
    arms: list[dict[str, Any]],
    fdr_threshold: float = 0.05,
    absolute_log2_fold_change_threshold: float = 0.0,
    z_outlier_threshold: float = 3.0,
    top_drivers_limit: int = 15,
    min_global_mean: float = 0.0,
    reference_condition: str | None = None,
    gene_panels: dict[str, dict[str, Any]] | None = None,
    reference_differential_report: dict[str, Any] | None = None,
    reference_label: str | None = None,
) -> dict[str, Any]:
    """Adjust RI14 DL-York residual localization for within-condition inter-gene correlation (CAMERA VIF) and audit SE correlation proxies."""
    if not (0.0 < fdr_threshold < 1.0):
        raise ValueError("fdr_threshold must lie within (0, 1)")
    if min_global_mean < 0.0 or not math.isfinite(min_global_mean):
        raise ValueError("min_global_mean must be finite and >= 0")

    expr_ctx = _prepare_log2_expression_context(
        samples=samples,
        genes=genes,
        matrix=matrix,
        data_level=data_level,
        reference_condition=reference_condition,
        min_global_mean=min_global_mean,
    )
    res_ctx = _build_within_condition_residual_unit_matrix(expr_ctx=expr_ctx)

    panel_map = gene_panels or {pid: {**spec, "panel_source": "builtin_candidate_signature"} for pid, spec in SIGNATURES.items()}
    rows_by_contrast = _normalize_contrast_gene_maps(differential_report.get("rows_by_contrast") or {})
    if baseline_contrast_id not in rows_by_contrast:
        raise ValueError(f"Unknown baseline_contrast_id: {baseline_contrast_id}")
    if len(arms) < 2:
        raise ValueError("At least two perturbation arms are required")

    arm_ids = [str(arm["arm_id"]) for arm in arms]
    int_tables = {str(arm["arm_id"]): rows_by_contrast[str(arm["interaction_contrast_id"])] for arm in arms if str(arm["interaction_contrast_id"]) in rows_by_contrast}
    if len(int_tables) != len(arms):
        missing = [str(arm["interaction_contrast_id"]) for arm in arms if str(arm["interaction_contrast_id"]) not in rows_by_contrast]
        raise ValueError(f"Unknown interaction_contrast_id(s): {missing}")

    req_contrasts = [str(arm["interaction_contrast_id"]) for arm in arms]
    pert_tables: dict[str, dict[str, dict[str, Any]]] = {}
    for arm in arms:
        pcid = arm.get("perturbed_stress_contrast_id") or arm.get("perturbed_contrast_id")
        if pcid:
            if str(pcid) not in rows_by_contrast:
                raise ValueError(f"Unknown perturbed_stress_contrast_id '{pcid}' for arm '{arm['arm_id']}'")
            pert_tables[str(arm["arm_id"])] = rows_by_contrast[str(pcid)]
            req_contrasts.append(str(pcid))

    partitions, common_ids = _partition_baseline_genes_for_arms(
        rows_by_contrast=rows_by_contrast,
        baseline_contrast_id=baseline_contrast_id,
        required_contrasts=req_contrasts,
        fdr_threshold=fdr_threshold,
        lfc_threshold=absolute_log2_fold_change_threshold,
    )
    if len(partitions["baseline_all_significant"]) < 6:
        raise ValueError("Fewer than 6 baseline-significant genes share valid log2FC and lfcSE across declared contrasts")

    base_rows = rows_by_contrast[baseline_contrast_id]
    partition_reports: dict[str, dict[str, Any]] = {}
    surviving_camera_events: list[dict[str, Any]] = []
    inflated_naive_only_events: list[dict[str, Any]] = []
    welch_vs_proxy_summary: dict[str, dict[str, Any]] = {}
    max_vif_observed = 1.0

    for part_id, gene_ids in partitions.items():
        if len(gene_ids) < 6:
            continue
        corr_pairs: dict[str, dict[str, Any]] = {}
        for x_arm in arm_ids:
            for y_arm in arm_ids:
                if x_arm == y_arm:
                    continue
                pair_key = f"{y_arm}__on__{x_arm}"
                raw_pair = _analyze_correlated_residual_pair(
                    x_label=x_arm,
                    y_label=y_arm,
                    gene_ids=gene_ids,
                    x_rows=int_tables[x_arm],
                    y_rows=int_tables[y_arm],
                    ctrl_rows=base_rows,
                    correlated_errors=True,
                    z_threshold=z_outlier_threshold,
                    top_drivers_limit=top_drivers_limit,
                    panel_map=panel_map,
                )
                z_map = raw_pair.pop("_internal_z_by_gene", {})
                vif_panels = _compute_panel_vif_and_camera(
                    gene_ids=gene_ids,
                    z_by_gene=z_map,
                    row_lookup=int_tables[x_arm],
                    panel_map=panel_map,
                    res_ctx=res_ctx,
                    fdr_threshold=fdr_threshold,
                )
                for p_row in vif_panels:
                    max_vif_observed = max(max_vif_observed, float(p_row["variance_inflation_factor_effective"]))
                    ev = {
                        "partition_id": part_id,
                        "pair_id": pair_key,
                        "panel_id": p_row["panel_id"],
                        "matched_gene_count": p_row["matched_gene_count"],
                        "mean_intergene_correlation": p_row["mean_intergene_correlation"],
                        "variance_inflation_factor_effective": p_row["variance_inflation_factor_effective"],
                        "naive_padj_bh": p_row["naive_padj_bh"],
                        "vif_self_contained_padj_bh": p_row["vif_self_contained_padj_bh"],
                        "camera_padj_bh": p_row["camera_padj_bh"],
                        "camera_t_stat": p_row["camera_t_stat"],
                    }
                    if p_row["coexpression_inflation_classification"] == "survives_vif_and_camera":
                        surviving_camera_events.append(ev)
                    elif p_row["coexpression_inflation_classification"] == "coexpression_inflated_naive_only":
                        inflated_naive_only_events.append(ev)

                welch_cmp = _compare_sample_welch_vs_deseq_proxy_r(
                    x_arm=x_arm,
                    y_arm=y_arm,
                    gene_ids=gene_ids,
                    x_rows=int_tables[x_arm],
                    y_rows=int_tables[y_arm],
                    ctrl_rows=base_rows,
                    res_ctx=res_ctx,
                    preferred_ref=reference_condition,
                )
                if part_id == "baseline_all_significant" and welch_cmp.get("status") == "computed":
                    welch_vs_proxy_summary[pair_key] = welch_cmp

                corr_pairs[pair_key] = {
                    "x_arm": x_arm,
                    "y_arm": y_arm,
                    "gene_count": len(gene_ids),
                    "status": raw_pair.get("status"),
                    "residual_regime": raw_pair.get("residual_regime"),
                    "affine_i2_percent": (raw_pair.get("fixed_effects_york") or {}).get("affine_i2_percent"),
                    "excess_sigma_iso": (raw_pair.get("random_effects_dl_york") or {}).get("excess_sigma_iso"),
                    "welch_vs_deseq_proxy_correlation": welch_cmp,
                    "vif_camera_panel_localization": vif_panels,
                }
        partition_reports[part_id] = {
            "partition_id": part_id,
            "gene_count": len(gene_ids),
            "correlated_interaction_pairs": corr_pairs,
        }

    ref_comparison: dict[str, Any] = {"status": "not_requested"}
    if reference_differential_report is not None:
        ref_rows = _normalize_contrast_gene_maps(reference_differential_report.get("rows_by_contrast") or {})
        part_id = "baseline_all_significant"
        if baseline_contrast_id in ref_rows and all(c in ref_rows for c in req_contrasts) and part_id in partition_reports:
            ref_parts, _ = _partition_baseline_genes_for_arms(
                rows_by_contrast=ref_rows,
                baseline_contrast_id=baseline_contrast_id,
                required_contrasts=req_contrasts,
                fdr_threshold=fdr_threshold,
                lfc_threshold=absolute_log2_fold_change_threshold,
            )
            ref_base = ref_rows[baseline_contrast_id]
            pair_comp: dict[str, Any] = {}
            if len(ref_parts.get(part_id, [])) >= 6:
                for x_arm in arm_ids:
                    for y_arm in arm_ids:
                        if x_arm == y_arm:
                            continue
                        pair_key = f"{y_arm}__on__{x_arm}"
                        x_cid = str(next(a["interaction_contrast_id"] for a in arms if a["arm_id"] == x_arm))
                        y_cid = str(next(a["interaction_contrast_id"] for a in arms if a["arm_id"] == y_arm))
                        r_res = _analyze_correlated_residual_pair(
                            x_label=x_arm,
                            y_label=y_arm,
                            gene_ids=ref_parts[part_id],
                            x_rows=ref_rows[x_cid],
                            y_rows=ref_rows[y_cid],
                            ctrl_rows=ref_base,
                            correlated_errors=True,
                            z_threshold=z_outlier_threshold,
                            top_drivers_limit=top_drivers_limit,
                            panel_map=panel_map,
                        )
                        rz = r_res.pop("_internal_z_by_gene", {})
                        r_panels = _compute_panel_vif_and_camera(
                            gene_ids=ref_parts[part_id],
                            z_by_gene=rz,
                            row_lookup=ref_rows[x_cid],
                            panel_map=panel_map,
                            res_ctx=res_ctx,
                            fdr_threshold=fdr_threshold,
                        )
                        pri_panels = partition_reports[part_id]["correlated_interaction_pairs"][pair_key]["vif_camera_panel_localization"]
                        pri_cam = {p["panel_id"] for p in pri_panels if p["camera_significant"]}
                        ref_cam = {p["panel_id"] for p in r_panels if p["camera_significant"]}
                        pri_naive = {p["panel_id"] for p in pri_panels if p["naive_significant"]}
                        ref_naive = {p["panel_id"] for p in r_panels if p["naive_significant"]}
                        pair_comp[pair_key] = {
                            "primary_naive_significant_panels": sorted(pri_naive),
                            "reference_naive_significant_panels": sorted(ref_naive),
                            "primary_camera_significant_panels": sorted(pri_cam),
                            "reference_camera_significant_panels": sorted(ref_cam),
                            "camera_panel_jaccard": round(len(pri_cam & ref_cam) / max(len(pri_cam | ref_cam), 1), 4)
                            if (pri_cam or ref_cam) else 1.0,
                        }
                ref_comparison = {
                    "status": "computed",
                    "reference_label": reference_label or "secondary_reference",
                    "correlated_interaction_pairs": pair_comp,
                }
            else:
                ref_comparison = {"status": "insufficient_reference_genes"}
        else:
            ref_comparison = {"status": "missing_matching_contrasts_in_reference"}

    return {
        "schema": SAMPLE_COVARIANCE_VIF_BIFURCATION_SCHEMA,
        "engine_version": ATTENUATION_ENGINE_VERSION,
        "baseline_contrast_id": baseline_contrast_id,
        "arm_order": arm_ids,
        "shared_universe_gene_count": len(common_ids),
        "sample_covariance_context": {
            "dispersion_scale": expr_ctx["dispersion_scale"],
            "replicated_condition_count": res_ctx["replicated_condition_count"],
            "replicated_sample_count": res_ctx["replicated_sample_count"],
            "within_condition_df": res_ctx["within_condition_df"],
            "expressed_gene_count": res_ctx["expressed_gene_count"],
            "valid_variance_gene_count": res_ctx["valid_variance_gene_count"],
            "zero_variance_genes_excluded": res_ctx["zero_variance_genes_excluded"],
        },
        "thresholds": {
            "fdr_threshold": fdr_threshold,
            "absolute_log2_fold_change_threshold": absolute_log2_fold_change_threshold,
            "z_outlier_threshold": z_outlier_threshold,
            "min_global_mean": min_global_mean,
        },
        "partitions": partition_reports,
        "reference_comparison": ref_comparison,
        "summary": {
            "max_observed_vif_across_panels": round(max_vif_observed, 4),
            "camera_vif_surviving_event_count": len(surviving_camera_events),
            "coexpression_inflated_naive_only_event_count": len(inflated_naive_only_events),
            "surviving_camera_vif_events": surviving_camera_events,
            "coexpression_inflated_naive_only_events": inflated_naive_only_events,
            "welch_vs_deseq_proxy_baseline_all_significant": welch_vs_proxy_summary,
        },
        "limitations": [
            "Within-condition inter-gene residual correlation and VIF use sample-level normalized expression matrices across replicated conditions and assume approximate exchangeability across biological replicates.",
            "CAMERA competitive t-tests adjust panel variance for inter-gene correlation and overdispersed background residuals relative to an exploratory gene universe and do not perform mechanistic model calibration.",
            "Empirical Welch shared-control variance ratios reflect unshrunk sample replicate dispersion rather than DESeq2 moderated dispersion shrinking.",
        ],
        "calibration_gate": {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": "Sample-covariance VIF/CAMERA localization and Welch SE diagnostics are descriptive/auditing analyses without MQC/mtUPR parameter fitting.",
        },
        "scientific_scope": {
            "statistics_computed_by_medusa": False,
            "parameter_calibration_performed": False,
            "mechanistic_validation_claimed": False,
            "clinical_use_authorized": False,
        },
    }
