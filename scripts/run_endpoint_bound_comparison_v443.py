from __future__ import annotations

import argparse
import json
from pathlib import Path

from medusa.domain.synthesis_predictive_seqheavy_v443 import (
    sequential_compare_checkpoint_endpoint_bounds_v443,
    write_json,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run endpoint-specific V4.43 Catoni sensitivity comparison")
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("results/v443_endpoint_bound_comparison.json"))
    args = parser.parse_args()
    checkpoint = json.loads(args.checkpoint.read_text(encoding="utf-8"))
    config = json.loads(args.config.read_text(encoding="utf-8"))
    result = sequential_compare_checkpoint_endpoint_bounds_v443(checkpoint, config)
    write_json(args.output, result)
    print(json.dumps({"output": str(args.output), "comparison_count": result["comparison_count"], "bound_assumption_count": result["bound_assumption_count"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
