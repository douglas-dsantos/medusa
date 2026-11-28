from __future__ import annotations

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medusa.intelligence.longitudinal_simulation import run_longitudinal_sensitivity_simulation  # noqa: E402


def main() -> None:
    results = run_longitudinal_sensitivity_simulation(seed=2026, repetitions=200, subjects_per_repetition=60)
    output_dir = ROOT / "results"
    output_dir.mkdir(exist_ok=True)
    output_path = output_dir / "longitudinal_sensitivity_simulation_v332.json"
    output_path.write_text(json.dumps(results, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
    print(f"Results written to {output_path}")
    for row in results["scenarios"]:
        print(f"{row['scenario']}: median={row['median_of_repetition_medians_per_day']:.6f}; eligible={row['mean_eligible_subjects']:.1f}")


if __name__ == "__main__":
    main()
