"""Compact washout-recovery Pareto compression and heteroscedastic GLS/minimax-KL allocation."""

from __future__ import annotations

from dataclasses import replace
from itertools import combinations
import math
from typing import Any

import numpy as np
from scipy.optimize import least_squares, minimize
from scipy.stats import norm

from .coupled import CoupledInitialState, CoupledInputs, CoupledParameters
from .design_optimizer import ATOMIC_ASSAY_IDS, validate_stress_levels
from .hypothesis_identifiability import (
    HYPOTHESIS_IDS,
    _build_hypothesis_arms,
    _build_joint_nuisance_arm_specs,
    validate_parameter_names,
)
from .identifiability import DEFAULT_ANALYZED_PARAMETERS, OBSERVATION_LAYERS
from .practical_identifiability import CANDIDATE_LAB_ASSAYS
from .washout_recovery_design import (
    WASHOUT_DEFAULT_HYPOTHESIS_NUISANCES,
    _simulate_piecewise_pulse_washout_stack,
    _validate_assay_ids,
)

COMPACT_WASHOUT_PARETO_SCHEMA = "medusa.biology.coupled_compact_washout_pareto.v1"
HETEROSCEDASTIC_GLS_SCHEMA = "medusa.biology.coupled_heteroscedastic_washout_gls.v1"

DEFAULT_MINIMAL_WASHOUT_ASSAYS: tuple[str, ...] = (
    "bioenergetics_ocr_atp",
    "proteostasis_chaperone_burden",
    "mitochondrial_damage_mitophagy",
)
DEFAULT_COMPACT_WASHOUT_DOSES: tuple[float, ...] = (0.0, 0.8)
DEFAULT_COMPACT_WASHOUT_TIMES: tuple[float, ...] = (1.5, 6.0, 14.0)
DEFAULT_GSE134986_ARM_VARIANCE_RATIOS: dict[str, float] = {
    "baseline_stress": 1.0,
    "OMA1_KD_probe": 1.161123,
    "DELE1_KD_probe": 3.284214,
    "HRI_KD_probe": 1.798081,
}


def _canonical_pareto_schedules(observables: tuple[str, ...]) -> tuple[dict[str, Any], ...]:
    return (
        {
            "schedule_id": "sustained_k3_ri11_288",
            "label": "Sustained RI11 baseline (3 doses x 3 timepoints)",
            "stress_levels": (0.25, 0.5, 1.0),
            "pulse_duration": 15.0,
            "washout_duration": 0.0,
            "sample_times": (1.5, 6.0, 14.0),
            "observables": observables,
        },
        {
            "schedule_id": "washout_k3_full_288",
            "label": "Full washout grid (3 doses x 3 timepoints)",
            "stress_levels": (0.0, 0.4, 0.8),
            "pulse_duration": 3.0,
            "washout_duration": 12.0,
            "sample_times": (1.5, 6.0, 14.0),
            "observables": observables,
        },
        {
            "schedule_id": "washout_k3_compact_192",
            "label": "Compact washout grid (2 doses [0.0, 0.8] x 3 timepoints)",
            "stress_levels": (0.0, 0.8),
            "pulse_duration": 3.0,
            "washout_duration": 12.0,
            "sample_times": (1.5, 6.0, 14.0),
            "observables": observables,
        },
        {
            "schedule_id": "washout_k3_twopoint_128",
            "label": "Two-timepoint washout grid (2 doses [0.0, 0.8] x t=[3.0, 14.0])",
            "stress_levels": (0.0, 0.8),
            "pulse_duration": 3.0,
            "washout_duration": 12.0,
            "sample_times": (3.0, 14.0),
            "observables": observables,
        },
        {
            "schedule_id": "washout_k3_single_dose_96",
            "label": "Single-dose washout grid (1 dose [0.8] x 3 timepoints)",
            "stress_levels": (0.8,),
            "pulse_duration": 3.0,
            "washout_duration": 12.0,
            "sample_times": (1.5, 6.0, 14.0),
            "observables": observables,
        },
    )


def _compute_arm_block_jacobian(
    *,
    arm_specs: tuple[tuple[str, CoupledInitialState, Any], ...],
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    kinetic_names: tuple[str, ...],
    nominal_oma1_efficacy: float,
    nominal_dele1_basal_shift: float,
    stress_levels: tuple[float, ...],
    observables: tuple[str, ...],
    pulse_duration: float,
    washout_duration: float,
    sample_times: tuple[float, ...],
    dt: float,
    max_output_points: int,
) -> tuple[dict[str, np.ndarray], np.ndarray]:
    """Compute unscaled central-difference parameter+nuisance Jacobians partitioned by arm."""
    initial = arm_specs[0][1]
    theta_kin = np.asarray([float(getattr(parameters, n)) for n in kinetic_names], dtype=float)
    theta_all = np.concatenate([theta_kin, np.asarray([nominal_oma1_efficacy, nominal_dele1_basal_shift], dtype=float)])
    n_kin = len(kinetic_names)

    def _eval_arm(single_arm_idx: int, vec: np.ndarray) -> np.ndarray:
        p_obj = replace(parameters, **{name: float(val) for name, val in zip(kinetic_names, vec[:n_kin])})
        arms = _build_joint_nuisance_arm_specs(
            initial=initial,
            oma1_efficacy_scale=float(vec[n_kin]),
            dele1_basal_shift=float(vec[n_kin + 1]),
        )
        return _simulate_piecewise_pulse_washout_stack(
            arm_specs=(arms[single_arm_idx],),
            parameters=p_obj,
            inputs=inputs,
            stress_levels=stress_levels,
            observables=observables,
            pulse_duration=pulse_duration,
            washout_duration=washout_duration,
            sample_times=sample_times,
            dt=dt,
            max_output_points=max_output_points,
        )

    jac_by_arm: dict[str, np.ndarray] = {}
    eps = 1e-4
    for a_idx, (arm_id, _, _) in enumerate(arm_specs):
        y0 = _eval_arm(a_idx, theta_all)
        jac = np.zeros((y0.size, theta_all.size), dtype=float)
        for col in range(theta_all.size):
            step_vec = np.zeros_like(theta_all)
            step = eps * max(1.0, abs(float(theta_all[col])))
            step_vec[col] = step
            jac[:, col] = (_eval_arm(a_idx, theta_all + step_vec) - _eval_arm(a_idx, theta_all - step_vec)) / (2.0 * step)
        jac_by_arm[arm_id] = jac * theta_all[None, :]
    return jac_by_arm, theta_all


