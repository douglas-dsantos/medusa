"""Piecewise stress-pulse and washout-recovery experimental design for coupled MQC-mtUPR-ISR."""

from __future__ import annotations

from dataclasses import replace
import math
from typing import Any, Callable

import numpy as np
from scipy.optimize import least_squares
from scipy.stats import norm

from .coupled import (
    CoupledInitialState,
    CoupledInputs,
    CoupledParameters,
    STATE_NAMES,
    simulate_coupled,
)
from .epistasis_design import _observables_for_assay_subset
from .hypothesis_identifiability import (
    DEFAULT_BASAL_PLUS_STRESSED_DOSES,
    HYPOTHESIS_IDS,
    _build_hypothesis_arms,
    _build_joint_nuisance_arm_specs,
    _extract_point_observable,
)
from .identifiability import (
    DEFAULT_ANALYZED_PARAMETERS,
    OBSERVATION_LAYERS,
    validate_parameter_names,
)
from .perturbation import apply_attenuation_modifiers
from .practical_identifiability import (
    CANDIDATE_LAB_ASSAYS,
    _solve_profile_likelihood,
    _validate_profile_controls,
)

WASHOUT_FRONTIER_SCHEMA = "medusa.biology.coupled_washout_recovery_frontier.v1"
WASHOUT_DISCRIMINATION_SCHEMA = "medusa.biology.coupled_washout_hypothesis_discrimination.v1"

WASHOUT_DEFAULT_ASSAYS: tuple[str, ...] = (
    "bioenergetics_ocr_atp",
    "mitochondrial_damage_mitophagy",
    "proteostasis_chaperone_burden",
)
WASHOUT_DEFAULT_PROFILE_TARGETS: tuple[str, ...] = ("mtupr_deactivation_rate",)
WASHOUT_DEFAULT_PROFILE_NUISANCES: tuple[str, ...] = (
    "stress_to_isr_coupling",
    "mtupr_activation_rate",
)
WASHOUT_DEFAULT_HYPOTHESIS_NUISANCES: tuple[str, ...] = (
    "stress_to_isr_coupling",
    "isr_activation_rate",
    "mtupr_activation_rate",
    "mtupr_deactivation_rate",
)


def _washout_schedule_catalog(assay_ids: tuple[str, ...]) -> dict[str, dict[str, Any]]:
    base_obs = OBSERVATION_LAYERS["transcript_proxies_only"]
    observables = _observables_for_assay_subset(base_obs, assay_ids)
    return {
        "sustained_k3_ri11_288": {
            "label": "RI11 sustained constant stress (k=3, 288 obs, pulse=5.0h, washout=0.0h, t=[0.75, 2.5, 5.0])",
            "assay_ids": assay_ids,
            "observables": observables,
            "stress_levels": DEFAULT_BASAL_PLUS_STRESSED_DOSES,
            "pulse_duration": 5.0,
            "washout_duration": 0.0,
            "sample_times": (0.75, 2.5, 5.0),
        },
        "sustained_k3_matched_window_288": {
            "label": "Sustained constant stress over 14.0h window (k=3, 288 obs, pulse=14.0h, washout=0.0h, t=[1.5, 6.0, 14.0])",
            "assay_ids": assay_ids,
            "observables": observables,
            "stress_levels": DEFAULT_BASAL_PLUS_STRESSED_DOSES,
            "pulse_duration": 14.0,
            "washout_duration": 0.0,
            "sample_times": (1.5, 6.0, 14.0),
        },
        "washout_k3_equal_288": {
            "label": "Equal-budget pulse + washout recovery (k=3, 288 obs, pulse=3.0h, washout=11.0h, t=[1.5, 6.0, 14.0])",
            "assay_ids": assay_ids,
            "observables": observables,
            "stress_levels": DEFAULT_BASAL_PLUS_STRESSED_DOSES,
            "pulse_duration": 3.0,
            "washout_duration": 11.0,
            "sample_times": (1.5, 6.0, 14.0),
        },
        "washout_k3_dense_384": {
            "label": "Extended 4-timepoint pulse + washout recovery (k=3, 384 obs, pulse=3.0h, washout=12.0h, t=[1.5, 3.0, 7.5, 15.0])",
            "assay_ids": assay_ids,
            "observables": observables,
            "stress_levels": DEFAULT_BASAL_PLUS_STRESSED_DOSES,
            "pulse_duration": 3.0,
            "washout_duration": 12.0,
            "sample_times": (1.5, 3.0, 7.5, 15.0),
        },
    }


