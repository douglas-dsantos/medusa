#!/usr/bin/env python3
"""Summarize multi-contrast attenuation and factorial interactions from DESeq2 CSV outputs."""
from __future__ import annotations

import argparse
import csv
import hashlib
import math
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from medusa.transcriptomics.attenuation import evaluate_perturbation_attenuation
from medusa.transcriptomics.pipeline import SIGNATURES, canonical_json

PERTURBATIONS: dict[str, dict[str, str]] = {
    "OMA1_KD": {
        "supp_file": "supp_table_5_oma1_kd_oligomycin_vs_untreated.csv",
        "supp_contrast": "OMA1_KD_oligomycin_vs_untreated",
        "factorial_oligo_file": "factorial_oligomycin_effect_OMA1_KD.csv",
        "factorial_interaction_file": "factorial_interaction_OMA1_KD.csv",
        "factorial_baseline_file": "factorial_baseline_OMA1_KD_vs_control.csv",
    },
    "DELE1_KD": {
        "supp_file": "supp_table_6_dele1_kd_oligomycin_vs_untreated.csv",
        "supp_contrast": "DELE1_KD_oligomycin_vs_untreated",
        "factorial_oligo_file": "factorial_oligomycin_effect_DELE1_KD.csv",
        "factorial_interaction_file": "factorial_interaction_DELE1_KD.csv",
        "factorial_baseline_file": "factorial_baseline_DELE1_KD_vs_control.csv",
    },
    "HRI_KD": {
        "supp_file": "supp_table_7_hri_kd_oligomycin_vs_untreated.csv",
        "supp_contrast": "HRI_KD_oligomycin_vs_untreated",
        "factorial_oligo_file": "factorial_oligomycin_effect_HRI_KD.csv",
        "factorial_interaction_file": "factorial_interaction_HRI_KD.csv",
        "factorial_baseline_file": "factorial_baseline_HRI_KD_vs_control.csv",
    },
}

BASELINE_FILE = "supp_table_2_control_oligomycin_vs_untreated.csv"
BASELINE_CONTRAST = "control_oligomycin_vs_untreated"


def _opt_float(raw: str | None) -> float | None:
    if raw is None:
        return None
    text = raw.strip()
    if not text or text.upper() in {"NA", "NAN", "NULL", "NONE"}:
        return None
    val = float(text)
    return val if math.isfinite(val) else None


def load_gene_symbols(annotation_path: Path) -> dict[str, str]:
    mapping: dict[str, str] = {}
    if not annotation_path.is_file():
        return mapping
    with annotation_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        for row in reader:
            gid = (row.get("gene_id") or "").strip()
            sym = (row.get("gene_symbol") or "").strip()
            if gid and sym:
                mapping[gid] = sym
    return mapping


def load_deseq2_csv(path: Path, symbol_map: dict[str, str], default_contrast: str) -> list[dict[str, Any]]:
    if not path.is_file():
        raise FileNotFoundError(f"Missing DESeq2 CSV file: {path}")
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            gid = (row.get("gene_id") or "").strip()
            if not gid:
                continue
            lfc = _opt_float(row.get("log2FoldChange"))
            if lfc is None:
                continue
            rows.append({
                "gene_id": gid,
                "gene_symbol": symbol_map.get(gid, gid),
                "contrast_id": (row.get("contrast_id") or default_contrast).strip(),
                "baseMean": _opt_float(row.get("baseMean")),
                "log2FoldChange": lfc,
                "lfcSE": _opt_float(row.get("lfcSE")),
                "stat": _opt_float(row.get("stat")),
                "pvalue": _opt_float(row.get("pvalue")),
                "padj": _opt_float(row.get("padj")),
            })
    return rows


def _summarize_factorial_files(
    *,
    analysis_dir: Path,
    spec: dict[str, str],
    symbol_map: dict[str, str],
    base_rows: list[dict[str, Any]],
    pert_rows: list[dict[str, Any]],
    fdr_threshold: float,
    lfc_threshold: float,
) -> dict[str, Any]:
    inter_path = analysis_dir / spec["factorial_interaction_file"]
    oligo_path = analysis_dir / spec["factorial_oligo_file"]
    base_kd_path = analysis_dir / spec["factorial_baseline_file"]
    if not (inter_path.is_file() and oligo_path.is_file()):
        return {"status": "factorial_files_missing"}

    inter_rows = load_deseq2_csv(inter_path, symbol_map, inter_path.stem)
    oligo_rows = load_deseq2_csv(oligo_path, symbol_map, oligo_path.stem)
    base_kd_rows = load_deseq2_csv(base_kd_path, symbol_map, base_kd_path.stem) if base_kd_path.is_file() else []

    inter_sig = [
        r for r in inter_rows
        if r["padj"] is not None and r["padj"] <= fdr_threshold and abs(r["log2FoldChange"]) >= lfc_threshold
    ]
    base_by_sym = {r["gene_symbol"]: r for r in base_rows}
    pert_by_sym = {r["gene_symbol"]: r for r in pert_rows}
    inter_by_sym = {r["gene_symbol"]: r for r in inter_rows}
    oligo_by_sym = {r["gene_symbol"]: r for r in oligo_rows}

    key_panel_genes: dict[str, list[dict[str, Any]]] = {}
    for panel_id, panel_spec in SIGNATURES.items():
        entries = []
        for sym in panel_spec["genes"]:
            b = base_by_sym.get(sym)
            p = pert_by_sym.get(sym)
            i = inter_by_sym.get(sym)
            o = oligo_by_sym.get(sym)
            entries.append({
                "gene_symbol": sym,
                "control_two_group_log2fc": b["log2FoldChange"] if b else None,
                "control_two_group_padj": b["padj"] if b else None,
                "kd_two_group_log2fc": p["log2FoldChange"] if p else None,
                "kd_two_group_padj": p["padj"] if p else None,
                "factorial_kd_oligomycin_log2fc": o["log2FoldChange"] if o else None,
                "factorial_interaction_log2fc": i["log2FoldChange"] if i else None,
                "factorial_interaction_padj": i["padj"] if i else None,
            })
        key_panel_genes[panel_id] = entries

    return {
        "status": "completed",
        "model_note": "24-sample 4x2x3 factorial model; distinct estimand from separate two-group fits",
        "interaction_gene_count": len(inter_rows),
        "interaction_significant_count": len(inter_sig),
        "factorial_baseline_kd_gene_count": len(base_kd_rows),
        "signature_gene_details": key_panel_genes,
    }


