from __future__ import annotations

from collections import defaultdict
from datetime import date, timezone
import math
import warnings
from typing import Any

import numpy as np
from scipy.stats import linregress, t as student_t

from medusa.intelligence.common import base_report, describe, validate_points
from medusa.intelligence.types import IntelligencePoint

LONGITUDINAL_ENGINE_VERSION = "0.2.0"
DEFAULT_MINIMUM_TIMEPOINTS = 3
DEFAULT_BOOTSTRAP_REPLICATES = 2000
MIN_SUBJECTS_FOR_BOOTSTRAP_INTERVAL = 5


def _validate_parameters(parameters: dict[str, Any] | None) -> tuple[list[str], int, int, int, int]:
    params = parameters or {}
    variable_codes = params.get("variable_codes")
    if not isinstance(variable_codes, list) or not variable_codes:
        raise ValueError("variable_codes must be a non-empty list")
    if not all(isinstance(code, str) and code.strip() for code in variable_codes):
        raise ValueError("variable_codes must contain non-empty strings")
    if len(variable_codes) != len(set(variable_codes)):
        raise ValueError("variable_codes must contain unique values")
    if len(variable_codes) > 20:
        raise ValueError("A maximum of 20 variables may be analyzed in one longitudinal run")

    minimum_timepoints = params.get("minimum_distinct_timepoints", DEFAULT_MINIMUM_TIMEPOINTS)
    if isinstance(minimum_timepoints, bool) or not isinstance(minimum_timepoints, int) or not 3 <= minimum_timepoints <= 50:
        raise ValueError("minimum_distinct_timepoints must be an integer between 3 and 50")

    minimum_span_days = params.get("minimum_span_days", 0)
    if isinstance(minimum_span_days, bool) or not isinstance(minimum_span_days, int) or not 0 <= minimum_span_days <= 36500:
        raise ValueError("minimum_span_days must be an integer between 0 and 36500")

    bootstrap_replicates = params.get("bootstrap_replicates", DEFAULT_BOOTSTRAP_REPLICATES)
    if isinstance(bootstrap_replicates, bool) or not isinstance(bootstrap_replicates, int) or not 200 <= bootstrap_replicates <= 10000:
        raise ValueError("bootstrap_replicates must be an integer between 200 and 10000")

    bootstrap_seed = params.get("bootstrap_seed", 2026)
    if isinstance(bootstrap_seed, bool) or not isinstance(bootstrap_seed, int) or not 0 <= bootstrap_seed <= 2**32 - 1:
        raise ValueError("bootstrap_seed must be an integer between 0 and 4294967295")

    return variable_codes, minimum_timepoints, minimum_span_days, bootstrap_replicates, bootstrap_seed


def _bootstrap_median_interval(
    values: list[float], *, replicates: int, seed: int
) -> dict[str, Any] | None:
    """Percentile interval from resampling independent participant-level slopes."""
    if len(values) < MIN_SUBJECTS_FOR_BOOTSTRAP_INTERVAL:
        return None
    if not all(math.isfinite(x) for x in values):
        raise ValueError("Participant slopes must be finite")
    rng = np.random.default_rng(seed)
    sample = np.asarray(values, dtype=float)
    bootstrap_medians = np.empty(replicates, dtype=float)
    # Process bounded chunks so memory use does not scale as replicates × cohort size.
    chunk_size = 256
    for start in range(0, replicates, chunk_size):
        stop = min(start + chunk_size, replicates)
        indices = rng.integers(0, len(sample), size=(stop - start, len(sample)))
        bootstrap_medians[start:stop] = np.median(sample[indices], axis=1)
    lower, upper = np.quantile(bootstrap_medians, [0.025, 0.975])
    return {
        "lower": float(lower),
        "upper": float(upper),
        "confidence_level": 0.95,
        "method": "participant-cluster percentile bootstrap of median individual OLS slopes",
        "replicates": replicates,
        "seed": seed,
        "interpretation": "Exploratory interval for the cohort median descriptive slope; not a causal or validated aging-rate interval.",
    }


