#!/usr/bin/env python3
"""Generate MEDUSA Python endpoints for the bundled V4.34 R comparison fixture."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import numpy as np  # noqa: E402
import scipy  # noqa: E402

from medusa.domain.synthesis_predictive_bootstrap import (  # noqa: E402
    run_nagashima_prediction_interval,
)
from medusa.domain.synthesis_predictive_edgington import (  # noqa: E402
    run_edgington_predictive_distribution,
)
from medusa.domain.synthesis_predictive_validation import (  # noqa: E402
    _classical_prediction_intervals,
)

ASSUMPTIONS = {
    "one_effect_per_independent_study": True,
    "within_study_variances_treated_as_known": True,
    "normal_within_study_sampling_error_assumption": True,
    "normal_random_effects_assumption": True,
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", default="examples/v434_reference_fixture.json")
    parser.add_argument("--output", default="results/v434_python_reference_fixture.json")
    parser.add_argument("--pcd-draws", type=int, default=100_000)
    parser.add_argument("--grid-size", type=int, default=81)
    args = parser.parse_args()
    fixture_path = Path(args.fixture).expanduser().resolve()
    output_path = Path(args.output).expanduser().resolve()
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    if fixture.get("dataset_class") != "synthetic":
        raise ValueError("reference fixture must be explicitly marked synthetic")
    y = np.asarray(fixture["effects"], dtype=float)
    se = np.asarray(fixture["standard_errors"], dtype=float)
    seed = int(fixture["seed"])
    provenance = {
        "dataset_class": "synthetic",
        "generator": "medusa.v434.reference_fixture.normal_normal.v1",
        "seed": seed,
        "scenario_id": "five-study-independent-reference-fixture",
    }
    started = time.perf_counter()
    nagashima = run_nagashima_prediction_interval(
        y, se, bootstrap_draws=int(fixture["bootstrap_draws"]),
        confidence_levels=[int(fixture["confidence_level"])], seed=seed,
        grid_size=args.grid_size, design_assumptions=ASSUMPTIONS,
        synthetic_provenance=provenance,
    )
    pcd = run_edgington_predictive_distribution(
        y, se, draws=args.pcd_draws,
        confidence_levels=[int(fixture["confidence_level"])], seed=seed,
        batch_size=min(5000, args.pcd_draws), design_assumptions=ASSUMPTIONS,
        synthetic_provenance=provenance,
    )
    classical = _classical_prediction_intervals(y, se * se, [int(fixture["confidence_level"])])
    payload = {
        "schema": "medusa.v434.python-reference-fixture.v1",
        "application_version": "4.34.0",
        "fixture": fixture,
        "software": {"python": sys.version.split()[0], "numpy": np.__version__, "scipy": scipy.__version__},
        "configuration": {"nagashima_draws": int(fixture["bootstrap_draws"]),
                          "pcd_draws": args.pcd_draws, "nagashima_grid_size": args.grid_size,
                          "seed": seed, "confidence_level": int(fixture["confidence_level"])},
        "nagashima": {
            "interval": nagashima["predictive_distribution"]["intervals"][str(fixture["confidence_level"])],
            "tau_squared_distribution": nagashima["tau_squared_distribution"],
            "diagnostics": nagashima["confidence_distribution_diagnostics"],
        },
        "pcd_full": pcd["predictive_distributions"]["pcd_full"]["intervals"][str(fixture["confidence_level"])],
        "pcd_fixed": pcd["predictive_distributions"]["pcd_fixed"]["intervals"][str(fixture["confidence_level"])],
        "hts_dl": classical[f"hts_dl_t_k_minus_2:{fixture['confidence_level']}"] ,
        "partlett_riley_hk": classical[f"partlett_riley_reml_hk_t_k_minus_2:{fixture['confidence_level']}"] ,
        "execution_seconds": time.perf_counter() - started,
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
        "interpretation": "Python reference endpoints for later comparison with pimeta and edgemeta; Monte Carlo streams differ across implementations, so predeclare tolerances and compare methods, not bitwise draws.",
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output_path), "execution_seconds": payload["execution_seconds"],
                      "study_count": len(y), "nagashima_interval": payload["nagashima"]["interval"],
                      "pcd_full_interval": payload["pcd_full"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
