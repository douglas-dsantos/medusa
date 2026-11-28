from copy import deepcopy
from math import exp

import pytest
from scipy.stats import norm

from medusa.domain.synthesis_meta_analysis import (
    METHOD_COMMON,
    METHOD_RANDOM_DL,
    METHOD_RANDOM_REML,
    METHOD_RANDOM_PM,
    RANDOM_METHODS,
    execute_inverse_variance,
)


def ci(est, se=1.0, level=0.95, ratio=False):
    z = float(norm.ppf((1 + level) / 2))
    if ratio:
        return est * exp(-z * se), est * exp(z * se)
    return est - z * se, est + z * se


def bundle(measure="mean_difference", method=METHOD_COMMON):
    r1_lo, r1_hi = ci(1.0, 1.0)
    r2_lo, r2_hi = ci(3.0, 1.0)
    results = [
        {"result_id": "R1", "effect": {"measure": measure, "estimate": 1.0, "ci_lower": r1_lo, "ci_upper": r1_hi, "ci_level": 0.95}},
        {"result_id": "R2", "effect": {"measure": measure, "estimate": 3.0, "ci_lower": r2_lo, "ci_upper": r2_hi, "ci_level": 0.95}},
    ]
    if measure == "risk_ratio":
        lo1, hi1 = ci(1.0, 0.2, ratio=True)
        lo2, hi2 = ci(2.0, 0.2, ratio=True)
        results[0]["effect"].update({"estimate": 1.0, "ci_lower": lo1, "ci_upper": hi1})
        results[1]["effect"].update({"estimate": 2.0, "ci_lower": lo2, "ci_upper": hi2})
    report = {
        "preflight_status": "requires_human_review",
        "package_digest": "pkg-digest",
        "warnings": [],
        "input_package": {
            "results": results,
            "groups": [{"group_id": "G1", "result_ids": ["R1", "R2"], "dimensions": {"effect_measure": measure, "unit": "mg/L" if measure == "mean_difference" else "dimensionless"}}],
        },
    }
    review = {
        "package_digest": "pkg-digest",
        "review": {
            "meta_analysis_authorized": False,
            "result_adjudications": [
                {"result_id": "R1", "study_unit_id": "STUDY-1", "independence_status": "independent", "arm_structure": "single_arm", "variance_status": "reported_ci", "decision": "eligible_for_method_review"},
                {"result_id": "R2", "study_unit_id": "STUDY-2", "independence_status": "independent", "arm_structure": "single_arm", "variance_status": "reported_ci", "decision": "eligible_for_method_review"},
            ],
            "estimand_groups": [{"group_id": "G1", "status": "candidate_for_later_method_specific_review", "result_count": 2, "study_unit_ids": ["STUDY-1", "STUDY-2"]}],
        },
    }
    plan = {
        "plan_status": "finalized",
        "synthesis_approach": "meta_analysis_if_eligible",
        "statistical_model": "random_effects" if method in RANDOM_METHODS else "fixed_effects",
        "planned_effect_measures": [measure],
        "dependence_handling": "select_one_per_study",
        "unit_harmonization": "separate_incompatible_units",
        "heterogeneity_methods": ["q_test", "i_squared", "tau_squared", "prediction_interval"],
        "sensitivity_plan": [
            "tau_squared_estimator:der_simonian_laird_moments",
            "tau_squared_estimator:restricted_maximum_likelihood",
            "tau_squared_estimator:paule_mandel_empirical_quadratic",
            "random_effects_inference:hartung_knapp",
            "random_effects_inference:modified_hartung_knapp",
            "prediction_interval:cochrane_simple",
        ],
    }
    return report, review, plan


def run(data, method=METHOD_COMMON):
    return execute_inverse_variance(*data, "G1", method)