def _validate_assay_ids(assay_ids: tuple[str, ...] | list[str] | None) -> tuple[str, ...]:
    if assay_ids is None:
        return WASHOUT_DEFAULT_ASSAYS
    chosen = tuple(str(a) for a in assay_ids)
    if len(set(chosen)) != len(chosen):
        raise ValueError("assay_ids must be unique")
    for aid in chosen:
        if aid not in CANDIDATE_LAB_ASSAYS:
            raise ValueError(f"Unknown assay_id: {aid}")
    return chosen


def _simulate_piecewise_pulse_washout_stack(
    *,
    arm_specs: tuple[tuple[str, CoupledInitialState, Any], ...],
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    stress_levels: tuple[float, ...],
    observables: tuple[str, ...],
    pulse_duration: float,
    washout_duration: float,
    sample_times: tuple[float, ...],
    dt: float = 0.05,
    max_output_points: int = 301,
) -> np.ndarray:
    """Evaluate stacked deterministic predictions across doses, arms, and piecewise pulse-washout timepoints."""
    needs_washout = washout_duration > 0.0 and any(t > pulse_duration + 1e-12 for t in sample_times)
    values: list[float] = []
    for dose in stress_levels:
        pulse_inputs = replace(inputs, environmental_stress=float(dose))
        wash_inputs = replace(inputs, environmental_stress=0.0)
        for _label, arm_initial, arm_modifiers in arm_specs:
            eff_params = apply_attenuation_modifiers(parameters, arm_modifiers)
            sim_pulse = simulate_coupled(
                arm_initial,
                eff_params,
                pulse_inputs,
                duration=float(pulse_duration),
                dt=dt,
                max_output_points=max_output_points,
            )
            pulse_traj = sim_pulse["trajectory"]
            wash_traj: list[dict[str, float]] = []
            if needs_washout:
                end_pt = pulse_traj[-1]
                mid_init = CoupledInitialState(**{name: float(end_pt[name]) for name in STATE_NAMES})
                sim_wash = simulate_coupled(
                    mid_init,
                    eff_params,
                    wash_inputs,
                    duration=float(washout_duration),
                    dt=dt,
                    max_output_points=max_output_points,
                )
                wash_traj = [
                    {**pt, "time": float(pt["time"]) + float(pulse_duration)}
                    for pt in sim_wash["trajectory"]
                ]

            for t_target in sample_times:
                if t_target <= pulse_duration + 1e-12 or not wash_traj:
                    pt = min(pulse_traj, key=lambda item: abs(float(item["time"]) - t_target))
                else:
                    pt = min(wash_traj, key=lambda item: abs(float(item["time"]) - t_target))
                for obs in observables:
                    values.append(_extract_point_observable(pt, obs))
    return np.asarray(values, dtype=float)


