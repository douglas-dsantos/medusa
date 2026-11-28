"""Study-design appraisal profiles and transparent comparison helpers.

This module intentionally does not reproduce external tool questionnaires,
proprietary signalling questions, or judgement algorithms. External tool use is
captured as reviewer-entered metadata and judgements only.
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any


PROFILE_VERSION = "1.0.0"

# Reporting guidelines are explicitly not risk-of-bias instruments. External
# risk-of-bias tools are referenced but not embedded or algorithmically cloned.
_PROFILES: dict[str, dict[str, Any]] = {
    "observational_cohort_reporting": {
        "profile_code": "observational_cohort_reporting", "label": "Observational cohort reporting",
        "study_design": "observational", "assessment_kind": "reporting_completeness",
        "framework_code": "STROBE", "framework_name": "STROBE", "framework_version": "2007",
        "framework_status": "published_guideline", "framework_role": "reporting_guideline_not_risk_of_bias_tool",
        "reference_url": "https://www.strobe-statement.org/",
        "purpose": "Descriptive completeness of reporting for cohort studies; not a study-quality score.",
        "domain_codes": ["design_reporting", "setting_periods", "participant_selection", "variables_confounders",
            "data_sources_measurement", "bias_methods", "study_size", "quantitative_variables", "statistical_methods",
            "missing_data", "follow_up", "participant_flow", "descriptive_data", "outcome_data", "main_results",
            "sensitivity_analyses", "limitations", "generalisability", "funding"],
        "judgement_vocabulary": ["reported", "partially_reported", "not_reported", "unclear", "not_applicable"],
        "supports_sensitivity": False, "external_tool_capture": False,
    },
    "observational_case_control_reporting": {
        "profile_code": "observational_case_control_reporting", "label": "Observational case-control reporting",
        "study_design": "observational", "assessment_kind": "reporting_completeness",
        "framework_code": "STROBE", "framework_name": "STROBE", "framework_version": "2007",
        "framework_status": "published_guideline", "framework_role": "reporting_guideline_not_risk_of_bias_tool",
        "reference_url": "https://www.strobe-statement.org/",
        "purpose": "Descriptive completeness of reporting for case-control studies; not a study-quality score.",
        "domain_codes": ["design_reporting", "setting_periods", "case_control_selection", "matching", "variables_confounders",
            "data_sources_measurement", "bias_methods", "study_size", "quantitative_variables", "statistical_methods",
            "missing_data", "participant_flow", "descriptive_data", "exposure_categories", "main_results",
            "sensitivity_analyses", "limitations", "generalisability", "funding"],
        "judgement_vocabulary": ["reported", "partially_reported", "not_reported", "unclear", "not_applicable"],
        "supports_sensitivity": False, "external_tool_capture": False,
    },
    "observational_cross_sectional_reporting": {
        "profile_code": "observational_cross_sectional_reporting", "label": "Observational cross-sectional reporting",
        "study_design": "observational", "assessment_kind": "reporting_completeness",
        "framework_code": "STROBE", "framework_name": "STROBE", "framework_version": "2007",
        "framework_status": "published_guideline", "framework_role": "reporting_guideline_not_risk_of_bias_tool",
        "reference_url": "https://www.strobe-statement.org/",
        "purpose": "Descriptive completeness of reporting for cross-sectional studies; not a study-quality score.",
        "domain_codes": ["design_reporting", "setting_periods", "participant_selection", "variables_confounders",
            "data_sources_measurement", "bias_methods", "study_size", "quantitative_variables", "statistical_methods",
            "missing_data", "participant_flow", "descriptive_data", "outcome_data", "main_results",
            "sensitivity_analyses", "limitations", "generalisability", "funding"],
        "judgement_vocabulary": ["reported", "partially_reported", "not_reported", "unclear", "not_applicable"],
        "supports_sensitivity": False, "external_tool_capture": False,
    },
    "randomized_parallel_trial_rob2_capture": {
        "profile_code": "randomized_parallel_trial_rob2_capture", "label": "Randomized parallel-group trial — external RoB 2 capture",
        "study_design": "interventional_experimental", "assessment_kind": "external_risk_of_bias_capture",
        "framework_code": "ROB2", "framework_name": "Cochrane RoB 2", "framework_version": "reviewer_supplied",
        "framework_status": "published_tool", "framework_role": "external_tool_reference_only",
        "reference_url": "https://www.riskofbias.info/welcome/rob-2-0-tool",
        "purpose": "Record reviewer-entered results from the appropriate RoB 2 variant for a specific trial result.",
        "domain_codes": [], "domain_mode": "reviewer_defined_external_domains",
        "judgement_vocabulary": ["low_concern", "some_concerns", "high_concern", "unclear", "not_assessed", "not_applicable"],
        "supports_sensitivity": True, "external_tool_capture": True,
        "limitations": ["MEDUSA does not reproduce RoB 2 signalling questions or judgement algorithms.",
            "Select the appropriate version for individually randomized, cluster-randomized or crossover designs.",
            "Assessment is result-specific; record the precise result and variant."],
    },
    "nonrandomized_intervention_cohort_robins_i_v2_capture": {
        "profile_code": "nonrandomized_intervention_cohort_robins_i_v2_capture", "label": "Non-randomized intervention cohort — external ROBINS-I V2 capture",
        "study_design": "observational", "assessment_kind": "external_risk_of_bias_capture",
        "framework_code": "ROBINS_I_V2", "framework_name": "ROBINS-I V2", "framework_version": "2025-11-20-draft",
        "framework_status": "draft_subject_to_change", "framework_role": "external_tool_reference_only",
        "reference_url": "https://www.riskofbias.info/welcome/robins-i-v2",
        "purpose": "Capture reviewer-entered results from the currently published draft for eligible non-randomized intervention follow-up cohort studies.",
        "domain_codes": [], "domain_mode": "reviewer_defined_external_domains",
        "judgement_vocabulary": ["low_concern", "some_concerns", "high_concern", "unclear", "not_assessed", "not_applicable"],
        "supports_sensitivity": True, "external_tool_capture": True,
        "limitations": ["The referenced November 2025 version is a draft subject to change.",
            "MEDUSA does not reproduce the tool's signalling questions or algorithms.",
            "Do not use this profile for randomized trials, cross-sectional studies or interventions outside its stated scope."],
    },
    "animal_in_vivo_reporting_arrive": {
        "profile_code": "animal_in_vivo_reporting_arrive", "label": "Animal in-vivo reporting — ARRIVE 2.0",
        "study_design": "interventional_experimental", "assessment_kind": "reporting_completeness",
        "framework_code": "ARRIVE_2_0", "framework_name": "ARRIVE 2.0 Essential 10 / Recommended Set",
        "framework_version": "2.0", "framework_status": "published_guideline",
        "framework_role": "reporting_guideline_not_risk_of_bias_tool",
        "reference_url": "https://arriveguidelines.org/arrive-guidelines",
        "purpose": "Descriptive reporting completeness for animal research; not an automatic risk-of-bias judgement.",
        "domain_codes": ["study_design", "sample_size", "inclusion_exclusion", "randomization_reporting", "blinding_reporting",
            "outcome_measures", "statistical_methods", "experimental_animals", "procedures", "results"],
        "judgement_vocabulary": ["reported", "partially_reported", "not_reported", "unclear", "not_applicable"],
        "supports_sensitivity": False, "external_tool_capture": False,
        "limitations": ["ARRIVE is a reporting guideline; completing its items does not certify low risk of bias."],
    },
    "systematic_review_reporting_prisma2020": {
        "profile_code": "systematic_review_reporting_prisma2020", "label": "Systematic review reporting — PRISMA 2020",
        "study_design": "systematic_review", "assessment_kind": "reporting_completeness",
        "framework_code": "PRISMA_2020", "framework_name": "PRISMA 2020", "framework_version": "2020",
        "framework_status": "published_guideline", "framework_role": "reporting_guideline_not_risk_of_bias_tool",
        "reference_url": "https://www.prisma-statement.org/prisma-2020",
        "purpose": "Descriptive reporting completeness for systematic reviews; not a risk-of-bias or certainty-of-evidence tool.",
        "domain_codes": ["eligibility_criteria", "information_sources", "search_methods", "selection_process", "data_collection",
            "data_items", "risk_of_bias_methods_reporting", "synthesis_methods", "reporting_bias_assessment",
            "certainty_assessment_reporting", "study_flow", "study_characteristics", "results_synthesis", "limitations", "funding"],
        "judgement_vocabulary": ["reported", "partially_reported", "not_reported", "unclear", "not_applicable"],
        "supports_sensitivity": False, "external_tool_capture": False,
    },
    "in_vitro_experiment_internal": {
        "profile_code": "in_vitro_experiment_internal", "label": "In-vitro experimental reproducibility signals",
        "study_design": "in_vitro", "assessment_kind": "methodological_appraisal",
        "framework_code": "MEDUSA_IN_VITRO_SIGNALS", "framework_name": "MEDUSA internal in-vitro signals",
        "framework_version": "1.0.0", "framework_status": "internal_descriptive_framework",
        "framework_role": "internal_signal_framework", "reference_url": None,
        "purpose": "Domain-specific descriptive appraisal; not a validated risk-of-bias instrument.",
        "domain_codes": ["biological_replicates", "cell_line_identity", "contamination_control", "passage_reporting",
            "randomization", "blinding", "measurement_validity", "batch_effects", "statistical_plan", "protocol_detail"],
        "judgement_vocabulary": ["low_concern", "some_concerns", "high_concern", "unclear", "not_assessed", "not_applicable"],
        "supports_sensitivity": True, "external_tool_capture": False,
    },
    "computational_study_internal": {
        "profile_code": "computational_study_internal", "label": "Computational study reproducibility signals",
        "study_design": "in_silico", "assessment_kind": "reproducibility_appraisal",
        "framework_code": "MEDUSA_COMPUTATIONAL_SIGNALS", "framework_name": "MEDUSA internal computational signals",
        "framework_version": "1.0.0", "framework_status": "internal_descriptive_framework",
        "framework_role": "internal_signal_framework", "reference_url": None,
        "purpose": "Domain-specific descriptive appraisal; not a validated reproducibility or risk-of-bias instrument.",
        "domain_codes": ["code_versioning", "data_provenance", "preprocessing_transparency", "parameter_reporting",
            "validation_strategy", "data_leakage_controls", "uncertainty_reporting", "environment_capture", "reproduction_materials"],
        "judgement_vocabulary": ["low_concern", "some_concerns", "high_concern", "unclear", "not_assessed", "not_applicable"],
        "supports_sensitivity": True, "external_tool_capture": False,
    },
}


def list_profiles(study_design: str | None = None) -> list[dict[str, Any]]:
    profiles = []
    for value in _PROFILES.values():
        if study_design and value["study_design"] != study_design:
            continue
        profiles.append(deepcopy(value))
    return profiles


def get_profile(profile_code: str) -> dict[str, Any] | None:
    value = _PROFILES.get(profile_code)
    return deepcopy(value) if value else None


def validate_profile_domains(profile: dict[str, Any], domains: list[dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    codes = [item["domain_code"] for item in domains]
    if len(codes) != len(set(codes)):
        errors.append("domain_code values must be unique within an appraisal")
    allowed = set(profile.get("domain_codes", []))
    if profile.get("domain_mode") == "reviewer_defined_external_domains":
        if not domains:
            errors.append("At least one reviewer-defined external domain is required")
    else:
        unknown = sorted(set(codes) - allowed)
        if unknown:
            errors.append(f"Unsupported domains for profile: {unknown}")
        missing = sorted(allowed - set(codes))
        if missing:
            errors.append(f"Required profile domains are missing: {missing}")
    vocabulary = set(profile["judgement_vocabulary"])
    for item in domains:
        if item["judgement"] not in vocabulary:
            errors.append(f"Unsupported judgement '{item['judgement']}' for domain '{item['domain_code']}'")
        if item["judgement"] == "not_applicable" and len(item.get("applicability_basis", "").strip()) < 10:
            errors.append(f"not_applicable requires an applicability_basis for '{item['domain_code']}'")
        if profile.get("domain_mode") == "reviewer_defined_external_domains" and not item.get("external_judgement"):
            errors.append(f"external_judgement is required for external domain '{item['domain_code']}'")
    return errors


def compare_appraisals_payloads(assessments: list[dict[str, Any]]) -> dict[str, Any]:
    domains_by_code: dict[str, list[dict[str, Any]]] = {}
    for assessment in assessments:
        for item in assessment["domains"]:
            domains_by_code.setdefault(item["domain_code"], []).append({
                "assessment_id": assessment["assessment_id"],
                "assessor_id": assessment["assessor_id"],
                "judgement": item["judgement"],
                "external_judgement": item.get("external_judgement"),
            })
    details = []
    disagreement_count = 0
    agreement_count = 0
    coverage_gap_count = 0
    for code, records in sorted(domains_by_code.items()):
        judgements = {item["judgement"] for item in records}
        raw_judgements = {item.get("external_judgement") for item in records if item.get("external_judgement") is not None}
        if len(records) < len(assessments):
            status = "coverage_difference"
            coverage_gap_count += 1
        elif len(judgements) == 1 and len(raw_judgements) <= 1:
            status = "agreement"
            agreement_count += 1
        else:
            status = "disagreement"
            disagreement_count += 1
        details.append({"domain_code": code, "status": status, "assessments": records,
                        "distinct_normalized_judgements": sorted(judgements),
                        "distinct_external_judgements": sorted(raw_judgements)})
    comparable_domains = agreement_count + disagreement_count
    return {
        "assessment_ids": [item["assessment_id"] for item in assessments],
        "assessor_ids": sorted({item["assessor_id"] for item in assessments}),
        "profile_code": assessments[0]["profile_code"],
        "target_result": assessments[0]["target_result"],
        "domain_comparisons": details,
        "summary": {"domain_count": len(details), "agreement_count": agreement_count,
                    "disagreement_count": disagreement_count, "coverage_difference_count": coverage_gap_count,
                    "exact_agreement_ratio": (agreement_count / comparable_domains) if comparable_domains else None},
        "interpretation": "Descriptive reviewer comparison only. No consensus is inferred, no disagreements are auto-resolved, and the ratio is not a validated inter-rater reliability statistic.",
    }


def sensitivity_payload(assessment: dict[str, Any]) -> dict[str, Any]:
    profiles = get_profile(assessment["profile_code"])
    if not profiles or not profiles.get("supports_sensitivity"):
        raise ValueError("Sensitivity scenarios are not supported for this reporting-only profile")
    unknown_states = {"unclear", "not_assessed"}
    scenarios = {}
    for scenario, substitute in (("exclude_unknown", None), ("optimistic_bound", "low_concern"), ("pessimistic_bound", "high_concern")):
        counts: dict[str, int] = {}
        included = 0
        excluded = 0
        for item in assessment["domains"]:
            judgement = item["judgement"]
            if judgement in unknown_states and substitute is None:
                excluded += 1
                continue
            if judgement in unknown_states:
                judgement = substitute
            counts[judgement] = counts.get(judgement, 0) + 1
            included += 1
        scenarios[scenario] = {"judgement_counts": counts, "included_domain_count": included,
                               "excluded_unknown_domain_count": excluded,
                               "composite_score": None, "overall_risk_judgement": None}
    return {
        "assessment_id": assessment["assessment_id"], "profile_code": assessment["profile_code"],
        "target_result": assessment["target_result"], "input_digest": assessment["input_digest"],
        "unknown_states_subject_to_sensitivity": sorted(unknown_states), "scenarios": scenarios,
        "interpretation": "Scenario bounds for unclear/not-assessed domains only. Not observed truth, a pooled estimate, a composite score or an overall risk-of-bias judgement. 'not_reported' and 'not_applicable' remain distinct.",
    }
