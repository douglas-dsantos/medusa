from datetime import datetime, timedelta, timezone

import pytest

from medusa.intelligence.longitudinal_engine import analyze_longitudinal_trajectories
from medusa.intelligence.types import IntelligencePoint


def point(mid, subject, code, value, day, unit="a.u.", domain="DOM-001"):
    return IntelligencePoint(
        measurement_id=mid,
        subject_id=subject,
        dataset_id="DATASET-LONG-SYN-001",
        domain_id=domain,
        variable_code=code,
        value=float(value),
        unit=unit,
        observed_at=datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(days=day),
        provenance="observed",
        quality_status="valid",
        biological_scale="tissue",
    )


def test_longitudinal_engine_estimates_participant_slopes_and_bootstraps_participants():
    rows = []
    for i in range(6):
        for j, day in enumerate((0, 30, 60, 90)):
            rows.append(point(f"M-{i}-{j}", f"S-{i}", "FEATURE_X", 10 + i + 0.02 * day, day))
    report = analyze_longitudinal_trajectories(rows, {
        "variable_codes": ["FEATURE_X"],
        "minimum_distinct_timepoints": 3,
        "bootstrap_replicates": 500,
        "bootstrap_seed": 42,
    })
    feature = report["features"][0]
    assert feature["status"] == "descriptive_cohort_summary"
    assert feature["subject_count_with_estimable_trajectory"] == 6
    assert feature["individual_slope_distribution_per_day"]["median"] == pytest.approx(0.02)
    assert feature["individual_slope_distribution_per_30_days"]["median"] == pytest.approx(0.6)
    assert feature["individual_slope_distribution_per_30_days"]["n"] == 6
    assert feature["cohort_median_slope_bootstrap_interval_95_per_day"]["seed"] == 42
    assert feature["cohort_median_slope_bootstrap_interval_95_per_30_days"]["lower"] == pytest.approx(
        feature["cohort_median_slope_bootstrap_interval_95_per_day"]["lower"] * 30
    )
    assert report["biological_aging_rate_estimated"] is False
    assert report["causal_effect_estimated"] is False


def test_longitudinal_engine_aggregates_same_day_replicates_and_retains_counts():
    rows = [
        point("M1", "S1", "FEATURE_X", 0, 0),
        point("M2", "S1", "FEATURE_X", 2, 0),
        point("M3", "S1", "FEATURE_X", 3, 10),
        point("M4", "S1", "FEATURE_X", 5, 20),
    ]
    feature = analyze_longitudinal_trajectories(rows, {"variable_codes": ["FEATURE_X"]})["features"][0]
    trajectory = feature["individual_trajectories"][0]
    assert trajectory["raw_measurement_count"] == 4
    assert trajectory["same_day_replicates_aggregated"] == 1
    assert trajectory["distinct_timepoints"] == 3
    assert trajectory["baseline_value"] == pytest.approx(1.0)
    assert trajectory["slope_per_day"] == pytest.approx(0.2)


def test_longitudinal_engine_marks_subjects_with_too_few_visits():
    rows = [point("M1", "S1", "FEATURE_X", 1, 0), point("M2", "S1", "FEATURE_X", 2, 30)]
    feature = analyze_longitudinal_trajectories(rows, {"variable_codes": ["FEATURE_X"]})["features"][0]
    trajectory = feature["individual_trajectories"][0]
    assert trajectory["status"] == "insufficient_timepoints"
    assert trajectory["slope_per_day"] is None
    assert feature["status"] == "insufficient_longitudinal_data"


def test_longitudinal_engine_applies_minimum_followup_span():
    rows = [point(f"M{i}", "S1", "FEATURE_X", i, i * 3) for i in range(4)]
    feature = analyze_longitudinal_trajectories(rows, {
        "variable_codes": ["FEATURE_X"], "minimum_span_days": 30,
    })["features"][0]
    assert feature["individual_trajectories"][0]["status"] == "insufficient_follow_up_span"
    assert feature["subject_count_with_estimable_trajectory"] == 0


def test_longitudinal_engine_rejects_mixed_units_for_a_variable():
    rows = [point("M1", "S1", "FEATURE_X", 1, 0, unit="mm"),
            point("M2", "S1", "FEATURE_X", 2, 10, unit="cm"),
            point("M3", "S1", "FEATURE_X", 3, 20, unit="mm")]
    with pytest.raises(ValueError, match="exactly one unit"):
        analyze_longitudinal_trajectories(rows, {"variable_codes": ["FEATURE_X"]})


def test_longitudinal_engine_requires_requested_variables_to_be_present():
    with pytest.raises(ValueError, match="absent"):
        analyze_longitudinal_trajectories([point("M1", "S1", "FEATURE_X", 1, 0)], {
            "variable_codes": ["NOT_PRESENT"]
        })


