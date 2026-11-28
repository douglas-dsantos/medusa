"""Joint full-parameter/nuisance identifiability frontier and competing-hypothesis BIC discrimination."""

from __future__ import annotations

from dataclasses import replace
import math
from typing import Any

import numpy as np
from scipy.optimize import least_squares
from scipy.stats import norm

from .coupled import CoupledInitialState, CoupledInputs, CoupledParameters, simulate_coupled
from .design_optimizer import (
    _generate_multi_stress_unit_noise,
    _slice_multi_stress_noise,
    validate_noise_sd_levels,
    validate_stress_levels,
)
from .epistasis_design import _observables_for_assay_subset
from .identifiability import (
    DEFAULT_ANALYZED_PARAMETERS,
    DEFAULT_PERTURBATION_SCENARIOS,
    OBSERVATION_LAYERS,
    resolve_observables,
    validate_parameter_names,
    validate_sample_fractions,
)
from .perturbation import AttenuationModifiers, apply_attenuation_modifiers
from .practical_identifiability import (
    CANDIDATE_LAB_ASSAYS,
    _solve_profile_likelihood,
    _validate_profile_controls,
)

HYPOTHESIS_FRONTIER_SCHEMA = "medusa.biology.coupled_joint_nuisance_frontier.v1"
HYPOTHESIS_DISCRIMINATION_SCHEMA = "medusa.biology.coupled_hypothesis_discrimination.v1"

DEFAULT_FRONTIER_SAMPLE_FRACTIONS: tuple[float, ...] = (0.15, 0.50, 1.0)
DEFAULT_STRESSED_DOSES: tuple[float, ...] = (0.25, 0.80)
DEFAULT_BASAL_PLUS_STRESSED_DOSES: tuple[float, ...] = (0.0, 0.25, 0.80)
DEFAULT_FRONTIER_PROFILE_TARGETS: tuple[str, ...] = (
    "stress_to_isr_coupling",
    "proteostasis_induction_rate",
    "translation_activation_rate",
    "energy_damage_sensitivity",
)
DEFAULT_HYPOTHESIS_KINETIC_NUISANCES: tuple[str, ...] = (
    "stress_to_isr_coupling",
    "isr_activation_rate",
    "damage_rate",
)

HYPOTHESIS_IDS: tuple[str, ...] = (
    "H1_partial_oma1_leakage",
    "H2_oma1_independent_bypass",
    "H3_basal_preshift_attenuation",
)


def _design_catalog(sample_fractions: tuple[float, ...]) -> dict[str, dict[str, Any]]:
    base_obs = OBSERVATION_LAYERS["transcript_proxies_only"]
    return {
        "transcript_only_stress": {
            "label": "Transcript proxies only under stressed doses",
            "assay_ids": (),
            "observables": base_obs,
            "stress_levels": DEFAULT_STRESSED_DOSES,
            "sample_fractions": sample_fractions,
        },
        "ri10_k2_minimal_stress": {
            "label": "RI10 minimal k=2 budget (OCR/ATP + damage/mitophagy), stressed doses",
            "assay_ids": ("bioenergetics_ocr_atp", "mitochondrial_damage_mitophagy"),
            "observables": _observables_for_assay_subset(base_obs, ("bioenergetics_ocr_atp", "mitochondrial_damage_mitophagy")),
            "stress_levels": DEFAULT_STRESSED_DOSES,
            "sample_fractions": sample_fractions,
        },
        "ri10_k2_plus_basal": {
            "label": "RI10 k=2 budget + untreated t=0 basal anchor (stress=0.0)",
            "assay_ids": ("bioenergetics_ocr_atp", "mitochondrial_damage_mitophagy"),
            "observables": _observables_for_assay_subset(base_obs, ("bioenergetics_ocr_atp", "mitochondrial_damage_mitophagy")),
            "stress_levels": DEFAULT_BASAL_PLUS_STRESSED_DOSES,
            "sample_fractions": sample_fractions,
        },
        "ri11_k3_proteostasis_plus_basal": {
            "label": "RI11 k=3 budget (+ proteostasis/chaperone burden) + basal anchor",
            "assay_ids": ("bioenergetics_ocr_atp", "mitochondrial_damage_mitophagy", "proteostasis_chaperone_burden"),
            "observables": _observables_for_assay_subset(
                base_obs,
                ("bioenergetics_ocr_atp", "mitochondrial_damage_mitophagy", "proteostasis_chaperone_burden"),
            ),
            "stress_levels": DEFAULT_BASAL_PLUS_STRESSED_DOSES,
            "sample_fractions": sample_fractions,
        },
        "ri11_k3_translation_plus_basal": {
            "label": "RI11 k=3 budget (+ translation/eIF2alpha brake) + basal anchor",
            "assay_ids": ("bioenergetics_ocr_atp", "mitochondrial_damage_mitophagy", "translation_eif2a_attenuation"),
            "observables": _observables_for_assay_subset(
                base_obs,
                ("bioenergetics_ocr_atp", "mitochondrial_damage_mitophagy", "translation_eif2a_attenuation"),
            ),
            "stress_levels": DEFAULT_BASAL_PLUS_STRESSED_DOSES,
            "sample_fractions": sample_fractions,
        },
        "multilayer_full_plus_basal": {
            "label": "Full multilayer bioenergetic + proteostasis + translation + basal anchor",
            "assay_ids": (
                "bioenergetics_ocr_atp",
                "mitochondrial_damage_mitophagy",
                "proteostasis_chaperone_burden",
                "translation_eif2a_attenuation",
            ),
            "observables": OBSERVATION_LAYERS["multilayer_bioenergetic_proteostasis"],
            "stress_levels": DEFAULT_BASAL_PLUS_STRESSED_DOSES,
            "sample_fractions": sample_fractions,
        },
    }