def _validate_model_parameters(parameters: dict[str, Any] | None) -> tuple[str, str]:
    params = parameters or {}
    model_type = params.get("model_type")
    if model_type is None:
        model_type = "individual_ols"
    if model_type not in {"individual_ols", "mixed_effects_random_intercept", "mixed_effects_random_intercept_slope"}:
        raise ValueError("model_type must be individual_ols, mixed_effects_random_intercept, or mixed_effects_random_intercept_slope")
    default_estimand = "within_person_change" if model_type == "individual_ols" else "population_average_change"
    estimand = params.get("estimand", default_estimand)
    if estimand not in {"within_person_change", "population_average_change"}:
        raise ValueError(
            "estimand must be within_person_change or population_average_change; "
            "between_person_difference and future_prediction are not implemented in this release"
        )
    if estimand == "population_average_change" and model_type == "individual_ols":
        raise ValueError("population_average_change requires a mixed-effects model_type")
    return model_type, estimand


def _aggregate_replicate_values(points: list[IntelligencePoint]) -> float:
    """Average technical replicate groups equally, then average ungrouped units."""
    grouped: dict[tuple[str, str], list[float]] = defaultdict(list)
    ungrouped: list[float] = []
    for point in points:
        if point.replicate_group_id:
            grouped[(point.replicate_type or "unspecified", point.replicate_group_id)].append(float(point.value))
        else:
            ungrouped.append(float(point.value))
    units = [float(np.mean(values)) for values in grouped.values()] + ungrouped
    return float(np.mean(units))


def _fit_mixed_effects(
    observations: list[tuple[str, float, float]], *, random_slope: bool
) -> dict[str, Any]:
    """Fit a Gaussian linear mixed model; exploratory output, never a clinical estimate."""
    by_subject: dict[str, int] = defaultdict(int)
    for subject_id, _, _ in observations:
        by_subject[subject_id] += 1
    eligible_subjects = {subject for subject, count in by_subject.items() if count >= 3}
    retained = [row for row in observations if row[0] in eligible_subjects]
    if len(eligible_subjects) < 5:
        return {
            "status": "insufficient_subjects",
            "subject_count": len(eligible_subjects),
            "minimum_subjects_required": 5,
            "interpretation": "Prototype fit gate only; not a formal sample-size calculation.",
        }
    try:
        import statsmodels.api as sm
    except ImportError as exc:
        raise ValueError("Mixed-effects models require the optional dependency: pip install -e '.[stats]'") from exc

    y = np.asarray([row[2] for row in retained], dtype=float)
    x = np.asarray([row[1] for row in retained], dtype=float)
    groups = np.asarray([row[0] for row in retained], dtype=object)
    exog = sm.add_constant(x)
    exog_re = sm.add_constant(x) if random_slope else np.ones((len(x), 1), dtype=float)
    try:
        model = sm.MixedLM(endog=y, exog=exog, groups=groups, exog_re=exog_re)
        from statsmodels.tools.sm_exceptions import ConvergenceWarning
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            fitted = model.fit(reml=True, method="lbfgs", disp=False)
        if not bool(fitted.converged):
            return {
                "status": "not_converged",
                "model": "linear_mixed_effects_random_intercept_and_slope" if random_slope else "linear_mixed_effects_random_intercept",
                "subject_count": len(eligible_subjects),
                "observation_count": len(retained),
                "converged": False,
                "warning_types": sorted({type(item.message).__name__ for item in caught}),
                "interpretation": "Coefficient suppressed because the optimizer did not converge; revise the model specification and study design before interpreting.",
            }
        fixed_slope = float(fitted.fe_params[1])
        slope_se = float(fitted.bse_fe[1])
        if not math.isfinite(fixed_slope) or not math.isfinite(slope_se):
            raise ValueError("non-finite mixed-effects estimate")
        return {
            "status": "converged" if bool(fitted.converged) else "not_converged",
            "model": "linear_mixed_effects_random_intercept_and_slope" if random_slope else "linear_mixed_effects_random_intercept",
            "estimand": "population_average_change",
            "population_average_slope_per_day": fixed_slope,
            "population_average_slope_per_30_days": float(fixed_slope * 30.0),
            "standard_error_per_day": slope_se,
            "confidence_interval_95_per_day": {
                "lower": float(fixed_slope - 1.96 * slope_se),
                "upper": float(fixed_slope + 1.96 * slope_se),
                "method": "Wald normal interval from the fitted mixed-effects model; exploratory",
            },
            "subject_count": len(eligible_subjects),
            "observation_count": len(retained),
            "random_effect_covariance": np.asarray(fitted.cov_re, dtype=float).tolist(),
            "residual_variance": float(fitted.scale),
            "converged": bool(fitted.converged),
            "warning_types": sorted({type(item.message).__name__ for item in caught if isinstance(item.message, ConvergenceWarning)}),
            "fit_method": "restricted maximum likelihood (REML), L-BFGS",
            "interpretation": "Fixed time coefficient from a linear mixed model. It is a population-level model parameter, not a causal effect or a validated biological rate.",
        }
    except Exception as exc:
        return {
            "status": "fit_failed",
            "model": "linear_mixed_effects_random_intercept_and_slope" if random_slope else "linear_mixed_effects_random_intercept",
            "subject_count": len(eligible_subjects),
            "observation_count": len(retained),
            "safe_error": type(exc).__name__,
            "interpretation": "No population-average coefficient is reported because the model did not fit reliably.",
        }


