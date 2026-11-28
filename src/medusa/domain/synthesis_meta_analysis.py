"""Restricted, method-specific inverse-variance meta-analysis.

V4.22.0 adds three univariate heterogeneity estimators (DL, REML and Paule-Mandel),
small-sample Hartung-Knapp and modified Hartung-Knapp inference, and a cautiously
labelled Cochrane simple prediction interval. It still accepts only one explicitly
adjudicated independent result per study unit and derives SEs only from sufficiently
symmetric reported confidence intervals. It does not support dependent effects,
shared controls, multi-level models, unit conversion, imputation or clinical use.
"""
from __future__ import annotations

from math import exp, fsum, isfinite, log, sqrt
from typing import Any

from scipy.optimize import brentq
from scipy.stats import chi2, norm, t

METHOD_COMMON = "common_effect_inverse_variance"
METHOD_RANDOM_DL = "random_effects_dersimonian_laird"
METHOD_RANDOM_REML = "random_effects_reml"
METHOD_RANDOM_PM = "random_effects_paule_mandel"
RANDOM_METHODS = {METHOD_RANDOM_DL, METHOD_RANDOM_REML, METHOD_RANDOM_PM}
SUPPORTED_METHODS = {METHOD_COMMON} | RANDOM_METHODS
METHOD_VERSION = "2.0.0"

INFERENCE_WALD = "normal_wald"
INFERENCE_HK = "hartung_knapp"
INFERENCE_MKH = "modified_hartung_knapp"
SUPPORTED_INFERENCE = {INFERENCE_WALD, INFERENCE_HK, INFERENCE_MKH}

ADDITIVE_MEASURES = {"mean_difference"}
RATIO_MEASURES = {"risk_ratio", "odds_ratio", "hazard_ratio"}
SUPPORTED_MEASURES = ADDITIVE_MEASURES | RATIO_MEASURES
DEPENDENCY_CODES = {
    "possible_duplicate_results_same_evidence",
    "possible_shared_cohort_or_dependence",
}

TAU_METHOD_LABELS = {
    METHOD_RANDOM_DL: "der_simonian_laird_moments",
    METHOD_RANDOM_REML: "restricted_maximum_likelihood",
    METHOD_RANDOM_PM: "paule_mandel_empirical_quadratic",
}


