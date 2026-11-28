"""V4.38 scenario-sharded, resumable predictive benchmark campaigns.

Shards partition the study-count factor (K) while retaining the complete
cross-product of designs/tau-squared/distributions within each assigned K.
Each shard is independently resumable. Merging validates provenance, config
identity, file hashes, non-overlapping scenario IDs and complete K coverage.
All inputs and outputs remain synthetic-only.
"""
from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
from typing import Any

from medusa.domain import synthesis_predictive_design_v437 as v437

VERSION = "4.38.0"
METHOD_VERSION = "1.0.0"
SHARD_SCHEMA = "medusa.v438.predictive-scenario-shard.v1"
MERGED_SCHEMA = "medusa.v438.merged-predictive-scenario-shards.v1"

CONFIG_FIELDS = (
    "study_counts", "sample_size_designs", "true_tau_squared_values", "random_effect_distributions",
    "true_mu", "population_variance", "outer_replications", "replications_per_batch",
    "pcd_predictive_draws", "classical_predictive_draws", "nagashima_bootstrap_draws",
    "nagashima_grid_size", "confidence_levels", "seed", "score_target_draws",
    "rank_pit_ensemble_size",
)


def _canonical_digest(value: dict[str, Any]) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return sha256(encoded).hexdigest()


def _file_digest(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    encoded = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    with temporary.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(encoded)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def _normalized_input(config: dict[str, Any] | None) -> dict[str, Any]:
    normalized = v437.validate_design_campaign_config(config)
    return {key: normalized[key] for key in CONFIG_FIELDS}


def build_shard_configs(config: dict[str, Any] | None, shard_count: int) -> list[dict[str, Any]]:
    """Split K values round-robin; all other factorial factors remain intact."""
    normalized = _normalized_input(config)
    study_counts = normalized["study_counts"]
    if isinstance(shard_count, bool) or not isinstance(shard_count, int) or not 1 <= shard_count <= len(study_counts):
        raise ValueError("shard_count must be an integer between 1 and the number of study_counts")
    shards: list[dict[str, Any]] = []
    for index in range(shard_count):
        shard = dict(normalized)
        shard["study_counts"] = study_counts[index::shard_count]
        if not shard["study_counts"]:
            raise ValueError("shard partition unexpectedly empty")
        shards.append(shard)
    flattened = [k for shard in shards for k in shard["study_counts"]]
    if len(flattened) != len(set(flattened)) or set(flattened) != set(study_counts):
        raise ArithmeticError("shard plan does not partition the requested study_counts exactly")
    return shards


def write_shard_plan(config: dict[str, Any] | None, output_dir: str | Path, shard_count: int) -> dict[str, Any]:
    """Write per-shard JSON configurations and a manifest for parallel execution."""
    full = _normalized_input(config)
    full_digest = _canonical_digest(full)
    shards = build_shard_configs(full, shard_count)
    directory = Path(output_dir).expanduser().resolve()
    directory.mkdir(parents=True, exist_ok=True)
    entries = []
    for index, shard in enumerate(shards):
        config_path = directory / f"shard_{index:02d}.config.json"
        _atomic_write_json(config_path, shard)
        entries.append({
            "shard_index": index,
            "shard_count": shard_count,
            "study_counts": shard["study_counts"],
            "config_file": config_path.name,
            "checkpoint_file": f"shard_{index:02d}.checkpoint.json",
        })
    manifest = {
        "schema": "medusa.v438.predictive-shard-plan.v1",
        "application_version": VERSION,
        "full_configuration_sha256": full_digest,
        "study_counts": full["study_counts"],
        "shard_count": shard_count,
        "partition_strategy": "round_robin_by_study_count_K; all other scenario factors are crossed within each K shard",
        "shards": entries,
        "parallel_execution": "one process per shard; do not run two processes against the same shard checkpoint",
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }
    _atomic_write_json(directory / "shard_plan.json", manifest)
    return manifest


def run_shard(
    config: dict[str, Any] | None,
    *,
    shard_index: int,
    shard_count: int,
    checkpoint_path: str | Path,
    max_batches: int = 1,
) -> dict[str, Any]:
    """Run/resume one scenario shard and emit a provenance sidecar."""
    full = _normalized_input(config)
    shards = build_shard_configs(full, shard_count)
    if isinstance(shard_index, bool) or not isinstance(shard_index, int) or not 0 <= shard_index < shard_count:
        raise ValueError("shard_index must be in [0, shard_count)")
    shard_cfg = shards[shard_index]
    checkpoint = Path(checkpoint_path).expanduser().resolve()
    result = v437.run_design_variable_campaign(shard_cfg, checkpoint, max_batches=max_batches)
    sidecar = checkpoint.with_suffix(checkpoint.suffix + ".shard.json")
    sidecar_payload = {
        "schema": SHARD_SCHEMA,
        "application_version": VERSION,
        "full_configuration_sha256": _canonical_digest(full),
        "shard_configuration_sha256": _canonical_digest(shard_cfg),
        "shard_index": shard_index,
        "shard_count": shard_count,
        "study_counts": shard_cfg["study_counts"],
        "checkpoint_file": checkpoint.name,
        "checkpoint_sha256": _file_digest(checkpoint),
        "checkpoint_status": result["status"],
        "completed_replications": result["summary"]["total_completed_replications"],
        "valid_replications": result["summary"]["total_valid_replications"],
        "failures": result["summary"]["total_failures"],
        "single_writer_required": True,
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }
    _atomic_write_json(sidecar, sidecar_payload)
    result["shard_manifest"] = sidecar_payload
    return result


def merge_shards(
    config: dict[str, Any] | None,
    *,
    checkpoint_paths: list[str | Path],
    output_path: str | Path,
) -> dict[str, Any]:
    """Validate and merge all scenario shards into one non-resumable report.

    Individual shard checkpoints remain the resumable source of truth. The
    merged artifact is a consolidated report/checkpoint snapshot and must not
    be passed back to the V4.37 single-shard runner.
    """
    full = _normalized_input(config)
    full_digest = _canonical_digest(full)
    if not isinstance(checkpoint_paths, list) or not checkpoint_paths:
        raise ValueError("checkpoint_paths must contain every shard checkpoint")

    first = json.loads(Path(checkpoint_paths[0]).expanduser().resolve().read_text(encoding="utf-8"))
    first_side = Path(str(Path(checkpoint_paths[0]).expanduser().resolve()) + ".shard.json")
    if not first_side.is_file():
        raise ValueError(f"missing shard sidecar: {first_side}")
    first_meta = json.loads(first_side.read_text(encoding="utf-8"))
    shard_count = first_meta.get("shard_count")
    if isinstance(shard_count, bool) or not isinstance(shard_count, int) or not 1 <= shard_count <= len(full["study_counts"]):
        raise ValueError("invalid shard_count in sidecar")
    if len(checkpoint_paths) != shard_count:
        raise ValueError(f"expected {shard_count} shard checkpoints, received {len(checkpoint_paths)}")

    expected_shards = build_shard_configs(full, shard_count)
    seen_indices: set[int] = set()
    merged_states: dict[str, Any] = {}
    merged_summaries: dict[str, Any] = {}
    provenance_rows = []
    per_shard_status = []

    for supplied_path in checkpoint_paths:
        checkpoint_path = Path(supplied_path).expanduser().resolve()
        sidecar_path = Path(str(checkpoint_path) + ".shard.json")
        if not checkpoint_path.is_file() or not sidecar_path.is_file():
            raise ValueError(f"missing checkpoint or sidecar for {checkpoint_path}")
        sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
        checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        if sidecar.get("schema") != SHARD_SCHEMA:
            raise ValueError(f"invalid V4.38 shard sidecar: {sidecar_path.name}")
        if sidecar.get("full_configuration_sha256") != full_digest:
            raise ValueError("shard full configuration differs from merge configuration")
        index = sidecar.get("shard_index")
        if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < shard_count or index in seen_indices:
            raise ValueError("duplicate or invalid shard index")
        seen_indices.add(index)
        if sidecar.get("shard_count") != shard_count:
            raise ValueError("inconsistent shard_count across sidecars")
        if sidecar.get("checkpoint_sha256") != _file_digest(checkpoint_path):
            raise ValueError(f"checkpoint hash mismatch for {checkpoint_path.name}")
        if checkpoint.get("schema") != "medusa.v438.design-variable-predictive-campaign.v1":
            raise ValueError(f"unsupported shard checkpoint schema: {checkpoint_path.name}")
        expected_cfg = expected_shards[index]
        if checkpoint.get("configuration_sha256") != _canonical_digest(v437.validate_design_campaign_config(expected_cfg)):
            raise ValueError(f"checkpoint configuration mismatch for shard {index}")
        if sidecar.get("shard_configuration_sha256") != _canonical_digest(expected_cfg):
            raise ValueError(f"sidecar configuration mismatch for shard {index}")
        expected_ids = {x["scenario_id"] for x in v437._scenario_definitions(v437.validate_design_campaign_config(expected_cfg))}
        actual_ids = set(checkpoint.get("scenario_states", {}))
        if actual_ids != expected_ids:
            raise ValueError(f"scenario IDs do not match shard {index} plan")
        overlap = set(merged_states).intersection(actual_ids)
        if overlap:
            raise ValueError(f"overlapping scenario IDs detected: {sorted(overlap)[:3]}")
        merged_states.update(checkpoint["scenario_states"])
        merged_summaries.update(checkpoint.get("summary", {}).get("scenarios", {}))
        per_shard_status.append(checkpoint.get("status", "unknown"))
        provenance_rows.append({
            "shard_index": index,
            "study_counts": sidecar["study_counts"],
            "checkpoint_file": checkpoint_path.name,
            "checkpoint_sha256": sidecar["checkpoint_sha256"],
            "status": checkpoint.get("status"),
            "completed_replications": checkpoint.get("summary", {}).get("total_completed_replications", 0),
            "failures": checkpoint.get("summary", {}).get("total_failures", 0),
        })

    if seen_indices != set(range(shard_count)):
        raise ValueError("shard indices are incomplete")
    expected_all_ids = {x["scenario_id"] for x in v437._scenario_definitions(v437.validate_design_campaign_config(full))}
    if set(merged_states) != expected_all_ids or set(merged_summaries) != expected_all_ids:
        raise ValueError("merged scenario set is incomplete")

    requested_per_scenario = full["outer_replications"]
    all_complete = all(int(s["completed_replications"]) >= requested_per_scenario for s in merged_states.values())
    total_completed = sum(int(s["completed_replications"]) for s in merged_states.values())
    total_valid = sum(int(s["valid_replications"]) for s in merged_states.values())
    total_failures = sum(int(s["failures"]) for s in merged_states.values())
    status = ("complete_with_failures" if total_failures else "complete") if all_complete else "in_progress"
    merged = {
        "schema": MERGED_SCHEMA,
        "application_version": VERSION,
        "method_version": METHOD_VERSION,
        "configuration": full,
        "configuration_sha256": full_digest,
        "shard_count": shard_count,
        "partition_strategy": "round_robin_by_study_count_K",
        "status": status,
        "scenario_states": merged_states,
        "merged_from": sorted(provenance_rows, key=lambda x: x["shard_index"]),
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
        "summary": {
            "scenario_count": len(merged_states),
            "total_requested_outer_datasets": len(merged_states) * requested_per_scenario,
            "total_completed_replications": total_completed,
            "total_valid_replications": total_valid,
            "total_failures": total_failures,
            "status": status,
            "shard_count": shard_count,
            "shard_statuses": per_shard_status,
            "scenarios": merged_summaries,
            "interpretation": "merged scenario-sharded synthetic predictive benchmark; this artifact is a consolidated report and not a resumable individual shard checkpoint",
        },
    }
    destination = Path(output_path).expanduser().resolve()
    _atomic_write_json(destination, merged)
    return merged
