#!/usr/bin/env python3
"""Run a bounded synthetic MEDUSA V4.33 predictive-coverage campaign."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

# Permit execution from a source checkout without requiring an editable install.
ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from medusa.domain.synthesis_predictive_edgington import (  # noqa: E402
    run_predictive_coverage_pilot,
    validate_predictive_coverage_config,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, help="JSON configuration file")
    parser.add_argument("--output", required=True, help="Output JSON report path")
    args = parser.parse_args()

    config_path = Path(args.config).expanduser().resolve()
    output_path = Path(args.output).expanduser().resolve()
    if not config_path.is_file():
        parser.error(f"configuration file not found: {config_path}")
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        parser.error(f"could not read configuration JSON: {exc}")
    try:
        normalized = validate_predictive_coverage_config(config)
        report = run_predictive_coverage_pilot(config)
    except (ValueError, ArithmeticError, OSError) as exc:
        parser.error(f"campaign failed validation or execution: {exc}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_path.with_suffix(output_path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    temporary.replace(output_path)
    print(json.dumps({
        "output": str(output_path),
        "application_scope": "synthetic_only",
        "scenario_count": len(report["scenarios"]),
        "valid_outer_replications": sum(x["valid_outer_replications"] for x in report["scenarios"]),
        "outer_failures": sum(x["outer_failures"] for x in report["scenarios"]),
        "estimated_predictive_draw_units": normalized["estimated_predictive_draw_units"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
