from __future__ import annotations

import json
from pathlib import Path

from medusa.mechanistic.engine import canonical_digest, run_mechanistic_model


def main() -> None:
    definition = {
        "time_unit": "time",
        "states": [
            {"name": "A", "unit": "a.u.", "description": "Synthetic compartment A"},
            {"name": "B", "unit": "a.u.", "description": "Synthetic compartment B"},
            {"name": "C", "unit": "a.u.", "description": "Synthetic compartment C"},
        ],
        "parameters": [
            {"name": "k1", "unit": "1/time", "default_value": 0.5, "lower_bound": 0.05, "upper_bound": 1.0},
            {"name": "k2", "unit": "1/time", "default_value": 0.2, "lower_bound": 0.02, "upper_bound": 0.8},
        ],
        "reactions": [
            {"reaction_id": "A_to_B", "rate_parameter": "k1", "reactants": {"A": 1}, "stoichiometry": {"A": -1, "B": 1}},
            {"reaction_id": "B_to_C", "rate_parameter": "k2", "reactants": {"B": 1}, "stoichiometry": {"B": -1, "C": 1}},
        ],
    }
    inputs = {
        "initial_conditions": {"A": 1.0, "B": 0.0, "C": 0.0},
        "parameter_values": {"k1": 0.5, "k2": 0.2},
        "timepoints": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
        "global_sensitivity_trajectories": 20,
        "global_sensitivity_levels": 4,
        "global_sensitivity_seed": 2026,
        "uncertainty_samples": 500,
        "uncertainty_seed": 2026,
    }
    result = run_mechanistic_model(definition, **inputs)
    output = {
        "release": "3.4.0",
        "input_digest": canonical_digest({"definition": definition, "inputs": inputs}),
        "result": result,
        "notice": "Synthetic mathematical fixture only; not a validated biological model or clinical result.",
    }
    destination = Path(__file__).resolve().parents[1] / "results" / "mechanistic_verification_demo_v340.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(output, indent=2, sort_keys=True, allow_nan=False), encoding="utf-8")
    print(f"Demo saved: {destination}")
    print("Convergence:", result["numerical_convergence"]["status"])
    print("Linear invariants:", result["linear_conservation_check"]["linear_invariant_count"])
    print("Morris trajectories:", result["global_sensitivity"]["trajectories"])
    print("Uncertainty samples:", result["parameter_uncertainty"]["sample_count"])
    print("Final state:", result["trajectory"][-1])


if __name__ == "__main__":
    main()