def test_longitudinal_engine_rejects_duplicate_variable_codes():
    with pytest.raises(ValueError, match="unique"):
        analyze_longitudinal_trajectories([point("M1", "S1", "FEATURE_X", 1, 0)], {
            "variable_codes": ["FEATURE_X", "FEATURE_X"]
        })


def test_longitudinal_engine_bootstrap_interval_is_omitted_for_small_cohort():
    rows = []
    for i in range(4):
        for j, day in enumerate((0, 20, 40)):
            rows.append(point(f"M-{i}-{j}", f"S-{i}", "FEATURE_X", i + j, day))
    feature = analyze_longitudinal_trajectories(rows, {"variable_codes": ["FEATURE_X"]})["features"][0]
    assert feature["subject_count_with_estimable_trajectory"] == 4
    assert feature["cohort_median_slope_bootstrap_interval_95_per_day"] is None
    assert feature["bootstrap_interval_status"] == "not_calculated_less_than_5_eligible_subjects"


def test_longitudinal_engine_has_deterministic_bootstrap_interval():
    rows = []
    slopes = (0.01, 0.02, 0.03, 0.04, 0.05, 0.06)
    for i, slope in enumerate(slopes):
        for j, day in enumerate((0, 10, 20)):
            rows.append(point(f"M-{i}-{j}", f"S-{i}", "FEATURE_X", 2 + slope * day, day))
    params = {"variable_codes": ["FEATURE_X"], "bootstrap_replicates": 400, "bootstrap_seed": 123}
    one = analyze_longitudinal_trajectories(rows, params)["features"][0]["cohort_median_slope_bootstrap_interval_95_per_day"]
    two = analyze_longitudinal_trajectories(rows, params)["features"][0]["cohort_median_slope_bootstrap_interval_95_per_day"]
    assert one == two


def test_longitudinal_engine_constant_values_have_zero_slope_without_false_precision_interval():
    rows = [point(f"M{i}", "S1", "FEATURE_X", 5, i * 10) for i in range(3)]
    trajectory = analyze_longitudinal_trajectories(rows, {"variable_codes": ["FEATURE_X"]})["features"][0]["individual_trajectories"][0]
    assert trajectory["slope_per_day"] == pytest.approx(0)
    assert trajectory["slope_confidence_interval_95"] is None


def test_longitudinal_engine_does_not_impute_or_smooth():
    rows = [point("M1", "S1", "FEATURE_X", 1, 0),
            point("M2", "S1", "FEATURE_X", 3, 30),
            point("M3", "S1", "FEATURE_X", 4, 90)]
    report = analyze_longitudinal_trajectories(rows, {"variable_codes": ["FEATURE_X"]})
    assert report["missing_data_handling"].lower().startswith("no imputation")
    assert report["time_axis"].startswith("elapsed_utc_calendar_days")


def test_longitudinal_engine_supports_multiple_variables_without_mixing_units():
    rows = []
    for j, day in enumerate((0, 10, 20)):
        rows.append(point(f"A{j}", "S1", "FEATURE_A", 2 + j, day, unit="mm"))
        rows.append(point(f"B{j}", "S1", "FEATURE_B", 4 + j * 2, day, unit="kPa"))
    report = analyze_longitudinal_trajectories(rows, {"variable_codes": ["FEATURE_A", "FEATURE_B"]})
    assert [x["unit"] for x in report["features"]] == ["mm", "kPa"]
    assert report["features"][0]["individual_trajectories"][0]["slope_per_day"] == pytest.approx(0.1)
    assert report["features"][1]["individual_trajectories"][0]["slope_per_day"] == pytest.approx(0.2)


def test_longitudinal_engine_parameter_bounds_are_checked():
    rows = [point(f"M{i}", "S1", "FEATURE_X", i, i * 30) for i in range(3)]
    with pytest.raises(ValueError, match="between 3 and 50"):
        analyze_longitudinal_trajectories(rows, {"variable_codes": ["FEATURE_X"], "minimum_distinct_timepoints": 2})
    with pytest.raises(ValueError, match="between 200 and 10000"):
        analyze_longitudinal_trajectories(rows, {"variable_codes": ["FEATURE_X"], "bootstrap_replicates": 20})


