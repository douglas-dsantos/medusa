"""Minimal wet-lab budget search and perturbation-mode discriminability for coupled MQC-mtUPR-ISR."""
from __future__ import annotations

from dataclasses import fields, replace
import itertools
import math
from typing import Any

import numpy as np

from .coupled import CoupledInitialState, CoupledInputs, CoupledParameters
from .design_optimizer import (
    ATOMIC_ASSAY_IDS,
    DEFAULT_EARLY_KINETIC_FRACTIONS,
    DEFAULT_OPTIMIZED_STRESS_LEVELS,
    _analyze_multi_stress_fim,
    _evaluate_multi_stress_vector,
    _generate_multi_stress_unit_noise,
    _profile_multi_stress_protocol,
    validate_stress_levels,
)
from .identifiability import (
    DEFAULT_ANALYZED_PARAMETERS,
    DEFAULT_PERTURBATION_SCENARIOS,
    OBSERVATION_LAYERS,
    resolve_observables,
    validate_parameter_names,
    validate_sample_fractions,
)
from .perturbation import AttenuationModifiers
from .practical_identifiability import (
    CANDIDATE_LAB_ASSAYS,
    DEFAULT_PRACTICAL_TARGET_PARAMETERS,
    _validate_profile_controls,
)

MINIMAL_BUDGET_SCHEMA = "medusa.biology.coupled_minimal_assay_budget.v1"
PERTURBATION_DISCRIMINATION_SCHEMA = "medusa.biology.coupled_perturbation_mode_discrimination.v1"

DEFAULT_SPARSE_TIMEPOINT_SCHEDULES: tuple[tuple[float, ...], ...] = (
    (0.15, 1.0),
    (0.15, 0.50, 1.0),
    DEFAULT_EARLY_KINETIC_FRACTIONS,
)

DEFAULT_DISCRIMINATION_MODES: tuple[dict[str, Any], ...] = (
    {
        "label": "oma1_kd_probe",
        "description": "Strong upstream stress-to-ISR attenuation + import protection (OMA1 KD-like).",
        "modifiers": {
            "stress_to_isr_scale": 0.15,
            "isr_activation_scale": 0.25,
            "mtupr_activation_scale": 0.65,
            "damage_to_import_scale": 0.30,
        },
        "initial_overrides": {},
    },
    {
        "label": "dele1_kd_stress_only_probe",
        "description": "Moderately attenuated OMA1-DELE1 relay without unstressed basal state shift.",
        "modifiers": {
            "stress_to_isr_scale": 0.20,
            "isr_activation_scale": 0.25,
            "mtupr_activation_scale": 0.60,
            "damage_to_import_scale": 0.45,
        },
        "initial_overrides": {},
    },
    {
        "label": "dele1_kd_basal_preshifted_probe",
        "description": "DELE1 relay attenuation combined with basal unstressed mitochondrial/proteostasis pre-shift.",
        "modifiers": {
            "stress_to_isr_scale": 0.20,
            "isr_activation_scale": 0.25,
            "mtupr_activation_scale": 0.60,
            "damage_to_import_scale": 0.45,
        },
        "initial_overrides": {
            "damaged_pool": 0.35,
            "energy_capacity": 0.68,
            "proteotoxic_burden": 0.28,
            "isr_activity": 0.22,
            "mtupr_program": 0.22,
        },
    },
    {
        "label": "hri_kd_probe",
        "description": "Downstream eIF2alpha kinase attenuation preserving upstream import impairment coupling.",
        "modifiers": {
            "stress_to_isr_scale": 0.25,
            "isr_activation_scale": 0.20,
            "mtupr_activation_scale": 0.70,
            "damage_to_import_scale": 0.85,
        },
        "initial_overrides": {},
    },
    {
        "label": "mtupr_selective_attenuation",
        "description": "Selective mtUPR transcriptional branch attenuation preserving canonical ISR activation.",
        "modifiers": {
            "stress_to_isr_scale": 1.0,
            "isr_activation_scale": 1.0,
            "mtupr_activation_scale": 0.35,
            "damage_to_import_scale": 1.0,
        },
        "initial_overrides": {},
    },
)

_INITIAL_STATE_FIELDS = frozenset(f.name for f in fields(CoupledInitialState))


