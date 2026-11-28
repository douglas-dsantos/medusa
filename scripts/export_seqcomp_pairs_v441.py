#!/usr/bin/env python3
"""Export paired loss streams for the optional R seqcomp 0.3.0 adapter."""
from __future__ import annotations
import argparse
import json
from pathlib import Path

from medusa.domain.synthesis_predictive_robust_v441 import export_seqcomp_pair_stream


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--baseline", default="pcd_full")
    parser.add_argument("--metrics", nargs="+", choices=["crps", "interval_width"], default=["crps", "interval_width"])
    args = parser.parse_args()
    checkpoint = json.loads(Path(args.checkpoint).read_text(encoding="utf-8"))
    result = export_seqcomp_pair_stream(checkpoint, args.output, baseline_method=args.baseline, metrics=tuple(args.metrics))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