def _extract_point_observable(point: dict[str, Any], observable: str) -> float:
    if observable == "damaged_fraction":
        tot = float(point["healthy_pool"]) + float(point["damaged_pool"])
        return float(point["damaged_pool"]) / tot if tot > 1e-12 else 0.0
    if observable == "total_mitochondrial_pool":
        return float(point["healthy_pool"]) + float(point["damaged_pool"])
    return float(point[observable])


def _simulate_scenario_arm_stack(
    *,
    arm_specs: tuple[tuple[str, CoupledInitialState, AttenuationModifiers], ...],
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    stress_levels: tuple[float, ...],
    observables: tuple[str, ...],
    sample_fractions: tuple[float, ...],
    duration: float,
    dt: float,
    max_output_points: int,
) -> np.ndarray:
    """Evaluate stacked deterministic observable vector over stress doses, scenario arms, and timepoints."""
    values: list[float] = []
    for dose in stress_levels:
        dose_inputs = replace(inputs, environmental_stress=float(dose))
        for _label, arm_initial, arm_modifiers in arm_specs:
            sim = simulate_coupled(
                arm_initial,
                apply_attenuation_modifiers(parameters, arm_modifiers),
                dose_inputs,
                duration=duration,
                dt=dt,
                max_output_points=max_output_points,
            )
            trajectory = sim["trajectory"]
            for frac in sample_fractions:
                t_target = float(frac) * float(duration)
                pt = min(trajectory, key=lambda item: abs(float(item["time"]) - t_target))
                for obs in observables:
                    values.append(_extract_point_observable(pt, obs))
    return np.asarray(values, dtype=float)


def _build_joint_nuisance_arm_specs(
    *,
    initial: CoupledInitialState,
    oma1_efficacy_scale: float,
    dele1_basal_shift: float,
) -> tuple[tuple[str, CoupledInitialState, AttenuationModifiers], ...]:
    oma1_eff = max(0.05, min(0.99, float(oma1_efficacy_scale)))
    b_shift = max(0.0, min(0.85, float(dele1_basal_shift)))
    damaged_basal = max(0.02, initial.damaged_pool + 0.40 * (b_shift - initial.isr_activity))
    import_basal = min(0.99, max(0.20, initial.import_competence - 0.50 * (b_shift - initial.isr_activity)))
    dele1_init = replace(
        initial,
        isr_activity=b_shift,
        proteotoxic_burden=b_shift,
        damaged_pool=damaged_basal,
        import_competence=import_basal,
    )
    return (
        ("baseline_stress", initial, AttenuationModifiers()),
        (
            "OMA1_KD_probe",
            initial,
            AttenuationModifiers(
                stress_to_isr_scale=oma1_eff,
                isr_activation_scale=oma1_eff,
                mtupr_activation_scale=min(1.0, 0.50 + 0.50 * oma1_eff),
                damage_to_import_scale=min(1.0, 0.30 + 0.70 * oma1_eff),
            ),
        ),
        (
            "DELE1_KD_probe",
            dele1_init,
            AttenuationModifiers(
                stress_to_isr_scale=0.18,
                isr_activation_scale=0.22,
                mtupr_activation_scale=0.60,
                damage_to_import_scale=0.40,
            ),
        ),
        (
            "HRI_KD_probe",
            initial,
            AttenuationModifiers(
                stress_to_isr_scale=0.22,
                isr_activation_scale=0.20,
                mtupr_activation_scale=0.70,
                damage_to_import_scale=0.80,
            ),
        ),
    )


