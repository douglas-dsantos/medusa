"""Result-level evidence extraction and synthesis-readiness helpers.

These helpers compare declared estimand characteristics. They do not calculate
pooled effects, meta-analysis, causal effects, or evidence certainty.
"""
from __future__ import annotations

from typing import Any


def result_content(row: Any) -> dict[str, Any]:
    fields = (
        "result_id", "evidence_id", "result_role", "result_label", "source_locator",
        "population_description", "population_taxon_id", "exposure_or_intervention", "comparator",
        "outcome_label", "outcome_ontology_system", "outcome_ontology_code", "timepoint_label",
        "timepoint_value", "timepoint_unit", "analysis_population", "effect_measure", "estimate",
        "standard_error", "ci_lower", "ci_upper", "ci_level", "p_value", "unit",
        "sample_size_total", "sample_size_exposure", "sample_size_comparator", "events_exposure",
        "events_comparator", "contrast_direction", "notes",
    )
    return {field: getattr(row, field) for field in fields}


def synthesis_readiness_payload(results: list[Any], appraisal_coverage: dict[str, list[dict[str, Any]]], study_design_by_result: dict[str, str] | None = None) -> dict[str, Any]:
    """Create conservative, explicit readiness signals for human synthesis review."""
    blockers: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    results_by = {r.result_id: r for r in results}

    def values(field: str) -> set[Any]:
        return {getattr(r, field) for r in results}

    # Dimensions that define whether results address the same declared estimand.
    for label, fields in (
        ("outcome_concept", ("outcome_ontology_system", "outcome_ontology_code")),
        ("effect_measure", ("effect_measure",)),
        ("unit", ("unit",)),
        ("taxon", ("population_taxon_id",)),
        ("timepoint", ("timepoint_value", "timepoint_unit")),
        ("exposure_or_intervention", ("exposure_or_intervention",)),
        ("comparator", ("comparator",)),
        ("analysis_population", ("analysis_population",)),
    ):
        tuple_values = {tuple(getattr(r, f) for f in fields) for r in results}
        if len(tuple_values) > 1:
            issue = {"dimension": label, "values": [list(x) if len(x) > 1 else x[0] for x in sorted(tuple_values, key=lambda v: str(v))]}
            if label in {"outcome_concept", "effect_measure", "unit", "taxon", "timepoint", "exposure_or_intervention", "comparator"}:
                blockers.append({**issue, "code": f"mismatch_{label}", "message": f"Selected results differ in {label.replace('_', ' ')}; no automatic harmonization is applied."})
            else:
                warnings.append({**issue, "code": f"heterogeneous_{label}", "message": f"Selected results differ in {label.replace('_', ' ')}; human review is required."})

    missing_outcomes = [r.result_id for r in results if not r.outcome_ontology_system or not r.outcome_ontology_code]
    if missing_outcomes:
        warnings.append({"code": "outcome_ontology_missing", "result_ids": missing_outcomes,
                         "message": "One or more results lack a coded outcome concept; labels alone are not treated as ontology equivalence."})
    unknown_taxon = [r.result_id for r in results if not r.population_taxon_id]
    if unknown_taxon:
        warnings.append({"code": "taxon_unknown", "result_ids": unknown_taxon,
                         "message": "Taxon is unknown for one or more results."})
    missing_timepoint = [r.result_id for r in results if r.timepoint_value is None or not r.timepoint_unit]
    if missing_timepoint:
        warnings.append({"code": "timepoint_unknown", "result_ids": missing_timepoint,
                         "message": "Follow-up time is not sufficiently specified for all results."})
    missing_sample = [r.result_id for r in results if r.sample_size_total is None]
    if missing_sample:
        warnings.append({"code": "sample_size_missing", "result_ids": missing_sample,
                         "message": "Sample-size denominator is missing for one or more results."})
    not_estimated = [r.result_id for r in results if r.effect_measure == "not_estimated" or r.estimate is None]
    if not_estimated:
        blockers.append({"code": "effect_estimate_missing", "result_ids": not_estimated,
                         "message": "One or more results do not contain an extractable numeric effect estimate."})

    missing_appraisal = [rid for rid in results_by if not appraisal_coverage.get(rid)]
    stale_appraisal = [rid for rid, links in appraisal_coverage.items() if links and not any(x.get("valid") for x in links)]
    if missing_appraisal:
        warnings.append({"code": "appraisal_link_missing", "result_ids": missing_appraisal,
                         "message": "One or more results have no appraisal linked to the exact result label."})
    if stale_appraisal:
        blockers.append({"code": "appraisal_link_stale", "result_ids": stale_appraisal,
                         "message": "One or more result-appraisal links refer to an appraisal whose stored input digest is no longer valid."})

    study_design_by_result = study_design_by_result or {}
    study_designs = sorted({study_design_by_result.get(r.result_id, "unknown") for r in results})
    # Study design is read from each result's parent evidence and supplied by the API.
    if len(study_designs) > 1:
        warnings.append({"code": "study_design_heterogeneity", "study_designs": study_designs,
                         "message": "Study designs differ. A design-specific human synthesis plan is required."})

    if blockers:
        status = "not_comparable" if any(x["code"].startswith("mismatch_") for x in blockers) else "insufficient_information"
    elif warnings:
        status = "partially_comparable"
    else:
        status = "candidate_for_human_synthesis_review"

    return {
        "readiness_status": status,
        "selected_result_count": len(results),
        "result_ids": [r.result_id for r in results],
        "estimand_dimensions": {
            "outcome_concepts": sorted({f"{r.outcome_ontology_system}:{r.outcome_ontology_code}" if r.outcome_ontology_system else "unknown" for r in results}),
            "effect_measures": sorted(values("effect_measure")),
            "units": sorted(values("unit")),
            "taxa": sorted(values("population_taxon_id"), key=lambda x: str(x)),
            "timepoints": sorted({f"{r.timepoint_value} {r.timepoint_unit}" if r.timepoint_value is not None else "unknown" for r in results}),
            "analysis_populations": sorted(values("analysis_population")),
            "study_designs": study_designs,
        },
        "blockers": blockers,
        "warnings": warnings,
        "eligible_for_human_synthesis_review": status == "candidate_for_human_synthesis_review",
        "pooled_estimate": None,
        "meta_analysis_performed": False,
        "automatic_unit_conversion": False,
        "interpretation": "This is a result-level compatibility screen only. Candidate status is not approval for pooling, meta-analysis, causal inference, or a certainty-of-evidence judgement. Human protocol-level review remains mandatory.",
    }