def _compute_joint_fisher_schur(
    *,
    schedule_id: str,
    spec: dict[str, Any],
    initial: CoupledInitialState,
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    kinetic_names: tuple[str, ...],
    nominal_oma1_efficacy: float,
    nominal_dele1_basal_shift: float,
    noise_sd: float,
    rel_se_threshold: float,
    dt: float,
    max_output_points: int,
) -> dict[str, Any]:
    theta_kin = np.asarray([float(getattr(parameters, n)) for n in kinetic_names], dtype=float)
    theta_all = np.concatenate(
        [theta_kin, np.asarray([nominal_oma1_efficacy, nominal_dele1_basal_shift], dtype=float)]
    )
    n_kin = len(kinetic_names)
    doses = tuple(spec["stress_levels"])
    obs = tuple(spec["observables"])
    pulse_dur = float(spec["pulse_duration"])
    wash_dur = float(spec["washout_duration"])
    sample_times = tuple(float(t) for t in spec["sample_times"])

    def _eval(vec: np.ndarray) -> np.ndarray:
        p_obj = replace(parameters, **{name: float(val) for name, val in zip(kinetic_names, vec[:n_kin])})
        arms = _build_joint_nuisance_arm_specs(
            initial=initial,
            oma1_efficacy_scale=float(vec[n_kin]),
            dele1_basal_shift=float(vec[n_kin + 1]),
        )
        return _simulate_piecewise_pulse_washout_stack(
            arm_specs=arms,
            parameters=p_obj,
            inputs=inputs,
            stress_levels=doses,
            observables=obs,
            pulse_duration=pulse_dur,
            washout_duration=wash_dur,
            sample_times=sample_times,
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
    ok_fixed = 0
    ok_joint = 0
    for idx, pname in enumerate(kinetic_names):
        sf = float(se_fixed[idx])
        sj = float(se_joint[idx])
        id_fixed = sf < rel_se_threshold
        id_joint = sj < rel_se_threshold
        if id_fixed:
            ok_fixed += 1
        if id_joint:
            ok_joint += 1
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
        "schedule_id": schedule_id,
        "label": spec["label"],
        "assay_ids": list(spec["assay_ids"]),
        "observables": list(obs),
        "stress_levels": list(doses),
        "pulse_duration": pulse_dur,
        "washout_duration": wash_dur,
        "has_washout_phase": wash_dur > 0.0,
        "sample_times": list(sample_times),
        "scalar_observation_count": int(y0.size),
        "condition_number_fixed_nuisance": round(cond_fixed, 2),
        "condition_number_joint_nuisance": round(cond_joint, 2),
        "well_conditioned_fixed_count": ok_fixed,
        "well_conditioned_joint_nuisance_count": ok_joint,
        "total_analyzed_parameters": n_kin,
        "blinded_parameters_joint": blinded_joint,
        "nuisance_rel_se": {
            "oma1_kd_efficacy_scale": round(float(se_joint[n_kin]), 4),
            "dele1_basal_state_shift": round(float(se_joint[n_kin + 1]), 4),
        },
        "parameter_table": per_param,
    }