def _summarize_weighted_fisher(
    *,
    arm_ids: tuple[str, ...],
    jac_by_arm: dict[str, np.ndarray],
    kinetic_names: tuple[str, ...],
    noise_sd: float,
    var_ratios: dict[str, float],
    rep_weights: dict[str, float],
    rel_se_threshold: float,
) -> dict[str, Any]:
    """Compute GLS CRLB, naive OLS, and Huber-White sandwich covariances under arm heteroscedasticity."""
    n_kin = len(kinetic_names)
    j_stack = np.vstack([jac_by_arm[aid] for aid in arm_ids])
    var_vec = np.concatenate(
        [
            np.full(
                jac_by_arm[aid].shape[0],
                (float(noise_sd) ** 2) * float(var_ratios[aid]) / max(float(rep_weights[aid]), 1e-6),
                dtype=float,
            )
            for aid in arm_ids
        ]
    )
    inv_sd = 1.0 / np.sqrt(np.maximum(var_vec, 1e-18))
    jac_gls = j_stack * inv_sd[:, None]
    svals_gls = np.linalg.svd(jac_gls, compute_uv=False)
    svals_fixed = np.linalg.svd(jac_gls[:, :n_kin], compute_uv=False)
    cond_gls = float(svals_gls[0] / max(float(svals_gls[-1]), 1e-12))
    cond_fixed = float(svals_fixed[0] / max(float(svals_fixed[-1]), 1e-12))

    fisher_gls = jac_gls.T @ jac_gls
    cov_gls = np.linalg.pinv(fisher_gls, rcond=1e-12)
    cov_gls_fixed = np.linalg.pinv(fisher_gls[:n_kin, :n_kin], rcond=1e-12)
    se_gls = np.sqrt(np.clip(np.diag(cov_gls), 0.0, 1e12))
    se_gls_fixed = np.sqrt(np.clip(np.diag(cov_gls_fixed), 0.0, 1e12))

    bread_inv = np.linalg.pinv(j_stack.T @ j_stack, rcond=1e-12)
    meat = j_stack.T @ (var_vec[:, None] * j_stack)
    cov_sandwich = bread_inv @ meat @ bread_inv
    se_sandwich = np.sqrt(np.clip(np.diag(cov_sandwich), 0.0, 1e12))
    cov_naive_ref = (float(noise_sd) ** 2) * bread_inv
    se_naive_ref = np.sqrt(np.clip(np.diag(cov_naive_ref), 0.0, 1e12))
    pooled_var = float(np.mean(var_vec))
    cov_naive_pooled = pooled_var * bread_inv
    se_naive_pooled = np.sqrt(np.clip(np.diag(cov_naive_pooled), 0.0, 1e12))

    all_names = list(kinetic_names) + ["oma1_efficacy_scale", "dele1_basal_state_shift"]
    per_param: dict[str, dict[str, Any]] = {}
    ok_joint = 0
    ok_fixed = 0
    ok_sandwich = 0
    blinded: list[str] = []
    for idx, pname in enumerate(kinetic_names):
        sg = float(se_gls[idx])
        sf = float(se_gls_fixed[idx])
        ss = float(se_sandwich[idx])
        if sg < rel_se_threshold:
            ok_joint += 1
        else:
            blinded.append(pname)
        if sf < rel_se_threshold:
            ok_fixed += 1
        if ss < rel_se_threshold:
            ok_sandwich += 1
        per_param[pname] = {
            "rel_se_gls_crlb": round(sg, 4),
            "rel_se_fixed_nuisance_gls": round(sf, 4),
            "rel_se_huber_white_sandwich": round(ss, 4),
            "rel_se_naive_ols_ref": round(float(se_naive_ref[idx]), 4),
            "rel_se_naive_ols_pooled": round(float(se_naive_pooled[idx]), 4),
            "se_underestimation_vs_ref_pct": round((ss / max(float(se_naive_ref[idx]), 1e-12) - 1.0) * 100.0, 2),
            "se_underestimation_vs_pooled_pct": round((ss / max(float(se_naive_pooled[idx]), 1e-12) - 1.0) * 100.0, 2),
            "gls_se_reduction_vs_sandwich_pct": round((1.0 - sg / max(ss, 1e-12)) * 100.0, 2),
            "well_conditioned_gls": sg < rel_se_threshold,
            "well_conditioned_sandwich": ss < rel_se_threshold,
        }

    nuisance_diag: dict[str, dict[str, float]] = {}
    for offset, nname in enumerate(("oma1_efficacy_scale", "dele1_basal_state_shift"), start=n_kin):
        sg = float(se_gls[offset])
        ss = float(se_sandwich[offset])
        snr = float(se_naive_ref[offset])
        snp = float(se_naive_pooled[offset])
        nuisance_diag[nname] = {
            "rel_se_gls_crlb": round(sg, 4),
            "rel_se_huber_white_sandwich": round(ss, 4),
            "rel_se_naive_ols_ref": round(snr, 4),
            "rel_se_naive_ols_pooled": round(snp, 4),
            "se_underestimation_vs_ref_pct": round((ss / max(snr, 1e-12) - 1.0) * 100.0, 2),
            "gls_se_reduction_vs_sandwich_pct": round((1.0 - sg / max(ss, 1e-12)) * 100.0, 2),
        }

    lev_ratios = np.sqrt(np.diag(cov_sandwich) / np.maximum(np.diag(cov_naive_ref), 1e-18))
    worst_param_idx = int(np.argmax(lev_ratios))
    eff_gain_vals = [1.0 - float(se_gls[i]) / max(float(se_sandwich[i]), 1e-12) for i in range(n_kin)]
    return {
        "scalar_observation_count": int(j_stack.shape[0]),
        "total_analyzed_parameters": n_kin,
        "well_conditioned_joint_nuisance_count": ok_joint,
        "well_conditioned_fixed_nuisance_count": ok_fixed,
        "well_conditioned_sandwich_count": ok_sandwich,
        "blinded_joint_parameters": blinded,
        "condition_number_joint_nuisance": round(cond_gls, 2),
        "condition_number_fixed_nuisance": round(cond_fixed, 2),
        "max_relative_se_gls": round(float(np.max(se_gls[:n_kin])), 4),
        "max_relative_se_sandwich": round(float(np.max(se_sandwich[:n_kin])), 4),
        "mean_leverage_se_inflation_vs_ref": round(float(np.mean(lev_ratios)), 4),
        "worst_se_underestimation_parameter": all_names[worst_param_idx],
        "worst_se_underestimation_vs_ref_pct": round((float(lev_ratios[worst_param_idx]) - 1.0) * 100.0, 2),
        "max_gls_se_reduction_vs_sandwich_pct": round(float(max(eff_gain_vals) * 100.0), 2),
        "isr_deactivation_rate_rel_se_gls": per_param["isr_deactivation_rate"]["rel_se_gls_crlb"]
        if "isr_deactivation_rate" in per_param
        else None,
        "per_parameter": per_param,
        "nuisance_parameters": nuisance_diag,
    }


