from __future__ import annotations

import math
from collections import defaultdict
from typing import Callable

import numpy as np
from scipy.optimize import brentq, minimize
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    mean_absolute_error,
    mean_squared_error,
    r2_score,
    roc_auc_score,
)


class ValidationInputError(ValueError):
    """Raised when evaluation inputs are not suitable for the selected task."""


def _finite_vector(values: list[float], name: str) -> np.ndarray:
    arr = np.asarray(values, dtype=float)
    if arr.ndim != 1 or len(arr) == 0 or not np.isfinite(arr).all():
        raise ValidationInputError(f"{name} must be a non-empty finite 1-D vector")
    return arr


def _logit(p: np.ndarray) -> np.ndarray:
    p = np.clip(p, 1e-8, 1 - 1e-8)
    return np.log(p / (1 - p))


def _calibration_intercept(y: np.ndarray, p: np.ndarray) -> float | None:
    prevalence = float(np.mean(y))
    if prevalence <= 0 or prevalence >= 1:
        return None
    lp = _logit(p)

    def objective(intercept: float) -> float:
        z = np.clip(lp + intercept, -35, 35)
        return float(np.mean(1.0 / (1.0 + np.exp(-z))) - prevalence)

    try:
        return float(brentq(objective, -35, 35, maxiter=200))
    except (ValueError, RuntimeError):
        return None


def _calibration_slope(y: np.ndarray, p: np.ndarray) -> float | None:
    if len(np.unique(y)) < 2 or len(np.unique(np.round(p, 12))) < 2:
        return None
    x = _logit(p)

    def loss(params: np.ndarray) -> float:
        z = np.clip(params[0] + params[1] * x, -35, 35)
        # Stable Bernoulli negative log-likelihood.
        return float(np.mean(np.logaddexp(0.0, z) - y * z))

    result = minimize(loss, np.array([0.0, 1.0]), method="BFGS")
    if not result.success or not np.isfinite(result.x).all():
        return None
    return float(result.x[1])