def _fit_subject_trajectory(
    subject_id: str,
    day_values: dict[date, list[float]],
    *,
    minimum_timepoints: int,
    minimum_span_days: int,
    unit: str,
) -> dict[str, Any]:
    dates = sorted(day_values)
    y = np.asarray([float(np.mean(day_values[d])) for d in dates], dtype=float)
    n = len(dates)
    first_date = dates[0]
    last_date = dates[-1]
    span_days = int((last_date - first_date).days)
    base = {
        "subject_id": subject_id,
        "status": "insufficient_timepoints",
        "distinct_timepoints": n,
        "raw_measurement_count": int(sum(len(v) for v in day_values.values())),
        "same_day_replicates_aggregated": int(sum(max(0, len(v) - 1) for v in day_values.values())),
        "first_observation_date": first_date.isoformat(),
        "last_observation_date": last_date.isoformat(),
        "follow_up_span_days": span_days,
        "unit": unit,
        "baseline_value": float(y[0]),
        "latest_value": float(y[-1]),
        "observed_change_first_to_last": float(y[-1] - y[0]),
        "slope_per_day": None,
        "slope_per_30_days": None,
        "r_squared_descriptive": None,
        "slope_standard_error_per_day": None,
        "slope_confidence_interval_95": None,
    }
    if n < minimum_timepoints:
        base["reason"] = "minimum_distinct_timepoints_not_met"
        return base
    if span_days < minimum_span_days:
        base["reason"] = "minimum_follow_up_span_not_met"
        base["minimum_span_days_required"] = minimum_span_days
        base["status"] = "insufficient_follow_up_span"
        return base

    x = np.asarray([(d - first_date).days for d in dates], dtype=float)
    fit = linregress(x, y)
    slope = float(fit.slope)
    if not math.isfinite(slope):
        base["reason"] = "non_finite_slope"
        base["status"] = "non_estimable"
        return base

    standard_error = float(fit.stderr) if fit.stderr is not None and math.isfinite(float(fit.stderr)) else None
    fitted_values = float(fit.intercept) + slope * x
    residuals = y - fitted_values
    residual_lag1 = None
    residual_abs_fitted_correlation = None
    if n >= 4 and float(np.std(residuals[:-1])) > 0 and float(np.std(residuals[1:])) > 0:
        residual_lag1 = float(np.corrcoef(residuals[:-1], residuals[1:])[0, 1])
    if n >= 4 and float(np.std(np.abs(residuals))) > 0 and float(np.std(fitted_values)) > 0:
        residual_abs_fitted_correlation = float(np.corrcoef(np.abs(residuals), fitted_values)[0, 1])
    slope_ci = None
    if standard_error is not None and standard_error > 0 and n > 2:
        critical_value = float(student_t.ppf(0.975, df=n - 2))
        margin = critical_value * standard_error
        slope_ci = {
            "lower": float(slope - margin),
            "upper": float(slope + margin),
            "confidence_level": 0.95,
            "method": "ordinary least-squares t interval conditional on linearity and independent, homoscedastic residual assumptions",
        }

    base.update({
        "status": "descriptive_linear_trajectory",
        "slope_per_day": slope,
        "slope_per_30_days": float(slope * 30.0),
        "r_squared_descriptive": float(fit.rvalue ** 2) if math.isfinite(float(fit.rvalue)) else None,
        "slope_standard_error_per_day": standard_error,
        "slope_confidence_interval_95": slope_ci,
        "residual_rmse": float(np.sqrt(np.mean(residuals ** 2))),
        "residual_lag1_autocorrelation_descriptive": residual_lag1,
        "absolute_residual_fitted_value_correlation_descriptive": residual_abs_fitted_correlation,
        "assumption_check_note": "Descriptive diagnostics only; no formal pass/fail test, and small timepoint counts limit interpretation.",
        "time_origin": "participant_first_observation",
        "model": "ordinary_least_squares_linear_trend_on_elapsed_calendar_days",
        "reason": None,
    })
    return base