def _evaluate_weighted_hypothesis_kl(
    *,
    initial: CoupledInitialState,
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    kin_names: tuple[str, ...],
    doses: tuple[float, ...],
    observables: tuple[str, ...],
    pulse_duration: float,
    washout_duration: float,
    sample_times: tuple[float, ...],
    noise_sd: float,
    var_ratios: dict[str, float],
    rep_weights: dict[str, float],
    max_nfev: int,
    dt: float,
    max_output_points: int,
    initial_guesses: dict[tuple[str, str], np.ndarray] | None = None,
    pair_subset: tuple[tuple[str, str], ...] | None = None,
) -> dict[str, Any]:
    """Compute exact pairwise nuisance-profiled KL non-centrality under weighted variance."""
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

    ref_arms = _build_hypothesis_arms(hypothesis_id="H1_partial_oma1_leakage", initial=initial, hyp_params=truth_vecs["H1_partial_oma1_leakage"][n_kin:])
    arm_order = tuple(a[0] for a in ref_arms)
    per_arm_len = len(doses) * len(sample_times) * len(observables)
    sd_vec = np.concatenate(
        [
            np.full(
                per_arm_len,
                float(noise_sd) * math.sqrt(float(var_ratios[aid]) / max(float(rep_weights[aid]), 1e-6)),
                dtype=float,
            )
            for aid in arm_order
        ]
    )

    def _predict_h(hyp_id: str, theta_vec: np.ndarray) -> np.ndarray:
        p_obj = replace(parameters, **{name: float(val) for name, val in zip(kin_names, theta_vec[:n_kin])})
        arms = _build_hypothesis_arms(hypothesis_id=hyp_id, initial=initial, hyp_params=theta_vec[n_kin:])
        return _simulate_piecewise_pulse_washout_stack(
            arm_specs=arms,
            parameters=p_obj,
            inputs=inputs,
            stress_levels=doses,
            observables=observables,
            pulse_duration=pulse_duration,
            washout_duration=washout_duration,
            sample_times=sample_times,
            dt=dt,
            max_output_points=max_output_points,
        )

    noiseless = {hid: _predict_h(hid, truth_vecs[hid]) for hid in HYPOTHESIS_IDS}
    n_obs = int(sd_vec.size)
    log_n = math.log(max(n_obs, 1))
    ncp_matrix: dict[str, dict[str, float]] = {}
    min_ncp = float("inf")
    min_dbic = float("inf")
    weakest_pair = None
    max_err = 0.0
    fitted_cand_vecs: dict[tuple[str, str], np.ndarray] = {}

    for t_h in HYPOTHESIS_IDS:
        y_true = noiseless[t_h]
        k_true = bounds_map[t_h][2]
        row: dict[str, float] = {}
        for c_h in HYPOTHESIS_IDS:
            if c_h == t_h:
                row[c_h] = 0.0
                continue
            if pair_subset is not None and (t_h, c_h) not in pair_subset:
                continue
            lb, ub, k_cand = bounds_map[c_h]
            x0 = truth_vecs[c_h] if initial_guesses is None or (t_h, c_h) not in initial_guesses else np.clip(initial_guesses[(t_h, c_h)], lb + 1e-6, ub - 1e-6)
            fit = least_squares(
                lambda v, ch=c_h, yt=y_true: (_predict_h(ch, v) - yt) / sd_vec,
                x0,
                bounds=(lb, ub),
                method="trf",
                diff_step=1e-4,
                ftol=2e-3,
                xtol=2e-3,
                gtol=2e-3,
                max_nfev=max_nfev,
            )
            lam = float(np.sum(fit.fun ** 2))
            row[c_h] = round(lam, 3)
            fitted_cand_vecs[(t_h, c_h)] = fit.x
            expected_dbic = lam + (k_cand - k_true) * log_n
            min_dbic = min(min_dbic, expected_dbic)
            err_b = float(norm.sf(math.sqrt(max(lam, 0.0)) / 2.0))
            max_err = max(max_err, err_b)
            if lam < min_ncp:
                min_ncp = lam
                weakest_pair = f"{t_h}__vs__{c_h}"
        ncp_matrix[t_h] = row

    return {
        "observation_count": n_obs,
        "kl_noncentrality_matrix": ncp_matrix,
        "min_pairwise_kl_ncp": round(min_ncp, 3),
        "weakest_hypothesis_pair": weakest_pair,
        "min_expected_delta_bic": round(min_dbic, 3),
        "max_pairwise_error_bound": round(max_err, 6),
        "strong_discrimination_unlocked": bool(min_dbic >= 6.0 and max_err <= 0.065),
        "_internals": {
            "arm_order": arm_order,
            "per_arm_len": per_arm_len,
            "truth_vecs": truth_vecs,
            "bounds_map": bounds_map,
            "noiseless": noiseless,
            "fitted_cand_vecs": fitted_cand_vecs,
            "predict_fn": _predict_h,
        },
    }


