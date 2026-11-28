"""Profile-likelihood practical identifiability and assay-design prioritization for coupled MQC-mtUPR-ISR."""

from __future__ import annotations

from dataclasses import replace
import math
from typing import Any, Callable

import numpy as np
from scipy.optimize import least_squares
from scipy.stats import chi2

from .coupled import CoupledInitialState, CoupledInputs, CoupledParameters
from .identifiability import (
    ALL_OBSERVABLE_STATES,
    DEFAULT_ANALYZED_PARAMETERS,
    DEFAULT_PERTURBATION_SCENARIOS,
    OBSERVATION_LAYERS,
    analyze_identifiability_design,
    evaluate_stacked_vector,
    resolve_observables,
    validate_parameter_names,
    validate_sample_fractions,
)
from .perturbation import AttenuationModifiers

PRACTICAL_IDENTIFIABILITY_SCHEMA = "medusa.biology.coupled_practical_identifiability.v1"
ASSAY_DESIGN_RANKING_SCHEMA = "medusa.biology.coupled_assay_design_ranking.v1"
CHI2_THRESHOLD_95_1DF = float(chi2.ppf(0.95, df=1))

DEFAULT_PRACTICAL_TARGET_PARAMETERS: tuple[str, ...] = (
    "energy_damage_sensitivity",
    "damage_rate",
    "stress_to_isr_coupling",
    "mitophagy_activation_rate",
)

CANDIDATE_LAB_ASSAYS: dict[str, dict[str, Any]] = {
    "bioenergetics_ocr_atp": {
        "observables": ("energy_capacity",),
        "linked_medusa_modules": ("bioenergetics.correct_ocr", "mitochondrial_balance"),
        "description": "Cellular oxygen consumption rate (OCR) and bioenergetic ATP reserve readouts.",
    },
    "proteostasis_chaperone_burden": {
        "observables": ("proteotoxic_burden", "proteostasis_capacity"),
        "linked_medusa_modules": ("proteostasis.summarize",),
        "description": "Mitochondrial misfolded protein load and chaperone/protease functional capacity.",
    },
    "mitochondrial_damage_mitophagy": {
        "observables": ("damaged_fraction", "mitophagy_engagement"),
        "linked_medusa_modules": ("mitochondrial_balance.simulate", "proteostasis.FluxEvidence"),
        "description": "Damaged organelle fraction (TMRM/JC-1) and inhibitor-controlled mitophagic flux.",
    },
    "translation_eif2a_attenuation": {
        "observables": ("translation_brake",),
        "linked_medusa_modules": ("unmeasured_mechanistic_layers.eIF2a_Ser51_puromycin",),
        "description": "eIF2alpha Ser51 phosphorylation and nascent peptide synthesis rate assay.",
    },
    "bioenergetics_plus_proteostasis": {
        "observables": ("energy_capacity", "proteotoxic_burden", "proteostasis_capacity"),
        "linked_medusa_modules": ("bioenergetics.correct_ocr", "proteostasis.summarize"),
        "description": "Combined Seahorse OCR/ATP bioenergetics plus mitochondrial chaperone/burden panel.",
    },
    "full_multilayer_panel": {
        "observables": tuple(
            obs
            for obs in OBSERVATION_LAYERS["multilayer_bioenergetic_proteostasis"]
            if obs not in OBSERVATION_LAYERS["transcript_proxies_only"]
        ),
        "linked_medusa_modules": ("bioenergetics", "proteostasis", "mitochondrial_balance"),
        "description": "Complete multi-layer bioenergetic, proteostasis, translation, and mitophagy assay bundle.",
    },
}


def _parameter_bounds_for_names(names: tuple[str, ...]) -> tuple[np.ndarray, np.ndarray]:
    lower = np.full(len(names), 1e-4, dtype=float)
    upper = np.full(len(names), 5.0, dtype=float)
    return lower, upper


def _generate_matched_noise_bank(
    *,
    scenarios: tuple[tuple[str, AttenuationModifiers], ...],
    sample_fractions: tuple[float, ...],
    noise_sd: float,
    seed: int,
) -> dict[tuple[str, float, str], float]:
    """Sample reproducible per-(scenario, fraction, observable) Gaussian draws shared across layers."""
    rng = np.random.default_rng(int(seed))
    bank: dict[tuple[str, float, str], float] = {}
    for scen_label, _ in scenarios:
        for frac in sample_fractions:
            for obs in ALL_OBSERVABLE_STATES:
                bank[(scen_label, float(frac), obs)] = float(rng.normal(0.0, noise_sd))
    return bank


