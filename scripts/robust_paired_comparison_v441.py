#!/usr/bin/env python3
"""Run V4.41 robust paired summaries for a V4.38+ campaign checkpoint."""
from __future__ import annotations
import argparse
import json
from pathlib import Path

from medusa.domain.synthesis_predictive_robust_v441 import compare_checkpoint_robustly


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", required=True)
    parser.add_argument("--config", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    checkpoint = json.loads(Path(args.checkpoint).read_text(encoding="utf-8"))
    config = json.loads(Path(args.config).read_text(encoding="utf-8"))
    result = compare_checkpoint_robustly(checkpoint, config)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"status": "completed", "output": str(output), "comparisons": result["comparison_count"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
