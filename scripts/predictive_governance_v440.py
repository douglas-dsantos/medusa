#!/usr/bin/env python3
"""MEDUSA V4.40 extension, paired comparison and resource-governance CLI."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from medusa.domain.synthesis_predictive_governance_v440 import (  # noqa: E402
    append_resource_event,
    compare_paired_continuous_metrics,
    extend_campaign,
    resource_snapshot,
    resume_extended_campaign,
    verify_extension_ledger,
    merge_extended_shards,
)


def _read(path: str) -> dict:
    payload = json.loads(Path(path).expanduser().resolve().read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"JSON document must contain an object: {path}")
    return payload


def _write(path: str, payload: dict) -> None:
    target = Path(path).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_suffix(target.suffix + ".tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(target)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    extend = sub.add_parser("extend", help="append outer replications without changing the DGP")
    extend.add_argument("--checkpoint", required=True)
    extend.add_argument("--previous-report", required=True)
    extend.add_argument("--new-outer-replications", required=True, type=int)
    extend.add_argument("--reason", required=True)
    extend.add_argument("--ledger", required=True)
    extend.add_argument("--config-out", required=True)

    resume = sub.add_parser("resume", help="resume an audited extension using the stored precision settings")
    resume.add_argument("--checkpoint", required=True)
    resume.add_argument("--max-batches", type=int, default=None)
    resume.add_argument("--resource-ledger", required=True)
    resume.add_argument("--shard-id", required=True)
    resume.add_argument("--invocation-label", default="resume")

    compare = sub.add_parser("compare", help="paired fixed-horizon CRPS/width comparisons")
    compare.add_argument("--checkpoint", required=True)
    compare.add_argument("--config", default=None, help="optional JSON with predeclared margins")
    compare.add_argument("--output", required=True)

    merge = sub.add_parser("merge-extended-shards", help="merge latest reports for extended shard checkpoints")
    merge.add_argument("--config", required=True, help="full extended campaign config JSON")
    merge.add_argument("--checkpoint", action="append", required=True, help="shard checkpoint path; repeat once per shard")
    merge.add_argument("--shards", required=True, type=int)
    merge.add_argument("--output", required=True)

    verify = sub.add_parser("verify-ledger", help="verify the append-only extension ledger")
    verify.add_argument("--ledger", required=True)

    args = parser.parse_args()
    try:
        if args.command == "extend":
            result = extend_campaign(
                checkpoint_path=args.checkpoint,
                previous_report_path=args.previous_report,
                new_outer_replications=args.new_outer_replications,
                extension_reason=args.reason,
                extension_ledger_path=args.ledger,
                extension_config_path=args.config_out,
            )
            print(json.dumps(result, ensure_ascii=False))
        elif args.command == "resume":
            import time
            start_snap = resource_snapshot()
            import time as _time
            started = _time.perf_counter()
            result = resume_extended_campaign(args.checkpoint, max_batches_this_invocation=args.max_batches)
            wall = _time.perf_counter() - started
            end_snap = resource_snapshot()
            report_path = result["report_path"]
            event = append_resource_event(
                args.resource_ledger, shard_id=args.shard_id,
                invocation_label=args.invocation_label,
                start_snapshot=start_snap, end_snapshot=end_snap,
                wall_seconds=wall, report_path=report_path,
            )
            print(json.dumps({"status": result["report"]["status"],
                              "completed_outer_datasets": result["report"]["completed_outer_datasets"],
                              "maximum_outer_datasets": result["report"]["maximum_outer_datasets"],
                              "report_path": result["report"]["report_path"],
                              "resource_event_sha256": event["event_sha256"]}, ensure_ascii=False))
        elif args.command == "compare":
            checkpoint = _read(args.checkpoint)
            config = _read(args.config) if args.config else {}
            result = compare_paired_continuous_metrics(checkpoint, config)
            _write(args.output, result)
            print(json.dumps({"status": "comparison_report_written", "comparison_count": result["comparison_count"],
                              "output": str(Path(args.output).resolve()),
                              "sequential_stopping_authorized": False}, ensure_ascii=False))
        elif args.command == "merge-extended-shards":
            config = _read(args.config)
            result = merge_extended_shards(config, checkpoint_paths=args.checkpoint,
                                           output_path=args.output, shard_count=args.shards)
            print(json.dumps({"status": result["status"], "endpoint_count": result["endpoint_count"],
                              "output": str(Path(args.output).resolve())}, ensure_ascii=False))
        else:
            ledger = _read(args.ledger)
            print(json.dumps(verify_extension_ledger(ledger), ensure_ascii=False))
    except (OSError, json.JSONDecodeError, ValueError, ArithmeticError, KeyError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