def _slice_noise_vector(
    noise_bank: dict[tuple[str, float, str], float],
    scenarios: tuple[tuple[str, AttenuationModifiers], ...],
    observables: tuple[str, ...],
    sample_fractions: tuple[float, ...],
) -> np.ndarray:
    return np.asarray(
        [
            noise_bank[(scen_label, float(frac), obs)]
            for scen_label, _ in scenarios
            for frac in sample_fractions
            for obs in observables
        ],
        dtype=float,
    )


def _interpolate_ci_crossings(
    grid: list[float],
    delta_chi2: list[float],
    min_idx: int,
    threshold: float,
) -> tuple[float | None, float | None]:
    """Interpolate left and right profile-likelihood threshold crossings around minimum index."""
    ci_lower: float | None = None
    for idx in range(min_idx, 0, -1):
        c_hi = delta_chi2[idx]
        c_lo = delta_chi2[idx - 1]
        if c_lo >= threshold > c_hi:
            denom = max(c_lo - c_hi, 1e-12)
            frac = (threshold - c_hi) / denom
            ci_lower = grid[idx] + frac * (grid[idx - 1] - grid[idx])
            break

    ci_upper: float | None = None
    for idx in range(min_idx, len(grid) - 1):
        c_lo = delta_chi2[idx]
        c_hi = delta_chi2[idx + 1]
        if c_hi >= threshold > c_lo:
            denom = max(c_hi - c_lo, 1e-12)
            frac = (threshold - c_lo) / denom
            ci_upper = grid[idx] + frac * (grid[idx + 1] - grid[idx])
            break

    return ci_lower, ci_upper


def _validate_profile_controls(
    *,
    noise_sd: float,
    relative_span: float,
    grid_points: int,
    max_nfev: int,
) -> None:
    if not (0.001 <= noise_sd <= 0.25):
        raise ValueError("noise_sd must lie within [0.001, 0.25]")
    if not (0.05 <= relative_span <= 0.95):
        raise ValueError("relative_span must lie within [0.05, 0.95]")
    if not (5 <= grid_points <= 25) or grid_points % 2 == 0:
        raise ValueError("grid_points must be an odd integer within [5, 25]")
    if not (20 <= max_nfev <= 300):
        raise ValueError("max_nfev must lie within [20, 300]")


