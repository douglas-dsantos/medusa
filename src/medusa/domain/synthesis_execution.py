"""Narrow, deterministic descriptive execution for frozen synthesis packages.

This module deliberately does not perform meta-analysis, inferential tests, variance
reconstruction, imputation, unit conversion, or participant-level pooling.
"""
from __future__ import annotations

from math import isfinite
from statistics import mean, median, stdev
from typing import Any

EXECUTION_METHOD = "descriptive_result_estimate_distribution"
EXECUTION_METHOD_VERSION = "1.0.0"


def execute_descriptive(package_report: dict[str, Any], plan: dict[str, Any]) -> dict[str, Any]:
    if plan.get("plan_status") != "finalized":
        raise ValueError("A finalized analysis plan is required")
    if plan.get("synthesis_approach") != "descriptive":
        raise ValueError("V4.19.0 only executes plans explicitly declared as descriptive")
    report = package_report
    if report.get("preflight_status") == "blocked":
        raise ValueError("Preflight package is blocked")
    pkg = report.get("input_package") or {}
    results = pkg.get("results") or []
    groups = pkg.get("groups") or []
    if not results or not groups:
        raise ValueError("No eligible result groups found in the input package")
    by_id = {r["result_id"]: r for r in results}
    dependency_codes = {"possible_duplicate_results_same_evidence", "possible_shared_cohort_or_dependence"}
    dependency_ids: set[str] = set()
    for warning in report.get("warnings", []):
        if warning.get("code") in dependency_codes:
            dependency_ids.update(warning.get("result_ids", []))
    allowed_measures = set(plan.get("planned_effect_measures") or [])
    outputs = []
    for group in groups:
        dimensions = group.get("dimensions") or {}
        measure = dimensions.get("effect_measure")
        if allowed_measures and measure not in allowed_measures:
            outputs.append({"group_id": group["group_id"], "status": "not_executed", "reason": "effect_measure_not_declared_in_plan", "result_count": len(group.get("result_ids", []))})
            continue
        ids = list(group.get("result_ids") or [])
        if any(rid in dependency_ids for rid in ids):
            outputs.append({"group_id": group["group_id"], "status": "not_aggregated", "reason": "possible_duplicate_or_dependent_results_require_adjudication", "result_count": len(ids), "result_ids": sorted(ids)})
            continue
        values = []
        missing = []
        for rid in ids:
            item = by_id.get(rid)
            estimate = ((item or {}).get("effect") or {}).get("estimate")
            if isinstance(estimate, (int, float)) and not isinstance(estimate, bool) and isfinite(float(estimate)):
                values.append(float(estimate))
            else:
                missing.append(rid)
        if not values:
            outputs.append({"group_id": group["group_id"], "status": "not_executed", "reason": "no_finite_numeric_estimates", "result_count": len(ids), "missing_estimate_result_ids": sorted(missing)})
            continue
        outputs.append({
            "group_id": group["group_id"], "status": "descriptive_summary_only",
            "dimensions": dimensions, "n_result_records": len(values),
            "n_missing_estimates": len(missing), "missing_estimate_result_ids": sorted(missing),
            "estimate_min": min(values), "estimate_max": max(values),
            "estimate_mean": mean(values), "estimate_median": median(values),
            "estimate_sample_sd": stdev(values) if len(values) > 1 else None,
            "result_ids": sorted(ids),
            "interpretation": "Distribution of extracted study-level estimates only; n is the number of result records, not participants or independent studies."
        })
    return {
        "execution_schema": "medusa.synthesis-execution.v1",
        "method": EXECUTION_METHOD, "method_version": EXECUTION_METHOD_VERSION,
        "execution_status": "completed_with_restrictions" if any(x["status"] != "descriptive_summary_only" for x in outputs) else "completed",
        "groups": outputs,
        "limitations": [
            "No pooled effect, meta-analysis, inferential test, confidence interval, or p-value was calculated.",
            "No standard error or variance was derived; no imputation or unit conversion was performed.",
            "Result records are not assumed to be independent participants or independent studies.",
            "Groups with possible duplicate results or shared-cohort dependence were not aggregated.",
            "Descriptive distributions do not establish causality, biological validity, or clinical relevance."
        ],
        "meta_analysis_performed": False, "inferential_analysis_performed": False,
        "pooled_estimate": None
    }