def _analyze_fisher_schur_frontier(
    *,
    design_id: str,
    spec: dict[str, Any],
    initial: CoupledInitialState,
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    kinetic_names: tuple[str, ...],
    nominal_oma1_efficacy: float,
    nominal_dele1_basal_shift: float,
    noise_sd: float,
    rel_se_threshold: float,
    duration: float,
    dt: float,
    max_output_points: int,
) -> dict[str, Any]:
    theta_kin = np.asarray([float(getattr(parameters, n)) for n in kinetic_names], dtype=float)
    theta_all = np.concatenate([theta_kin, np.asarray([nominal_oma1_efficacy, nominal_dele1_basal_shift], dtype=float)])
    n_kin = len(kinetic_names)
    doses = tuple(spec["stress_levels"])
    observables = tuple(spec["observables"])
    fracs = tuple(spec["sample_fractions"])

    def _eval(vec: np.ndarray) -> np.ndarray:
        p_obj = replace(parameters, **{name: float(val) for name, val in zip(kinetic_names, vec[:n_kin])})
        arms = _build_joint_nuisance_arm_specs(
            initial=initial,
            oma1_efficacy_scale=float(vec[n_kin]),
            dele1_basal_shift=float(vec[n_kin + 1]),
        )
        return _simulate_scenario_arm_stack(
            arm_specs=arms,
            parameters=p_obj,
            inputs=inputs,
            stress_levels=doses,
            observables=observables,
            sample_fractions=fracs,
            duration=duration,
            dt=dt,
            max_output_points=max_output_points,
        )

    y0 = _eval(theta_all)
    jac = np.zeros((y0.size, theta_all.size), dtype=float)
    eps = 1e-4
    for col in range(theta_all.size):
        step_vec = np.zeros_like(theta_all)
        step = eps * max(1.0, abs(float(theta_all[col])))
        step_vec[col] = step
        jac[:, col] = (_eval(theta_all + step_vec) - _eval(theta_all - step_vec)) / (2.0 * step)

    jac_rel = jac * theta_all[None, :] / float(noise_sd)
    svals_fixed = np.linalg.svd(jac_rel[:, :n_kin], compute_uv=False)
    svals_joint = np.linalg.svd(jac_rel, compute_uv=False)
    cond_fixed = float(svals_fixed[0] / max(float(svals_fixed[-1]), 1e-12))
    cond_joint = float(svals_joint[0] / max(float(svals_joint[-1]), 1e-12))

    fisher_all = jac_rel.T @ jac_rel
    cov_fixed = np.linalg.pinv(fisher_all[:n_kin, :n_kin], rcond=1e-10)
    cov_joint = np.linalg.pinv(fisher_all, rcond=1e-10)
    se_fixed = np.sqrt(np.clip(np.diag(cov_fixed), 0.0, 1e12))
    se_joint = np.sqrt(np.clip(np.diag(cov_joint), 0.0, 1e12))

    per_param: dict[str, dict[str, Any]] = {}
    blinded_joint: list[str] = []
    ok_fixed_count = 0
    ok_joint_count = 0
    for idx, pname in enumerate(kinetic_names):
        sf = float(se_fixed[idx])
        sj = float(se_joint[idx])
        id_fixed = sf < rel_se_threshold
        id_joint = sj < rel_se_threshold
        if id_fixed:
            ok_fixed_count += 1
        if id_joint:
            ok_joint_count += 1
        else:
            blinded_joint.append(pname)
        per_param[pname] = {
            "rel_se_fixed_nuisance": round(sf, 4),
            "rel_se_joint_nuisance": round(sj, 4),
            "nuisance_inflation_factor": round(sj / max(sf, 1e-12), 4),
            "well_conditioned_fixed": id_fixed,
            "well_conditioned_joint_nuisance": id_joint,
        }

    return {
        "design_id": design_id,
        "label": spec["label"],
        "assay_ids": list(spec["assay_ids"]),
        "assay_count": len(spec["assay_ids"]),
        "observables": list(observables),
        "stress_levels": list(doses),
        "includes_basal_t0_anchor": 0.0 in doses,
        "sample_fractions": list(fracs),
        "scalar_observation_count": int(y0.size),
        "condition_number_fixed_nuisance": round(cond_fixed, 2),
        "condition_number_joint_nuisance": round(cond_joint, 2),
        "well_conditioned_fixed_count": ok_fixed_count,
        "well_conditioned_joint_nuisance_count": ok_joint_count,
        "total_analyzed_parameters": n_kin,
        "blinded_parameters_joint": blinded_joint,
        "nuisance_rel_se": {
            "oma1_kd_efficacy_scale": round(float(se_joint[n_kin]), 4),
            "dele1_basal_state_shift": round(float(se_joint[n_kin + 1]), 4),
        },
        "parameter_table": per_param,
    }


