import pytest
from scipy.stats import norm

from medusa.domain.synthesis_meta_analysis import (
    INFERENCE_HK,
    INFERENCE_MKH,
    METHOD_RANDOM_DL,
    METHOD_RANDOM_PM,
    METHOD_RANDOM_REML,
    execute_inverse_variance,
)


SENSITIVITY_PLAN = [
    "tau_squared_estimator:der_simonian_laird_moments",
    "tau_squared_estimator:restricted_maximum_likelihood",
    "tau_squared_estimator:paule_mandel_empirical_quadratic",
    "random_effects_inference:hartung_knapp",
    "random_effects_inference:modified_hartung_knapp",
    "prediction_interval:cochrane_simple",
]


def make_bundle(values, ses=None):
    ses = ses or [1.0] * len(values)
    z = float(norm.ppf(0.975))
    results, adjudications, ids, units = [], [], [], []
    for index, (estimate, se) in enumerate(zip(values, ses), start=1):
        rid, sid = f"R{index}", f"STUDY-{index}"
        ids.append(rid); units.append(sid)
        results.append({
            "result_id": rid,
            "effect": {
                "measure": "mean_difference", "estimate": estimate,
                "ci_lower": estimate - z * se, "ci_upper": estimate + z * se,
                "ci_level": 0.95,
            },
        })
        adjudications.append({
            "result_id": rid, "study_unit_id": sid,
            "independence_status": "independent", "arm_structure": "single_arm",
            "variance_status": "reported_ci", "decision": "eligible_for_method_review",
        })
    report = {
        "preflight_status": "requires_human_review", "package_digest": "pkg-v422", "warnings": [],
        "input_package": {
            "results": results,
            "groups": [{"group_id": "G1", "result_ids": ids, "dimensions": {
                "effect_measure": "mean_difference", "unit": "mg/L",
            }}],
        },
    }
    review = {
        "package_digest": "pkg-v422",
        "review": {
            "meta_analysis_authorized": False,
            "result_adjudications": adjudications,
            "estimand_groups": [{"group_id": "G1", "status": "candidate_for_later_method_specific_review",
                                 "result_count": len(ids), "study_unit_ids": units}],
        },
    }
    plan = {
        "plan_status": "finalized", "synthesis_approach": "meta_analysis_if_eligible",
        "statistical_model": "random_effects", "planned_effect_measures": ["mean_difference"],
        "dependence_handling": "select_one_per_study", "unit_harmonization": "no_conversion",
        "heterogeneity_methods": ["q_test", "i_squared", "tau_squared", "prediction_interval"],
        "sensitivity_plan": SENSITIVITY_PLAN,
    }
    return report, review, plan


def run(values, ses=None, method=METHOD_RANDOM_REML, inference=INFERENCE_MKH, prediction=False):
    return execute_inverse_variance(*make_bundle(values, ses), "G1", method, inference, prediction)


def test_reml_known_answer_on_equal_within_study_variances():
    out = run([0.0, 2.0, 4.0], ses=[1.0, 1.0, 1.0])
    assert out["heterogeneity"]["tau_squared"] == pytest.approx(3.0, abs=1e-9)
    assert out["heterogeneity"]["tau_squared_estimator"] == "restricted_maximum_likelihood"


def test_paule_mandel_known_answer_on_equal_within_study_variances():
    out = run([0.0, 2.0, 4.0], ses=[1.0, 1.0, 1.0], method=METHOD_RANDOM_PM)
    assert out["heterogeneity"]["tau_squared"] == pytest.approx(3.0, abs=1e-9)
    assert out["heterogeneity"]["tau_squared_estimator"] == "paule_mandel_empirical_quadratic"


def test_alternative_estimators_against_independent_reference_fixture():
    # Reference values were independently checked using statsmodels PM/DL routines
    # and restricted-likelihood scalar optimization (not MEDUSA's score-root solver).
    values = [0.2, 1.4, 2.7, 3.1]
    ses = [0.4 ** 0.5, 1.2 ** 0.5, 0.8 ** 0.5, 2.0 ** 0.5]
    expected = {
        METHOD_RANDOM_DL: 1.2209756097560982,
        METHOD_RANDOM_PM: 0.9077772222083305,
        METHOD_RANDOM_REML: 1.130080625495562,
    }
    for method, tau2 in expected.items():
        out = run(values, ses, method=method)
        assert out["heterogeneity"]["tau_squared"] == pytest.approx(tau2, abs=2e-7)


def test_modified_hartung_knapp_does_not_use_scale_factor_below_one():
    standard = run([0.0, 0.0], inference=INFERENCE_HK)
    modified = run([0.0, 0.0], inference=INFERENCE_MKH)
    assert standard["confidence_interval"]["hartung_knapp_q"] == pytest.approx(0.0)
    assert standard["confidence_interval"]["hartung_knapp_q_used"] == pytest.approx(0.0)
    assert modified["confidence_interval"]["hartung_knapp_q_used"] == pytest.approx(1.0)
    assert modified["inferential_standard_error_analysis_scale"] > standard["inferential_standard_error_analysis_scale"]
    assert modified["pooled_ci_95"]["lower"] < standard["pooled_ci_95"]["lower"]


