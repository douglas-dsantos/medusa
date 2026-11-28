from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np
import pytest

from medusa.domain import synthesis_predictive_design_v437 as v437
from medusa.domain import synthesis_predictive_validation_v436 as v436
from medusa.domain import synthesis_predictive_robust_v441 as v441


def _checkpoint(tmp_path: Path, *, outer: int = 20, valid: int = 20, failures: int = 0):
    cfg = v437.validate_design_campaign_config({
        "study_counts": [3],
        "sample_size_designs": ["balanced_50"],
        "true_tau_squared_values": [0.2],
        "random_effect_distributions": ["student_t3"],
        "outer_replications": outer,
        "replications_per_batch": 10,
        "pcd_predictive_draws": 1000,
        "classical_predictive_draws": 1000,
        "nagashima_bootstrap_draws": 1000,
        "score_target_draws": 64,
        "rank_pit_ensemble_size": 10,
        "confidence_levels": [90, 95],
        "seed": 20261108,
    })
    scenario = v437._scenario_definitions(cfg)[0]
    state = v437._new_state(scenario)
    state["completed_replications"] = valid + failures
    state["valid_replications"] = valid
    state["failures"] = failures
    state["status"] = "complete" if valid + failures == outer else "in_progress"
    for mi, method in enumerate(v436.METHODS):
        base = 1.0 + mi * 0.03
        state["crps_scores"][method] = [base + 0.002 * i + (0.001 if i % 2 else -0.001) for i in range(valid)]
        state["crps_target_mcse"][method] = [0.01] * valid
        for level in cfg["confidence_levels"]:
            state["interval_widths"][method][str(level)] = [2.0 + mi * 0.02 + 0.01 * i for i in range(valid)]
            state["conditional_coverages"][method][str(level)] = [0.9 + (i % 3) * 0.05 for i in range(valid)]
    state["sample_size_totals"] = [[100] for _ in range(valid)]
    state["observed_se_means"] = [0.5] * valid
    state["theoretical_se_means"] = [0.49] * valid
    state["se_estimation_ratio_means"] = [1.02] * valid
    return {
        "schema": "medusa.v438.design-variable-predictive-campaign.v1",
        "application_version": "4.41.0",
        "configuration": cfg,
        "scenario_states": {scenario["scenario_id"]: state},
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }


def test_robust_summary_distinguishes_mean_median_and_trimmed_mean():
    x = np.array([0.0] * 19 + [100.0])
    result = v441.summarize_paired_differences(x, bootstrap_reps=200, seed=17)
    assert result["mean_difference"] == 5.0
    assert result["median_difference"] == 0.0
    assert result["trimmed_mean_difference"] == 0.0
    assert result["sign_test"]["two_sided_exact_p_value_for_median_zero"] is None
    assert result["sign_test"]["status"] == "withheld_due_to_zero_differences_or_no_nonzero_pairs"


def test_exact_order_statistic_median_interval_has_at_least_nominal_coverage():
    x = np.arange(1.0, 21.0)
    result = v441.summarize_paired_differences(x, bootstrap_reps=200, seed=1)
    ci = result["median_order_statistic_ci"]
    assert ci["available"] is True
    assert ci["achieved_coverage_lower_bound"] >= 0.95
    assert ci["lower"] == 6.0
    assert ci["upper"] == 15.0


def test_exact_median_interval_refuses_small_n_and_ties():
    small = v441.summarize_paired_differences(np.arange(5.0), bootstrap_reps=200)
    assert small["median_order_statistic_ci"]["available"] is False
    tied = v441.summarize_paired_differences(np.repeat([1.0, 2.0], 10), bootstrap_reps=200)
    assert tied["median_order_statistic_ci"]["status"] == "not_reported_due_to_ties_in_paired_differences"


def test_bootstrap_results_are_reproducible():
    x = np.random.default_rng(123).standard_t(3, size=60)
    a = v441.summarize_paired_differences(x, bootstrap_reps=300, seed=912)
    b = v441.summarize_paired_differences(x, bootstrap_reps=300, seed=912)
    assert a["bootstrap"] == b["bootstrap"]


