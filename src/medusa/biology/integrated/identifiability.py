"""Sensitivity, Fisher-Information identifiability, and perturbation-envelope analysis for coupled MQC-mtUPR-ISR."""

from __future__ import annotations

from bisect import bisect_left
from dataclasses import asdict, fields, replace
import math
from typing import Any

import numpy as np

from .coupled import (
    CoupledInitialState,
    CoupledInputs,
    CoupledParameters,
    STATE_NAMES,
    simulate_coupled,
)
from .perturbation import (
    AttenuationModifiers,
    PROBE_STATE_PROXIES,
    simulate_paired_attenuation_probe,
)

IDENTIFIABILITY_SCHEMA = "medusa.biology.coupled_identifiability_audit.v1"
SENSITIVITY_ENVELOPE_SCHEMA = "medusa.biology.coupled_sensitivity_envelope.v1"

ALL_PARAMETER_NAMES: tuple[str, ...] = tuple(f.name for f in fields(CoupledParameters))
ALL_OBSERVABLE_STATES: tuple[str, ...] = STATE_NAMES + ("total_mitochondrial_pool", "damaged_fraction")

OBSERVATION_LAYERS: dict[str, tuple[str, ...]] = {
    "transcript_proxies_only": (
        "isr_activity",
        "mtupr_program",
        "import_competence",
    ),
    "transcript_and_translation": (
        "isr_activity",
        "mtupr_program",
        "import_competence",
        "translation_brake",
    ),
    "multilayer_bioenergetic_proteostasis": (
        "isr_activity",
        "mtupr_program",
        "translation_brake",
        "import_competence",
        "proteotoxic_burden",
        "proteostasis_capacity",
        "damaged_fraction",
        "energy_capacity",
        "mitophagy_engagement",
    ),
}

DEFAULT_ANALYZED_PARAMETERS: tuple[str, ...] = (
    "stress_to_isr_coupling",
    "isr_activation_rate",
    "isr_deactivation_rate",
    "mtupr_activation_rate",
    "mtupr_deactivation_rate",
    "damage_to_import_coupling",
    "translation_activation_rate",
    "proteostasis_induction_rate",
    "damage_rate",
    "energy_damage_sensitivity",
    "mitophagy_activation_rate",
)

DEFAULT_PERTURBATION_SCENARIOS: tuple[tuple[str, AttenuationModifiers], ...] = (
    ("baseline_stress", AttenuationModifiers()),
    (
        "OMA1_KD_probe",
        AttenuationModifiers(
            stress_to_isr_scale=0.15,
            isr_activation_scale=0.25,
            mtupr_activation_scale=0.65,
            damage_to_import_scale=0.30,
        ),
    ),
    (
        "DELE1_KD_probe",
        AttenuationModifiers(
            stress_to_isr_scale=0.20,
            isr_activation_scale=0.25,
            mtupr_activation_scale=0.60,
            damage_to_import_scale=0.45,
        ),
    ),
    (
        "HRI_KD_probe",
        AttenuationModifiers(
            stress_to_isr_scale=0.25,
            isr_activation_scale=0.20,
            mtupr_activation_scale=0.70,
            damage_to_import_scale=0.85,
        ),
    ),
)


def validate_parameter_names(parameter_names: list[str] | tuple[str, ...] | None) -> tuple[str, ...]:
    names = tuple(DEFAULT_ANALYZED_PARAMETERS if parameter_names is None else parameter_names)
    if not names:
        raise ValueError("parameter_names must contain at least one parameter")
    if len(set(names)) != len(names):
        raise ValueError("parameter_names cannot contain duplicates")
    unknown = sorted(set(names) - set(ALL_PARAMETER_NAMES))
    if unknown:
        raise ValueError(f"unknown CoupledParameters field(s): {', '.join(unknown)}")
    return names


def resolve_observables(
    *,
    observation_layer: str | None = None,
    observables: list[str] | tuple[str, ...] | None = None,
) -> tuple[str, ...]:
    if observables is not None:
        resolved = tuple(observables)
    elif observation_layer is not None:
        if observation_layer not in OBSERVATION_LAYERS:
            raise ValueError(f"unsupported observation_layer: {observation_layer}")
        resolved = OBSERVATION_LAYERS[observation_layer]
    else:
        resolved = OBSERVATION_LAYERS["multilayer_bioenergetic_proteostasis"]
    if not resolved:
        raise ValueError("observables must contain at least one output state")
    if len(set(resolved)) != len(resolved):
        raise ValueError("observables cannot contain duplicates")
    unknown = sorted(set(resolved) - set(ALL_OBSERVABLE_STATES))
    if unknown:
        raise ValueError(f"unknown coupled observable state(s): {', '.join(unknown)}")
    return resolved


