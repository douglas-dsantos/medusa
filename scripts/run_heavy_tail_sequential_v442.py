#!/usr/bin/env python3
"""Run V4.42 Catoni/p-Catoni sequential inference and null-stress simulations."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from medusa.domain.synthesis_predictive_seqheavy_v442 import (
    run_null_false_superiority_stress,
    sequential_compare_checkpoint_heavy_tail,
    write_json,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    stress = sub.add_parser("stress", help="simulate false directional signals under equal-method nulls")
    stress.add_argument("--streams-per-scenario", type=int, default=250)
    stress.add_argument("--max-time", type=int, default=200)
    stress.add_argument("--evaluation-times", nargs="+", type=int, default=[20, 50, 100, 200])
    stress.add_argument("--alpha", type=float, default=0.05)
    stress.add_argument("--seed", type=int, default=20261112)
    stress.add_argument("--output", required=True)

    compare = sub.add_parser("compare", help="run Catoni/p-Catoni paired comparison on a complete checkpoint")
    compare.add_argument("--checkpoint", required=True)
    compare.add_argument("--config", required=True)
    compare.add_argument("--output", required=True)

    args = parser.parse_args()
    if args.command == "stress":
        result = run_null_false_superiority_stress(
            streams_per_scenario=args.streams_per_scenario,
            max_time=args.max_time,
            evaluation_times=args.evaluation_times,
            alpha=args.alpha,
            seed=args.seed,
        )
        output = write_json(args.output, result)
        print(json.dumps({"status": "completed", "output": str(output), "streams": result["total_streams"]}))
        return 0

    checkpoint = json.loads(Path(args.checkpoint).read_text(encoding="utf-8"))
    config = json.loads(Path(args.config).read_text(encoding="utf-8"))
    result = sequential_compare_checkpoint_heavy_tail(checkpoint, config)
    output = write_json(args.output, result)
    print(json.dumps({"status": "completed", "output": str(output), "comparisons": result["comparison_count"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
