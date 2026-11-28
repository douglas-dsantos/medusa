#!/usr/bin/env python3
"""Compare a synthetic Python fixture with R reference interval endpoints."""
from __future__ import annotations
import argparse
import csv
import json
import math
from pathlib import Path

PAIRS = {
    "nagashima_parametric_bootstrap_vs_pimeta": ("nagashima_parametric_bootstrap", "pimeta_nagashima"),
    "hts_dl_t_k_minus_2_vs_pimeta_hts": ("hts_dl_t_k_minus_2", "pimeta_hts_dl"),
    "hts_hksj_reml_t_k_minus_2_vs_pimeta_hk": ("hts_hksj_reml_t_k_minus_2", "pimeta_partlett_riley_hk"),
}


def _finite(value, label):
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} must be numeric") from exc
    if not math.isfinite(result):
        raise ValueError(f"{label} must be finite")
    return result


def compare(py: dict, rows: list[dict], abs_tol: float = 0.05, rel_tol: float = 0.02) -> dict:
    if py.get("fixture", {}).get("dataset_class") != "synthetic" or py.get("synthetic_only") is not True:
        raise ValueError("Python fixture must be declared synthetic-only")
    if not math.isfinite(abs_tol) or not math.isfinite(rel_tol) or abs_tol < 0 or rel_tol < 0:
        raise ValueError("tolerances must be finite and non-negative")
    by_method = {r.get("method"): r for r in rows}
    methods = py.get("methods", {})
    results = {}
    all_direct_pairs_pass = True
    for name, (py_name, r_name) in PAIRS.items():
        row = by_method.get(r_name)
        if row is None or row.get("status") != "ok":
            results[name] = {"status": "unavailable", "reason": "R result missing or failed"}
            all_direct_pairs_pass = False
            continue
        endpoints = []
        pair_pass = True
        for endpoint in ("lower", "upper"):
            p = _finite(methods[py_name][endpoint], f"python.{py_name}.{endpoint}")
            r = _finite(row[endpoint], f"R.{r_name}.{endpoint}")
            diff = abs(p-r)
            allowed = abs_tol + rel_tol * abs(r)
            within = diff <= allowed
            pair_pass = pair_pass and within
            endpoints.append({"endpoint": endpoint, "python": p, "r": r,
                              "absolute_difference": diff, "allowed_difference": allowed,
                              "within_tolerance": within})
        results[name] = {"status": "pass" if pair_pass else "review_required", "endpoints": endpoints}
        all_direct_pairs_pass = all_direct_pairs_pass and pair_pass
    related = {}
    for method in ("cdmeta_pcd_related", "metafor_reml_knha_default", "metafor_reml_knha_riley"):
        row = by_method.get(method)
        related[method] = {
            "status": "descriptive_only_not_equivalence_test" if row and row.get("status") == "ok" else "unavailable",
            "lower": None if not row or row.get("status") != "ok" else _finite(row["lower"], f"R.{method}.lower"),
            "upper": None if not row or row.get("status") != "ok" else _finite(row["upper"], f"R.{method}.upper"),
            "reason": "related package output; not asserted to be the same algorithm/variance component as the MEDUSA method",
        }
    return {
        "schema": "medusa.v438.external-reference-comparison.v1",
        "status": "pass" if all_direct_pairs_pass else "review_required_or_reference_unavailable",
        "direct_comparisons": results,
        "related_benchmarks_not_equivalence_tests": related,
        "tolerances": {"absolute": abs_tol, "relative": rel_tol,
                       "rule": "abs(Python-R) <= absolute + relative * abs(R)"},
        "python_software": py.get("software"),
        "r_versions": {k: rows[0].get(k) for k in ("R_version", "pimeta_version", "cdmeta_version", "metafor_version")} if rows else {},
        "interpretation": "A shared synthetic fixture is a software cross-check, not proof of general method equivalence, prediction-interval calibration, coverage, or scientific validity. cdmeta shares tau-squared sampling through pimeta by default.",
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", required=True)
    parser.add_argument("--r-csv", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--absolute-tolerance", type=float, default=0.05)
    parser.add_argument("--relative-tolerance", type=float, default=0.02)
    args = parser.parse_args()
    py = json.loads(Path(args.python).read_text(encoding="utf-8"))
    with Path(args.r_csv).open(newline="", encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))
    result = compare(py, rows, args.absolute_tolerance, args.relative_tolerance)
    output = Path(args.output).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), "status": result["status"],
                      "direct_comparisons": len(result["direct_comparisons"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