def validate_sample_fractions(sample_fractions: list[float] | tuple[float, ...] | None) -> tuple[float, ...]:
    fracts = tuple(sorted(set((0.25, 0.5, 1.0) if sample_fractions is None else sample_fractions)))
    if not fracts:
        raise ValueError("sample_fractions must contain at least one fraction in (0, 1]")
    for frac in fracts:
        if not math.isfinite(frac) or frac <= 0.0 or frac > 1.0:
            raise ValueError(f"sample fraction must be finite and within (0, 1]; got {frac}")
    return fracts


def _sample_observables_at_fractions(
    sim_result: dict[str, Any],
    observables: tuple[str, ...],
    sample_fractions: tuple[float, ...],
    duration: float,
) -> np.ndarray:
    trajectory = sim_result["trajectory"]
    times = [float(point["time"]) for point in trajectory]
    values: list[float] = []
    for frac in sample_fractions:
        if abs(frac - 1.0) <= 1e-12:
            point = trajectory[-1]
            values.extend(float(point[name]) for name in observables)
            continue
        target_time = float(frac) * float(duration)
        hi = bisect_left(times, target_time)
        if hi <= 0:
            point = trajectory[0]
            values.extend(float(point[name]) for name in observables)
        elif hi >= len(trajectory):
            point = trajectory[-1]
            values.extend(float(point[name]) for name in observables)
        elif abs(times[hi] - target_time) <= 1e-12:
            point = trajectory[hi]
            values.extend(float(point[name]) for name in observables)
        else:
            lo = hi - 1
            t0, t1 = times[lo], times[hi]
            alpha = (target_time - t0) / max(t1 - t0, 1e-15)
            p0, p1 = trajectory[lo], trajectory[hi]
            for name in observables:
                v0, v1 = float(p0[name]), float(p1[name])
                values.append(v0 + alpha * (v1 - v0))
    return np.asarray(values, dtype=float)


def evaluate_stacked_vector(
    *,
    initial: CoupledInitialState,
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    scenarios: tuple[tuple[str, AttenuationModifiers], ...],
    observables: tuple[str, ...],
    sample_fractions: tuple[float, ...],
    duration: float,
    dt: float,
    max_output_points: int,
) -> np.ndarray:
    """Simulate all scenarios and extract stacked observable readouts at requested fractions."""
    chunks: list[np.ndarray] = []
    for _, mods in scenarios:
        # Attenuated parameters scale coupled activation/coupling constants inside [0, 5].
        effective_params = replace(
            parameters,
            stress_to_isr_coupling=parameters.stress_to_isr_coupling * float(mods.stress_to_isr_scale),
            isr_activation_rate=parameters.isr_activation_rate * float(mods.isr_activation_scale),
            mtupr_activation_rate=parameters.mtupr_activation_rate * float(mods.mtupr_activation_scale),
            damage_to_import_coupling=parameters.damage_to_import_coupling * float(mods.damage_to_import_scale),
        )
        sim = simulate_coupled(
            initial,
            effective_params,
            inputs,
            duration=duration,
            dt=dt,
            max_output_points=max_output_points,
        )
        chunks.append(_sample_observables_at_fractions(sim, observables, sample_fractions, duration))
    return np.concatenate(chunks)


_evaluate_stacked_vector = evaluate_stacked_vector


