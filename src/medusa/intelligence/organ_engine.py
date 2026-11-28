from __future__ import annotations

from medusa.intelligence.common import BIOLOGICAL_SCALES, base_report, validate_points
from medusa.intelligence.types import IntelligencePoint


def analyze_domain_profile(points: list[IntelligencePoint], parameters: dict) -> dict:
    rows = validate_points(points)
    domain_id = parameters.get("domain_id")
    if not isinstance(domain_id, str) or not domain_id:
        raise ValueError("domain_id is required")
    selected = [p for p in rows if p.domain_id == domain_id]
    if not selected:
        raise ValueError("No selected measurements belong to domain_id")
    report = base_report("organ", selected)
    present = {p.biological_scale for p in selected}
    scales = []
    for scale in BIOLOGICAL_SCALES:
        group = [p for p in selected if p.biological_scale == scale]
        scales.append({
            "biological_scale": scale,
            "available": bool(group),
            "measurement_count": len(group),
            "variable_codes": sorted({p.variable_code for p in group}),
            "subject_count": len({p.subject_id for p in group}),
        })
    report.update({
        "domain_id": domain_id,
        "scale_coverage": scales,
        "available_scales": sorted(present),
        "missing_scales": [scale for scale in BIOLOGICAL_SCALES if scale not in present],
        "coverage_fraction": len(present.intersection(BIOLOGICAL_SCALES)) / len(BIOLOGICAL_SCALES),
        "composite_organ_score": None,
        "organ_age_estimate": None,
        "interpretation": "Coverage fraction describes which measurement scales are present; it is not a measure of organ health or completeness of biological assessment.",
    })
    return report