def _cluster_bootstrap_indices(groups: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    unique_groups = np.unique(groups)
    sampled = rng.choice(unique_groups, size=len(unique_groups), replace=True)
    mapping: dict[str, np.ndarray] = {}
    for group in unique_groups:
        mapping[str(group)] = np.flatnonzero(groups == group)
    chunks = [mapping[str(group)] for group in sampled]
    return np.concatenate(chunks) if chunks else np.array([], dtype=int)


def _bootstrap_ci(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    groups: np.ndarray,
    metrics_fn: Callable[[np.ndarray, np.ndarray], dict[str, float | None]],
    replicates: int,
    seed: int,
    minimum_clusters: int = 10,
) -> dict:
    if replicates <= 0:
        return {"method": "not_requested", "replicates_requested": 0, "metrics": {}}
    cluster_count = len(np.unique(groups))
    if cluster_count < minimum_clusters:
        return {"method": "cluster_bootstrap_percentile_95_percent", "cluster_count": int(cluster_count), "replicates_requested": replicates, "metrics": {}, "status": "not_estimable_below_prespecified_minimum_cluster_count", "minimum_clusters": minimum_clusters}
    rng = np.random.default_rng(seed)
    values: dict[str, list[float]] = defaultdict(list)
    for _ in range(replicates):
        idx = _cluster_bootstrap_indices(groups, rng)
        if len(idx) < 2:
            continue
        try:
            sample_metrics = metrics_fn(y_true[idx], y_pred[idx])
        except (ValueError, ZeroDivisionError, FloatingPointError):
            continue
        for name, value in sample_metrics.items():
            if value is not None and math.isfinite(float(value)):
                values[name].append(float(value))
    output = {}
    minimum_valid = max(30, math.ceil(replicates * 0.6))
    for name, samples in values.items():
        if len(samples) < minimum_valid:
            output[name] = {
                "lower": None, "upper": None, "valid_replicates": len(samples),
                "status": "insufficient_valid_bootstrap_replicates",
            }
        else:
            output[name] = {
                "lower": float(np.quantile(samples, 0.025)),
                "upper": float(np.quantile(samples, 0.975)),
                "valid_replicates": len(samples),
                "status": "estimated_percentile_interval",
            }
    return {
        "method": "cluster_bootstrap_percentile_95_percent",
        "cluster_count": int(cluster_count),
        "replicates_requested": replicates,
        "metrics": output,
        "interpretation": "Intervals quantify sampling uncertainty under the observed cluster structure; they do not establish clinical validity.",
    }


def _regression_metrics(y: np.ndarray, pred: np.ndarray) -> dict:
    r2 = None if len(np.unique(y)) < 2 else float(r2_score(y, pred))
    slope = None
    intercept = None
    if len(np.unique(pred)) > 1:
        slope, intercept = np.polyfit(pred, y, 1)
    return {
        "mae": float(mean_absolute_error(y, pred)),
        "rmse": float(np.sqrt(mean_squared_error(y, pred))),
        "r2": r2,
        "mean_error_prediction_minus_observed": float(np.mean(pred - y)),
        "calibration_slope_observed_on_predicted": float(slope) if slope is not None else None,
        "calibration_intercept_observed_on_predicted": float(intercept) if intercept is not None else None,
    }


def _validate_probability_threshold(threshold: float, name: str = "decision_threshold") -> float:
    if not math.isfinite(threshold) or threshold <= 0.0 or threshold >= 1.0:
        raise ValidationInputError(f"{name} must be finite and strictly between 0 and 1")
    return float(threshold)


def _classification_metrics(y: np.ndarray, p: np.ndarray, threshold: float) -> dict:
    threshold = _validate_probability_threshold(threshold, "decision_threshold")
    if set(np.unique(y)).difference({0.0, 1.0}):
        raise ValidationInputError("binary_classification y_true must contain only 0 and 1")
    positives = int(np.sum(y == 1))
    negatives = int(np.sum(y == 0))
    if positives == 0 or negatives == 0:
        raise ValidationInputError("binary classification evaluation requires both positive and negative outcomes")
    predicted = (p >= threshold).astype(int)
    tp = int(np.sum((predicted == 1) & (y == 1)))
    tn = int(np.sum((predicted == 0) & (y == 0)))
    fp = int(np.sum((predicted == 1) & (y == 0)))
    fn = int(np.sum((predicted == 0) & (y == 1)))
    return {
        "auroc": float(roc_auc_score(y, p)),
        "auprc_average_precision": float(average_precision_score(y, p)),
        "brier_score": float(brier_score_loss(y, p)),
        "prevalence": float(np.mean(y)),
        "sensitivity_at_prespecified_threshold": float(tp / positives),
        "specificity_at_prespecified_threshold": float(tn / negatives),
        "positive_predictive_value_at_prespecified_threshold": float(tp / (tp + fp)) if tp + fp else None,
        "negative_predictive_value_at_prespecified_threshold": float(tn / (tn + fn)) if tn + fn else None,
        "decision_threshold": threshold,
        "confusion_matrix": {"true_positive": tp, "true_negative": tn, "false_positive": fp, "false_negative": fn},
    }


def _calibration_bins(y: np.ndarray, p: np.ndarray, bins: int = 10) -> list[dict]:
    order = np.argsort(p, kind="mergesort")
    chunks = np.array_split(order, min(bins, len(y)))
    output = []
    for index, chunk in enumerate(chunks, start=1):
        if len(chunk) == 0:
            continue
        output.append({
            "bin": index,
            "n": int(len(chunk)),
            "mean_predicted_probability": float(np.mean(p[chunk])),
            "observed_event_rate": float(np.mean(y[chunk])),
        })
    return output


def _decision_curve(y: np.ndarray, p: np.ndarray, thresholds: list[float]) -> dict:
    prevalence = float(np.mean(y))
    rows = []
    for threshold in thresholds:
        threshold = _validate_probability_threshold(threshold, "decision_thresholds")
        pred_positive = p >= threshold
        tp = int(np.sum(pred_positive & (y == 1)))
        fp = int(np.sum(pred_positive & (y == 0)))
        n = len(y)
        model_nb = tp / n - (fp / n) * threshold / (1 - threshold)
        all_nb = prevalence - (1 - prevalence) * threshold / (1 - threshold)
        rows.append({
            "threshold": float(threshold),
            "model_net_benefit": float(model_nb),
            "treat_all_net_benefit": float(all_nb),
            "treat_none_net_benefit": 0.0,
        })
    return {
        "status": "descriptive_only_not_a_clinical_recommendation",
        "thresholds": rows,
        "note": "Decision-curve results are interpretable only for a justified context of use and thresholds prespecified with clinical and stakeholder input.",
    }


def evaluate_predictions(
    *,
    task_type: str,
    y_true: list[float],
    y_pred: list[float],
    group_ids: list[str],
    decision_threshold: float = 0.5,
    decision_thresholds: list[float] | None = None,
    bootstrap_replicates: int = 500,
    random_seed: int = 42,
    prediction_lower: list[float] | None = None,
    prediction_upper: list[float] | None = None,
    subgroup_labels: dict[str, list[str]] | None = None,
    min_subgroup_size: int = 10,
    minimum_clusters_for_ci: int = 10,
) -> dict:
    y = _finite_vector(y_true, "y_true")
    pred = _finite_vector(y_pred, "y_pred")
    groups = np.asarray(group_ids, dtype=str)
    if len(y) != len(pred) or len(y) != len(groups):
        raise ValidationInputError("y_true, y_pred and group_ids must have equal lengths")
    if task_type not in {"regression", "binary_classification"}:
        raise ValidationInputError("Unsupported task_type")

    if task_type == "regression":
        point_metrics = _regression_metrics(y, pred)
        metric_fn = _regression_metrics
        calibration = {
            "type": "linear_observed_on_predicted",
            "slope": point_metrics["calibration_slope_observed_on_predicted"],
            "intercept": point_metrics["calibration_intercept_observed_on_predicted"],
            "ideal_slope": 1.0,
            "ideal_intercept": 0.0,
        }
        decision = {"status": "not_applicable_for_regression"}
    else:
        if np.any((pred < 0) | (pred > 1)):
            raise ValidationInputError("binary_classification y_pred must be probabilities between 0 and 1")
        point_metrics = _classification_metrics(y, pred, decision_threshold)
        metric_fn = lambda yy, pp: {
            "auroc": float(roc_auc_score(yy, pp)),
            "auprc_average_precision": float(average_precision_score(yy, pp)),
            "brier_score": float(brier_score_loss(yy, pp)),
            "sensitivity_at_prespecified_threshold": float(_classification_metrics(yy, pp, decision_threshold)["sensitivity_at_prespecified_threshold"]),
            "specificity_at_prespecified_threshold": float(_classification_metrics(yy, pp, decision_threshold)["specificity_at_prespecified_threshold"]),
        } if len(np.unique(yy)) == 2 else {}
        calibration = {
            "type": "logistic_calibration_on_logit_prediction",
            "intercept": _calibration_intercept(y, pred),
            "slope": _calibration_slope(y, pred),
            "ideal_intercept": 0.0,
            "ideal_slope": 1.0,
            "curve_bins": _calibration_bins(y, pred),
            "binning": "equal_count_quantile_bins",
        }
        decision = _decision_curve(y, pred, decision_thresholds or []) if decision_thresholds else {"status": "not_requested"}

    ci = _bootstrap_ci(y, pred, groups, metric_fn, bootstrap_replicates, random_seed, minimum_clusters_for_ci)

    interval_metrics = {"status": "not_provided"}
    if prediction_lower is not None and prediction_upper is not None:
        lower = _finite_vector(prediction_lower, "prediction_lower")
        upper = _finite_vector(prediction_upper, "prediction_upper")
        if len(lower) != len(y) or len(upper) != len(y) or np.any(lower > upper):
            raise ValidationInputError("Prediction intervals must align with outcomes and lower <= upper")
        interval_metrics = {
            "status": "descriptive_interval_evaluation",
            "empirical_coverage": float(np.mean((y >= lower) & (y <= upper))),
            "mean_interval_width": float(np.mean(upper - lower)),
            "nominal_coverage": None,
            "note": "Nominal coverage must be declared by the model/protocol; empirical coverage alone does not establish calibrated uncertainty.",
        }

    subgroups: dict = {}
    for name, labels in (subgroup_labels or {}).items():
        values: dict[str, list[int]] = defaultdict(list)
        for index, label in enumerate(labels):
            values[str(label)].append(index)
        groups_report = {}
        for label, indices in sorted(values.items()):
            if len(indices) < min_subgroup_size:
                groups_report[label] = {"n": len(indices), "status": "suppressed_below_prespecified_minimum"}
                continue
            yy = y[indices]
            pp = pred[indices]
            if task_type == "regression":
                group_metrics = {
                    "mae": float(mean_absolute_error(yy, pp)),
                    "rmse": float(np.sqrt(mean_squared_error(yy, pp))),
                    "mean_error_prediction_minus_observed": float(np.mean(pp - yy)),
                }
            else:
                group_metrics = {"prevalence": float(np.mean(yy)), "brier_score": float(brier_score_loss(yy, pp))}
                if len(np.unique(yy)) == 2:
                    group_metrics["auroc"] = float(roc_auc_score(yy, pp))
                else:
                    group_metrics["auroc"] = None
                    group_metrics["auroc_status"] = "single_class_subgroup"
            groups_report[label] = {"n": len(indices), "status": "descriptive_no_inferential_claim", "metrics": group_metrics}
        subgroups[name] = groups_report

    return {
        "task_type": task_type,
        "sample_count": int(len(y)),
        "group_count": int(len(np.unique(groups))),
        "metrics": point_metrics,
        "confidence_intervals": ci,
        "calibration": calibration,
        "decision_curve": decision,
        "prediction_intervals": interval_metrics,
        "subgroups": subgroups,
    }
