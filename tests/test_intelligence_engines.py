from datetime import datetime, timedelta, timezone
import pytest

from medusa.intelligence.types import IntelligencePoint
from medusa.intelligence.age_engine import analyze_age_associations
from medusa.intelligence.molecular_engine import analyze_molecular_profile
from medusa.intelligence.cell_engine import analyze_cell_profile
from medusa.intelligence.tissue_engine import analyze_tissue_profile
from medusa.intelligence.organ_engine import analyze_domain_profile
from medusa.intelligence.network_engine import analyze_network_associations
from medusa.intelligence.causal_engine import assess_causal_readiness


def point(mid, subject, code, value, scale, day=0, unit="unit", domain="DOM-001"):
    return IntelligencePoint(
        measurement_id=mid, subject_id=subject, dataset_id="DATASET-SYN-001",
        domain_id=domain, variable_code=code, value=float(value), unit=unit,
        observed_at=datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(days=day),
        provenance="observed", quality_status="valid", biological_scale=scale,
    )


def test_age_engine_is_association_only_and_does_not_estimate_biological_age():
    rows = []
    for i in range(12):
        rows.append(point(f"A{i}", f"S{i}", "AGE_YEARS", 30 + i, "organism", unit="year"))
        rows.append(point(f"X{i}", f"S{i}", "FEATURE_X", 2 * i + 1, "organ", unit="score"))
    report = analyze_age_associations(rows, {"age_variable_code": "AGE_YEARS", "target_variable_codes": ["FEATURE_X"]})
    assert report["biological_age_estimate_created"] is False
    assert report["target_results"][0]["status"] == "exploratory_cross_sectional_association"
    assert report["target_results"][0]["spearman_rho"] == pytest.approx(1.0)
    assert report["target_results"][0]["q_value_bh"] == pytest.approx(0.0)


def test_age_engine_marks_small_sample_as_insufficient():
    rows = []
    for i in range(5):
        rows.extend([point(f"A{i}", f"S{i}", "AGE_YEARS", 30 + i, "organism", unit="year"),
                     point(f"X{i}", f"S{i}", "FEATURE_X", i, "organ", unit="score")])
    report = analyze_age_associations(rows, {"age_variable_code": "AGE_YEARS", "target_variable_codes": ["FEATURE_X"]})
    assert report["target_results"][0]["status"] == "insufficient_for_exploratory_association"
    assert report["target_results"][0]["spearman_rho"] is None


def test_molecular_engine_reports_per_feature_descriptives():
    rows = [point("M1", "S1", "MOL_A", 1, "molecular", unit="a.u."),
            point("M2", "S2", "MOL_A", 3, "molecular", unit="a.u.")]
    report = analyze_molecular_profile(rows)
    assert report["features"][0]["summary_by_unit"]["a.u."]["mean"] == 2
    assert report["pathway_activity_score"] is None


def test_molecular_engine_rejects_wrong_scale():
    with pytest.raises(ValueError, match="molecular scale"):
        analyze_molecular_profile([point("X", "S1", "X", 1, "organ")])


def test_cell_engine_validates_composition_and_reports_diversity_not_health():
    rows = [point("A1", "S1", "CELL_A", .7, "cellular", unit="fraction"),
            point("B1", "S1", "CELL_B", .3, "cellular", unit="fraction")]
    report = analyze_cell_profile(rows, {"composition_variable_codes": ["CELL_A", "CELL_B"], "composition_total": 1})
    assert report["cell_composition"]["valid_compositions"] == 1
    assert "not a measure of tissue health" in report["cell_composition"]["interpretation"]


def test_cell_engine_flags_incomplete_composition():
    rows = [point("A1", "S1", "CELL_A", .7, "cellular", unit="fraction")]
    with pytest.raises(ValueError, match="at least two"):
        analyze_cell_profile(rows, {"composition_variable_codes": ["CELL_A"], "composition_total": 1})


def test_tissue_engine_estimates_descriptive_slope_per_day():
    rows = [point(f"T{i}", "S1", "TISSUE_X", 1 + i, "tissue", day=i * 30, unit="mm") for i in range(4)]
    report = analyze_tissue_profile(rows)
    slope = report["features"][0]["longitudinal_trend_by_unit"]["mm"]["slope_distribution"]["median"]
    assert slope == pytest.approx(1 / 30)
    assert report["histology_interpretation"] is None