def test_common_effect_known_answer_and_heterogeneity():
    out = run(bundle())
    assert out["number_of_studies"] == 2
    assert out["pooled_estimate"] == pytest.approx(2.0)
    assert out["pooled_standard_error_analysis_scale"] == pytest.approx(2 ** -0.5)
    assert out["heterogeneity"]["cochran_q"] == pytest.approx(2.0)
    assert out["heterogeneity"]["degrees_of_freedom"] == 1
    assert out["heterogeneity"]["i_squared_percent"] == pytest.approx(50.0)
    assert out["meta_analysis_performed"] is True
    assert out["clinical_use_authorized"] is False


def test_der_simonian_laird_known_answer():
    data = bundle(method=METHOD_RANDOM_DL)
    out = run(data, METHOD_RANDOM_DL)
    assert out["pooled_estimate"] == pytest.approx(2.0)
    assert out["heterogeneity"]["tau_squared"] == pytest.approx(1.0)
    assert out["heterogeneity"]["tau"] == pytest.approx(1.0)
    assert out["pooled_standard_error_analysis_scale"] == pytest.approx(1.0)
    assert out["heterogeneity"]["tau_squared_estimator"] == "der_simonian_laird_moments"


def test_ratio_measure_is_analyzed_on_log_scale_and_back_transformed():
    data = bundle("risk_ratio")
    out = run(data)
    assert out["analysis_scale"] == "log"
    assert out["pooled_estimate"] == pytest.approx(2 ** 0.5)
    assert out["pooled_ci_95"]["lower"] > 0
    assert out["summary_scale"] == "ratio_scale_back_transformed_from_log"


def test_ci_level_is_used_for_se_derivation():
    data = bundle()
    lo, hi = ci(1.0, 0.5, level=0.90)
    data[0]["input_package"]["results"][0]["effect"].update({"ci_lower": lo, "ci_upper": hi, "ci_level": 0.90})
    out = run(data)
    assert out["study_effects"][0]["standard_error"] == pytest.approx(0.5)


def test_review_package_digest_must_match():
    data = bundle(); data[1]["package_digest"] = "other"
    with pytest.raises(ValueError, match="not bound"):
        run(data)


def test_only_candidate_review_groups_can_execute():
    data = bundle(); data[1]["review"]["estimand_groups"][0]["status"] = "not_eligible_pending_resolution"
    with pytest.raises(ValueError, match="not a candidate"):
        run(data)


def test_plan_must_be_finalized_and_meta_analysis_declared():
    data = bundle(); data[2]["plan_status"] = "draft"
    with pytest.raises(ValueError, match="finalized"):
        run(data)
    data = bundle(); data[2]["synthesis_approach"] = "descriptive"
    with pytest.raises(ValueError, match="meta_analysis_if_eligible"):
        run(data)


def test_model_must_match_finalized_plan():
    data = bundle()
    with pytest.raises(ValueError, match="does not match"):
        run(data, METHOD_RANDOM_DL)


def test_unsupported_effect_measure_is_rejected():
    data = bundle("standardized_mean_difference")
    with pytest.raises(ValueError, match="not supported"):
        run(data)


def test_se_only_is_not_accepted_in_this_release():
    data = bundle()
    data[1]["review"]["result_adjudications"][0]["variance_status"] = "reported_se"
    with pytest.raises(ValueError, match="reported confidence interval"):
        run(data)


def test_shared_control_is_rejected_even_if_review_status_is_candidate():
    data = bundle()
    data[1]["review"]["result_adjudications"][0]["arm_structure"] = "shared_control"
    with pytest.raises(ValueError, match="shared-control"):
        run(data)


def test_non_independent_result_is_rejected():
    data = bundle()
    data[1]["review"]["result_adjudications"][0]["independence_status"] = "uncertain"
    with pytest.raises(ValueError, match="explicitly adjudicated independent"):
        run(data)


def test_repeated_study_unit_is_rejected():
    data = bundle()
    data[1]["review"]["result_adjudications"][1]["study_unit_id"] = "STUDY-1"
    with pytest.raises(ValueError, match="distinct study unit"):
        run(data)


@pytest.mark.parametrize("warning_code", ["possible_duplicate_results_same_evidence", "possible_shared_cohort_or_dependence"])
def test_unresolved_dependency_warning_blocks_meta_analysis(warning_code):
    data = bundle()
    data[0]["warnings"] = [{"code": warning_code, "result_ids": ["R1", "R2"]}]
    with pytest.raises(ValueError, match="warnings remain unresolved"):
        run(data)