def compute_sensitivity_jacobian(
    *,
    initial: CoupledInitialState,
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    scenarios: tuple[tuple[str, AttenuationModifiers], ...],
    observables: tuple[str, ...],
    sample_fractions: tuple[float, ...],
    parameter_names: tuple[str, ...],
    duration: float = 10.0,
    dt: float = 0.01,
    max_output_points: int = 201,
    epsilon: float = 1e-3,
) -> tuple[np.ndarray, list[str], np.ndarray]:
    """Compute dimensionless parameter-scaled finite-difference sensitivity matrix S (M x P)."""
    if not scenarios:
        raise ValueError("at least one perturbation scenario is required")
    if not (1e-5 <= epsilon <= 0.05):
        raise ValueError("epsilon must lie within [1e-5, 0.05]")

    labels = [
        f"{scen_label}@{frac:g}:{obs}"
        for scen_label, _ in scenarios
        for frac in sample_fractions
        for obs in observables
    ]
    nominal_vec = _evaluate_stacked_vector(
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
    jacobian = np.zeros((len(labels), len(parameter_names)), dtype=float)
    for col_idx, name in enumerate(parameter_names):
        nominal_val = float(getattr(parameters, name))
        scale = max(abs(nominal_val), 1e-2)
        step = epsilon * scale
        low_val = nominal_val - step
        high_val = nominal_val + step

        if low_val >= 0.0 and high_val <= 5.0:
            y_plus = _evaluate_stacked_vector(
                initial=initial,
                parameters=replace(parameters, **{name: high_val}),
                inputs=inputs,
                scenarios=scenarios,
                observables=observables,
                sample_fractions=sample_fractions,
                duration=duration,
                dt=dt,
                max_output_points=max_output_points,
            )
            y_minus = _evaluate_stacked_vector(
                initial=initial,
                parameters=replace(parameters, **{name: low_val}),
                inputs=inputs,
                scenarios=scenarios,
                observables=observables,
                sample_fractions=sample_fractions,
                duration=duration,
                dt=dt,
                max_output_points=max_output_points,
            )
            deriv = (y_plus - y_minus) / (2.0 * step)
        elif high_val <= 5.0:
            y_plus = _evaluate_stacked_vector(
                initial=initial,
                parameters=replace(parameters, **{name: high_val}),
                inputs=inputs,
                scenarios=scenarios,
                observables=observables,
                sample_fractions=sample_fractions,
                duration=duration,
                dt=dt,
                max_output_points=max_output_points,
            )
            deriv = (y_plus - nominal_vec) / step
        else:
            y_minus = _evaluate_stacked_vector(
                initial=initial,
                parameters=replace(parameters, **{name: low_val}),
                inputs=inputs,
                scenarios=scenarios,
                observables=observables,
                sample_fractions=sample_fractions,
                duration=duration,
                dt=dt,
                max_output_points=max_output_points,
            )
            deriv = (nominal_vec - y_minus) / step
        jacobian[:, col_idx] = scale * deriv
    return jacobian, labels, nominal_vec


def _summarize_jacobian_svd(
    *,
    design_id: str,
    jacobian: np.ndarray,
    obs_count: int,
    observables: tuple[str, ...],
    sample_fractions: tuple[float, ...],
    scenarios: tuple[tuple[str, AttenuationModifiers], ...],
    parameters: CoupledParameters,
    parameter_names: tuple[str, ...],
    rank_rtol: float,
) -> dict[str, Any]:
    """Summarize SVD spectrum, D-optimality, collinearity, and per-parameter identifiability."""
    fisher = jacobian.T @ jacobian
    # full_matrices=True guarantees Vt includes the exact (P - M) nullspace when M < P.
    _, svals, vt = np.linalg.svd(jacobian, full_matrices=True)
    p_count = len(parameter_names)
    m_count = int(obs_count)
    sigma_max = float(svals[0]) if len(svals) else 0.0
    threshold = rank_rtol * sigma_max
    rank = int(np.sum(svals > threshold)) if sigma_max > 0.0 else 0
    nullspace_dim = p_count - rank
    eff_cond = float(sigma_max / svals[rank - 1]) if rank >= 1 and svals[rank - 1] > 0 else None
    full_cond = float(sigma_max / svals[-1]) if len(svals) == p_count and svals[-1] > 1e-15 else None
    log10_d_opt = (
        float(np.sum(np.log10(np.maximum(svals[:rank] ** 2, 1e-30))))
        if rank >= 1
        else None
    )

    norms = np.linalg.norm(jacobian, axis=0)
    collinear_pairs: list[dict[str, Any]] = []
    for i in range(p_count):
        if norms[i] <= 1e-12:
            continue
        for j in range(i + 1, p_count):
            if norms[j] <= 1e-12:
                continue
            cos_sim = abs(float(np.dot(jacobian[:, i], jacobian[:, j]))) / float(norms[i] * norms[j])
            collinear_pairs.append({
                "parameter_a": parameter_names[i],
                "parameter_b": parameter_names[j],
                "abs_cosine_collinearity": round(cos_sim, 6),
            })
    collinear_pairs.sort(key=lambda item: item["abs_cosine_collinearity"], reverse=True)
    high_collinearity = [
        item for idx, item in enumerate(collinear_pairs)
        if item["abs_cosine_collinearity"] >= 0.85 or idx < 5
    ][:8]

    param_summary: dict[str, dict[str, Any]] = {}
    for j, name in enumerate(parameter_names):
        l2_norm = float(norms[j])
        ident_frac = float(np.sum(vt[:rank, j] ** 2)) if rank > 0 else 0.0
        null_frac = float(np.sum(vt[rank:, j] ** 2)) if nullspace_dim > 0 else 0.0
        if l2_norm <= 1e-10:
            classification = "unobservable_in_design"
        elif null_frac >= 0.25:
            classification = "unidentifiable_or_sloppy_subspace"
        else:
            classification = "identifiable_within_linearized_rank"
        param_summary[name] = {
            "nominal_value": round(float(getattr(parameters, name)), 6),
            "sensitivity_l2_norm": round(l2_norm, 6),
            "fim_diagonal": round(float(fisher[j, j]), 6),
            "identifiable_subspace_fraction": round(ident_frac, 6),
            "nullspace_fraction": round(null_frac, 6),
            "classification": classification,
        }

    return {
        "design_id": design_id,
        "observation_count": m_count,
        "parameter_count": p_count,
        "observables": list(observables),
        "sample_fractions": list(sample_fractions),
        "scenario_labels": [label for label, _ in scenarios],
        "singular_values": [round(float(val), 8) for val in svals],
        "rank_rtol": rank_rtol,
        "numerical_rank": rank,
        "nullspace_dimension": nullspace_dim,
        "effective_condition_number": round(eff_cond, 6) if eff_cond is not None else None,
        "full_condition_number": round(full_cond, 6) if full_cond is not None else None,
        "log10_d_optimality": round(log10_d_opt, 6) if log10_d_opt is not None else None,
        "rank_deficient": rank < p_count,
        "top_collinear_pairs": high_collinearity,
        "parameter_summary": param_summary,
    }


def analyze_identifiability_design(
    *,
    design_id: str,
    initial: CoupledInitialState,
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    scenarios: tuple[tuple[str, AttenuationModifiers], ...],
    observables: tuple[str, ...],
    sample_fractions: tuple[float, ...],
    parameter_names: tuple[str, ...],
    duration: float = 10.0,
    dt: float = 0.01,
    max_output_points: int = 201,
    rank_rtol: float = 1e-4,
) -> dict[str, Any]:
    """Compute SVD/FIM identifiability spectrum, nullspace loadings, and collinear pairs."""
    if not (1e-8 <= rank_rtol <= 1e-1):
        raise ValueError("rank_rtol must lie within [1e-8, 1e-1]")
    jacobian, obs_labels, _ = compute_sensitivity_jacobian(
        initial=initial,
        parameters=parameters,
        inputs=inputs,
        scenarios=scenarios,
        observables=observables,
        sample_fractions=sample_fractions,
        parameter_names=parameter_names,
        duration=duration,
        dt=dt,
        max_output_points=max_output_points,
    )
    return _summarize_jacobian_svd(
        design_id=design_id,
        jacobian=jacobian,
        obs_count=len(obs_labels),
        observables=observables,
        sample_fractions=sample_fractions,
        scenarios=scenarios,
        parameters=parameters,
        parameter_names=parameter_names,
        rank_rtol=rank_rtol,
    )


def compare_observation_identifiability(
    *,
    initial: CoupledInitialState,
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    perturbation_scenarios: list[tuple[str, AttenuationModifiers]] | tuple[tuple[str, AttenuationModifiers], ...] | None = None,
    parameter_names: list[str] | tuple[str, ...] | None = None,
    sample_fractions: list[float] | tuple[float, ...] | None = None,
    duration: float = 10.0,
    dt: float = 0.01,
    max_output_points: int = 201,
    rank_rtol: float = 1e-4,
) -> dict[str, Any]:
    """Compare single-layer transcript identifiability vs multi-perturbation & multi-layer designs."""
    resolved_params = validate_parameter_names(parameter_names)
    resolved_fracts = validate_sample_fractions(sample_fractions)
    scenarios = tuple(DEFAULT_PERTURBATION_SCENARIOS if perturbation_scenarios is None else perturbation_scenarios)
    baseline_only = (scenarios[0],)

    endpoint_tx = analyze_identifiability_design(
        design_id="single_condition_endpoint_transcript_proxies",
        initial=initial,
        parameters=parameters,
        inputs=inputs,
        scenarios=baseline_only,
        observables=OBSERVATION_LAYERS["transcript_proxies_only"],
        sample_fractions=(1.0,),
        parameter_names=resolved_params,
        duration=duration,
        dt=dt,
        max_output_points=max_output_points,
        rank_rtol=rank_rtol,
    )
    multi_tx = analyze_identifiability_design(
        design_id="multi_perturbation_timecourse_transcript_proxies",
        initial=initial,
        parameters=parameters,
        inputs=inputs,
        scenarios=scenarios,
        observables=OBSERVATION_LAYERS["transcript_proxies_only"],
        sample_fractions=resolved_fracts,
        parameter_names=resolved_params,
        duration=duration,
        dt=dt,
        max_output_points=max_output_points,
        rank_rtol=rank_rtol,
    )
    multilayer = analyze_identifiability_design(
        design_id="multi_perturbation_timecourse_multilayer_readouts",
        initial=initial,
        parameters=parameters,
        inputs=inputs,
        scenarios=scenarios,
        observables=OBSERVATION_LAYERS["multilayer_bioenergetic_proteostasis"],
        sample_fractions=resolved_fracts,
        parameter_names=resolved_params,
        duration=duration,
        dt=dt,
        max_output_points=max_output_points,
        rank_rtol=rank_rtol,
    )

    tx_cond = multi_tx["full_condition_number"]
    ml_cond = multilayer["full_condition_number"]
    cond_reduction = (
        round(tx_cond / ml_cond, 4)
        if tx_cond is not None and ml_cond is not None and ml_cond > 0
        else None
    )

    unidentifiable_in_tx = [
        name
        for name, detail in multi_tx["parameter_summary"].items()
        if detail["classification"] != "identifiable_within_linearized_rank"
    ]

    return {
        "schema": IDENTIFIABILITY_SCHEMA,
        "parameter_count": len(resolved_params),
        "analyzed_parameters": list(resolved_params),
        "designs": {
            "single_condition_endpoint_transcript_proxies": endpoint_tx,
            "multi_perturbation_timecourse_transcript_proxies": multi_tx,
            "multi_perturbation_timecourse_multilayer_readouts": multilayer,
        },
        "comparative_summary": {
            "rank_by_design": {
                "single_condition_endpoint_transcript_proxies": endpoint_tx["numerical_rank"],
                "multi_perturbation_timecourse_transcript_proxies": multi_tx["numerical_rank"],
                "multi_perturbation_timecourse_multilayer_readouts": multilayer["numerical_rank"],
            },
            "rank_gain_from_perturbations_and_timecourse": (
                multi_tx["numerical_rank"] - endpoint_tx["numerical_rank"]
            ),
            "rank_gain_from_multilayer_readouts": (
                multilayer["numerical_rank"] - multi_tx["numerical_rank"]
            ),
            "condition_number_reduction_tx_to_multilayer": cond_reduction,
            "transcript_endpoint_rank_deficient": endpoint_tx["rank_deficient"],
            "transcript_multi_perturbation_rank_deficient": multi_tx["rank_deficient"],
            "multilayer_rank_deficient": multilayer["rank_deficient"],
            "sloppy_or_unobservable_under_transcript_only": unidentifiable_in_tx,
        },
        "calibration_gate": {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": (
                "Linearized Fisher Information rank analysis is an in silico identifiability diagnostic only; "
                "paired proteomic, translation, and bioenergetic Data Core measurements remain required before any calibration."
            ),
        },
        "scientific_scope": {
            "parameter_calibration_performed": False,
            "biological_validation_claimed": False,
            "clinical_use_authorized": False,
            "simulated_outputs_are_not_measurements": True,
        },
    }