def _observables_for_assay_subset(base_obs: tuple[str, ...], assay_ids: tuple[str, ...]) -> tuple[str, ...]:
    merged: list[str] = list(base_obs)
    for aid in assay_ids:
        for obs in CANDIDATE_LAB_ASSAYS[aid]["observables"]:
            if obs not in merged:
                merged.append(obs)
    return tuple(merged)


def _validate_candidate_assays(
    candidate_assay_ids: list[str] | tuple[str, ...] | None,
    base_obs: tuple[str, ...],
) -> tuple[str, ...]:
    raw = ATOMIC_ASSAY_IDS if candidate_assay_ids is None else tuple(candidate_assay_ids)
    if not raw:
        raise ValueError("candidate_assay_ids cannot be empty")
    seen: set[str] = set()
    ordered: list[str] = []
    for aid in raw:
        if aid not in CANDIDATE_LAB_ASSAYS:
            raise ValueError(f"Unknown candidate assay_id: {aid}")
        if aid in seen:
            raise ValueError(f"Duplicate candidate assay_id: {aid}")
        seen.add(aid)
        if any(obs not in base_obs for obs in CANDIDATE_LAB_ASSAYS[aid]["observables"]):
            ordered.append(aid)
    if not ordered:
        raise ValueError("No candidate assays add observables beyond the base observation layer")
    return tuple(ordered)


def _validate_timepoint_schedules(
    timepoint_schedules: list[list[float]] | tuple[tuple[float, ...], ...] | None,
) -> tuple[tuple[float, ...], ...]:
    raw = DEFAULT_SPARSE_TIMEPOINT_SCHEDULES if timepoint_schedules is None else tuple(timepoint_schedules)
    if not raw or len(raw) > 6:
        raise ValueError("timepoint_schedules must contain between 1 and 6 schedules")
    normalized: list[tuple[float, ...]] = []
    seen: set[tuple[float, ...]] = set()
    for sched in raw:
        fracts = validate_sample_fractions(list(sched))
        if fracts in seen:
            raise ValueError(f"Duplicate timepoint schedule: {list(fracts)}")
        seen.add(fracts)
        normalized.append(fracts)
    normalized.sort(key=lambda s: (len(s), s))
    return tuple(normalized)


def _compact_profile_summary(
    *,
    subset_id: str,
    assay_ids: tuple[str, ...],
    observables: tuple[str, ...],
    profile_result: dict[str, Any],
    fim_summary: dict[str, Any] | None,
    stress_levels: tuple[float, ...],
    scenarios: tuple[tuple[str, AttenuationModifiers], ...],
    sample_fractions: tuple[float, ...],
) -> dict[str, Any]:
    targets = list(profile_result["profiles"])
    missing = [
        p for p in targets
        if profile_result["profiles"][p]["classification"] != "practically_identifiable_bounded"
    ]
    rel_widths = [
        profile_result["profiles"][p]["relative_ci95_width"]
        for p in targets
        if profile_result["profiles"][p]["relative_ci95_width"] is not None
    ]
    scalar_obs = len(stress_levels) * len(scenarios) * len(sample_fractions) * len(observables)
    return {
        "subset_id": subset_id,
        "assay_ids": list(assay_ids),
        "assay_count": len(assay_ids),
        "observables": list(observables),
        "observable_count": len(observables),
        "timepoint_count": len(sample_fractions),
        "sample_fractions": list(sample_fractions),
        "scalar_observation_count": scalar_obs,
        "bounded_parameter_count": profile_result["bounded_parameter_count"],
        "target_parameter_count": len(targets),
        "all_targets_bounded": profile_result["bounded_parameter_count"] == len(targets),
        "unbounded_parameters": missing,
        "mean_relative_ci95_width": round(float(np.mean(rel_widths)), 6) if rel_widths else None,
        "fim_numerical_rank": fim_summary["numerical_rank"] if fim_summary else None,
        "fim_nullspace_dimension": fim_summary["nullspace_dimension"] if fim_summary else None,
        "fim_condition_number": fim_summary["full_condition_number"] if fim_summary else None,
        "fim_log10_d_optimality": fim_summary["log10_d_optimality"] if fim_summary else None,
        "per_parameter": {
            p: {
                "classification": profile_result["profiles"][p]["classification"],
                "max_delta_chi2": profile_result["profiles"][p]["max_delta_chi2"],
                "relative_ci95_width": profile_result["profiles"][p]["relative_ci95_width"],
            }
            for p in targets
        },
    }