def evaluate_washout_recovery_frontier(
    *,
    initial: CoupledInitialState,
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    schedule_ids: list[str] | tuple[str, ...] | None = None,
    assay_ids: list[str] | tuple[str, ...] | None = None,
    nominal_oma1_efficacy: float = 0.52,
    nominal_dele1_basal_shift: float = 0.26,
    noise_sd: float = 0.015,
    rel_se_threshold: float = 0.25,
    run_nonlinear_profiles: bool = True,
    profile_schedule_ids: tuple[str, ...] | list[str] | None = None,
    profile_target_parameters: tuple[str, ...] | list[str] | None = None,
    profile_nuisance_parameters: tuple[str, ...] | list[str] | None = None,
    relative_span: float = 0.50,
    grid_points: int = 5,
    max_nfev: int = 20,
    seed: int = 17,
    dt: float = 0.05,
    max_output_points: int = 301,
) -> dict[str, Any]:
    """Compare sustained-stress vs equal-budget pulse-washout schedules for joint 11-parameter & profile identifiability."""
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
    if not (2 <= max_output_points <= 5000):
        raise ValueError("max_output_points must lie within [2, 5000]")

    chosen_assays = _validate_assay_ids(assay_ids)
    catalog = _washout_schedule_catalog(chosen_assays)
    chosen_schedules = tuple(catalog.keys()) if schedule_ids is None else tuple(schedule_ids)
    if not chosen_schedules or len(set(chosen_schedules)) != len(chosen_schedules):
        raise ValueError("schedule_ids must be non-empty and unique")
    for sid in chosen_schedules:
        if sid not in catalog:
            raise ValueError(f"Unknown washout schedule_id: {sid}")

    kinetic_names = DEFAULT_ANALYZED_PARAMETERS
    fisher_reports: list[dict[str, Any]] = []
    fisher_by_id: dict[str, dict[str, Any]] = {}
    for sid in chosen_schedules:
        rep = _compute_joint_fisher_schur(
            schedule_id=sid,
            spec=catalog[sid],
            initial=initial,
            parameters=parameters,
            inputs=inputs,
            kinetic_names=kinetic_names,
            nominal_oma1_efficacy=nominal_oma1_efficacy,
            nominal_dele1_basal_shift=nominal_dele1_basal_shift,
            noise_sd=noise_sd,
            rel_se_threshold=rel_se_threshold,
            dt=dt,
            max_output_points=max_output_points,
        )
        fisher_reports.append(rep)
        fisher_by_id[sid] = rep

    nonlinear_profiles: dict[str, Any] = {}
    if run_nonlinear_profiles:
        default_prof = tuple(
            sid for sid in ("sustained_k3_ri11_288", "washout_k3_equal_288") if sid in catalog
        )
        prof_schedules = default_prof if profile_schedule_ids is None else tuple(profile_schedule_ids)
        if not prof_schedules or len(prof_schedules) > 4:
            raise ValueError("profile_schedule_ids must contain between 1 and 4 valid schedule_ids")
        for sid in prof_schedules:
            if sid not in catalog:
                raise ValueError(f"Unknown profile schedule_id: {sid}")
        prof_targets = validate_parameter_names(
            list(WASHOUT_DEFAULT_PROFILE_TARGETS if profile_target_parameters is None else profile_target_parameters)
        )
        prof_nuisances = validate_parameter_names(
            list(WASHOUT_DEFAULT_PROFILE_NUISANCES if profile_nuisance_parameters is None else profile_nuisance_parameters)
        )
        overlap = set(prof_targets) & set(prof_nuisances)
        if overlap:
            raise ValueError(f"profile_target_parameters and profile_nuisance_parameters must be disjoint: {sorted(overlap)}")

        arm_specs = _build_joint_nuisance_arm_specs(
            initial=initial,
            oma1_efficacy_scale=nominal_oma1_efficacy,
            dele1_basal_shift=nominal_dele1_basal_shift,
        )
        rng = np.random.default_rng(int(seed))
        for sid in prof_schedules:
            spec = catalog[sid]
            doses = tuple(spec["stress_levels"])
            obs = tuple(spec["observables"])
            pulse_dur = float(spec["pulse_duration"])
            wash_dur = float(spec["washout_duration"])
            sample_times = tuple(float(t) for t in spec["sample_times"])

            def _predict(
                p_obj: CoupledParameters,
                d_t: tuple[float, ...] = doses,
                o_t: tuple[str, ...] = obs,
                pd: float = pulse_dur,
                wd: float = wash_dur,
                st: tuple[float, ...] = sample_times,
            ) -> np.ndarray:
                return _simulate_piecewise_pulse_washout_stack(
                    arm_specs=arm_specs,
                    parameters=p_obj,
                    inputs=inputs,
                    stress_levels=d_t,
                    observables=o_t,
                    pulse_duration=pd,
                    washout_duration=wd,
                    sample_times=st,
                    dt=dt,
                    max_output_points=max_output_points,
                )

            y_true = _predict(parameters)
            y_obs = y_true + rng.normal(0.0, noise_sd, size=y_true.size)
            res = _solve_profile_likelihood(
                design_id=sid,
                predict_fn=_predict,
                y_obs=y_obs,
                observables=obs,
                parameters=parameters,
                target_parameters=prof_targets,
                nuisance_parameters=prof_nuisances,
                noise_sd=noise_sd,
                relative_span=relative_span,
                grid_points=grid_points,
                max_nfev=max_nfev,
            )
            nonlinear_profiles[sid] = {
                "schedule_id": sid,
                "observation_count": int(y_true.size),
                "nuisance_parameters_marginalized": list(prof_nuisances),
                "bounded_parameter_count": res["bounded_parameter_count"],
                "total_profiled": len(prof_targets),
                "profiles": {
                    pname: {
                        "classification": pdata["classification"],
                        "ci95_lower": pdata["ci95_lower"],
                        "ci95_upper": pdata["ci95_upper"],
                        "relative_ci95_width": pdata["relative_ci95_width"],
                        "max_delta_chi2": pdata["max_delta_chi2"],
                    }
                    for pname, pdata in res["profiles"].items()
                },
            }

    full_joint_schedules = [
        rep for rep in fisher_reports if rep["well_conditioned_joint_nuisance_count"] == rep["total_analyzed_parameters"]
    ]
    min_budget_full = (
        min(
            full_joint_schedules,
            key=lambda item: (item["scalar_observation_count"], item["condition_number_joint_nuisance"]),
        )
        if full_joint_schedules
        else None
    )

    return {
        "schema": WASHOUT_FRONTIER_SCHEMA,
        "integration_release": "4.101.0-RI12",
        "analysis_kind": "washout_recovery_11param_frontier",
        "protocol_class": "piecewise_stress_pulse_then_washout_recovery",
        "controls": {
            "assay_ids": list(chosen_assays),
            "nominal_oma1_efficacy": nominal_oma1_efficacy,
            "nominal_dele1_basal_shift": nominal_dele1_basal_shift,
            "noise_sd": noise_sd,
            "rel_se_threshold": rel_se_threshold,
            "run_nonlinear_profiles": run_nonlinear_profiles,
            "profile_nuisance_parameters": list(profile_nuisance_parameters or WASHOUT_DEFAULT_PROFILE_NUISANCES),
            "simulated_outputs_are_not_measurements": True,
        },
        "fisher_schur_schedules": fisher_reports,
        "nonlinear_nuisance_profiles": nonlinear_profiles,
        "summary": {
            "schedules_unlocking_all_11_joint": [item["schedule_id"] for item in full_joint_schedules],
            "minimum_equal_budget_11_of_11_schedule": (
                min_budget_full["schedule_id"] if min_budget_full is not None else None
            ),
            "sustained_288_summary": fisher_by_id.get("sustained_k3_ri11_288"),
            "washout_equal_288_summary": fisher_by_id.get("washout_k3_equal_288"),
        },
        "calibration_gate": {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": "Synthetic Fisher/profile washout-recovery design optimizes future pulse-chase experiments and performs no empirical calibration.",
        },
        "scientific_scope": {
            "statistics_computed_by_medusa": False,
            "parameter_calibration_performed": False,
            "mechanistic_validation_claimed": False,
            "clinical_use_authorized": False,
            "simulated_outputs_are_not_measurements": True,
        },
    }


