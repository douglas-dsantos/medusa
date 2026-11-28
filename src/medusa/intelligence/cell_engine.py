from __future__ import annotations

from collections import defaultdict
import math

from medusa.intelligence.common import base_report, describe, group_by_variable, validate_points
from medusa.intelligence.types import IntelligencePoint


def analyze_cell_profile(points: list[IntelligencePoint], parameters: dict | None = None) -> dict:
    parameters = parameters or {}
    rows = validate_points(points)
    selected = [p for p in rows if p.biological_scale == "cellular"]
    if not selected:
        raise ValueError("Cell Engine requires measurements registered at cellular scale")
    report = base_report("cell", selected)
    report["features"] = [
        {"variable_code": code, "units": sorted({p.unit for p in values}),
         "summary_by_unit": {unit: describe([p.value for p in values if p.unit == unit])
                             for unit in sorted({p.unit for p in values})}}
        for code, values in group_by_variable(selected).items()
    ]

    codes = parameters.get("composition_variable_codes") or []
    composition_report = {"status": "not_requested"}
    if codes:
        if len(codes) < 2 or len(set(codes)) != len(codes):
            raise ValueError("composition_variable_codes must contain at least two unique variables")
        expected_total = parameters.get("composition_total")
        if expected_total not in (1, 100):
            raise ValueError("composition_total must be explicitly 1 or 100")
        selected_comp = [p for p in selected if p.variable_code in set(codes)]
        if set(p.variable_code for p in selected_comp) != set(codes):
            raise ValueError("Every composition variable must be present in the selected measurements")
        unit_set = {p.unit for p in selected_comp}
        if len(unit_set) != 1:
            raise ValueError("Cell composition variables must use the same unit")
        grouped: dict[tuple[str, str], dict[str, float]] = defaultdict(dict)
        for p in selected_comp:
            key = (p.subject_id, p.collection_date)
            if p.variable_code in grouped[key]:
                raise ValueError("Duplicate cell composition variable per subject/date")
            if p.value < 0:
                raise ValueError("Cell composition values cannot be negative")
            grouped[key][p.variable_code] = p.value
        records = []
        tolerance = float(parameters.get("composition_tolerance", 0.02 if expected_total == 1 else 2.0))
        for (subject_id, date), composition in grouped.items():
            if set(composition) != set(codes):
                records.append({"collection_date": date, "status": "incomplete_composition"})
                continue
            total = sum(composition.values())
            if abs(total - expected_total) > tolerance or total <= 0:
                records.append({"collection_date": date, "status": "composition_total_out_of_tolerance", "observed_total": total})
                continue
            proportions = [value / total for value in composition.values()]
            shannon = -sum(p * math.log(p) for p in proportions if p > 0)
            simpson = 1 - sum(p * p for p in proportions)
            records.append({
                "collection_date": date,
                "status": "descriptive_composition_validated",
                "observed_total": total,
                "shannon_entropy": shannon,
                "simpson_diversity": simpson,
            })
        valid = [x for x in records if x["status"] == "descriptive_composition_validated"]
        composition_report = {
            "status": "computed_descriptive_diversity" if valid else "no_valid_compositions",
            "variable_codes": codes,
            "composition_total_expected": expected_total,
            "tolerance": tolerance,
            "valid_compositions": len(valid),
            "excluded_compositions": len(records) - len(valid),
            "shannon_entropy_summary": describe([x["shannon_entropy"] for x in valid]),
            "simpson_diversity_summary": describe([x["simpson_diversity"] for x in valid]),
            "records": records,
            "interpretation": "Composition diversity is not a measure of tissue health, senescence, regeneration, or cell function.",
        }
    report["cell_composition"] = composition_report
    report["cell_state_classifier"] = None
    report["interpretation"] = "Cellular-scale summaries only. Cell identity, senescence, stemness, and functional state are not inferred without validated assays."
    return report