def summarize_deseq2_factorial(
    *,
    workdir: Path,
    mode: str = "historical-strict",
    fdr_threshold: float = 0.05,
    lfc_threshold: float = 0.0,
) -> dict[str, Any]:
    """Build cross-contrast attenuation and factorial interaction summaries from DESeq2 CSVs."""
    analysis_dir = workdir / "analysis" / mode
    if not analysis_dir.is_dir():
        raise FileNotFoundError(f"DESeq2 analysis directory does not exist: {analysis_dir}")
    symbol_map = load_gene_symbols(workdir / "reference" / "ensembl_97" / "gene_annotation.tsv")
    base_rows = load_deseq2_csv(analysis_dir / BASELINE_FILE, symbol_map, BASELINE_CONTRAST)

    perturbation_reports: dict[str, Any] = {}
    for pert_name, spec in PERTURBATIONS.items():
        pert_rows = load_deseq2_csv(analysis_dir / spec["supp_file"], symbol_map, spec["supp_contrast"])
        differential_report = {
            "rows_by_contrast": {
                BASELINE_CONTRAST: base_rows,
                spec["supp_contrast"]: pert_rows,
            }
        }
        two_group = evaluate_perturbation_attenuation(
            differential_report=differential_report,
            baseline_contrast_id=BASELINE_CONTRAST,
            perturbed_contrast_id=spec["supp_contrast"],
            interaction_contrast_id=None,
            fdr_threshold=fdr_threshold,
            lfc_threshold=lfc_threshold,
        )
        factorial = _summarize_factorial_files(
            analysis_dir=analysis_dir,
            spec=spec,
            symbol_map=symbol_map,
            base_rows=base_rows,
            pert_rows=pert_rows,
            fdr_threshold=fdr_threshold,
            lfc_threshold=lfc_threshold,
        )
        perturbation_reports[pert_name] = {
            "separate_two_group_attenuation": two_group,
            "factorial_model_summary": factorial,
        }

    report = {
        "schema": "medusa.gse134986.factorial_attenuation_summary.v1",
        "study": "GSE134986",
        "analysis_mode": mode,
        "thresholds": {"fdr_threshold": fdr_threshold, "absolute_log2_fold_change_threshold": lfc_threshold},
        "baseline_reference_contrast": BASELINE_CONTRAST,
        "perturbations": perturbation_reports,
        "scientific_scope": {
            "statistics_computed_by_medusa": False,
            "parameter_calibration_performed": False,
            "mechanistic_validation_claimed": False,
            "clinical_use_authorized": False,
        },
        "limitations": [
            "Two-group attenuation compares separate DESeq2 fits; factorial interactions come from a distinct 24-sample model.",
            "Transcript panels summarize mRNA abundance only and do not calibrate or validate MQC/mtUPR protein kinetics.",
        ],
    }
    report["report_sha256"] = hashlib.sha256(canonical_json(report).encode("utf-8")).hexdigest()
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Summarize DESeq2 multi-contrast attenuation and factorial results")
    parser.add_argument("--workdir", default="data/GSE134986")
    parser.add_argument("--mode", choices=["historical-strict", "modern-reanalysis"], default="historical-strict")
    parser.add_argument("--fdr", type=float, default=0.05)
    parser.add_argument("--lfc", type=float, default=0.0)
    parser.add_argument("--output", default=None)
    args = parser.parse_args()

    workdir = Path(args.workdir).resolve()
    report = summarize_deseq2_factorial(
        workdir=workdir,
        mode=args.mode,
        fdr_threshold=args.fdr,
        lfc_threshold=args.lfc,
    )
    out_path = Path(args.output) if args.output else workdir / "reports" / f"deseq2_attenuation_summary_{args.mode}.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(canonical_json(report) + "\n", encoding="utf-8")
    print(f"Wrote {out_path} (sha256={report['report_sha256']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

