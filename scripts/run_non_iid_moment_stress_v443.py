from __future__ import annotations

import argparse
import json
from pathlib import Path

from medusa.domain.synthesis_predictive_seqheavy_v443 import (
    run_non_iid_moment_bound_stress_v443,
    write_json,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run V4.43 synthetic non-IID predictable-moment stress pilot")
    parser.add_argument("--streams", type=int, default=50)
    parser.add_argument("--max-time", type=int, default=80)
    parser.add_argument("--seed", type=int, default=20261109)
    parser.add_argument("--output", type=Path, default=Path("results/v443_non_iid_moment_stress.json"))
    args = parser.parse_args()
    payload = run_non_iid_moment_bound_stress_v443(
        streams_per_scenario=args.streams,
        max_time=args.max_time,
        evaluation_times=sorted(set([max(1, args.max_time // 4), max(1, args.max_time // 2), args.max_time])),
        seed=args.seed,
    )
    write_json(args.output, payload)
    print(json.dumps({"output": str(args.output), "total_streams": payload["total_streams"], "scenarios": payload["scenarios"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
