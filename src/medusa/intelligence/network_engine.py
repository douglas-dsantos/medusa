from __future__ import annotations

from collections import defaultdict
import math
from itertools import combinations
from scipy.stats import spearmanr

from medusa.intelligence.common import base_report, benjamini_hochberg, validate_points
from medusa.intelligence.types import IntelligencePoint

MIN_SUBJECTS_FOR_NETWORK_ASSOCIATION = 10


def analyze_network_associations(points: list[IntelligencePoint], parameters: dict) -> dict:
    rows = validate_points(points)
    codes = parameters.get("variable_codes") or []
    if len(codes) < 2 or len(set(codes)) != len(codes):
        raise ValueError("variable_codes must contain at least two unique variables")
    index: dict[tuple[str, str, str], float] = {}
    subject_dates: dict[str, set[str]] = defaultdict(set)
    units: dict[str, set[str]] = defaultdict(set)
    for p in rows:
        if p.variable_code not in codes:
            continue
        key = (p.subject_id, p.collection_date, p.variable_code)
        if key in index:
            raise ValueError("Duplicate subject/date/variable; resolve replicates before network analysis")
        index[key] = p.value
        subject_dates[p.subject_id].add(p.collection_date)
        units[p.variable_code].add(p.unit)
    if any(len(dates) > 1 for dates in subject_dates.values()):
        raise ValueError("Network Engine v0.1 accepts cross-sectional input only; repeated subject visits require a longitudinal model")
    mixed_units = [code for code in codes if len(units[code]) > 1]
    if mixed_units:
        raise ValueError(f"Network variables must use one unit each; mixed units found for: {mixed_units}")
    results = []
    p_values = []
    for left, right in combinations(codes, 2):
        pairs = []
        for p in rows:
            if p.variable_code != left:
                continue
            other = index.get((p.subject_id, p.collection_date, right))
            if other is not None:
                pairs.append((p.subject_id, p.value, other))
        n = len({x[0] for x in pairs})
        if n < MIN_SUBJECTS_FOR_NETWORK_ASSOCIATION:
            results.append({
                "variable_a": left, "variable_b": right, "n_subjects": n,
                "status": "insufficient_for_exploratory_association",
                "spearman_rho": None, "p_value_unadjusted": None, "q_value_bh": None,
            })
            continue
        rho, p_value = spearmanr([x[1] for x in pairs], [x[2] for x in pairs])
        if not (math.isfinite(float(rho)) and math.isfinite(float(p_value))):
            results.append({"variable_a": left, "variable_b": right, "n_subjects": n, "status": "non_estimable_constant_input", "spearman_rho": None, "p_value_unadjusted": None, "q_value_bh": None})
            continue
        result = {
            "variable_a": left, "variable_b": right, "n_subjects": n,
            "status": "exploratory_pairwise_association",
            "spearman_rho": float(rho), "p_value_unadjusted": float(p_value),
            "q_value_bh": None,
            "p_value_method": "SciPy Spearman asymptotic approximation; exploratory only",
            "unit_a": sorted(units[left]), "unit_b": sorted(units[right]),
        }
        p_values.append(float(p_value))
        results.append(result)
    valid_indices = [i for i, row in enumerate(results) if row["p_value_unadjusted"] is not None]
    for idx, q_value in zip(valid_indices, benjamini_hochberg(p_values)):
        results[idx]["q_value_bh"] = q_value
    report = base_report("network", rows)
    report.update({
        "analysis": "cross_sectional_pairwise_spearman_associations",
        "matching_rule": "same_subject_and_collection_date",
        "minimum_subjects_per_pair": MIN_SUBJECTS_FOR_NETWORK_ASSOCIATION,
        "multiple_testing_adjustment": "Benjamini-Hochberg across estimable pairs",
        "p_value_method": "SciPy Spearman asymptotic approximation; exploratory only",
        "associations": results,
        "causal_edges_inferred": [],
        "interpretation": "Exploratory cross-sectional associations only. Correlations do not establish direction, temporal precedence, inter-organ causation, or biological communication pathways.",
    })
    return report
