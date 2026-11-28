#!/usr/bin/env python3
"""Compare one synthetic Python fixture with independently executed R packages."""
from __future__ import annotations
import argparse
import csv
import json
import math
from pathlib import Path

PAIRS = {
    "nagashima_parametric_bootstrap_vs_pimeta": ("nagashima_parametric_bootstrap", "pimeta_nagashima"),
    "hts_dl_k_minus_2_vs_pimeta": ("hts_dl_t_k_minus_2", "pimeta_hts_dl"),
    "hksj_k_minus_2_vs_pimeta": ("hts_hksj_reml_t_k_minus_2", "pimeta_partlett_riley_hk"),
    "reml_hksj_riley_vs_metafor": ("hts_hksj_reml_t_k_minus_2", "metafor_reml_hksj_riley"),
}


def finite_number(value, label):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{label} is not finite")
    return number


def compare(py, rows, abs_tol, rel_tol):
    if py.get("schema") != "medusa.v437.python-reference-fixture.v1":
        raise ValueError("Unsupported Python fixture schema")
    if py.get("fixture", {}).get("dataset_class") != "synthetic":
        raise ValueError("Python fixture is not declared synthetic")
    if any(str(row.get("synthetic_only", "")).lower() not in {"true", "1"} for row in rows):
        raise ValueError("R output lacks a synthetic-only attestation")
    if any(int(float(row.get("fixture_seed", -1))) != int(py["fixture"]["seed"]) for row in rows):
        raise ValueError("Python and R fixture seeds differ")
    for row in rows:
        if int(float(row.get("study_count", -1))) != int(py["fixture"]["study_count"]):
            raise ValueError("Python and R study counts differ")
        if row.get("sample_size_design") != py["fixture"]["sample_size_design"]:
            raise ValueError("Python and R sample-size design labels differ")
        for field, py_key in (("effect_vector", "effects"), ("standard_error_vector", "standard_errors")):
            r_values = [float(x) for x in row[field].split(";")]
            p_values = py["fixture"][py_key]
            if len(r_values) != len(p_values) or any(abs(a - float(b)) > 5e-15 for a, b in zip(r_values, p_values)):
                raise ValueError(f"Python and R {py_key} vectors differ")
    by_method = {row["method"]: row for row in rows}
    comparisons = {}
    all_passed = True
    for label, (py_method, r_method) in PAIRS.items():
        ref = by_method.get(r_method)
        if ref is None or ref.get("status") != "ok":
            comparisons[label] = {"status": "unavailable", "reason": "R reference method missing or failed"}
            all_passed = False
            continue
        endpoint_results = []
        passed = True
        for endpoint in ("lower", "upper"):
            p = finite_number(py["methods"][py_method][endpoint], f"python.{py_method}.{endpoint}")
            r = finite_number(ref[endpoint], f"R.{r_method}.{endpoint}")
            diff = abs(p - r)
            tolerance = abs_tol + rel_tol * abs(r)
            ok = diff <= tolerance
            passed = passed and ok
            endpoint_results.append({"endpoint": endpoint, "python": p, "r_reference": r,
                                     "absolute_difference": diff, "allowed_difference": tolerance,
                                     "within_tolerance": ok})
        comparisons[label] = {"status": "pass" if passed else "review_required", "endpoints": endpoint_results}
        all_passed = all_passed and passed
    return {
        "schema": "medusa.v437.external-reference-comparison.v1",
        "status": "pass" if all_passed else "review_required_or_external_method_unavailable",
        "tolerances": {"absolute": abs_tol, "relative": rel_tol,
                        "rule": "abs(Python-R) <= absolute + relative * abs(R)"},
        "fixture_seed": py["fixture"]["seed"],
        "python_software": py.get("software"),
        "r_package_versions_file_expected": True,
        "comparisons": comparisons,
        "related_but_not_algorithmically_identical_benchmarks": {
            "pcd_full_vs_cdmeta": {
                "python_interval": py["methods"]["pcd_full"],
                "cdmeta_interval": (None if "cdmeta_pcd_full" not in by_method or by_method["cdmeta_pcd_full"].get("status") != "ok"
                                    else {"lower": finite_number(by_method["cdmeta_pcd_full"]["lower"], "R.cdmeta.lower"),
                                          "upper": finite_number(by_method["cdmeta_pcd_full"]["upper"], "R.cdmeta.upper")}),
                "status": "descriptive_only_not_an_equivalence_test",
                "reason": "cdmeta's conditional mean draw (normal/t) differs from MEDUSA's Edgington inversion; moreover cdmeta obtains default tau-squared draws through pimeta",
            }
        },
        "interpretation": "A single shared synthetic fixture is a software cross-check, not proof of general method equivalence, coverage calibration or scientific validity. The cdmeta output is included as a related predictive benchmark, not a direct numerical equivalence test.",
        "synthetic_only": True, "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", required=True)
    parser.add_argument("--r-csv", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--absolute-tolerance", type=float, default=0.05)
    parser.add_argument("--relative-tolerance", type=float, default=0.02)
    args = parser.parse_args()
    if not all(math.isfinite(x) and x >= 0 for x in (args.absolute_tolerance, args.relative_tolerance)):
        parser.error("tolerances must be finite and non-negative")
    py = json.loads(Path(args.python).read_text(encoding="utf-8"))
    with Path(args.r_csv).open(newline="", encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))
    result = compare(py, rows, args.absolute_tolerance, args.relative_tolerance)
    out = Path(args.output).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(out), "status": result["status"], "comparisons": len(result["comparisons"])}))


if __name__ == "__main__":
    main()
