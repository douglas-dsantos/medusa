from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from scipy.stats import norm, skew

from medusa.domain import synthesis_predictive_design_v437 as v437


def test_published_sample_size_grid_and_design_are_valid():
    assert len(v437.SAMPLE_SIZE_DESIGNS) == 8
    assert v437._sample_size_totals("balanced_100", 3).tolist() == [100, 100, 100]
    assert v437._sample_size_totals("mixed_50_100_500", 5).tolist() == [50, 100, 500, 50, 100]
    with pytest.raises(ValueError):
        v437._sample_size_totals("balanced_31", 3)


def test_two_arm_generator_uses_chisquare_arm_variances_and_reproduces_seed():
    a = v437.generate_two_arm_mean_difference_dataset(
        study_count=5, sample_size_design="mixed_50_100_500",
        true_tau_squared=0.2, random_effect_distribution="normal", seed=20261117,
    )
    b = v437.generate_two_arm_mean_difference_dataset(
        study_count=5, sample_size_design="mixed_50_100_500",
        true_tau_squared=0.2, random_effect_distribution="normal", seed=20261117,
    )
    assert a == b
    n_e = np.asarray(a["experimental_sample_sizes"], dtype=float)
    n_c = np.asarray(a["control_sample_sizes"], dtype=float)
    s2_e = np.asarray(a["experimental_sample_variances"], dtype=float)
    s2_c = np.asarray(a["control_sample_variances"], dtype=float)
    observed_var = np.asarray(a["observed_sampling_variances"], dtype=float)
    theoretical_var = np.asarray(a["true_sampling_variances"], dtype=float)
    np.testing.assert_allclose(observed_var, s2_e / n_e + s2_c / n_c)
    np.testing.assert_allclose(theoretical_var, 10.0 / n_e + 10.0 / n_c)
    np.testing.assert_allclose(np.asarray(a["observed_standard_errors"]) ** 2, observed_var)
    assert a["total_sample_sizes"] == [50, 100, 500, 50, 100]


@pytest.mark.parametrize("distribution,target", [
    ("skew_normal_0_5", 0.5),
    ("skew_normal_0_75", 0.75),
    ("skew_normal_0_99", 0.99),
])
def test_three_published_skewnormal_levels_are_standardized(distribution, target):
    rng = np.random.default_rng(9817)
    values = v437._draw_standardized_random_effects(distribution, 40_000, rng)
    assert abs(float(np.mean(values))) < 0.025
    assert float(np.var(values)) == pytest.approx(1.0, abs=0.04)
    assert float(skew(values, bias=False)) == pytest.approx(target, abs=0.05)
    for p in (0.1, 0.5, 0.9):
        q = v437._standardized_random_effect_quantile(p, distribution)
        assert float(v437._standardized_random_effect_cdf(q, distribution)) == pytest.approx(p, abs=2e-6)


def test_config_includes_all_published_random_effect_families_and_is_bounded():
    published_distributions = [
        "normal", "skew_normal_0_5", "skew_normal_0_75", "skew_normal_0_99", "bimodal", "uniform"
    ]
    cfg = v437.validate_design_campaign_config({
        "study_counts": [3], "sample_size_designs": ["balanced_100"],
        "true_tau_squared_values": [0.1],
        "random_effect_distributions": published_distributions,
        "outer_replications": 10,
    })
    assert cfg["scenario_count"] == 6
    assert cfg["published_design_coverage"]["study_count_grid"] == v437.ARTICLE_STUDY_COUNTS
    assert cfg["published_design_coverage"]["random_effect_distributions"] == published_distributions
    with pytest.raises(ValueError, match="draw-units"):
        v437.validate_design_campaign_config({
            "study_counts": [3, 4, 5, 7, 10, 15, 20, 30, 100],
            "sample_size_designs": list(v437.SAMPLE_SIZE_DESIGNS),
            "true_tau_squared_values": [0.1, 0.2, 0.3, 0.5, 1.0, 2.0, 5.0],
            "random_effect_distributions": published_distributions,
            "outer_replications": 10, "replications_per_batch": 250,
        })