def evaluate_minimal_assay_budget(
    *,
    initial: CoupledInitialState,
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    base_layer: str = "transcript_proxies_only",
    stress_levels: list[float] | tuple[float, ...] | None = None,
    perturbation_scenarios: list[tuple[str, AttenuationModifiers]] | tuple[tuple[str, AttenuationModifiers], ...] | None = None,
    target_parameters: list[str] | tuple[str, ...] | None = None,
    nuisance_parameters: list[str] | tuple[str, ...] | None = None,
    candidate_assay_ids: list[str] | tuple[str, ...] | None = None,
    timepoint_schedules: list[list[float]] | tuple[tuple[float, ...], ...] | None = None,
    noise_sd: float = 0.015,
    seed: int = 2026,
    relative_span: float = 0.65,
    grid_points: int = 7,
    duration: float = 10.0,
    dt: float = 0.05,
    max_output_points: int = 201,
    max_nfev: int = 30,
    rank_rtol: float = 1e-4,
    evaluate_k1_profiles: bool = True,
    max_pair_profiles: int = 2,
) -> dict[str, Any]:
    """Identify the smallest atomic wet-lab assay subset and sparsest timepoints achieving full target boundedness."""
    _validate_profile_controls(
        noise_sd=noise_sd,
        relative_span=relative_span,
        grid_points=grid_points,
        max_nfev=max_nfev,
    )
    if not (1e-8 <= rank_rtol <= 1e-1):
        raise ValueError("rank_rtol must lie within [1e-8, 1e-1]")
    if max_pair_profiles < 1 or max_pair_profiles > 10:
        raise ValueError("max_pair_profiles must lie within [1, 10]")

    base_obs = resolve_observables(observation_layer=base_layer)
    targets = validate_parameter_names(
        list(target_parameters) if target_parameters is not None else list(DEFAULT_PRACTICAL_TARGET_PARAMETERS)
    )
    nuisance = validate_parameter_names(
        list(nuisance_parameters) if nuisance_parameters is not None else list(DEFAULT_ANALYZED_PARAMETERS)
    )
    doses = validate_stress_levels(stress_levels, default=DEFAULT_OPTIMIZED_STRESS_LEVELS)
    scenarios = tuple(DEFAULT_PERTURBATION_SCENARIOS if perturbation_scenarios is None else perturbation_scenarios)
    assays = _validate_candidate_assays(candidate_assay_ids, base_obs)
    schedules = _validate_timepoint_schedules(timepoint_schedules)
    ref_fracts = max(schedules, key=len)
    all_fracts = tuple(sorted({f for sched in schedules for f in sched}))

    unit_noise_bank = _generate_multi_stress_unit_noise(
        stress_levels=doses,
        scenarios=scenarios,
        sample_fractions=all_fracts,
        seed=seed,
    )

    def _fim_for(subset_id: str, obs: tuple[str, ...], fracts: tuple[float, ...]) -> dict[str, Any]:
        return _analyze_multi_stress_fim(
            design_id=subset_id,
            initial=initial,
            parameters=parameters,
            inputs=inputs,
            stress_levels=doses,
            scenarios=scenarios,
            observables=obs,
            sample_fractions=fracts,
            parameter_names=targets,
            duration=duration,
            dt=min(dt, 0.05),
            max_output_points=max_output_points,
            rank_rtol=rank_rtol,
        )

    def _run_subset(subset_id: str, assay_tuple: tuple[str, ...], obs: tuple[str, ...], fracts: tuple[float, ...], fim: dict[str, Any] | None) -> dict[str, Any]:
        prof = _profile_multi_stress_protocol(
            design_id=subset_id,
            initial=initial,
            parameters=parameters,
            inputs=inputs,
            stress_levels=doses,
            scenarios=scenarios,
            observables=obs,
            sample_fractions=fracts,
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
        return _compact_profile_summary(
            subset_id=subset_id,
            assay_ids=assay_tuple,
            observables=obs,
            profile_result=prof,
            fim_summary=fim,
            stress_levels=doses,
            scenarios=scenarios,
            sample_fractions=fracts,
        )

    # 1) Linearized FIM screen across k=0, k=1, and k=2 combinations
    fim_screen: dict[str, dict[str, Any]] = {}
    base_fim = _fim_for("k0_base_layer", base_obs, ref_fracts)
    fim_screen["k0_base_layer"] = base_fim

    k1_candidates: list[tuple[tuple[int, float, float, str], tuple[str, ...], tuple[str, ...], dict[str, Any]]] = []
    for aid in assays:
        combo = (aid,)
        obs = _observables_for_assay_subset(base_obs, combo)
        fim = _fim_for(f"k1_{aid}", obs, ref_fracts)
        cond = fim["full_condition_number"] if fim["full_condition_number"] is not None else 1e12
        d_opt = fim["log10_d_optimality"] if fim["log10_d_optimality"] is not None else -1e9
        k1_candidates.append(((fim["nullspace_dimension"], float(cond), -float(d_opt), aid), combo, obs, fim))
    k1_candidates.sort(key=lambda item: item[0])

    k2_candidates: list[tuple[tuple[int, float, float, str], tuple[str, ...], tuple[str, ...], dict[str, Any]]] = []
    for combo in itertools.combinations(assays, 2):
        obs = _observables_for_assay_subset(base_obs, combo)
        sid = "k2_" + "+".join(combo)
        fim = _fim_for(sid, obs, ref_fracts)
        cond = fim["full_condition_number"] if fim["full_condition_number"] is not None else 1e12
        d_opt = fim["log10_d_optimality"] if fim["log10_d_optimality"] is not None else -1e9
        k2_candidates.append(((fim["nullspace_dimension"], float(cond), -float(d_opt), sid), combo, obs, fim))
    k2_candidates.sort(key=lambda item: item[0])

    # 2) Practical profile likelihood verification starting from k=0, k=1, then top k=2
    evaluated_subsets: list[dict[str, Any]] = []
    base_summary = _run_subset("k0_base_layer", (), base_obs, ref_fracts, base_fim)
    evaluated_subsets.append(base_summary)

    winning_subset: dict[str, Any] | None = base_summary if base_summary["all_targets_bounded"] else None

    k1_limit = len(k1_candidates) if evaluate_k1_profiles else min(1, len(k1_candidates))
    for _, combo, obs, fim in k1_candidates[:k1_limit]:
        res = _run_subset(f"k1_{combo[0]}", combo, obs, ref_fracts, fim)
        evaluated_subsets.append(res)
        if res["all_targets_bounded"] and (
            winning_subset is None or res["observable_count"] < winning_subset["observable_count"]
        ):
            winning_subset = res

    if winning_subset is None and k2_candidates:
        for idx, (_, combo, obs, fim) in enumerate(k2_candidates):
            if idx >= max_pair_profiles and winning_subset is not None:
                break
            sid = "k2_" + "+".join(combo)
            res = _run_subset(sid, combo, obs, ref_fracts, fim)
            evaluated_subsets.append(res)
            if res["all_targets_bounded"] and winning_subset is None:
                winning_subset = res
            if winning_subset is not None and idx + 1 >= min(max_pair_profiles, 2):
                break

    if winning_subset is None and len(assays) >= 3:
        best_k3 = tuple(assays[:3])
        obs_k3 = _observables_for_assay_subset(base_obs, best_k3)
        fim_k3 = _fim_for("k3_fallback", obs_k3, ref_fracts)
        res_k3 = _run_subset("k3_" + "+".join(best_k3), best_k3, obs_k3, ref_fracts, fim_k3)
        evaluated_subsets.append(res_k3)
        if res_k3["all_targets_bounded"]:
            winning_subset = res_k3

    # Full multilayer reference on ref_fracts for comparison
    full_ml_obs = OBSERVATION_LAYERS["multilayer_bioenergetic_proteostasis"]
    full_ml_fim = _fim_for("full_multilayer_ref", full_ml_obs, ref_fracts)
    full_ml_summary = _run_subset("full_multilayer_reference", tuple(assays), full_ml_obs, ref_fracts, full_ml_fim)

    focus_assays = tuple(winning_subset["assay_ids"]) if winning_subset is not None else k2_candidates[0][1]
    focus_obs = _observables_for_assay_subset(base_obs, focus_assays)
    temporal_sweep: list[dict[str, Any]] = []
    for fracts in schedules:
        tag = f"tp_{len(fracts)}"
        if fracts == ref_fracts and winning_subset is not None and tuple(winning_subset["assay_ids"]) == focus_assays:
            row = {**winning_subset, "schedule_id": tag}
        else:
            fim_tp = _fim_for(f"focus_{tag}", focus_obs, fracts)
            row = _run_subset(f"focus_{tag}", focus_assays, focus_obs, fracts, fim_tp)
            row["schedule_id"] = tag
        temporal_sweep.append(row)

    bounded_schedules = [row for row in temporal_sweep if row["all_targets_bounded"]]
    if bounded_schedules:
        min_design = min(bounded_schedules, key=lambda r: (r["scalar_observation_count"], r["timepoint_count"]))
    else:
        min_design = max(temporal_sweep, key=lambda r: (r["bounded_parameter_count"], -r["scalar_observation_count"]))

    full_scalars = full_ml_summary["scalar_observation_count"]
    min_scalars = min_design["scalar_observation_count"]
    reduction_pct = round(100.0 * (1.0 - (min_scalars / full_scalars)), 2) if full_scalars > 0 else 0.0
    compression_factor = round(full_scalars / min_scalars, 4) if min_scalars > 0 else None

    k1_fim_full_rank_count = sum(1 for _, _, _, f in k1_candidates if f["nullspace_dimension"] == 0)
    k1_practically_bounded_count = sum(
        1 for row in evaluated_subsets if row["assay_count"] == 1 and row["all_targets_bounded"]
    )

    return {
        "schema": MINIMAL_BUDGET_SCHEMA,
        "base_observation_layer": base_layer,
        "stress_levels": list(doses),
        "reference_sample_fractions": list(ref_fracts),
        "evaluated_timepoint_schedules": [list(s) for s in schedules],
        "scenario_labels": [label for label, _ in scenarios],
        "target_parameters": list(targets),
        "nuisance_parameters": list(nuisance),
        "noise_sd": float(noise_sd),
        "seed": int(seed),
        "relative_span": float(relative_span),
        "grid_points": int(grid_points),
        "fim_rank_vs_practical_gap": {
            "base_layer_fim_nullspace": base_fim["nullspace_dimension"],
            "k1_singletons_full_fim_rank_count": k1_fim_full_rank_count,
            "k1_singletons_practically_bounded_count": k1_practically_bounded_count,
            "formal_fim_rank_insufficient_for_practical_bounds": (
                k1_fim_full_rank_count > 0 and k1_practically_bounded_count == 0
            ),
            "k2_fim_conditioning_ranking": [
                {
                    "assay_ids": list(combo),
                    "numerical_rank": f["numerical_rank"],
                    "condition_number": f["full_condition_number"],
                    "log10_d_optimality": f["log10_d_optimality"],
                }
                for _, combo, _, f in k2_candidates
            ],
        },
        "subset_profile_evaluations": evaluated_subsets,
        "temporal_sparsification_on_minimal_subset": temporal_sweep,
        "full_multilayer_reference": full_ml_summary,
        "minimum_budget_design": {
            "minimal_assay_ids": min_design["assay_ids"],
            "minimal_assay_count": min_design["assay_count"],
            "minimal_observables": min_design["observables"],
            "minimal_sample_fractions": min_design["sample_fractions"],
            "timepoint_count": min_design["timepoint_count"],
            "stress_dose_count": len(doses),
            "scalar_observation_count": min_scalars,
            "full_multilayer_scalar_observation_count": full_scalars,
            "scalar_observation_reduction_percent": reduction_pct,
            "scalar_observation_compression_factor": compression_factor,
            "all_targets_practically_bounded": min_design["all_targets_bounded"],
            "mean_relative_ci95_width": min_design["mean_relative_ci95_width"],
        },
        "calibration_gate": {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": (
                "Minimal wet-lab budget search uses synthetic noise profiles only; "
                "empirical calibration remains blocked until measured wet-lab assays are ingested."
            ),
        },
        "scientific_scope": {
            "parameter_calibration_performed": False,
            "biological_validation_claimed": False,
            "clinical_use_authorized": False,
            "simulated_outputs_are_not_measurements": True,
        },
    }