def analyze_longitudinal_trajectories(
    points: list[IntelligencePoint],
    parameters: dict | None = None,
    *,
    visit_context: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Analyze within-participant trends or an exploratory population-average mixed model."""
    rows = validate_points(points)
    (
        variable_codes,
        minimum_timepoints,
        minimum_span_days,
        bootstrap_replicates,
        bootstrap_seed,
    ) = _validate_parameters(parameters)
    model_type, estimand = _validate_model_parameters(parameters)

    selected = [p for p in rows if p.variable_code in set(variable_codes)]
    missing_codes = sorted(set(variable_codes) - {p.variable_code for p in selected})
    if missing_codes:
        raise ValueError(f"Requested variable_codes are absent from selected measurements: {missing_codes}")

    report = base_report("longitudinal", selected)
    feature_results: list[dict[str, Any]] = []
    for code in variable_codes:
        feature_rows = [p for p in selected if p.variable_code == code]
        units = {p.unit for p in feature_rows}
        if len(units) != 1:
            raise ValueError(f"Longitudinal variable {code} must use exactly one unit; found mixed units")
        domains = {p.domain_id for p in feature_rows}
        if len(domains) != 1:
            raise ValueError(f"Longitudinal variable {code} must belong to exactly one biological domain")
        unit = next(iter(units))

        by_subject_day: dict[str, dict[date, list[IntelligencePoint]]] = defaultdict(lambda: defaultdict(list))
        for point in feature_rows:
            # Explicit visit actual date takes precedence. Legacy measurements use UTC date.
            utc_date = point.visit_date or (
                point.observed_at.astimezone(timezone.utc).date()
                if point.observed_at.tzinfo else point.observed_at.date()
            )
            by_subject_day[point.subject_id][utc_date].append(point)

        subject_trajectories: list[dict[str, Any]] = []
        mixed_observations: list[tuple[str, float, float]] = []
        for subject_id, raw_day_map in sorted(by_subject_day.items()):
            dates = sorted(raw_day_map)
            day_values = {day: [_aggregate_replicate_values(raw_day_map[day])] for day in dates}
            trajectory = _fit_subject_trajectory(
                subject_id,
                day_values,
                minimum_timepoints=minimum_timepoints,
                minimum_span_days=minimum_span_days,
                unit=unit,
            )
            raw_points = [point for day in dates for point in raw_day_map[day]]
            trajectory["raw_measurement_count"] = len(raw_points)
            trajectory["same_day_replicates_aggregated"] = len(raw_points) - len(dates)
            trajectory["technical_measurement_count"] = sum(p.replicate_type == "technical" for p in raw_points)
            trajectory["biological_measurement_count"] = sum(p.replicate_type == "biological" for p in raw_points)
            trajectory["replicate_group_count"] = len({(p.replicate_type, p.replicate_group_id) for p in raw_points if p.replicate_group_id})
            trajectory["linked_visit_count"] = len({p.visit_id for p in raw_points if p.visit_id})
            intervals = [(dates[i] - dates[i - 1]).days for i in range(1, len(dates))]
            trajectory["visit_intervals_days"] = intervals
            trajectory["irregular_spacing"] = len(set(intervals)) > 1
            subject_trajectories.append(trajectory)
            for day, values in day_values.items():
                mixed_observations.append((subject_id, float((day - dates[0]).days), float(values[0])))

        eligible = [x for x in subject_trajectories if x["status"] == "descriptive_linear_trajectory"]
        slopes = [float(x["slope_per_day"]) for x in eligible]
        aggregate = describe(slopes)
        aggregate_30d = {
            key: (float(value * 30.0) if key != "n" and value is not None else value)
            for key, value in aggregate.items()
        }
        ci = _bootstrap_median_interval(slopes, replicates=bootstrap_replicates, seed=bootstrap_seed)
        ci_30d = None if ci is None else {
            **ci,
            "lower": float(ci["lower"] * 30.0),
            "upper": float(ci["upper"] * 30.0),
            "method": ci["method"] + "; interval scaled to 30 days",
        }
        method_version_counts: dict[str, int] = defaultdict(int)
        for point in feature_rows:
            method_version_counts[point.method_version or "not_specified"] += 1
        mixed_result = None
        if model_type != "individual_ols":
            mixed_result = _fit_mixed_effects(
                mixed_observations,
                random_slope=(model_type == "mixed_effects_random_intercept_slope"),
            )

        status = "individual_only" if len(eligible) < 2 else "descriptive_cohort_summary"
        if len(eligible) == 0:
            status = "insufficient_longitudinal_data"
        feature_results.append({
            "variable_code": code,
            "domain_id": next(iter(domains)),
            "unit": unit,
            "status": status,
            "estimand": estimand,
            "model_type": model_type,
            "measurement_method_version_counts": dict(sorted(method_version_counts.items())),
            "subject_count_with_any_measurement": len(subject_trajectories),
            "subject_count_with_estimable_trajectory": len(eligible),
            "subject_count_insufficient_or_non_estimable": len(subject_trajectories) - len(eligible),
            "minimum_distinct_timepoints": minimum_timepoints,
            "minimum_follow_up_span_days": minimum_span_days,
            "individual_slope_distribution_per_day": aggregate,
            "individual_slope_distribution_per_30_days": aggregate_30d,
            "cohort_median_slope_bootstrap_interval_95_per_day": ci,
            "cohort_median_slope_bootstrap_interval_95_per_30_days": ci_30d,
            "bootstrap_interval_status": (
                "available" if ci is not None else
                f"not_calculated_less_than_{MIN_SUBJECTS_FOR_BOOTSTRAP_INTERVAL}_eligible_subjects"
            ),
            "mixed_effects_result": mixed_result,
            "individual_trajectories": subject_trajectories,
            "aggregation_unit": "participant; one mean value per UTC calendar day, with technical replicate groups averaged before timepoint averaging",
            "interpretation": (
                "Participant-specific descriptive linear trends in the recorded variable. Slope direction has no universal health meaning; "
                "no biological aging rate, organ health, treatment response, or causal effect is inferred."
            ),
        })

    visit_rows = visit_context or []
    visit_status_counts: dict[str, int] = defaultdict(int)
    missingness_type_counts: dict[str, int] = defaultdict(int)
    missingness_variable_counts: dict[str, int] = defaultdict(int)
    for visit in visit_rows:
        visit_status_counts[str(visit.get("visit_status", "unknown"))] += 1
        for missing in visit.get("missingness_records", []):
            missingness_type_counts[str(missing.get("missingness_type", "unknown"))] += 1
            if missing.get("variable_code"):
                missingness_variable_counts[str(missing["variable_code"])] += 1

    report.update({
        "analysis": "within_subject_longitudinal_descriptive_trajectories" if estimand == "within_person_change" else "population_average_longitudinal_mixed_effects",
        "estimand": estimand,
        "estimand_definition": (
            "Distribution of participant-specific changes per elapsed day; each participant contributes at most one slope per variable."
            if estimand == "within_person_change" else
            "Fixed time coefficient from a Gaussian linear mixed model over repeated observations; model-dependent population-level average change."
        ),
        "time_axis": "elapsed_utc_calendar_days_since_each_participant_first_observation",
        "time_zone_basis": "UTC calendar date; timezone-aware timestamps normalized to UTC, naive SQLite values assumed UTC by the shared data service",
        "same_day_replicate_rule": "Explicit technical replicate groups are averaged first; group means and ungrouped observations then receive equal weight in the UTC-calendar-day mean. Different visits on the same UTC date remain one temporal timepoint.",
        "missing_data_handling": "No imputation, interpolation, extrapolation, or smoothing. Visit status and missingness records are summarized descriptively; no missingness-adjusted estimate is fitted.",
        "visit_registry_summary": {
            "visit_count": len(visit_rows),
            "status_counts": dict(sorted(visit_status_counts.items())),
            "missingness_type_counts": dict(sorted(missingness_type_counts.items())),
            "missingness_variable_counts": dict(sorted(missingness_variable_counts.items())),
            "missingness_sensitivity_model_fitted": False,
        },
        "cohort_aggregation": "Participant-level slopes for within_person_change; mixed-model fixed time coefficient for population_average_change.",
        "model_type": model_type,
        "features": feature_results,
        "estimand_catalog": {
            "within_person_change": "Implemented: participant-specific OLS slopes and participant-level cohort summaries.",
            "population_average_change": "Implemented as an optional Gaussian linear mixed-effects model with random intercept or random intercept and slope.",
            "between_person_difference": "Not implemented: requires explicit between-person covariates and a separate estimand design.",
            "future_prediction": "Not implemented: requires a prediction target, horizon, time-aware validation and calibration assessment.",
        },
        "biological_aging_rate_estimated": False,
        "organ_age_estimated": False,
        "causal_effect_estimated": False,
        "limitations": [
            "Linear trends are descriptive summaries and may not represent nonlinear trajectories.",
            "Irregular visit spacing is represented by elapsed calendar days; no interpolation is performed.",
            "Technical replicate groups are averaged provisionally; biological replicate structure is not modeled as a separate hierarchical level.",
            "Different recorded visits on the same UTC calendar date collapse to one timepoint in this release.",
            "Residual autocorrelation and residual-versus-fitted summaries are descriptive diagnostics, not formal assumption tests.",
            "Mixed-effects model estimates depend on the Gaussian linear model, random-effects structure, and optimization convergence; no model selection or external validation is supplied.",
            "The visit registry describes missing visits and reasons but does not identify or correct missing-not-at-random mechanisms.",
            "No inverse-probability weighting, multiple imputation, joint dropout model, or missingness sensitivity fit is applied to the observational data.",
            "Time-varying confounding, changes in measurement method, and intervention exposure are not adjusted for.",
            "The participant bootstrap interval resamples participants and omits uncertainty from measurement, model specification, and missingness.",
            "No output is a validated biological-age estimate, aging rate, clinical result, treatment effect, or evidence of rejuvenation.",
        ],
        "interpretation": "This analysis describes recorded measurements under the selected statistical model. It does not infer why values changed or whether a change represents improvement, deterioration, aging, regeneration, or a treatment effect.",
    })
    return report
