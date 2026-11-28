from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from medusa.domain import synthesis_predictive_design_v437 as v437
from medusa.domain import synthesis_predictive_precision_v439 as v439
from medusa.domain import synthesis_predictive_governance_v440 as v440
from medusa.domain.synthesis_predictive_validation_v436 import METHODS


def _config(outer=20):
    return v437.validate_design_campaign_config({
        "study_counts": [3],
        "sample_size_designs": ["balanced_50"],
        "true_tau_squared_values": [0.2],
        "random_effect_distributions": ["normal"],
        "outer_replications": outer,
        "replications_per_batch": 10,
        "pcd_predictive_draws": 1000,
        "classical_predictive_draws": 1000,
        "nagashima_bootstrap_draws": 1000,
        "score_target_draws": 64,
        "rank_pit_ensemble_size": 10,
        "confidence_levels": [95],
        "seed": 20261108,
    })


def _make_checkpoint(tmp_path, outer=20, valid=10):
    cfg = _config(outer)
    scenario = v437._scenario_definitions(cfg)[0]
    state = v437._new_state(scenario)
    state["completed_replications"] = valid
    state["valid_replications"] = valid
    state["failures"] = 0
    state["status"] = "in_progress"
    for mi, method in enumerate(METHODS):
        state["crps_scores"][method] = [1.0 + mi * 0.01 + j * 0.001 for j in range(valid)]
        state["crps_target_mcse"][method] = [0.01] * valid
        state["conditional_coverages"][method]["95"] = [0.9 + (j % 3) * 0.05 for j in range(valid)]
        state["interval_widths"][method]["95"] = [2.0 + mi * 0.01 + j * 0.001 for j in range(valid)]
    state["sample_size_totals"] = [[100] for _ in range(valid)]
    state["observed_se_means"] = [0.5] * valid
    state["theoretical_se_means"] = [0.49] * valid
    state["se_estimation_ratio_means"] = [1.02] * valid
    checkpoint = {
        "schema": "medusa.v438.design-variable-predictive-campaign.v1",
        "application_version": "4.39.0",
        "configuration": cfg,
        "configuration_sha256": v440._v437_config_digest(cfg),
        "scenario_states": {scenario["scenario_id"]: state},
        "status": "in_progress",
        "checkpoint_flushes_total": 1,
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }
    cp = tmp_path / "checkpoint.json"
    cp.write_text(json.dumps(checkpoint), encoding="utf-8")
    report = {
        "configuration_sha256": v439._canonical_digest(cfg),
        "checkpoint_sha256": v440._file_digest(cp),
        "precision_configuration": {
            "minimum_replications": 10,
            "target_half_width": 0.05,
            "familywise_alpha": 0.05,
            "max_batches_per_invocation": 1,
            "max_invocations_per_call": 1,
        },
        "familywise_endpoint_count": len(METHODS),
        "campaign_context": None,
    }
    rp = tmp_path / "precision.json"
    rp.write_text(json.dumps(report), encoding="utf-8")
    return cfg, scenario, cp, rp, checkpoint


def test_extension_only_increases_cap_and_preserves_seed_and_observations(tmp_path):
    cfg, scenario, cp, rp, original = _make_checkpoint(tmp_path, outer=20, valid=10)
    original_state = original["scenario_states"][scenario["scenario_id"]]
    ledger = tmp_path / "extension-ledger.json"
    config_out = tmp_path / "extended-config.json"
    result = v440.extend_campaign(
        checkpoint_path=cp, previous_report_path=rp,
        new_outer_replications=40,
        extension_reason="Increase Monte Carlo precision after reviewing initial uncertainty.",
        extension_ledger_path=ledger, extension_config_path=config_out,
    )
    updated = json.loads(cp.read_text())
    updated_state = updated["scenario_states"][scenario["scenario_id"]]
    assert result["status"] == "extension_prepared"
    assert updated["configuration"]["outer_replications"] == 40
    assert updated["configuration"]["seed"] == cfg["seed"]
    assert updated_state["scenario_seed"] == original_state["scenario_seed"]
    assert updated_state["completed_replications"] == 10
    assert updated_state["crps_scores"] == original_state["crps_scores"]
    assert json.loads(config_out.read_text())["outer_replications"] == 40
    assert result["ledger_verification"]["valid"] is True
    assert Path(result["next_report_path"]).name == "precision.extension001.json"
    assert rp.exists()