def test_bootstrap_keeps_distinct_estimands_and_fixed_horizon_scope():
    x = np.random.default_rng(4).standard_t(3, size=50)
    result = v441.summarize_paired_differences(x, bootstrap_reps=200)
    assert "mean_percentile_ci" in result["bootstrap"]
    assert "median_percentile_ci" in result["bootstrap"]
    assert "trimmed_mean_percentile_ci" in result["bootstrap"]
    assert "fixed-horizon" in result["bootstrap"]["limitations"]


def test_checkpoint_comparison_creates_pairwise_robust_summaries(tmp_path):
    checkpoint = _checkpoint(tmp_path)
    result = v441.compare_checkpoint_robustly(
        checkpoint,
        {"metrics": ["crps", "interval_width"], "bootstrap_reps": 200, "seed": 99},
    )
    assert result["application_version"] == "4.41.0"
    assert result["comparison_count"] == (len(v436.METHODS) - 1) * 3
    assert all(row["inferential_gate_met"] for row in result["comparisons"])
    assert all(row["margin_based_superiority_or_noninferiority_claim"] is False for row in result["comparisons"])


def test_checkpoint_comparison_is_descriptive_when_incomplete_or_failed(tmp_path):
    checkpoint = _checkpoint(tmp_path, outer=20, valid=10, failures=1)
    result = v441.compare_checkpoint_robustly(checkpoint, {"metrics": ["crps"], "bootstrap_reps": 200})
    assert all(not row["inferential_gate_met"] for row in result["comparisons"])
    assert all(row["robust_median_status"] == "descriptive_only_due_to_failures_or_incomplete_campaign" for row in result["comparisons"])


def test_seqcomp_export_preserves_pair_alignment_and_campaign_status(tmp_path):
    checkpoint = _checkpoint(tmp_path)
    output = tmp_path / "seqcomp.csv"
    result = v441.export_seqcomp_pair_stream(checkpoint, output)
    assert output.exists()
    assert result["row_count"] == (len(v436.METHODS) - 1) * 3 * 20
    with output.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["replication_index"] == "1"
    assert rows[0]["campaign_complete"] == "1"
    assert "negates losses" in result["orientation_note"]


def test_invalid_paired_inputs_and_bootstrap_settings_are_rejected():
    with pytest.raises(ValueError, match="finite"):
        v441.summarize_paired_differences([1.0, float("nan")], bootstrap_reps=200)
    with pytest.raises(ValueError, match="bootstrap_reps"):
        v441.summarize_paired_differences([1.0, 2.0, 3.0], bootstrap_reps=50)
    with pytest.raises(ValueError, match="trim_proportion"):
        v441.summarize_paired_differences([1.0, 2.0, 3.0], trim_proportion=0.5, bootstrap_reps=200)


def test_seqcomp_reference_script_is_pinned_and_marks_asymptotic_scope():
    script = Path(__file__).parents[1] / "scripts" / "run_seqcomp_reference_v441.R"
    body = script.read_text(encoding="utf-8")
    assert 'packageVersion("seqcomp")' in body
    assert 'package_version != "0.3.0"' in body
    assert "seqcomp::cs_asymptotic" in body
    assert "not finite-sample distribution-free" in body


def test_bootstrap_withholds_unresolvable_familywise_tail_quantiles():
    x = np.random.default_rng(77).normal(size=40)
    result = v441.summarize_paired_differences(x, alpha=1e-5, bootstrap_reps=200, seed=7)
    ci = result["bootstrap"]["mean_percentile_ci"]
    assert ci["lower"] is None
    assert ci["status"] == "insufficient_bootstrap_tail_resolution_for_requested_familywise_alpha"


def test_exact_sign_test_is_available_for_continuous_nonzero_differences():
    x = np.array([-2.0, -1.0, -0.5, 0.2, 0.4, 0.7, 0.9, 1.1, 1.4, 2.0])
    result = v441.summarize_paired_differences(x, bootstrap_reps=200)
    assert result["sign_test"]["status"] == "computed_exact_sign_test"
    assert result["sign_test"]["two_sided_exact_p_value_for_median_zero"] == pytest.approx(0.34375)