def evaluate_washout_hypothesis_discrimination(
    *,
    initial: CoupledInitialState,
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    schedule_ids: list[str] | tuple[str, ...] | None = None,
    assay_ids: list[str] | tuple[str, ...] | None = None,
    kinetic_nuisance_parameters: list[str] | tuple[str, ...] | None = None,
    noise_sd: float = 0.015,
    mc_seeds: list[int] | tuple[int, ...] | None = (7, 19),
    max_nfev: int = 20,
    dt: float = 0.05,
    max_output_points: int = 301,
) -> dict[str, Any]:
    """Compare H1/H2/H3 separability (min KL NCP, Delta-BIC, MC confusion) under sustained vs pulse-washout schedules."""
    if not (0.001 <= noise_sd <= 0.25):
        raise ValueError("noise_sd must lie within [0.001, 0.25]")
    if not (10 <= max_nfev <= 100):
        raise ValueError("max_nfev must lie within [10, 100]")
    if not (2 <= max_output_points <= 5000):
        raise ValueError("max_output_points must lie within [2, 5000]")

    chosen_assays = _validate_assay_ids(assay_ids)
    kin_names = validate_parameter_names(
        list(WASHOUT_DEFAULT_HYPOTHESIS_NUISANCES if kinetic_nuisance_parameters is None else kinetic_nuisance_parameters)
    )
    catalog = _washout_schedule_catalog(chosen_assays)
    default_schedules = ("sustained_k3_ri11_288", "washout_k3_equal_288", "washout_k3_dense_384")
    chosen_schedules = default_schedules if schedule_ids is None else tuple(schedule_ids)
    if not chosen_schedules or len(set(chosen_schedules)) != len(chosen_schedules):
        raise ValueError("schedule_ids must be non-empty and unique")
    for sid in chosen_schedules:
        if sid not in catalog:
            raise ValueError(f"Unknown washout schedule_id: {sid}")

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

    schedule_reports: list[dict[str, Any]] = []
    for sid in chosen_schedules:
        spec = catalog[sid]
        doses = tuple(spec["stress_levels"])
        obs = tuple(spec["observables"])
        pulse_dur = float(spec["pulse_duration"])
        wash_dur = float(spec["washout_duration"])
        sample_times = tuple(float(t) for t in spec["sample_times"])

        def _predict_h(
            hyp_id: str,
            theta_vec: np.ndarray,
            d_t: tuple[float, ...] = doses,
            o_t: tuple[str, ...] = obs,
            pd: float = pulse_dur,
            wd: float = wash_dur,
            st: tuple[float, ...] = sample_times,
        ) -> np.ndarray:
            p_obj = replace(parameters, **{name: float(val) for name, val in zip(kin_names, theta_vec[:n_kin])})
            arms = _build_hypothesis_arms(hypothesis_id=hyp_id, initial=initial, hyp_params=theta_vec[n_kin:])
            return _simulate_piecewise_pulse_washout_stack(
                arm_specs=arms,
                parameters=p_obj,
                inputs=inputs,
                stress_levels=d_t,
                observables=o_t,
                pulse_duration=pd,
                washout_duration=wd,
                sample_times=st,
                dt=dt,
                max_output_points=max_output_points,
            )

        noiseless_vecs = {hid: _predict_h(hid, truth_vecs[hid]) for hid in HYPOTHESIS_IDS}
        n_obs = int(next(iter(noiseless_vecs.values())).size)
        log_n = math.log(max(n_obs, 1))

        ncp_matrix: dict[str, dict[str, float]] = {}
        min_pairwise_ncp = float("inf")
        min_expected_dbic = float("inf")
        max_err_bound = 0.0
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
                min_expected_dbic = min(min_expected_dbic, expected_dbic)
                err_b = float(norm.sf(math.sqrt(max(lam, 0.0)) / 2.0))
                max_err_bound = max(max_err_bound, err_b)
            ncp_matrix[t_h] = row_ncp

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
        unlocked = (min_expected_dbic >= 6.0) and (mc_acc is None or mc_acc >= 0.9999)
        schedule_reports.append(
            {
                "schedule_id": sid,
                "label": spec["label"],
                "pulse_duration": pulse_dur,
                "washout_duration": wash_dur,
                "has_washout_phase": wash_dur > 0.0,
                "sample_times": list(sample_times),
                "observation_count": n_obs,
                "kl_noncentrality_matrix": ncp_matrix,
                "min_pairwise_noncentrality": round(min_pairwise_ncp, 3),
                "min_expected_delta_bic": round(min_expected_dbic, 3),
                "max_theoretical_pairwise_confusion_error": round(max_err_bound, 4),
                "mc_seed_count": len(seeds),
                "mc_accuracy": mc_acc,
                "mc_median_delta_bic_margin": round(float(np.median(margins)), 3) if margins else None,
                "mc_confusion_matrix": confusion if total_trials else None,
                "strong_bic_separability_unlocked": unlocked,
            }
        )

    strongest = max(
        schedule_reports,
        key=lambda item: (item["min_expected_delta_bic"], item["min_pairwise_noncentrality"]),
    )
    by_id = {item["schedule_id"]: item for item in schedule_reports}
    sustained_base = by_id.get("sustained_k3_ri11_288")
    washout_eq = by_id.get("washout_k3_equal_288")
    ncp_gain = (
        round(
            washout_eq["min_pairwise_noncentrality"] / max(sustained_base["min_pairwise_noncentrality"], 1e-12),
            3,
        )
        if sustained_base is not None and washout_eq is not None
        else None
    )

    return {
        "schema": WASHOUT_DISCRIMINATION_SCHEMA,
        "integration_release": "4.101.0-RI12",
        "analysis_kind": "washout_competing_hypothesis_bic",
        "controls": {
            "assay_ids": list(chosen_assays),
            "kinetic_nuisance_parameters": list(kin_names),
            "noise_sd": noise_sd,
            "mc_seeds": list(seeds),
            "max_nfev": max_nfev,
            "simulated_outputs_are_not_measurements": True,
        },
        "schedules": schedule_reports,
        "summary": {
            "strongest_separating_schedule": strongest["schedule_id"],
            "equal_budget_washout_min_ncp_gain_over_sustained": ncp_gain,
            "sustained_288": sustained_base,
            "washout_equal_288": washout_eq,
        },
        "calibration_gate": {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": "Synthetic pulse-washout model selection optimizes future discriminating experiments and performs no empirical fitting.",
        },
        "scientific_scope": {
            "statistics_computed_by_medusa": False,
            "parameter_calibration_performed": False,
            "mechanistic_validation_claimed": False,
            "clinical_use_authorized": False,
            "simulated_outputs_are_not_measurements": True,
        },
    }