def test_extension_rejects_nonmonotonic_cap_and_bad_report_hash(tmp_path):
    _, _, cp, rp, _ = _make_checkpoint(tmp_path)
    kwargs = dict(checkpoint_path=cp, previous_report_path=rp,
                  extension_reason="Audited increase after initial review.",
                  extension_ledger_path=tmp_path / "ledger.json",
                  extension_config_path=tmp_path / "config.json")
    with pytest.raises(ValueError, match="strictly exceed"):
        v440.extend_campaign(new_outer_replications=20, **kwargs)
    report = json.loads(rp.read_text())
    report["checkpoint_sha256"] = "0" * 64
    rp.write_text(json.dumps(report))
    with pytest.raises(ValueError, match="does not match"):
        v440.extend_campaign(new_outer_replications=30, **kwargs)


def test_extension_ledger_chain_detects_tampering(tmp_path):
    _, _, cp, rp, _ = _make_checkpoint(tmp_path)
    ledger = tmp_path / "ledger.json"
    v440.extend_campaign(
        checkpoint_path=cp, previous_report_path=rp, new_outer_replications=30,
        extension_reason="First approved extension for precision.",
        extension_ledger_path=ledger, extension_config_path=tmp_path / "config.json",
    )
    payload = json.loads(ledger.read_text())
    assert v440.verify_extension_ledger(payload)["event_count"] == 1
    payload["events"][0]["reason"] = "tampered"
    with pytest.raises(ValueError, match="hash mismatch"):
        v440.verify_extension_ledger(payload)


def test_paired_comparison_supports_superiority_with_predeclared_margin(tmp_path):
    cfg, scenario, cp, rp, checkpoint = _make_checkpoint(tmp_path, outer=30, valid=30)
    state = checkpoint["scenario_states"][scenario["scenario_id"]]
    base = [1.0 + i * 0.001 for i in range(30)]
    state["crps_scores"]["pcd_full"] = base
    state["crps_target_mcse"]["pcd_full"] = [0.005] * 30
    state["interval_widths"]["pcd_full"]["95"] = [2.0 + i * 0.001 for i in range(30)]
    candidate = next(m for m in METHODS if m != "pcd_full")
    state["crps_scores"][candidate] = [x - 0.25 for x in base]
    state["crps_target_mcse"][candidate] = [0.005] * 30
    state["interval_widths"][candidate]["95"] = [x - 0.4 for x in state["interval_widths"]["pcd_full"]["95"]]
    result = v440.compare_paired_continuous_metrics(
        checkpoint,
        {"baseline_method": "pcd_full", "alpha": 0.05,
         "metrics": ["crps", "interval_width"],
         "margins": {"crps": {"superiority": 0.05, "noninferiority": 0.10},
                     "interval_width": {"superiority": 0.05, "noninferiority": 0.10}}},
    )
    row = next(x for x in result["comparisons"] if x["candidate_method"] == candidate and x["metric"] == "crps")
    assert row["confidence_interval"]["upper"] < -0.05
    assert row["classification"] == "superiority_supported_at_adjusted_alpha"
    assert row["sequential_stopping_authorized"] is False
    assert result["comparison_count"] == (len(METHODS) - 1) * 2
    assert "descriptive_by_method" in result["scenario_summaries"][scenario["scenario_id"]]["crps"]


def test_paired_comparison_does_not_make_claim_without_margins(tmp_path):
    _, _, _, _, checkpoint = _make_checkpoint(tmp_path, outer=10, valid=10)
    result = v440.compare_paired_continuous_metrics(checkpoint, {"metrics": ["crps"]})
    assert all("no_margin_predeclared" in x["classification"] for x in result["comparisons"])
    assert all(x["inferential_gate_met"] for x in result["comparisons"])


