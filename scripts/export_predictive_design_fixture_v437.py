#!/usr/bin/env python3
"""Export a deterministic synthetic V4.37 fixture for independent R replication."""
from __future__ import annotations
import argparse
import csv
import json
from pathlib import Path
import platform
import sys

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import numpy as np  # noqa: E402
import scipy  # noqa: E402
from medusa.domain.synthesis_predictive_design_v437 import (  # noqa: E402
    METHODS, METHOD_LABELS, generate_two_arm_mean_difference_dataset,
)
from medusa.domain.synthesis_predictive_validation_v436 import _classical_prediction_intervals  # noqa: E402
from medusa.domain.synthesis_predictive_edgington import run_edgington_predictive_distribution  # noqa: E402
from medusa.domain.synthesis_predictive_bootstrap import run_nagashima_prediction_interval  # noqa: E402

ASSUMPTIONS = {
    "one_effect_per_independent_study": True,
    "within_study_variances_treated_as_known": True,
    "normal_within_study_sampling_error_assumption": True,
    "normal_random_effects_assumption": True,
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", default="examples/v437_reference_fixture.csv")
    parser.add_argument("--json", default="results/v437_python_reference_fixture.json")
    parser.add_argument("--seed", type=int, default=20261117)
    parser.add_argument("--bootstrap-draws", type=int, default=5000)
    parser.add_argument("--pcd-draws", type=int, default=5000)
    args = parser.parse_args()
    dataset = generate_two_arm_mean_difference_dataset(
        study_count=5, sample_size_design="mixed_50_100_500",
        true_tau_squared=0.2, true_mu=0.0,
        random_effect_distribution="normal", population_variance=10.0, seed=args.seed,
    )
    y = np.asarray(dataset["observed_effects"], dtype=float)
    se = np.asarray(dataset["observed_standard_errors"], dtype=float)
    provenance = {"dataset_class": "synthetic", "generator": dataset["generator"],
                  "seed": args.seed, "scenario_id": "v437_external_reference_k5_mixed_tau02_normal"}
    pcd = run_edgington_predictive_distribution(
        y, se, draws=args.pcd_draws, confidence_levels=[95], seed=args.seed + 1,
        batch_size=min(5000, args.pcd_draws), design_assumptions=ASSUMPTIONS,
        synthetic_provenance=provenance, include_predictive_samples=False,
    )
    nag = run_nagashima_prediction_interval(
        y, se, bootstrap_draws=args.bootstrap_draws, confidence_levels=[95],
        seed=args.seed + 2, grid_size=81, design_assumptions=ASSUMPTIONS,
        synthetic_provenance=provenance, include_predictive_samples=False,
    )
    classic = _classical_prediction_intervals(y, se * se, [95], predictive_draws=5000,
                                              rng=np.random.default_rng(args.seed + 3))
    methods = {
        "nagashima_parametric_bootstrap": nag["predictive_distribution"]["intervals"]["95"],
        "pcd_full": pcd["predictive_distributions"]["pcd_full"]["intervals"]["95"],
        "pcd_fixed": pcd["predictive_distributions"]["pcd_fixed"]["intervals"]["95"],
    }
    for name in METHODS:
        if name not in methods:
            methods[name] = classic[f"{name}:95"]
    fixture_path = Path(args.csv).expanduser().resolve()
    fixture_path.parent.mkdir(parents=True, exist_ok=True)
    fields = ["study_id", "yi", "sei", "total_n", "n_e", "n_c", "sample_var_e", "sample_var_c",
              "true_effect", "true_mu", "true_tau_squared", "random_effect_distribution", "sample_size_design", "seed"]
    with fixture_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for i in range(dataset["study_count"]):
            writer.writerow({
                "study_id": f"S{i+1:02d}", "yi": y[i], "sei": se[i],
                "total_n": dataset["total_sample_sizes"][i],
                "n_e": dataset["experimental_sample_sizes"][i],
                "n_c": dataset["control_sample_sizes"][i],
                "sample_var_e": dataset["experimental_sample_variances"][i],
                "sample_var_c": dataset["control_sample_variances"][i],
                "true_effect": dataset["true_effects"][i], "true_mu": dataset["true_mu"],
                "true_tau_squared": dataset["true_tau_squared"],
                "random_effect_distribution": dataset["random_effect_distribution"],
                "sample_size_design": dataset["sample_size_design"], "seed": args.seed,
            })
    output = {
        "schema": "medusa.v437.python-reference-fixture.v1",
        "application_version": "4.37.0",
        "fixture": {"dataset_class": "synthetic", "seed": args.seed,
                    "generator": dataset["generator"], "study_count": dataset["study_count"],
                    "effects": y.tolist(), "standard_errors": se.tolist(),
                    "total_sample_sizes": dataset["total_sample_sizes"],
                    "experimental_sample_sizes": dataset["experimental_sample_sizes"],
                    "control_sample_sizes": dataset["control_sample_sizes"],
                    "experimental_sample_variances": dataset["experimental_sample_variances"],
                    "control_sample_variances": dataset["control_sample_variances"],
                    "true_mu": dataset["true_mu"], "true_tau_squared": dataset["true_tau_squared"],
                    "random_effect_distribution": dataset["random_effect_distribution"],
                    "sample_size_design": dataset["sample_size_design"]},
        "configuration": {"confidence_level": 95, "pcd_draws": args.pcd_draws,
                          "nagashima_bootstrap_draws": args.bootstrap_draws,
                          "seed_pcd": args.seed + 1, "seed_nagashima": args.seed + 2},
        "methods": {k: {"lower": float(v["lower"]), "upper": float(v["upper"]),
                         "method_label": METHOD_LABELS.get(k, k)} for k, v in methods.items()},
        "heterogeneity": {"pcd_tau2_mean": pcd["heterogeneity"]["pcd_full_tau_squared_distribution"]["mean"],
                          "nagashima_tau2_median": nag["tau_squared_distribution"]["quantiles"]["0.5"]},
        "software": {"python": platform.python_version(), "numpy": np.__version__, "scipy": scipy.__version__},
        "synthetic_only": True, "clinical_use_authorized": False, "production_pooling_authorized": False,
    }
    json_path = Path(args.json).expanduser().resolve()
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(output, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"csv": str(fixture_path), "python_json": str(json_path),
                      "study_count": dataset["study_count"], "methods": len(methods), "synthetic_only": True}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
