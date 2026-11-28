#!/usr/bin/env python3
"""Run or resume a bounded, synthetic MEDUSA V4.36 predictive benchmark."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from medusa.domain.synthesis_predictive_validation_v436 import (  # noqa: E402
    run_predictive_validation_campaign,
    validate_predictive_campaign_config,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, help="JSON campaign configuration")
    parser.add_argument("--checkpoint", required=True, help="Atomic JSON checkpoint/output path")
    parser.add_argument("--max-batches", type=int, default=1,
                        help="Maximum full scenario sweeps per invocation (default: 1)")
    args = parser.parse_args()
    config_path = Path(args.config).expanduser().resolve()
    checkpoint_path = Path(args.checkpoint).expanduser().resolve()
    if not config_path.is_file():
        parser.error(f"configuration file not found: {config_path}")
    if not 1 <= args.max_batches <= 10_000:
        parser.error("--max-batches must be between 1 and 10,000")
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
        normalized = validate_predictive_campaign_config(config)
        invocation_work = normalized["estimated_predictive_draw_units_per_batch"] * args.max_batches
        if invocation_work > 10_000_000:
            parser.error("estimated work for this invocation exceeds 10,000,000 draw-units; reduce --max-batches")
        result = run_predictive_validation_campaign(config, checkpoint_path,
                                                     max_batches=args.max_batches)
    except (OSError, json.JSONDecodeError, ValueError, ArithmeticError) as exc:
        parser.error(f"campaign failed validation or execution: {exc}")
    summary = result["summary"]
    print(json.dumps({
        "checkpoint": str(checkpoint_path),
        "application_scope": "synthetic_only",
        "scenario_count": normalized["scenario_count"],
        "total_requested_outer_datasets": normalized["total_requested_outer_datasets"],
        "estimated_predictive_draw_units_per_batch": normalized["estimated_predictive_draw_units_per_batch"],
        "estimated_predictive_draw_units_this_invocation": invocation_work,
        "estimated_predictive_draw_units_total": normalized["estimated_predictive_draw_units_total"],
        "total_completed_replications": summary["total_completed_replications"],
        "total_valid_replications": summary["total_valid_replications"],
        "total_failures": summary["total_failures"],
        "status": summary["status"],
        "batches_run_this_invocation": summary["batches_run_this_invocation"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