def evaluate_joint_nuisance_identifiability_frontier(
    *,
    initial: CoupledInitialState,
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    design_ids: list[str] | tuple[str, ...] | None = None,
    sample_fractions: tuple[float, ...] | list[float] | None = None,
    nominal_oma1_efficacy: float = 0.52,
    nominal_dele1_basal_shift: float = 0.26,
    noise_sd: float = 0.015,
    rel_se_threshold: float = 0.25,
    run_nonlinear_profiles: bool = True,
    profile_design_ids: tuple[str, ...] | list[str] | None = None,
    profile_target_parameters: tuple[str, ...] | list[str] | None = None,
    relative_span: float = 0.50,
    grid_points: int = 5,
    max_nfev: int = 20,
    seed: int = 17,
    duration: float = 5.0,
    dt: float = 0.05,
    max_output_points: int = 201,
) -> dict[str, Any]:
    """Audit all 11 parameters + efficacy/basal nuisances across candidate budgets and confirm bottleneck transitions."""
    _validate_profile_controls(
        noise_sd=noise_sd,
        relative_span=relative_span,
        grid_points=grid_points,
        max_nfev=max_nfev,
    )
    if not (0.05 <= nominal_oma1_efficacy <= 0.99):
        raise ValueError("nominal_oma1_efficacy must lie within [0.05, 0.99]")
    if not (0.0 <= nominal_dele1_basal_shift <= 0.85):
        raise ValueError("nominal_dele1_basal_shift must lie within [0.0, 0.85]")
    if not (0.05 <= rel_se_threshold <= 2.0):
        raise ValueError("rel_se_threshold must lie within [0.05, 2.0]")

    fracs = validate_sample_fractions(
        list(DEFAULT_FRONTIER_SAMPLE_FRACTIONS if sample_fractions is None else sample_fractions)
    )
    catalog = _design_catalog(fracs)
    chosen_ids = tuple(catalog.keys()) if design_ids is None else tuple(design_ids)
    if not chosen_ids or len(set(chosen_ids)) != len(chosen_ids):
        raise ValueError("design_ids must be non-empty and unique")
    for did in chosen_ids:
        if did not in catalog:
            raise ValueError(f"Unknown frontier design_id: {did}")

    kinetic_names = DEFAULT_ANALYZED_PARAMETERS
    fisher_reports: list[dict[str, Any]] = []
    fisher_by_id: dict[str, dict[str, Any]] = {}
    for did in chosen_ids:
        rep = _analyze_fisher_schur_frontier(
            design_id=did,
            spec=catalog[did],
            initial=initial,
            parameters=parameters,
            inputs=inputs,
            kinetic_names=kinetic_names,
            nominal_oma1_efficacy=nominal_oma1_efficacy,
            nominal_dele1_basal_shift=nominal_dele1_basal_shift,
            noise_sd=noise_sd,
            rel_se_threshold=rel_se_threshold,
            duration=duration,
            dt=dt,
            max_output_points=max_output_points,
        )
        fisher_reports.append(rep)
        fisher_by_id[did] = rep

    nonlinear_profiles: dict[str, Any] = {}
    if run_nonlinear_profiles:
        default_prof_designs = tuple(
            did for did in ("ri10_k2_minimal_stress", "ri11_k3_proteostasis_plus_basal") if did in catalog
        )
        prof_designs = tuple(profile_design_ids) if profile_design_ids is not None else default_prof_designs
        if not prof_designs or len(prof_designs) > 3:
            raise ValueError("profile_design_ids must contain between 1 and 3 valid design_ids")
        for did in prof_designs:
            if did not in catalog:
                raise ValueError(f"Unknown profile design_id: {did}")
        prof_targets = validate_parameter_names(
            list(DEFAULT_FRONTIER_PROFILE_TARGETS if profile_target_parameters is None else profile_target_parameters)
        )
        arm_specs = _build_joint_nuisance_arm_specs(
            initial=initial,
            oma1_efficacy_scale=nominal_oma1_efficacy,
            dele1_basal_shift=nominal_dele1_basal_shift,
        )
        rng = np.random.default_rng(int(seed))
        for did in prof_designs:
            spec = catalog[did]
            doses = tuple(spec["stress_levels"])
            obs = tuple(spec["observables"])
            y_true = _simulate_scenario_arm_stack(
                arm_specs=arm_specs,
                parameters=parameters,
                inputs=inputs,
                stress_levels=doses,
                observables=obs,
                sample_fractions=fracs,
                duration=duration,
                dt=dt,
                max_output_points=max_output_points,
            )
            y_obs = y_true + rng.normal(0.0, noise_sd, size=y_true.size)
            res = _solve_profile_likelihood(
                design_id=did,
                predict_fn=lambda p_obj, d_tup=doses, o_tup=obs: _simulate_scenario_arm_stack(
                    arm_specs=arm_specs,
                    parameters=p_obj,
                    inputs=inputs,
                    stress_levels=d_tup,
                    observables=o_tup,
                    sample_fractions=fracs,
                    duration=duration,
                    dt=dt,
                    max_output_points=max_output_points,
                ),
                y_obs=y_obs,
                observables=obs,
                parameters=parameters,
                target_parameters=prof_targets,
                nuisance_parameters=(),
                noise_sd=noise_sd,
                relative_span=relative_span,
                grid_points=grid_points,
                max_nfev=max_nfev,
            )
            nonlinear_profiles[did] = {
                "design_id": did,
                "bounded_parameter_count": res["bounded_parameter_count"],
                "total_profiled": len(prof_targets),
                "profiles": {
                    pname: {
                        "classification": pdata["classification"],
                        "relative_ci95_width": pdata["relative_ci95_width"],
                        "max_delta_chi2": pdata["max_delta_chi2"],
                    }
                    for pname, pdata in res["profiles"].items()
                },
            }

    best_design = max(
        fisher_reports,
        key=lambda item: (
            item["well_conditioned_joint_nuisance_count"],
            -item["condition_number_joint_nuisance"],
            -item["assay_count"],
        ),
    )
    minimal_k3_unlock = next(
        (
            item
            for item in fisher_reports
            if item["assay_count"] <= 3 and item["well_conditioned_joint_nuisance_count"] >= 10
        ),
        best_design,
    )
    ri10_ref = fisher_by_id.get("ri10_k2_minimal_stress")

    return {
        "schema": HYPOTHESIS_FRONTIER_SCHEMA,
        "integration_release": "4.100.0-RI11",
        "analyzed_parameters": list(kinetic_names),
        "joint_nuisance_parameters": ["oma1_kd_efficacy_scale", "dele1_basal_state_shift"],
        "controls": {
            "noise_sd": float(noise_sd),
            "rel_se_threshold": float(rel_se_threshold),
            "nominal_oma1_efficacy": float(nominal_oma1_efficacy),
            "nominal_dele1_basal_shift": float(nominal_dele1_basal_shift),
            "sample_fractions": list(fracs),
            "duration": float(duration),
            "dt": float(dt),
        },
        "design_frontier": fisher_reports,
        "nonlinear_profile_confirmation": nonlinear_profiles,
        "recommended_frontier_unlock": {
            "design_id": minimal_k3_unlock["design_id"],
            "well_conditioned_joint_nuisance_count": minimal_k3_unlock["well_conditioned_joint_nuisance_count"],
            "condition_number_joint_nuisance": minimal_k3_unlock["condition_number_joint_nuisance"],
            "condition_number_improvement_vs_ri10_k2": (
                round(ri10_ref["condition_number_joint_nuisance"] / max(minimal_k3_unlock["condition_number_joint_nuisance"], 1e-9), 2)
                if ri10_ref
                else None
            ),
            "residual_unidentifiable_parameters_joint": minimal_k3_unlock["blinded_parameters_joint"],
        },
        "calibration_gate": {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": "Joint 11-parameter + nuisance frontier audit is in silico only and requires paired proteomics/bioenergetics measurements before any calibration.",
        },
        "scientific_scope": {
            "data_scope": "synthetic_only",
            "parameter_calibration_performed": False,
            "biological_validation_claimed": False,
            "simulated_outputs_are_not_measurements": True,
            "clinical_use_authorized": False,
        },
    }


