from __future__ import annotations

import hashlib
import json
import math
from typing import Any

import numpy as np
from scipy.integrate import solve_ivp
from scipy.linalg import null_space

from medusa.mechanistic.units import validate_model_units

ENGINE_VERSION = "0.2.0"


def canonical_digest(payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return hashlib.sha256(encoded).hexdigest()


def validate_model_definition(definition: dict[str, Any]) -> None:
    states = [item["name"] for item in definition["states"]]
    parameters = [item["name"] for item in definition["parameters"]]
    if not states or not parameters or not definition["reactions"]:
        raise ValueError("model requires states, parameters and reactions")
    if len(states) != len(set(states)) or len(parameters) != len(set(parameters)):
        raise ValueError("state and parameter names must be unique")
    state_set, parameter_set = set(states), set(parameters)
    for reaction in definition["reactions"]:
        if reaction["rate_parameter"] not in parameter_set:
            raise ValueError("reaction references an unknown rate parameter")
        if not (set(reaction["reactants"]) | set(reaction["stoichiometry"])).issubset(state_set):
            raise ValueError("reaction references an unknown state variable")
    validate_model_units(definition)


def _simulate(
    definition: dict[str, Any], initial: dict[str, float], parameters: dict[str, float],
    timepoints: list[float], rtol: float, atol: float, method: str = "RK45",
) -> np.ndarray:
    states = [item["name"] for item in definition["states"]]
    state_index = {name: idx for idx, name in enumerate(states)}
    initial_vector = np.asarray([initial[name] for name in states], dtype=float)

    def rhs(_time: float, y: np.ndarray) -> np.ndarray:
        derivative = np.zeros(len(states), dtype=float)
        nonnegative = np.maximum(y, 0.0)
        for reaction in definition["reactions"]:
            rate = parameters[reaction["rate_parameter"]]
            for reactant, order in reaction["reactants"].items():
                rate *= nonnegative[state_index[reactant]] ** int(order)
            for state, coefficient in reaction["stoichiometry"].items():
                derivative[state_index[state]] += float(coefficient) * rate
        return derivative

    result = solve_ivp(
        rhs, (float(timepoints[0]), float(timepoints[-1])), initial_vector,
        t_eval=np.asarray(timepoints, dtype=float), method=method, rtol=rtol, atol=atol,
    )
    if not result.success or result.y.shape[1] != len(timepoints):
        raise ValueError(f"ODE integration failed ({method}): {result.message}")
    values = result.y.T
    if not np.isfinite(values).all():
        raise ValueError("ODE integration produced non-finite values")
    if float(values.min()) < -1e-7:
        raise ValueError("ODE integration left the non-negative state space; inspect model/stiffness")
    values[np.logical_and(values < 0, values >= -1e-7)] = 0.0
    return values


def _relative_trajectory_error(left: np.ndarray, right: np.ndarray) -> tuple[float, float]:
    absolute = float(np.max(np.abs(left - right)))
    scale = max(float(np.max(np.abs(left))), float(np.max(np.abs(right))), 1e-12)
    return absolute, absolute / scale


def _convergence_report(
    definition: dict[str, Any], initial: dict[str, float], parameters: dict[str, float],
    timepoints: list[float], base: np.ndarray, rtol: float, atol: float,
) -> dict[str, Any]:
    rtol_1, atol_1 = max(rtol * 0.1, 1e-12), max(atol * 0.1, 1e-14)
    rtol_2, atol_2 = max(rtol * 0.01, 1e-12), max(atol * 0.01, 1e-14)
    medium = _simulate(definition, initial, parameters, timepoints, rtol_1, atol_1, "RK45")
    tight = _simulate(definition, initial, parameters, timepoints, rtol_2, atol_2, "RK45")
    dop853 = _simulate(definition, initial, parameters, timepoints, rtol_2, atol_2, "DOP853")
    coarse_abs, coarse_rel = _relative_trajectory_error(base, medium)
    fine_abs, fine_rel = _relative_trajectory_error(medium, tight)
    method_abs, method_rel = _relative_trajectory_error(tight, dop853)
    threshold = max(1e-6, min(1e-3, rtol * 10.0))
    consistent = fine_rel <= max(coarse_rel * 1.5, 1e-12) and fine_rel <= threshold and method_rel <= threshold
    return {
        "method": "tolerance_sweep_and_RK45_DOP853_cross_check",
        "tolerance_levels": [
            {"method": "RK45", "rtol": rtol, "atol": atol},
            {"method": "RK45", "rtol": rtol_1, "atol": atol_1},
            {"method": "RK45", "rtol": rtol_2, "atol": atol_2},
            {"method": "DOP853", "rtol": rtol_2, "atol": atol_2},
        ],
        "baseline_to_medium_max_abs_error": coarse_abs,
        "baseline_to_medium_max_scaled_error": coarse_rel,
        "medium_to_tight_max_abs_error": fine_abs,
        "medium_to_tight_max_scaled_error": fine_rel,
        "RK45_to_DOP853_max_abs_error": method_abs,
        "RK45_to_DOP853_max_scaled_error": method_rel,
        "acceptance_threshold_scaled_error": threshold,
        "status": "consistent_under_tested_tolerances" if consistent else "consistency_not_confirmed",
        "formal_stability_proof": False,
    }


def _conservation_report(definition: dict[str, Any], trajectory: np.ndarray) -> dict[str, Any]:
    state_names = [item["name"] for item in definition["states"]]
    state_index = {name: idx for idx, name in enumerate(state_names)}
    reaction_count = len(definition["reactions"])
    stoich = np.zeros((len(state_names), reaction_count), dtype=float)
    for column, reaction in enumerate(definition["reactions"]):
        for state, coefficient in reaction["stoichiometry"].items():
            stoich[state_index[state], column] = float(coefficient)

    basis = null_space(stoich.T, rcond=1e-10)
    invariants: list[dict[str, Any]] = []
    for column in range(basis.shape[1]):
        weights = basis[:, column].copy()
        maximum = float(np.max(np.abs(weights)))
        if maximum > 0:
            weights /= maximum
        nonzero = np.flatnonzero(np.abs(weights) > 1e-12)
        if nonzero.size and weights[nonzero[0]] < 0:
            weights *= -1
        values = trajectory @ weights
        initial_value = float(values[0])
        drift_abs = float(np.max(np.abs(values - initial_value)))
        scale = max(float(np.max(np.abs(values))), abs(initial_value), 1e-12)
        invariants.append({
            "invariant_id": f"linear_invariant_{column + 1}",
            "state_coefficients": {name: float(weights[idx]) for idx, name in enumerate(state_names)},
            "initial_value": initial_value,
            "final_value": float(values[-1]),
            "max_absolute_drift": drift_abs,
            "max_relative_drift": drift_abs / scale,
        })
    return {
        "method": "left_null_space_of_stoichiometric_matrix",
        "stoichiometric_matrix": stoich.tolist(),
        "stoichiometric_rank": int(np.linalg.matrix_rank(stoich)),
        "linear_invariant_count": len(invariants),
        "linear_invariants": invariants,
        "status": "invariants_detected" if invariants else "no_linear_invariants_detected",
        "physical_mass_balance_claim": False,
        "note": "These are algebraic linear invariants of the declared stoichiometry, not proof of elemental or physical mass balance.",
    }


def _morris_global_sensitivity(
    definition: dict[str, Any], initial: dict[str, float], time_end: float,
    rtol: float, atol: float, trajectories: int, levels: int, seed: int,
) -> dict[str, Any]:
    specs = definition["parameters"]
    names = [item["name"] for item in specs]
    lower = np.asarray([float(item["lower_bound"]) for item in specs])
    upper = np.asarray([float(item["upper_bound"]) for item in specs])
    ranges = upper - lower
    if np.any(ranges <= 0):
        raise ValueError("global sensitivity requires non-zero parameter ranges")
    parameter_count = len(specs)
    delta = levels / (2.0 * (levels - 1.0))
    rng = np.random.default_rng(seed)
    effects: dict[str, dict[str, list[float]]] = {
        state["name"]: {name: [] for name in names} for state in definition["states"]
    }
    endpoint_times = [0.0, float(time_end)]
    for _ in range(trajectories):
        directions = rng.choice(np.asarray([-1.0, 1.0]), size=parameter_count)
        grid_choices = rng.integers(0, levels // 2, size=parameter_count) / (levels - 1.0)
        normalized = np.where(directions > 0, grid_choices, 1.0 - grid_choices)
        current = lower + normalized * ranges
        order = rng.permutation(parameter_count)
        current_dict = {name: float(current[i]) for i, name in enumerate(names)}
        before = _simulate(definition, initial, current_dict, endpoint_times, rtol, atol, "RK45")[-1]
        state_names = [item["name"] for item in definition["states"]]
        for index in order:
            old_value = normalized[index]
            new_value = old_value + directions[index] * delta
            normalized[index] = new_value
            current[index] = lower[index] + new_value * ranges[index]
            current_dict[names[index]] = float(current[index])
            after = _simulate(definition, initial, current_dict, endpoint_times, rtol, atol, "RK45")[-1]
            signed_delta = float(new_value - old_value)
            for state_idx, state_name in enumerate(state_names):
                effects[state_name][names[index]].append(float((after[state_idx] - before[state_idx]) / signed_delta))
            before = after

    summary: dict[str, Any] = {}
    for state_name, by_parameter in effects.items():
        raw = {
            name: {
                "mu": float(np.mean(values)),
                "mu_star": float(np.mean(np.abs(values))),
                "sigma": float(np.std(values, ddof=1)) if len(values) > 1 else 0.0,
                "n_effects": len(values),
            }
            for name, values in by_parameter.items()
        }
        total_mu_star = sum(item["mu_star"] for item in raw.values())
        for item in raw.values():
            item["relative_mu_star_percent"] = (
                100.0 * item["mu_star"] / total_mu_star if total_mu_star > 0 else 0.0
            )
        summary[state_name] = raw
    return {
        "method": "Morris_elementary_effects",
        "trajectories": trajectories,
        "levels": levels,
        "delta": delta,
        "seed": seed,
        "parameter_ranges": {name: [float(lower[i]), float(upper[i])] for i, name in enumerate(names)},
        "outputs": summary,
        "interpretation": "Global screening over declared parameter ranges; mu_star ranks influence, sigma reflects effect variability/interactions/nonlinearity.",
        "causal_effect_estimated": False,
    }


def _parameter_uncertainty(
    definition: dict[str, Any], initial: dict[str, float], timepoints: list[float],
    rtol: float, atol: float, samples: int, seed: int,
) -> dict[str, Any]:
    specs = definition["parameters"]
    names = [item["name"] for item in specs]
    lower = np.asarray([float(item["lower_bound"]) for item in specs])
    upper = np.asarray([float(item["upper_bound"]) for item in specs])
    if np.any(upper <= lower):
        raise ValueError("parameter uncertainty requires non-zero declared parameter ranges")
    rng = np.random.default_rng(seed)
    draws = rng.uniform(lower, upper, size=(samples, len(specs)))
    final_states: dict[str, list[float]] = {item["name"]: [] for item in definition["states"]}
    endpoint_times = [0.0, float(timepoints[-1])]
    for draw in draws:
        parameter_map = {name: float(draw[i]) for i, name in enumerate(names)}
        final = _simulate(definition, initial, parameter_map, endpoint_times, rtol, atol, "RK45")[-1]
        for state_idx, state in enumerate(definition["states"]):
            final_states[state["name"]].append(float(final[state_idx]))
    summaries = {}
    for name, values in final_states.items():
        array = np.asarray(values, dtype=float)
        summaries[name] = {
            "mean": float(np.mean(array)),
            "standard_deviation": float(np.std(array, ddof=1)),
            "median": float(np.median(array)),
            "q025": float(np.quantile(array, 0.025)),
            "q975": float(np.quantile(array, 0.975)),
            "minimum_observed": float(np.min(array)),
            "maximum_observed": float(np.max(array)),
        }
    return {
        "method": "independent_uniform_monte_carlo_parameter_ensemble",
        "sample_count": samples,
        "seed": seed,
        "parameter_ranges": {name: [float(lower[i]), float(upper[i])] for i, name in enumerate(names)},
        "final_state_summaries": summaries,
        "quantile_interval": "2.5th to 97.5th percentile of simulated ensemble; not a confidence or credible interval",
        "assumptions": [
            "Each parameter is sampled independently.",
            "Uniform distributions over declared lower/upper bounds are assumed for this computational exercise.",
            "Declared bounds are not automatically empirical distributions, confidence intervals or posterior distributions.",
        ],
        "uncertainty_source": "parameter_range_only; measurement/process/model-form uncertainty not included",
    }


def run_mechanistic_model(
    definition: dict[str, Any], *, initial_conditions: dict[str, float],
    parameter_values: dict[str, float], timepoints: list[float],
    relative_perturbation: float = 0.01, rtol: float = 1e-7, atol: float = 1e-9,
    global_sensitivity_trajectories: int = 0, global_sensitivity_levels: int = 4,
    global_sensitivity_seed: int = 2026, uncertainty_samples: int = 0,
    uncertainty_seed: int = 2026,
) -> dict[str, Any]:
    """Run restricted mass-action ODE plus numerical verification and optional ensembles.

    This is a research-software scaffold. It does not establish biological validity,
    causal effects, or formal structural/practical identifiability.
    """
    validate_model_definition(definition)
    state_specs = definition["states"]
    parameter_specs = definition["parameters"]
    state_names = [item["name"] for item in state_specs]
    parameter_names = [item["name"] for item in parameter_specs]
    if set(initial_conditions) != set(state_names):
        raise ValueError("initial_conditions must contain exactly the model state variables")
    if set(parameter_values) - set(parameter_names):
        raise ValueError("parameter_values contains unknown parameters")
    if len(timepoints) < 3 or len(timepoints) > 200 or timepoints[0] != 0:
        raise ValueError("timepoints must contain 3-200 values and begin at zero")
    if any(not math.isfinite(x) for x in timepoints) or any(b <= a for a, b in zip(timepoints, timepoints[1:])):
        raise ValueError("timepoints must be finite and strictly increasing")
    if not (0 < relative_perturbation <= 0.2 and 0 < rtol <= 1e-2 and 0 < atol <= 1e-3):
        raise ValueError("relative perturbation or solver tolerance outside supported range")
    if global_sensitivity_trajectories != 0 and not 5 <= global_sensitivity_trajectories <= 100:
        raise ValueError("global_sensitivity_trajectories must be 0 (disabled) or between 5 and 100")
    if global_sensitivity_levels < 4 or global_sensitivity_levels > 8 or global_sensitivity_levels % 2:
        raise ValueError("global_sensitivity_levels must be an even integer between 4 and 8")
    if uncertainty_samples != 0 and not 50 <= uncertainty_samples <= 2000:
        raise ValueError("uncertainty_samples must be 0 (disabled) or between 50 and 2000")
    if not 0 <= global_sensitivity_seed <= 2**32 - 1 or not 0 <= uncertainty_seed <= 2**32 - 1:
        raise ValueError("random seeds must be within uint32 range")

    merged_parameters: dict[str, float] = {}
    for spec in parameter_specs:
        name = spec["name"]
        value = float(parameter_values.get(name, spec["default_value"]))
        if not math.isfinite(value) or not spec["lower_bound"] <= value <= spec["upper_bound"]:
            raise ValueError(f"parameter {name} falls outside its declared bounds")
        merged_parameters[name] = value
    initial = {name: float(value) for name, value in initial_conditions.items()}
    if any(not math.isfinite(value) or value < 0 for value in initial.values()):
        raise ValueError("initial conditions must be finite and non-negative")

    base = _simulate(definition, initial, merged_parameters, timepoints, rtol, atol, "RK45")
    base_flat = base.reshape(-1)
    row_scales = np.maximum(np.abs(base_flat), np.maximum(np.max(np.abs(base_flat)) * 1e-8, 1e-12))
    sensitivity_columns: list[np.ndarray] = []
    parameter_sensitivity: dict[str, Any] = {}
    for spec in parameter_specs:
        name = spec["name"]
        p = merged_parameters[name]
        step = max(abs(p) * relative_perturbation, 1e-8)
        p_low = max(float(spec["lower_bound"]), p - step)
        p_high = min(float(spec["upper_bound"]), p + step)
        if p_high <= p_low:
            raise ValueError(f"parameter {name} has no room for finite-difference perturbation")
        low_params = dict(merged_parameters)
        high_params = dict(merged_parameters)
        low_params[name], high_params[name] = p_low, p_high
        low = _simulate(definition, initial, low_params, timepoints, rtol, atol, "RK45").reshape(-1)
        high = _simulate(definition, initial, high_params, timepoints, rtol, atol, "RK45").reshape(-1)
        derivative = (high - low) / (p_high - p_low)
        normalized_column = derivative * max(abs(p), 1e-12) / row_scales
        sensitivity_columns.append(normalized_column)
        end_elasticities = {}
        for index, state in enumerate(state_names):
            y = float(base[-1, index])
            dy_dp = float((high[(len(timepoints)-1)*len(state_names) + index] - low[(len(timepoints)-1)*len(state_names) + index]) / (p_high - p_low))
            end_elasticities[state] = None if abs(y) < 1e-12 else float((p / y) * dy_dp)
        parameter_sensitivity[name] = {
            "relative_perturbation_requested": relative_perturbation,
            "finite_difference_step": step,
            "normalized_sensitivity_norm": float(np.linalg.norm(normalized_column)),
            "final_state_local_elasticities": end_elasticities,
        }

    matrix = np.column_stack(sensitivity_columns)
    singular_values = np.linalg.svd(matrix, compute_uv=False)
    max_sv = float(singular_values[0]) if singular_values.size else 0.0
    tolerance = max(matrix.shape) * np.finfo(float).eps * max_sv
    numerical_rank = int(np.sum(singular_values > tolerance)) if max_sv > 0 else 0
    condition_number = (
        float(singular_values[0] / singular_values[-1])
        if singular_values.size and singular_values[-1] > 0 else None
    )
    if numerical_rank < len(parameter_names):
        sensitivity_screen = "rank_deficient_at_evaluated_point"
    elif condition_number is not None and condition_number > 1e8:
        sensitivity_screen = "ill_conditioned_at_evaluated_point"
    else:
        sensitivity_screen = "full_rank_local_sensitivity_only"

    trajectory = []
    for time_index, time_value in enumerate(timepoints):
        trajectory.append({"time": float(time_value), **{
            name: float(base[time_index, idx]) for idx, name in enumerate(state_names)
        }})

    unit_report = validate_model_units(definition)
    conservation = _conservation_report(definition, base)
    convergence = _convergence_report(definition, initial, merged_parameters, timepoints, base, rtol, atol)
    global_sensitivity = None
    if global_sensitivity_trajectories:
        global_sensitivity = _morris_global_sensitivity(
            definition, initial, float(timepoints[-1]), rtol, atol,
            global_sensitivity_trajectories, global_sensitivity_levels, global_sensitivity_seed,
        )
    uncertainty = None
    if uncertainty_samples:
        uncertainty = _parameter_uncertainty(
            definition, initial, timepoints, rtol, atol, uncertainty_samples, uncertainty_seed,
        )

    return {
        "engine": "restricted_mass_action_ode",
        "engine_version": ENGINE_VERSION,
        "solver": {"method": "RK45", "rtol": rtol, "atol": atol, "time_unit": definition.get("time_unit", "time")},
        "trajectory": trajectory,
        "parameters_used": merged_parameters,
        "unit_verification": unit_report,
        "linear_conservation_check": conservation,
        "numerical_convergence": convergence,
        "local_sensitivity": parameter_sensitivity,
        "sensitivity_matrix_screen": {
            "scope": "simulated_outputs_all_states_all_requested_timepoints",
            "parameter_count": len(parameter_names),
            "numerical_rank": numerical_rank,
            "singular_values": [float(x) for x in singular_values],
            "condition_number": condition_number,
            "classification": sensitivity_screen,
            "structural_identifiability_assessed": False,
            "practical_identifiability_assessed": False,
            "formal_identifiability_claim": False,
        },
        "global_sensitivity": global_sensitivity,
        "parameter_uncertainty": uncertainty,
        "interpretation_limits": [
            "The model is a mathematical hypothesis, not a validated biological mechanism.",
            "Unit validation covers only the restricted unit vocabulary and mass-action contract.",
            "Linear invariants are algebraic consequences of stoichiometry, not proof of elemental mass conservation.",
            "Numerical convergence checks compare tolerances and two solvers; they are not a formal stability proof.",
            "Morris screening and parameter ensembles depend on declared ranges and sampling assumptions.",
            "The local sensitivity screen uses simulated states, not noisy experimental observations.",
            "Numerical rank is not a proof of structural or practical identifiability.",
            "No biological age, rejuvenation, treatment effect, diagnosis, or clinical prediction is estimated.",
        ],
        "synthetic_only": True,
        "clinical_use": False,
    }
