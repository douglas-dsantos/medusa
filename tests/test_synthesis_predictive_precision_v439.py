from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

from medusa.domain import synthesis_predictive_design_v437 as v437
from medusa.domain import synthesis_predictive_precision_v439 as v439
from medusa.domain.synthesis_predictive_validation_v436 import METHODS


def _small_config(**overrides):
    value = {
        "study_counts": [3],
        "sample_size_designs": ["balanced_100"],
        "true_tau_squared_values": [0.2],
        "random_effect_distributions": ["normal"],
        "outer_replications": 20,
        "replications_per_batch": 10,
        "pcd_predictive_draws": 1000,
        "classical_predictive_draws": 1000,
        "nagashima_bootstrap_draws": 1000,
        "score_target_draws": 64,
        "rank_pit_ensemble_size": 10,
        "confidence_levels": [95],
        "seed": 20261108,
    }
    value.update(overrides)
    return value


def _fake_runner_factory(monkeypatch):
    def fake_runner(config, checkpoint_path, *, max_batches=1):
        cfg = v437.validate_design_campaign_config(config)
        path = Path(checkpoint_path)
        digest = hashlib.sha256(json.dumps(cfg, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        if path.exists():
            cp = json.loads(path.read_text())
            states = cp["scenario_states"]
        else:
            scenarios = v437._scenario_definitions(cfg)
            states = {s["scenario_id"]: v437._new_state(s) for s in scenarios}
            cp = {
                "schema": "medusa.v438.design-variable-predictive-campaign.v1",
                "application_version": "4.38.0",
                "method_version": "1.1.0",
                "configuration": cfg,
                "configuration_sha256": digest,
                "scenario_states": states,
                "status": "in_progress",
                "synthetic_only": True,
                "clinical_use_authorized": False,
                "production_pooling_authorized": False,
            }
        for state in states.values():
            remaining = cfg["outer_replications"] - int(state["completed_replications"])
            add = min(cfg["replications_per_batch"], remaining)
            if add <= 0:
                continue
            for method in METHODS:
                state["conditional_coverages"][method]["95"].extend([0.95] * add)
                state["interval_widths"][method]["95"].extend([2.0] * add)
                state["crps_scores"][method].extend([0.5 + 0.01 * METHODS.index(method)] * add)
                state["crps_target_mcse"][method].extend([0.001] * add)
                state["rank_pit_counts"][method] = [int(x) for x in state["rank_pit_counts"][method]]
            state["completed_replications"] += add
            state["valid_replications"] += add
            state["status"] = "complete" if state["completed_replications"] >= cfg["outer_replications"] else "in_progress"
        cp["scenario_states"] = states
        cp["status"] = "complete" if all(s["completed_replications"] >= cfg["outer_replications"] for s in states.values()) else "in_progress"
        cp["checkpoint_flushes_total"] = int(cp.get("checkpoint_flushes_total", 0)) + len(states)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(cp, sort_keys=True))
        return cp

    monkeypatch.setattr(v437, "run_design_variable_campaign", fake_runner)


def test_precision_config_rejects_invalid_inputs():
    cfg = v437.validate_design_campaign_config(_small_config())
    with pytest.raises(ValueError, match="target_half_width"):
        v439.validate_precision_config({"target_half_width": 0, "minimum_replications": 10}, max_outer_replications=cfg["outer_replications"])
    with pytest.raises(ValueError, match="minimum_replications"):
        v439.validate_precision_config({"minimum_replications": 30}, max_outer_replications=cfg["outer_replications"])
    with pytest.raises(ValueError, match="unsupported precision fields"):
        v439.validate_precision_config({"stop_on_crps": True}, max_outer_replications=cfg["outer_replications"])


def test_empirical_bernstein_bounds_are_bounded_and_tighten_with_more_replicates():
    short = v439._empirical_bernstein_time_uniform_interval(
        [0.8, 0.9, 0.95, 1.0], familywise_alpha=0.05, endpoint_count=10
    )
    long = v439._empirical_bernstein_time_uniform_interval(
        np.tile([0.8, 0.9, 0.95, 1.0], 250), familywise_alpha=0.05, endpoint_count=10
    )
    assert 0.0 <= short["lower"] <= short["mean"] <= short["upper"] <= 1.0
    assert long["half_width"] < short["half_width"]
    assert long["mcse"] < short["mcse"]
    assert "alpha spending" in long["bound"]


def test_empirical_bernstein_rejects_nonbounded_observations():
    with pytest.raises(ValueError, match=r"\[0, 1\]"):
        v439._empirical_bernstein_time_uniform_interval(
            [0.9, 1.1], familywise_alpha=0.05, endpoint_count=1
        )


def test_precision_plan_separates_normal_approximation_from_sequential_bound():
    plan = v439.build_precision_plan(
        _small_config(outer_replications=10_000),
        {"minimum_replications": 100, "target_half_width": 0.05, "familywise_alpha": 0.05},
    )
    assert plan["monitored_endpoint_count"] == len(METHODS)
    assert plan["worst_case_empirical_bernstein_planning_replications_per_endpoint"] > plan["fixed_look_normal_approx_planning_replications_per_endpoint"]
    assert plan["precision_feasible_with_configured_cap"] is True
    assert "must not be used as the sequential stopping guarantee" in plan["planning_note"]


def test_assessment_requires_all_scenario_method_level_endpoints():
    cfg = v437.validate_design_campaign_config(_small_config(outer_replications=10_000))
    scenario = v437._scenario_definitions(cfg)[0]
    state = v437._new_state(scenario)
    state["completed_replications"] = 10_000
    state["valid_replications"] = 10_000
    for method in METHODS:
        state["conditional_coverages"][method]["95"] = [0.95] * 10_000
        state["interval_widths"][method]["95"] = [2.0] * 10_000
        state["crps_scores"][method] = [0.5] * 10_000
        state["crps_target_mcse"][method] = [0.001] * 10_000
    checkpoint = {"configuration": cfg, "scenario_states": {scenario["scenario_id"]: state}}
    result = v439.assess_checkpoint_precision(
        checkpoint,
        {"minimum_replications": 100, "target_half_width": 0.01, "familywise_alpha": 0.05},
    )
    assert result["actual_endpoint_count"] == len(METHODS)
    assert result["precision_reached"] is True
    assert result["endpoints_not_met"] == 0
    assert all(row["coverage_accounting_gate_met"] for row in result["endpoints"])
    assert result["descriptive_metrics_by_scenario"][scenario["scenario_id"]]["crps"]["pcd_full"]["outer_mcse"] == 0.0


def test_run_precision_campaign_resumes_and_records_performance(monkeypatch, tmp_path):
    _fake_runner_factory(monkeypatch)
    config = _small_config(outer_replications=20)
    precision = {"minimum_replications": 10, "target_half_width": 0.05, "familywise_alpha": 0.05}
    checkpoint = tmp_path / "campaign.json"
    report = tmp_path / "precision.json"
    first = v439.run_precision_campaign(
        config, checkpoint_path=checkpoint, report_path=report,
        precision_config=precision, max_batches_this_invocation=1,
    )
    assert first["status"] == "in_progress_budget_exhausted_for_invocation"
    assert first["completed_outer_datasets"] == 10
    assert len(first["performance"]["batch_history"]) == 1
    second = v439.run_precision_campaign(
        config, checkpoint_path=checkpoint, report_path=report,
        precision_config=precision, max_batches_this_invocation=1,
    )
    assert second["status"] == "maximum_replications_reached_without_precision"
    assert second["completed_outer_datasets"] == 20
    assert len(second["performance"]["batch_history"]) == 2
    assert second["checkpoint_sha256"]


def test_precision_shard_reports_use_global_multiplicity_and_merge(monkeypatch, tmp_path):
    _fake_runner_factory(monkeypatch)
    config = _small_config(study_counts=[3, 5], outer_replications=10)
    precision = {"minimum_replications": 10, "target_half_width": 0.25, "familywise_alpha": 0.05}
    outdir = tmp_path / "shards"
    first = v439.run_precision_shard(
        config, shard_index=0, shard_count=2, output_dir=outdir,
        precision_config=precision, max_batches_this_invocation=1,
    )
    second = v439.run_precision_shard(
        config, shard_index=1, shard_count=2, output_dir=outdir,
        precision_config=precision, max_batches_this_invocation=1,
    )
    assert first["familywise_endpoint_count"] == 2 * len(METHODS)
    assert second["familywise_endpoint_count"] == 2 * len(METHODS)
    merged = v439.merge_precision_shards(
        config,
        report_paths=[outdir / "precision_shard_00.report.json", outdir / "precision_shard_01.report.json"],
        output_path=outdir / "merged.json", shard_count=2, precision_config=precision,
    )
    assert merged["endpoint_count"] == 2 * len(METHODS)
    assert merged["shard_count"] == 2
    assert merged["status"] in {"in_progress", "maximum_replications_reached_without_precision"}


def test_any_fit_failure_blocks_precision_promotion_even_when_bound_is_narrow():
    cfg = v437.validate_design_campaign_config(_small_config(outer_replications=10_000))
    scenario = v437._scenario_definitions(cfg)[0]
    state = v437._new_state(scenario)
    state["completed_replications"] = 10_001
    state["valid_replications"] = 10_000
    state["failures"] = 1
    for method in METHODS:
        state["conditional_coverages"][method]["95"] = [0.95] * 10_000
        state["interval_widths"][method]["95"] = [2.0] * 10_000
        state["crps_scores"][method] = [0.5] * 10_000
        state["crps_target_mcse"][method] = [0.001] * 10_000
    checkpoint = {"configuration": cfg, "scenario_states": {scenario["scenario_id"]: state}}
    result = v439.assess_checkpoint_precision(
        checkpoint,
        {"minimum_replications": 100, "target_half_width": 0.01, "familywise_alpha": 0.05},
    )
    assert result["precision_reached"] is False
    assert result["endpoints_not_met"] == len(METHODS)
    assert all(not row["scenario_failure_gate_met"] for row in result["endpoints"])


def test_precision_report_detects_checkpoint_tampering_on_resume(monkeypatch, tmp_path):
    _fake_runner_factory(monkeypatch)
    config = _small_config(outer_replications=20)
    checkpoint = tmp_path / "campaign.json"
    report = tmp_path / "precision.json"
    v439.run_precision_campaign(
        config, checkpoint_path=checkpoint, report_path=report,
        precision_config={"minimum_replications": 10, "target_half_width": 0.05},
        max_batches_this_invocation=1,
    )
    checkpoint.write_text(checkpoint.read_text() + " ")
    with pytest.raises(ValueError, match="checkpoint changed since the last precision report"):
        v439.run_precision_campaign(
            config, checkpoint_path=checkpoint, report_path=report,
            precision_config={"minimum_replications": 10, "target_half_width": 0.05},
            max_batches_this_invocation=1,
        )


def test_precision_report_refuses_changed_target_on_resume(monkeypatch, tmp_path):
    _fake_runner_factory(monkeypatch)
    config = _small_config(outer_replications=20)
    checkpoint = tmp_path / "campaign.json"
    report = tmp_path / "precision.json"
    v439.run_precision_campaign(
        config, checkpoint_path=checkpoint, report_path=report,
        precision_config={"minimum_replications": 10, "target_half_width": 0.05},
        max_batches_this_invocation=1,
    )
    with pytest.raises(ValueError, match="precision settings differ"):
        v439.run_precision_campaign(
            config, checkpoint_path=checkpoint, report_path=report,
            precision_config={"minimum_replications": 10, "target_half_width": 0.04},
            max_batches_this_invocation=1,
        )