def _build_hypothesis_arms(
    *,
    hypothesis_id: str,
    initial: CoupledInitialState,
    hyp_params: np.ndarray,
) -> tuple[tuple[str, CoupledInitialState, AttenuationModifiers], ...]:
    if hypothesis_id == "H1_partial_oma1_leakage":
        eff = float(hyp_params[0])
        oma1_pair = (
            initial,
            AttenuationModifiers(
                stress_to_isr_scale=eff,
                isr_activation_scale=eff,
                mtupr_activation_scale=min(1.0, 0.50 + 0.50 * eff),
                damage_to_import_scale=min(1.0, 0.30 + 0.70 * eff),
            ),
        )
        dele1_pair = (
            initial,
            AttenuationModifiers(
                stress_to_isr_scale=0.18,
                isr_activation_scale=0.22,
                mtupr_activation_scale=0.60,
                damage_to_import_scale=0.40,
            ),
        )
    elif hypothesis_id == "H2_oma1_independent_bypass":
        s_dir, a_isr = float(hyp_params[0]), float(hyp_params[1])
        oma1_pair = (
            initial,
            AttenuationModifiers(
                stress_to_isr_scale=s_dir,
                isr_activation_scale=a_isr,
                mtupr_activation_scale=0.85,
                damage_to_import_scale=0.25,
            ),
        )
        dele1_pair = (
            initial,
            AttenuationModifiers(
                stress_to_isr_scale=0.18,
                isr_activation_scale=0.22,
                mtupr_activation_scale=0.60,
                damage_to_import_scale=0.40,
            ),
        )
    elif hypothesis_id == "H3_basal_preshift_attenuation":
        eff, b_shift = float(hyp_params[0]), float(hyp_params[1])
        oma1_pair = (
            initial,
            AttenuationModifiers(
                stress_to_isr_scale=eff,
                isr_activation_scale=eff,
                mtupr_activation_scale=min(1.0, 0.50 + 0.50 * eff),
                damage_to_import_scale=min(1.0, 0.30 + 0.70 * eff),
            ),
        )
        dele1_init = replace(
            initial,
            isr_activity=b_shift,
            proteotoxic_burden=b_shift,
            damaged_pool=max(0.02, initial.damaged_pool + 0.40 * (b_shift - initial.isr_activity)),
            import_competence=min(0.99, max(0.20, initial.import_competence - 0.50 * (b_shift - initial.isr_activity))),
        )
        dele1_pair = (
            dele1_init,
            AttenuationModifiers(
                stress_to_isr_scale=0.18,
                isr_activation_scale=0.22,
                mtupr_activation_scale=0.60,
                damage_to_import_scale=0.40,
            ),
        )
    else:
        raise ValueError(f"Unknown hypothesis_id: {hypothesis_id}")

    return (
        ("baseline_stress", initial, AttenuationModifiers()),
        ("OMA1_KD_probe", *oma1_pair),
        ("DELE1_KD_probe", *dele1_pair),
        (
            "HRI_KD_probe",
            initial,
            AttenuationModifiers(
                stress_to_isr_scale=0.22,
                isr_activation_scale=0.20,
                mtupr_activation_scale=0.70,
                damage_to_import_scale=0.80,
            ),
        ),
    )


