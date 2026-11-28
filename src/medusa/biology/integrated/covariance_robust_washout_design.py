"""Covariance-aware non-diagonal GLS washout design, integer plate quantization, and maximin robustness."""

from __future__ import annotations

from dataclasses import replace
import math
from typing import Any

import numpy as np
from scipy.linalg import solve_triangular
from scipy.optimize import least_squares, minimize
from scipy.stats import norm

from .coupled import CoupledInitialState, CoupledInputs, CoupledParameters
from .design_optimizer import validate_stress_levels
from .heteroscedastic_washout_design import (
    DEFAULT_COMPACT_WASHOUT_DOSES,
    DEFAULT_COMPACT_WASHOUT_TIMES,
    DEFAULT_GSE134986_ARM_VARIANCE_RATIOS,
    DEFAULT_MINIMAL_WASHOUT_ASSAYS,
)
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

COVARIANCE_AWARE_GLS_SCHEMA = "medusa.biology.coupled_covariance_aware_gls_design.v1"
INTEGER_ROBUST_WASHOUT_SCHEMA = "medusa.biology.coupled_integer_robust_washout.v1"

DEFAULT_RHO_CTRL = 0.46
DEFAULT_RHO_REP = 0.35

DEFAULT_UNCERTAINTY_CORNER_REGIMES: tuple[dict[str, Any], ...] = (
    {"regime_id": "nominal", "oma1_efficacy_scale": 0.25, "dele1_basal_state_shift": 0.25},
    {"regime_id": "deep_oma1_low_basal", "oma1_efficacy_scale": 0.15, "dele1_basal_state_shift": 0.15},
    {"regime_id": "leaky_oma1_low_basal", "oma1_efficacy_scale": 0.40, "dele1_basal_state_shift": 0.15},
    {"regime_id": "deep_oma1_high_basal", "oma1_efficacy_scale": 0.15, "dele1_basal_state_shift": 0.40},
    {"regime_id": "leaky_oma1_high_basal", "oma1_efficacy_scale": 0.40, "dele1_basal_state_shift": 0.40},
)

DEFAULT_TEMPORAL_CANDIDATE_SCHEDULES: tuple[dict[str, Any], ...] = (
    {"schedule_id": "nominal_p30_t15_60_140", "pulse_duration": 3.0, "sample_times": (1.5, 6.0, 14.0)},
    {"schedule_id": "short_p15_early_t10_40_130", "pulse_duration": 1.5, "sample_times": (1.0, 4.0, 13.0)},
    {"schedule_id": "short_p20_mid_t10_50_140", "pulse_duration": 2.0, "sample_times": (1.0, 5.0, 14.0)},
    {"schedule_id": "pulse_p25_recovery_t125_45_140", "pulse_duration": 2.5, "sample_times": (1.25, 4.5, 14.0)},
    {"schedule_id": "extended_p40_recovery_t15_65_140", "pulse_duration": 4.0, "sample_times": (1.5, 6.5, 14.0)},
    {"schedule_id": "late_p50_recovery_t20_70_145", "pulse_duration": 5.0, "sample_times": (2.0, 7.0, 14.5)},
)

ALL_HYPOTHESIS_PAIRS: tuple[tuple[str, str], ...] = tuple(
    (t_h, c_h) for t_h in HYPOTHESIS_IDS for c_h in HYPOTHESIS_IDS if t_h != c_h
)
FOCUS_KL_PAIRS: tuple[tuple[str, str], ...] = (
    ("H1_partial_oma1_leakage", "H2_oma1_independent_bypass"),
    ("H1_partial_oma1_leakage", "H3_basal_preshift_attenuation"),
    ("H2_oma1_independent_bypass", "H1_partial_oma1_leakage"),
    ("H2_oma1_independent_bypass", "H3_basal_preshift_attenuation"),
)


def _validate_temporal_and_corr_args(
    *,
    sample_times: list[float] | tuple[float, ...],
    pulse_duration: float,
    washout_duration: float,
    rho_ctrl: float,
    rho_rep: float,
    noise_sd: float,
    rel_se_threshold: float,
    max_nfev: int,
) -> tuple[float, ...]:
    times = tuple(float(t) for t in sample_times)
    if len(times) < 2 or len(times) > 8:
        raise ValueError("sample_times must contain between 2 and 8 timepoints")
    if any(t <= 0.0 for t in times) or any(times[i] >= times[i + 1] for i in range(len(times) - 1)):
        raise ValueError("sample_times must be strictly positive and strictly increasing")
    if pulse_duration <= 0.0 or washout_duration < 0.0:
        raise ValueError("pulse_duration must be > 0 and washout_duration must be >= 0")
    if times[-1] > pulse_duration + washout_duration + 1e-9:
        raise ValueError("sample_times cannot exceed pulse_duration + washout_duration")
    if not (-0.25 < rho_ctrl < 0.95):
        raise ValueError("rho_ctrl must lie strictly within (-0.25, 0.95) for SPD equicorrelated covariance")
    if not (0.0 <= rho_rep < 0.95):
        raise ValueError("rho_rep must lie within [0.0, 0.95)")
    if not (0.001 <= noise_sd <= 0.25):
        raise ValueError("noise_sd must lie within [0.001, 0.25]")
    if not (0.05 <= rel_se_threshold <= 2.0):
        raise ValueError("rel_se_threshold must lie within [0.05, 2.0]")
    if not (6 <= max_nfev <= 100):
        raise ValueError("max_nfev must lie within [6, 100]")
    return times


def _resolve_arm_var_ratios(arm_ids: tuple[str, ...], custom: dict[str, float] | None) -> np.ndarray:
    src = DEFAULT_GSE134986_ARM_VARIANCE_RATIOS if custom is None else custom
    out: list[float] = []
    for aid in arm_ids:
        if aid not in src:
            raise ValueError(f"arm_variance_ratios missing required arm '{aid}'")
        val = float(src[aid])
        if not (0.05 <= val <= 50.0):
            raise ValueError(f"arm_variance_ratios['{aid}'] must lie within [0.05, 50.0]")
        out.append(val)
    return np.asarray(out, dtype=float)


def _simulate_arm_tensor(
    *,
    arm_specs: tuple[tuple[str, CoupledInitialState, Any], ...],
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    doses: tuple[float, ...],
    observables: tuple[str, ...],
    pulse_duration: float,
    washout_duration: float,
    sample_times: tuple[float, ...],
    dt: float,
    max_output_points: int,
    arm_cache: dict[tuple[Any, ...], np.ndarray] | None = None,
) -> np.ndarray:
    """Return stacked ODE predictions indexed explicitly as (A, D, O, T)."""
    if arm_cache is None:
        flat = _simulate_piecewise_pulse_washout_stack(
            arm_specs=arm_specs,
            parameters=parameters,
            inputs=inputs,
            stress_levels=doses,
            observables=observables,
            pulse_duration=pulse_duration,
            washout_duration=washout_duration,
            sample_times=sample_times,
            dt=dt,
            max_output_points=max_output_points,
        )
        return np.transpose(flat.reshape(len(doses), len(arm_specs), len(sample_times), len(observables)), (1, 0, 3, 2))

    p_key = tuple(parameters.__dict__.values())
    u_key = tuple(inputs.__dict__.values())
    sched_key = (
        doses,
        observables,
        float(pulse_duration),
        float(washout_duration),
        sample_times,
        float(dt),
        int(max_output_points),
    )
    slices: list[np.ndarray] = []
    for arm_spec in arm_specs:
        _aid, arm_init, arm_mod = arm_spec
        key = (tuple(arm_init.__dict__.values()), tuple(arm_mod.__dict__.values()), p_key, u_key, sched_key)
        cached = arm_cache.get(key)
        if cached is None:
            flat_one = _simulate_piecewise_pulse_washout_stack(
                arm_specs=(arm_spec,),
                parameters=parameters,
                inputs=inputs,
                stress_levels=doses,
                observables=observables,
                pulse_duration=pulse_duration,
                washout_duration=washout_duration,
                sample_times=sample_times,
                dt=dt,
                max_output_points=max_output_points,
            )
            cached = np.transpose(flat_one.reshape(len(doses), 1, len(sample_times), len(observables)), (1, 0, 3, 2))[0]
            arm_cache[key] = cached
        slices.append(cached)
    return np.stack(slices, axis=0)


def _compute_arm_tensor_jacobian(
    *,
    initial: CoupledInitialState,
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    kinetic_names: tuple[str, ...],
    nominal_oma1_efficacy: float,
    nominal_dele1_basal_shift: float,
    doses: tuple[float, ...],
    observables: tuple[str, ...],
    pulse_duration: float,
    washout_duration: float,
    sample_times: tuple[float, ...],
    dt: float,
    max_output_points: int,
    arm_cache: dict[tuple[Any, ...], np.ndarray] | None = None,
) -> tuple[tuple[str, ...], np.ndarray]:
    """Compute parameter+nuisance relative-scaled Jacobian indexed as (A, D, O, T, P)."""
    theta_kin = np.asarray([float(getattr(parameters, n)) for n in kinetic_names], dtype=float)
    theta_all = np.concatenate([theta_kin, np.asarray([nominal_oma1_efficacy, nominal_dele1_basal_shift], dtype=float)])
    n_kin = len(kinetic_names)
    base_arms = _build_joint_nuisance_arm_specs(
        initial=initial,
        oma1_efficacy_scale=nominal_oma1_efficacy,
        dele1_basal_shift=nominal_dele1_basal_shift,
    )
    arm_ids = tuple(a[0] for a in base_arms)
    y0 = _simulate_arm_tensor(
        arm_specs=base_arms,
        parameters=parameters,
        inputs=inputs,
        doses=doses,
        observables=observables,
        pulse_duration=pulse_duration,
        washout_duration=washout_duration,
        sample_times=sample_times,
        dt=dt,
        max_output_points=max_output_points,
        arm_cache=arm_cache,
    )
    jac4 = np.zeros(y0.shape + (theta_all.size,), dtype=float)
    eps = 1e-4
    for col in range(theta_all.size):
        step = eps * max(1.0, abs(float(theta_all[col])))
        tp = theta_all.copy()
        tp[col] += step
        p_plus = replace(parameters, **{name: float(val) for name, val in zip(kinetic_names, tp[:n_kin])})
        arms_plus = _build_joint_nuisance_arm_specs(
            initial=initial, oma1_efficacy_scale=float(tp[n_kin]), dele1_basal_shift=float(tp[n_kin + 1])
        )
        y_plus = _simulate_arm_tensor(
            arm_specs=arms_plus,
            parameters=p_plus,
            inputs=inputs,
            doses=doses,
            observables=observables,
            pulse_duration=pulse_duration,
            washout_duration=washout_duration,
            sample_times=sample_times,
            dt=dt,
            max_output_points=max_output_points,
            arm_cache=arm_cache,
        )
        jac4[..., col] = ((y_plus - y0) / step) * float(theta_all[col])
    return arm_ids, jac4


