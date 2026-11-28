from __future__ import annotations

from medusa.intelligence.common import base_report, describe, group_by_variable, validate_points
from medusa.intelligence.types import IntelligencePoint


def analyze_molecular_profile(points: list[IntelligencePoint], parameters: dict | None = None) -> dict:
    rows = validate_points(points)
    selected = [p for p in rows if p.biological_scale == "molecular"]
    if not selected:
        raise ValueError("Molecular Engine requires measurements registered at molecular scale")
    report = base_report("molecular", selected)
    report["features"] = [
        {
            "variable_code": code,
            "units": sorted({p.unit for p in values}),
            "summary_by_unit": {
                unit: describe([p.value for p in values if p.unit == unit])
                for unit in sorted({p.unit for p in values})
            },
        }
        for code, values in group_by_variable(selected).items()
    ]
    report["pathway_activity_score"] = None
    report["interpretation"] = "Univariate molecular summaries only. No pathway activity, mechanism activation, or molecular age is inferred."
    return report