def evaluate_hypothesis_discrimination(
    *,
    initial: CoupledInitialState,
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    design_ids: list[str] | tuple[str, ...] | None = None,
    kinetic_nuisance_parameters: list[str] | tuple[str, ...] | None = None,
    sample_fractions: tuple[float, ...] | list[float] | None = None,
    noise_sd: float = 0.015,
    mc_seeds: list[int] | tuple[int, ...] | None = (7, 19),
    max_nfev: int = 20,
    duration: float = 5.0,
    dt: float = 0.05,
    max_output_points: int = 201,
) -> dict[str, Any]:
    """Evaluate KL non-centrality (lambda_ij) and Monte Carlo BIC confusion across H1/H2/H3 mechanisms."""
    if not (0.001 <= noise_sd <= 0.25):
        raise ValueError("noise_sd must lie within [0.001, 0.25]")
    if not (10 <= max_nfev <= 100):
        raise ValueError("max_nfev must lie within [10, 100]")
    kin_names = validate_parameter_names(
        list(DEFAULT_HYPOTHESIS_KINETIC_NUISANCES if kinetic_nuisance_parameters is None else kinetic_nuisance_parameters)
    )
    fracs = validate_sample_fractions(
        list(DEFAULT_FRONTIER_SAMPLE_FRACTIONS if sample_fractions is None else sample_fractions)
    )
    catalog = _design_catalog(fracs)
    default_designs = (
        "transcript_only_stress",
        "ri10_k2_minimal_stress",
        "ri10_k2_plus_basal",
        "ri11_k3_proteostasis_plus_basal",
        "multilayer_full_plus_basal",
    )
    chosen_ids = default_designs if design_ids is None else tuple(design_ids)
    if not chosen_ids or len(set(chosen_ids)) != len(chosen_ids):
        raise ValueError("design_ids must be non-empty and unique")
    for did in chosen_ids:
        if did not in catalog:
            raise ValueError(f"Unknown discrimination design_id: {did}")

    seeds = tuple(int(s) for s in (mc_seeds or ()))
    if len(seeds) > 10:
        raise ValueError("mc_seeds supports at most 10 Monte Carlo replicates")

    base_kin = [float(getattr(parameters, n)) for n in kin_names]
    n_kin = len(kin_names)
    truth_vecs = {
        "H1_partial_oma1_leakage": np.asarray(base_kin + [0.52], dtype=float),
        "H2_oma1_independent_bypass": np.asarray(base_kin + [0.12, 0.82], dtype=float),
        "H3_basal_preshift_attenuation": np.asarray(base_kin + [0.52, 0.26], dtype=float),
    }
    bounds_map = {
        "H1_partial_oma1_leakage": (np.asarray([1e-3] * n_kin + [0.05]), np.asarray([3.0] * n_kin + [0.95]), n_kin + 1),
        "H2_oma1_independent_bypass": (np.asarray([1e-3] * n_kin + [0.02, 0.55]), np.asarray([3.0] * n_kin + [0.35, 1.0]), n_kin + 2),
        "H3_basal_preshift_attenuation": (np.asarray([1e-3] * n_kin + [0.05, 0.12]), np.asarray([3.0] * n_kin + [0.95, 0.50]), n_kin + 2),
    }

    design_reports: list[dict[str, Any]] = []
    for did in chosen_ids:
        spec = catalog[did]
        doses = tuple(spec["stress_levels"])
        obs = tuple(spec["observables"])

        def _predict_h(hyp_id: str, theta_vec: np.ndarray) -> np.ndarray:
            p_obj = replace(parameters, **{name: float(val) for name, val in zip(kin_names, theta_vec[:n_kin])})
            arms = _build_hypothesis_arms(hypothesis_id=hyp_id, initial=initial, hyp_params=theta_vec[n_kin:])
            return _simulate_scenario_arm_stack(
                arm_specs=arms,
                parameters=p_obj,
                inputs=inputs,
                stress_levels=doses,
                observables=obs,
                sample_fractions=fracs,
                duration=duration,
                dt=dt,
                max_output_points=max_output_points,
            )

        noiseless_vecs = {hid: _predict_h(hid, truth_vecs[hid]) for hid in HYPOTHESIS_IDS}
        n_obs = int(next(iter(noiseless_vecs.values())).size)
        log_n = math.log(max(n_obs, 1))

        # 1) Exact noiseless KL non-centrality matrix lambda_{ij}
        ncp_matrix: dict[str, dict[str, float]] = {}
        min_pairwise_ncp = float("inf")
        min_expected_delta_bic = float("inf")
        max_pairwise_err_bound = 0.0
        for t_h in HYPOTHESIS_IDS:
            y_true = noiseless_vecs[t_h]
            k_true = bounds_map[t_h][2]
            row_ncp: dict[str, float] = {}
            for c_h in HYPOTHESIS_IDS:
                if c_h == t_h:
                    row_ncp[c_h] = 0.0
                    continue
                lb, ub, k_cand = bounds_map[c_h]
                fit = least_squares(
                    lambda v, ch=c_h, yt=y_true: (_predict_h(ch, v) - yt) / float(noise_sd),
                    truth_vecs[c_h],
                    bounds=(lb, ub),
                    method="trf",
                    ftol=1e-3,
                    xtol=1e-3,
                    gtol=1e-3,
                    max_nfev=max_nfev,
                )
                lam = float(np.sum(fit.fun ** 2))
                row_ncp[c_h] = round(lam, 3)
                expected_dbic = lam + (k_cand - k_true) * log_n
                min_pairwise_ncp = min(min_pairwise_ncp, lam)
                min_expected_delta_bic = min(min_expected_delta_bic, expected_dbic)
                err_b = float(norm.sf(math.sqrt(max(lam, 0.0)) / 2.0))
                max_pairwise_err_bound = max(max_pairwise_err_bound, err_b)
            ncp_matrix[t_h] = row_ncp

        # 2) Monte Carlo confusion matrix over noisy seeds
        confusion = {t_h: {c_h: 0 for c_h in HYPOTHESIS_IDS} for t_h in HYPOTHESIS_IDS}
        margins: list[float] = []
        correct_trials = 0
        total_trials = 0
        for sd_seed in seeds:
            rng = np.random.default_rng(sd_seed)
            for t_h in HYPOTHESIS_IDS:
                y_obs = noiseless_vecs[t_h] + rng.normal(0.0, noise_sd, size=n_obs)
                bics: dict[str, float] = {}
                for c_h in HYPOTHESIS_IDS:
                    lb, ub, k_cand = bounds_map[c_h]
                    fit = least_squares(
                        lambda v, ch=c_h, yo=y_obs: (_predict_h(ch, v) - yo) / float(noise_sd),
                        truth_vecs[c_h],
                        bounds=(lb, ub),
                        method="trf",
                        ftol=1e-3,
                        xtol=1e-3,
                        gtol=1e-3,
                        max_nfev=max_nfev,
                    )
                    bics[c_h] = float(np.sum(fit.fun ** 2)) + k_cand * log_n
                best_h = min(HYPOTHESIS_IDS, key=lambda h: bics[h])
                confusion[t_h][best_h] += 1
                total_trials += 1
                if best_h == t_h:
                    correct_trials += 1
                alt_best = min(bics[h] for h in HYPOTHESIS_IDS if h != t_h)
                margins.append(alt_best - bics[t_h])

        mc_acc = round(correct_trials / total_trials, 4) if total_trials else None
        unlocked = (min_expected_delta_bic >= 6.0) and (mc_acc is None or mc_acc >= 0.9999)
        design_reports.append({
            "design_id": did,
            "label": spec["label"],
            "observation_count": n_obs,
            "kl_noncentrality_matrix": ncp_matrix,
            "min_pairwise_noncentrality": round(min_pairwise_ncp, 3),
            "min_expected_delta_bic": round(min_expected_delta_bic, 3),
            "max_theoretical_pairwise_confusion_error": round(max_pairwise_err_bound, 4),
            "mc_seed_count": len(seeds),
            "mc_accuracy": mc_acc,
            "mc_median_delta_bic_margin": round(float(np.median(margins)), 3) if margins else None,
            "mc_confusion_matrix": confusion if total_trials else None,
            "strong_bic_separability_unlocked": unlocked,
        })

    strongest = max(
        design_reports,
        key=lambda item: (item["min_expected_delta_bic"], item["min_pairwise_noncentrality"]),
    )
    first_strong = next((item for item in design_reports if item["strong_bic_separability_unlocked"]), strongest)

    return {
        "schema": HYPOTHESIS_DISCRIMINATION_SCHEMA,
        "integration_release": "4.100.0-RI11",
        "hypotheses": [
            {
                "hypothesis_id": "H1_partial_oma1_leakage",
                "free_hypothesis_nuisances": ["oma1_kd_efficacy_scale"],
                "mechanistic_meaning": "Linear OMA1->DELE1->HRI relay with uniform incomplete knockdown attenuation (~50% leakage).",
            },
            {
                "hypothesis_id": "H2_oma1_independent_bypass",
                "free_hypothesis_nuisances": ["oma1_direct_stress_scale", "oma1_bypass_isr_activation_scale"],
                "mechanistic_meaning": "Near-complete direct OMA1 knockdown with an OMA1-independent parallel bypass feeding DELE1/HRI ISR activation.",
            },
            {
                "hypothesis_id": "H3_basal_preshift_attenuation",
                "free_hypothesis_nuisances": ["oma1_kd_efficacy_scale", "dele1_basal_state_shift"],
                "mechanistic_meaning": "Incomplete OMA1 attenuation paired with elevated untreated DELE1_KD basal stress/burden pre-shift.",
            },
        ],
        "kinetic_nuisance_parameters": list(kin_names),
        "controls": {
            "noise_sd": float(noise_sd),
            "mc_seeds": list(seeds),
            "sample_fractions": list(fracs),
            "max_nfev": int(max_nfev),
            "duration": float(duration),
            "dt": float(dt),
        },
        "design_comparisons": design_reports,
        "recommended_discrimination_design": first_strong["design_id"],
        "calibration_gate": {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": "In silico hypothesis discrimination establishes measurement separability only and does not select biological mechanisms on real data without paired time-series validation.",
        },
        "scientific_scope": {
            "data_scope": "synthetic_only",
            "parameter_calibration_performed": False,
            "biological_validation_claimed": False,
            "simulated_outputs_are_not_measurements": True,
            "clinical_use_authorized": False,
        },
    }
