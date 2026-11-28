from __future__ import annotations

from collections import defaultdict
from typing import Any

import numpy as np
from scipy.stats import linregress

SCENARIOS = (
    "balanced_linear",
    "irregular_visits",
    "high_noise",
    "isolated_outliers",
    "autocorrelated_residuals",
    "nonlinear_trajectory",
    "mcar_missing_visits",
    "informative_dropout",
)


def _subject_slopes(
    rng: np.random.Generator,
    scenario: str,
    *,
    subjects: int = 60,
) -> list[float]:
    nominal_days = np.asarray([0, 30, 60, 90, 120, 150], dtype=float)
    all_slopes: list[float] = []
    true_slopes: list[float] = []
    for subject in range(subjects):
        intercept = rng.normal(0.0, 3.0)
        slope = rng.normal(0.01, 0.003)
        true_slopes.append(float(slope))
        if scenario == "irregular_visits":
            count = int(rng.integers(4, 9))
            days = np.sort(rng.choice(np.arange(0, 181), size=count, replace=False)).astype(float)
        else:
            days = nominal_days.copy()

        if scenario == "informative_dropout" and slope > 0.01:
            # Individuals with larger positive slopes are less likely to remain observed.
            if rng.random() < 0.75:
                days = days[:2]

        noise_sd = 1.5 if scenario == "high_noise" else 0.5
        innovations = rng.normal(0.0, noise_sd, size=len(days))
        if scenario == "autocorrelated_residuals":
            residuals = np.zeros(len(days), dtype=float)
            residuals[0] = innovations[0]
            for j in range(1, len(days)):
                residuals[j] = 0.75 * residuals[j - 1] + innovations[j]
        else:
            residuals = innovations

        values = intercept + slope * days
        if scenario == "nonlinear_trajectory":
            values = values + 1.2 * (days / 180.0) ** 2
        values = values + residuals
        if scenario == "isolated_outliers" and subject % 10 == 0 and len(values) > 3:
            values[3] += 8.0

        if scenario == "mcar_missing_visits":
            keep = np.ones(len(days), dtype=bool)
            keep[1:] = rng.random(len(days) - 1) >= 0.25
            days, values = days[keep], values[keep]
        if len(days) < 3:
            continue
        try:
            estimate = float(linregress(days, values).slope)
        except ValueError:
            continue
        if np.isfinite(estimate):
            all_slopes.append(estimate)

    return all_slopes


def run_longitudinal_sensitivity_simulation(
    *, seed: int = 2026, repetitions: int = 200, subjects_per_repetition: int = 60
) -> dict[str, Any]:
    """Stress-test descriptive OLS summaries on known synthetic trajectories only."""
    if isinstance(repetitions, bool) or repetitions < 10 or repetitions > 5000:
        raise ValueError("repetitions must be between 10 and 5000")
    if isinstance(subjects_per_repetition, bool) or subjects_per_repetition < 10 or subjects_per_repetition > 1000:
        raise ValueError("subjects_per_repetition must be between 10 and 1000")
    rng = np.random.default_rng(seed)
    results = []
    for scenario in SCENARIOS:
        repetition_medians: list[float] = []
        eligible_counts: list[int] = []
        for _ in range(repetitions):
            slopes = _subject_slopes(rng, scenario, subjects=subjects_per_repetition)
            if slopes:
                repetition_medians.append(float(np.median(slopes)))
                eligible_counts.append(len(slopes))
        estimate_mean = float(np.mean(repetition_medians)) if repetition_medians else None
        estimate_sd = float(np.std(repetition_medians, ddof=1)) if len(repetition_medians) > 1 else None
        item = {
            "scenario": scenario,
            "repetitions_completed": len(repetition_medians),
            "median_of_repetition_medians_per_day": estimate_mean,
            "between_repetition_sd_per_day": estimate_sd,
            "mean_eligible_subjects": float(np.mean(eligible_counts)) if eligible_counts else 0.0,
            "reference_population_median_slope_per_day": 0.01,
            "note": "Nonlinear trajectories do not have one constant true slope; other scenarios use a generated random-slope distribution centered at 0.01 units/day.",
        }
        if scenario != "nonlinear_trajectory" and estimate_mean is not None:
            item["descriptive_difference_from_reference_per_day"] = float(estimate_mean - 0.01)
        else:
            item["descriptive_difference_from_reference_per_day"] = None
        results.append(item)
    return {
        "simulation_name": "MEDUSA_V3.3.2_longitudinal_OLS_sensitivity",
        "seed": seed,
        "repetitions": repetitions,
        "subjects_per_repetition": subjects_per_repetition,
        "scenarios": results,
        "scope": "software-method stress testing with generated values only",
        "not_evidence_of": ["biological validity", "clinical accuracy", "causality", "biological aging", "rejuvenation"],
    }