def test_paired_comparison_blocks_inference_when_scenario_has_failures(tmp_path):
    _, scenario, _, _, checkpoint = _make_checkpoint(tmp_path, outer=20, valid=10)
    state = checkpoint["scenario_states"][scenario["scenario_id"]]
    state["completed_replications"] = 11
    state["failures"] = 1
    result = v440.compare_paired_continuous_metrics(checkpoint, {"metrics": ["crps"]})
    assert all(x["classification"] == "descriptive_only_due_to_outer_fit_failures" for x in result["comparisons"])


def test_resource_ledger_is_hash_chained_and_reports_peak_as_process_lifetime(tmp_path):
    start = v440.resource_snapshot()
    end = v440.resource_snapshot()
    path = tmp_path / "resources.json"
    event = v440.append_resource_event(path, shard_id="shard-00", invocation_label="smoke",
                                      start_snapshot=start, end_snapshot=end, wall_seconds=0.25)
    payload = json.loads(path.read_text())
    assert event["event_sha256"] == payload["events"][0]["event_sha256"]
    assert "process-lifetime" in event["throughput_note"]
    payload["events"][0]["wall_seconds"] = 99
    path.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match="hash chain"):
        v440.append_resource_event(path, shard_id="shard-00", invocation_label="tampered",
                                   start_snapshot=start, end_snapshot=end, wall_seconds=0.1)


def test_continuous_metric_fixed_horizon_summary_uses_t_interval_not_bounded_cs():
    arr = np.array([0.2, 0.3, 0.25, 0.28, 0.22])
    summary = v440._fixed_horizon_t_summary(arr, alpha=0.05)
    assert summary["n"] == 5
    assert summary["confidence_interval"]["level"] == 0.95
    assert "fixed-horizon" in summary["assumptions"]
    assert "sequential" not in summary["status"]


def test_invalid_metrics_and_margin_values_are_rejected(tmp_path):
    _, _, _, _, checkpoint = _make_checkpoint(tmp_path)
    with pytest.raises(ValueError, match="metrics"):
        v440.compare_paired_continuous_metrics(checkpoint, {"metrics": ["coverage"]})
    with pytest.raises(ValueError, match="margin"):
        v440.compare_paired_continuous_metrics(checkpoint, {"margins": {"crps": {"noninferiority": -1}}})


def test_second_extension_uses_embedded_append_only_ledger(tmp_path):
    _, _, cp, rp, _ = _make_checkpoint(tmp_path, outer=20, valid=10)
    ledger = tmp_path / "ledger.json"
    cfg1 = tmp_path / "config1.json"
    first = v440.extend_campaign(
        checkpoint_path=cp, previous_report_path=rp, new_outer_replications=30,
        extension_reason="First extension after the pilot precision review.",
        extension_ledger_path=ledger, extension_config_path=cfg1,
    )
    new_report_path = Path(first["next_report_path"])
    checkpoint = json.loads(cp.read_text())
    report = {
        "configuration_sha256": v439._canonical_digest(checkpoint["configuration"]),
        "checkpoint_sha256": v440._file_digest(cp),
        "precision_configuration": checkpoint["medusa_v440_resume_context"]["precision_configuration"],
        "familywise_endpoint_count": checkpoint["medusa_v440_resume_context"]["familywise_endpoint_count"],
        "campaign_context": checkpoint["medusa_v440_resume_context"]["campaign_context"],
    }
    new_report_path.write_text(json.dumps(report))
    second = v440.extend_campaign(
        checkpoint_path=cp, previous_report_path=new_report_path, new_outer_replications=40,
        extension_reason="Second extension after reviewing remaining MC uncertainty.",
        extension_ledger_path=ledger, extension_config_path=tmp_path / "config2.json",
    )
    ledger_payload = json.loads(ledger.read_text())
    assert second["ledger_verification"]["event_count"] == 2
    assert second["ledger_verification"]["final_outer_replications"] == 40
    assert len(ledger_payload["events"]) == 2


