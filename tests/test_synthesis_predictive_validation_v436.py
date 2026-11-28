from __future__ import annotations

import json

import numpy as np
import pytest
from scipy.stats import norm, t

from medusa.domain.synthesis_predictive_validation_v436 import (
    METHODS,
    METHOD_LABELS,
    _classical_prediction_intervals,
    _reml_tau2_and_mu,
    _randomized_rank_pit,
    _randomized_rank_pit_by_case,
    _rank_pit_dataset_diagnostics,
    run_predictive_validation_campaign,
    validate_predictive_campaign_config,
)


def test_method_roster_matches_published_hts_variants_and_comparators():
    assert len(METHODS) == 10
    assert len(set(METHODS)) == 10
    assert set(METHODS) == set(METHOD_LABELS)
    for name in (
        "hts_dl_t_k_minus_2",
        "hts_reml_t_k_minus_2",
        "hts_hksj_reml_t_k_minus_2",
        "hts_dl_t_k_minus_1",
        "hts_hksj_reml_t_k_minus_1",
        "hts_dl_z",
        "wang_lee_ensemble",
    ):
        assert name in METHODS


def test_classical_intervals_are_finite_and_use_declared_reference_df():
    y = np.array([-0.2, 0.15, 0.8, 0.35, -0.1])
    variances = np.array([0.12, 0.2, 0.18, 0.24, 0.3])
    result = _classical_prediction_intervals(
        y, variances, [95], predictive_draws=300, rng=np.random.default_rng(100)
    )
    for method in METHODS[3:9]:
        interval = result[f"{method}:95"]
        assert np.isfinite(interval["lower"])
        assert np.isfinite(interval["upper"])
        assert interval["lower"] <= interval["upper"]
    assert result["hts_dl_t_k_minus_2:95"]["degrees_of_freedom"] == 3.0
    assert result["hts_dl_t_k_minus_1:95"]["degrees_of_freedom"] == 4.0
    assert result["hts_dl_z:95"]["reference_distribution"] == "normal"
    assert result["hts_hksj_reml_t_k_minus_2:95"]["variance_estimator"] == "REML-HKSJ"


def test_wang_lee_ensemble_formula_and_support_size():
    y = np.array([-0.3, 0.1, 0.9, 0.35])
    variances = np.array([0.1, 0.2, 0.15, 0.25])
    result = _classical_prediction_intervals(y, variances, [90])
    # The implementation intentionally records the REML plug-in choice and K-point support.
    assert result["wang_lee_ensemble:90"]["ensemble_size"] == len(y)
    assert result["wang_lee_ensemble:90"]["tau_squared_estimator"] == "REML plug-in"
    assert np.isfinite(result["wang_lee_ensemble:90"]["width"])
    tau2_reml, mu_reml, _ = _reml_tau2_and_mu(y, variances)
    expected_ensemble = mu_reml + np.sqrt(
        max(tau2_reml, 0.0) / (max(tau2_reml, 0.0) + variances)
    ) * (y - mu_reml)
    expected_bounds = np.quantile(expected_ensemble, [0.05, 0.95], method="linear")
    assert result["wang_lee_ensemble:90"]["lower"] == pytest.approx(expected_bounds[0])
    assert result["wang_lee_ensemble:90"]["upper"] == pytest.approx(expected_bounds[1])
    assert result["wang_lee_ensemble:90"]["tau_squared_estimate"] == pytest.approx(tau2_reml)
    draws = _classical_prediction_intervals(
        y, variances, [90], predictive_draws=200, rng=np.random.default_rng(5)
    )
    assert len(draws["wang_lee_ensemble_samples"]) == len(y)


def test_randomized_rank_pit_is_reproducible_and_in_open_unit_interval():
    forecasts = np.array([-1.0, -0.2, 0.0, 0.1, 1.5])
    targets = np.array([-0.2, 0.1, 0.5, -3.0, 3.0])
    first = _randomized_rank_pit(forecasts, targets, np.random.default_rng(123))
    second = _randomized_rank_pit(forecasts, targets, np.random.default_rng(123))
    assert np.array_equal(first, second)
    assert np.all((first > 0.0) & (first < 1.0))


def test_randomized_rank_pit_ties_are_jittered_without_boundary_values():
    forecasts = np.array([0.0, 0.0, 1.0, 1.0])
    targets = np.zeros(100)
    pit = _randomized_rank_pit(forecasts, targets, np.random.default_rng(88))
    assert np.all((pit > 0.0) & (pit < 1.0))
    assert len(np.unique(pit)) > 1


