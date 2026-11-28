#!/usr/bin/env python3
"""Plan, run, resume, and merge MEDUSA V4.39 precision-governed campaigns."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from medusa.domain.synthesis_predictive_precision_v439 import (  # noqa: E402
    build_precision_plan,
    merge_precision_shards,
    run_precision_campaign,
    run_precision_shard,
)
from medusa.domain.synthesis_predictive_design_v437 import validate_design_campaign_config  # noqa: E402
from medusa.domain.synthesis_predictive_precision_v439 import validate_precision_config  # noqa: E402
from medusa.domain.synthesis_predictive_sharding_v438 import write_shard_plan  # noqa: E402


def _read(path: str) -> dict:
    value = json.loads(Path(path).expanduser().resolve().read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON document must contain an object: {path}")
    return value


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    plan = sub.add_parser("plan", help="calculate precision and compute-budget requirements")
    plan.add_argument("--config", required=True)
    plan.add_argument("--precision", required=True)
    plan.add_argument("--output", required=True)

    run = sub.add_parser("run", help="run or resume one precision-governed campaign")
    run.add_argument("--config", required=True)
    run.add_argument("--precision", required=True)
    run.add_argument("--checkpoint", required=True)
    run.add_argument("--report", required=True)
    run.add_argument("--max-batches", type=int, default=None)

    plan_shards = sub.add_parser("plan-shards", help="write deterministic shard plan and precision plan")
    plan_shards.add_argument("--config", required=True)
    plan_shards.add_argument("--precision", required=True)
    plan_shards.add_argument("--output-dir", required=True)
    plan_shards.add_argument("--shards", type=int, required=True)

    run_shard = sub.add_parser("run-shard", help="run or resume one shard with global precision multiplicity")
    run_shard.add_argument("--config", required=True)
    run_shard.add_argument("--precision", required=True)
    run_shard.add_argument("--output-dir", required=True)
    run_shard.add_argument("--shards", type=int, required=True)
    run_shard.add_argument("--shard-index", type=int, required=True)
    run_shard.add_argument("--max-batches", type=int, default=None)

    merge = sub.add_parser("merge-shards", help="validate and combine all shard precision reports")
    merge.add_argument("--config", required=True)
    merge.add_argument("--precision", required=True)
    merge.add_argument("--output-dir", required=True)
    merge.add_argument("--shards", type=int, required=True)
    merge.add_argument("--output", default="merged_precision_v439.json")

    args = parser.parse_args()
    try:
        config = _read(args.config)
        precision = _read(args.precision)
        cfg = validate_design_campaign_config(config)
        pcfg = validate_precision_config(precision, max_outer_replications=cfg["outer_replications"])

        if args.command == "plan":
            output = Path(args.output).expanduser().resolve()
            result = build_precision_plan(config, precision)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(json.dumps({"status": "planned", "plan": str(output), **{
                k: result[k] for k in ("monitored_endpoint_count", "worst_case_empirical_bernstein_planning_replications_per_endpoint", "planned_total_outer_datasets_at_worst_case_eb_bound", "estimated_total_draw_units_at_worst_case_precision", "precision_feasible_with_configured_cap")
            }}, ensure_ascii=False))
        elif args.command == "run":
            batches = args.max_batches if args.max_batches is not None else pcfg["max_batches_per_invocation"] * pcfg["max_invocations_per_call"]
            if batches * cfg["estimated_draw_units_per_batch"] > 10_000_000:
                parser.error("estimated work for this invocation exceeds 10,000,000 draw-units; lower --max-batches or draw budgets")
            result = run_precision_campaign(
                config, checkpoint_path=args.checkpoint, report_path=args.report,
                precision_config=precision, max_batches_this_invocation=args.max_batches,
            )
            print(json.dumps({"status": result["status"], "completed": result["completed_outer_datasets"],
                              "maximum": result["maximum_outer_datasets"],
                              "endpoints_met": result["precision_assessment"]["endpoints_met"],
                              "endpoints_total": result["precision_assessment"]["actual_endpoint_count"],
                              "report": str(Path(args.report).resolve())}, ensure_ascii=False))
        elif args.command == "plan-shards":
            output = Path(args.output_dir).expanduser().resolve()
            manifest = write_shard_plan(config, output, args.shards)
            result = build_precision_plan(config, precision)
            output.mkdir(parents=True, exist_ok=True)
            (output / "precision_plan.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            (output / "precision_config.json").write_text(json.dumps(pcfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(json.dumps({"status": "planned", "shards": manifest["shards"],
                              "precision_plan": str(output / "precision_plan.json")}, ensure_ascii=False))
        elif args.command == "run-shard":
            from medusa.domain.synthesis_predictive_sharding_v438 import build_shard_configs
            if args.shard_index < 0 or args.shard_index >= args.shards:
                parser.error("--shard-index must be in [0, --shards)")
            shard_cfg = validate_design_campaign_config(build_shard_configs(config, args.shards)[args.shard_index])
            batches = args.max_batches if args.max_batches is not None else pcfg["max_batches_per_invocation"] * pcfg["max_invocations_per_call"]
            if batches * shard_cfg["estimated_draw_units_per_batch"] > 10_000_000:
                parser.error("estimated work for this shard invocation exceeds 10,000,000 draw-units; lower --max-batches or draw budgets")
            result = run_precision_shard(
                config, shard_index=args.shard_index, shard_count=args.shards,
                output_dir=args.output_dir, precision_config=precision,
                max_batches_this_invocation=args.max_batches,
            )
            print(json.dumps({"status": result["status"], "shard_index": args.shard_index,
                              "completed": result["completed_outer_datasets"],
                              "maximum": result["maximum_outer_datasets"],
                              "endpoints_met": result["precision_assessment"]["endpoints_met"],
                              "endpoints_total": result["precision_assessment"]["actual_endpoint_count"]}, ensure_ascii=False))
        else:
            outdir = Path(args.output_dir).expanduser().resolve()
            reports = [outdir / f"precision_shard_{i:02d}.report.json" for i in range(args.shards)]
            destination = Path(args.output).expanduser()
            if not destination.is_absolute():
                destination = outdir / destination
            result = merge_precision_shards(
                config, report_paths=reports, output_path=destination,
                shard_count=args.shards, precision_config=precision,
            )
            print(json.dumps({"status": result["status"], "endpoints_met": result["endpoints_met"],
                              "endpoint_count": result["endpoint_count"], "output": str(destination.resolve())}, ensure_ascii=False))
    except (OSError, json.JSONDecodeError, ValueError, ArithmeticError, KeyError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