def evaluate_compact_washout_pareto_frontier(
    *,
    initial: CoupledInitialState,
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    analyzed_parameters: list[str] | tuple[str, ...] | None = None,
    assay_ids: list[str] | tuple[str, ...] | None = None,
    schedule_ids: list[str] | tuple[str, ...] | None = None,
    nominal_oma1_efficacy: float = 0.25,
    nominal_dele1_basal_shift: float = 0.25,
    noise_sd: float = 0.015,
    rel_se_threshold: float = 0.35,
    kinetic_nuisance_parameters: list[str] | tuple[str, ...] | None = None,
    max_nfev: int = 12,
    dt: float = 0.05,
    max_output_points: int = 301,
) -> dict[str, Any]:
    """Enumerate minimal k<=4 assay subsets and compact pulse-washout dose/time Pareto schedules."""
    if not (0.001 <= noise_sd <= 0.25):
        raise ValueError("noise_sd must lie within [0.001, 0.25]")
    if not (0.05 <= rel_se_threshold <= 2.0):
        raise ValueError("rel_se_threshold must lie within [0.05, 2.0]")
    if not (8 <= max_nfev <= 100):
        raise ValueError("max_nfev must lie within [8, 100]")

    analyzed = validate_parameter_names(list(DEFAULT_ANALYZED_PARAMETERS if analyzed_parameters is None else analyzed_parameters))
    hyp_kin = validate_parameter_names(
        list(WASHOUT_DEFAULT_HYPOTHESIS_NUISANCES if kinetic_nuisance_parameters is None else kinetic_nuisance_parameters)
    )
    chosen_assays = _validate_assay_ids(DEFAULT_MINIMAL_WASHOUT_ASSAYS if assay_ids is None else assay_ids)
    chosen_obs = tuple(dict.fromkeys(OBSERVATION_LAYERS["transcript_proxies_only"] + sum((CANDIDATE_LAB_ASSAYS[a]["observables"] for a in chosen_assays), ())))
    arm_specs = _build_joint_nuisance_arm_specs(
        initial=initial,
        oma1_efficacy_scale=nominal_oma1_efficacy,
        dele1_basal_shift=nominal_dele1_basal_shift,
    )
    arm_ids = tuple(a[0] for a in arm_specs)
    unit_vars = {aid: 1.0 for aid in arm_ids}
    unit_reps = {aid: 1.0 for aid in arm_ids}

    # 1) Exhaustive k=1..4 assay subset scan on full washout schedule (3 doses x 3 times)
    base_obs = OBSERVATION_LAYERS["transcript_proxies_only"]
    base_jac, _ = _compute_arm_block_jacobian(
        arm_specs=arm_specs,
        parameters=parameters,
        inputs=inputs,
        kinetic_names=analyzed,
        nominal_oma1_efficacy=nominal_oma1_efficacy,
        nominal_dele1_basal_shift=nominal_dele1_basal_shift,
        stress_levels=(0.0, 0.4, 0.8),
        observables=base_obs,
        pulse_duration=3.0,
        washout_duration=12.0,
        sample_times=(1.5, 6.0, 14.0),
        dt=dt,
        max_output_points=max_output_points,
    )
    assay_jacs: dict[str, dict[str, np.ndarray]] = {}
    for aid in ATOMIC_ASSAY_IDS:
        assay_jacs[aid], _ = _compute_arm_block_jacobian(
            arm_specs=arm_specs,
            parameters=parameters,
            inputs=inputs,
            kinetic_names=analyzed,
            nominal_oma1_efficacy=nominal_oma1_efficacy,
            nominal_dele1_basal_shift=nominal_dele1_basal_shift,
            stress_levels=(0.0, 0.4, 0.8),
            observables=tuple(CANDIDATE_LAB_ASSAYS[aid]["observables"]),
            pulse_duration=3.0,
            washout_duration=12.0,
            sample_times=(1.5, 6.0, 14.0),
            dt=dt,
            max_output_points=max_output_points,
        )

    subset_scan: list[dict[str, Any]] = []
    minimal_11_subsets: list[list[str]] = []
    for k in range(1, len(ATOMIC_ASSAY_IDS) + 1):
        for combo in combinations(ATOMIC_ASSAY_IDS, k):
            merged_arm_jac = {
                a: np.vstack([base_jac[a]] + [assay_jacs[aid][a] for aid in combo])
                for a in arm_ids
            }
            fisher = _summarize_weighted_fisher(
                arm_ids=arm_ids,
                jac_by_arm=merged_arm_jac,
                kinetic_names=analyzed,
                noise_sd=noise_sd,
                var_ratios=unit_vars,
                rep_weights=unit_reps,
                rel_se_threshold=rel_se_threshold,
            )
            full_11 = fisher["well_conditioned_joint_nuisance_count"] == fisher["total_analyzed_parameters"]
            if full_11 and k <= 3:
                minimal_11_subsets.append(list(combo))
            subset_scan.append(
                {
                    "assay_count": k,
                    "assay_ids": list(combo),
                    "scalar_observation_count": fisher["scalar_observation_count"],
                    "well_conditioned_joint_nuisance_count": fisher["well_conditioned_joint_nuisance_count"],
                    "total_analyzed_parameters": fisher["total_analyzed_parameters"],
                    "full_11_of_11_identifiable": full_11,
                    "condition_number_joint_nuisance": fisher["condition_number_joint_nuisance"],
                    "max_relative_se": fisher["max_relative_se_gls"],
                    "blinded_joint_parameters": fisher["blinded_joint_parameters"],
                }
            )

    # 2) Dose x time compression Pareto frontier for chosen_obs
    all_specs = _canonical_pareto_schedules(chosen_obs)
    spec_by_id = {s["schedule_id"]: s for s in all_specs}
    chosen_schedules = list(spec_by_id) if schedule_ids is None else list(schedule_ids)
    if not chosen_schedules or len(set(chosen_schedules)) != len(chosen_schedules):
        raise ValueError("schedule_ids must be non-empty and unique")
    unknown_sched = sorted(set(chosen_schedules) - set(spec_by_id))
    if unknown_sched:
        raise ValueError(f"Unknown Pareto schedule_id(s): {', '.join(unknown_sched)}")

    pareto_reports: list[dict[str, Any]] = []
    warm_guesses: dict[tuple[str, str], np.ndarray] | None = None
    for sid in chosen_schedules:
        spec = spec_by_id[sid]
        jac_by_arm, _ = _compute_arm_block_jacobian(
            arm_specs=arm_specs,
            parameters=parameters,
            inputs=inputs,
            kinetic_names=analyzed,
            nominal_oma1_efficacy=nominal_oma1_efficacy,
            nominal_dele1_basal_shift=nominal_dele1_basal_shift,
            stress_levels=tuple(spec["stress_levels"]),
            observables=tuple(spec["observables"]),
            pulse_duration=float(spec["pulse_duration"]),
            washout_duration=float(spec["washout_duration"]),
            sample_times=tuple(spec["sample_times"]),
            dt=dt,
            max_output_points=max_output_points,
        )
        fisher = _summarize_weighted_fisher(
            arm_ids=arm_ids,
            jac_by_arm=jac_by_arm,
            kinetic_names=analyzed,
            noise_sd=noise_sd,
            var_ratios=unit_vars,
            rep_weights=unit_reps,
            rel_se_threshold=rel_se_threshold,
        )
        kl = _evaluate_weighted_hypothesis_kl(
            initial=initial,
            parameters=parameters,
            inputs=inputs,
            kin_names=hyp_kin,
            doses=tuple(spec["stress_levels"]),
            observables=tuple(spec["observables"]),
            pulse_duration=float(spec["pulse_duration"]),
            washout_duration=float(spec["washout_duration"]),
            sample_times=tuple(spec["sample_times"]),
            noise_sd=noise_sd,
            var_ratios=unit_vars,
            rep_weights=unit_reps,
            max_nfev=max_nfev if warm_guesses is not None else max(max_nfev, 18),
            dt=dt,
            max_output_points=max_output_points,
            initial_guesses=warm_guesses,
        )
        if spec["schedule_id"] == "washout_k3_full_288":
            warm_guesses = dict(kl["_internals"]["fitted_cand_vecs"])
        kl.pop("_internals", None)
        pareto_reports.append(
            {
                "schedule_id": spec["schedule_id"],
                "label": spec["label"],
                "stress_levels": list(spec["stress_levels"]),
                "pulse_duration": float(spec["pulse_duration"]),
                "washout_duration": float(spec["washout_duration"]),
                "sample_times": list(spec["sample_times"]),
                "scalar_observation_count": fisher["scalar_observation_count"],
                "budget_reduction_vs_288_pct": round((1.0 - fisher["scalar_observation_count"] / 288.0) * 100.0, 2),
                "well_conditioned_joint_nuisance_count": fisher["well_conditioned_joint_nuisance_count"],
                "total_analyzed_parameters": fisher["total_analyzed_parameters"],
                "condition_number_joint_nuisance": fisher["condition_number_joint_nuisance"],
                "max_relative_se": fisher["max_relative_se_gls"],
                "isr_deactivation_rate_rel_se": fisher["isr_deactivation_rate_rel_se_gls"],
                "blinded_joint_parameters": fisher["blinded_joint_parameters"],
                "min_pairwise_kl_ncp": kl["min_pairwise_kl_ncp"],
                "weakest_hypothesis_pair": kl["weakest_hypothesis_pair"],
                "min_expected_delta_bic": kl["min_expected_delta_bic"],
                "max_pairwise_error_bound": kl["max_pairwise_error_bound"],
                "strong_discrimination_unlocked": kl["strong_discrimination_unlocked"],
            }
        )

    # Mark Pareto-nondominated schedules on (minimize obs_count, maximize min_pairwise_kl_ncp, maximize well_conditioned)
    for row in pareto_reports:
        dominated = any(
            other["schedule_id"] != row["schedule_id"]
            and other["scalar_observation_count"] <= row["scalar_observation_count"]
            and other["min_pairwise_kl_ncp"] >= row["min_pairwise_kl_ncp"]
            and other["well_conditioned_joint_nuisance_count"] >= row["well_conditioned_joint_nuisance_count"]
            and (
                other["scalar_observation_count"] < row["scalar_observation_count"]
                or other["min_pairwise_kl_ncp"] > row["min_pairwise_kl_ncp"]
                or other["well_conditioned_joint_nuisance_count"] > row["well_conditioned_joint_nuisance_count"]
            )
            for other in pareto_reports
        )
        row["pareto_optimal"] = not dominated

    full_11_schedules = [r for r in pareto_reports if r["well_conditioned_joint_nuisance_count"] == r["total_analyzed_parameters"]]
    min_full = min(full_11_schedules, key=lambda r: (r["scalar_observation_count"], -r["min_pairwise_kl_ncp"])) if full_11_schedules else None
    strong_11_schedules = [r for r in full_11_schedules if r["strong_discrimination_unlocked"]]
    min_strong_11 = min(strong_11_schedules, key=lambda r: (r["scalar_observation_count"], -r["min_pairwise_kl_ncp"])) if strong_11_schedules else None
    by_sid = {r["schedule_id"]: r for r in pareto_reports}
    sustained_dom = bool(
        "sustained_k3_ri11_288" in by_sid
        and not by_sid["sustained_k3_ri11_288"]["pareto_optimal"]
    )

    return {
        "schema": COMPACT_WASHOUT_PARETO_SCHEMA,
        "integration_release": "4.102.0-RI13",
        "analysis_kind": "compact_washout_assay_and_budget_pareto",
        "controls": {
            "assay_ids": list(chosen_assays),
            "observables": list(chosen_obs),
            "schedule_ids": chosen_schedules,
            "nominal_oma1_efficacy": nominal_oma1_efficacy,
            "nominal_dele1_basal_shift": nominal_dele1_basal_shift,
            "noise_sd": noise_sd,
            "rel_se_threshold": rel_se_threshold,
            "simulated_outputs_are_not_measurements": True,
        },
        "exhaustive_k1_to_4_assay_subset_scan": subset_scan,
        "schedule_pareto_frontier": pareto_reports,
        "summary": {
            "unique_k_le_3_full_11_subsets": minimal_11_subsets,
            "minimum_11_of_11_pareto_schedule": min_full["schedule_id"] if min_full is not None else None,
            "minimum_11_of_11_observation_count": min_full["scalar_observation_count"] if min_full is not None else None,
            "minimum_11_of_11_min_pairwise_kl_ncp": min_full["min_pairwise_kl_ncp"] if min_full is not None else None,
            "minimum_11_of_11_and_strong_discrimination_schedule": (
                min_strong_11["schedule_id"] if min_strong_11 is not None else None
            ),
            "minimum_strong_11_observation_count": (
                min_strong_11["scalar_observation_count"] if min_strong_11 is not None else None
            ),
            "minimum_strong_11_min_pairwise_kl_ncp": (
                min_strong_11["min_pairwise_kl_ncp"] if min_strong_11 is not None else None
            ),
            "sustained_dominated_by_equal_budget_washout": sustained_dom,
            "pareto_optimal_schedule_ids": [r["schedule_id"] for r in pareto_reports if r["pareto_optimal"]],
        },
        "calibration_gate": {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": "Synthetic Fisher/KL Pareto frontier analysis informs future experimental design and performs no calibration.",
        },
        "scientific_scope": {
            "statistics_computed_by_medusa": False,
            "parameter_calibration_performed": False,
            "mechanistic_validation_claimed": False,
            "clinical_use_authorized": False,
        },
    }


