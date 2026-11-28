from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Iterable
import math
import numpy as np

from medusa.intelligence.types import IntelligencePoint

ENGINE_VERSION = "0.1.0"

# These are representation axes, not validated biological scores.
BIOLOGICAL_SCALES = ("molecular", "cellular", "tissue", "organ", "system")


def validate_points(points: Iterable[IntelligencePoint]) -> list[IntelligencePoint]:
    rows = list(points)
    if not rows:
        raise ValueError("At least one eligible measurement is required")
    dataset_ids = {p.dataset_id for p in rows}
    if len(dataset_ids) != 1:
        raise ValueError("All measurements must belong to the same dataset")
    if any(not math.isfinite(p.value) for p in rows):
        raise ValueError("Measurements must contain finite values")
    return rows


def describe(values: Iterable[float]) -> dict:
    arr = np.asarray(list(values), dtype=float)
    if arr.size == 0:
        return {"n": 0, "mean": None, "median": None, "sd": None, "min": None, "max": None, "q25": None, "q75": None}
    if not np.all(np.isfinite(arr)):
        raise ValueError("Summary values must be finite")
    return {
        "n": int(arr.size),
        "mean": float(np.mean(arr)),
        "median": float(np.median(arr)),
        "sd": float(np.std(arr, ddof=1)) if arr.size > 1 else None,
        "min": float(np.min(arr)),
        "max": float(np.max(arr)),
        "q25": float(np.quantile(arr, 0.25)),
        "q75": float(np.quantile(arr, 0.75)),
    }


def group_by_variable(points: Iterable[IntelligencePoint]) -> dict[str, list[IntelligencePoint]]:
    grouped: dict[str, list[IntelligencePoint]] = defaultdict(list)
    for point in points:
        grouped[point.variable_code].append(point)
    return dict(sorted(grouped.items()))


def base_report(engine_name: str, points: list[IntelligencePoint], status: str = "completed") -> dict:
    return {
        "engine_name": engine_name,
        "engine_version": ENGINE_VERSION,
        "status": status,
        "inference_level": "descriptive_or_exploratory",
        "input_measurement_count": len(points),
        "subject_count": len({p.subject_id for p in points}),
        "dataset_id": points[0].dataset_id if points else None,
        "provenance_counts": {
            provenance: sum(p.provenance == provenance for p in points)
            for provenance in ("observed", "derived", "estimated", "simulated")
        },
        "quality_counts": {
            quality: sum(p.quality_status == quality for p in points)
            for quality in ("valid", "review", "rejected")
        },
        "limitations": [
            "Research prototype; outputs are not clinical interpretations.",
            "No universal biological-age or rejuvenation score is calculated.",
            "Associations and descriptive summaries do not establish causality.",
        ],
    }


def median_slope_per_subject(points: list[IntelligencePoint], min_timepoints: int = 3) -> dict:
    """Descriptive least-squares slope per subject, expressed in units/day."""
    by_subject: dict[str, list[IntelligencePoint]] = defaultdict(list)
    for point in points:
        by_subject[point.subject_id].append(point)

    slopes: list[float] = []
    eligible = 0
    for subject_rows in by_subject.values():
        # Same-day replicates are averaged; this aggregation is explicit in the report.
        by_day: dict[str, list[float]] = defaultdict(list)
        for row in subject_rows:
            by_day[row.collection_date].append(row.value)
        if len(by_day) < min_timepoints:
            continue
        dates = [datetime.fromisoformat(day) for day in sorted(by_day)]
        origin = dates[0]
        x = np.asarray([(d - origin).days for d in dates], dtype=float)
        y = np.asarray([float(np.mean(by_day[d.date().isoformat()])) for d in dates], dtype=float)
        if len(np.unique(x)) < min_timepoints:
            continue
        slope = float(np.polyfit(x, y, 1)[0])
        if math.isfinite(slope):
            slopes.append(slope)
            eligible += 1
    return {
        "subjects_with_estimable_descriptive_slope": eligible,
        "minimum_distinct_timepoints": min_timepoints,
        "aggregation": "mean_of_same_subject_same_day_replicates",
        "unit": "variable_unit_per_day",
        "slope_distribution": describe(slopes),
        "interpretation": "Descriptive within-subject trend; not a causal effect or a validated rate-of-aging measure.",
    }


def benjamini_hochberg(p_values: list[float]) -> list[float]:
    """Return BH-adjusted q-values in the input order."""
    if not p_values:
        return []
    p = np.asarray(p_values, dtype=float)
    if not np.all(np.isfinite(p)) or np.any((p < 0) | (p > 1)):
        raise ValueError("p_values must be finite probabilities in [0, 1]")
    order = np.argsort(p)
    adjusted = np.empty_like(p)
    running = 1.0
    m = len(p)
    for rank_index in range(m - 1, -1, -1):
        original_index = int(order[rank_index])
        rank = rank_index + 1
        running = min(running, float(p[original_index]) * m / rank)
        adjusted[original_index] = min(1.0, running)
    return [float(x) for x in adjusted]
