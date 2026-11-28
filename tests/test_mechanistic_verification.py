from __future__ import annotations

import pytest

from medusa.mechanistic.engine import run_mechanistic_model
from medusa.mechanistic.units import parse_unit, validate_model_units


CHAIN = {
    "time_unit": "time",
    "states": [
        {"name": "A", "unit": "a.u."},
        {"name": "B", "unit": "a.u."},
        {"name": "C", "unit": "a.u."},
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


def run(**overrides):
    args = {
        "initial_conditions": {"A": 1.0, "B": 0.0, "C": 0.0},
        "parameter_values": {},
        "timepoints": [0, 0.5, 1, 2, 3, 5, 8],
    }
    args.update(overrides)
    return run_mechanistic_model(CHAIN, **args)


def test_unit_parser_and_dimensional_validation_for_first_order_reaction():
    assert parse_unit("1/min").dimensions == (("T", -1),)
    report = validate_model_units(CHAIN)
    assert report["unit_validation"] == "passed"
    assert report["reaction_rate_units_checked"] == 2


def test_second_order_reaction_requires_inverse_quantity_time_unit():
    model = {
        "time_unit": "s",
        "states": [{"name": "A", "unit": "a.u."}, {"name": "B", "unit": "a.u."}],
        "parameters": [{"name": "k", "unit": "1/s", "default_value": 0.5, "lower_bound": 0.1, "upper_bound": 1.0}],
        "reactions": [{"reaction_id": "A2_to_B", "rate_parameter": "k", "reactants": {"A": 2}, "stoichiometry": {"A": -2, "B": 1}}],
    }
    with pytest.raises(ValueError, match="requires a dimensionally consistent rate unit"):
        validate_model_units(model)
    model["parameters"][0]["unit"] = "1/(a.u.*s)"
    assert validate_model_units(model)["unit_validation"] == "passed"


def test_unit_validation_detects_incompatible_state_scales():
    model = {**CHAIN, "states": [
        {"name": "A", "unit": "mol"},
        {"name": "B", "unit": "mmol"},
        {"name": "C", "unit": "mol"},
    ]}
    with pytest.raises(ValueError, match="same scale"):
        validate_model_units(model)


def test_conservation_and_numerical_convergence_are_reported():
    report = run()
    conservation = report["linear_conservation_check"]
    assert conservation["linear_invariant_count"] == 1
    assert conservation["linear_invariants"][0]["max_relative_drift"] < 1e-6
    assert conservation["physical_mass_balance_claim"] is False
    assert report["numerical_convergence"]["status"] == "consistent_under_tested_tolerances"
    assert report["numerical_convergence"]["formal_stability_proof"] is False


def test_nonconserving_sink_network_does_not_invent_conservation_laws():
    model = {
        "time_unit": "time",
        "states": [{"name": "A", "unit": "a.u."}],
        "parameters": [{"name": "k", "unit": "1/time", "default_value": 0.4, "lower_bound": 0.1, "upper_bound": 0.8}],
        "reactions": [{"reaction_id": "A_loss", "rate_parameter": "k", "reactants": {"A": 1}, "stoichiometry": {"A": -1}}],
    }
    result = run_mechanistic_model(
        model, initial_conditions={"A": 1.0}, parameter_values={}, timepoints=[0, 1, 2, 3]
    )
    assert result["linear_conservation_check"]["linear_invariant_count"] == 0
    assert result["linear_conservation_check"]["status"] == "no_linear_invariants_detected"


def test_morris_global_sensitivity_is_reproducible_and_ranked():
    kwargs = {"global_sensitivity_trajectories": 5, "global_sensitivity_levels": 4, "global_sensitivity_seed": 73}
    first = run(**kwargs)
    second = run(**kwargs)
    assert first["global_sensitivity"] == second["global_sensitivity"]
    output = first["global_sensitivity"]["outputs"]["A"]
    assert output["k1"]["mu_star"] > output["k2"]["mu_star"]
    assert sum(x["relative_mu_star_percent"] for x in output.values()) == pytest.approx(100.0)


def test_parameter_uncertainty_ensemble_is_reproducible():
    kwargs = {"uncertainty_samples": 50, "uncertainty_seed": 987}
    first = run(**kwargs)
    second = run(**kwargs)
    a = first["parameter_uncertainty"]["final_state_summaries"]
    b = second["parameter_uncertainty"]["final_state_summaries"]
    assert a == b
    assert a["A"]["q025"] <= a["A"]["median"] <= a["A"]["q975"]
    assert first["parameter_uncertainty"]["sample_count"] == 50
    assert "not a confidence or credible interval" in first["parameter_uncertainty"]["quantile_interval"]


def test_v333_model_definition_without_time_unit_remains_compatible():
    previous_definition = {key: value for key, value in CHAIN.items() if key != "time_unit"}
    report = run_mechanistic_model(
        previous_definition,
        initial_conditions={"A": 1.0, "B": 0.0, "C": 0.0},
        parameter_values={},
        timepoints=[0, 1, 2, 3],
    )
    assert report["solver"]["time_unit"] == "time"
    assert report["unit_verification"]["unit_validation"] == "passed"
