from __future__ import annotations

from medusa.intelligence.common import base_report, describe, group_by_variable, median_slope_per_subject, validate_points
from medusa.intelligence.types import IntelligencePoint


def analyze_tissue_profile(points: list[IntelligencePoint], parameters: dict | None = None) -> dict:
    rows = validate_points(points)
    selected = [p for p in rows if p.biological_scale == "tissue"]
    if not selected:
        raise ValueError("Tissue Engine requires measurements registered at tissue scale")
    report = base_report("tissue", selected)
    report["features"] = [
        {"variable_code": code, "units": sorted({p.unit for p in values}),
         "summary_by_unit": {unit: describe([p.value for p in values if p.unit == unit])
                             for unit in sorted({p.unit for p in values})},
         "longitudinal_trend_by_unit": {unit: median_slope_per_subject([p for p in values if p.unit == unit], min_timepoints=3)
                                         for unit in sorted({p.unit for p in values})}}
        for code, values in group_by_variable(selected).items()
    ]
    report["histology_interpretation"] = None
    report["interpretation"] = "Summaries of registered tissue-scale numeric features only; no histological grade, fibrosis, architecture score, or regeneration status is inferred."
    return report