def test_campaign_checkpoint_resumes_and_refuses_changed_config(tmp_path, monkeypatch):
    cfg = {
        "study_counts": [3, 5], "sample_size_designs": ["mixed_50_100_500"],
        "true_tau_squared_values": [0.2], "random_effect_distributions": ["normal"],
        "outer_replications": 10, "replications_per_batch": 1,
        "pcd_predictive_draws": 1000, "nagashima_bootstrap_draws": 1000,
        "score_target_draws": 64, "rank_pit_ensemble_size": 20,
    }
    monkeypatch.setattr(v437, "_evaluate_dataset", lambda y, se, scenario, config, seed: (
        {m: {"95": 0.95} for m in v437.METHODS},
        {m: {"95": 1.25} for m in v437.METHODS},
        {m: 0.4 for m in v437.METHODS},
        {m: 0.01 for m in v437.METHODS},
        {m: {"values": np.linspace(0.01, 0.99, 64)} for m in v437.METHODS},
    ))
    checkpoint = tmp_path / "campaign.json"
    first = v437.run_design_variable_campaign(cfg, checkpoint, max_batches=1)
    assert first["status"] == "in_progress"
    assert first["summary"]["total_completed_replications"] == 2
    resumed = v437.run_design_variable_campaign(cfg, checkpoint, max_batches=9)
    assert resumed["status"] == "complete"
    assert resumed["summary"]["total_valid_replications"] == 20
    assert resumed["summary"]["total_failures"] == 0
    payload = json.loads(checkpoint.read_text())
    assert payload["synthetic_only"] is True
    assert payload["clinical_use_authorized"] is False
    changed = dict(cfg, true_mu=0.1)
    with pytest.raises(ValueError, match="configuration differs"):
        v437.run_design_variable_campaign(changed, checkpoint, max_batches=1)


def test_external_reference_comparator_labels_cdmeta_as_related_not_equivalent():
    import importlib.util
    script_path = Path(__file__).resolve().parents[1] / "scripts" / "compare_reference_outputs_v437.py"
    spec = importlib.util.spec_from_file_location("compare_reference_outputs_v437", script_path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    compare = module.compare

    fixture = {
        "schema": "medusa.v437.python-reference-fixture.v1",
        "fixture": {"dataset_class": "synthetic", "seed": 12, "study_count": 3,
                    "sample_size_design": "mixed_50_100_500",
                    "effects": [0.1, 0.2, 0.3], "standard_errors": [0.2, 0.3, 0.4]},
        "methods": {m: {"lower": -1.0, "upper": 1.0} for m in v437.METHODS},
        "software": {"python": "test"},
    }
    methods = ["pimeta_nagashima", "pimeta_hts_dl", "pimeta_partlett_riley_hk",
               "cdmeta_pcd_full", "metafor_reml_hksj_riley"]
    rows = []
    for method in methods:
        rows.append({
            "method": method, "lower": -1.0, "upper": 1.0, "status": "ok",
            "fixture_seed": "12", "study_count": "3",
            "sample_size_design": "mixed_50_100_500", "synthetic_only": "TRUE",
            "effect_vector": "0.10000000000000001;0.20000000000000001;0.29999999999999999",
            "standard_error_vector": "0.20000000000000001;0.29999999999999999;0.40000000000000002",
        })
    result = compare(fixture, rows, 0.0, 0.0)
    assert result["status"] == "pass"
    assert "pcd_full_vs_cdmeta" in result["related_but_not_algorithmically_identical_benchmarks"]
    assert result["related_but_not_algorithmically_identical_benchmarks"]["pcd_full_vs_cdmeta"]["status"] == "descriptive_only_not_an_equivalence_test"


def test_published_bimodal_mixture_matches_zero_mean_unit_variance_parameterization():
    rng = np.random.default_rng(20261118)
    draws = v437._draw_standardized_random_effects("bimodal", 250_000, rng)
    assert abs(float(np.mean(draws))) < 0.015
    assert abs(float(np.var(draws)) - 1.0) < 0.025
    expected_cdf = (
        0.5 * norm.cdf((0.0 + 0.8) / np.sqrt(0.2))
        + 0.5 * norm.cdf((0.0 - 0.8) / np.sqrt(0.52))
    )
    assert float(v437._standardized_random_effect_cdf(0.0, "bimodal")) == pytest.approx(expected_cdf, abs=1e-12)