def _build_kronecker_whitener(
    *,
    var_ratios_arr: np.ndarray,
    rep_weights_arr: np.ndarray,
    noise_sd: float,
    rho_ctrl: float,
    rho_rep: float,
    sample_times: tuple[float, ...],
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Return arm SDs plus Cholesky and inverse-Cholesky factors for arm and time blocks."""
    n_arms = int(var_ratios_arr.size)
    n_times = len(sample_times)
    arm_sds = float(noise_sd) * np.sqrt(var_ratios_arr / np.maximum(rep_weights_arr, 1e-6))
    r_arm = (1.0 - float(rho_ctrl)) * np.eye(n_arms, dtype=float) + float(rho_ctrl) * np.ones((n_arms, n_arms), dtype=float)
    sigma_arm = np.outer(arm_sds, arm_sds) * r_arm
    t_arr = np.asarray(sample_times, dtype=float)
    dt_scale = max(float(np.mean(np.diff(np.sort(t_arr)))), 1.0)
    k_time = float(rho_rep) ** (np.abs(t_arr[:, None] - t_arr[None, :]) / dt_scale)
    l_arm = np.linalg.cholesky(sigma_arm)
    l_time = np.linalg.cholesky(k_time)
    inv_l_arm = solve_triangular(l_arm, np.eye(n_arms, dtype=float), lower=True)
    inv_l_time = solve_triangular(l_time, np.eye(n_times, dtype=float), lower=True)
    return arm_sds, l_arm, inv_l_arm, l_time, inv_l_time


def _summarize_covariance_fisher(
    *,
    jac4: np.ndarray,
    kinetic_names: tuple[str, ...],
    var_ratios_arr: np.ndarray,
    rep_weights_arr: np.ndarray,
    noise_sd: float,
    rho_ctrl: float,
    rho_rep: float,
    sample_times: tuple[float, ...],
    rel_se_threshold: float,
) -> dict[str, Any]:
    """Compare exact covariance-aware GLS CRLB against misspecified diagonal-GLS and OLS sandwiches."""
    n_kin = len(kinetic_names)
    n_tot = int(jac4.shape[-1])
    arm_sds, l_arm, inv_l_arm, l_time, inv_l_time = _build_kronecker_whitener(
        var_ratios_arr=var_ratios_arr,
        rep_weights_arr=rep_weights_arr,
        noise_sd=noise_sd,
        rho_ctrl=rho_ctrl,
        rho_rep=rho_rep,
        sample_times=sample_times,
    )
    j_cov = np.einsum("ia,kt,adotp->idokp", inv_l_arm, inv_l_time, jac4).reshape(-1, n_tot)
    svals_cov = np.linalg.svd(j_cov, compute_uv=False)
    cond_cov = float(svals_cov[0] / max(float(svals_cov[-1]), 1e-12))
    cov_gls = np.linalg.pinv(j_cov.T @ j_cov, rcond=1e-12)
    se_cov_gls = np.sqrt(np.clip(np.diag(cov_gls), 0.0, 1e12))

    # Misspecified diagonal-GLS (treats Sigma as diag(arm_sds^2))
    j_diag_w = (jac4 / arm_sds[:, None, None, None, None]).reshape(-1, n_tot)
    cov_diag_naive = np.linalg.pinv(j_diag_w.T @ j_diag_w, rcond=1e-12)
    se_diag_naive = np.sqrt(np.clip(np.diag(cov_diag_naive), 0.0, 1e12))
    j_dinv = jac4 / (arm_sds[:, None, None, None, None] ** 2)
    j_diag_meat = np.einsum("ai,tk,adotp->idokp", l_arm, l_time, j_dinv).reshape(-1, n_tot)
    cov_diag_sand = cov_diag_naive @ (j_diag_meat.T @ j_diag_meat) @ cov_diag_naive
    se_diag_sand = np.sqrt(np.clip(np.diag(cov_diag_sand), 0.0, 1e12))

    # Misspecified unweighted OLS (treats Sigma as noise_sd^2 * I)
    j_raw = jac4.reshape(-1, n_tot)
    bread_ols = np.linalg.pinv(j_raw.T @ j_raw, rcond=1e-12)
    cov_ols_naive = (float(noise_sd) ** 2) * bread_ols
    se_ols_naive = np.sqrt(np.clip(np.diag(cov_ols_naive), 0.0, 1e12))
    j_ols_meat = np.einsum("ai,tk,adotp->idokp", l_arm, l_time, jac4).reshape(-1, n_tot)
    cov_ols_sand = bread_ols @ (j_ols_meat.T @ j_ols_meat) @ bread_ols
    se_ols_sand = np.sqrt(np.clip(np.diag(cov_ols_sand), 0.0, 1e12))

    per_param: dict[str, dict[str, Any]] = {}
    ok_cov = 0
    ok_diag_sand = 0
    blinded_cov: list[str] = []
    for idx, pname in enumerate(kinetic_names):
        sc = float(se_cov_gls[idx])
        sdn = float(se_diag_naive[idx])
        sds = float(se_diag_sand[idx])
        son = float(se_ols_naive[idx])
        sos = float(se_ols_sand[idx])
        if sc < rel_se_threshold:
            ok_cov += 1
        else:
            blinded_cov.append(pname)
        if sds < rel_se_threshold:
            ok_diag_sand += 1
        per_param[pname] = {
            "rel_se_cov_gls": round(sc, 4),
            "rel_se_diag_gls_naive": round(sdn, 4),
            "rel_se_diag_gls_sandwich": round(sds, 4),
            "rel_se_ols_naive": round(son, 4),
            "rel_se_ols_sandwich": round(sos, 4),
            "cov_gls_se_reduction_vs_diag_sandwich_pct": round((1.0 - sc / max(sds, 1e-12)) * 100.0, 2),
            "cov_gls_se_reduction_vs_ols_sandwich_pct": round((1.0 - sc / max(sos, 1e-12)) * 100.0, 2),
            "diag_naive_se_bias_vs_sandwich_pct": round((sdn / max(sds, 1e-12) - 1.0) * 100.0, 2),
            "well_conditioned_cov_gls": sc < rel_se_threshold,
            "well_conditioned_diag_sandwich": sds < rel_se_threshold,
        }

    diag_red = [(1.0 - float(se_cov_gls[i]) / max(float(se_diag_sand[i]), 1e-12)) * 100.0 for i in range(n_kin)]
    ols_red = [(1.0 - float(se_cov_gls[i]) / max(float(se_ols_sand[i]), 1e-12)) * 100.0 for i in range(n_kin)]
    return {
        "scalar_observation_count": int(j_raw.shape[0]),
        "total_analyzed_parameters": n_kin,
        "well_conditioned_joint_nuisance_count": ok_cov,
        "well_conditioned_diag_sandwich_count": ok_diag_sand,
        "full_11_of_11_cov_gls": ok_cov == n_kin,
        "blinded_cov_gls_parameters": blinded_cov,
        "condition_number_cov_gls": round(cond_cov, 2),
        "max_relative_se_cov_gls": round(float(np.max(se_cov_gls[:n_kin])), 4),
        "max_relative_se_diag_gls_naive": round(float(np.max(se_diag_naive[:n_kin])), 4),
        "max_relative_se_diag_gls_sandwich": round(float(np.max(se_diag_sand[:n_kin])), 4),
        "max_relative_se_ols_sandwich": round(float(np.max(se_ols_sand[:n_kin])), 4),
        "max_cov_gls_se_reduction_vs_diag_sandwich_pct": round(float(max(diag_red)), 2),
        "max_cov_gls_se_reduction_vs_ols_sandwich_pct": round(float(max(ols_red)), 2),
        "per_parameter": per_param,
    }


def _hypothesis_truth_and_bounds(
    parameters: CoupledParameters,
    hyp_kin: tuple[str, ...],
    *,
    h3_basal_shift_truth: float = 0.26,
) -> tuple[dict[str, np.ndarray], dict[str, tuple[np.ndarray, np.ndarray, int]]]:
    n_hk = len(hyp_kin)
    base_hk = [float(getattr(parameters, n)) for n in hyp_kin]
    truth_vecs = {
        "H1_partial_oma1_leakage": np.asarray(base_hk + [0.52], dtype=float),
        "H2_oma1_independent_bypass": np.asarray(base_hk + [0.12, 0.82], dtype=float),
        "H3_basal_preshift_attenuation": np.asarray(base_hk + [0.52, float(h3_basal_shift_truth)], dtype=float),
    }
    bounds_map = {
        "H1_partial_oma1_leakage": (np.asarray([1e-3] * n_hk + [0.05]), np.asarray([3.0] * n_hk + [0.95]), n_hk + 1),
        "H2_oma1_independent_bypass": (np.asarray([1e-3] * n_hk + [0.02, 0.55]), np.asarray([3.0] * n_hk + [0.35, 1.0]), n_hk + 2),
        "H3_basal_preshift_attenuation": (np.asarray([1e-3] * n_hk + [0.05, 0.12]), np.asarray([3.0] * n_hk + [0.95, 0.50]), n_hk + 2),
    }
    return truth_vecs, bounds_map


def _evaluate_correlated_hypothesis_kl(
    *,
    initial: CoupledInitialState,
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    hyp_kin: tuple[str, ...],
    doses: tuple[float, ...],
    observables: tuple[str, ...],
    pulse_duration: float,
    washout_duration: float,
    sample_times: tuple[float, ...],
    var_ratios_arr: np.ndarray,
    rep_weights_arr: np.ndarray,
    noise_sd: float,
    rho_ctrl: float,
    rho_rep: float,
    max_nfev: int,
    dt: float,
    max_output_points: int,
    h3_basal_shift_truth: float = 0.26,
    pair_subset: tuple[tuple[str, str], ...] = ALL_HYPOTHESIS_PAIRS,
    initial_guesses: dict[tuple[str, str], np.ndarray] | None = None,
    cached_noiseless: dict[str, np.ndarray] | None = None,
    arm_cache: dict[tuple[Any, ...], np.ndarray] | None = None,
    warm_tangents: list[tuple[tuple[str, str], np.ndarray, np.ndarray]] | None = None,
    fast_tangent_screen: bool = False,
    fast_pairs: tuple[tuple[str, str], ...] | None = None,
) -> dict[str, Any]:
    """Compute exact nuisance-profiled non-diagonal GLS KL non-centrality r^T Sigma^{-1} r."""
    n_hk = len(hyp_kin)
    local_cache = {} if arm_cache is None else arm_cache
    truth_vecs, bounds_map = _hypothesis_truth_and_bounds(parameters, hyp_kin, h3_basal_shift_truth=h3_basal_shift_truth)
    _, _, inv_l_arm, _, inv_l_time = _build_kronecker_whitener(
        var_ratios_arr=var_ratios_arr,
        rep_weights_arr=rep_weights_arr,
        noise_sd=noise_sd,
        rho_ctrl=rho_ctrl,
        rho_rep=rho_rep,
        sample_times=sample_times,
    )
    tangent_map = {pair_k: (r0, j_c) for pair_k, r0, j_c in (warm_tangents or ())}
    fast_pair_set = set(fast_pairs or ())
    screened_tangents: list[tuple[tuple[str, str], np.ndarray, np.ndarray]] = []

    def _predict_h(hyp_id: str, vec: np.ndarray) -> np.ndarray:
        p_obj = replace(parameters, **{name: float(val) for name, val in zip(hyp_kin, vec[:n_hk])})
        arms = _build_hypothesis_arms(hypothesis_id=hyp_id, initial=initial, hyp_params=vec[n_hk:])
        return _simulate_arm_tensor(
            arm_specs=arms,
            parameters=p_obj,
            inputs=inputs,
            doses=doses,
            observables=observables,
            pulse_duration=pulse_duration,
            washout_duration=washout_duration,
            sample_times=sample_times,
            dt=dt,
            max_output_points=max_output_points,
            arm_cache=local_cache,
        )

    required_truths = tuple(dict.fromkeys(t_h for t_h, _ in pair_subset))
    noiseless = {} if cached_noiseless is None else dict(cached_noiseless)
    for hid in required_truths:
        if hid not in noiseless:
            noiseless[hid] = _predict_h(hid, truth_vecs[hid])
    n_obs = int(next(iter(noiseless.values())).size)
    log_n = math.log(max(n_obs, 1))
    ncp_matrix: dict[str, dict[str, float]] = {h: {h: 0.0} for h in HYPOTHESIS_IDS}
    min_ncp = float("inf")
    min_dbic = float("inf")
    weakest_pair = None
    max_err = 0.0
    fitted_cands: dict[tuple[str, str], np.ndarray] = {}

    def _whiten_res(r: np.ndarray) -> np.ndarray:
        return np.einsum("ia,kt,adot->idok", inv_l_arm, inv_l_time, r).reshape(-1)

    for t_h, c_h in pair_subset:
        y_true = noiseless[t_h]
        k_true = bounds_map[t_h][2]
        lb, ub, k_cand = bounds_map[c_h]
        used_tangent_gn = False
        has_guess = initial_guesses is not None and (t_h, c_h) in initial_guesses
        x_base = np.asarray(initial_guesses[(t_h, c_h)], dtype=float).copy() if has_guess else truth_vecs[c_h].copy()
        free_cols = [c for c in range(x_base.size) if (x_base[c] > lb[c] + 1e-4) and (x_base[c] < ub[c] - 1e-4)]
        pair_key = (t_h, c_h)
        if has_guess and pair_key in tangent_map:
            r0_t, j_t = tangent_map[pair_key]
            if j_t.shape[-1] == 0:
                x_fit = np.clip(x_base, lb + 1e-6, ub - 1e-6)
                rw_fit = _whiten_res(r0_t if np.allclose(x_fit, x_base, atol=1e-9) else (_predict_h(c_h, x_fit) - y_true))
                lam = float(np.sum(rw_fit ** 2))
                used_tangent_gn = True
            elif j_t.shape[-1] == len(free_cols):
                x_fit, _, lam = _tangent_damped_gn_steps(
                    predict_h=_predict_h,
                    c_h=c_h,
                    y_true=y_true,
                    x_start=x_base,
                    r0=r0_t,
                    j_free=j_t,
                    free_cols=free_cols,
                    lb=lb,
                    ub=ub,
                    inv_l_arm=inv_l_arm,
                    inv_l_time=inv_l_time,
                    max_steps=3,
                )
                used_tangent_gn = True
            else:
                x0 = np.clip(x_base, lb + 1e-6, ub - 1e-6)
        elif (fast_tangent_screen and has_guess) or (pair_key in fast_pair_set):
            x0 = np.clip(x_base, lb + 1e-6, ub - 1e-6)
            y0 = _predict_h(c_h, x0)
            r0_s = y0 - y_true
            j_s = _forward_diff_free_jacobian(
                predict_h=_predict_h,
                c_h=c_h,
                x0=x0,
                y0=y0,
                free_cols=free_cols,
                lb=lb,
                ub=ub,
            )
            if len(free_cols) == 0:
                x_fit, r_fit, lam = x0, r0_s, float(np.sum(_whiten_res(r0_s) ** 2))
            else:
                x_fit, r_fit, lam = _tangent_damped_gn_steps(
                    predict_h=_predict_h,
                    c_h=c_h,
                    y_true=y_true,
                    x_start=x0,
                    r0=r0_s,
                    j_free=j_s,
                    free_cols=free_cols,
                    lb=lb,
                    ub=ub,
                    inv_l_arm=inv_l_arm,
                    inv_l_time=inv_l_time,
                    max_steps=3 if pair_key in fast_pair_set else 2,
                )
            screened_tangents.append((pair_key, r_fit, j_s))
            used_tangent_gn = True
        else:
            x0 = np.clip(x_base, lb + 1e-6, ub - 1e-6) if has_guess else truth_vecs[c_h]

        if not used_tangent_gn:
            eff_nfev = max(5, min(max_nfev, 8)) if has_guess else max_nfev
            fit = least_squares(
                lambda v, ch=c_h, yt=y_true: _whiten_res(_predict_h(ch, v) - yt),
                x0,
                bounds=(lb, ub),
                method="trf",
                diff_step=1e-4,
                ftol=3e-3,
                xtol=3e-3,
                gtol=3e-3,
                max_nfev=eff_nfev,
            )
            lam = float(np.sum(fit.fun ** 2))
            x_fit = fit.x
        ncp_matrix[t_h][c_h] = round(lam, 3)
        fitted_cands[(t_h, c_h)] = x_fit
        dbic = lam + (k_cand - k_true) * log_n
        min_dbic = min(min_dbic, dbic)
        err_b = float(norm.sf(math.sqrt(max(lam, 0.0)) / 2.0))
        max_err = max(max_err, err_b)
        if lam < min_ncp:
            min_ncp = lam
            weakest_pair = f"{t_h}__vs__{c_h}"

    return {
        "observation_count": n_obs,
        "kl_noncentrality_matrix": ncp_matrix,
        "min_pairwise_kl_ncp": round(min_ncp, 3),
        "weakest_hypothesis_pair": weakest_pair,
        "min_expected_delta_bic": round(min_dbic, 3),
        "max_pairwise_error_bound": round(max_err, 6),
        "strong_discrimination_unlocked": bool(min_dbic >= 6.0 and max_err <= 0.065),
        "_internals": {
            "bounds_map": bounds_map,
            "noiseless": noiseless,
            "fitted_cands": fitted_cands,
            "predict_fn": _predict_h,
            "screened_tangents": screened_tangents,
        },
    }


def _forward_diff_free_jacobian(
    *,
    predict_h: Any,
    c_h: str,
    x0: np.ndarray,
    y0: np.ndarray,
    free_cols: list[int],
    lb: np.ndarray,
    ub: np.ndarray,
) -> np.ndarray:
    """Compute forward-difference parameter Jacobian over inactive-bound columns."""
    j_cand = np.zeros(y0.shape + (len(free_cols),), dtype=float)
    for j_idx, col in enumerate(free_cols):
        step = 1e-4 * max(1.0, abs(float(x0[col])))
        xp = x0.copy()
        if float(x0[col]) + step <= float(ub[col]):
            xp[col] = float(x0[col]) + step
        else:
            xp[col] = max(float(lb[col]), float(x0[col]) - step)
        j_cand[..., j_idx] = (predict_h(c_h, xp) - y0) / float(xp[col] - x0[col])
    return j_cand


def _tangent_damped_gn_steps(
    *,
    predict_h: Any,
    c_h: str,
    y_true: np.ndarray,
    x_start: np.ndarray,
    r0: np.ndarray,
    j_free: np.ndarray,
    free_cols: list[int],
    lb: np.ndarray,
    ub: np.ndarray,
    inv_l_arm: np.ndarray,
    inv_l_time: np.ndarray,
    max_steps: int = 3,
) -> tuple[np.ndarray, np.ndarray, float]:
    """Refine a hypothesis candidate vector with safeguarded damped Gauss-Newton using a fixed tangent Jacobian."""
    def _whiten(r: np.ndarray) -> np.ndarray:
        return np.einsum("ia,kt,adot->idok", inv_l_arm, inv_l_time, r).reshape(-1)

    cur_x = np.clip(x_start.copy(), lb + 1e-6, ub - 1e-6)
    cur_r = r0
    cur_rw = _whiten(cur_r)
    cur_lam = float(np.sum(cur_rw ** 2))
    jcw = np.einsum("ia,kt,adotp->idokp", inv_l_arm, inv_l_time, j_free).reshape(-1, len(free_cols))
    hess = jcw.T @ jcw + 1e-6 * np.eye(len(free_cols))
    gn_mat = np.linalg.pinv(hess, rcond=1e-10) @ jcw.T

    for step_idx in range(max_steps):
        delta = -(gn_mat @ cur_rw)
        if step_idx > 0 and float(np.max(np.abs(delta))) <= 2e-3:
            break
        accepted = False
        for alpha in (1.0, 0.5):
            x_try = cur_x.copy()
            x_try[free_cols] = x_try[free_cols] + alpha * delta
            x_try = np.clip(x_try, lb + 1e-6, ub - 1e-6)
            r_try = predict_h(c_h, x_try) - y_true
            rw_try = _whiten(r_try)
            lam_try = float(np.sum(rw_try ** 2))
            if lam_try <= cur_lam + 1e-9:
                cur_x, cur_r, cur_rw, cur_lam = x_try, r_try, rw_try, lam_try
                accepted = True
                break
        if not accepted or (step_idx >= 1 and float(np.max(np.abs(delta))) <= 8e-3):
            break
    return cur_x, cur_r, cur_lam


def _build_active_bound_tangents(
    kl_report: dict[str, Any],
    *,
    pair_filter: tuple[tuple[str, str], ...] | None = None,
) -> list[tuple[tuple[str, str], np.ndarray, np.ndarray]]:
    """Build active-bound forward-diff tangent Jacobians around converged hypothesis fits for fast screening."""
    internals = kl_report["_internals"]
    bounds_map = internals["bounds_map"]
    noiseless = internals["noiseless"]
    fitted = internals["fitted_cands"]
    predict_h = internals["predict_fn"]
    allowed = None if pair_filter is None else set(pair_filter)
    tangents: list[tuple[tuple[str, str], np.ndarray, np.ndarray]] = []
    for pair_key, x_opt in fitted.items():
        if allowed is not None and pair_key not in allowed:
            continue
        t_h, c_h = pair_key
        lb, ub, _ = bounds_map[c_h]
        free_cols = [c for c in range(x_opt.size) if (x_opt[c] > lb[c] + 1e-4) and (x_opt[c] < ub[c] - 1e-4)]
        y_opt = predict_h(c_h, x_opt)
        r0 = y_opt - noiseless[t_h]
        j_cand = _forward_diff_free_jacobian(
            predict_h=predict_h,
            c_h=c_h,
            x0=x_opt,
            y0=y_opt,
            free_cols=free_cols,
            lb=lb,
            ub=ub,
        )
        tangents.append((pair_key, r0, j_cand))
    return tangents


def _max_fisher_se_fast(
    *,
    jac4: np.ndarray,
    n_kin: int,
    inv_l_arm: np.ndarray,
    inv_l_time: np.ndarray,
) -> float:
    """Compute max kinetic relative SE using precomputed Kronecker Cholesky factors."""
    j_w = np.einsum("ia,kt,adotp->idokp", inv_l_arm, inv_l_time, jac4).reshape(-1, jac4.shape[-1])
    cov_w = np.linalg.pinv(j_w.T @ j_w, rcond=1e-12)
    return float(np.max(np.sqrt(np.clip(np.diag(cov_w)[:n_kin], 0.0, 1e12))))


def _tangent_min_kl_fast(
    *,
    tangents: list[tuple[tuple[str, str], np.ndarray, np.ndarray]],
    inv_l_arm: np.ndarray,
    inv_l_time: np.ndarray,
) -> float:
    """Score active-bound tangent min KL using precomputed Kronecker Cholesky factors."""
    worst_kl = float("inf")
    for _pair, r0, j_c in tangents:
        rw = np.einsum("ia,kt,adot->idok", inv_l_arm, inv_l_time, r0).reshape(-1)
        if j_c.shape[-1] > 0:
            jcw = np.einsum("ia,kt,adotp->idokp", inv_l_arm, inv_l_time, j_c).reshape(-1, j_c.shape[-1])
            delta = -np.linalg.pinv(jcw.T @ jcw + 1e-6 * np.eye(jcw.shape[1]), rcond=1e-10) @ (jcw.T @ rw)
            chi2 = float(np.sum((rw + jcw @ delta) ** 2))
        else:
            chi2 = float(np.sum(rw ** 2))
        worst_kl = min(worst_kl, chi2)
    return worst_kl


def _tangent_min_kl_and_max_se(
    *,
    tangents: list[tuple[tuple[str, str], np.ndarray, np.ndarray]],
    jac4: np.ndarray,
    n_kin: int,
    var_ratios_arr: np.ndarray,
    rep_weights_arr: np.ndarray,
    noise_sd: float,
    rho_ctrl: float,
    rho_rep: float,
    sample_times: tuple[float, ...],
) -> tuple[float, float]:
    """Score replicate weights under correlated covariance using active-bound tangents."""
    _, _, inv_l_arm, _, inv_l_time = _build_kronecker_whitener(
        var_ratios_arr=var_ratios_arr,
        rep_weights_arr=rep_weights_arr,
        noise_sd=noise_sd,
        rho_ctrl=rho_ctrl,
        rho_rep=rho_rep,
        sample_times=sample_times,
    )
    max_se = _max_fisher_se_fast(jac4=jac4, n_kin=n_kin, inv_l_arm=inv_l_arm, inv_l_time=inv_l_time)
    worst_kl = _tangent_min_kl_fast(tangents=tangents, inv_l_arm=inv_l_arm, inv_l_time=inv_l_time)
    return worst_kl, max_se


def _optimize_continuous_minimax_weights(
    *,
    tangents: list[tuple[tuple[str, str], np.ndarray, np.ndarray]],
    jac4: np.ndarray,
    n_kin: int,
    var_ratios_arr: np.ndarray,
    noise_sd: float,
    rho_ctrl: float,
    rho_rep: float,
    sample_times: tuple[float, ...],
    total_weight_sum: float,
    min_arm_weight: float,
    rel_se_threshold: float,
) -> tuple[np.ndarray, float]:
    n_arms = int(var_ratios_arr.size)
    free_budget = total_weight_sum - n_arms * min_arm_weight
    if free_budget <= 1e-9:
        w_eq = np.full(n_arms, total_weight_sum / n_arms, dtype=float)
        kl0, _ = _tangent_min_kl_and_max_se(
            tangents=tangents,
            jac4=jac4,
            n_kin=n_kin,
            var_ratios_arr=var_ratios_arr,
            rep_weights_arr=w_eq,
            noise_sd=noise_sd,
            rho_ctrl=rho_ctrl,
            rho_rep=rho_rep,
            sample_times=sample_times,
        )
        return w_eq, kl0

    def _u_to_w(u: np.ndarray) -> np.ndarray:
        z = np.asarray([0.0, float(u[0]), float(u[1]), float(u[2])], dtype=float)
        z -= np.max(z)
        ex = np.exp(z)
        return min_arm_weight + free_budget * (ex / np.sum(ex))

    def _obj(u: np.ndarray) -> float:
        w = _u_to_w(u)
        kl_val, max_se = _tangent_min_kl_and_max_se(
            tangents=tangents,
            jac4=jac4,
            n_kin=n_kin,
            var_ratios_arr=var_ratios_arr,
            rep_weights_arr=w,
            noise_sd=noise_sd,
            rho_ctrl=rho_ctrl,
            rho_rep=rho_rep,
            sample_times=sample_times,
        )
        if max_se > rel_se_threshold - 0.015:
            kl_val -= 200.0 * (max_se - (rel_se_threshold - 0.015))
        return -kl_val

    starts = [
        np.zeros(3, dtype=float),
        np.asarray([0.0, 1.5, 0.0], dtype=float),
        np.asarray([-0.3, 1.2, -0.3], dtype=float),
    ]
    best_w = np.full(n_arms, total_weight_sum / n_arms, dtype=float)
    best_score, _ = _tangent_min_kl_and_max_se(
        tangents=tangents,
        jac4=jac4,
        n_kin=n_kin,
        var_ratios_arr=var_ratios_arr,
        rep_weights_arr=best_w,
        noise_sd=noise_sd,
        rho_ctrl=rho_ctrl,
        rho_rep=rho_rep,
        sample_times=sample_times,
    )
    for u0 in starts:
        res = minimize(_obj, u0, method="Nelder-Mead", options={"maxiter": 220})
        cand = _u_to_w(res.x)
        kl_c, se_c = _tangent_min_kl_and_max_se(
            tangents=tangents,
            jac4=jac4,
            n_kin=n_kin,
            var_ratios_arr=var_ratios_arr,
            rep_weights_arr=cand,
            noise_sd=noise_sd,
            rho_ctrl=rho_ctrl,
            rho_rep=rho_rep,
            sample_times=sample_times,
        )
        if se_c < rel_se_threshold and kl_c > best_score:
            best_score = kl_c
            best_w = cand
    return best_w, best_score


def _integer_compositions(total_n: int, k: int = 4, min_each: int = 1) -> list[tuple[int, ...]]:
    rem = total_n - k * min_each
    if rem < 0:
        return []
    out: list[tuple[int, ...]] = []
    for a in range(rem + 1):
        for b in range(rem - a + 1):
            for c in range(rem - a - b + 1):
                d = rem - a - b - c
                out.append((a + min_each, b + min_each, c + min_each, d + min_each))
    return out


def _hamilton_round_weights(weights: np.ndarray, total_n: int, min_each: int = 1) -> tuple[int, ...]:
    n_arms = int(weights.size)
    counts = np.full(n_arms, min_each, dtype=int)
    rem = total_n - n_arms * min_each
    if rem <= 0:
        return tuple(int(v) for v in counts)
    norm_w = weights / max(float(np.sum(weights)), 1e-12)
    raw = norm_w * rem
    floors = np.floor(raw).astype(int)
    counts += floors
    left = int(rem - int(np.sum(floors)))
    if left > 0:
        frac = raw - floors
        for idx in np.argsort(frac)[::-1][:left]:
            counts[int(idx)] += 1
    return tuple(int(v) for v in counts)


def evaluate_covariance_aware_gls_design(
    *,
    initial: CoupledInitialState,
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    analyzed_parameters: list[str] | tuple[str, ...] | None = None,
    assay_ids: list[str] | tuple[str, ...] | None = None,
    stress_levels: list[float] | tuple[float, ...] = DEFAULT_COMPACT_WASHOUT_DOSES,
    pulse_duration: float = 3.0,
    washout_duration: float = 12.0,
    sample_times: list[float] | tuple[float, ...] = DEFAULT_COMPACT_WASHOUT_TIMES,
    nominal_oma1_efficacy: float = 0.25,
    nominal_dele1_basal_shift: float = 0.25,
    noise_sd: float = 0.015,
    rel_se_threshold: float = 0.35,
    arm_variance_ratios: dict[str, float] | None = None,
    rho_ctrl: float = DEFAULT_RHO_CTRL,
    rho_rep: float = DEFAULT_RHO_REP,
    min_arm_replicate_fraction: float = 0.40,
    optimize_temporal_schedule: bool = True,
    candidate_schedules: list[dict[str, Any]] | tuple[dict[str, Any], ...] | None = None,
    kinetic_nuisance_parameters: list[str] | tuple[str, ...] | None = None,
    max_nfev: int = 14,
    dt: float = 0.05,
    max_output_points: int = 301,
) -> dict[str, Any]:
    """Compare diagonal-GLS/OLS vs exact non-diagonal GLS and optimize temporal+replicate Minimax-KL."""
    times = _validate_temporal_and_corr_args(
        sample_times=sample_times,
        pulse_duration=pulse_duration,
        washout_duration=washout_duration,
        rho_ctrl=rho_ctrl,
        rho_rep=rho_rep,
        noise_sd=noise_sd,
        rel_se_threshold=rel_se_threshold,
        max_nfev=max_nfev,
    )
    if not (0.20 <= min_arm_replicate_fraction <= 0.90):
        raise ValueError("min_arm_replicate_fraction must lie within [0.20, 0.90]")
    doses = validate_stress_levels(list(stress_levels), default=DEFAULT_COMPACT_WASHOUT_DOSES)
    analyzed = validate_parameter_names(list(DEFAULT_ANALYZED_PARAMETERS if analyzed_parameters is None else analyzed_parameters))
    hyp_kin = validate_parameter_names(
        list(WASHOUT_DEFAULT_HYPOTHESIS_NUISANCES if kinetic_nuisance_parameters is None else kinetic_nuisance_parameters)
    )
    chosen_assays = _validate_assay_ids(DEFAULT_MINIMAL_WASHOUT_ASSAYS if assay_ids is None else assay_ids)
    chosen_obs = tuple(dict.fromkeys(OBSERVATION_LAYERS["transcript_proxies_only"] + sum((CANDIDATE_LAB_ASSAYS[a]["observables"] for a in chosen_assays), ())))

    arm_cache: dict[tuple[Any, ...], np.ndarray] = {}
    arm_ids, jac_nom = _compute_arm_tensor_jacobian(
        initial=initial,
        parameters=parameters,
        inputs=inputs,
        kinetic_names=analyzed,
        nominal_oma1_efficacy=nominal_oma1_efficacy,
        nominal_dele1_basal_shift=nominal_dele1_basal_shift,
        doses=doses,
        observables=chosen_obs,
        pulse_duration=pulse_duration,
        washout_duration=washout_duration,
        sample_times=times,
        dt=dt,
        max_output_points=max_output_points,
        arm_cache=arm_cache,
    )
    v_arr = _resolve_arm_var_ratios(arm_ids, arm_variance_ratios)
    w_uniform = np.ones(len(arm_ids), dtype=float)
    fisher_uniform_corr = _summarize_covariance_fisher(
        jac4=jac_nom,
        kinetic_names=analyzed,
        var_ratios_arr=v_arr,
        rep_weights_arr=w_uniform,
        noise_sd=noise_sd,
        rho_ctrl=rho_ctrl,
        rho_rep=rho_rep,
        sample_times=times,
        rel_se_threshold=rel_se_threshold,
    )
    kl_uniform_corr = _evaluate_correlated_hypothesis_kl(
        initial=initial,
        parameters=parameters,
        inputs=inputs,
        hyp_kin=hyp_kin,
        doses=doses,
        observables=chosen_obs,
        pulse_duration=pulse_duration,
        washout_duration=washout_duration,
        sample_times=times,
        var_ratios_arr=v_arr,
        rep_weights_arr=w_uniform,
        noise_sd=noise_sd,
        rho_ctrl=rho_ctrl,
        rho_rep=rho_rep,
        max_nfev=max_nfev,
        dt=dt,
        max_output_points=max_output_points,
        arm_cache=arm_cache,
        fast_pairs=tuple(p for p in ALL_HYPOTHESIS_PAIRS if p not in FOCUS_KL_PAIRS[:2]),
    )
    tangents_nom = _build_active_bound_tangents(kl_uniform_corr, pair_filter=FOCUS_KL_PAIRS[:2])
    warm_nom = dict(kl_uniform_corr["_internals"]["fitted_cands"])
    noiseless_nom = dict(kl_uniform_corr["_internals"]["noiseless"])
    kl_uniform_corr.pop("_internals", None)

    # Diagonal minimax-KL benchmark (e.g., rho_ctrl=0, rho_rep=0) tested under correlated truth
    w_diag_minimax, _ = _optimize_continuous_minimax_weights(
        tangents=tangents_nom,
        jac4=jac_nom,
        n_kin=len(analyzed),
        var_ratios_arr=v_arr,
        noise_sd=noise_sd,
        rho_ctrl=0.0,
        rho_rep=0.0,
        sample_times=times,
        total_weight_sum=4.0,
        min_arm_weight=min_arm_replicate_fraction,
        rel_se_threshold=rel_se_threshold,
    )
    fisher_diag_on_corr = _summarize_covariance_fisher(
        jac4=jac_nom,
        kinetic_names=analyzed,
        var_ratios_arr=v_arr,
        rep_weights_arr=w_diag_minimax,
        noise_sd=noise_sd,
        rho_ctrl=rho_ctrl,
        rho_rep=rho_rep,
        sample_times=times,
        rel_se_threshold=rel_se_threshold,
    )
    kl_diag_on_corr = _evaluate_correlated_hypothesis_kl(
        initial=initial,
        parameters=parameters,
        inputs=inputs,
        hyp_kin=hyp_kin,
        doses=doses,
        observables=chosen_obs,
        pulse_duration=pulse_duration,
        washout_duration=washout_duration,
        sample_times=times,
        var_ratios_arr=v_arr,
        rep_weights_arr=w_diag_minimax,
        noise_sd=noise_sd,
        rho_ctrl=rho_ctrl,
        rho_rep=rho_rep,
        max_nfev=max_nfev,
        dt=dt,
        max_output_points=max_output_points,
        pair_subset=FOCUS_KL_PAIRS[:2],
        initial_guesses=warm_nom,
        cached_noiseless=noiseless_nom,
        arm_cache=arm_cache,
        warm_tangents=tangents_nom,
    )
    kl_diag_on_corr.pop("_internals", None)

    # Exact Covariance-Aware replicate minimax optimization on nominal schedule
    w_cov_minimax, _ = _optimize_continuous_minimax_weights(
        tangents=tangents_nom,
        jac4=jac_nom,
        n_kin=len(analyzed),
        var_ratios_arr=v_arr,
        noise_sd=noise_sd,
        rho_ctrl=rho_ctrl,
        rho_rep=rho_rep,
        sample_times=times,
        total_weight_sum=4.0,
        min_arm_weight=min_arm_replicate_fraction,
        rel_se_threshold=rel_se_threshold,
    )
    fisher_cov_minimax = _summarize_covariance_fisher(
        jac4=jac_nom,
        kinetic_names=analyzed,
        var_ratios_arr=v_arr,
        rep_weights_arr=w_cov_minimax,
        noise_sd=noise_sd,
        rho_ctrl=rho_ctrl,
        rho_rep=rho_rep,
        sample_times=times,
        rel_se_threshold=rel_se_threshold,
    )
    kl_cov_minimax = _evaluate_correlated_hypothesis_kl(
        initial=initial,
        parameters=parameters,
        inputs=inputs,
        hyp_kin=hyp_kin,
        doses=doses,
        observables=chosen_obs,
        pulse_duration=pulse_duration,
        washout_duration=washout_duration,
        sample_times=times,
        var_ratios_arr=v_arr,
        rep_weights_arr=w_cov_minimax,
        noise_sd=noise_sd,
        rho_ctrl=rho_ctrl,
        rho_rep=rho_rep,
        max_nfev=max_nfev,
        dt=dt,
        max_output_points=max_output_points,
        pair_subset=FOCUS_KL_PAIRS[:2],
        initial_guesses=warm_nom,
        cached_noiseless=noiseless_nom,
        arm_cache=arm_cache,
        warm_tangents=tangents_nom,
    )
    warm_cov = dict(kl_cov_minimax["_internals"]["fitted_cands"])
    kl_cov_minimax.pop("_internals", None)

    # Joint temporal + replicate optimization across candidate washout timing schedules
    total_horizon = float(pulse_duration + washout_duration)
    temporal_scan: list[dict[str, Any]] = [
        {
            "schedule_id": "nominal_input_schedule",
            "pulse_duration": float(pulse_duration),
            "washout_duration": float(washout_duration),
            "sample_times": list(times),
            "replicate_weights": {aid: round(float(w_cov_minimax[i]), 4) for i, aid in enumerate(arm_ids)},
            "fisher": fisher_cov_minimax,
            "hypothesis_discrimination": kl_cov_minimax,
        }
    ]
    best_joint_entry = temporal_scan[0]
    best_joint_kl = float(kl_cov_minimax["min_pairwise_kl_ncp"])

    if optimize_temporal_schedule:
        raw_cands = DEFAULT_TEMPORAL_CANDIDATE_SCHEDULES if candidate_schedules is None else tuple(candidate_schedules)
        staged: list[dict[str, Any]] = []
        for cand in raw_cands:
            c_pd = float(cand["pulse_duration"])
            c_times = tuple(float(t) for t in cand["sample_times"])
            if abs(c_pd - float(pulse_duration)) < 1e-6 and c_times == times:
                continue
            if c_pd <= 0.0 or c_times[-1] > total_horizon + 1e-9:
                continue
            c_wd = max(0.0, total_horizon - c_pd)
            c_cache: dict[tuple[Any, ...], np.ndarray] = {}
            _, c_jac = _compute_arm_tensor_jacobian(
                initial=initial,
                parameters=parameters,
                inputs=inputs,
                kinetic_names=analyzed,
                nominal_oma1_efficacy=nominal_oma1_efficacy,
                nominal_dele1_basal_shift=nominal_dele1_basal_shift,
                doses=doses,
                observables=chosen_obs,
                pulse_duration=c_pd,
                washout_duration=c_wd,
                sample_times=c_times,
                dt=dt,
                max_output_points=max_output_points,
                arm_cache=c_cache,
            )
            c_kl0 = _evaluate_correlated_hypothesis_kl(
                initial=initial,
                parameters=parameters,
                inputs=inputs,
                hyp_kin=hyp_kin,
                doses=doses,
                observables=chosen_obs,
                pulse_duration=c_pd,
                washout_duration=c_wd,
                sample_times=c_times,
                var_ratios_arr=v_arr,
                rep_weights_arr=w_uniform,
                noise_sd=noise_sd,
                rho_ctrl=rho_ctrl,
                rho_rep=rho_rep,
                max_nfev=max(5, min(max_nfev, 7)),
                dt=dt,
                max_output_points=max_output_points,
                pair_subset=FOCUS_KL_PAIRS[:2],
                initial_guesses=warm_nom,
                arm_cache=c_cache,
                fast_tangent_screen=True,
            )
            c_tangents = list(c_kl0["_internals"]["screened_tangents"])
            c_warm = dict(c_kl0["_internals"]["fitted_cands"])
            c_nl = dict(c_kl0["_internals"]["noiseless"])
            c_kl0.pop("_internals", None)
            c_w, c_surr_kl = _optimize_continuous_minimax_weights(
                tangents=c_tangents,
                jac4=c_jac,
                n_kin=len(analyzed),
                var_ratios_arr=v_arr,
                noise_sd=noise_sd,
                rho_ctrl=rho_ctrl,
                rho_rep=rho_rep,
                sample_times=c_times,
                total_weight_sum=4.0,
                min_arm_weight=min_arm_replicate_fraction,
                rel_se_threshold=rel_se_threshold,
            )
            c_fisher = _summarize_covariance_fisher(
                jac4=c_jac,
                kinetic_names=analyzed,
                var_ratios_arr=v_arr,
                rep_weights_arr=c_w,
                noise_sd=noise_sd,
                rho_ctrl=rho_ctrl,
                rho_rep=rho_rep,
                sample_times=c_times,
                rel_se_threshold=rel_se_threshold,
            )
            staged.append({
                "schedule_id": str(cand.get("schedule_id", f"p{c_pd:.1f}_{len(c_times)}t")),
                "c_pd": c_pd,
                "c_wd": c_wd,
                "c_times": c_times,
                "c_w": c_w,
                "c_fisher": c_fisher,
                "c_warm": c_warm,
                "c_nl": c_nl,
                "c_cache": c_cache,
                "c_tangents": c_tangents,
                "c_surr_kl": float(c_surr_kl),
            })

        ranked_idx = sorted(
            range(len(staged)),
            key=lambda i: (bool(staged[i]["c_fisher"]["full_11_of_11_cov_gls"]), staged[i]["c_surr_kl"]),
            reverse=True,
        )
        top_set = set(ranked_idx[:2])
        for idx, st in enumerate(staged):
            c_kl_opt = _evaluate_correlated_hypothesis_kl(
                initial=initial,
                parameters=parameters,
                inputs=inputs,
                hyp_kin=hyp_kin,
                doses=doses,
                observables=chosen_obs,
                pulse_duration=st["c_pd"],
                washout_duration=st["c_wd"],
                sample_times=st["c_times"],
                var_ratios_arr=v_arr,
                rep_weights_arr=st["c_w"],
                noise_sd=noise_sd,
                rho_ctrl=rho_ctrl,
                rho_rep=rho_rep,
                max_nfev=max_nfev if idx in top_set else max(4, min(max_nfev, 5)),
                dt=dt,
                max_output_points=max_output_points,
                pair_subset=FOCUS_KL_PAIRS[:2] if idx in top_set else (FOCUS_KL_PAIRS[1],),
                initial_guesses={**warm_nom, **st["c_warm"]} if idx in top_set else st["c_warm"],
                cached_noiseless=st["c_nl"],
                arm_cache=st["c_cache"],
                warm_tangents=st["c_tangents"],
                fast_tangent_screen=(idx in top_set),
            )
            c_kl_opt.pop("_internals", None)
            entry = {
                "schedule_id": st["schedule_id"],
                "pulse_duration": st["c_pd"],
                "washout_duration": st["c_wd"],
                "sample_times": list(st["c_times"]),
                "replicate_weights": {aid: round(float(st["c_w"][i]), 4) for i, aid in enumerate(arm_ids)},
                "fisher": st["c_fisher"],
                "hypothesis_discrimination": c_kl_opt,
            }
            temporal_scan.append(entry)
            c_min_kl = float(c_kl_opt["min_pairwise_kl_ncp"])
            if st["c_fisher"]["full_11_of_11_cov_gls"] and c_min_kl > best_joint_kl:
                best_joint_kl = c_min_kl
                best_joint_entry = entry

    # Correlation sensitivity curve on nominal schedule across (rho_ctrl, rho_rep)
    corr_sensitivity: list[dict[str, Any]] = []
    for rc, rr in ((0.0, 0.0), (float(rho_ctrl), 0.0), (float(rho_ctrl), float(rho_rep)), (0.65, 0.50)):
        f_unif_s = _summarize_covariance_fisher(
            jac4=jac_nom,
            kinetic_names=analyzed,
            var_ratios_arr=v_arr,
            rep_weights_arr=w_uniform,
            noise_sd=noise_sd,
            rho_ctrl=rc,
            rho_rep=rr,
            sample_times=times,
            rel_se_threshold=rel_se_threshold,
        )
        kl_u_surr, _ = _tangent_min_kl_and_max_se(
            tangents=tangents_nom,
            jac4=jac_nom,
            n_kin=len(analyzed),
            var_ratios_arr=v_arr,
            rep_weights_arr=w_uniform,
            noise_sd=noise_sd,
            rho_ctrl=rc,
            rho_rep=rr,
            sample_times=times,
        )
        kl_opt_surr, se_opt_s = _tangent_min_kl_and_max_se(
            tangents=tangents_nom,
            jac4=jac_nom,
            n_kin=len(analyzed),
            var_ratios_arr=v_arr,
            rep_weights_arr=w_cov_minimax,
            noise_sd=noise_sd,
            rho_ctrl=rc,
            rho_rep=rr,
            sample_times=times,
        )
        corr_sensitivity.append({
            "rho_ctrl": round(rc, 4),
            "rho_rep": round(rr, 4),
            "uniform_max_se_cov_gls": f_unif_s["max_relative_se_cov_gls"],
            "uniform_max_se_diag_sandwich": f_unif_s["max_relative_se_diag_gls_sandwich"],
            "uniform_min_kl_surrogate": round(kl_u_surr, 3),
            "cov_minimax_max_se": round(se_opt_s, 4),
            "cov_minimax_min_kl_surrogate": round(kl_opt_surr, 3),
        })

    unif_kl_val = float(kl_uniform_corr["min_pairwise_kl_ncp"])
    diag_on_corr_kl = float(kl_diag_on_corr["min_pairwise_kl_ncp"])
    cov_fixed_kl = float(kl_cov_minimax["min_pairwise_kl_ncp"])

    return {
        "schema": COVARIANCE_AWARE_GLS_SCHEMA,
        "integration_release": "4.103.0-RI14",
        "analysis_kind": "non_diagonal_covariance_aware_gls_and_joint_temporal_design",
        "controls": {
            "assay_ids": list(chosen_assays),
            "observables": list(chosen_obs),
            "stress_levels": list(doses),
            "nominal_pulse_duration": float(pulse_duration),
            "nominal_washout_duration": float(washout_duration),
            "nominal_sample_times": list(times),
            "rho_ctrl": float(rho_ctrl),
            "rho_rep": float(rho_rep),
            "noise_sd": float(noise_sd),
            "rel_se_threshold": float(rel_se_threshold),
            "arm_variance_ratios": {aid: round(float(v_arr[i]), 6) for i, aid in enumerate(arm_ids)},
            "min_arm_replicate_fraction": float(min_arm_replicate_fraction),
            "simulated_outputs_are_not_measurements": True,
        },
        "strategies": {
            "uniform_correlated_baseline": {
                "replicate_weights": {aid: 1.0 for aid in arm_ids},
                "fisher": fisher_uniform_corr,
                "hypothesis_discrimination": kl_uniform_corr,
            },
            "diagonal_minimax_misspecified_under_corr": {
                "replicate_weights": {aid: round(float(w_diag_minimax[i]), 4) for i, aid in enumerate(arm_ids)},
                "fisher": fisher_diag_on_corr,
                "hypothesis_discrimination": kl_diag_on_corr,
            },
            "covariance_aware_minimax_fixed_time": {
                "replicate_weights": {aid: round(float(w_cov_minimax[i]), 4) for i, aid in enumerate(arm_ids)},
                "fisher": fisher_cov_minimax,
                "hypothesis_discrimination": kl_cov_minimax,
            },
            "joint_temporal_and_replicate_optimal": best_joint_entry,
        },
        "temporal_optimization_candidates": temporal_scan,
        "correlation_sensitivity_sweep": corr_sensitivity,
        "summary": {
            "scalar_observation_count": fisher_uniform_corr["scalar_observation_count"],
            "uniform_correlated_max_se_cov_gls": fisher_uniform_corr["max_relative_se_cov_gls"],
            "uniform_correlated_max_se_diag_sandwich": fisher_uniform_corr["max_relative_se_diag_gls_sandwich"],
            "max_cov_gls_se_reduction_vs_diag_sandwich_pct": fisher_uniform_corr["max_cov_gls_se_reduction_vs_diag_sandwich_pct"],
            "max_cov_gls_se_reduction_vs_ols_sandwich_pct": fisher_uniform_corr["max_cov_gls_se_reduction_vs_ols_sandwich_pct"],
            "uniform_correlated_min_kl": unif_kl_val,
            "diagonal_minimax_under_corr_min_kl": diag_on_corr_kl,
            "diagonal_misspecification_kl_loss_vs_uniform_pct": round((diag_on_corr_kl / max(unif_kl_val, 1e-12) - 1.0) * 100.0, 2),
            "covariance_aware_fixed_time_min_kl": cov_fixed_kl,
            "covariance_aware_kl_gain_over_uniform_pct": round((cov_fixed_kl / max(unif_kl_val, 1e-12) - 1.0) * 100.0, 2),
            "joint_optimal_schedule_id": best_joint_entry["schedule_id"],
            "joint_optimal_min_kl": best_joint_kl,
            "joint_optimal_kl_gain_over_uniform_pct": round((best_joint_kl / max(unif_kl_val, 1e-12) - 1.0) * 100.0, 2),
            "joint_optimal_11_of_11_preserved": best_joint_entry["fisher"]["full_11_of_11_cov_gls"],
        },
        "calibration_gate": {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": "Covariance-aware GLS and joint temporal washout design optimize synthetic identifiability without real-data fitting.",
        },
        "scientific_scope": {
            "statistics_computed_by_medusa": False,
            "parameter_calibration_performed": False,
            "mechanistic_validation_claimed": False,
            "clinical_use_authorized": False,
        },
    }


def evaluate_integer_and_robust_washout_design(
    *,
    initial: CoupledInitialState,
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    analyzed_parameters: list[str] | tuple[str, ...] | None = None,
    assay_ids: list[str] | tuple[str, ...] | None = None,
    stress_levels: list[float] | tuple[float, ...] = DEFAULT_COMPACT_WASHOUT_DOSES,
    pulse_duration: float = 3.0,
    washout_duration: float = 12.0,
    sample_times: list[float] | tuple[float, ...] = DEFAULT_COMPACT_WASHOUT_TIMES,
    replicate_budgets: list[int] | tuple[int, ...] = (8, 10, 12, 16),
    reference_replicates_per_arm: float = 3.0,
    min_replicates_per_arm: int = 1,
    corner_regimes: list[dict[str, Any]] | tuple[dict[str, Any], ...] | None = None,
    conservative_h3_basal_shift: float = 0.22,
    arm_variance_ratios: dict[str, float] | None = None,
    rho_ctrl: float = DEFAULT_RHO_CTRL,
    rho_rep: float = DEFAULT_RHO_REP,
    noise_sd: float = 0.015,
    rel_se_threshold: float = 0.35,
    kinetic_nuisance_parameters: list[str] | tuple[str, ...] | None = None,
    max_nfev: int = 14,
    dt: float = 0.05,
    max_output_points: int = 301,
) -> dict[str, Any]:
    """Enumerate exact integer replicate allocations across budgets and maximize worst-corner robustness."""
    times = _validate_temporal_and_corr_args(
        sample_times=sample_times,
        pulse_duration=pulse_duration,
        washout_duration=washout_duration,
        rho_ctrl=rho_ctrl,
        rho_rep=rho_rep,
        noise_sd=noise_sd,
        rel_se_threshold=rel_se_threshold,
        max_nfev=max_nfev,
    )
    budgets = tuple(sorted(set(int(b) for b in replicate_budgets)))
    if not budgets or any(b < 4 * min_replicates_per_arm or b > 32 for b in budgets):
        raise ValueError("replicate_budgets entries must lie within [4 * min_replicates_per_arm, 32]")
    if not (1.0 <= reference_replicates_per_arm <= 12.0):
        raise ValueError("reference_replicates_per_arm must lie within [1.0, 12.0]")
    if not (1 <= min_replicates_per_arm <= 4):
        raise ValueError("min_replicates_per_arm must lie within [1, 4]")
    if not (0.14 <= conservative_h3_basal_shift <= 0.45):
        raise ValueError("conservative_h3_basal_shift must lie within [0.14, 0.45]")

    regimes = tuple(DEFAULT_UNCERTAINTY_CORNER_REGIMES if corner_regimes is None else corner_regimes)
    if not regimes or len(regimes) > 9:
        raise ValueError("corner_regimes must contain between 1 and 9 entries")
    for reg in regimes:
        if not (0.05 <= float(reg["oma1_efficacy_scale"]) <= 0.95):
            raise ValueError("corner regime oma1_efficacy_scale must lie within [0.05, 0.95]")
        if not (0.05 <= float(reg["dele1_basal_state_shift"]) <= 0.95):
            raise ValueError("corner regime dele1_basal_state_shift must lie within [0.05, 0.95]")

    doses = validate_stress_levels(list(stress_levels), default=DEFAULT_COMPACT_WASHOUT_DOSES)
    analyzed = validate_parameter_names(list(DEFAULT_ANALYZED_PARAMETERS if analyzed_parameters is None else analyzed_parameters))
    hyp_kin = validate_parameter_names(
        list(WASHOUT_DEFAULT_HYPOTHESIS_NUISANCES if kinetic_nuisance_parameters is None else kinetic_nuisance_parameters)
    )
    chosen_assays = _validate_assay_ids(DEFAULT_MINIMAL_WASHOUT_ASSAYS if assay_ids is None else assay_ids)
    chosen_obs = tuple(dict.fromkeys(OBSERVATION_LAYERS["transcript_proxies_only"] + sum((CANDIDATE_LAB_ASSAYS[a]["observables"] for a in chosen_assays), ())))

    # Precompute Jacobian tensor per uncertainty corner regime (reusing invariant arms across corners)
    arm_cache: dict[tuple[Any, ...], np.ndarray] = {}
    jac_by_regime: dict[str, np.ndarray] = {}
    arm_ids: tuple[str, ...] = ()
    for reg in regimes:
        rid = str(reg["regime_id"])
        arm_ids, jac_r = _compute_arm_tensor_jacobian(
            initial=initial,
            parameters=parameters,
            inputs=inputs,
            kinetic_names=analyzed,
            nominal_oma1_efficacy=float(reg["oma1_efficacy_scale"]),
            nominal_dele1_basal_shift=float(reg["dele1_basal_state_shift"]),
            doses=doses,
            observables=chosen_obs,
            pulse_duration=pulse_duration,
            washout_duration=washout_duration,
            sample_times=times,
            dt=dt,
            max_output_points=max_output_points,
            arm_cache=arm_cache,
        )
        jac_by_regime[rid] = jac_r
    v_arr = _resolve_arm_var_ratios(arm_ids, arm_variance_ratios)
    w_unit = np.ones(len(arm_ids), dtype=float)

    # Active-bound KL tangents under BOTH nominal (0.26) and conservative (e.g. 0.22) H3 shift
    kl_nom0 = _evaluate_correlated_hypothesis_kl(
        initial=initial,
        parameters=parameters,
        inputs=inputs,
        hyp_kin=hyp_kin,
        doses=doses,
        observables=chosen_obs,
        pulse_duration=pulse_duration,
        washout_duration=washout_duration,
        sample_times=times,
        var_ratios_arr=v_arr,
        rep_weights_arr=w_unit,
        noise_sd=noise_sd,
        rho_ctrl=rho_ctrl,
        rho_rep=rho_rep,
        max_nfev=max_nfev,
        dt=dt,
        max_output_points=max_output_points,
        h3_basal_shift_truth=0.26,
        pair_subset=FOCUS_KL_PAIRS[:2],
        arm_cache=arm_cache,
    )
    tangents_nom = _build_active_bound_tangents(kl_nom0)
    warm_nom = dict(kl_nom0["_internals"]["fitted_cands"])
    nl_nom = dict(kl_nom0["_internals"]["noiseless"])
    kl_nom0.pop("_internals", None)

    h3_cons_pairs = (FOCUS_KL_PAIRS[1],)
    kl_cons0 = _evaluate_correlated_hypothesis_kl(
        initial=initial,
        parameters=parameters,
        inputs=inputs,
        hyp_kin=hyp_kin,
        doses=doses,
        observables=chosen_obs,
        pulse_duration=pulse_duration,
        washout_duration=washout_duration,
        sample_times=times,
        var_ratios_arr=v_arr,
        rep_weights_arr=w_unit,
        noise_sd=noise_sd,
        rho_ctrl=rho_ctrl,
        rho_rep=rho_rep,
        max_nfev=max(8, max_nfev - 2),
        dt=dt,
        max_output_points=max_output_points,
        h3_basal_shift_truth=conservative_h3_basal_shift,
        pair_subset=h3_cons_pairs,
        initial_guesses=warm_nom,
        arm_cache=arm_cache,
        fast_tangent_screen=True,
    )
    h3_cons_set = set(h3_cons_pairs)
    tangents_cons = [t for t in tangents_nom if t[0] not in h3_cons_set] + list(kl_cons0["_internals"]["screened_tangents"])
    warm_cons = {**warm_nom, **kl_cons0["_internals"]["fitted_cands"]}
    nl_cons = dict(kl_cons0["_internals"]["noiseless"])
    kl_cons0.pop("_internals", None)

    jac_nom = jac_by_regime[str(regimes[0]["regime_id"])]
    budget_sweep: list[dict[str, Any]] = []
    min_budget_11: int | None = None
    min_budget_strong: int | None = None
    ref_n12_entry: dict[str, Any] | None = None

    def _worst_corner_fisher(w_vec: np.ndarray) -> tuple[bool, float, str, dict[str, Any]]:
        worst_se = 0.0
        worst_reg = ""
        all_ok = True
        per_reg: dict[str, Any] = {}
        for rid, j4 in jac_by_regime.items():
            f_r = _summarize_covariance_fisher(
                jac4=j4,
                kinetic_names=analyzed,
                var_ratios_arr=v_arr,
                rep_weights_arr=w_vec,
                noise_sd=noise_sd,
                rho_ctrl=rho_ctrl,
                rho_rep=rho_rep,
                sample_times=times,
                rel_se_threshold=rel_se_threshold,
            )
            se_r = float(f_r["max_relative_se_cov_gls"])
            if not f_r["full_11_of_11_cov_gls"]:
                all_ok = False
            if se_r > worst_se:
                worst_se = se_r
                worst_reg = rid
            per_reg[rid] = {
                "well_conditioned_count": f_r["well_conditioned_joint_nuisance_count"],
                "full_11_of_11": f_r["full_11_of_11_cov_gls"],
                "max_relative_se": se_r,
                "blinded_parameters": f_r["blinded_cov_gls_parameters"],
            }
        return all_ok, round(worst_se, 4), worst_reg, per_reg

    for total_n in budgets:
        target_w_sum = float(total_n) / float(reference_replicates_per_arm)
        min_w = float(min_replicates_per_arm) / float(reference_replicates_per_arm)

        w_cont, _ = _optimize_continuous_minimax_weights(
            tangents=tangents_nom,
            jac4=jac_nom,
            n_kin=len(analyzed),
            var_ratios_arr=v_arr,
            noise_sd=noise_sd,
            rho_ctrl=rho_ctrl,
            rho_rep=rho_rep,
            sample_times=times,
            total_weight_sum=target_w_sum,
            min_arm_weight=min_w,
            rel_se_threshold=rel_se_threshold,
        )
        rounded_n = _hamilton_round_weights(w_cont, total_n, min_replicates_per_arm)

        comps = _integer_compositions(total_n, len(arm_ids), min_replicates_per_arm)
        best_robust_n: tuple[int, ...] | None = None
        best_robust_surr = -1.0
        best_feasible_n: tuple[int, ...] | None = None
        best_feasible_surr = -1.0

        for n_vec in comps:
            w_int = np.asarray(n_vec, dtype=float) / float(reference_replicates_per_arm)
            _, _, inv_l_arm, _, inv_l_time = _build_kronecker_whitener(
                var_ratios_arr=v_arr,
                rep_weights_arr=w_int,
                noise_sd=noise_sd,
                rho_ctrl=rho_ctrl,
                rho_rep=rho_rep,
                sample_times=times,
            )
            all_ok = True
            for j4 in jac_by_regime.values():
                max_se_r = _max_fisher_se_fast(
                    jac4=j4,
                    n_kin=len(analyzed),
                    inv_l_arm=inv_l_arm,
                    inv_l_time=inv_l_time,
                )
                if max_se_r >= rel_se_threshold:
                    all_ok = False
                    break
            if best_robust_n is not None and not all_ok:
                continue
            kl_n = _tangent_min_kl_fast(
                tangents=tangents_nom,
                inv_l_arm=inv_l_arm,
                inv_l_time=inv_l_time,
            )
            kl_c = _tangent_min_kl_fast(
                tangents=tangents_cons,
                inv_l_arm=inv_l_arm,
                inv_l_time=inv_l_time,
            )
            score_robust = min(kl_n, kl_c)
            if all_ok and score_robust > best_robust_surr:
                best_robust_surr = score_robust
                best_robust_n = n_vec
            if score_robust > best_feasible_surr:
                best_feasible_surr = score_robust
                best_feasible_n = n_vec

        chosen_n = best_robust_n if best_robust_n is not None else (best_feasible_n or rounded_n)
        w_chosen = np.asarray(chosen_n, dtype=float) / float(reference_replicates_per_arm)
        all_ok_c, worst_se_c, worst_reg_c, corner_details_c = _worst_corner_fisher(w_chosen)

        kl_int_exact = _evaluate_correlated_hypothesis_kl(
            initial=initial,
            parameters=parameters,
            inputs=inputs,
            hyp_kin=hyp_kin,
            doses=doses,
            observables=chosen_obs,
            pulse_duration=pulse_duration,
            washout_duration=washout_duration,
            sample_times=times,
            var_ratios_arr=v_arr,
            rep_weights_arr=w_chosen,
            noise_sd=noise_sd,
            rho_ctrl=rho_ctrl,
            rho_rep=rho_rep,
            max_nfev=max_nfev,
            dt=dt,
            max_output_points=max_output_points,
            h3_basal_shift_truth=0.26,
            pair_subset=ALL_HYPOTHESIS_PAIRS if total_n == 12 else FOCUS_KL_PAIRS[:2],
            initial_guesses=warm_nom,
            cached_noiseless=nl_nom,
            arm_cache=arm_cache,
            warm_tangents=tangents_nom,
            fast_pairs=tuple(p for p in ALL_HYPOTHESIS_PAIRS if p not in FOCUS_KL_PAIRS[:2]) if total_n == 12 else None,
        )
        kl_int_exact.pop("_internals", None)

        kl_cons_exact = _evaluate_correlated_hypothesis_kl(
            initial=initial,
            parameters=parameters,
            inputs=inputs,
            hyp_kin=hyp_kin,
            doses=doses,
            observables=chosen_obs,
            pulse_duration=pulse_duration,
            washout_duration=washout_duration,
            sample_times=times,
            var_ratios_arr=v_arr,
            rep_weights_arr=w_chosen,
            noise_sd=noise_sd,
            rho_ctrl=rho_ctrl,
            rho_rep=rho_rep,
            max_nfev=max_nfev,
            dt=dt,
            max_output_points=max_output_points,
            h3_basal_shift_truth=conservative_h3_basal_shift,
            pair_subset=(FOCUS_KL_PAIRS[1],),
            initial_guesses=warm_cons,
            cached_noiseless=nl_cons,
            arm_cache=arm_cache,
            warm_tangents=tangents_cons,
        )
        kl_cons_exact.pop("_internals", None)
        h1_h2_lam = float(kl_int_exact["kl_noncentrality_matrix"]["H1_partial_oma1_leakage"]["H2_oma1_independent_bypass"])
        h1_h3_cons_lam = float(kl_cons_exact["min_pairwise_kl_ncp"])
        kl_cons_exact["kl_noncentrality_matrix"]["H1_partial_oma1_leakage"]["H2_oma1_independent_bypass"] = round(h1_h2_lam, 3)
        if h1_h2_lam < h1_h3_cons_lam:
            n_obs_c = int(kl_cons_exact["observation_count"])
            dbic_c = h1_h2_lam + math.log(max(n_obs_c, 1))
            err_c = float(norm.sf(math.sqrt(max(h1_h2_lam, 0.0)) / 2.0))
            kl_cons_exact["min_pairwise_kl_ncp"] = round(h1_h2_lam, 3)
            kl_cons_exact["weakest_hypothesis_pair"] = "H1_partial_oma1_leakage__vs__H2_oma1_independent_bypass"
            kl_cons_exact["min_expected_delta_bic"] = round(dbic_c, 3)
            kl_cons_exact["max_pairwise_error_bound"] = round(err_c, 6)
            kl_cons_exact["strong_discrimination_unlocked"] = bool(dbic_c >= 6.0 and err_c <= 0.065)

        kl_cont_exact = _evaluate_correlated_hypothesis_kl(
            initial=initial,
            parameters=parameters,
            inputs=inputs,
            hyp_kin=hyp_kin,
            doses=doses,
            observables=chosen_obs,
            pulse_duration=pulse_duration,
            washout_duration=washout_duration,
            sample_times=times,
            var_ratios_arr=v_arr,
            rep_weights_arr=w_cont,
            noise_sd=noise_sd,
            rho_ctrl=rho_ctrl,
            rho_rep=rho_rep,
            max_nfev=max_nfev,
            dt=dt,
            max_output_points=max_output_points,
            h3_basal_shift_truth=0.26,
            pair_subset=FOCUS_KL_PAIRS[:2],
            initial_guesses=warm_nom,
            cached_noiseless=nl_nom,
            arm_cache=arm_cache,
            warm_tangents=tangents_nom,
        )
        kl_cont_exact.pop("_internals", None)

        base_int_n = tuple([total_n // 4 + (1 if i < (total_n % 4) else 0) for i in range(4)])
        w_bal = np.asarray(base_int_n, dtype=float) / float(reference_replicates_per_arm)
        bal_ok, bal_wse, _, _ = _worst_corner_fisher(w_bal)
        kl_bal_surr, _ = _tangent_min_kl_and_max_se(
            tangents=tangents_nom,
            jac4=jac_nom,
            n_kin=len(analyzed),
            var_ratios_arr=v_arr,
            rep_weights_arr=w_bal,
            noise_sd=noise_sd,
            rho_ctrl=rho_ctrl,
            rho_rep=rho_rep,
            sample_times=times,
        )

        cont_kl = float(kl_cont_exact["min_pairwise_kl_ncp"])
        int_kl = float(kl_int_exact["min_pairwise_kl_ncp"])
        quant_loss_pct = round((1.0 - int_kl / max(cont_kl, 1e-12)) * 100.0, 2)
        strong_all = bool(all_ok_c and kl_int_exact["strong_discrimination_unlocked"])

        if all_ok_c and min_budget_11 is None:
            min_budget_11 = total_n
        if strong_all and min_budget_strong is None:
            min_budget_strong = total_n

        entry = {
            "total_replicate_budget": total_n,
            "simplex_candidate_count": len(comps),
            "continuous_optimal_weights": {aid: round(float(w_cont[i]), 4) for i, aid in enumerate(arm_ids)},
            "continuous_exact_min_kl": cont_kl,
            "hamilton_rounded_counts": {aid: rounded_n[i] for i, aid in enumerate(arm_ids)},
            "balanced_baseline_counts": {aid: base_int_n[i] for i, aid in enumerate(arm_ids)},
            "balanced_all_corners_11_of_11": bal_ok,
            "balanced_worst_corner_max_se": bal_wse,
            "balanced_nominal_min_kl_surrogate": round(kl_bal_surr, 3),
            "maximin_integer_counts": {aid: chosen_n[i] for i, aid in enumerate(arm_ids)},
            "maximin_effective_weights": {aid: round(float(w_chosen[i]), 4) for i, aid in enumerate(arm_ids)},
            "quantization_efficiency_loss_pct": quant_loss_pct,
            "all_corners_11_of_11_identifiable": all_ok_c,
            "worst_corner_regime_id": worst_reg_c,
            "worst_corner_max_relative_se": worst_se_c,
            "corner_fisher_profiles": corner_details_c,
            "nominal_hypothesis_discrimination": kl_int_exact,
            "conservative_hypothesis_discrimination": kl_cons_exact,
            "robust_strong_discrimination_unlocked": strong_all,
        }
        budget_sweep.append(entry)
        if total_n == 12:
            ref_n12_entry = entry

    return {
        "schema": INTEGER_ROBUST_WASHOUT_SCHEMA,
        "integration_release": "4.103.0-RI14",
        "analysis_kind": "integer_replicate_quantization_and_maximin_corner_robustness",
        "controls": {
            "assay_ids": list(chosen_assays),
            "observables": list(chosen_obs),
            "stress_levels": list(doses),
            "pulse_duration": float(pulse_duration),
            "washout_duration": float(washout_duration),
            "sample_times": list(times),
            "replicate_budgets": list(budgets),
            "reference_replicates_per_arm": float(reference_replicates_per_arm),
            "min_replicates_per_arm": int(min_replicates_per_arm),
            "conservative_h3_basal_shift": float(conservative_h3_basal_shift),
            "rho_ctrl": float(rho_ctrl),
            "rho_rep": float(rho_rep),
            "noise_sd": float(noise_sd),
            "rel_se_threshold": float(rel_se_threshold),
            "arm_variance_ratios": {aid: round(float(v_arr[i]), 6) for i, aid in enumerate(arm_ids)},
            "corner_regimes": [dict(r) for r in regimes],
            "simulated_outputs_are_not_measurements": True,
        },
        "budget_sweep": budget_sweep,
        "summary": {
            "minimum_robust_integer_budget_11_of_11": min_budget_11,
            "minimum_robust_integer_budget_strong_discrimination": min_budget_strong,
            "reference_n12_allocation": ref_n12_entry["maximin_integer_counts"] if ref_n12_entry else None,
            "reference_n12_quantization_loss_pct": ref_n12_entry["quantization_efficiency_loss_pct"] if ref_n12_entry else None,
            "reference_n12_nominal_min_kl": ref_n12_entry["nominal_hypothesis_discrimination"]["min_pairwise_kl_ncp"] if ref_n12_entry else None,
            "reference_n12_conservative_min_kl": ref_n12_entry["conservative_hypothesis_discrimination"]["min_pairwise_kl_ncp"] if ref_n12_entry else None,
            "reference_n12_worst_corner_max_se": ref_n12_entry["worst_corner_max_relative_se"] if ref_n12_entry else None,
            "reference_n12_all_corners_11_of_11": ref_n12_entry["all_corners_11_of_11_identifiable"] if ref_n12_entry else None,
        },
        "calibration_gate": {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": "Integer plate quantization and maximin parameter-uncertainty stress tests optimize experimental design without fitting empirical observations.",
        },
        "scientific_scope": {
            "statistics_computed_by_medusa": False,
            "parameter_calibration_performed": False,
            "mechanistic_validation_claimed": False,
            "clinical_use_authorized": False,
        },
    }
