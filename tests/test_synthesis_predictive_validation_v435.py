import numpy as np
import pytest

from medusa.domain.synthesis_predictive_validation_v435 import (
    METHODS,
    _classical_prediction_intervals,
    _draw_random_effects,
    _empirical_crps,
    _oracle_predictive_width,
    _paired_crps_comparisons,
    _random_effect_cdf,
    _random_effect_quantile,
    run_predictive_validation_campaign,
    validate_predictive_campaign_config,
)


def _small_config(**updates):
    config = {
        "study_counts": [3],
        "true_tau_squared_values": [0.2],
        "random_effect_distributions": ["student_t5"],
        "outer_replications": 10,
        "replications_per_batch": 5,
        "pcd_predictive_draws": 1000,
        "nagashima_bootstrap_draws": 1000,
        "nagashima_grid_size": 25,
        "confidence_levels": [95],
        "score_target_draws": 64,
        "seed": 43501,
    }
    config.update(updates)
    return config


def test_heavy_tail_and_contaminated_generators_are_centered_and_scaled():
    rng = np.random.default_rng(43502)
    for distribution in ("student_t3", "student_t5", "contaminated_normal"):
        values = _draw_random_effects(distribution, 200_000, rng)
        assert abs(float(np.mean(values))) < 0.03
        assert float(np.var(values)) == pytest.approx(1.0, abs=0.12)
        assert float(_random_effect_cdf(0.0, distribution)) == pytest.approx(0.5)
        assert _random_effect_cdf(-1.0, distribution) < _random_effect_cdf(1.0, distribution)


def test_heavy_tail_quantiles_and_oracle_width_are_finite_and_ordered():
    for distribution in ("student_t3", "student_t5", "contaminated_normal"):
        low = _random_effect_quantile(0.025, distribution)
        high = _random_effect_quantile(0.975, distribution)
        assert low < 0 < high
        assert high == pytest.approx(-low, rel=1e-7, abs=1e-7)
        assert _oracle_predictive_width(distribution, 0.5, 95) > 0
        assert _oracle_predictive_width(distribution, 0.0, 95) == 0.0


def test_empirical_ensemble_crps_matches_two_point_empirical_distribution():
    # Empirical F = 0.5 delta_0 + 0.5 delta_1; CRPS at both support points is 0.25.
    score, mcse = _empirical_crps(np.array([0.0, 1.0]), np.array([0.0, 1.0]))
    assert score == pytest.approx(0.25)
    assert mcse == pytest.approx(0.0)


def test_empirical_crps_rejects_invalid_draw_vectors():
    with pytest.raises(ValueError):
        _empirical_crps(np.array([1.0]), np.array([0.0, 1.0]))
    with pytest.raises(ValueError):
        _empirical_crps(np.array([0.0, 1.0]), np.array([np.nan, 1.0]))


def test_classical_predictive_samples_are_reproducible_and_match_t_df():
    y = np.array([-0.3, 0.1, 0.45, 0.2, 0.7])
    v = np.array([0.05, 0.09, 0.12, 0.2, 0.3])
    a = _classical_prediction_intervals(y, v, [95], predictive_draws=1000,
                                        rng=np.random.default_rng(43503))
    b = _classical_prediction_intervals(y, v, [95], predictive_draws=1000,
                                        rng=np.random.default_rng(43503))
    assert np.array_equal(a["hts_predictive_samples"], b["hts_predictive_samples"])
    assert np.array_equal(a["partlett_riley_hk_predictive_samples"],
                          b["partlett_riley_hk_predictive_samples"])
    assert len(a["hts_predictive_samples"]) == 1000
    assert a["hts_dl_t_k_minus_2:95"]["degrees_of_freedom"] == 3


def test_campaign_crps_pairings_and_width_normalization_are_reported(tmp_path):
    config = _small_config()
    validated = validate_predictive_campaign_config(config)
    assert validated["score_target_draws"] == 64
    assert validated["scenario_count"] == 1

    checkpoint = tmp_path / "v435_checkpoint.json"
    first = run_predictive_validation_campaign(config, checkpoint, max_batches=1)
    state = first["summary"]["scenarios"]["k3_tau2_0.2_student_t5"]
    assert state["valid_replications"] + state["failures"] == 5
    assert "proper_predictive_score_crps_by_method" in state
    assert "paired_crps_differences_vs_pcd_full" in state
    assert "interval_width_relative_to_oracle_true_effect_distribution" in state

    second = run_predictive_validation_campaign(config, checkpoint, max_batches=1)
    state = second["summary"]["scenarios"]["k3_tau2_0.2_student_t5"]
    assert state["completed_replications"] == 10
    assert set(state["proper_predictive_score_crps_by_method"]) == set(METHODS)
    assert state["paired_crps_differences_vs_pcd_full"]["pcd_full"]["mean_crps_difference_vs_baseline"] == pytest.approx(0.0)
    assert state["interval_width_relative_to_oracle_true_effect_distribution"]["pcd_full"]["95"]["mean_width_relative_to_oracle"] > 0
    assert second["summary"]["status"] == "complete"
    assert second["application_version"] == "4.35.0"
    # Two scenario-chunk flushes plus two completed sweep flushes.
    assert second["checkpoint_flushes_total"] >= 4


def test_campaign_rejects_unknown_or_unbounded_settings():
    with pytest.raises(ValueError):
        validate_predictive_campaign_config(_small_config(random_effect_distributions=["cauchy"]))
    with pytest.raises(ValueError):
        validate_predictive_campaign_config(_small_config(score_target_draws=32))
    with pytest.raises(ValueError):
        validate_predictive_campaign_config(_small_config(unbounded=True))


def test_checkpoint_flushes_completed_scenario_before_later_scenario_is_interrupted(tmp_path, monkeypatch):
    import json
    import medusa.domain.synthesis_predictive_validation_v435 as validation

    config = _small_config(random_effect_distributions=["normal", "student_t3"],
                           replications_per_batch=2)
    checkpoint = tmp_path / "scenario_flush.json"
    original = validation._evaluate_one_dataset

    def interrupt_second_scenario(y, se, scenario, cfg, replication_seed):
        if scenario["random_effect_distribution"] == "student_t3":
            raise KeyboardInterrupt("simulated abrupt interruption")
        return original(y, se, scenario, cfg, replication_seed)

    monkeypatch.setattr(validation, "_evaluate_one_dataset", interrupt_second_scenario)
    with pytest.raises(KeyboardInterrupt):
        validation.run_predictive_validation_campaign(config, checkpoint, max_batches=1)

    saved = json.loads(checkpoint.read_text(encoding="utf-8"))
    states = saved["scenario_states"]
    assert states["k3_tau2_0.2_normal"]["completed_replications"] == 2
    assert states["k3_tau2_0.2_student_t3"]["completed_replications"] == 0
    assert saved["checkpoint_flushes_total"] == 1
