from __future__ import annotations

from collections import defaultdict
import math
from scipy.stats import spearmanr

from medusa.intelligence.common import base_report, benjamini_hochberg, validate_points
from medusa.intelligence.types import IntelligencePoint

MIN_SUBJECTS_FOR_EXPLORATORY_ASSOCIATION = 10


def analyze_age_associations(points: list[IntelligencePoint], parameters: dict) -> dict:
    """Cross-sectional age-association explorer. It deliberately does not estimate biological age."""
    rows = validate_points(points)
    age_code = parameters.get("age_variable_code")
    target_codes = parameters.get("target_variable_codes") or []
    if not isinstance(age_code, str) or not age_code:
        raise ValueError("age_variable_code is required")
    if not target_codes or not all(isinstance(x, str) for x in target_codes):
        raise ValueError("target_variable_codes must be a non-empty list")
    if age_code in target_codes or len(set(target_codes)) != len(target_codes):
        raise ValueError("Age and target variable codes must be distinct")

    index: dict[tuple[str, str, str], float] = {}
    subject_dates: dict[str, set[str]] = defaultdict(set)
    scales: dict[str, set[str]] = defaultdict(set)
    units: dict[str, set[str]] = defaultdict(set)
    relevant_codes = {age_code, *target_codes}
    for row in rows:
        if row.variable_code not in relevant_codes:
            continue
        key = (row.subject_id, row.collection_date, row.variable_code)
        if key in index:
            raise ValueError("Duplicate subject/date/variable values; aggregate explicitly before analysis")
        index[key] = row.value
        subject_dates[row.subject_id].add(row.collection_date)
        scales[row.variable_code].add(row.biological_scale)
        units[row.variable_code].add(row.unit)

    if any(len(dates) > 1 for dates in subject_dates.values()):
        raise ValueError("Age Engine v0.1 accepts cross-sectional input only; repeated subject visits require a longitudinal model")
    if age_code not in scales:
        raise ValueError("Age variable is absent from selected measurements")
    if not scales[age_code].issubset({"organism"}):
        raise ValueError("age_variable_code must be registered at organism biological scale")
    if len(units[age_code]) != 1:
        raise ValueError("Age variable must use one consistent unit")

    report = base_report("age", rows)
    results = []
    for target_code in target_codes:
        if target_code not in scales:
            results.append({"variable_code": target_code, "status": "not_present_in_inputs"})
            continue
        if len(units[target_code]) != 1:
            raise ValueError(f"Target variable {target_code} has mixed units")
        paired = []
        for row in rows:
            if row.variable_code != target_code:
                continue
            age_value = index.get((row.subject_id, row.collection_date, age_code))
            if age_value is not None:
                paired.append((row.subject_id, age_value, row.value))
        unique_subjects = len({x[0] for x in paired})
        if unique_subjects < MIN_SUBJECTS_FOR_EXPLORATORY_ASSOCIATION:
            results.append({
                "variable_code": target_code,
                "n_subjects": unique_subjects,
                "status": "insufficient_for_exploratory_association",
                "minimum_subjects_for_this_prototype": MIN_SUBJECTS_FOR_EXPLORATORY_ASSOCIATION,
                "spearman_rho": None,
                "p_value_unadjusted": None,
                "q_value_bh": None,
            })
            continue
        age_values = [x[1] for x in paired]
        feature_values = [x[2] for x in paired]
        rho, p_value = spearmanr(age_values, feature_values)
        if not (math.isfinite(float(rho)) and math.isfinite(float(p_value))):
            results.append({"variable_code": target_code, "n_subjects": unique_subjects, "status": "non_estimable_constant_input", "spearman_rho": None, "p_value_unadjusted": None})
            continue
        results.append({
            "variable_code": target_code,
            "n_subjects": unique_subjects,
            "status": "exploratory_cross_sectional_association",
            "spearman_rho": float(rho),
            "p_value_unadjusted": float(p_value),
            "q_value_bh": None,
            "p_value_method": "SciPy Spearman asymptotic approximation; exploratory only",
            "age_unit": next(iter(units[age_code])),
            "feature_unit": next(iter(units[target_code])),
        })
    estimable_indices = [i for i, row in enumerate(results) if row.get("p_value_unadjusted") is not None]
    adjusted = benjamini_hochberg([results[i]["p_value_unadjusted"] for i in estimable_indices])
    for index, q_value in zip(estimable_indices, adjusted):
        results[index]["q_value_bh"] = q_value
    for row in results:
        row.setdefault("q_value_bh", None)
    report.update({
        "analysis": "cross_sectional_chronological_age_association",
        "age_variable_code": age_code,
        "target_results": results,
        "multiple_testing_adjustment": "Benjamini-Hochberg across estimable target variables",
        "p_value_method": "SciPy Spearman asymptotic approximation; exploratory only",
        "biological_age_estimate": None,
        "biological_age_estimate_created": False,
        "interpretation": "Correlation with chronological age is not a biological-age clock, organ-age estimate, causal effect, or proof of rejuvenation.",
    })
    return report
