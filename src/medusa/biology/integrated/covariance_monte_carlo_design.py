"""Finite-sample Monte Carlo verification of Kronecker-correlated washout GLS designs (V4.104.0-RI15)."""

from __future__ import annotations

from dataclasses import replace
import math
from typing import Any

import numpy as np
from scipy.optimize import least_squares

from .coupled import CoupledInitialState, CoupledInputs, CoupledParameters
from .covariance_robust_washout_design import (
    ALL_HYPOTHESIS_PAIRS,
    DEFAULT_RHO_CTRL,
    DEFAULT_RHO_REP,
    _build_kronecker_whitener,
    _compute_arm_tensor_jacobian,
    _evaluate_correlated_hypothesis_kl,
    _hypothesis_truth_and_bounds,
    _resolve_arm_var_ratios,
    _simulate_arm_tensor,
    _summarize_covariance_fisher,
    _validate_temporal_and_corr_args,
)
from .design_optimizer import validate_stress_levels
from .heteroscedastic_washout_design import (
    DEFAULT_COMPACT_WASHOUT_DOSES,
    DEFAULT_COMPACT_WASHOUT_TIMES,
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
from .washout_recovery_design import WASHOUT_DEFAULT_HYPOTHESIS_NUISANCES, _validate_assay_ids

COUPLED_MC_DESIGN_VERIFICATION_SCHEMA = "medusa.biology.coupled_mc_design_verification.v1"

DEFAULT_MC_STRATEGIES: tuple[dict[str, Any], ...] = (
    {
        "strategy_id": "uniform_n12",
        "allocation": {
            "baseline_stress": 3,
            "OMA1_KD_probe": 3,
            "DELE1_KD_probe": 3,
            "HRI_KD_probe": 3,
        },
        "pulse_duration": 2.0,
        "sample_times": (1.0, 5.0, 14.0),
    },
    {
        "strategy_id": "cov_minimax_n8",
        "allocation": {
            "baseline_stress": 1,
            "OMA1_KD_probe": 1,
            "DELE1_KD_probe": 5,
            "HRI_KD_probe": 1,
        },
        "pulse_duration": 2.0,
        "sample_times": (1.0, 5.0, 14.0),
    },
    {
        "strategy_id": "cov_minimax_n12",
        "allocation": {
            "baseline_stress": 2,
            "OMA1_KD_probe": 1,
            "DELE1_KD_probe": 8,
            "HRI_KD_probe": 1,
        },
        "pulse_duration": 2.0,
        "sample_times": (1.0, 5.0, 14.0),
    },
    {
        "strategy_id": "cov_minimax_n16",
        "allocation": {
            "baseline_stress": 2,
            "OMA1_KD_probe": 1,
            "DELE1_KD_probe": 12,
            "HRI_KD_probe": 1,
        },
        "pulse_duration": 2.0,
        "sample_times": (1.0, 5.0, 14.0),
    },
)


def _whiten_kronecker(
    residual: np.ndarray,
    inv_l_arm: np.ndarray,
    inv_l_time: np.ndarray,
) -> np.ndarray:
    """Apply inverse Cholesky Kronecker factor (L_arm^{-1} x L_time^{-1}) to an (A, D, O, T) tensor."""
    return np.einsum("ia,kt,adot->idok", inv_l_arm, inv_l_time, residual).reshape(-1)


def _draw_kronecker_noise(
    rng: np.random.Generator,
    l_arm: np.ndarray,
    l_time: np.ndarray,
    shape: tuple[int, int, int, int],
) -> np.ndarray:
    """Draw exact Gaussian noise ~ N(0, Sigma_arm (x) K_time) of shape (A, D, O, T)."""
    z = rng.standard_normal(shape)
    return np.einsum("ai,tk,idok->adot", l_arm, l_time, z)


def _perturbed_interior_start(
    truth: np.ndarray,
    lb: np.ndarray,
    ub: np.ndarray,
    step_sign: np.ndarray,
    rel_shift: float = 0.05,
) -> np.ndarray:
    span = ub - lb
    shifted = truth + step_sign * np.maximum(np.abs(truth) * rel_shift, 0.03 * span)
    return np.clip(shifted, lb + 1e-4 * np.maximum(span, 1e-4), ub - 1e-4 * np.maximum(span, 1e-4))


def _precompute_hyp_jacobian(
    *,
    predict_fn: Any,
    target_hyp: str,
    x_ref: np.ndarray,
    lb: np.ndarray,
    ub: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Compute reference model tensor and forward/central finite-difference Jacobian at x_ref."""
    n_p = int(x_ref.size)
    y_ref = predict_fn(target_hyp, x_ref)
    eps_vec = np.maximum(np.abs(x_ref) * 1e-4, 1e-5)
    j_cols: list[np.ndarray] = []
    for idx in range(n_p):
        step = np.zeros(n_p, dtype=float)
        h = float(eps_vec[idx])
        if x_ref[idx] + h <= ub[idx]:
            step[idx] = h
            y_p = predict_fn(target_hyp, x_ref + step)
            col = (y_p - y_ref) / h
        else:
            step[idx] = -h
            y_m = predict_fn(target_hyp, x_ref + step)
            col = (y_ref - y_m) / h
        j_cols.append(col)
    return y_ref, np.stack(j_cols, axis=-1)


def _warm_box_gn_start(
    *,
    x_ref: np.ndarray,
    r_w0: np.ndarray,
    j_w0: np.ndarray,
    lb: np.ndarray,
    ub: np.ndarray,
    eval_weighted_res: Any,
) -> np.ndarray:
    """Take one deterministic box-projected Gauss-Newton step from x_ref when it reduces weighted RSS."""
    rss0 = float(np.sum(r_w0 ** 2))
    jtj = j_w0.T @ j_w0 + 1e-8 * np.eye(x_ref.size, dtype=float)
    try:
        dx = np.linalg.solve(jtj, -(j_w0.T @ r_w0))
    except np.linalg.LinAlgError:
        return x_ref
    span = np.maximum(ub - lb, 1e-4)
    lo = lb + 1e-5 * span
    hi = ub - 1e-5 * span
    for alpha in (1.0, 0.5):
        cand = np.clip(x_ref + alpha * dx, lo, hi)
        if np.allclose(cand, x_ref):
            continue
        r_cand = eval_weighted_res(cand)
        if float(np.sum(r_cand ** 2)) < rss0:
            return cand
    return x_ref


def _post_fit_wald_se(jac: np.ndarray, se_fallback: np.ndarray) -> np.ndarray:
    """Compute local Wald SE from TRF weighted Jacobian with CRLB-scale fallback."""
    try:
        cov_post = np.linalg.pinv(jac.T @ jac, rcond=1e-12)
        se_post = np.sqrt(np.clip(np.diag(cov_post), 1e-18, 1e12))
        if not np.all(np.isfinite(se_post)) or float(np.max(se_post)) > 10.0 * float(np.max(se_fallback)):
            return se_fallback
        return se_post
    except Exception:
        return se_fallback


def _fit_nonlinear_gls_estimator_check(
    *,
    rng: np.random.Generator,
    target_hyp: str,
    truth_vec: np.ndarray,
    lb: np.ndarray,
    ub: np.ndarray,
    predict_fn: Any,
    y_true: np.ndarray,
    l_arm: np.ndarray,
    inv_l_arm: np.ndarray,
    l_time: np.ndarray,
    inv_l_time: np.ndarray,
    arm_sds: np.ndarray,
    n_replicates: int,
    max_nfev: int,
) -> dict[str, Any]:
    """Compare nonlinear whitened Cholesky GLS vs misspecified diagonal-WLS estimator RMSE and 95% CI coverage."""
    n_p = int(truth_vec.size)
    n_obs = int(y_true.size)
    eff_nfev = max(int(max_nfev), 2 * (n_p + 1) + 4)
    signs = np.asarray([(-1.0) ** i for i in range(n_p)], dtype=float)
    x_init = _perturbed_interior_start(truth_vec, lb, ub, signs, rel_shift=0.05)

    # Local Jacobian at truth for exact asymptotic GLS CRLB and naive diagonal-WLS SE reference
    _, j_raw4 = _precompute_hyp_jacobian(
        predict_fn=predict_fn,
        target_hyp=target_hyp,
        x_ref=truth_vec,
        lb=lb,
        ub=ub,
    )
    j_w_gls = np.einsum("ia,kt,adotp->idokp", inv_l_arm, inv_l_time, j_raw4).reshape(n_obs, n_p)
    cov_crlb_gls = np.linalg.pinv(j_w_gls.T @ j_w_gls, rcond=1e-12)
    se_crlb_gls = np.sqrt(np.clip(np.diag(cov_crlb_gls), 1e-18, 1e12))

    j_w_diag = (j_raw4 / arm_sds[:, None, None, None, None]).reshape(n_obs, n_p)
    cov_diag_naive = np.linalg.pinv(j_w_diag.T @ j_w_diag, rcond=1e-12)
    se_diag_naive = np.sqrt(np.clip(np.diag(cov_diag_naive), 1e-18, 1e12))

    # Precompute deterministic starting tensor & Jacobian at perturbed interior x_init
    y_init, j_init_raw4 = _precompute_hyp_jacobian(
        predict_fn=predict_fn,
        target_hyp=target_hyp,
        x_ref=x_init,
        lb=lb,
        ub=ub,
    )
    j_init_gls = np.einsum("ia,kt,adotp->idokp", inv_l_arm, inv_l_time, j_init_raw4).reshape(n_obs, n_p)
    j_init_diag = (j_init_raw4 / arm_sds[:, None, None, None, None]).reshape(n_obs, n_p)

    errs_gls: list[np.ndarray] = []
    errs_diag: list[np.ndarray] = []
    cov_hits_gls: list[np.ndarray] = []
    cov_hits_diag_naive: list[np.ndarray] = []

    for _ in range(n_replicates):
        noise = _draw_kronecker_noise(rng, l_arm, l_time, y_true.shape)
        y_obs = y_true + noise

        res_gls_fn = lambda v, yo=y_obs: _whiten_kronecker(predict_fn(target_hyp, v) - yo, inv_l_arm, inv_l_time)
        x0_gls = _warm_box_gn_start(
            x_ref=x_init,
            r_w0=_whiten_kronecker(y_init - y_obs, inv_l_arm, inv_l_time),
            j_w0=j_init_gls,
            lb=lb,
            ub=ub,
            eval_weighted_res=res_gls_fn,
        )
        fit_gls = least_squares(
            res_gls_fn,
            x0_gls,
            bounds=(lb, ub),
            method="trf",
            x_scale="jac",
            diff_step=1e-4,
            ftol=3e-3,
            xtol=3e-3,
            gtol=3e-3,
            max_nfev=eff_nfev,
        )
        se_post = _post_fit_wald_se(fit_gls.jac, se_crlb_gls)
        err_g = fit_gls.x - truth_vec
        errs_gls.append(err_g)
        cov_hits_gls.append(np.abs(err_g) <= 1.959964 * se_post)

        res_diag_fn = lambda v, yo=y_obs: ((predict_fn(target_hyp, v) - yo) / arm_sds[:, None, None, None]).reshape(-1)
        x0_diag = _warm_box_gn_start(
            x_ref=x_init,
            r_w0=((y_init - y_obs) / arm_sds[:, None, None, None]).reshape(-1),
            j_w0=j_init_diag,
            lb=lb,
            ub=ub,
            eval_weighted_res=res_diag_fn,
        )
        fit_diag = least_squares(
            res_diag_fn,
            x0_diag,
            bounds=(lb, ub),
            method="trf",
            x_scale="jac",
            diff_step=1e-4,
            ftol=3e-3,
            xtol=3e-3,
            gtol=3e-3,
            max_nfev=eff_nfev,
        )
        se_d_post = _post_fit_wald_se(fit_diag.jac, se_diag_naive)
        err_d = fit_diag.x - truth_vec
        errs_diag.append(err_d)
        cov_hits_diag_naive.append(np.abs(err_d) <= 1.959964 * se_d_post)

    eg = np.vstack(errs_gls)
    ed = np.vstack(errs_diag)
    rmse_gls = np.sqrt(np.mean(eg ** 2, axis=0))
    rmse_diag = np.sqrt(np.mean(ed ** 2, axis=0))
    cg = np.mean(np.vstack(cov_hits_gls), axis=0)
    cd = np.mean(np.vstack(cov_hits_diag_naive), axis=0)

    ratio_to_crlb = rmse_gls / np.maximum(se_crlb_gls, 1e-12)
    red_pct = (1.0 - rmse_gls / np.maximum(rmse_diag, 1e-12)) * 100.0
    return {
        "evaluated_hypothesis": target_hyp,
        "mc_replicates": n_replicates,
        "max_crlb_se": round(float(np.max(se_crlb_gls)), 5),
        "max_gls_realized_rmse": round(float(np.max(rmse_gls)), 5),
        "max_diag_wls_realized_rmse": round(float(np.max(rmse_diag)), 5),
        "mean_gls_rmse_to_crlb_ratio": round(float(np.mean(ratio_to_crlb)), 4),
        "mean_gls_rmse_reduction_vs_diag_wls_pct": round(float(np.mean(red_pct)), 2),
        "gls_empirical_95_ci_coverage_mean": round(float(np.mean(cg)), 4),
        "gls_empirical_95_ci_coverage_min": round(float(np.min(cg)), 4),
        "diag_wls_naive_95_ci_coverage_mean": round(float(np.mean(cd)), 4),
        "diag_wls_naive_95_ci_coverage_min": round(float(np.min(cd)), 4),
    }


def _evaluate_mc_model_selection(
    *,
    rng: np.random.Generator,
    truth_vecs: dict[str, np.ndarray],
    bounds_map: dict[str, tuple[np.ndarray, np.ndarray, int]],
    noiseless: dict[str, np.ndarray],
    fitted_cands: dict[tuple[str, str], np.ndarray],
    predict_fn: Any,
    l_arm: np.ndarray,
    inv_l_arm: np.ndarray,
    l_time: np.ndarray,
    inv_l_time: np.ndarray,
    arm_sds: np.ndarray,
    n_replicates: int,
    max_nfev: int,
) -> dict[str, Any]:
    """Run finite-sample nonlinear H1/H2/H3 Delta-BIC model selection across Kronecker-correlated draws."""
    first_y = next(iter(noiseless.values()))
    n_obs = int(first_y.size)
    log_n = math.log(max(n_obs, 1))
    confusion: dict[str, dict[str, int]] = {
        t_h: {c_h: 0 for c_h in HYPOTHESIS_IDS}
        for t_h in HYPOTHESIS_IDS
    }
    diag_naive_confusion: dict[str, dict[str, int]] = {
        t_h: {c_h: 0 for c_h in HYPOTHESIS_IDS}
        for t_h in HYPOTHESIS_IDS
    }

    min_margin_gls_all: list[float] = []
    min_margin_diag_all: list[float] = []
    correct_gls = 0
    strong_correct_gls = 0
    diag_false_strong_errors = 0
    total_trials = 0

    for t_h in HYPOTHESIS_IDS:
        y_true = noiseless[t_h]
        lb_t, ub_t, _k_t = bounds_map[t_h]
        signs_t = np.asarray([(-1.0) ** i for i in range(truth_vecs[t_h].size)], dtype=float)
        start_true = _perturbed_interior_start(truth_vecs[t_h], lb_t, ub_t, signs_t, rel_shift=0.04)

        cand_refs: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray, int]] = {}
        for c_h in HYPOTHESIS_IDS:
            lb_c, ub_c, _k_c = bounds_map[c_h]
            if c_h == t_h:
                x0_ref = start_true
            else:
                raw_fc = fitted_cands[(t_h, c_h)]
                span_c = ub_c - lb_c
                x0_ref = np.clip(raw_fc, lb_c + 1e-4 * np.maximum(span_c, 1e-4), ub_c - 1e-4 * np.maximum(span_c, 1e-4))
            y0_c, j0_raw4 = _precompute_hyp_jacobian(
                predict_fn=predict_fn,
                target_hyp=c_h,
                x_ref=x0_ref,
                lb=lb_c,
                ub=ub_c,
            )
            n_pc = int(x0_ref.size)
            j0_wc = np.einsum("ia,kt,adotp->idokp", inv_l_arm, inv_l_time, j0_raw4).reshape(n_obs, n_pc)
            cand_refs[c_h] = (x0_ref, y0_c, j0_wc, max(int(max_nfev), 2 * (n_pc + 1) + 4))

        for _ in range(n_replicates):
            noise = _draw_kronecker_noise(rng, l_arm, l_time, y_true.shape)
            y_obs = y_true + noise

            bic_gls: dict[str, float] = {}
            bic_diag_eval: dict[str, float] = {}
            for c_h in HYPOTHESIS_IDS:
                lb_c, ub_c, k_c = bounds_map[c_h]
                x0_ref, y0_c, j0_wc, eff_nfev_c = cand_refs[c_h]
                res_fn = lambda v, ch=c_h, yo=y_obs: _whiten_kronecker(predict_fn(ch, v) - yo, inv_l_arm, inv_l_time)
                x0_warm = _warm_box_gn_start(
                    x_ref=x0_ref,
                    r_w0=_whiten_kronecker(y0_c - y_obs, inv_l_arm, inv_l_time),
                    j_w0=j0_wc,
                    lb=lb_c,
                    ub=ub_c,
                    eval_weighted_res=res_fn,
                )
                fit = least_squares(
                    res_fn,
                    x0_warm,
                    bounds=(lb_c, ub_c),
                    method="trf",
                    x_scale="jac",
                    diff_step=1e-4,
                    ftol=3e-3,
                    xtol=3e-3,
                    gtol=3e-3,
                    max_nfev=eff_nfev_c,
                )
                rss_gls = float(np.sum(fit.fun ** 2))
                bic_gls[c_h] = rss_gls + float(k_c) * log_n

                pred_c = predict_fn(c_h, fit.x)
                diag_res = ((y_obs - pred_c) / arm_sds[:, None, None, None]).reshape(-1)
                bic_diag_eval[c_h] = float(np.sum(diag_res ** 2)) + float(k_c) * log_n

            winner_gls = min(bic_gls, key=bic_gls.get)  # type: ignore[arg-type]
            winner_diag = min(bic_diag_eval, key=bic_diag_eval.get)  # type: ignore[arg-type]
            confusion[t_h][winner_gls] += 1
            diag_naive_confusion[t_h][winner_diag] += 1

            margin_gls = min(bic_gls[c_h] - bic_gls[t_h] for c_h in HYPOTHESIS_IDS if c_h != t_h)
            min_margin_gls_all.append(margin_gls)

            best_other_diag = min(bic_diag_eval[c_h] for c_h in HYPOTHESIS_IDS if c_h != winner_diag)
            margin_diag_winner = best_other_diag - bic_diag_eval[winner_diag]
            min_margin_diag_all.append(margin_diag_winner)

            total_trials += 1
            if winner_gls == t_h:
                correct_gls += 1
                if margin_gls >= 6.0:
                    strong_correct_gls += 1
            if winner_diag != t_h and margin_diag_winner >= 6.0:
                diag_false_strong_errors += 1

    margins_arr = np.asarray(min_margin_gls_all, dtype=float)
    return {
        "trials_per_true_hypothesis": n_replicates,
        "total_trials": total_trials,
        "confusion_matrix_gls": confusion,
        "confusion_matrix_diag_naive_on_gls_fits": diag_naive_confusion,
        "empirical_classification_accuracy": round(correct_gls / max(total_trials, 1), 4),
        "empirical_error_rate": round(1.0 - (correct_gls / max(total_trials, 1)), 4),
        "empirical_strong_delta_bic_ge_6_rate": round(strong_correct_gls / max(total_trials, 1), 4),
        "diag_naive_false_strong_evidence_error_rate": round(diag_false_strong_errors / max(total_trials, 1), 4),
        "realized_min_delta_bic_p10": round(float(np.quantile(margins_arr, 0.10)), 3),
        "realized_min_delta_bic_median": round(float(np.median(margins_arr)), 3),
        "realized_min_delta_bic_mean": round(float(np.mean(margins_arr)), 3),
        "diag_naive_winner_margin_median": round(float(np.median(np.asarray(min_margin_diag_all, dtype=float))), 3),
    }


def _evaluate_covariance_misspecification_check(
    *,
    rng: np.random.Generator,
    target_hyp: str,
    truth_vec: np.ndarray,
    lb: np.ndarray,
    ub: np.ndarray,
    predict_fn: Any,
    y_true: np.ndarray,
    var_ratios_arr: np.ndarray,
    rep_weights_arr: np.ndarray,
    noise_sd: float,
    nominal_rho_ctrl: float,
    nominal_rho_rep: float,
    sample_times: tuple[float, ...],
    n_replicates: int,
    max_nfev: int,
) -> list[dict[str, Any]]:
    """Test how GLS parameter recovery degrades if nature's true covariance deviates from nominal planning."""
    _, _, nom_inv_arm, _, nom_inv_time = _build_kronecker_whitener(
        var_ratios_arr=var_ratios_arr,
        rep_weights_arr=rep_weights_arr,
        noise_sd=noise_sd,
        rho_ctrl=nominal_rho_ctrl,
        rho_rep=nominal_rho_rep,
        sample_times=sample_times,
    )
    n_p = int(truth_vec.size)
    n_obs = int(y_true.size)
    eff_nfev = max(int(max_nfev), 2 * (n_p + 1) + 4)
    signs = np.asarray([(-1.0) ** i for i in range(n_p)], dtype=float)
    x_init = _perturbed_interior_start(truth_vec, lb, ub, signs, rel_shift=0.05)
    y_init, j_init_raw4 = _precompute_hyp_jacobian(
        predict_fn=predict_fn,
        target_hyp=target_hyp,
        x_ref=x_init,
        lb=lb,
        ub=ub,
    )
    j_init_nom = np.einsum("ia,kt,adotp->idokp", nom_inv_arm, nom_inv_time, j_init_raw4).reshape(n_obs, n_p)
    se_fallback = np.full(n_p, 0.2, dtype=float)

    scenarios = [
        {"scenario_id": "nominal_matched", "true_rho_ctrl": nominal_rho_ctrl, "true_rho_rep": nominal_rho_rep, "dele1_var_mult": 1.0},
        {"scenario_id": "uncorrelated_nature", "true_rho_ctrl": 0.0, "true_rho_rep": 0.0, "dele1_var_mult": 1.0},
        {"scenario_id": "underestimated_corr_and_dele1_var", "true_rho_ctrl": min(0.75, nominal_rho_ctrl + 0.20), "true_rho_rep": min(0.65, nominal_rho_rep + 0.20), "dele1_var_mult": 1.75},
    ]
    results: list[dict[str, Any]] = []
    for sc in scenarios:
        mod_vr = var_ratios_arr.copy()
        mod_vr[2] = min(mod_vr[2] * float(sc["dele1_var_mult"]), 40.0)
        _, true_l_arm, _, true_l_time, _ = _build_kronecker_whitener(
            var_ratios_arr=mod_vr,
            rep_weights_arr=rep_weights_arr,
            noise_sd=noise_sd,
            rho_ctrl=float(sc["true_rho_ctrl"]),
            rho_rep=float(sc["true_rho_rep"]),
            sample_times=sample_times,
        )
        errs: list[np.ndarray] = []
        hits: list[np.ndarray] = []
        for _ in range(n_replicates):
            y_obs = y_true + _draw_kronecker_noise(rng, true_l_arm, true_l_time, y_true.shape)
            res_nom_fn = lambda v, yo=y_obs: _whiten_kronecker(predict_fn(target_hyp, v) - yo, nom_inv_arm, nom_inv_time)
            x0_nom = _warm_box_gn_start(
                x_ref=x_init,
                r_w0=_whiten_kronecker(y_init - y_obs, nom_inv_arm, nom_inv_time),
                j_w0=j_init_nom,
                lb=lb,
                ub=ub,
                eval_weighted_res=res_nom_fn,
            )
            fit = least_squares(
                res_nom_fn,
                x0_nom,
                bounds=(lb, ub),
                method="trf",
                x_scale="jac",
                diff_step=1e-4,
                ftol=3e-3,
                xtol=3e-3,
                gtol=3e-3,
                max_nfev=eff_nfev,
            )
            se_n = _post_fit_wald_se(fit.jac, se_fallback)
            err = fit.x - truth_vec
            errs.append(err)
            hits.append(np.abs(err) <= 1.959964 * se_n)
        rmse = np.sqrt(np.mean(np.vstack(errs) ** 2, axis=0))
        cov_m = np.mean(np.vstack(hits), axis=0)
        results.append({
            "scenario_id": sc["scenario_id"],
            "true_rho_ctrl": round(float(sc["true_rho_ctrl"]), 3),
            "true_rho_rep": round(float(sc["true_rho_rep"]), 3),
            "dele1_variance_multiplier": float(sc["dele1_var_mult"]),
            "max_realized_rmse": round(float(np.max(rmse)), 5),
            "nominal_ci_95_coverage_mean": round(float(np.mean(cov_m)), 4),
        })
    return results


def evaluate_covariance_mc_design_verification(
    *,
    initial: CoupledInitialState,
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    stress_levels: list[float] | tuple[float, ...] | None = None,
    assays: list[str] | tuple[str, ...] | None = None,
    pulse_duration: float = 2.0,
    washout_duration: float = 12.0,
    sample_times: list[float] | tuple[float, ...] = (1.0, 5.0, 14.0),
    dt: float = 0.05,
    max_output_points: int = 301,
    analyzed_parameters: list[str] | tuple[str, ...] | None = None,
    kinetic_nuisance_parameters: list[str] | tuple[str, ...] | None = None,
    noise_sd: float = 0.015,
    relative_se_threshold: float = 0.50,
    rho_ctrl: float = DEFAULT_RHO_CTRL,
    rho_rep: float = DEFAULT_RHO_REP,
    arm_variance_ratios: dict[str, float] | None = None,
    reference_replicates_per_arm: float = 3.0,
    strategies: list[dict[str, Any]] | tuple[dict[str, Any], ...] | None = None,
    n_mc_replicates: int = 8,
    mc_seed: int = 1501,
    max_nfev: int = 20,
    h3_basal_shift_truth: float = 0.24,
) -> dict[str, Any]:
    """Verify RI14 asymptotic CRLB/KL predictions via finite-sample Kronecker correlated Monte Carlo simulation and fitting."""
    if not (2 <= n_mc_replicates <= 40):
        raise ValueError("n_mc_replicates must lie within [2, 40]")
    if not (1.0 <= reference_replicates_per_arm <= 12.0):
        raise ValueError("reference_replicates_per_arm must lie within [1.0, 12.0]")
    if not (0.14 <= h3_basal_shift_truth <= 0.45):
        raise ValueError("h3_basal_shift_truth must lie within [0.14, 0.45]")

    times_default = _validate_temporal_and_corr_args(
        sample_times=sample_times,
        pulse_duration=pulse_duration,
        washout_duration=washout_duration,
        rho_ctrl=rho_ctrl,
        rho_rep=rho_rep,
        noise_sd=noise_sd,
        rel_se_threshold=relative_se_threshold,
        max_nfev=max_nfev,
    )
    doses = validate_stress_levels(None if stress_levels is None else list(stress_levels), default=DEFAULT_COMPACT_WASHOUT_DOSES)
    assay_ids = _validate_assay_ids(DEFAULT_MINIMAL_WASHOUT_ASSAYS if assays is None else assays)
    obs = tuple(dict.fromkeys(OBSERVATION_LAYERS["transcript_proxies_only"] + sum((CANDIDATE_LAB_ASSAYS[a]["observables"] for a in assay_ids), ())))
    kin_names = validate_parameter_names(list(analyzed_parameters or DEFAULT_ANALYZED_PARAMETERS))
    hyp_kin = validate_parameter_names(list(kinetic_nuisance_parameters or WASHOUT_DEFAULT_HYPOTHESIS_NUISANCES))

    arm_specs = _build_joint_nuisance_arm_specs(
        initial=initial,
        oma1_efficacy_scale=0.25,
        dele1_basal_shift=0.25,
    )
    arm_ids = tuple(item[0] for item in arm_specs)
    var_ratios_arr = _resolve_arm_var_ratios(arm_ids, arm_variance_ratios)

    strat_list = list(strategies or DEFAULT_MC_STRATEGIES)
    if not strat_list or len(strat_list) > 8:
        raise ValueError("strategies must contain between 1 and 8 entries")

    rng = np.random.default_rng(int(mc_seed))
    arm_cache: dict[tuple[Any, ...], np.ndarray] = {}
    strategy_reports: dict[str, dict[str, Any]] = {}

    for st in strat_list:
        sid = str(st["strategy_id"])
        alloc_map = dict(st["allocation"])
        missing_arms = [a for a in arm_ids if a not in alloc_map]
        if missing_arms:
            raise ValueError(f"Strategy '{sid}' missing required arm allocations: {missing_arms}")
        counts_int = tuple(int(alloc_map[a]) for a in arm_ids)
        if any(c < 1 or c > 24 for c in counts_int):
            raise ValueError(f"Strategy '{sid}' arm replicate counts must lie within [1, 24]")
        rep_weights = np.asarray([c / float(reference_replicates_per_arm) for c in counts_int], dtype=float)

        st_pulse = float(st.get("pulse_duration", pulse_duration))
        st_times = _validate_temporal_and_corr_args(
            sample_times=st.get("sample_times", times_default),
            pulse_duration=st_pulse,
            washout_duration=washout_duration,
            rho_ctrl=rho_ctrl,
            rho_rep=rho_rep,
            noise_sd=noise_sd,
            rel_se_threshold=relative_se_threshold,
            max_nfev=max_nfev,
        )

        _, jac4 = _compute_arm_tensor_jacobian(
            initial=initial,
            parameters=parameters,
            inputs=inputs,
            doses=doses,
            observables=obs,
            pulse_duration=st_pulse,
            washout_duration=washout_duration,
            sample_times=st_times,
            dt=dt,
            max_output_points=max_output_points,
            kinetic_names=kin_names,
            nominal_oma1_efficacy=0.25,
            nominal_dele1_basal_shift=0.25,
            arm_cache=arm_cache,
        )
        fisher_asymp = _summarize_covariance_fisher(
            jac4=jac4,
            kinetic_names=kin_names,
            var_ratios_arr=var_ratios_arr,
            rep_weights_arr=rep_weights,
            noise_sd=noise_sd,
            rho_ctrl=rho_ctrl,
            rho_rep=rho_rep,
            sample_times=st_times,
            rel_se_threshold=relative_se_threshold,
        )

        kl_asymp = _evaluate_correlated_hypothesis_kl(
            initial=initial,
            parameters=parameters,
            inputs=inputs,
            hyp_kin=hyp_kin,
            doses=doses,
            observables=obs,
            pulse_duration=st_pulse,
            washout_duration=washout_duration,
            sample_times=st_times,
            var_ratios_arr=var_ratios_arr,
            rep_weights_arr=rep_weights,
            noise_sd=noise_sd,
            rho_ctrl=rho_ctrl,
            rho_rep=rho_rep,
            max_nfev=max_nfev,
            dt=dt,
            max_output_points=max_output_points,
            h3_basal_shift_truth=h3_basal_shift_truth,
            pair_subset=ALL_HYPOTHESIS_PAIRS,
            arm_cache=arm_cache,
        )
        internals = kl_asymp.pop("_internals")
        truth_vecs, _ = _hypothesis_truth_and_bounds(parameters, hyp_kin, h3_basal_shift_truth=h3_basal_shift_truth)
        bounds_map = internals["bounds_map"]
        noiseless = internals["noiseless"]
        fitted_cands = internals["fitted_cands"]
        predict_fn = internals["predict_fn"]

        arm_sds, l_arm, inv_l_arm, l_time, inv_l_time = _build_kronecker_whitener(
            var_ratios_arr=var_ratios_arr,
            rep_weights_arr=rep_weights,
            noise_sd=noise_sd,
            rho_ctrl=rho_ctrl,
            rho_rep=rho_rep,
            sample_times=st_times,
        )

        target_h = "H2_oma1_independent_bypass"
        lb_h2, ub_h2, _ = bounds_map[target_h]
        est_check = _fit_nonlinear_gls_estimator_check(
            rng=rng,
            target_hyp=target_h,
            truth_vec=truth_vecs[target_h],
            lb=lb_h2,
            ub=ub_h2,
            predict_fn=predict_fn,
            y_true=noiseless[target_h],
            l_arm=l_arm,
            inv_l_arm=inv_l_arm,
            l_time=l_time,
            inv_l_time=inv_l_time,
            arm_sds=arm_sds,
            n_replicates=n_mc_replicates,
            max_nfev=max_nfev,
        )

        mc_selection = _evaluate_mc_model_selection(
            rng=rng,
            truth_vecs=truth_vecs,
            bounds_map=bounds_map,
            noiseless=noiseless,
            fitted_cands=fitted_cands,
            predict_fn=predict_fn,
            l_arm=l_arm,
            inv_l_arm=inv_l_arm,
            l_time=l_time,
            inv_l_time=inv_l_time,
            arm_sds=arm_sds,
            n_replicates=n_mc_replicates,
            max_nfev=max_nfev,
        )

        asymp_min_kl = float(kl_asymp["min_pairwise_kl_ncp"])
        asymp_min_bic = float(kl_asymp["min_expected_delta_bic"])
        realized_med_bic = float(mc_selection["realized_min_delta_bic_median"])
        calib_ratio = round(realized_med_bic / max(asymp_min_bic, 1e-6), 4) if asymp_min_bic > 0 else None

        strategy_reports[sid] = {
            "strategy_id": sid,
            "total_replicates": int(sum(counts_int)),
            "allocation": {aid: c for aid, c in zip(arm_ids, counts_int)},
            "pulse_duration": st_pulse,
            "sample_times": list(st_times),
            "asymptotic_fisher_crlb": {
                "full_11_of_11_cov_gls": fisher_asymp["full_11_of_11_cov_gls"],
                "max_relative_se_cov_gls": fisher_asymp["max_relative_se_cov_gls"],
                "max_relative_se_diag_gls_sandwich": fisher_asymp["max_relative_se_diag_gls_sandwich"],
                "max_cov_gls_se_reduction_vs_ols_sandwich_pct": fisher_asymp["max_cov_gls_se_reduction_vs_ols_sandwich_pct"],
            },
            "asymptotic_hypothesis_kl": kl_asymp,
            "finite_sample_estimator_verification": est_check,
            "finite_sample_model_selection": mc_selection,
            "asymptotic_vs_finite_sample_alignment": {
                "asymptotic_min_pairwise_kl": asymp_min_kl,
                "asymptotic_min_expected_delta_bic": asymp_min_bic,
                "realized_median_min_delta_bic": realized_med_bic,
                "realized_to_asymptotic_delta_bic_ratio": calib_ratio,
                "asymptotic_max_pairwise_error_bound": kl_asymp["max_pairwise_error_bound"],
                "realized_overall_error_rate": mc_selection["empirical_error_rate"],
            },
        }

    # Evaluate covariance-misspecification sensitivity on recommended cov_minimax_n12 (or second/last strategy)
    focus_sid = "cov_minimax_n12" if "cov_minimax_n12" in strategy_reports else list(strategy_reports)[-1]
    focus_st = next(st for st in strat_list if str(st["strategy_id"]) == focus_sid)
    focus_counts = tuple(int(focus_st["allocation"][a]) for a in arm_ids)
    focus_weights = np.asarray([c / float(reference_replicates_per_arm) for c in focus_counts], dtype=float)
    focus_pulse = float(focus_st.get("pulse_duration", pulse_duration))
    focus_times = _validate_temporal_and_corr_args(
        sample_times=focus_st.get("sample_times", times_default),
        pulse_duration=focus_pulse,
        washout_duration=washout_duration,
        rho_ctrl=rho_ctrl,
        rho_rep=rho_rep,
        noise_sd=noise_sd,
        rel_se_threshold=relative_se_threshold,
        max_nfev=max_nfev,
    )
    truth_vecs, bounds_map = _hypothesis_truth_and_bounds(parameters, hyp_kin, h3_basal_shift_truth=h3_basal_shift_truth)
    lb_h2, ub_h2, _ = bounds_map["H2_oma1_independent_bypass"]
    n_hk = len(hyp_kin)

    def _predict_h2(hyp_id: str, vec: np.ndarray) -> np.ndarray:
        p_obj = replace(parameters, **{name: float(val) for name, val in zip(hyp_kin, vec[:n_hk])})
        arms_h = _build_hypothesis_arms(hypothesis_id=hyp_id, initial=initial, hyp_params=vec[n_hk:])
        return _simulate_arm_tensor(
            arm_specs=arms_h,
            parameters=p_obj,
            inputs=inputs,
            doses=doses,
            observables=obs,
            pulse_duration=focus_pulse,
            washout_duration=washout_duration,
            sample_times=focus_times,
            dt=dt,
            max_output_points=max_output_points,
            arm_cache=arm_cache,
        )

    y_h2_true = _predict_h2("H2_oma1_independent_bypass", truth_vecs["H2_oma1_independent_bypass"])
    misspec_checks = _evaluate_covariance_misspecification_check(
        rng=rng,
        target_hyp="H2_oma1_independent_bypass",
        truth_vec=truth_vecs["H2_oma1_independent_bypass"],
        lb=lb_h2,
        ub=ub_h2,
        predict_fn=_predict_h2,
        y_true=y_h2_true,
        var_ratios_arr=var_ratios_arr,
        rep_weights_arr=focus_weights,
        noise_sd=noise_sd,
        nominal_rho_ctrl=rho_ctrl,
        nominal_rho_rep=rho_rep,
        sample_times=focus_times,
        n_replicates=max(2, n_mc_replicates // 2),
        max_nfev=max_nfev,
    )

    best_by_accuracy = max(
        strategy_reports.values(),
        key=lambda item: (
            item["finite_sample_model_selection"]["empirical_classification_accuracy"],
            item["finite_sample_model_selection"]["empirical_strong_delta_bic_ge_6_rate"],
            item["finite_sample_model_selection"]["realized_min_delta_bic_median"],
        ),
    )

    return {
        "schema": COUPLED_MC_DESIGN_VERIFICATION_SCHEMA,
        "integration_release": "4.104.0-RI15",
        "analysis_kind": "finite_sample_kronecker_mc_design_verification",
        "controls": {
            "assays": list(assay_ids),
            "observables": list(obs),
            "stress_levels": [float(d) for d in doses],
            "noise_sd": float(noise_sd),
            "rho_ctrl": float(rho_ctrl),
            "rho_rep": float(rho_rep),
            "arm_variance_ratios": {aid: round(float(vr), 6) for aid, vr in zip(arm_ids, var_ratios_arr)},
            "reference_replicates_per_arm": float(reference_replicates_per_arm),
            "n_mc_replicates_per_hypothesis": int(n_mc_replicates),
            "mc_seed": int(mc_seed),
            "max_nfev": int(max_nfev),
            "dt": float(dt),
        },
        "strategies": strategy_reports,
        "covariance_misspecification_sensitivity": {
            "evaluated_strategy_id": focus_sid,
            "scenarios": misspec_checks,
        },
        "summary": {
            "highest_accuracy_strategy_id": best_by_accuracy["strategy_id"],
            "highest_accuracy_empirical_rate": best_by_accuracy["finite_sample_model_selection"]["empirical_classification_accuracy"],
            "highest_accuracy_strong_bic_rate": best_by_accuracy["finite_sample_model_selection"]["empirical_strong_delta_bic_ge_6_rate"],
            "strategy_comparison_overview": [
                {
                    "strategy_id": sid,
                    "total_replicates": rep["total_replicates"],
                    "asymptotic_min_delta_bic": rep["asymptotic_hypothesis_kl"]["min_expected_delta_bic"],
                    "realized_median_delta_bic": rep["finite_sample_model_selection"]["realized_min_delta_bic_median"],
                    "empirical_accuracy": rep["finite_sample_model_selection"]["empirical_classification_accuracy"],
                    "empirical_strong_bic_rate": rep["finite_sample_model_selection"]["empirical_strong_delta_bic_ge_6_rate"],
                    "gls_95_ci_coverage_mean": rep["finite_sample_estimator_verification"]["gls_empirical_95_ci_coverage_mean"],
                    "diag_wls_naive_95_ci_coverage_mean": rep["finite_sample_estimator_verification"]["diag_wls_naive_95_ci_coverage_mean"],
                }
                for sid, rep in strategy_reports.items()
            ],
        },
        "calibration_gate": {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": "Synthetic Monte Carlo verification of Kronecker-correlated washout designs evaluates simulated estimator and BIC performance only; no biological data calibration performed.",
        },
        "scientific_scope": {
            "statistics_computed_by_medusa": False,
            "parameter_calibration_performed": False,
            "mechanistic_validation_claimed": False,
            "clinical_use_authorized": False,
            "simulated_outputs_are_not_measurements": True,
        },
    }