def test_asymmetric_additive_ci_is_rejected():
    data = bundle()
    data[0]["input_package"]["results"][0]["effect"]["ci_upper"] += 1.0
    with pytest.raises(ValueError, match="not sufficiently symmetric"):
        run(data)


def test_nonpositive_ratio_confidence_limit_is_rejected():
    data = bundle("risk_ratio")
    data[0]["input_package"]["results"][0]["effect"]["ci_lower"] = 0.0
    with pytest.raises(ValueError, match="must be positive"):
        run(data)


def test_one_study_is_not_meta_analysis():
    data = bundle()
    data[0]["input_package"]["groups"][0]["result_ids"] = ["R1"]
    with pytest.raises(ValueError, match="At least two"):
        run(data)


def test_unknown_method_is_rejected():
    with pytest.raises(ValueError, match="Unsupported method"):
        run(bundle(), "some_other_method")


def test_output_documents_uncertainty_and_limits():
    out = run(bundle(method=METHOD_RANDOM_DL), METHOD_RANDOM_DL)
    warning_text = " ".join(out["warnings"])
    assert "Hartung-Knapp" in warning_text
    assert "DerSimonian-Laird" in warning_text
    assert "prediction interval" in warning_text


def test_unimplemented_dependence_and_unit_conversion_plans_are_rejected():
    data = bundle(); data[2]["dependence_handling"] = "multilevel_model"
    with pytest.raises(ValueError, match="select_one_per_study"):
        run(data)
    data = bundle(); data[2]["unit_harmonization"] = "documented_conversion_factors"
    with pytest.raises(ValueError, match="does not execute planned unit conversions"):
        run(data)


def test_heterogeneity_methods_must_be_prespecified_for_selected_model():
    data = bundle(); data[2]["heterogeneity_methods"] = ["q_test"]
    with pytest.raises(ValueError, match="predeclare Q, I-squared"):
        run(data)
    data = bundle(method=METHOD_RANDOM_DL); data[2]["heterogeneity_methods"] = ["q_test", "i_squared"]
    with pytest.raises(ValueError, match="tau-squared"):
        run(data, METHOD_RANDOM_DL)


def test_execution_is_deterministic_for_identical_frozen_inputs():
    data = bundle(method=METHOD_RANDOM_DL)
    first = run(data, METHOD_RANDOM_DL)
    second = run(data, METHOD_RANDOM_DL)
    assert first == second


def test_result_measure_must_match_frozen_estimand_group():
    data = bundle()
    data[0]["input_package"]["results"][1]["effect"]["measure"] = "risk_ratio"
    with pytest.raises(ValueError, match="does not match its frozen estimand group"):
        run(data)


def test_review_group_must_match_frozen_result_membership():
    data = bundle()
    data[1]["review"]["estimand_groups"][0]["result_count"] = 3
    with pytest.raises(ValueError, match="membership does not match"):
        run(data)


def test_confidence_level_must_be_fraction_between_zero_and_one():
    data = bundle()
    data[0]["input_package"]["results"][0]["effect"]["ci_level"] = 95.0
    with pytest.raises(ValueError, match="proportion strictly between 0 and 1"):
        run(data)


def test_risk_difference_is_rejected_until_database_contract_is_migrated():
    from pydantic import ValidationError
    from medusa.domain.schemas import BiologicalEvidenceResultCreate

    with pytest.raises(ValidationError):
        BiologicalEvidenceResultCreate(
            result_id="RD-RESULT-01", result_label="Synthetic risk difference result",
            source_locator="Table 1", population_description="Synthetic population",
            exposure_or_intervention="Intervention", comparator="Control",
            outcome_label="Synthetic binary outcome", effect_measure="risk_difference",
            estimate=0.1, ci_lower=0.02, ci_upper=0.18, ci_level=0.95,
            unit="dimensionless",
        )
