from __future__ import annotations

import json
from pathlib import Path

from medusa.mechanistic.engine import canonical_digest, run_mechanistic_model


def main() -> None:
    # Three abstract compartments. A, B and C are mathematical state variables,
    # not organs, cell types, biomarkers or asserted biological entities.
    definition = {
        "states": [
            {"name": "A", "unit": "a.u.", "description": "Abstract compartment A"},
            {"name": "B", "unit": "a.u.", "description": "Abstract compartment B"},
            {"name": "C", "unit": "a.u.", "description": "Abstract compartment C"},
        ],
        "parameters": [
            {"name": "k1", "unit": "1/time", "default_value": 0.5, "lower_bound": 0.0, "upper_bound": 2.0},
            {"name": "k2", "unit": "1/time", "default_value": 0.2, "lower_bound": 0.0, "upper_bound": 2.0},
        ],
        "reactions": [
            {"reaction_id": "A_to_B", "rate_parameter": "k1", "reactants": {"A": 1}, "stoichiometry": {"A": -1, "B": 1}},
            {"reaction_id": "B_to_C", "rate_parameter": "k2", "reactants": {"B": 1}, "stoichiometry": {"B": -1, "C": 1}},
        ],
    }
    result = run_mechanistic_model(
        definition,
        initial_conditions={"A": 1.0, "B": 0.0, "C": 0.0},
        parameter_values={"k1": 0.5, "k2": 0.2},
        timepoints=[0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
        relative_perturbation=0.01,
    )
    manifest = {
        "model_definition": definition,
        "initial_conditions": {"A": 1.0, "B": 0.0, "C": 0.0},
        "parameter_values": {"k1": 0.5, "k2": 0.2},
        "timepoints": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
    }
    payload = {
        "input_digest": canonical_digest(manifest),
        "result": result,
        "notice": "Synthetic mathematical fixture only; no biological interpretation is validated.",
    }
    output = Path(__file__).resolve().parents[1] / "results" / "mechanistic_demo_v333.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    print(f"Demo saved: {output}")
    print("Final state:", result["trajectory"][-1])
    print("Sensitivity screen:", result["sensitivity_matrix_screen"]["classification"])
    print("Structural identifiability assessed:", result["sensitivity_matrix_screen"]["structural_identifiability_assessed"])


if __name__ == "__main__":
    main()
