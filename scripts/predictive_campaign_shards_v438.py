#!/usr/bin/env python3
"""Plan, run, resume, and merge MEDUSA V4.38 scenario-sharded campaigns."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from medusa.domain.synthesis_predictive_sharding_v438 import (  # noqa: E402
    run_shard, write_shard_plan, merge_shards, build_shard_configs,
)
from medusa.domain.synthesis_predictive_design_v437 import (  # noqa: E402
    validate_design_campaign_config,
)


def _read_config(path: str) -> dict:
    target = Path(path).expanduser().resolve()
    return json.loads(target.read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    plan = sub.add_parser("plan", help="write deterministic shard configs")
    plan.add_argument("--config", required=True)
    plan.add_argument("--output-dir", required=True)
    plan.add_argument("--shards", type=int, required=True)

    run = sub.add_parser("run", help="run or resume one shard")
    run.add_argument("--config", required=True)
    run.add_argument("--output-dir", required=True)
    run.add_argument("--shards", type=int, required=True)
    run.add_argument("--shard-index", type=int, required=True)
    run.add_argument("--max-batches", type=int, default=10)

    merge = sub.add_parser("merge", help="validate and merge every shard")
    merge.add_argument("--config", required=True)
    merge.add_argument("--output-dir", required=True)
    merge.add_argument("--shards", type=int, required=True)
    merge.add_argument("--output", default="merged_campaign_v438.json")

    args = parser.parse_args()
    try:
        config = _read_config(args.config)
        outdir = Path(args.output_dir).expanduser().resolve()
        if args.command == "plan":
            result = write_shard_plan(config, outdir, args.shards)
            print(json.dumps({"status": "planned", "shards": result["shards"],
                              "manifest": str(outdir / "shard_plan.json")}, ensure_ascii=False))
        elif args.command == "run":
            if not 1 <= args.max_batches <= 10_000:
                parser.error("--max-batches must be between 1 and 10,000")
            if not 0 <= args.shard_index < args.shards:
                parser.error("--shard-index must be in [0, --shards)")
            shard_cfg = build_shard_configs(config, args.shards)[args.shard_index]
            shard_budget = validate_design_campaign_config(shard_cfg)
            invocation_work = shard_budget["estimated_draw_units_per_batch"] * args.max_batches
            if invocation_work > 10_000_000:
                parser.error("estimated work for this invocation exceeds 10,000,000 draw-units; reduce --max-batches or per-method draw budgets")
            checkpoint = outdir / f"shard_{args.shard_index:02d}.checkpoint.json"
            result = run_shard(config, shard_index=args.shard_index, shard_count=args.shards,
                               checkpoint_path=checkpoint, max_batches=args.max_batches)
            print(json.dumps({"status": result["status"], "shard_index": args.shard_index,
                              "scenario_count": result["summary"]["scenario_count"],
                              "completed": result["summary"]["total_completed_replications"],
                              "valid": result["summary"]["total_valid_replications"],
                              "failures": result["summary"]["total_failures"],
                              "checkpoint": str(checkpoint)}, ensure_ascii=False))
        else:
            paths = [outdir / f"shard_{i:02d}.checkpoint.json" for i in range(args.shards)]
            destination = Path(args.output).expanduser()
            if not destination.is_absolute():
                destination = outdir / destination
            result = merge_shards(config, checkpoint_paths=paths, output_path=destination)
            print(json.dumps({"status": result["status"], **result["summary"],
                              "output": str(destination.resolve())}, ensure_ascii=False))
    except (OSError, json.JSONDecodeError, ValueError, ArithmeticError, KeyError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
