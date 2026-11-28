import numpy as np
import pytest

from medusa.validation.engine import ValidationInputError, evaluate_predictions


def test_regression_metrics_and_cluster_bootstrap_are_reproducible():
    y = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
    pred = [1.1, 1.8, 3.2, 3.9, 5.1, 5.8, 7.1, 8.2, 8.9, 10.2]
    groups = [f"G{i}" for i in range(10)]
    a = evaluate_predictions(
        task_type="regression", y_true=y, y_pred=pred, group_ids=groups,
        bootstrap_replicates=100, random_seed=21, minimum_clusters_for_ci=5,
    )
    b = evaluate_predictions(
        task_type="regression", y_true=y, y_pred=pred, group_ids=groups,
        bootstrap_replicates=100, random_seed=21, minimum_clusters_for_ci=5,
    )
    assert a["metrics"]["mae"] == pytest.approx(0.15)
    assert a["metrics"]["rmse"] > 0
    assert a["confidence_intervals"] == b["confidence_intervals"]


def test_binary_metrics_calibration_and_decision_curve():
    y = [0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1]
    p = [0.1, 0.85, 0.2, 0.8, 0.15, 0.7, 0.3, 0.9, 0.05, 0.75, 0.4, 0.65]
    groups = [f"P{i}" for i in range(len(y))]
    report = evaluate_predictions(
        task_type="binary_classification", y_true=y, y_pred=p, group_ids=groups,
        decision_threshold=0.5, decision_thresholds=[0.1, 0.2, 0.3],
        bootstrap_replicates=100, random_seed=7, minimum_clusters_for_ci=5,
    )
    assert report["metrics"]["auroc"] == pytest.approx(1.0)
    assert 0 <= report["metrics"]["brier_score"] <= 1
    assert report["calibration"]["ideal_slope"] == 1.0
    assert len(report["calibration"]["curve_bins"]) == 10
    assert len(report["decision_curve"]["thresholds"]) == 3
    assert "auroc" in report["confidence_intervals"]["metrics"]


def test_prediction_intervals_and_subgroups_are_descriptive():
    y = [1, 2, 3, 4, 5, 6, 7, 8]
    p = [1, 2.5, 2.5, 4, 4.5, 6, 7, 9]
    groups = [f"G{i}" for i in range(8)]
    report = evaluate_predictions(
        task_type="regression", y_true=y, y_pred=p, group_ids=groups,
        prediction_lower=[x - 1 for x in p], prediction_upper=[x + 1 for x in p],
        subgroup_labels={"site": ["A"] * 4 + ["B"] * 4},
        min_subgroup_size=3, bootstrap_replicates=0,
    )
    assert report["prediction_intervals"]["empirical_coverage"] > 0
    assert report["subgroups"]["site"]["A"]["status"] == "descriptive_no_inferential_claim"


def test_single_class_binary_outcome_is_rejected():
    with pytest.raises(ValidationInputError, match="both positive and negative"):
        evaluate_predictions(
            task_type="binary_classification", y_true=[0, 0, 0], y_pred=[0.1, 0.2, 0.3],
            group_ids=["a", "b", "c"], bootstrap_replicates=0,
        )


def test_probability_outside_zero_one_is_rejected():
    with pytest.raises(ValidationInputError, match="probabilities"):
        evaluate_predictions(
            task_type="binary_classification", y_true=[0, 1], y_pred=[-0.1, 1.1],
            group_ids=["a", "b"], bootstrap_replicates=0,
        )


def test_cluster_bootstrap_is_not_reported_below_prespecified_minimum():
    report = evaluate_predictions(
        task_type="regression", y_true=[1, 2, 3], y_pred=[1, 2, 4],
        group_ids=["same", "same", "same"], bootstrap_replicates=100,
        minimum_clusters_for_ci=5,
    )
    assert report["confidence_intervals"]["status"].startswith("not_estimable")


@pytest.mark.parametrize("bad_thresh", [0.0, 1.0, -0.1, 1.2, float("nan"), float("inf")])
def test_binary_decision_thresholds_outside_open_unit_interval_rejected(bad_thresh):
    with pytest.raises(ValidationInputError, match="strictly between 0 and 1"):
        evaluate_predictions(
            task_type="binary_classification", y_true=[0, 1, 0, 1], y_pred=[0.1, 0.9, 0.2, 0.8],
            group_ids=["a", "b", "c", "d"], decision_threshold=bad_thresh, bootstrap_replicates=0,
        )
    with pytest.raises(ValidationInputError, match="strictly between 0 and 1"):
        evaluate_predictions(
            task_type="binary_classification", y_true=[0, 1, 0, 1], y_pred=[0.1, 0.9, 0.2, 0.8],
            group_ids=["a", "b", "c", "d"], decision_threshold=0.5,
            decision_thresholds=[0.2, bad_thresh], bootstrap_replicates=0,
        )