def _solve_profile_likelihood(
    *,
    design_id: str,
    predict_fn: Callable[[CoupledParameters], np.ndarray],
    y_obs: np.ndarray,
    observables: tuple[str, ...],
    parameters: CoupledParameters,
    target_parameters: tuple[str, ...],
    nuisance_parameters: tuple[str, ...],
    noise_sd: float,
    relative_span: float,
    grid_points: int,
    max_nfev: int,
) -> dict[str, Any]:
    """Run constrained weighted least-squares profile likelihood over a supplied prediction map."""
    all_free = tuple(dict.fromkeys([*target_parameters, *nuisance_parameters]))
    lb_all, ub_all = _parameter_bounds_for_names(all_free)
    x0_all = np.asarray([max(1e-4, min(5.0, float(getattr(parameters, name)))) for name in all_free], dtype=float)

    def _residual_vec(vec: np.ndarray, names: tuple[str, ...], fixed: dict[str, float]) -> np.ndarray:
        updates = dict(fixed)
        for name, val in zip(names, vec):
            updates[name] = float(val)
        y_pred = predict_fn(replace(parameters, **updates))
        return (y_pred - y_obs) / float(noise_sd)

    global_fit = least_squares(
        lambda vec: _residual_vec(vec, all_free, {}),
        x0_all,
        bounds=(lb_all, ub_all),
        method="trf",
        ftol=1e-5,
        xtol=1e-5,
        gtol=1e-5,
        max_nfev=max_nfev,
    )
    global_chi2 = float(np.sum(global_fit.fun ** 2))
    mle_by_name = {name: float(val) for name, val in zip(all_free, global_fit.x)}

    profiles: dict[str, dict[str, Any]] = {}
    bounded_count = 0
    one_sided_count = 0
    unidentifiable_count = 0

    for target_name in target_parameters:
        nominal = float(getattr(parameters, target_name))
        low_grid = max(1e-4, nominal * (1.0 - relative_span))
        high_grid = min(5.0, nominal * (1.0 + relative_span))
        if high_grid <= low_grid + 1e-6:
            low_grid = max(1e-4, nominal - 0.05)
            high_grid = min(5.0, nominal + 0.05)
        grid = [round(float(val), 6) for val in np.linspace(low_grid, high_grid, grid_points)]
        nuisance = tuple(name for name in all_free if name != target_name)
        lb_nuis, ub_nuis = _parameter_bounds_for_names(nuisance)

        raw_chi2 = [math.nan] * len(grid)
        best_start = int(np.argmin([abs(g - mle_by_name[target_name]) for g in grid]))
        init_nuis = np.asarray([mle_by_name[name] for name in nuisance], dtype=float)

        def _fit_grid_index(idx: int, start_vec: np.ndarray) -> tuple[float, np.ndarray]:
            fixed = {target_name: grid[idx]}
            if not nuisance:
                res = _residual_vec(np.asarray([], dtype=float), (), fixed)
                return float(np.sum(res ** 2)), start_vec
            fit = least_squares(
                lambda vec: _residual_vec(vec, nuisance, fixed),
                np.clip(start_vec, lb_nuis + 1e-6, ub_nuis - 1e-6),
                bounds=(lb_nuis, ub_nuis),
                method="trf",
                ftol=1e-5,
                xtol=1e-5,
                gtol=1e-5,
                max_nfev=max_nfev,
            )
            return float(np.sum(fit.fun ** 2)), fit.x

        center_chi2, center_vec = _fit_grid_index(best_start, init_nuis)
        raw_chi2[best_start] = center_chi2

        cur_vec = center_vec
        for idx in range(best_start - 1, -1, -1):
            val_chi2, cur_vec = _fit_grid_index(idx, cur_vec)
            raw_chi2[idx] = val_chi2

        cur_vec = center_vec
        for idx in range(best_start + 1, len(grid)):
            val_chi2, cur_vec = _fit_grid_index(idx, cur_vec)
            raw_chi2[idx] = val_chi2

        ref_chi2 = min(global_chi2, min(raw_chi2))
        delta_chi2 = [round(max(0.0, float(val - ref_chi2)), 6) for val in raw_chi2]
        mle_val = round(mle_by_name[target_name], 6)
        interp_grid = list(grid)
        interp_chi2 = list(delta_chi2)
        if grid[0] <= mle_val <= grid[-1] and global_chi2 <= min(raw_chi2):
            merged: dict[float, float] = {}
            for gx, gy in zip(grid, delta_chi2):
                merged[gx] = min(merged.get(gx, gy), gy)
            merged[mle_val] = 0.0
            ordered = sorted(merged.items())
            interp_grid = [pt[0] for pt in ordered]
            interp_chi2 = [pt[1] for pt in ordered]
        interp_min_idx = int(np.argmin(interp_chi2))
        ci_lower, ci_upper = _interpolate_ci_crossings(
            interp_grid, interp_chi2, interp_min_idx, CHI2_THRESHOLD_95_1DF
        )
        left_bounded = ci_lower is not None
        right_bounded = ci_upper is not None
        if left_bounded and right_bounded:
            status = "practically_identifiable_bounded"
            bounded_count += 1
        elif left_bounded or right_bounded:
            status = "one_sided_bounded"
            one_sided_count += 1
        else:
            status = "practically_unidentifiable_flat"
            unidentifiable_count += 1

        width = (ci_upper - ci_lower) if (ci_lower is not None and ci_upper is not None) else None
        rel_width = (width / max(nominal, 1e-12)) if width is not None else None
        profiles[target_name] = {
            "nominal_value": round(nominal, 6),
            "mle_estimate": round(mle_by_name[target_name], 6),
            "grid_values": grid,
            "delta_chi2": delta_chi2,
            "chi2_threshold_95": round(CHI2_THRESHOLD_95_1DF, 6),
            "max_delta_chi2": round(max(delta_chi2), 6),
            "left_bounded": left_bounded,
            "right_bounded": right_bounded,
            "ci95_lower": round(ci_lower, 6) if ci_lower is not None else None,
            "ci95_upper": round(ci_upper, 6) if ci_upper is not None else None,
            "ci95_width": round(width, 6) if width is not None else None,
            "relative_ci95_width": round(rel_width, 6) if rel_width is not None else None,
            "classification": status,
        }

    return {
        "design_id": design_id,
        "observables": list(observables),
        "observation_count": int(len(y_obs)),
        "noise_sd": float(noise_sd),
        "global_chi2": round(global_chi2, 6),
        "chi2_threshold_95_1df": round(CHI2_THRESHOLD_95_1DF, 6),
        "nuisance_parameters_optimized": list(all_free),
        "bounded_parameter_count": bounded_count,
        "one_sided_bounded_count": one_sided_count,
        "unidentifiable_flat_count": unidentifiable_count,
        "profiles": profiles,
    }


