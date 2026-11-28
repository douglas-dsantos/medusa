"""Multi-dose early-kinetic design optimization, sequential assay scheduling, and noise-floor sweeps."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import numpy as np

from .coupled import CoupledInitialState, CoupledInputs, CoupledParameters
from .identifiability import (
    ALL_OBSERVABLE_STATES,
    DEFAULT_ANALYZED_PARAMETERS,
    DEFAULT_PERTURBATION_SCENARIOS,
    OBSERVATION_LAYERS,
    _summarize_jacobian_svd,
    compute_sensitivity_jacobian,
    evaluate_stacked_vector,
    resolve_observables,
    validate_parameter_names,
    validate_sample_fractions,
)
from .perturbation import AttenuationModifiers
from .practical_identifiability import (
    CANDIDATE_LAB_ASSAYS,
    DEFAULT_PRACTICAL_TARGET_PARAMETERS,
    _solve_profile_likelihood,
    _validate_profile_controls,
)

MULTI_STRESS_DESIGN_SCHEMA = "medusa.biology.coupled_multi_stress_design_comparison.v1"
SEQUENTIAL_SCHEDULE_SCHEMA = "medusa.biology.coupled_sequential_assay_schedule.v1"
NOISE_SWEEP_SCHEMA = "medusa.biology.coupled_noise_breakdown_sweep.v1"

DEFAULT_BASELINE_FRACTIONS: tuple[float, ...] = (0.25, 0.5, 1.0)
DEFAULT_OPTIMIZED_STRESS_LEVELS: tuple[float, ...] = (0.25, 0.80)
DEFAULT_EARLY_KINETIC_FRACTIONS: tuple[float, ...] = (0.05, 0.15, 0.35, 0.70, 1.0)
DEFAULT_NOISE_SWEEP_LEVELS: tuple[float, ...] = (0.005, 0.015, 0.03, 0.08)
ATOMIC_ASSAY_IDS: tuple[str, ...] = (
    "bioenergetics_ocr_atp",
    "proteostasis_chaperone_burden",
    "mitochondrial_damage_mitophagy",
    "translation_eif2a_attenuation",
)


def validate_stress_levels(stress_levels: list[float] | tuple[float, ...] | None, *, default: tuple[float, ...]) -> tuple[float, ...]:
    """Validate and canonicalize distinct sorted stress dose levels in [0.0, 1.0]."""
    raw = default if stress_levels is None else stress_levels
    if not raw or len(raw) > 6:
        raise ValueError("stress_levels must contain between 1 and 6 values")
    normalized = tuple(sorted({round(float(val), 6) for val in raw}))
    if len(normalized) != len(raw):
        raise ValueError("stress_levels must not contain duplicate values")
    if any(not (0.0 <= val <= 1.0) for val in normalized):
        raise ValueError("stress_levels values must lie within [0.0, 1.0]")
    return normalized


def validate_noise_sd_levels(noise_sd_levels: list[float] | tuple[float, ...] | None) -> tuple[float, ...]:
    """Validate and sort distinct synthetic Gaussian noise levels in [0.001, 0.25]."""
    raw = DEFAULT_NOISE_SWEEP_LEVELS if noise_sd_levels is None else noise_sd_levels
    if len(raw) < 2 or len(raw) > 10:
        raise ValueError("noise_sd_levels must contain between 2 and 10 values")
    normalized = tuple(sorted({round(float(val), 6) for val in raw}))
    if len(normalized) != len(raw):
        raise ValueError("noise_sd_levels must not contain duplicate values")
    if any(not (0.001 <= val <= 0.25) for val in normalized):
        raise ValueError("noise_sd_levels values must lie within [0.001, 0.25]")
    return normalized


def _evaluate_multi_stress_vector(
    *,
    initial: CoupledInitialState,
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    stress_levels: tuple[float, ...],
    scenarios: tuple[tuple[str, AttenuationModifiers], ...],
    observables: tuple[str, ...],
    sample_fractions: tuple[float, ...],
    duration: float,
    dt: float,
    max_output_points: int,
) -> np.ndarray:
    """Stack observable predictions across stress doses, perturbation scenarios, and sample times."""
    blocks = [
        evaluate_stacked_vector(
            initial=initial,
            parameters=parameters,
            inputs=replace(inputs, environmental_stress=float(dose)),
            scenarios=scenarios,
            observables=observables,
            sample_fractions=sample_fractions,
            duration=duration,
            dt=dt,
            max_output_points=max_output_points,
        )
        for dose in stress_levels
    ]
    return np.concatenate(blocks) if len(blocks) > 1 else blocks[0]


def _generate_multi_stress_unit_noise(
    *,
    stress_levels: tuple[float, ...],
    scenarios: tuple[tuple[str, AttenuationModifiers], ...],
    sample_fractions: tuple[float, ...],
    seed: int,
) -> dict[tuple[float, str, float, str], float]:
    """Sample deterministic N(0, 1) noise keyed by (dose, scenario, fraction, observable)."""
    rng = np.random.default_rng(int(seed))
    bank: dict[tuple[float, str, float, str], float] = {}
    for dose in stress_levels:
        d_key = round(float(dose), 6)
        for scen_label, _ in scenarios:
            for frac in sample_fractions:
                for obs in ALL_OBSERVABLE_STATES:
                    bank[(d_key, scen_label, float(frac), obs)] = float(rng.normal(0.0, 1.0))
    return bank


def _slice_multi_stress_noise(
    unit_noise_bank: dict[tuple[float, str, float, str], float],
    *,
    stress_levels: tuple[float, ...],
    scenarios: tuple[tuple[str, AttenuationModifiers], ...],
    observables: tuple[str, ...],
    sample_fractions: tuple[float, ...],
    noise_sd: float,
) -> np.ndarray:
    """Slice scaled Gaussian noise vector aligned with _evaluate_multi_stress_vector."""
    return float(noise_sd) * np.asarray(
        [
            unit_noise_bank[(round(float(dose), 6), scen_label, float(frac), obs)]
            for dose in stress_levels
            for scen_label, _ in scenarios
            for frac in sample_fractions
            for obs in observables
        ],
        dtype=float,
    )


def _profile_multi_stress_protocol(
    *,
    design_id: str,
    initial: CoupledInitialState,
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    stress_levels: tuple[float, ...],
    scenarios: tuple[tuple[str, AttenuationModifiers], ...],
    observables: tuple[str, ...],
    sample_fractions: tuple[float, ...],
    target_parameters: tuple[str, ...],
    nuisance_parameters: tuple[str, ...],
    unit_noise_bank: dict[tuple[float, str, float, str], float],
    noise_sd: float,
    relative_span: float,
    grid_points: int,
    duration: float,
    dt: float,
    max_output_points: int,
    max_nfev: int,
) -> dict[str, Any]:
    """Run practical profile likelihood over a stacked (dose, perturbation, time, observable) protocol."""
    y_true = _evaluate_multi_stress_vector(
        initial=initial,
        parameters=parameters,
        inputs=inputs,
        stress_levels=stress_levels,
        scenarios=scenarios,
        observables=observables,
        sample_fractions=sample_fractions,
        duration=duration,
        dt=dt,
        max_output_points=max_output_points,
    )
    y_obs = y_true + _slice_multi_stress_noise(
        unit_noise_bank,
        stress_levels=stress_levels,
        scenarios=scenarios,
        observables=observables,
        sample_fractions=sample_fractions,
        noise_sd=noise_sd,
    )
    result = _solve_profile_likelihood(
        design_id=design_id,
        predict_fn=lambda params_obj: _evaluate_multi_stress_vector(
            initial=initial,
            parameters=params_obj,
            inputs=inputs,
            stress_levels=stress_levels,
            scenarios=scenarios,
            observables=observables,
            sample_fractions=sample_fractions,
            duration=duration,
            dt=dt,
            max_output_points=max_output_points,
        ),
        y_obs=y_obs,
        observables=observables,
        parameters=parameters,
        target_parameters=target_parameters,
        nuisance_parameters=nuisance_parameters,
        noise_sd=noise_sd,
        relative_span=relative_span,
        grid_points=grid_points,
        max_nfev=max_nfev,
    )
    result["stress_levels"] = list(stress_levels)
    result["sample_fractions"] = list(sample_fractions)
    return result


def evaluate_multi_stress_practical_identifiability(
    *,
    initial: CoupledInitialState,
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    perturbation_scenarios: list[tuple[str, AttenuationModifiers]] | tuple[tuple[str, AttenuationModifiers], ...] | None = None,
    target_parameters: list[str] | tuple[str, ...] | None = None,
    nuisance_parameters: list[str] | tuple[str, ...] | None = None,
    baseline_stress_levels: list[float] | tuple[float, ...] | None = None,
    optimized_stress_levels: list[float] | tuple[float, ...] | None = None,
    baseline_sample_fractions: list[float] | tuple[float, ...] | None = None,
    optimized_sample_fractions: list[float] | tuple[float, ...] | None = None,
    noise_sd: float = 0.015,
    seed: int = 2026,
    relative_span: float = 0.65,
    grid_points: int = 7,
    duration: float = 10.0,
    dt: float = 0.05,
    max_output_points: int = 201,
    max_nfev: int = 30,
) -> dict[str, Any]:
    """Compare single-dose coarse vs multi-dose early-kinetic practical identifiability."""
    _validate_profile_controls(
        noise_sd=noise_sd,
        relative_span=relative_span,
        grid_points=grid_points,
        max_nfev=max_nfev,
    )
    targets = validate_parameter_names(
        list(target_parameters) if target_parameters is not None else list(DEFAULT_PRACTICAL_TARGET_PARAMETERS)
    )
    nuisance = validate_parameter_names(
        list(nuisance_parameters) if nuisance_parameters is not None else list(DEFAULT_ANALYZED_PARAMETERS)
    )
    base_doses = validate_stress_levels(
        baseline_stress_levels, default=(round(float(inputs.environmental_stress), 6),)
    )
    opt_doses = validate_stress_levels(
        optimized_stress_levels, default=DEFAULT_OPTIMIZED_STRESS_LEVELS
    )
    base_fracts = validate_sample_fractions(
        list(baseline_sample_fractions) if baseline_sample_fractions is not None else list(DEFAULT_BASELINE_FRACTIONS)
    )
    opt_fracts = validate_sample_fractions(
        list(optimized_sample_fractions) if optimized_sample_fractions is not None else list(DEFAULT_EARLY_KINETIC_FRACTIONS)
    )
    scenarios = tuple(DEFAULT_PERTURBATION_SCENARIOS if perturbation_scenarios is None else perturbation_scenarios)

    all_doses = tuple(sorted(set([*base_doses, *opt_doses])))
    all_fracts = tuple(sorted(set([*base_fracts, *opt_fracts])))
    unit_noise_bank = _generate_multi_stress_unit_noise(
        stress_levels=all_doses,
        scenarios=scenarios,
        sample_fractions=all_fracts,
        seed=seed,
    )

    tx_obs = OBSERVATION_LAYERS["transcript_proxies_only"]
    ml_obs = OBSERVATION_LAYERS["multilayer_bioenergetic_proteostasis"]

    baseline_ml = _profile_multi_stress_protocol(
        design_id="baseline_single_dose_coarse_multilayer",
        initial=initial,
        parameters=parameters,
        inputs=inputs,
        stress_levels=base_doses,
        scenarios=scenarios,
        observables=ml_obs,
        sample_fractions=base_fracts,
        target_parameters=targets,
        nuisance_parameters=nuisance,
        unit_noise_bank=unit_noise_bank,
        noise_sd=noise_sd,
        relative_span=relative_span,
        grid_points=grid_points,
        duration=duration,
        dt=dt,
        max_output_points=max_output_points,
        max_nfev=max_nfev,
    )
    optimized_tx = _profile_multi_stress_protocol(
        design_id="optimized_multi_dose_early_transcript_only",
        initial=initial,
        parameters=parameters,
        inputs=inputs,
        stress_levels=opt_doses,
        scenarios=scenarios,
        observables=tx_obs,
        sample_fractions=opt_fracts,
        target_parameters=targets,
        nuisance_parameters=nuisance,
        unit_noise_bank=unit_noise_bank,
        noise_sd=noise_sd,
        relative_span=relative_span,
        grid_points=grid_points,
        duration=duration,
        dt=dt,
        max_output_points=max_output_points,
        max_nfev=max_nfev,
    )
    optimized_ml = _profile_multi_stress_protocol(
        design_id="optimized_multi_dose_early_multilayer",
        initial=initial,
        parameters=parameters,
        inputs=inputs,
        stress_levels=opt_doses,
        scenarios=scenarios,
        observables=ml_obs,
        sample_fractions=opt_fracts,
        target_parameters=targets,
        nuisance_parameters=nuisance,
        unit_noise_bank=unit_noise_bank,
        noise_sd=noise_sd,
        relative_span=relative_span,
        grid_points=grid_points,
        duration=duration,
        dt=dt,
        max_output_points=max_output_points,
        max_nfev=max_nfev,
    )

    newly_bounded: list[str] = []
    per_param: dict[str, dict[str, Any]] = {}
    for pname in targets:
        b_prof = baseline_ml["profiles"][pname]
        tx_prof = optimized_tx["profiles"][pname]
        opt_prof = optimized_ml["profiles"][pname]
        upgraded = (
            b_prof["classification"] != "practically_identifiable_bounded"
            and opt_prof["classification"] == "practically_identifiable_bounded"
        )
        if upgraded:
            newly_bounded.append(pname)
        width_ratio = (
            round(b_prof["ci95_width"] / opt_prof["ci95_width"], 4)
            if b_prof["ci95_width"] is not None and opt_prof["ci95_width"] and opt_prof["ci95_width"] > 0
            else None
        )
        per_param[pname] = {
            "baseline_single_dose_multilayer_classification": b_prof["classification"],
            "optimized_multi_dose_transcript_only_classification": tx_prof["classification"],
            "optimized_multi_dose_multilayer_classification": opt_prof["classification"],
            "baseline_max_delta_chi2": b_prof["max_delta_chi2"],
            "optimized_multilayer_max_delta_chi2": opt_prof["max_delta_chi2"],
            "newly_bounded_by_multi_dose_early_kinetics": upgraded,
            "ci95_width_narrowing_factor": width_ratio,
        }

    return {
        "schema": MULTI_STRESS_DESIGN_SCHEMA,
        "target_parameters": list(targets),
        "scenario_labels": [label for label, _ in scenarios],
        "baseline_stress_levels": list(base_doses),
        "optimized_stress_levels": list(opt_doses),
        "baseline_sample_fractions": list(base_fracts),
        "optimized_sample_fractions": list(opt_fracts),
        "noise_sd": float(noise_sd),
        "seed": int(seed),
        "relative_span": float(relative_span),
        "grid_points": int(grid_points),
        "protocols": {
            "baseline_single_dose_coarse_multilayer": baseline_ml,
            "optimized_multi_dose_early_transcript_only": optimized_tx,
            "optimized_multi_dose_early_multilayer": optimized_ml,
        },
        "comparative_summary": {
            "target_parameter_count": len(targets),
            "bounded_count_baseline_multilayer": baseline_ml["bounded_parameter_count"],
            "bounded_count_optimized_transcript_only": optimized_tx["bounded_parameter_count"],
            "bounded_count_optimized_multilayer": optimized_ml["bounded_parameter_count"],
            "newly_bounded_by_multi_dose_early_kinetics": newly_bounded,
            "per_parameter_gain": per_param,
        },
        "calibration_gate": {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": (
                "Multi-dose early-kinetic design optimization quantifies in silico uncertainty only; "
                "empirical calibration remains blocked until paired multi-layer measurements are acquired."
            ),
        },
        "scientific_scope": {
            "parameter_calibration_performed": False,
            "biological_validation_claimed": False,
            "clinical_use_authorized": False,
            "simulated_outputs_are_not_measurements": True,
        },
    }


def _analyze_multi_stress_fim(
    *,
    design_id: str,
    initial: CoupledInitialState,
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    stress_levels: tuple[float, ...],
    scenarios: tuple[tuple[str, AttenuationModifiers], ...],
    observables: tuple[str, ...],
    sample_fractions: tuple[float, ...],
    parameter_names: tuple[str, ...],
    duration: float,
    dt: float,
    max_output_points: int,
    rank_rtol: float,
) -> dict[str, Any]:
    """Compute SVD/FIM identifiability across stacked stress doses without duplicating SVD math."""
    jacobians: list[np.ndarray] = []
    total_obs = 0
    for dose in stress_levels:
        jac, labels, _ = compute_sensitivity_jacobian(
            initial=initial,
            parameters=parameters,
            inputs=replace(inputs, environmental_stress=float(dose)),
            scenarios=scenarios,
            observables=observables,
            sample_fractions=sample_fractions,
            parameter_names=parameter_names,
            duration=duration,
            dt=dt,
            max_output_points=max_output_points,
        )
        jacobians.append(jac)
        total_obs += len(labels)
    stacked = np.vstack(jacobians) if len(jacobians) > 1 else jacobians[0]
    audit = _summarize_jacobian_svd(
        design_id=design_id,
        jacobian=stacked,
        obs_count=total_obs,
        observables=observables,
        sample_fractions=sample_fractions,
        scenarios=scenarios,
        parameters=parameters,
        parameter_names=parameter_names,
        rank_rtol=rank_rtol,
    )
    audit["stress_levels"] = list(stress_levels)
    return audit


def optimize_sequential_assay_schedule(
    *,
    initial: CoupledInitialState,
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    base_layer: str = "transcript_proxies_only",
    stress_levels: list[float] | tuple[float, ...] | None = None,
    perturbation_scenarios: list[tuple[str, AttenuationModifiers]] | tuple[tuple[str, AttenuationModifiers], ...] | None = None,
    parameter_names: list[str] | tuple[str, ...] | None = None,
    sample_fractions: list[float] | tuple[float, ...] | None = None,
    max_steps: int | None = None,
    duration: float = 10.0,
    dt: float = 0.01,
    max_output_points: int = 201,
    rank_rtol: float = 1e-4,
) -> dict[str, Any]:
    """Greedily construct a step-by-step atomic wet-lab assay schedule maximizing rank and D-optimality."""
    base_obs = resolve_observables(observation_layer=base_layer)
    resolved_params = validate_parameter_names(parameter_names)
    resolved_fracts = validate_sample_fractions(sample_fractions)
    resolved_doses = validate_stress_levels(
        stress_levels, default=(round(float(inputs.environmental_stress), 6),)
    )
    scenarios = tuple(DEFAULT_PERTURBATION_SCENARIOS if perturbation_scenarios is None else perturbation_scenarios)
    if not (1e-8 <= rank_rtol <= 1e-1):
        raise ValueError("rank_rtol must lie within [1e-8, 1e-1]")

    remaining = [
        assay_id
        for assay_id in ATOMIC_ASSAY_IDS
        if any(obs not in base_obs for obs in CANDIDATE_LAB_ASSAYS[assay_id]["observables"])
    ]
    limit_steps = len(remaining) if max_steps is None else max(1, min(int(max_steps), len(remaining)))

    current_obs = base_obs
    current_audit = _analyze_multi_stress_fim(
        design_id=f"step_0_{base_layer}",
        initial=initial,
        parameters=parameters,
        inputs=inputs,
        stress_levels=resolved_doses,
        scenarios=scenarios,
        observables=current_obs,
        sample_fractions=resolved_fracts,
        parameter_names=resolved_params,
        duration=duration,
        dt=dt,
        max_output_points=max_output_points,
        rank_rtol=rank_rtol,
    )
    baseline_summary = {
        "observables": list(current_obs),
        "observation_count": current_audit["observation_count"],
        "numerical_rank": current_audit["numerical_rank"],
        "nullspace_dimension": current_audit["nullspace_dimension"],
        "full_condition_number": current_audit["full_condition_number"],
        "log10_d_optimality": current_audit["log10_d_optimality"],
        "identifiable_parameters": sorted(
            name for name, d in current_audit["parameter_summary"].items()
            if d["classification"] == "identifiable_within_linearized_rank"
        ),
        "unidentifiable_parameters": sorted(
            name for name, d in current_audit["parameter_summary"].items()
            if d["classification"] != "identifiable_within_linearized_rank"
        ),
    }

    schedule: list[dict[str, Any]] = []
    for step_idx in range(1, limit_steps + 1):
        if not remaining:
            break
        cur_unident = {
            name for name, d in current_audit["parameter_summary"].items()
            if d["classification"] != "identifiable_within_linearized_rank"
        }
        cur_cond = current_audit["full_condition_number"]
        cur_d_opt = current_audit["log10_d_optimality"]
        cur_rank = current_audit["numerical_rank"]

        best_choice: dict[str, Any] | None = None
        for assay_id in remaining:
            spec = CANDIDATE_LAB_ASSAYS[assay_id]
            added_obs = tuple(obs for obs in spec["observables"] if obs not in current_obs)
            next_obs = tuple(dict.fromkeys([*current_obs, *added_obs]))
            cand_audit = _analyze_multi_stress_fim(
                design_id=f"step_{step_idx}_{assay_id}",
                initial=initial,
                parameters=parameters,
                inputs=inputs,
                stress_levels=resolved_doses,
                scenarios=scenarios,
                observables=next_obs,
                sample_fractions=resolved_fracts,
                parameter_names=resolved_params,
                duration=duration,
                dt=dt,
                max_output_points=max_output_points,
                rank_rtol=rank_rtol,
            )
            cand_unident = {
                name for name, d in cand_audit["parameter_summary"].items()
                if d["classification"] != "identifiable_within_linearized_rank"
            }
            cand_cond = cand_audit["full_condition_number"]
            cond_ratio = (
                round(cur_cond / cand_cond, 4)
                if cur_cond is not None and cand_cond is not None and cand_cond > 0
                else None
            )
            delta_d_opt = (
                round(cand_audit["log10_d_optimality"] - cur_d_opt, 6)
                if cand_audit["log10_d_optimality"] is not None and cur_d_opt is not None
                else None
            )
            rank_gain = cand_audit["numerical_rank"] - cur_rank
            score_key = (
                -rank_gain,
                cand_audit["nullspace_dimension"],
                -(cond_ratio or 0.0),
                -(delta_d_opt if delta_d_opt is not None else -1e9),
                len(added_obs),
                assay_id,
            )
            candidate_row = {
                "_score_key": score_key,
                "_audit": cand_audit,
                "_next_obs": next_obs,
                "step": step_idx,
                "selected_assay_id": assay_id,
                "description": spec["description"],
                "linked_medusa_modules": list(spec["linked_medusa_modules"]),
                "newly_added_observables": list(added_obs),
                "cumulative_observables": list(next_obs),
                "cumulative_observation_count": cand_audit["observation_count"],
                "cumulative_numerical_rank": cand_audit["numerical_rank"],
                "cumulative_nullspace_dimension": cand_audit["nullspace_dimension"],
                "marginal_rank_gain": rank_gain,
                "newly_identifiable_parameters": sorted(cur_unident - cand_unident),
                "remaining_unidentifiable_parameters": sorted(cand_unident),
                "cumulative_full_condition_number": cand_cond,
                "marginal_condition_number_reduction_factor": cond_ratio,
                "cumulative_log10_d_optimality": cand_audit["log10_d_optimality"],
                "marginal_delta_log10_d_optimality": delta_d_opt,
            }
            if best_choice is None or candidate_row["_score_key"] < best_choice["_score_key"]:
                best_choice = candidate_row

        assert best_choice is not None
        current_audit = best_choice.pop("_audit")
        current_obs = best_choice.pop("_next_obs")
        best_choice.pop("_score_key")
        remaining.remove(best_choice["selected_assay_id"])
        schedule.append(best_choice)

    return {
        "schema": SEQUENTIAL_SCHEDULE_SCHEMA,
        "base_observation_layer": base_layer,
        "stress_levels": list(resolved_doses),
        "sample_fractions": list(resolved_fracts),
        "scenario_labels": [label for label, _ in scenarios],
        "analyzed_parameters": list(resolved_params),
        "baseline_summary": baseline_summary,
        "recommended_acquisition_order": [row["selected_assay_id"] for row in schedule],
        "steps": schedule,
        "calibration_gate": {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": (
                "Sequential assay schedule ranks marginal in silico identifiability gains only; "
                "empirical calibration remains blocked until real wet-lab assays are executed."
            ),
        },
        "scientific_scope": {
            "parameter_calibration_performed": False,
            "biological_validation_claimed": False,
            "clinical_use_authorized": False,
            "simulated_outputs_are_not_measurements": True,
        },
    }


def sweep_practical_identifiability_noise(
    *,
    initial: CoupledInitialState,
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    stress_levels: list[float] | tuple[float, ...] | None = None,
    perturbation_scenarios: list[tuple[str, AttenuationModifiers]] | tuple[tuple[str, AttenuationModifiers], ...] | None = None,
    target_parameters: list[str] | tuple[str, ...] | None = None,
    nuisance_parameters: list[str] | tuple[str, ...] | None = None,
    sample_fractions: list[float] | tuple[float, ...] | None = None,
    noise_sd_levels: list[float] | tuple[float, ...] | None = None,
    seed: int = 2026,
    relative_span: float = 0.65,
    grid_points: int = 7,
    duration: float = 10.0,
    dt: float = 0.05,
    max_output_points: int = 201,
    max_nfev: int = 30,
) -> dict[str, Any]:
    """Sweep synthetic Gaussian noise levels to locate finite-sample identifiability breakdown thresholds."""
    resolved_noises = validate_noise_sd_levels(noise_sd_levels)
    for sd in resolved_noises:
        _validate_profile_controls(
            noise_sd=sd,
            relative_span=relative_span,
            grid_points=grid_points,
            max_nfev=max_nfev,
        )
    targets = validate_parameter_names(
        list(target_parameters) if target_parameters is not None else list(DEFAULT_PRACTICAL_TARGET_PARAMETERS)
    )
    nuisance = validate_parameter_names(
        list(nuisance_parameters) if nuisance_parameters is not None else list(DEFAULT_ANALYZED_PARAMETERS)
    )
    fracts = validate_sample_fractions(
        list(sample_fractions) if sample_fractions is not None else list(DEFAULT_EARLY_KINETIC_FRACTIONS)
    )
    doses = validate_stress_levels(stress_levels, default=DEFAULT_OPTIMIZED_STRESS_LEVELS)
    scenarios = tuple(DEFAULT_PERTURBATION_SCENARIOS if perturbation_scenarios is None else perturbation_scenarios)
    unit_noise_bank = _generate_multi_stress_unit_noise(
        stress_levels=doses,
        scenarios=scenarios,
        sample_fractions=fracts,
        seed=seed,
    )

    tx_obs = OBSERVATION_LAYERS["transcript_proxies_only"]
    ml_obs = OBSERVATION_LAYERS["multilayer_bioenergetic_proteostasis"]
    sweep_rows: list[dict[str, Any]] = []
    for sd in resolved_noises:
        tx_res = _profile_multi_stress_protocol(
            design_id=f"tx_noise_{sd:.4f}",
            initial=initial,
            parameters=parameters,
            inputs=inputs,
            stress_levels=doses,
            scenarios=scenarios,
            observables=tx_obs,
            sample_fractions=fracts,
            target_parameters=targets,
            nuisance_parameters=nuisance,
            unit_noise_bank=unit_noise_bank,
            noise_sd=sd,
            relative_span=relative_span,
            grid_points=grid_points,
            duration=duration,
            dt=dt,
            max_output_points=max_output_points,
            max_nfev=max_nfev,
        )
        ml_res = _profile_multi_stress_protocol(
            design_id=f"ml_noise_{sd:.4f}",
            initial=initial,
            parameters=parameters,
            inputs=inputs,
            stress_levels=doses,
            scenarios=scenarios,
            observables=ml_obs,
            sample_fractions=fracts,
            target_parameters=targets,
            nuisance_parameters=nuisance,
            unit_noise_bank=unit_noise_bank,
            noise_sd=sd,
            relative_span=relative_span,
            grid_points=grid_points,
            duration=duration,
            dt=dt,
            max_output_points=max_output_points,
            max_nfev=max_nfev,
        )
        sweep_rows.append({
            "noise_sd": sd,
            "transcript_only_bounded_count": tx_res["bounded_parameter_count"],
            "multilayer_bounded_count": ml_res["bounded_parameter_count"],
            "transcript_only_classifications": {
                p: tx_res["profiles"][p]["classification"] for p in targets
            },
            "multilayer_classifications": {
                p: ml_res["profiles"][p]["classification"] for p in targets
            },
            "multilayer_relative_ci95_widths": {
                p: ml_res["profiles"][p]["relative_ci95_width"] for p in targets
            },
            "multilayer_max_delta_chi2": {
                p: ml_res["profiles"][p]["max_delta_chi2"] for p in targets
            },
        })

    n_targets = len(targets)
    tx_full = [row["noise_sd"] for row in sweep_rows if row["transcript_only_bounded_count"] == n_targets]
    ml_full = [row["noise_sd"] for row in sweep_rows if row["multilayer_bounded_count"] == n_targets]
    ml_first_loss = next(
        (row["noise_sd"] for row in sweep_rows if row["multilayer_bounded_count"] < n_targets),
        None,
    )

    return {
        "schema": NOISE_SWEEP_SCHEMA,
        "target_parameters": list(targets),
        "stress_levels": list(doses),
        "sample_fractions": list(fracts),
        "scenario_labels": [label for label, _ in scenarios],
        "noise_sd_levels": list(resolved_noises),
        "seed": int(seed),
        "relative_span": float(relative_span),
        "grid_points": int(grid_points),
        "sweep": sweep_rows,
        "breakdown_summary": {
            "target_parameter_count": n_targets,
            "transcript_only_max_noise_sd_all_bounded": max(tx_full) if tx_full else None,
            "multilayer_max_noise_sd_all_bounded": max(ml_full) if ml_full else None,
            "multilayer_first_breakdown_noise_sd": ml_first_loss,
        },
        "calibration_gate": {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": (
                "Noise-floor sweep estimates in silico replicate precision requirements only; "
                "empirical calibration remains blocked until measured replicates meet noise targets."
            ),
        },
        "scientific_scope": {
            "parameter_calibration_performed": False,
            "biological_validation_claimed": False,
            "clinical_use_authorized": False,
            "simulated_outputs_are_not_measurements": True,
        },
    }

