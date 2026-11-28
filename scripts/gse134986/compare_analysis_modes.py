#!/usr/bin/env python3
"""Compare GSE134986 DESeq2 outputs between two analysis modes (e.g. historical-strict vs modern-reanalysis)."""
from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
from typing import Any

from scipy.stats import pearsonr, spearmanr

CONTRAST_FILES: list[tuple[str, str]] = [
    ("supp_table_1_dox50_vs_dox0.csv", "Paper Contrast 1: WT DOX 50 vs DOX 0"),
    ("supp_table_2_control_oligomycin_vs_untreated.csv", "Paper Contrast 2: Control oligomycin vs untreated"),
    ("supp_table_5_oma1_kd_oligomycin_vs_untreated.csv", "Paper Contrast 5: OMA1-KD oligomycin vs untreated"),
    ("supp_table_6_dele1_kd_oligomycin_vs_untreated.csv", "Paper Contrast 6: DELE1-KD oligomycin vs untreated"),
    ("supp_table_7_hri_kd_oligomycin_vs_untreated.csv", "Paper Contrast 7: HRI-KD oligomycin vs untreated"),
    ("factorial_baseline_OMA1_KD_vs_control.csv", "Factorial Baseline: OMA1-KD vs control"),
    ("factorial_baseline_DELE1_KD_vs_control.csv", "Factorial Baseline: DELE1-KD vs control"),
    ("factorial_baseline_HRI_KD_vs_control.csv", "Factorial Baseline: HRI-KD vs control"),
    ("factorial_oligomycin_effect_OMA1_KD.csv", "Factorial Oligomycin Effect: OMA1-KD"),
    ("factorial_oligomycin_effect_DELE1_KD.csv", "Factorial Oligomycin Effect: DELE1-KD"),
    ("factorial_oligomycin_effect_HRI_KD.csv", "Factorial Oligomycin Effect: HRI-KD"),
    ("factorial_interaction_OMA1_KD.csv", "Factorial Interaction: OMA1-KD x oligomycin"),
    ("factorial_interaction_DELE1_KD.csv", "Factorial Interaction: DELE1-KD x oligomycin"),
    ("factorial_interaction_HRI_KD.csv", "Factorial Interaction: HRI-KD x oligomycin"),
]


def _opt_float(raw: str | None) -> float | None:
    if raw is None:
        return None
    text = raw.strip()
    if not text or text.upper() in {"NA", "NAN", "NULL", "NONE"}:
        return None
    val = float(text)
    return val if math.isfinite(val) else None


def _load_deseq_table(path: Path) -> dict[str, dict[str, float | None]]:
    out: dict[str, dict[str, float | None]] = {}
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            gid = (row.get("gene_id") or "").strip()
            lfc = _opt_float(row.get("log2FoldChange"))
            if not gid or lfc is None:
                continue
            out[gid] = {
                "baseMean": _opt_float(row.get("baseMean")),
                "lfc": lfc,
                "lfcSE": _opt_float(row.get("lfcSE")),
                "pvalue": _opt_float(row.get("pvalue")),
                "padj": _opt_float(row.get("padj")),
            }
    return out


def _read_software_versions(mode_dir: Path) -> dict[str, str]:
    path = mode_dir / "software_versions.csv"
    if not path.is_file():
        return {}
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    return dict(rows[0]) if rows else {}