def _resolve_mode_specs(
    initial: CoupledInitialState,
    modes: list[dict[str, Any]] | tuple[dict[str, Any], ...] | None,
) -> tuple[tuple[str, str, CoupledInitialState, AttenuationModifiers], ...]:
    raw = DEFAULT_DISCRIMINATION_MODES if modes is None else tuple(modes)
    if len(raw) < 2 or len(raw) > 10:
        raise ValueError("modes must contain between 2 and 10 entries")
    resolved: list[tuple[str, str, CoupledInitialState, AttenuationModifiers]] = []
    seen: set[str] = set()
    for entry in raw:
        label = str(entry.get("label") or "").strip()
        if not label or label in seen:
            raise ValueError(f"Mode labels must be non-empty and unique (got '{label}')")
        seen.add(label)
        desc = str(entry.get("description") or label)
        raw_mods = entry.get("modifiers") or {}
        mods = raw_mods if isinstance(raw_mods, AttenuationModifiers) else AttenuationModifiers(**raw_mods)
        overrides = entry.get("initial_overrides") or {}
        bad_fields = sorted(set(overrides) - _INITIAL_STATE_FIELDS)
        if bad_fields:
            raise ValueError(f"Unknown initial_overrides fields for mode '{label}': {bad_fields}")
        clean_overrides = {k: float(v) for k, v in overrides.items()}
        init_obj = replace(initial, **clean_overrides) if clean_overrides else initial
        resolved.append((label, desc, init_obj, mods))
    return tuple(resolved)