def test_rank_pit_diagnostics_expose_ten_equal_probability_bins():
    values = np.linspace(0.001, 0.999, 1000)
    result = _rank_pit_dataset_diagnostics(values)
    assert sum(result["histogram_counts"]) == 1000
    assert len(result["histogram_counts"]) == 10
    assert result["mean_pit"] == pytest.approx(0.5, abs=0.002)
    assert result["max_absolute_bin_deviation"] < 0.002


def test_randomized_rank_pit_is_approximately_uniform_when_each_case_has_its_own_ensemble():
    rng = np.random.default_rng(20261116)
    observations = rng.normal(size=6000)
    forecast_ensembles = rng.normal(size=(len(observations), 40))
    pit = _randomized_rank_pit_by_case(
        forecast_ensembles, observations, np.random.default_rng(20261117)
    )
    counts, _ = np.histogram(pit, bins=np.linspace(0.0, 1.0, 11))
    # Conservative tolerance for a 6,000-observation uniform multinomial histogram.
    assert np.max(np.abs(counts - 600)) < 100


def test_config_accepts_publication_study_count_grid_and_rejects_out_of_range():
    cfg = validate_predictive_campaign_config({
        "study_counts": [3, 4, 5, 7, 10, 15, 20, 30, 100],
        "true_tau_squared_values": [0.2],
        "random_effect_distributions": ["normal"],
        "outer_replications": 10,
        "replications_per_batch": 1,
    })
    assert cfg["study_counts"][-1] == 100
    with pytest.raises(ValueError, match="between 3 and 100"):
        validate_predictive_campaign_config({"study_counts": [101]})


def test_campaign_checkpoint_resumes_and_reports_all_ten_methods(tmp_path):
    config = {
        "study_counts": [3],
        "true_tau_squared_values": [0.2],
        "random_effect_distributions": ["normal"],
        "outer_replications": 10,
        "replications_per_batch": 5,
        "pcd_predictive_draws": 1000,
        "nagashima_bootstrap_draws": 1000,
        "nagashima_grid_size": 25,
        "confidence_levels": [95],
        "seed": 20261116,
        "score_target_draws": 64,
        "rank_pit_ensemble_size": 32,
    }
    checkpoint = tmp_path / "campaign.json"
    first = run_predictive_validation_campaign(config, checkpoint, max_batches=1)
    assert first["summary"]["total_completed_replications"] == 5
    second = run_predictive_validation_campaign(config, checkpoint, max_batches=1)
    assert second["summary"]["total_completed_replications"] == 10
    assert second["summary"]["total_valid_replications"] == 10
    assert second["summary"]["total_failures"] == 0
    scenario = next(iter(second["summary"]["scenarios"].values()))
    assert set(scenario["proper_predictive_score_crps_by_method"]) == set(METHODS)
    assert set(scenario["randomized_ensemble_rank_pit_calibration_by_method"]) == set(METHODS)
    for method in METHODS:
        pit = scenario["randomized_ensemble_rank_pit_calibration_by_method"][method]
        assert pit["pit_count"] == 10 * 64
        assert len(pit["histogram_counts"]) == 10
        assert pit["interpretation"].startswith("descriptive pooled")
    persisted = json.loads(checkpoint.read_text(encoding="utf-8"))
    assert persisted["status"] == "complete"
    assert persisted["synthetic_only"] is True
    assert persisted["clinical_use_authorized"] is False


def test_checkpoint_cannot_be_reused_with_different_configuration(tmp_path):
    config = {
        "study_counts": [3], "true_tau_squared_values": [0.2],
        "random_effect_distributions": ["normal"], "outer_replications": 10,
        "replications_per_batch": 1, "pcd_predictive_draws": 1000,
        "nagashima_bootstrap_draws": 1000, "nagashima_grid_size": 25,
        "confidence_levels": [95], "seed": 42, "score_target_draws": 64,
        "rank_pit_ensemble_size": 32,
    }
    path = tmp_path / "mismatch.json"
    run_predictive_validation_campaign(config, path, max_batches=1)
    changed = dict(config)
    changed["seed"] = 43
    with pytest.raises(ValueError, match="configuration differs"):
        run_predictive_validation_campaign(changed, path, max_batches=1)
