from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from medusa.domain import synthesis_predictive_design_v437 as v437
from medusa.domain import synthesis_predictive_sharding_v438 as v438


def _tiny_config():
    return {
        "study_counts": [3, 5, 10],
        "sample_size_designs": ["balanced_50"],
        "true_tau_squared_values": [0.2],
        "random_effect_distributions": ["normal"],
        "outer_replications": 10,
        "replications_per_batch": 1,
        "pcd_predictive_draws": 1000,
        "classical_predictive_draws": 1200,
        "nagashima_bootstrap_draws": 1000,
        "score_target_draws": 64,
        "rank_pit_ensemble_size": 20,
    }


def _fake_eval(y, se, scenario, config, seed):
    return (
        {m: {str(level): 0.95 for level in config["confidence_levels"]} for m in v437.METHODS},
        {m: {str(level): 1.25 for level in config["confidence_levels"]} for m in v437.METHODS},
        {m: 0.4 for m in v437.METHODS},
        {m: 0.01 for m in v437.METHODS},
        {m: {"values": np.linspace(0.01, 0.99, 64)} for m in v437.METHODS},
    )


def test_method_specific_classical_draw_budget_has_backward_compatible_default():
    cfg = v437.validate_design_campaign_config(_tiny_config())
    assert cfg["classical_predictive_draws"] == 1200
    no_classical = _tiny_config()
    no_classical.pop("classical_predictive_draws")
    fallback = v437.validate_design_campaign_config(no_classical)
    assert fallback["classical_predictive_draws"] == fallback["pcd_predictive_draws"]
    with pytest.raises(ValueError, match="classical_predictive_draws"):
        v437.validate_design_campaign_config(dict(_tiny_config(), classical_predictive_draws=999))


def test_shard_plan_partitions_study_counts_without_overlap(tmp_path):
    config = _tiny_config()
    manifest = v438.write_shard_plan(config, tmp_path, shard_count=2)
    assert manifest["shard_count"] == 2
    assert manifest["shards"][0]["study_counts"] == [3, 10]
    assert manifest["shards"][1]["study_counts"] == [5]
    assert (tmp_path / "shard_plan.json").is_file()
    assert json.loads((tmp_path / "shard_00.config.json").read_text())["classical_predictive_draws"] == 1200


def test_shard_runner_resumes_and_merge_rejects_hash_or_overlap(tmp_path, monkeypatch):
    monkeypatch.setattr(v437, "_evaluate_dataset", _fake_eval)
    config = _tiny_config()
    shard_paths = []
    for index in range(2):
        cp = tmp_path / f"shard_{index:02d}.checkpoint.json"
        first = v438.run_shard(config, shard_index=index, shard_count=2, checkpoint_path=cp, max_batches=1)
        assert first["status"] == "in_progress"
        resumed = v438.run_shard(config, shard_index=index, shard_count=2, checkpoint_path=cp, max_batches=9)
        assert resumed["status"] == "complete"
        expected_valid = 20 if index == 0 else 10
        assert resumed["summary"]["total_valid_replications"] == expected_valid
        shard_paths.append(cp)

    merged = v438.merge_shards(config, checkpoint_paths=shard_paths,
                               output_path=tmp_path / "merged.json")
    assert merged["status"] == "complete"
    assert merged["summary"]["scenario_count"] == 3
    assert merged["summary"]["total_requested_outer_datasets"] == 30
    assert merged["summary"]["total_valid_replications"] == 30
    assert merged["summary"]["total_failures"] == 0
    assert merged["synthetic_only"] is True

    with pytest.raises(ValueError, match="configuration differs"):
        v438.merge_shards(dict(config, true_mu=0.25), checkpoint_paths=shard_paths,
                          output_path=tmp_path / "bad_merge.json")


def test_merge_requires_all_shards_and_detects_modified_checkpoint(tmp_path, monkeypatch):
    monkeypatch.setattr(v437, "_evaluate_dataset", _fake_eval)
    config = _tiny_config()
    cp0 = tmp_path / "shard_00.checkpoint.json"
    cp1 = tmp_path / "shard_01.checkpoint.json"
    v438.run_shard(config, shard_index=0, shard_count=2, checkpoint_path=cp0, max_batches=1)
    v438.run_shard(config, shard_index=1, shard_count=2, checkpoint_path=cp1, max_batches=1)
    with pytest.raises(ValueError, match="expected 2"):
        v438.merge_shards(config, checkpoint_paths=[cp0], output_path=tmp_path / "missing.json")
    cp1.write_text(cp1.read_text() + " ", encoding="utf-8")
    with pytest.raises(ValueError, match="hash mismatch"):
        v438.merge_shards(config, checkpoint_paths=[cp0, cp1], output_path=tmp_path / "tampered.json")


def test_shard_count_cannot_exceed_k_levels():
    with pytest.raises(ValueError, match="shard_count"):
        v438.build_shard_configs(_tiny_config(), shard_count=4)


def test_external_r_comparator_separates_direct_and_related_comparisons():
    import importlib.util
    script = Path(__file__).resolve().parents[1] / "scripts" / "compare_reference_outputs_v438.py"
    spec = importlib.util.spec_from_file_location("compare_reference_outputs_v438", script)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    py = {
        "fixture": {"dataset_class": "synthetic"},
        "synthetic_only": True,
        "methods": {
            "nagashima_parametric_bootstrap": {"lower": -1.0, "upper": 1.0},
            "hts_dl_t_k_minus_2": {"lower": -1.0, "upper": 1.0},
            "hts_hksj_reml_t_k_minus_2": {"lower": -1.0, "upper": 1.0},
        },
        "software": {"python": "test"},
    }
    rows = [
        {"method": m, "lower": -1.0, "upper": 1.0, "status": "ok",
         "R_version": "R test", "pimeta_version": "1.1.3", "cdmeta_version": "1.1-1",
         "metafor_version": "5.2-1"}
        for m in ("pimeta_nagashima", "pimeta_hts_dl", "pimeta_partlett_riley_hk",
                  "cdmeta_pcd_related", "metafor_reml_knha_default", "metafor_reml_knha_riley")
    ]
    result = module.compare(py, rows, 0.0, 0.0)
    assert result["status"] == "pass"
    assert len(result["direct_comparisons"]) == 3
    assert result["related_benchmarks_not_equivalence_tests"]["cdmeta_pcd_related"]["status"] == "descriptive_only_not_equivalence_test"