def _finite_number(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a finite number")
    number = float(value)
    if not isfinite(number):
        raise ValueError(f"{label} must be a finite number")
    return number


def _study_effect(result: dict[str, Any], measure: str) -> dict[str, Any]:
    effect = result.get("effect") or {}
    estimate = _finite_number(effect.get("estimate"), f"{result.get('result_id')}: estimate")
    lower = _finite_number(effect.get("ci_lower"), f"{result.get('result_id')}: ci_lower")
    upper = _finite_number(effect.get("ci_upper"), f"{result.get('result_id')}: ci_upper")
    ci_level = _finite_number(effect.get("ci_level"), f"{result.get('result_id')}: ci_level")
    if not 0.0 < ci_level < 1.0:
        raise ValueError(f"{result.get('result_id')}: ci_level must be a proportion strictly between 0 and 1")
    if not lower < upper:
        raise ValueError(f"{result.get('result_id')}: confidence interval lower bound must be below upper bound")
    z = float(norm.ppf((1.0 + ci_level) / 2.0))
    if not isfinite(z) or z <= 0:
        raise ValueError(f"{result.get('result_id')}: unsupported confidence interval level")

    if measure in ADDITIVE_MEASURES:
        if not lower < estimate < upper:
            raise ValueError(f"{result.get('result_id')}: additive estimate must lie inside its confidence interval")
        yi, lo, hi = estimate, lower, upper
        scale = "additive"
    else:
        if estimate <= 0 or lower <= 0 or upper <= 0:
            raise ValueError(f"{result.get('result_id')}: ratio estimate and confidence limits must be positive")
        yi, lo, hi = log(estimate), log(lower), log(upper)
        if not lo < yi < hi:
            raise ValueError(f"{result.get('result_id')}: log-ratio estimate must lie inside log confidence interval")
        scale = "log"

    half_width = (hi - lo) / 2.0
    midpoint = (hi + lo) / 2.0
    tolerance = max(1e-10, 0.05 * half_width)
    if abs(midpoint - yi) > tolerance:
        raise ValueError(
            f"{result.get('result_id')}: confidence interval is not sufficiently symmetric "
            "around the estimate on the required analysis scale"
        )
    se = half_width / z
    if not isfinite(se) or se <= 0:
        raise ValueError(f"{result.get('result_id')}: derived standard error must be positive and finite")
    return {
        "result_id": result["result_id"],
        "study_unit_id": None,
        "reported_estimate": estimate,
        "reported_ci_lower": lower,
        "reported_ci_upper": upper,
        "reported_ci_level": ci_level,
        "analysis_scale_estimate": yi,
        "standard_error": se,
        "within_study_variance": se * se,
        "variance_source": "reported_ci_width_normal_approximation",
        "analysis_scale": scale,
    }


def _weighted_summary(yi: list[float], vi: list[float], tau2: float) -> tuple[float, float, list[float]]:
    weights = [1.0 / (v + tau2) for v in vi]
    sum_w = fsum(weights)
    mu = fsum(w * y for w, y in zip(weights, yi)) / sum_w
    return mu, sqrt(1.0 / sum_w), weights


def _q_at_tau(yi: list[float], vi: list[float], tau2: float) -> float:
    mu, _, weights = _weighted_summary(yi, vi, tau2)
    return fsum(w * (y - mu) ** 2 for w, y in zip(weights, yi))


def _tau2_dl(yi: list[float], vi: list[float], q: float, df: int, fixed_weights: list[float]) -> float:
    sum_w = fsum(fixed_weights)
    c = sum_w - fsum(w * w for w in fixed_weights) / sum_w
    if c <= 0:
        raise ValueError("DerSimonian-Laird denominator is non-positive")
    return max(0.0, (q - df) / c)


def _tau2_pm(yi: list[float], vi: list[float], df: int) -> float:
    """Paule-Mandel: solve Q(tau²)=df, with zero boundary when Q(0)<=df."""
    q0 = _q_at_tau(yi, vi, 0.0)
    if q0 <= df:
        return 0.0
    upper = max(1.0, max(vi), max(yi) - min(yi))
    for _ in range(100):
        if _q_at_tau(yi, vi, upper) <= df:
            return float(brentq(lambda value: _q_at_tau(yi, vi, value) - df, 0.0, upper, xtol=1e-12, rtol=1e-12))
        upper *= 2.0
    raise ValueError("Paule-Mandel estimator failed to bracket a finite solution")


def _tau2_reml(yi: list[float], vi: list[float]) -> float:
    """Solve the univariate restricted-likelihood score with a zero boundary."""
    def score(tau2: float) -> float:
        weights = [1.0 / (v + tau2) for v in vi]
        sum_w = fsum(weights)
        mu = fsum(w * y for w, y in zip(weights, yi)) / sum_w
        return (
            fsum((w * w) * ((y - mu) ** 2) for w, y in zip(weights, yi))
            - sum_w
            + fsum(w * w for w in weights) / sum_w
        )

    if score(0.0) <= 0.0:
        return 0.0
    upper = max(1.0, max(vi), max(yi) - min(yi))
    for _ in range(100):
        if score(upper) < 0.0:
            root = brentq(score, 0.0, upper, xtol=1e-12, rtol=1e-12)
            return max(0.0, float(root))
        upper *= 2.0
    raise ValueError("REML estimator failed to bracket a finite score root")


def _planned(plan: dict[str, Any], token: str) -> bool:
    entries = plan.get("sensitivity_plan") or plan.get("sensitivity_plan_json") or []
    return isinstance(entries, list) and token in entries


def execute_inverse_variance(
    package_report: dict[str, Any],
    eligibility_review: dict[str, Any],
    plan: dict[str, Any],
    group_id: str,
    method: str,
    inference_method: str | None = None,
    prediction_interval: bool = False,
) -> dict[str, Any]:
    """Execute one estimand group with explicit, predeclared statistical choices."""
    if not isinstance(prediction_interval, bool):
        raise ValueError("prediction_interval must be a boolean")
    if not isinstance(method, str) or method not in SUPPORTED_METHODS:
        raise ValueError("Unsupported method for the declared inverse-variance model")
    if plan.get("plan_status") != "finalized":
        raise ValueError("A finalized analysis plan is required")
    if plan.get("synthesis_approach") != "meta_analysis_if_eligible":
        raise ValueError("The finalized plan must explicitly declare meta_analysis_if_eligible")
    is_random = method in RANDOM_METHODS
    expected_model = "random_effects" if is_random else "fixed_effects"
    if plan.get("statistical_model") != expected_model:
        raise ValueError("Selected method does not match the statistical model declared in the finalized plan")
    if plan.get("dependence_handling") != "select_one_per_study":
        raise ValueError("V4.22.0 requires the plan to declare select_one_per_study dependence handling")
    if plan.get("unit_harmonization") not in {"no_conversion", "separate_incompatible_units"}:
        raise ValueError("V4.22.0 does not execute planned unit conversions")
    declared_heterogeneity = set(plan.get("heterogeneity_methods") or [])
    required_heterogeneity = {"q_test", "i_squared"}
    if is_random:
        required_heterogeneity.add("tau_squared")
    if prediction_interval:
        required_heterogeneity.add("prediction_interval")
    if not required_heterogeneity.issubset(declared_heterogeneity):
        raise ValueError("Finalized plan must predeclare Q, I-squared, tau-squared for random effects, and prediction interval when requested")

    estimator_label = TAU_METHOD_LABELS.get(method)
    if is_random and not _planned(plan, f"tau_squared_estimator:{estimator_label}"):
        raise ValueError("Selected tau-squared estimator was not predeclared in the finalized sensitivity plan")
    if prediction_interval and not is_random:
        raise ValueError("Prediction intervals are only supported for random-effects models")
    if inference_method is None:
        inference_method = INFERENCE_MKH if is_random else INFERENCE_WALD
    if not isinstance(inference_method, str) or inference_method not in SUPPORTED_INFERENCE:
        raise ValueError("Unsupported confidence-interval inference method")
    if is_random:
        if inference_method == INFERENCE_WALD:
            raise ValueError("Random-effects execution in V4.22.0 requires Hartung-Knapp or modified Hartung-Knapp inference")
        if not _planned(plan, f"random_effects_inference:{inference_method}"):
            raise ValueError("Selected small-sample inference method was not predeclared in the finalized sensitivity plan")
    elif inference_method != INFERENCE_WALD:
        raise ValueError("Hartung-Knapp inference is only implemented for random-effects models")
    if prediction_interval and not _planned(plan, "prediction_interval:cochrane_simple"):
        raise ValueError("The selected prediction-interval procedure was not predeclared in the finalized sensitivity plan")

    pkg = package_report.get("input_package") or {}
    if package_report.get("preflight_status") == "blocked":
        raise ValueError("Preflight package is blocked")
    review = eligibility_review
    if review.get("package_digest") != package_report.get("package_digest"):
        raise ValueError("Eligibility review is not bound to this input package digest")
    review_data = review.get("review") or review
    if review_data.get("meta_analysis_authorized") is not False:
        raise ValueError("Eligibility review authorization state is invalid")
    if not isinstance(review_data.get("result_adjudications"), list):
        raise ValueError("Eligibility review has no result-level adjudications")

    group_review = next((item for item in review_data.get("estimand_groups", []) if item.get("group_id") == group_id), None)
    if group_review is None:
        raise ValueError("Requested estimand group is absent from the eligibility review")
    if group_review.get("status") != "candidate_for_later_method_specific_review":
        raise ValueError("Estimand group is not a candidate after human eligibility adjudication")
    result_ids = list(next((g.get("result_ids", []) for g in pkg.get("groups", []) if g.get("group_id") == group_id), []))
    if len(result_ids) < 2:
        raise ValueError("At least two independent study results are required")
    if len(set(result_ids)) != len(result_ids):
        raise ValueError("Duplicate result IDs are not allowed")

    adjudications = {x.get("result_id"): x for x in review_data["result_adjudications"]}
    if set(result_ids) - set(adjudications):
        raise ValueError("Every result in the estimand group requires an adjudication")
    selected_adjudications = [adjudications[x] for x in result_ids]
    study_units = [x.get("study_unit_id") for x in selected_adjudications]
    if len(set(study_units)) != len(study_units) or any(not x for x in study_units):
        raise ValueError("Exactly one result per distinct study unit is required")
    if group_review.get("result_count") != len(result_ids) or sorted(group_review.get("study_unit_ids") or []) != sorted(study_units):
        raise ValueError("Eligibility-review group membership does not match the frozen package results")
    for item in selected_adjudications:
        if item.get("independence_status") != "independent":
            raise ValueError("All included study units must be explicitly adjudicated independent")
        if item.get("arm_structure") not in {"single_arm", "multi_arm_no_shared_control"}:
            raise ValueError("Unknown or shared-control arm structures are not supported")
        if item.get("variance_status") != "reported_ci":
            raise ValueError("V4.22.0 requires a reported confidence interval; reported SE alone is not accepted")
        if item.get("decision") != "eligible_for_method_review":
            raise ValueError("Every result must be marked eligible_for_method_review")

    blocked_ids: set[str] = set()
    for warning in package_report.get("warnings", []):
        if warning.get("code") in DEPENDENCY_CODES:
            blocked_ids.update(warning.get("result_ids", []))
    if blocked_ids.intersection(result_ids):
        raise ValueError("Possible duplicate or shared-cohort warnings remain unresolved for this group")

    group = next((g for g in pkg.get("groups", []) if g.get("group_id") == group_id), None)
    if group is None:
        raise ValueError("Estimand group is absent from the frozen input package")
    dimensions = group.get("dimensions") or {}
    measure = dimensions.get("effect_measure")
    if measure not in SUPPORTED_MEASURES:
        raise ValueError(f"Effect measure '{measure}' is not supported by V4.22.0")
    if measure not in set(plan.get("planned_effect_measures") or []):
        raise ValueError("Effect measure was not declared in the finalized analysis plan")

    by_id = {x.get("result_id"): x for x in pkg.get("results", [])}
    if set(result_ids) - set(by_id):
        raise ValueError("Estimand group references a result absent from the frozen package")
    study_effects: list[dict[str, Any]] = []
    for rid, adjudication in zip(result_ids, selected_adjudications):
        source_result = by_id[rid]
        if (source_result.get("effect") or {}).get("measure") != measure:
            raise ValueError(f"{rid}: result effect measure does not match its frozen estimand group")
        item = _study_effect(source_result, measure)
        item["study_unit_id"] = adjudication["study_unit_id"]
        study_effects.append(item)

    yi = [x["analysis_scale_estimate"] for x in study_effects]
    vi = [x["within_study_variance"] for x in study_effects]
    fixed_weights = [1.0 / v for v in vi]
    sum_fixed_weights = fsum(fixed_weights)
    fixed_mu = fsum(w * y for w, y in zip(fixed_weights, yi)) / sum_fixed_weights
    q = fsum(w * (y - fixed_mu) ** 2 for w, y in zip(fixed_weights, yi))
    k = len(yi)
    df = k - 1
    q_p = float(chi2.sf(q, df))

    tau2: float | None = None
    tau_estimator = None
    if method == METHOD_COMMON:
        pooled = fixed_mu
        unadjusted_se = sqrt(1.0 / sum_fixed_weights)
        weights = fixed_weights
        model_label = "common_effect_inverse_variance"
        interpretation = (
            "Common-effect estimate under the assumption that all included studies estimate "
            "one common underlying effect. Heterogeneity is reported separately."
        )
    else:
        if method == METHOD_RANDOM_DL:
            tau2 = _tau2_dl(yi, vi, q, df, fixed_weights)
        elif method == METHOD_RANDOM_REML:
            tau2 = _tau2_reml(yi, vi)
        elif method == METHOD_RANDOM_PM:
            tau2 = _tau2_pm(yi, vi, df)
        tau_estimator = TAU_METHOD_LABELS[method]
        pooled, unadjusted_se, weights = _weighted_summary(yi, vi, tau2)
        model_label = method
        interpretation = (
            f"Mean of a normal distribution of study-specific true effects using {tau_estimator}; "
            "the tau-squared estimate has sampling uncertainty and does not establish transportability."
        )

    inference_scale_se = unadjusted_se
    hk_q = None
    hk_q_adjusted = None
    ci_multiplier = float(norm.ppf(0.975))
    ci_distribution = "standard_normal"
    ci_df = None
    if is_random:
        hk_q = _q_at_tau(yi, vi, tau2) / df
        hk_q_adjusted = max(1.0, hk_q) if inference_method == INFERENCE_MKH else hk_q
        inference_scale_se = sqrt(max(0.0, hk_q_adjusted) / fsum(weights))
        ci_df = df
        ci_multiplier = float(t.ppf(0.975, df))
        ci_distribution = "student_t"

    lower = pooled - ci_multiplier * inference_scale_se
    upper = pooled + ci_multiplier * inference_scale_se
    normal_lower = pooled - float(norm.ppf(0.975)) * unadjusted_se
    normal_upper = pooled + float(norm.ppf(0.975)) * unadjusted_se
    if measure in RATIO_MEASURES:
        pooled_reported = exp(pooled)
        lower_reported, upper_reported = exp(lower), exp(upper)
        normal_lower_reported, normal_upper_reported = exp(normal_lower), exp(normal_upper)
        summary_scale = "ratio_scale_back_transformed_from_log"
    else:
        pooled_reported, lower_reported, upper_reported = pooled, lower, upper
        normal_lower_reported, normal_upper_reported = normal_lower, normal_upper
        summary_scale = "original_additive_scale"

    prediction = {"requested": prediction_interval, "generated": False, "method": "cochrane_simple_t_k_minus_1", "analysis_scale": "log" if measure in RATIO_MEASURES else "additive", "reported_scale": summary_scale, "lower": None, "upper": None, "level": 95.0, "funnel_plot_asymmetry_assessed": False, "interpretation": "Not generated."}
    if prediction_interval:
        if k >= 5:
            pi_multiplier = float(t.ppf(0.975, k - 1))
            pi_half = pi_multiplier * sqrt(tau2 + unadjusted_se * unadjusted_se)
            pi_lower, pi_upper = pooled - pi_half, pooled + pi_half
            if measure in RATIO_MEASURES:
                pi_lower, pi_upper = exp(pi_lower), exp(pi_upper)
            prediction.update({"generated": True, "lower": pi_lower, "upper": pi_upper, "interpretation": "Approximate range for an underlying effect in a new study similar to the included studies; strongly dependent on the normal random-effects assumption."})
        else:
            prediction["interpretation"] = "Not generated: the current policy requires at least five independent studies; with fewer studies, prediction intervals can be spuriously wide or narrow."

    q_i2 = max(0.0, (q - df) / q) * 100.0 if q > 0 else 0.0
    sum_w = fsum(weights)
    typical_within_variance = None
    tau_i2 = None
    if is_random:
        numerator = df * fsum(fixed_weights)
        denominator = sum_fixed_weights * sum_fixed_weights - fsum(w * w for w in fixed_weights)
        if denominator > 0:
            typical_within_variance = numerator / denominator
            tau_i2 = 100.0 * tau2 / (tau2 + typical_within_variance) if (tau2 + typical_within_variance) > 0 else 0.0

    warnings = [
        "Standard errors were derived only from reported confidence-interval widths using a normal approximation; no SE-only input was accepted.",
        "The normal approximation assumes a symmetric confidence interval on the analysis scale; clearly asymmetric intervals are rejected.",
        "The selected confidence interval uses a Student-t Hartung-Knapp procedure for random effects; results can be unstable with very few studies.",
        "No prediction interval is generated unless requested and at least five studies are available; no subgroup analysis, meta-regression, small-study-effect analysis or publication-bias test was performed.",
        "Statistical pooling does not establish biological validity, causality, or clinical relevance.",
    ]
    if is_random:
        estimator_display = {"der_simonian_laird_moments": "DerSimonian-Laird", "restricted_maximum_likelihood": "REML", "paule_mandel_empirical_quadratic": "Paule-Mandel"}[tau_estimator]
        warnings.append(f"Between-study variance was estimated with {estimator_display}; estimator performance depends on the data-generating conditions.")
    if is_random and k < 5:
        warnings.append("Fewer than five studies: tau-squared and small-sample inference are uncertain; interpret all intervals cautiously.")
    if is_random and tau2 == 0.0 and inference_method == INFERENCE_HK:
        warnings.append("Standard Hartung-Knapp can produce a narrow interval when estimated heterogeneity is zero; compare the modified procedure and Wald interval as sensitivity analyses.")
    if is_random and inference_method == INFERENCE_MKH:
        warnings.append("Modified Hartung-Knapp applies max(1, q_HK); it can be conservative, especially with only two studies.")
    if prediction_interval and not prediction["generated"]:
        warnings.append(prediction["interpretation"])
    if prediction["generated"]:
        warnings.append("The simple prediction interval relies on normally distributed study effects and may be unreliable even with five studies; it is an exploratory summary, not a guarantee for a future study.")
        warnings.append("MEDUSA did not assess funnel-plot asymmetry; this should be reviewed independently before interpreting the prediction interval.")
    if q_i2 >= 50.0:
        warnings.append("Q-based I-squared is at least 50%; interpret the pooled summary cautiously and investigate clinical/methodological heterogeneity.")

    return {
        "execution_schema": "medusa.method-specific-meta-analysis.v2",
        "method": method,
        "method_version": METHOD_VERSION,
        "model": model_label,
        "group_id": group_id,
        "effect_measure": measure,
        "unit": dimensions.get("unit"),
        "analysis_scale": "log" if measure in RATIO_MEASURES else "additive",
        "summary_scale": summary_scale,
        "number_of_studies": k,
        "study_unit_ids": sorted(study_units),
        "study_effects": study_effects,
        "pooled_estimate_analysis_scale": pooled,
        "pooled_standard_error_analysis_scale": unadjusted_se,
        "inferential_standard_error_analysis_scale": inference_scale_se,
        "pooled_ci_95_analysis_scale": {"lower": lower, "upper": upper, "level": 95.0},
        "normal_wald_ci_95_analysis_scale": {"lower": normal_lower, "upper": normal_upper, "level": 95.0},
        "pooled_estimate": pooled_reported,
        "pooled_ci_95": {"lower": lower_reported, "upper": upper_reported, "level": 95.0},
        "normal_wald_ci_95": {"lower": normal_lower_reported, "upper": normal_upper_reported, "level": 95.0},
        "confidence_interval": {"method": inference_method, "distribution": ci_distribution, "degrees_of_freedom": ci_df, "multiplier": ci_multiplier, "hartung_knapp_q": hk_q, "hartung_knapp_q_used": hk_q_adjusted},
        "prediction_interval_95": prediction,
        "heterogeneity": {
            "cochran_q": q,
            "degrees_of_freedom": df,
            "q_test_p_value": q_p,
            "i_squared_percent": q_i2,
            "i_squared_definition": "cochran_q_based",
            "i_squared_tau_typical_variance_percent": tau_i2,
            "typical_within_study_variance": typical_within_variance,
            "tau_squared": tau2,
            "tau": sqrt(tau2) if tau2 is not None else None,
            "tau_squared_estimator": tau_estimator,
        },
        "study_weights": [
            {"result_id": x["result_id"], "study_unit_id": x["study_unit_id"], "weight": w,
             "weight_percent": 100.0 * w / sum_w}
            for x, w in zip(study_effects, weights)
        ],
        "interpretation": interpretation,
        "warnings": warnings,
        "variance_derivation": "CI_width / (2 * z_(1+CI_level)/2), after scale-specific symmetry check",
        "confidence_interval_method": inference_method,
        "meta_analysis_performed": True,
        "inferential_analysis_performed": True,
        "clinical_use_authorized": False,
    }