def evaluate_heteroscedastic_gls_reallocation(
    *,
    initial: CoupledInitialState,
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    arm_variance_ratios: dict[str, float] | None = None,
    analyzed_parameters: list[str] | tuple[str, ...] | None = None,
    assay_ids: list[str] | tuple[str, ...] | None = None,
    stress_levels: list[float] | tuple[float, ...] | None = None,
    pulse_duration: float = 3.0,
    washout_duration: float = 12.0,
    sample_times: list[float] | tuple[float, ...] | None = None,
    nominal_oma1_efficacy: float = 0.25,
    nominal_dele1_basal_shift: float = 0.25,
    noise_sd: float = 0.015,
    rel_se_threshold: float = 0.35,
    min_arm_replicate_fraction: float = 0.30,
    kinetic_nuisance_parameters: list[str] | tuple[str, ...] | None = None,
    max_nfev: int = 12,
    dt: float = 0.05,
    max_output_points: int = 301,
) -> dict[str, Any]:
    """Quantify OLS-vs-GLS CRLB loss under arm heteroscedasticity and optimize equal-budget Minimax-KL allocation."""
    if not (0.001 <= noise_sd <= 0.25):
        raise ValueError("noise_sd must lie within [0.001, 0.25]")
    if not (0.05 <= rel_se_threshold <= 2.0):
        raise ValueError("rel_se_threshold must lie within [0.05, 2.0]")
    if not (0.10 <= min_arm_replicate_fraction <= 0.80):
        raise ValueError("min_arm_replicate_fraction must lie within [0.10, 0.80]")
    if pulse_duration <= 0.0 or washout_duration <= 0.0:
        raise ValueError("pulse_duration and washout_duration must be strictly positive")

    analyzed = validate_parameter_names(list(DEFAULT_ANALYZED_PARAMETERS if analyzed_parameters is None else analyzed_parameters))
    hyp_kin = validate_parameter_names(
        list(WASHOUT_DEFAULT_HYPOTHESIS_NUISANCES if kinetic_nuisance_parameters is None else kinetic_nuisance_parameters)
    )
    chosen_assays = _validate_assay_ids(DEFAULT_MINIMAL_WASHOUT_ASSAYS if assay_ids is None else assay_ids)
    chosen_obs = tuple(dict.fromkeys(OBSERVATION_LAYERS["transcript_proxies_only"] + sum((CANDIDATE_LAB_ASSAYS[a]["observables"] for a in chosen_assays), ())))
    doses = validate_stress_levels(stress_levels, default=DEFAULT_COMPACT_WASHOUT_DOSES)
    times = DEFAULT_COMPACT_WASHOUT_TIMES if sample_times is None else tuple(sorted({round(float(t), 6) for t in sample_times}))
    if len(times) < 2:
        raise ValueError("sample_times must contain at least 2 distinct values")

    arm_specs = _build_joint_nuisance_arm_specs(
        initial=initial,
        oma1_efficacy_scale=nominal_oma1_efficacy,
        dele1_basal_shift=nominal_dele1_basal_shift,
    )
    arm_ids = tuple(a[0] for a in arm_specs)

    raw_ratios = dict(DEFAULT_GSE134986_ARM_VARIANCE_RATIOS)
    if arm_variance_ratios is not None:
        unknown = sorted(set(arm_variance_ratios) - set(arm_ids))
        if unknown:
            raise ValueError(f"Unknown arm_variance_ratios keys: {', '.join(unknown)}")
        for aid, val in arm_variance_ratios.items():
            fval = float(val)
            if not math.isfinite(fval) or not (0.1 <= fval <= 100.0):
                raise ValueError(f"arm_variance_ratios['{aid}'] must lie in [0.1, 100.0]")
            raw_ratios[aid] = fval

    unit_vars = {aid: 1.0 for aid in arm_ids}
    unit_reps = {aid: 1.0 for aid in arm_ids}
    sqrt_sum = sum(math.sqrt(raw_ratios[aid]) for aid in arm_ids)
    neyman_reps = {aid: 4.0 * math.sqrt(raw_ratios[aid]) / max(sqrt_sum, 1e-12) for aid in arm_ids}

    jac_by_arm, _ = _compute_arm_block_jacobian(
        arm_specs=arm_specs,
        parameters=parameters,
        inputs=inputs,
        kinetic_names=analyzed,
        nominal_oma1_efficacy=nominal_oma1_efficacy,
        nominal_dele1_basal_shift=nominal_dele1_basal_shift,
        stress_levels=doses,
        observables=chosen_obs,
        pulse_duration=pulse_duration,
        washout_duration=washout_duration,
        sample_times=times,
        dt=dt,
        max_output_points=max_output_points,
    )

    fisher_hom = _summarize_weighted_fisher(
        arm_ids=arm_ids,
        jac_by_arm=jac_by_arm,
        kinetic_names=analyzed,
        noise_sd=noise_sd,
        var_ratios=unit_vars,
        rep_weights=unit_reps,
        rel_se_threshold=rel_se_threshold,
    )
    fisher_het_uniform = _summarize_weighted_fisher(
        arm_ids=arm_ids,
        jac_by_arm=jac_by_arm,
        kinetic_names=analyzed,
        noise_sd=noise_sd,
        var_ratios=raw_ratios,
        rep_weights=unit_reps,
        rel_se_threshold=rel_se_threshold,
    )
    fisher_het_neyman = _summarize_weighted_fisher(
        arm_ids=arm_ids,
        jac_by_arm=jac_by_arm,
        kinetic_names=analyzed,
        noise_sd=noise_sd,
        var_ratios=raw_ratios,
        rep_weights=neyman_reps,
        rel_se_threshold=rel_se_threshold,
    )

    kl_het_uniform = _evaluate_weighted_hypothesis_kl(
        initial=initial,
        parameters=parameters,
        inputs=inputs,
        kin_names=hyp_kin,
        doses=doses,
        observables=chosen_obs,
        pulse_duration=pulse_duration,
        washout_duration=washout_duration,
        sample_times=times,
        noise_sd=noise_sd,
        var_ratios=raw_ratios,
        rep_weights=unit_reps,
        max_nfev=max(max_nfev, 22),
        dt=dt,
        max_output_points=max_output_points,
    )
    uniform_guesses = dict(kl_het_uniform["_internals"]["fitted_cand_vecs"])
    kl_hom = _evaluate_weighted_hypothesis_kl(
        initial=initial,
        parameters=parameters,
        inputs=inputs,
        kin_names=hyp_kin,
        doses=doses,
        observables=chosen_obs,
        pulse_duration=pulse_duration,
        washout_duration=washout_duration,
        sample_times=times,
        noise_sd=noise_sd,
        var_ratios=unit_vars,
        rep_weights=unit_reps,
        max_nfev=max_nfev,
        dt=dt,
        max_output_points=max_output_points,
        initial_guesses=uniform_guesses,
    )
    kl_het_neyman = _evaluate_weighted_hypothesis_kl(
        initial=initial,
        parameters=parameters,
        inputs=inputs,
        kin_names=hyp_kin,
        doses=doses,
        observables=chosen_obs,
        pulse_duration=pulse_duration,
        washout_duration=washout_duration,
        sample_times=times,
        noise_sd=noise_sd,
        var_ratios=raw_ratios,
        rep_weights=neyman_reps,
        max_nfev=max_nfev,
        dt=dt,
        max_output_points=max_output_points,
        initial_guesses=uniform_guesses,
    )

    # Precompute tangent per-arm residual blocks from converged uniform fit to propose Minimax-KL allocations
    internals = kl_het_uniform["_internals"]
    per_arm_len = int(internals["per_arm_len"])
    noiseless = internals["noiseless"]
    fitted_cands = internals["fitted_cand_vecs"]
    bounds_map = internals["bounds_map"]
    predict_h = internals["predict_fn"]

    focus_pairs = (
        ("H1_partial_oma1_leakage", "H2_oma1_independent_bypass"),
        ("H1_partial_oma1_leakage", "H3_basal_preshift_attenuation"),
        ("H2_oma1_independent_bypass", "H1_partial_oma1_leakage"),
        ("H2_oma1_independent_bypass", "H3_basal_preshift_attenuation"),
    )
    pair_arm_residuals: list[tuple[tuple[str, str], list[np.ndarray], list[np.ndarray]]] = []
    for pair_key in focus_pairs:
        t_h, c_h = pair_key
        x_opt = fitted_cands[pair_key]
        y_true = noiseless[t_h]
        y_cand0 = predict_h(c_h, x_opt)
        r0 = y_cand0 - y_true
        j_cand = np.zeros((r0.size, x_opt.size), dtype=float)
        lb, ub, _ = bounds_map[c_h]
        for col in range(x_opt.size):
            step = 1e-4 * max(1.0, abs(float(x_opt[col])))
            xp = x_opt.copy()
            xm = x_opt.copy()
            xp[col] = min(float(ub[col]), float(x_opt[col]) + step)
            xm[col] = max(float(lb[col]), float(x_opt[col]) - step)
            denom = max(float(xp[col] - xm[col]), 1e-8)
            j_cand[:, col] = (predict_h(c_h, xp) - predict_h(c_h, xm)) / denom
        arm_r0 = [r0[i * per_arm_len : (i + 1) * per_arm_len] for i in range(4)]
        arm_jc = [j_cand[i * per_arm_len : (i + 1) * per_arm_len, :] for i in range(4)]
        pair_arm_residuals.append((pair_key, arm_r0, arm_jc))

    floor = float(min_arm_replicate_fraction)
    free_budget = 4.0 * (1.0 - floor)

    def _u_to_weights(u: np.ndarray) -> np.ndarray:
        z = np.asarray([0.0, float(u[0]), float(u[1]), float(u[2])], dtype=float)
        z = z - np.max(z)
        ex = np.exp(z)
        return floor + free_budget * (ex / np.sum(ex))

    def _linearized_min_kl(w_vec: np.ndarray) -> float:
        inv_var_arms = [float(w_vec[i]) / ((float(noise_sd) ** 2) * float(raw_ratios[aid])) for i, aid in enumerate(arm_ids)]
        worst = float("inf")
        for _pair, arm_r0, arm_jc in pair_arm_residuals:
            jt_w_j = sum(iv * (jc.T @ jc) for iv, jc in zip(inv_var_arms, arm_jc)) + 1e-6 * np.eye(arm_jc[0].shape[1])
            jt_w_r = sum(iv * (jc.T @ r0) for iv, r0, jc in zip(inv_var_arms, arm_r0, arm_jc))
            delta = -np.linalg.pinv(jt_w_j, rcond=1e-10) @ jt_w_r
            chi2_val = sum(iv * float(np.sum((r0 + jc @ delta) ** 2)) for iv, r0, jc in zip(inv_var_arms, arm_r0, arm_jc))
            worst = min(worst, chi2_val)
        j_inv_sd = [math.sqrt(float(w_vec[i]) / ((float(noise_sd) ** 2) * float(raw_ratios[aid]))) for i, aid in enumerate(arm_ids)]
        j_w = np.vstack([jac_by_arm[aid] * s for aid, s in zip(arm_ids, j_inv_sd)])
        cov_w = np.linalg.pinv(j_w.T @ j_w, rcond=1e-12)
        max_rel_se = float(np.max(np.sqrt(np.clip(np.diag(cov_w)[: len(analyzed)], 0.0, 1e12))))
        if max_rel_se >= rel_se_threshold - 0.015:
            worst -= 200.0 * (max_rel_se - (rel_se_threshold - 0.015))
        return worst - 0.05 * float(np.sum((w_vec - 1.0) ** 2))

    starts = [
        np.zeros(3, dtype=float),
        np.asarray([0.65, -0.5, 0.25], dtype=float),
        np.asarray([0.85, -0.4, 0.15], dtype=float),
    ]
    best_lin_w = np.ones(4, dtype=float)
    best_lin_obj = _linearized_min_kl(best_lin_w)
    for u0 in starts:
        res_opt = minimize(lambda u: -_linearized_min_kl(_u_to_weights(u)), u0, method="Nelder-Mead", options={"maxiter": 220})
        cand_w = _u_to_weights(res_opt.x)
        val = _linearized_min_kl(cand_w)
        if val > best_lin_obj:
            best_lin_obj = val
            best_lin_w = cand_w

    # Adaptive minimax Lagrange-weighted SNR blend: inverse-KL^2 weight emphasizes bottleneck pairs cleanly
    snr_weights = np.zeros(4, dtype=float)
    for _pair, arm_r0, _ in pair_arm_residuals:
        arm_chi = np.asarray([float(np.sum(r ** 2)) / max((float(noise_sd) ** 2) * float(raw_ratios[aid]), 1e-12) for r, aid in zip(arm_r0, arm_ids)], dtype=float)
        pair_chi = max(float(np.sum(arm_chi)), 1e-6)
        snr_weights += (1.0 / (pair_chi ** 2)) * (arm_chi / pair_chi)
    snr_weights = 4.0 * (snr_weights / max(float(np.sum(snr_weights)), 1e-12))
    unit_vec = np.ones(4, dtype=float)
    cand_vectors: list[np.ndarray] = [
        best_lin_w,
        0.60 * best_lin_w + 0.40 * unit_vec,
        0.55 * snr_weights + 0.45 * unit_vec,
        0.75 * snr_weights + 0.25 * unit_vec,
    ]
    best_nl_w = unit_vec
    best_nl_kl = float(kl_het_uniform["min_pairwise_kl_ncp"])
    for cand in cand_vectors:
        cand = np.clip(cand, floor, 4.0)
        cand = floor + free_budget * ((cand - floor) / max(float(np.sum(cand - floor)), 1e-12))
        c_reps = {aid: float(cand[i]) for i, aid in enumerate(arm_ids)}
        f_cand = _summarize_weighted_fisher(
            arm_ids=arm_ids,
            jac_by_arm=jac_by_arm,
            kinetic_names=analyzed,
            noise_sd=noise_sd,
            var_ratios=raw_ratios,
            rep_weights=c_reps,
            rel_se_threshold=rel_se_threshold,
        )
        if f_cand["well_conditioned_joint_nuisance_count"] < len(analyzed):
            continue
        kl_fast = _evaluate_weighted_hypothesis_kl(
            initial=initial,
            parameters=parameters,
            inputs=inputs,
            kin_names=hyp_kin,
            doses=doses,
            observables=chosen_obs,
            pulse_duration=pulse_duration,
            washout_duration=washout_duration,
            sample_times=times,
            noise_sd=noise_sd,
            var_ratios=raw_ratios,
            rep_weights=c_reps,
            max_nfev=max_nfev,
            dt=dt,
            max_output_points=max_output_points,
            initial_guesses=uniform_guesses,
            pair_subset=focus_pairs[:2],
        )
        kl_fast.pop("_internals", None)
        if float(kl_fast["min_pairwise_kl_ncp"]) > best_nl_kl:
            best_nl_kl = float(kl_fast["min_pairwise_kl_ncp"])
            best_nl_w = cand

    minimax_reps = {aid: float(best_nl_w[i]) for i, aid in enumerate(arm_ids)}
    fisher_het_minimax = _summarize_weighted_fisher(
        arm_ids=arm_ids,
        jac_by_arm=jac_by_arm,
        kinetic_names=analyzed,
        noise_sd=noise_sd,
        var_ratios=raw_ratios,
        rep_weights=minimax_reps,
        rel_se_threshold=rel_se_threshold,
    )
    kl_het_minimax = _evaluate_weighted_hypothesis_kl(
        initial=initial,
        parameters=parameters,
        inputs=inputs,
        kin_names=hyp_kin,
        doses=doses,
        observables=chosen_obs,
        pulse_duration=pulse_duration,
        washout_duration=washout_duration,
        sample_times=times,
        noise_sd=noise_sd,
        var_ratios=raw_ratios,
        rep_weights=minimax_reps,
        max_nfev=max(max_nfev, 16),
        dt=dt,
        max_output_points=max_output_points,
        initial_guesses=uniform_guesses,
    )

    for kl_dict in (kl_hom, kl_het_uniform, kl_het_neyman, kl_het_minimax):
        kl_dict.pop("_internals", None)

    uniform_kl_val = float(kl_het_uniform["min_pairwise_kl_ncp"])
    minimax_kl_val = float(kl_het_minimax["min_pairwise_kl_ncp"])
    if minimax_kl_val < uniform_kl_val or fisher_het_minimax["well_conditioned_joint_nuisance_count"] < len(analyzed):
        minimax_reps = dict(unit_reps)
        fisher_het_minimax = fisher_het_uniform
        kl_het_minimax = kl_het_uniform
        minimax_kl_val = uniform_kl_val

    return {
        "schema": HETEROSCEDASTIC_GLS_SCHEMA,
        "integration_release": "4.102.0-RI13",
        "analysis_kind": "heteroscedastic_gls_vs_ols_and_minimax_kl_allocation",
        "controls": {
            "assay_ids": list(chosen_assays),
            "observables": list(chosen_obs),
            "stress_levels": list(doses),
            "pulse_duration": pulse_duration,
            "washout_duration": washout_duration,
            "sample_times": list(times),
            "nominal_oma1_efficacy": nominal_oma1_efficacy,
            "nominal_dele1_basal_shift": nominal_dele1_basal_shift,
            "noise_sd": noise_sd,
            "rel_se_threshold": rel_se_threshold,
            "arm_variance_ratios": {aid: round(raw_ratios[aid], 6) for aid in arm_ids},
            "min_arm_replicate_fraction": min_arm_replicate_fraction,
            "simulated_outputs_are_not_measurements": True,
        },
        "allocations": {
            "homoscedastic_uniform_192": {
                "replicate_weights": {aid: round(unit_reps[aid], 4) for aid in arm_ids},
                "fisher": fisher_hom,
                "hypothesis_discrimination": kl_hom,
            },
            "heteroscedastic_uniform_ols_vs_gls_192": {
                "replicate_weights": {aid: round(unit_reps[aid], 4) for aid in arm_ids},
                "fisher": fisher_het_uniform,
                "hypothesis_discrimination": kl_het_uniform,
            },
            "heteroscedastic_neyman_gls_192": {
                "replicate_weights": {aid: round(neyman_reps[aid], 4) for aid in arm_ids},
                "fisher": fisher_het_neyman,
                "hypothesis_discrimination": kl_het_neyman,
            },
            "heteroscedastic_minimax_kl_gls_192": {
                "replicate_weights": {aid: round(minimax_reps[aid], 4) for aid in arm_ids},
                "fisher": fisher_het_minimax,
                "hypothesis_discrimination": kl_het_minimax,
            },
        },
        "summary": {
            "scalar_observation_count": fisher_het_uniform["scalar_observation_count"],
            "worst_naive_se_underestimation_parameter": fisher_het_uniform["worst_se_underestimation_parameter"],
            "worst_naive_se_underestimation_pct": fisher_het_uniform["worst_se_underestimation_vs_ref_pct"],
            "mean_leverage_se_inflation_vs_ref": fisher_het_uniform["mean_leverage_se_inflation_vs_ref"],
            "max_gls_se_reduction_vs_sandwich_pct": fisher_het_uniform["max_gls_se_reduction_vs_sandwich_pct"],
            "uniform_heteroscedastic_min_pairwise_kl": uniform_kl_val,
            "neyman_heteroscedastic_min_pairwise_kl": float(kl_het_neyman["min_pairwise_kl_ncp"]),
            "minimax_heteroscedastic_min_pairwise_kl": minimax_kl_val,
            "minimax_kl_gain_over_uniform_pct": round((minimax_kl_val / max(uniform_kl_val, 1e-12) - 1.0) * 100.0, 2),
            "minimax_joint_11_of_11_preserved": (
                fisher_het_minimax["well_conditioned_joint_nuisance_count"] == fisher_het_minimax["total_analyzed_parameters"]
            ),
            "minimax_replicate_weights": {aid: round(minimax_reps[aid], 4) for aid in arm_ids},
        },
        "calibration_gate": {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": "Heteroscedastic OLS-vs-GLS CRLB and minimax-KL replicate reallocation optimize experimental power without fitting real data.",
        },
        "scientific_scope": {
            "statistics_computed_by_medusa": False,
            "parameter_calibration_performed": False,
            "mechanistic_validation_claimed": False,
            "clinical_use_authorized": False,
        },
    }