def compare_table_pair(
    ref_table: dict[str, dict[str, float | None]],
    alt_table: dict[str, dict[str, float | None]],
    *,
    fdr_threshold: float = 0.05,
) -> dict[str, Any]:
    """Compare gene universe, effect concordance, LFC drift, and FDR<threshold Jaccard."""
    common = sorted(set(ref_table) & set(alt_table))
    if len(common) < 2:
        raise ValueError(f"Too few common genes to compare modes ({len(common)})")
    ref_lfc = [ref_table[g]["lfc"] for g in common]  # type: ignore[misc]
    alt_lfc = [alt_table[g]["lfc"] for g in common]  # type: ignore[misc]
    diffs = [abs(a - b) for a, b in zip(ref_lfc, alt_lfc)]

    spearman_val = float(spearmanr(ref_lfc, alt_lfc).statistic)
    pearson_val = float(pearsonr(ref_lfc, alt_lfc).statistic)

    nonzero = [g for g in common if abs(ref_table[g]["lfc"]) > 1e-12 and abs(alt_table[g]["lfc"]) > 1e-12]  # type: ignore[operator]
    direction = (
        sum((ref_table[g]["lfc"] > 0) == (alt_table[g]["lfc"] > 0) for g in nonzero) / len(nonzero)  # type: ignore[operator]
        if nonzero
        else None
    )

    ref_sig = {
        g for g in common
        if ref_table[g]["padj"] is not None and ref_table[g]["padj"] < fdr_threshold  # type: ignore[operator]
    }
    alt_sig = {
        g for g in common
        if alt_table[g]["padj"] is not None and alt_table[g]["padj"] < fdr_threshold  # type: ignore[operator]
    }
    union = ref_sig | alt_sig
    inter = ref_sig & alt_sig
    return {
        "common_gene_count": len(common),
        "baseline_only_gene_count": len(set(ref_table) - set(alt_table)),
        "comparison_only_gene_count": len(set(alt_table) - set(ref_table)),
        "log2fc_spearman_rho": spearman_val if math.isfinite(spearman_val) else None,
        "log2fc_pearson_r": pearson_val if math.isfinite(pearson_val) else None,
        "log2fc_mean_abs_diff": sum(diffs) / len(diffs),
        "log2fc_max_abs_diff": max(diffs),
        "direction_concordance_nonzero": direction,
        "baseline_significant_count": len(ref_sig),
        "comparison_significant_count": len(alt_sig),
        "significant_jaccard": (len(inter) / len(union)) if union else 1.0,
    }


def compare_modes(
    *,
    workdir: Path,
    baseline_mode: str = "historical-strict",
    comparison_mode: str = "modern-reanalysis",
    fdr_threshold: float = 0.05,
) -> dict[str, Any]:
    """Compare all contrasts between two separately stored DESeq2 analysis mode directories."""
    base_dir = (workdir / "analysis" / baseline_mode).resolve()
    comp_dir = (workdir / "analysis" / comparison_mode).resolve()
    if not base_dir.is_dir():
        raise FileNotFoundError(f"Baseline mode directory missing: {base_dir}")
    if not comp_dir.is_dir():
        raise FileNotFoundError(f"Comparison mode directory missing: {comp_dir}")

    contrasts: dict[str, Any] = {}
    all_completed = True
    for filename, label in CONTRAST_FILES:
        base_file = base_dir / filename
        comp_file = comp_dir / filename
        if not base_file.is_file() or not comp_file.is_file():
            contrasts[filename] = {
                "status": "missing_input",
                "label": label,
                "baseline_exists": base_file.is_file(),
                "comparison_exists": comp_file.is_file(),
            }
            all_completed = False
            continue
        contrasts[filename] = {
            "status": "compared",
            "label": label,
            "metrics": compare_table_pair(
                _load_deseq_table(base_file),
                _load_deseq_table(comp_file),
                fdr_threshold=fdr_threshold,
            ),
        }

    compared = [v["metrics"] for v in contrasts.values() if v.get("status") == "compared"]
    return {
        "study": "GSE134986",
        "baseline_mode": baseline_mode,
        "comparison_mode": comparison_mode,
        "baseline_software_versions": _read_software_versions(base_dir),
        "comparison_software_versions": _read_software_versions(comp_dir),
        "fdr_threshold": fdr_threshold,
        "all_contrasts_compared": all_completed,
        "contrasts_compared_count": len(compared),
        "min_spearman_rho": min((m["log2fc_spearman_rho"] for m in compared if m["log2fc_spearman_rho"] is not None), default=None),
        "min_significant_jaccard": min((m["significant_jaccard"] for m in compared), default=None),
        "max_abs_log2fc_delta_across_contrasts": max((m["log2fc_max_abs_diff"] for m in compared), default=None),
        "contrasts": contrasts,
        "epistemological_note": (
            "Cross-version concordance quantifies statistical toolchain sensitivity on fixed Salmon counts; "
            "it does not establish biological validity or authorize clinical/MQC calibration use."
        ),
        "clinical_use_authorized": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare GSE134986 analysis modes.")
    parser.add_argument("--workdir", default="data/GSE134986")
    parser.add_argument("--baseline-mode", default="historical-strict")
    parser.add_argument("--comparison-mode", default="modern-reanalysis")
    parser.add_argument("--fdr", type=float, default=0.05)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    workdir = Path(args.workdir).resolve()
    report = compare_modes(
        workdir=workdir,
        baseline_mode=args.baseline_mode,
        comparison_mode=args.comparison_mode,
        fdr_threshold=args.fdr,
    )
    out_path = (
        Path(args.out).resolve()
        if args.out
        else (workdir / "reports" / f"mode_comparison_{args.baseline_mode}_vs_{args.comparison_mode}.json")
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