def evaluate_sensitivity_envelope(
    *,
    initial: CoupledInitialState,
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    modifiers: AttenuationModifiers,
    relative_spread: float = 0.20,
    sample_count: int = 24,
    seed: int = 2026,
    target_parameters: list[str] | tuple[str, ...] | None = None,
    duration: float = 10.0,
    dt: float = 0.01,
    max_output_points: int = 201,
) -> dict[str, Any]:
    """Sample bounded parameter neighborhoods to assess directional stability of attenuation deltas."""
    if not math.isfinite(relative_spread) or relative_spread <= 0.0 or relative_spread > 0.75:
        raise ValueError("relative_spread must be finite and within (0, 0.75]")
    if not 4 <= sample_count <= 200:
        raise ValueError("sample_count must be within [4, 200]")
    if not 0 <= seed <= 2**32 - 1:
        raise ValueError("seed must be within uint32 range")
    resolved_targets = validate_parameter_names(target_parameters)

    nominal_probe = simulate_paired_attenuation_probe(
        initial=initial,
        parameters=parameters,
        inputs=inputs,
        modifiers=modifiers,
        duration=duration,
        dt=dt,
        max_output_points=max_output_points,
    )
    nominal_deltas = nominal_probe["attenuation_summary"]["state_deltas"]

    rng = np.random.default_rng(seed)
    multipliers = rng.uniform(
        1.0 - relative_spread,
        1.0 + relative_spread,
        size=(sample_count, len(resolved_targets)),
    )

    deltas_by_proxy: dict[str, list[float]] = {proxy: [] for proxy in PROBE_STATE_PROXIES}
    converged = 0
    failed = 0
    for row_mults in multipliers:
        updates = {
            name: min(5.0, max(0.0, float(getattr(parameters, name)) * float(mult)))
            for name, mult in zip(resolved_targets, row_mults)
        }
        sampled_params = replace(parameters, **updates)
        try:
            probe = simulate_paired_attenuation_probe(
                initial=initial,
                parameters=sampled_params,
                inputs=inputs,
                modifiers=modifiers,
                duration=duration,
                dt=dt,
                max_output_points=max_output_points,
            )
        except ArithmeticError:
            failed += 1
            continue
        converged += 1
        state_deltas = probe["attenuation_summary"]["state_deltas"]
        for proxy in PROBE_STATE_PROXIES:
            if proxy in state_deltas:
                deltas_by_proxy[proxy].append(float(state_deltas[proxy]["delta"]))

    if converged < 2:
        raise ArithmeticError("fewer than 2 parameter envelope draws completed numerically")

    proxy_summaries: dict[str, dict[str, Any]] = {}
    for proxy in PROBE_STATE_PROXIES:
        arr = np.asarray(deltas_by_proxy[proxy], dtype=float)
        neg_frac = float(np.mean(arr < -1e-9))
        pos_frac = float(np.mean(arr > 1e-9))
        nom = float(nominal_deltas[proxy]["delta"]) if proxy in nominal_deltas else float(np.median(arr))
        if neg_frac >= 0.9999:
            dominant = "consistently_negative"
        elif pos_frac >= 0.9999:
            dominant = "consistently_positive"
        elif max(neg_frac, pos_frac) >= 0.9:
            dominant = "predominantly_negative" if neg_frac >= pos_frac else "predominantly_positive"
        else:
            dominant = "mixed_or_near_zero"
        proxy_summaries[proxy] = {
            "nominal_delta": round(nom, 8),
            "mean_delta": round(float(np.mean(arr)), 8),
            "median_delta": round(float(np.median(arr)), 8),
            "q05_delta": round(float(np.quantile(arr, 0.05)), 8),
            "q95_delta": round(float(np.quantile(arr, 0.95)), 8),
            "min_delta": round(float(np.min(arr)), 8),
            "max_delta": round(float(np.max(arr)), 8),
            "negative_delta_fraction": round(neg_frac, 4),
            "positive_delta_fraction": round(pos_frac, 4),
            "dominant_sign_stability": round(max(neg_frac, pos_frac), 4),
            "sign_invariant_under_envelope": max(neg_frac, pos_frac) >= 0.9999,
            "direction_classification": dominant,
        }

    return {
        "schema": SENSITIVITY_ENVELOPE_SCHEMA,
        "relative_spread": relative_spread,
        "sample_count_requested": sample_count,
        "sample_count_converged": converged,
        "sample_count_failed": failed,
        "seed": seed,
        "target_parameters": list(resolved_targets),
        "modifiers": asdict(modifiers),
        "proxy_envelopes": proxy_summaries,
        "scientific_scope": {
            "parameter_calibration_performed": False,
            "biological_validation_claimed": False,
            "clinical_use_authorized": False,
            "simulated_outputs_are_not_measurements": True,
        },
    }