def evaluate_perturbation_mode_discriminability(
    *,
    initial: CoupledInitialState,
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    modes: list[dict[str, Any]] | tuple[dict[str, Any], ...] | None = None,
    observation_layers: dict[str, tuple[str, ...]] | None = None,
    stress_levels: list[float] | tuple[float, ...] | None = None,
    sample_fractions: list[float] | tuple[float, ...] | None = None,
    noise_sd: float = 0.015,
    snr_separable_threshold: float = 3.0,
    duration: float = 10.0,
    dt: float = 0.05,
    max_output_points: int = 201,
) -> dict[str, Any]:
    """Quantify pairwise discriminability among mechanistic perturbation modes across observation layers."""
    if not (0.001 <= noise_sd <= 0.25):
        raise ValueError("noise_sd must lie within [0.001, 0.25]")
    if not (1.0 <= snr_separable_threshold <= 20.0):
        raise ValueError("snr_separable_threshold must lie within [1.0, 20.0]")

    mode_specs = _resolve_mode_specs(initial, modes)
    doses = validate_stress_levels(stress_levels, default=DEFAULT_OPTIMIZED_STRESS_LEVELS)
    fracts = validate_sample_fractions(
        list(sample_fractions) if sample_fractions is not None else [0.15, 0.50, 1.0]
    )

    if observation_layers is None:
        tx_obs = OBSERVATION_LAYERS["transcript_proxies_only"]
        minimal_obs = _observables_for_assay_subset(
            tx_obs, ("bioenergetics_ocr_atp", "mitochondrial_damage_mitophagy")
        )
        layers: dict[str, tuple[str, ...]] = {
            "transcript_proxies_only": tx_obs,
            "minimal_mito_bio_budget": minimal_obs,
            "multilayer_bioenergetic_proteostasis": OBSERVATION_LAYERS["multilayer_bioenergetic_proteostasis"],
        }
    else:
        if not observation_layers or len(observation_layers) > 6:
            raise ValueError("observation_layers must contain between 1 and 6 named layers")
        layers = {
            str(name): resolve_observables(observables=list(obs))
            for name, obs in observation_layers.items()
        }

    layer_reports: dict[str, Any] = {}
    pair_snr_by_layer: dict[str, dict[str, float]] = {}

    for layer_name, obs in layers.items():
        vecs: dict[str, np.ndarray] = {}
        for m_label, _, m_init, m_mods in mode_specs:
            vecs[m_label] = _evaluate_multi_stress_vector(
                initial=m_init,
                parameters=parameters,
                inputs=inputs,
                stress_levels=doses,
                scenarios=((m_label, m_mods),),
                observables=obs,
                sample_fractions=fracts,
                duration=duration,
                dt=dt,
                max_output_points=max_output_points,
            )

        pairs: list[dict[str, Any]] = []
        pair_snr_map: dict[str, float] = {}
        for (a_idx, b_idx) in itertools.combinations(range(len(mode_specs)), 2):
            m_a = mode_specs[a_idx][0]
            m_b = mode_specs[b_idx][0]
            va = vecs[m_a]
            vb = vecs[m_b]
            diff = va - vb
            l2 = float(np.linalg.norm(diff))
            rms = float(np.sqrt(np.mean(diff ** 2)))
            norm_a = float(np.linalg.norm(va))
            norm_b = float(np.linalg.norm(vb))
            if norm_a > 1e-12 and norm_b > 1e-12:
                cos_sim = max(-1.0, min(1.0, float(np.dot(va, vb) / (norm_a * norm_b))))
                cos_dist = 1.0 - cos_sim
            else:
                cos_dist = 0.0
            snr = l2 / float(noise_sd)
            pair_id = f"{m_a}__vs__{m_b}"
            pair_snr_map[pair_id] = round(snr, 4)
            pairs.append({
                "pair_id": pair_id,
                "mode_a": m_a,
                "mode_b": m_b,
                "l2_distance": round(l2, 6),
                "rms_difference": round(rms, 6),
                "cosine_distance": round(cos_dist, 6),
                "snr_vs_noise_sd": round(snr, 4),
                "classification": (
                    "separable_above_noise_floor"
                    if snr >= snr_separable_threshold
                    else "noise_limited_or_weakly_separable"
                ),
            })

        pairs.sort(key=lambda item: item["snr_vs_noise_sd"])
        separable_count = sum(1 for item in pairs if item["classification"] == "separable_above_noise_floor")
        layer_reports[layer_name] = {
            "observables": list(obs),
            "observable_count": len(obs),
            "scalar_observation_count": len(doses) * len(fracts) * len(obs),
            "pair_count": len(pairs),
            "separable_pair_count": separable_count,
            "weakly_separable_pair_count": len(pairs) - separable_count,
            "minimum_pairwise_snr": pairs[0]["snr_vs_noise_sd"] if pairs else None,
            "weakest_pair": pairs[0] if pairs else None,
            "strongest_pair": pairs[-1] if pairs else None,
            "pairs": pairs,
        }
        pair_snr_by_layer[layer_name] = pair_snr_map

    cross_layer_gains: list[dict[str, Any]] = []
    if "transcript_proxies_only" in pair_snr_by_layer:
        tx_snrs = pair_snr_by_layer["transcript_proxies_only"]
        other_layers = [ln for ln in layers if ln != "transcript_proxies_only"]
        for pair_id, tx_snr in tx_snrs.items():
            entry: dict[str, Any] = {
                "pair_id": pair_id,
                "transcript_only_snr": tx_snr,
                "snr_by_layer": {"transcript_proxies_only": tx_snr},
                "gain_factor_vs_transcript_only": {},
            }
            for other in other_layers:
                o_snr = pair_snr_by_layer[other][pair_id]
                entry["snr_by_layer"][other] = o_snr
                entry["gain_factor_vs_transcript_only"][other] = (
                    round(o_snr / tx_snr, 4) if tx_snr > 1e-12 else None
                )
            cross_layer_gains.append(entry)
        cross_layer_gains.sort(key=lambda row: row["transcript_only_snr"])

    return {
        "schema": PERTURBATION_DISCRIMINATION_SCHEMA,
        "stress_levels": list(doses),
        "sample_fractions": list(fracts),
        "noise_sd": float(noise_sd),
        "snr_separable_threshold": float(snr_separable_threshold),
        "modes": [
            {
                "label": label,
                "description": desc,
                "modifiers": {
                    "stress_to_isr_scale": mods.stress_to_isr_scale,
                    "isr_activation_scale": mods.isr_activation_scale,
                    "mtupr_activation_scale": mods.mtupr_activation_scale,
                    "damage_to_import_scale": mods.damage_to_import_scale,
                },
            }
            for label, desc, _, mods in mode_specs
        ],
        "layers": layer_reports,
        "cross_layer_gains": cross_layer_gains,
        "calibration_gate": {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": (
                "Mode discriminability measures synthetic forward-trajectory SNR only; "
                "empirical discrimination requires multi-layer laboratory measurements."
            ),
        },
        "scientific_scope": {
            "parameter_calibration_performed": False,
            "biological_validation_claimed": False,
            "clinical_use_authorized": False,
            "simulated_outputs_are_not_measurements": True,
        },
    }