def test_organ_engine_reports_coverage_without_composite_score():
    rows = [point("M1", "S1", "MOL", 1, "molecular"),
            point("C1", "S1", "CELL", 1, "cellular")]
    report = analyze_domain_profile(rows, {"domain_id": "DOM-001"})
    assert report["coverage_fraction"] == pytest.approx(2 / 5)
    assert report["composite_organ_score"] is None
    assert report["organ_age_estimate"] is None


def test_network_engine_finds_descriptive_association_and_adjusts_q_values():
    rows = []
    for i in range(12):
        rows.extend([point(f"X{i}", f"S{i}", "X", i, "organ", unit="x"),
                     point(f"Y{i}", f"S{i}", "Y", i * 3, "system", unit="y")])
    report = analyze_network_associations(rows, {"variable_codes": ["X", "Y"]})
    assert report["associations"][0]["spearman_rho"] == pytest.approx(1.0)
    assert report["associations"][0]["q_value_bh"] is not None
    assert report["causal_edges_inferred"] == []


def test_network_engine_requires_two_variables():
    with pytest.raises(ValueError, match="at least two"):
        analyze_network_associations([point("X", "S1", "X", 1, "organ")], {"variable_codes": ["X"]})


def test_causal_engine_validates_dag_but_never_estimates_effect():
    rows = [point("M", "S1", "X", 1, "organ")]
    dag = {
        "nodes": ["exposure", "outcome", "confounder"],
        "edges": [{"source": "exposure", "target": "outcome"}],
        "exposure": "exposure", "outcome": "outcome",
        "prespecified_confounders": ["confounder"],
        "temporal_order_documented": True,
        "adjustment_strategy": "Prespecified regression adjustment",
        "identification_assumptions": ["No unmeasured confounding"],
        "study_design": "Synthetic example",
        "selection_and_missingness_plan": "Synthetic complete-case example",
        "measurement_validity": "All variables synthetic",
    }
    report = assess_causal_readiness(rows, {"dag": dag})
    assert report["causal_effect_estimated"] is False
    assert report["causal_claim_generated"] is False
    assert report["readiness_status"] == "requires_human_causal_review"


def test_causal_engine_rejects_directed_cycle():
    rows = [point("M", "S1", "X", 1, "organ")]
    dag = {"nodes": ["A", "B"], "edges": [{"source": "A", "target": "B"}, {"source": "B", "target": "A"}], "exposure": "A", "outcome": "B"}
    with pytest.raises(ValueError, match="directed cycle"):
        assess_causal_readiness(rows, {"dag": dag})


def test_age_engine_rejects_repeated_visits_for_cross_sectional_task():
    rows = []
    for i in range(10):
        rows.append(point(f"A{i}", f"S{i}", "AGE_YEARS", 30 + i, "organism", unit="year"))
        rows.append(point(f"X{i}a", f"S{i}", "FEATURE_X", i, "organ", unit="score"))
        rows.append(point(f"X{i}b", f"S{i}", "FEATURE_X", i + 1, "organ", day=30, unit="score"))
    with pytest.raises(ValueError, match="cross-sectional input only"):
        analyze_age_associations(rows, {"age_variable_code": "AGE_YEARS", "target_variable_codes": ["FEATURE_X"]})


def test_network_engine_rejects_repeated_visits_for_cross_sectional_task():
    rows = []
    for i in range(10):
        rows.extend([point(f"X{i}a", f"S{i}", "X", i, "organ", unit="x"),
                     point(f"Y{i}a", f"S{i}", "Y", i, "system", unit="y")])
    rows.extend([point("X0b", "S0", "X", 20, "organ", day=30, unit="x"),
                 point("Y0b", "S0", "Y", 20, "system", day=30, unit="y")])
    with pytest.raises(ValueError, match="cross-sectional input only"):
        analyze_network_associations(rows, {"variable_codes": ["X", "Y"]})


def test_network_engine_rejects_mixed_units_per_variable():
    rows = []
    for i in range(10):
        unit = "x" if i < 9 else "x_other"
        rows.extend([point(f"X{i}", f"S{i}", "X", i, "organ", unit=unit),
                     point(f"Y{i}", f"S{i}", "Y", i, "system", unit="y")])
    with pytest.raises(ValueError, match="one unit each"):
        analyze_network_associations(rows, {"variable_codes": ["X", "Y"]})