def test_longitudinal_engine_normalizes_timezone_aware_timestamps_to_utc_calendar_date():
    from datetime import timedelta, timezone as tz

    base = datetime(2026, 1, 1, 23, 30, tzinfo=tz.utc)
    rows = [
        IntelligencePoint(
            measurement_id="UTC-1", subject_id="S1", dataset_id="DATASET-LONG-SYN-001",
            domain_id="DOM-001", variable_code="FEATURE_X", value=2.0, unit="a.u.",
            observed_at=base, provenance="observed", quality_status="valid", biological_scale="tissue",
        ),
        IntelligencePoint(
            measurement_id="UTC-2", subject_id="S1", dataset_id="DATASET-LONG-SYN-001",
            domain_id="DOM-001", variable_code="FEATURE_X", value=4.0, unit="a.u.",
            observed_at=(base + timedelta(minutes=15)).astimezone(tz(timedelta(hours=2))),
            provenance="observed", quality_status="valid", biological_scale="tissue",
        ),
        point("UTC-3", "S1", "FEATURE_X", 6, 1),
        point("UTC-4", "S1", "FEATURE_X", 8, 2),
    ]
    feature = analyze_longitudinal_trajectories(rows, {"variable_codes": ["FEATURE_X"]})["features"][0]
    trajectory = feature["individual_trajectories"][0]
    assert trajectory["distinct_timepoints"] == 3
    assert trajectory["raw_measurement_count"] == 4
    assert trajectory["same_day_replicates_aggregated"] == 1


def test_longitudinal_engine_uses_explicit_replicate_group_aggregation():
    rows = [
        point("R1", "S1", "FEATURE_X", 10, 0),
        point("R2", "S1", "FEATURE_X", 12, 0),
        point("R3", "S1", "FEATURE_X", 20, 0),
        point("R4", "S1", "FEATURE_X", 18, 10),
        point("R5", "S1", "FEATURE_X", 16, 20),
    ]
    from dataclasses import replace
    rows[0] = replace(rows[0], replicate_group_id="TECH-GROUP-1", replicate_type="technical")
    rows[1] = replace(rows[1], replicate_group_id="TECH-GROUP-1", replicate_type="technical")
    feature = analyze_longitudinal_trajectories(rows, {"variable_codes": ["FEATURE_X"]})["features"][0]
    trajectory = feature["individual_trajectories"][0]
    assert trajectory["baseline_value"] == pytest.approx(15.5)
    assert trajectory["technical_measurement_count"] == 2
    assert trajectory["replicate_group_count"] == 1


def test_longitudinal_engine_fits_population_average_mixed_effects_when_requested():
    rows = []
    for i in range(8):
        for j, day in enumerate((0, 30, 60, 90)):
            rows.append(point(f"M-{i}-{j}", f"S-{i}", "FEATURE_X", 5 + i + (0.015 + i * 0.0005) * day, day))
    report = analyze_longitudinal_trajectories(rows, {
        "variable_codes": ["FEATURE_X"],
        "model_type": "mixed_effects_random_intercept",
        "estimand": "population_average_change",
        "bootstrap_replicates": 200,
        "bootstrap_seed": 11,
    })
    result = report["features"][0]["mixed_effects_result"]
    assert result["status"] in {"converged", "not_converged"}
    assert result["subject_count"] == 8
    assert result["population_average_slope_per_day"] == pytest.approx(0.01675, abs=0.002)
    assert report["estimand"] == "population_average_change"


def test_longitudinal_engine_reports_visit_and_missingness_context():
    rows = [point(f"M{i}", "S1", "FEATURE_X", i, i * 30) for i in range(3)]
    context = [
        {"visit_id": "V1", "subject_id": "S1", "visit_status": "completed", "missingness_records": []},
        {"visit_id": "V2", "subject_id": "S1", "visit_status": "missed", "missingness_records": [
            {"variable_code": "FEATURE_X", "missingness_type": "participant_unavailable"}
        ]},
    ]
    report = analyze_longitudinal_trajectories(rows, {"variable_codes": ["FEATURE_X"]}, visit_context=context)
    summary = report["visit_registry_summary"]
    assert summary["visit_count"] == 2
    assert summary["status_counts"]["missed"] == 1
    assert summary["missingness_type_counts"]["participant_unavailable"] == 1
    assert summary["missingness_sensitivity_model_fitted"] is False


def test_longitudinal_engine_rejects_unsupported_estimands():
    rows = [point(f"M{i}", "S1", "FEATURE_X", i, i * 30) for i in range(3)]
    with pytest.raises(ValueError, match="not implemented"):
        analyze_longitudinal_trajectories(rows, {
            "variable_codes": ["FEATURE_X"], "estimand": "future_prediction"
        })


def test_longitudinal_engine_requires_mixed_model_for_population_average_estimand():
    rows = [point(f"M{i}", "S1", "FEATURE_X", i, i * 30) for i in range(3)]
    with pytest.raises(ValueError, match="requires a mixed-effects"):
        analyze_longitudinal_trajectories(rows, {
            "variable_codes": ["FEATURE_X"], "estimand": "population_average_change"
        })