def test_standard_hartung_knapp_uses_t_distribution_with_k_minus_one_df():
    out = run([0.0, 2.0, 4.0], inference=INFERENCE_HK)
    assert out["confidence_interval"]["distribution"] == "student_t"
    assert out["confidence_interval"]["degrees_of_freedom"] == 2
    assert out["confidence_interval"]["multiplier"] > float(norm.ppf(0.975))


def test_prediction_interval_is_not_generated_with_fewer_than_five_studies():
    out = run([0.0, 1.0, 2.0, 4.0], prediction=True)
    assert out["prediction_interval_95"]["requested"] is True
    assert out["prediction_interval_95"]["generated"] is False
    assert "at least five" in out["prediction_interval_95"]["interpretation"]


def test_prediction_interval_uses_cochrane_k_minus_one_t_multiplier_when_k_at_least_five():
    out = run([-1.0, 0.0, 1.0, 4.0, 5.0], prediction=True)
    pi = out["prediction_interval_95"]
    assert pi["generated"] is True
    assert pi["lower"] < out["pooled_estimate"] < pi["upper"]
    assert pi["method"] == "cochrane_simple_t_k_minus_1"


def test_prediction_interval_requires_protocol_and_plan_prespecification():
    report, review, plan = make_bundle([-1.0, 0.0, 1.0, 4.0, 5.0])
    plan["sensitivity_plan"] = [x for x in SENSITIVITY_PLAN if x != "prediction_interval:cochrane_simple"]
    with pytest.raises(ValueError, match="not predeclared"):
        execute_inverse_variance(report, review, plan, "G1", METHOD_RANDOM_REML, INFERENCE_MKH, True)


def test_selected_tau_estimator_must_be_predeclared():
    report, review, plan = make_bundle([0.0, 2.0, 4.0])
    plan["sensitivity_plan"] = [x for x in SENSITIVITY_PLAN if x != "tau_squared_estimator:restricted_maximum_likelihood"]
    with pytest.raises(ValueError, match="tau-squared estimator was not predeclared"):
        execute_inverse_variance(report, review, plan, "G1", METHOD_RANDOM_REML)


def test_selected_inference_method_must_be_predeclared():
    report, review, plan = make_bundle([0.0, 2.0, 4.0])
    plan["sensitivity_plan"] = [x for x in SENSITIVITY_PLAN if x != "random_effects_inference:modified_hartung_knapp"]
    with pytest.raises(ValueError, match="inference method was not predeclared"):
        execute_inverse_variance(report, review, plan, "G1", METHOD_RANDOM_REML)


def test_random_effects_normal_wald_inference_is_blocked_in_v422():
    with pytest.raises(ValueError, match="requires Hartung-Knapp"):
        run([0.0, 2.0, 4.0], inference="normal_wald")


def test_prediction_interval_rejects_non_boolean_flag():
    with pytest.raises(ValueError, match="must be a boolean"):
        run([0.0, 2.0, 4.0], prediction="yes")


def test_small_sample_outputs_keep_normal_wald_interval_as_sensitivity_reference():
    out = run([0.0, 2.0, 4.0])
    assert out["normal_wald_ci_95"]["lower"] < out["pooled_estimate"] < out["normal_wald_ci_95"]["upper"]
    assert out["pooled_ci_95"]["level"] == 95.0
    assert out["clinical_use_authorized"] is False


def test_prediction_interval_is_rejected_for_common_effect_model():
    report, review, plan = make_bundle([0.0, 1.0])
    plan["statistical_model"] = "fixed_effects"
    plan["heterogeneity_methods"] = ["q_test", "i_squared", "prediction_interval"]
    with pytest.raises(ValueError, match="only supported for random-effects"):
        execute_inverse_variance(report, review, plan, "G1", "common_effect_inverse_variance", prediction_interval=True)


def test_dl_q_based_and_tau_typical_variance_i_squared_agree_when_tau_is_positive():
    out = run([0.0, 2.0, 4.0], method=METHOD_RANDOM_DL)
    assert out["heterogeneity"]["i_squared_tau_typical_variance_percent"] == pytest.approx(
        out["heterogeneity"]["i_squared_percent"]
    )


def test_prediction_interval_records_that_funnel_plot_asymmetry_was_not_assessed():
    out = run([-1.0, 0.0, 1.0, 4.0, 5.0], prediction=True)
    assert out["prediction_interval_95"]["generated"] is True
    assert out["prediction_interval_95"]["funnel_plot_asymmetry_assessed"] is False
    assert any("funnel-plot asymmetry" in warning for warning in out["warnings"])