def profile_parameter_likelihood(
    *,
    design_id: str,
    initial: CoupledInitialState,
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    scenarios: tuple[tuple[str, AttenuationModifiers], ...],
    observables: tuple[str, ...],
    sample_fractions: tuple[float, ...],
    target_parameters: tuple[str, ...],
    nuisance_parameters: tuple[str, ...],
    noise_bank: dict[tuple[str, float, str], float],
    noise_sd: float = 0.015,
    relative_span: float = 0.50,
    grid_points: int = 9,
    duration: float = 10.0,
    dt: float = 0.05,
    max_output_points: int = 201,
    max_nfev: int = 60,
) -> dict[str, Any]:
    """Compute synthetic weighted least-squares profile likelihoods over target parameters."""
    _validate_profile_controls(
        noise_sd=noise_sd,
        relative_span=relative_span,
        grid_points=grid_points,
        max_nfev=max_nfev,
    )
    y_true = evaluate_stacked_vector(
        initial=initial,
        parameters=parameters,
        inputs=inputs,
        scenarios=scenarios,
        observables=observables,
        sample_fractions=sample_fractions,
        duration=duration,
        dt=dt,
        max_output_points=max_output_points,
    )
    y_obs = y_true + _slice_noise_vector(noise_bank, scenarios, observables, sample_fractions)
    return _solve_profile_likelihood(
        design_id=design_id,
        predict_fn=lambda params_obj: evaluate_stacked_vector(
            initial=initial,
            parameters=params_obj,
            inputs=inputs,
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


def compare_practical_identifiability_layers(
    *,
    initial: CoupledInitialState,
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    perturbation_scenarios: list[tuple[str, AttenuationModifiers]] | tuple[tuple[str, AttenuationModifiers], ...] | None = None,
    target_parameters: list[str] | tuple[str, ...] | None = None,
    nuisance_parameters: list[str] | tuple[str, ...] | None = None,
    sample_fractions: list[float] | tuple[float, ...] | None = None,
    noise_sd: float = 0.015,
    seed: int = 2026,
    relative_span: float = 0.50,
    grid_points: int = 9,
    duration: float = 10.0,
    dt: float = 0.05,
    max_output_points: int = 201,
    max_nfev: int = 60,
) -> dict[str, Any]:
    """Compare profile-likelihood boundedness between transcript-only and multi-layer readouts."""
    targets = validate_parameter_names(
        list(target_parameters) if target_parameters is not None else list(DEFAULT_PRACTICAL_TARGET_PARAMETERS)
    )
    nuisance = validate_parameter_names(
        list(nuisance_parameters) if nuisance_parameters is not None else list(DEFAULT_ANALYZED_PARAMETERS)
    )
    fracts = validate_sample_fractions(sample_fractions)
    scenarios = tuple(DEFAULT_PERTURBATION_SCENARIOS if perturbation_scenarios is None else perturbation_scenarios)
    noise_bank = _generate_matched_noise_bank(
        scenarios=scenarios,
        sample_fractions=fracts,
        noise_sd=noise_sd,
        seed=seed,
    )

    tx_profile = profile_parameter_likelihood(
        design_id="multi_perturbation_timecourse_transcript_proxies",
        initial=initial,
        parameters=parameters,
        inputs=inputs,
        scenarios=scenarios,
        observables=OBSERVATION_LAYERS["transcript_proxies_only"],
        sample_fractions=fracts,
        target_parameters=targets,
        nuisance_parameters=nuisance,
        noise_bank=noise_bank,
        noise_sd=noise_sd,
        relative_span=relative_span,
        grid_points=grid_points,
        duration=duration,
        dt=dt,
        max_output_points=max_output_points,
        max_nfev=max_nfev,
    )
    ml_profile = profile_parameter_likelihood(
        design_id="multi_perturbation_timecourse_multilayer_readouts",
        initial=initial,
        parameters=parameters,
        inputs=inputs,
        scenarios=scenarios,
        observables=OBSERVATION_LAYERS["multilayer_bioenergetic_proteostasis"],
        sample_fractions=fracts,
        target_parameters=targets,
        nuisance_parameters=nuisance,
        noise_bank=noise_bank,
        noise_sd=noise_sd,
        relative_span=relative_span,
        grid_points=grid_points,
        duration=duration,
        dt=dt,
        max_output_points=max_output_points,
        max_nfev=max_nfev,
    )

    newly_bounded: list[str] = []
    per_param_gain: dict[str, dict[str, Any]] = {}
    for pname in targets:
        tx_p = tx_profile["profiles"][pname]
        ml_p = ml_profile["profiles"][pname]
        became_bounded = (
            tx_p["classification"] != "practically_identifiable_bounded"
            and ml_p["classification"] == "practically_identifiable_bounded"
        )
        if became_bounded:
            newly_bounded.append(pname)
        width_ratio: float | None = None
        if tx_p["ci95_width"] is not None and ml_p["ci95_width"] and ml_p["ci95_width"] > 0:
            width_ratio = round(tx_p["ci95_width"] / ml_p["ci95_width"], 4)
        per_param_gain[pname] = {
            "transcript_only_classification": tx_p["classification"],
            "multilayer_classification": ml_p["classification"],
            "transcript_only_max_delta_chi2": tx_p["max_delta_chi2"],
            "multilayer_max_delta_chi2": ml_p["max_delta_chi2"],
            "newly_practically_identifiable": became_bounded,
            "ci95_width_narrowing_factor": width_ratio,
        }

    return {
        "schema": PRACTICAL_IDENTIFIABILITY_SCHEMA,
        "target_parameters": list(targets),
        "sample_fractions": list(fracts),
        "scenario_labels": [label for label, _ in scenarios],
        "noise_sd": float(noise_sd),
        "seed": int(seed),
        "relative_span": float(relative_span),
        "grid_points": int(grid_points),
        "designs": {
            "transcript_proxies_only": tx_profile,
            "multilayer_bioenergetic_proteostasis": ml_profile,
        },
        "comparative_summary": {
            "bounded_count_transcript_only": tx_profile["bounded_parameter_count"],
            "bounded_count_multilayer": ml_profile["bounded_parameter_count"],
            "newly_practically_identifiable_parameters": newly_bounded,
            "per_parameter_gain": per_param_gain,
        },
        "calibration_gate": {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": (
                "Synthetic profile likelihood quantifies practical uncertainty under assumed observation noise; "
                "real paired proteomic, translation, and bioenergetic Data Core measurements remain required."
            ),
        },
        "scientific_scope": {
            "parameter_calibration_performed": False,
            "biological_validation_claimed": False,
            "clinical_use_authorized": False,
            "simulated_outputs_are_not_measurements": True,
        },
    }


def rank_experimental_assay_designs(
    *,
    initial: CoupledInitialState,
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    base_layer: str = "transcript_proxies_only",
    perturbation_scenarios: list[tuple[str, AttenuationModifiers]] | tuple[tuple[str, AttenuationModifiers], ...] | None = None,
    parameter_names: list[str] | tuple[str, ...] | None = None,
    sample_fractions: list[float] | tuple[float, ...] | None = None,
    candidate_assays: dict[str, dict[str, Any]] | None = None,
    duration: float = 10.0,
    dt: float = 0.01,
    max_output_points: int = 201,
    rank_rtol: float = 1e-4,
) -> dict[str, Any]:
    """Rank incremental wet-lab readout assays by marginal FIM rank, D-optimality, and conditioning gain."""
    base_obs = resolve_observables(observation_layer=base_layer)
    resolved_params = validate_parameter_names(parameter_names)
    resolved_fracts = validate_sample_fractions(sample_fractions)
    scenarios = tuple(DEFAULT_PERTURBATION_SCENARIOS if perturbation_scenarios is None else perturbation_scenarios)
    assays = candidate_assays if candidate_assays is not None else CANDIDATE_LAB_ASSAYS

    baseline = analyze_identifiability_design(
        design_id=f"baseline_{base_layer}",
        initial=initial,
        parameters=parameters,
        inputs=inputs,
        scenarios=scenarios,
        observables=base_obs,
        sample_fractions=resolved_fracts,
        parameter_names=resolved_params,
        duration=duration,
        dt=dt,
        max_output_points=max_output_points,
        rank_rtol=rank_rtol,
    )
    base_rank = baseline["numerical_rank"]
    base_d_opt = baseline["log10_d_optimality"]
    base_cond = baseline["full_condition_number"]
    base_unident = {
        name
        for name, detail in baseline["parameter_summary"].items()
        if detail["classification"] != "identifiable_within_linearized_rank"
    }

    candidates: list[dict[str, Any]] = []
    for assay_id, spec in assays.items():
        added_obs = resolve_observables(observables=list(spec["observables"]))
        combined_obs = tuple(dict.fromkeys([*base_obs, *added_obs]))
        audit = analyze_identifiability_design(
            design_id=f"{base_layer}_plus_{assay_id}",
            initial=initial,
            parameters=parameters,
            inputs=inputs,
            scenarios=scenarios,
            observables=combined_obs,
            sample_fractions=resolved_fracts,
            parameter_names=resolved_params,
            duration=duration,
            dt=dt,
            max_output_points=max_output_points,
            rank_rtol=rank_rtol,
        )
        cand_unident = {
            name
            for name, detail in audit["parameter_summary"].items()
            if detail["classification"] != "identifiable_within_linearized_rank"
        }
        cand_cond = audit["full_condition_number"]
        cond_ratio = (
            round(base_cond / cand_cond, 4)
            if base_cond is not None and cand_cond is not None and cand_cond > 0
            else None
        )
        delta_d_opt = (
            round(audit["log10_d_optimality"] - base_d_opt, 6)
            if audit["log10_d_optimality"] is not None and base_d_opt is not None
            else None
        )
        candidates.append({
            "assay_id": assay_id,
            "description": spec.get("description", ""),
            "linked_medusa_modules": list(spec.get("linked_medusa_modules", ())),
            "added_observables": [obs for obs in added_obs if obs not in base_obs],
            "combined_observables": list(combined_obs),
            "observation_count": audit["observation_count"],
            "added_observation_count": audit["observation_count"] - baseline["observation_count"],
            "numerical_rank": audit["numerical_rank"],
            "nullspace_dimension": audit["nullspace_dimension"],
            "rank_gain": audit["numerical_rank"] - base_rank,
            "resolved_unidentifiable_parameters": sorted(base_unident - cand_unident),
            "remaining_unidentifiable_parameters": sorted(cand_unident),
            "effective_condition_number": audit["effective_condition_number"],
            "full_condition_number": cand_cond,
            "condition_number_reduction_factor": cond_ratio,
            "log10_d_optimality": audit["log10_d_optimality"],
            "delta_log10_d_optimality": delta_d_opt,
        })

    candidates.sort(
        key=lambda item: (
            -item["rank_gain"],
            item["nullspace_dimension"],
            -(item["condition_number_reduction_factor"] or 0.0),
            -(item["delta_log10_d_optimality"] if item["delta_log10_d_optimality"] is not None else -1e9),
            len(item["added_observables"]),
            item["assay_id"],
        )
    )
    for pos, item in enumerate(candidates, start=1):
        item["rank_position"] = pos

    return {
        "schema": ASSAY_DESIGN_RANKING_SCHEMA,
        "base_observation_layer": base_layer,
        "analyzed_parameters": list(resolved_params),
        "sample_fractions": list(resolved_fracts),
        "scenario_labels": [label for label, _ in scenarios],
        "baseline_summary": {
            "observables": list(base_obs),
            "observation_count": baseline["observation_count"],
            "numerical_rank": base_rank,
            "nullspace_dimension": baseline["nullspace_dimension"],
            "effective_condition_number": baseline["effective_condition_number"],
            "full_condition_number": base_cond,
            "log10_d_optimality": base_d_opt,
            "unidentifiable_parameters": sorted(base_unident),
        },
        "ranked_assays": candidates,
        "top_recommended_single_focus_assay": next(
            (item["assay_id"] for item in candidates if len(item["added_observables"]) <= 2),
            candidates[0]["assay_id"] if candidates else None,
        ),
        "calibration_gate": {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": (
                "Assay prioritization ranks in silico identifiability gains only; "
                "empirical calibration remains blocked until measured multi-layer datasets exist."
            ),
        },
        "scientific_scope": {
            "parameter_calibration_performed": False,
            "biological_validation_claimed": False,
            "clinical_use_authorized": False,
            "simulated_outputs_are_not_measurements": True,
        },
    }