def test_resume_extended_campaign_runs_with_stored_precision_context(monkeypatch, tmp_path):
    _, scenario, cp, rp, _ = _make_checkpoint(tmp_path, outer=20, valid=10)
    ledger = tmp_path / "ledger.json"
    result = v440.extend_campaign(
        checkpoint_path=cp, previous_report_path=rp, new_outer_replications=30,
        extension_reason="Extend the completed pilot to improve precision estimates.",
        extension_ledger_path=ledger, extension_config_path=tmp_path / "config.json",
    )
    def fake_runner(raw_config, checkpoint_path, *, max_batches=1):
        path = Path(checkpoint_path)
        payload = json.loads(path.read_text())
        state = payload["scenario_states"][scenario["scenario_id"]]
        start = int(state["completed_replications"])
        cap = int(payload["configuration"]["outer_replications"])
        add = min(10, cap - start)
        for method in METHODS:
            for j in range(add):
                state["crps_scores"][method].append(1.0)
                state["crps_target_mcse"][method].append(0.01)
                state["conditional_coverages"][method]["95"].append(0.95)
                state["interval_widths"][method]["95"].append(2.0)
        state["completed_replications"] += add
        state["valid_replications"] += add
        state["sample_size_totals"].extend([[100] for _ in range(add)])
        state["observed_se_means"].extend([0.5] * add)
        state["theoretical_se_means"].extend([0.49] * add)
        state["se_estimation_ratio_means"].extend([1.02] * add)
        state["status"] = "complete" if state["completed_replications"] == cap else "in_progress"
        payload["status"] = "complete" if state["completed_replications"] == cap else "in_progress"
        path.write_text(json.dumps(payload))
        return payload
    monkeypatch.setattr(v437, "run_design_variable_campaign", fake_runner)
    resumed = v440.resume_extended_campaign(cp, max_batches_this_invocation=1)
    assert resumed["report"]["completed_outer_datasets"] == 20
    assert resumed["report"]["maximum_outer_datasets"] == 30
    assert Path(resumed["report_path"]).exists()
    cp_after = json.loads(cp.read_text())
    assert cp_after["medusa_v440_resume_context"]["schema"] == "medusa.v440.extension-resume-context.v1"


def test_extension_repairs_verified_stale_sidecar_after_checkpoint_commit(tmp_path):
    _, _, cp, rp, _ = _make_checkpoint(tmp_path, outer=20, valid=10)
    ledger_path = tmp_path / "ledger.json"
    first = v440.extend_campaign(
        checkpoint_path=cp, previous_report_path=rp, new_outer_replications=30,
        extension_reason="First extension used to test interrupted sidecar recovery.",
        extension_ledger_path=ledger_path, extension_config_path=tmp_path / "config1.json",
    )
    checkpoint = json.loads(cp.read_text())
    previous_report_path = Path(first["next_report_path"])
    previous_report = {
        "configuration_sha256": v439._canonical_digest(checkpoint["configuration"]),
        "checkpoint_sha256": v440._file_digest(cp),
        "precision_configuration": checkpoint["medusa_v440_resume_context"]["precision_configuration"],
        "familywise_endpoint_count": checkpoint["medusa_v440_resume_context"]["familywise_endpoint_count"],
        "campaign_context": checkpoint["medusa_v440_resume_context"]["campaign_context"],
    }
    previous_report_path.write_text(json.dumps(previous_report))

    # Simulate a crash after the checkpoint commit but before sidecar refresh.
    embedded = checkpoint["medusa_v440_extension_ledger"]
    stale = dict(embedded)
    stale["events"] = embedded["events"][:-1]
    ledger_path.write_text(json.dumps(stale))

    second = v440.extend_campaign(
        checkpoint_path=cp, previous_report_path=previous_report_path, new_outer_replications=40,
        extension_reason="Second extension after verified sidecar recovery.",
        extension_ledger_path=ledger_path, extension_config_path=tmp_path / "config2.json",
    )
    external = json.loads(ledger_path.read_text())
    embedded_after = json.loads(cp.read_text())["medusa_v440_extension_ledger"]
    assert v440.verify_extension_ledger(external)["event_count"] == 2
    assert external == embedded_after
    assert second["ledger_verification"]["final_outer_replications"] == 40
