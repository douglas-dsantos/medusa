#!/usr/bin/env python3
"""Compare MEDUSA Python fixture endpoints with independent R reference outputs."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import math


def _number(value: object, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise ValueError(f"{label} must be a finite number")
    return float(value)


def _pair(value: object, label: str) -> tuple[float, float]:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError(f"{label} must contain exactly two interval endpoints")
    return _number(value[0], f"{label}[0]"), _number(value[1], f"{label}[1]")


def compare_outputs(python_result: dict, r_result: dict, *, absolute_tolerance: float,
                    relative_tolerance: float) -> dict:
    if python_result.get("schema") != "medusa.v434.python-reference-fixture.v1":
        raise ValueError("Python reference result has an unsupported schema")
    if r_result.get("schema") != "medusa.v434.external-r-reference.v1":
        raise ValueError("R reference result has an unsupported schema")
    if r_result.get("execution", {}).get("external_reference_executed") is not True:
        raise ValueError("R reference output does not attest to completed external execution")
    py_fixture = python_result.get("fixture", {})
    r_fixture = r_result.get("fixture", {})
    if py_fixture.get("dataset_class") != "synthetic" or r_fixture.get("dataset_class") != "synthetic":
        raise ValueError("both reference outputs must identify a synthetic fixture")
    if int(py_fixture.get("seed", -1)) != int(r_fixture.get("seed", -2)):
        raise ValueError("Python and R reference fixture seeds differ")
    for field in ("effects", "standard_errors"):
        py_values = py_fixture.get(field)
        r_values = r_fixture.get(field)
        if not isinstance(py_values, list) or not isinstance(r_values, list) or len(py_values) != len(r_values):
            raise ValueError(f"Python and R fixture {field} vectors differ in length or shape")
        if any(abs(_number(a, f"python.{field}") - _number(b, f"r.{field}")) > 5e-15
               for a, b in zip(py_values, r_values)):
            raise ValueError(f"Python and R outputs do not contain the same {field} values")
    if int(python_result["configuration"]["confidence_level"]) != int(r_fixture["confidence_level"]):
        raise ValueError("Python and R reference confidence levels differ")

    py_nag = python_result["nagashima"]["interval"]
    r_nag = r_result["pimeta"]["nagashima_bootstrap"]
    py_pcd = python_result["pcd_full"]
    r_pcd = _pair(r_result["edgemeta"]["prediction_interval"], "edgemeta.prediction_interval")
    comparisons = {
        "nagashima_pimeta": ((py_nag["lower"], py_nag["upper"]), (r_nag["lower"], r_nag["upper"])),
        "pcd_full_edgemeta": ((py_pcd["lower"], py_pcd["upper"]), r_pcd),
        "hts_dl_pimeta": ((python_result["hts_dl"]["lower"], python_result["hts_dl"]["upper"]),
                          (r_result["pimeta"]["hts_dl"]["lower"], r_result["pimeta"]["hts_dl"]["upper"])),
        "partlett_riley_hk_pimeta": ((python_result["partlett_riley_hk"]["lower"], python_result["partlett_riley_hk"]["upper"]),
                                     (r_result["pimeta"]["partlett_riley_hk"]["lower"], r_result["pimeta"]["partlett_riley_hk"]["upper"])),
    }
    output = {}
    all_passed = True
    for name, (py_values, r_values) in comparisons.items():
        endpoints = []
        method_passed = True
        for endpoint, py_value, r_value in zip(("lower", "upper"), py_values, r_values):
            py_number = _number(py_value, f"{name}.python.{endpoint}")
            r_number = _number(r_value, f"{name}.r.{endpoint}")
            difference = abs(py_number - r_number)
            tolerance = absolute_tolerance + relative_tolerance * abs(r_number)
            within = difference <= tolerance
            method_passed = method_passed and within
            endpoints.append({
                "endpoint": endpoint,
                "python": py_number,
                "r_reference": r_number,
                "absolute_difference": difference,
                "allowed_difference": tolerance,
                "within_tolerance": within,
            })
        output[name] = {"status": "pass" if method_passed else "fail", "endpoints": endpoints}
        all_passed = all_passed and method_passed

    return {
        "schema": "medusa.v434.external-reference-comparison.v1",
        "status": "pass" if all_passed else "fail",
        "tolerances": {"absolute": absolute_tolerance, "relative": relative_tolerance,
                       "rule": "absolute_difference <= absolute + relative * abs(R_reference)"},
        "fixture_seed": py_fixture.get("seed"),
        "python_software": python_result.get("software"),
        "r_software": r_result.get("execution", {}).get("r_version"),
        "package_versions": {
            "pimeta": r_result.get("pimeta", {}).get("package_version"),
            "edgemeta": r_result.get("edgemeta", {}).get("package_version"),
        },
        "comparisons": output,
        "interpretation": "A single shared fixture comparison is a software cross-check, not evidence of general estimator equivalence, nominal coverage or clinical validity.",
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", required=True, help="Python fixture JSON")
    parser.add_argument("--r", required=True, help="R reference JSON")
    parser.add_argument("--output", required=True, help="comparison report JSON")
    parser.add_argument("--absolute-tolerance", type=float, required=True,
                        help="predeclared absolute endpoint tolerance")
    parser.add_argument("--relative-tolerance", type=float, default=0.0,
                        help="predeclared relative endpoint tolerance (default: 0)")
    args = parser.parse_args()
    if not math.isfinite(args.absolute_tolerance) or args.absolute_tolerance < 0:
        parser.error("--absolute-tolerance must be finite and non-negative")
    if not math.isfinite(args.relative_tolerance) or args.relative_tolerance < 0:
        parser.error("--relative-tolerance must be finite and non-negative")
    try:
        py_data = json.loads(Path(args.python).read_text(encoding="utf-8"))
        r_data = json.loads(Path(args.r).read_text(encoding="utf-8"))
        report = compare_outputs(py_data, r_data, absolute_tolerance=args.absolute_tolerance,
                                 relative_tolerance=args.relative_tolerance)
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        parser.error(f"reference comparison failed: {exc}")
    output = Path(args.output).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), "status": report["status"],
                      "methods": len(report["comparisons"])}, ensure_ascii=False))
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
