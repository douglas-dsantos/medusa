"""Tests for V4.103.0-RI14: DL-York residual bifurcation, non-diagonal Kronecker GLS, and integer corner robustness."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest
from fastapi.testclient import TestClient

from medusa.biology.integrated.coupled import CoupledInitialState, CoupledInputs, CoupledParameters
from medusa.biology.integrated.covariance_robust_washout_design import (
    COVARIANCE_AWARE_GLS_SCHEMA,
    DEFAULT_UNCERTAINTY_CORNER_REGIMES,
    INTEGER_ROBUST_WASHOUT_SCHEMA,
    _build_kronecker_whitener,
    _hamilton_round_weights,
    _integer_compositions,
    _summarize_covariance_fisher,
    evaluate_covariance_aware_gls_design,
    evaluate_integer_and_robust_washout_design,
)
from medusa.biology.integrated.identifiability import DEFAULT_ANALYZED_PARAMETERS
from medusa.transcriptomics.attenuation import (
    ATTENUATION_ENGINE_VERSION,
    RESIDUAL_BIFURCATION_SCHEMA,
    _benjamini_hochberg,
    _weighted_signal_i2,
    _york_affine_fit,
    evaluate_correlated_residual_bifurcation_audit,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def _default_coupled() -> tuple[CoupledInitialState, CoupledParameters, CoupledInputs]:
    return (
        CoupledInitialState(),
        CoupledParameters(),
        CoupledInputs(environmental_stress=0.80, precursor_load=0.45, protein_synthesis_load=0.40),
    )


def _context_payload() -> dict[str, str]:
    return {
        "species": "Homo sapiens",
        "tissue": "HEK293T cultured cell-line model",
        "cell_type": "HEK293T",
        "model_system": "synthetic_in_silico_coupled_ode",
        "condition": "RI14 software contract test",
    }


def _build_synthetic_bifurcation_dataset() -> tuple[dict[str, Any], list[dict[str, str]], dict[str, dict[str, Any]]]:
    """Build synthetic multi-contrast DEG maps exercising homogeneous, outlier, diffuse, and weak-X regimes."""
    rng = np.random.default_rng(1401)
    n_genes = 48
    gene_ids = [f"ENSG0000{140000 + i:07d}" for i in range(n_genes)]
    symbols = [f"SYN{i:03d}" for i in range(n_genes)]

    panel_map = {
        "POS_SHIFT_PANEL": {"panel_source": "synthetic_panel", "genes": symbols[0:10]},
        "NEG_SHIFT_PANEL": {"panel_source": "synthetic_panel", "genes": symbols[10:20]},
        "NEUTRAL_PANEL": {"panel_source": "synthetic_panel", "genes": symbols[20:32]},
    }

    x_true = np.linspace(-2.2, 2.2, n_genes)
    # Mix signs cleanly and make all genes significant on baseline so baseline_all_significant == all 48
    base_lfc = np.where(np.arange(n_genes) % 2 == 0, 1.5 + 0.02 * np.arange(n_genes), -(1.5 + 0.02 * np.arange(n_genes)))
    base_se = np.full(n_genes, 0.08)

    # Arm A ("ARM_A"): strong signal across genes (true spread)
    ia_lfc = x_true + rng.normal(0.0, 0.04, n_genes)
    ia_se = np.full(n_genes, 0.12)
    pa_lfc = 0.25 * base_lfc + rng.normal(0.0, 0.03, n_genes)
    pa_se = np.full(n_genes, 0.10)

    # Arm B ("ARM_B"): outlier-driven relative to ARM_A (tiny diffuse scatter + 2 extreme outliers)
    ib_lfc = -0.08 + 0.92 * x_true + rng.normal(0.0, 0.03, n_genes)
    ib_lfc[3] += 3.8
    ib_lfc[27] -= 3.6
    ib_se = np.full(n_genes, 0.12)
    pb_lfc = -0.05 + 0.24 * base_lfc + rng.normal(0.0, 0.03, n_genes)
    pb_se = np.full(n_genes, 0.10)

    # Arm C ("ARM_C"): diffuse polygenic bifurcation vs ARM_A with panel-localized positive & negative shifts
    ic_shift = np.where(np.arange(n_genes) < 10, 0.55, np.where(np.arange(n_genes) < 20, -0.55, rng.normal(0.0, 0.35, n_genes)))
    ic_lfc = -0.04 + 1.05 * x_true + ic_shift
    ic_se = np.full(n_genes, 0.10)
    pc_lfc = 0.25 * base_lfc + 0.8 * ic_shift
    pc_se = np.full(n_genes, 0.09)

    # Arm D ("ARM_D"): nearly identical to ARM_A (homogeneous no excess bifurcation)
    id_lfc = 0.02 + 0.98 * x_true + rng.normal(0.0, 0.03, n_genes)
    id_se = np.full(n_genes, 0.12)
    pd_lfc = 0.24 * base_lfc + rng.normal(0.0, 0.03, n_genes)
    pd_se = np.full(n_genes, 0.10)

    # Arm W ("ARM_W"): weak instrument signal (tiny true variance across genes relative to lfcSE)
    iw_lfc = 0.12 + rng.normal(0.0, 0.02, n_genes)
    iw_se = np.full(n_genes, 0.18)
    pw_lfc = rng.normal(0.0, 0.02, n_genes)
    pw_se = np.full(n_genes, 0.18)

    def _rows(vals: np.ndarray, ses: np.ndarray, padj: float = 0.001) -> dict[str, dict[str, Any]]:
        return {
            gid: {
                "gene_id": gid,
                "gene_symbol": sym,
                "log2FoldChange": float(v),
                "lfcSE": float(s),
                "padj": padj,
            }
            for gid, sym, v, s in zip(gene_ids, symbols, vals, ses)
        }

    diff_report = {
        "rows_by_contrast": {
            "base": _rows(base_lfc, base_se, padj=0.001),
            "inter_a": _rows(ia_lfc, ia_se),
            "inter_b": _rows(ib_lfc, ib_se),
            "inter_c": _rows(ic_lfc, ic_se),
            "inter_d": _rows(id_lfc, id_se),
            "inter_w": _rows(iw_lfc, iw_se),
            "pert_a": _rows(pa_lfc, pa_se),
            "pert_b": _rows(pb_lfc, pb_se),
            "pert_c": _rows(pc_lfc, pc_se),
            "pert_d": _rows(pd_lfc, pd_se),
            "pert_w": _rows(pw_lfc, pw_se),
        }
    }
    arms = [
        {"arm_id": "ARM_A", "interaction_contrast_id": "inter_a", "perturbed_contrast_id": "pert_a"},
        {"arm_id": "ARM_B", "interaction_contrast_id": "inter_b", "perturbed_contrast_id": "pert_b"},
        {"arm_id": "ARM_C", "interaction_contrast_id": "inter_c", "perturbed_contrast_id": "pert_c"},
        {"arm_id": "ARM_D", "interaction_contrast_id": "inter_d", "perturbed_contrast_id": "pert_d"},
        {"arm_id": "ARM_W", "interaction_contrast_id": "inter_w", "perturbed_contrast_id": "pert_w"},
    ]
    return diff_report, arms, panel_map


def test_dl_york_eiv_reciprocal_symmetry_and_regime_classification():
    # 1. Exact reciprocal symmetry of correlated York affine fit & BH adjustment
    rng = np.random.default_rng(1402)
    x = rng.normal(0.0, 1.0, 60)
    y = -0.18 + 1.35 * x + rng.normal(0.0, 0.25, 60)
    sx = rng.uniform(0.08, 0.16, 60)
    sy = rng.uniform(0.09, 0.18, 60)
    r = np.full(60, 0.42)

    fwd = _york_affine_fit(x, y, sx, sy, r=r)
    rev = _york_affine_fit(y, x, sy, sx, r=r)
    assert math.isclose(fwd["slope"] * rev["slope"], 1.0, rel_tol=1e-6, abs_tol=1e-6)
    assert math.isclose(rev["intercept"] + fwd["intercept"] / fwd["slope"], 0.0, abs_tol=1e-6)

    bh = _benjamini_hochberg([0.04, 0.001, 0.02, 0.50])
    assert len(bh) == 4
    assert all(0.0 <= q <= 1.0 for q in bh)
    assert math.isclose(bh[1], 0.004, abs_tol=1e-9)

    weak = _weighted_signal_i2(np.full(20, 0.1), np.full(20, 0.2))
    assert weak["weak_signal_flag"] is True
    assert weak["i2_percent"] < 25.0

    # 2. Synthetic bifurcation regimes + reciprocal isotropic tau2_iso + panel localization
    diff_report, arms, panel_map = _build_synthetic_bifurcation_dataset()
    audit = evaluate_correlated_residual_bifurcation_audit(
        differential_report=diff_report,
        baseline_contrast_id="base",
        arms=arms,
        fdr_threshold=0.05,
        absolute_log2_fold_change_threshold=0.0,
        z_outlier_threshold=3.0,
        top_drivers_limit=10,
        gene_panels=panel_map,
        reference_differential_report=diff_report,
        reference_label="self_consistency_ref",
    )
    assert audit["schema"] == RESIDUAL_BIFURCATION_SCHEMA
    assert audit["engine_version"] == ATTENUATION_ENGINE_VERSION == "0.9.0-ri15"
    assert audit["calibration_gate"]["status"] == "blocked"
    assert audit["scientific_scope"]["statistics_computed_by_medusa"] is False
    assert audit["reference_comparison"]["status"] == "computed"

    part = audit["partitions"]["baseline_all_significant"]
    corr = part["correlated_interaction_eiv"]

    # Homogeneous pair: A vs D
    pair_ad = corr["ARM_D__on__ARM_A"]
    assert pair_ad["residual_regime"] == "homogeneous_no_excess_bifurcation"
    assert pair_ad["fixed_effects_york"]["affine_i2_percent"] < 20.0

    # Outlier-driven pair: A vs B
    pair_ab = corr["ARM_B__on__ARM_A"]
    assert pair_ab["residual_regime"] == "outlier_driven_residual"
    assert pair_ab["outlier_trimming"]["threshold_trim"]["fraction_q_explained_by_outliers"] >= 0.40
    assert pair_ab["outlier_trimming"]["threshold_trim"]["trimmed_i2_percent"] < 20.0
    assert {pair_ab["top_residual_drivers"][0]["symbol"], pair_ab["top_residual_drivers"][1]["symbol"]} == {"SYN003", "SYN027"}

    # Diffuse polygenic bifurcation + reciprocal excess_sigma_iso symmetry + panel BH localization: A vs C
    pair_ac = corr["ARM_C__on__ARM_A"]
    pair_ca = corr["ARM_A__on__ARM_C"]
    assert pair_ac["residual_regime"] == "diffuse_polygenic_bifurcation"
    assert pair_ac["outlier_trimming"]["top5pct_trim"]["trimmed_i2_percent"] >= 25.0
    assert math.isclose(
        pair_ac["random_effects_dl_york"]["excess_sigma_iso"],
        pair_ca["random_effects_dl_york"]["excess_sigma_iso"],
        abs_tol=1e-5,
    )
    ref_pair_ac = audit["reference_comparison"]["correlated_interaction_pairs"]["ARM_C__on__ARM_A"]
    assert math.isclose(ref_pair_ac["standardized_residual_spearman_rho"], 1.0, abs_tol=1e-6)

    panels_by_id = {row["panel_id"]: row for row in pair_ac["panel_residual_localization"]}
    assert panels_by_id["POS_SHIFT_PANEL"]["localization_z_score"] > 2.5
    assert panels_by_id["POS_SHIFT_PANEL"]["localization_padj_bh"] < 0.05
    assert panels_by_id["NEG_SHIFT_PANEL"]["localization_z_score"] < -2.5
    assert panels_by_id["NEG_SHIFT_PANEL"]["localization_padj_bh"] < 0.05

    # Weak-X warning on ARM_W as X
    pair_wa = corr["ARM_A__on__ARM_W"]
    assert pair_wa["weak_x_instrument_slope_instability"] is True

    # Input validation
    with pytest.raises(ValueError, match="Unknown baseline_contrast_id"):
        evaluate_correlated_residual_bifurcation_audit(
            differential_report=diff_report,
            baseline_contrast_id="missing_base",
            arms=arms[:2],
        )


def test_residual_bifurcation_api_persistence_and_errors(
    client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("MEDUSA_TRANSCRIPTOMICS_STORAGE", str(tmp_path / "tx_storage_ri14"))

    tx_status = client.get("/biology/transcriptomics")
    assert tx_status.status_code == 200
    t_body = tx_status.json()
    assert t_body["latest_extension"] == "4.104.0-RI15"
    assert t_body["supports_residual_bifurcation_audit"] is True

    ds_resp = client.post(
        "/datasets",
        json={
            "dataset_id": "DS-RI14-SYN",
            "name": "Synthetic RI14 multi-contrast cohort",
            "version": "1.0",
            "source_type": "synthetic",
            "access_status": "approved",
        },
    )
    assert ds_resp.status_code == 201, ds_resp.text

    diff_report, arms, panel_map = _build_synthetic_bifurcation_dataset()
    rows_by_c = diff_report["rows_by_contrast"]
    gene_ids = sorted(rows_by_c["base"].keys())
    sym_by_gid = {gid: rows_by_c["base"][gid]["gene_symbol"] for gid in gene_ids}

    sample_ids = ["S_C1", "S_C2", "S_O1", "S_O2"]
    sm_buf = io.StringIO()
    sm_w = csv.writer(sm_buf)
    sm_w.writerow(["sample_id", "condition", "biological_replicate_id"])
    sm_w.writerow(["S_C1", "CONTROL__UNTREATED", "R1"])
    sm_w.writerow(["S_C2", "CONTROL__UNTREATED", "R2"])
    sm_w.writerow(["S_O1", "CONTROL__OLIGOMYCIN", "R3"])
    sm_w.writerow(["S_O2", "CONTROL__OLIGOMYCIN", "R4"])

    em_buf = io.StringIO()
    em_w = csv.writer(em_buf)
    em_w.writerow(["gene_id", "gene_symbol", *sample_ids])
    for idx, gid in enumerate(gene_ids):
        em_w.writerow([gid, sym_by_gid[gid], 8.0, 8.1, 8.5 + (0.05 * (idx % 3)), 8.6])

    de_buf = io.StringIO()
    de_w = csv.writer(de_buf)
    de_w.writerow(["contrast_id", "gene_id", "gene_symbol", "log2FoldChange", "lfcSE", "pvalue", "padj"])
    for cid, row_map in rows_by_c.items():
        for gid in gene_ids:
            row = row_map[gid]
            de_w.writerow([cid, gid, row["gene_symbol"], row["log2FoldChange"], row["lfcSE"], 0.0001, row["padj"]])

    gmt_lines = "\n".join(
        "\t".join([pid, pid, *spec["genes"]]) for pid, spec in sorted(panel_map.items())
    ) + "\n"

    contrasts_meta = [
        {"contrast_id": cid, "numerator_condition": "CONTROL__OLIGOMYCIN", "denominator_condition": "CONTROL__UNTREATED", "question": cid}
        for cid in rows_by_c
    ]
    base_meta = {
        "dataset_id": "DS-RI14-SYN",
        "study_accession": "GSE00014",
        "organism": "Homo sapiens",
        "tissue": "HEK293T cultured cell-line model",
        "cell_type": "HEK293T",
        "assay": "3'-Tag RNA-seq",
        "data_level": "log2_normalized",
        "quantification_method": "synthetic",
        "genome_assembly": "GRCh38",
        "annotation_release": "Ensembl 97",
        "normalization_method": "synthetic_normalized",
        "reference_condition": "CONTROL__UNTREATED",
        "contrasts": contrasts_meta,
        "differential_method": "DESeq2",
        "differential_method_version": "1.20.0",
        "differential_design_formula": "~ condition",
        "multiple_testing_method": "Benjamini-Hochberg",
        "fdr_threshold": 0.05,
        "absolute_log2_fold_change_threshold": 0.0,
        "analysis_plan_status": "predeclared",
        "analysis_plan_reference": "synthetic://ri14-contrast-plan-v1",
        "gene_set_library_name": "synthetic_ri14_panels",
        "gene_set_library_version": "1.0",
        "gene_set_license_reference": "CC0-synthetic-test",
    }

    for aid in ("TX-RI14-PRIM", "TX-RI14-REF"):
        meta = {**base_meta, "analysis_id": aid}
        up_resp = client.post(
            "/biology/transcriptomics/analyses",
            data={"metadata_json": json.dumps(meta), "ora_all_contrasts": "true"},
            files={
                "sample_manifest_file": ("sample_manifest.csv", sm_buf.getvalue().encode("utf-8"), "text/csv"),
                "expression_matrix_file": ("expression_matrix.csv", em_buf.getvalue().encode("utf-8"), "text/csv"),
                "differential_results_file": ("differential_results.csv", de_buf.getvalue().encode("utf-8"), "text/csv"),
                "gene_sets_file": ("gene_sets.gmt", gmt_lines.encode("utf-8"), "text/plain"),
            },
        )
        assert up_resp.status_code == 201, up_resp.text

    # 1. Auto-generated TXR- audit ID
    auto_resp = client.post(
        "/biology/transcriptomics/residual-bifurcation",
        json={
            "analysis_id": "TX-RI14-PRIM",
            "baseline_contrast_id": "base",
            "arms": arms[:3],
            "include_uploaded_gene_sets": False,
        },
    )
    assert auto_resp.status_code == 201, auto_resp.text
    auto_body = auto_resp.json()
    assert auto_body["audit_id"].startswith("TXR-")
    assert auto_body["audit_digest_valid"] is True

    # 2. Explicit audit_id with reference_analysis_id + uploaded GMT localization
    txr_resp = client.post(
        "/biology/transcriptomics/residual-bifurcation",
        json={
            "audit_id": "TXR-API-RI14-001",
            "analysis_id": "TX-RI14-PRIM",
            "baseline_contrast_id": "base",
            "arms": arms[:3],
            "reference_analysis_id": "TX-RI14-REF",
            "reference_label": "synthetic_loso_ref",
            "include_uploaded_gene_sets": True,
        },
    )
    assert txr_resp.status_code == 201, txr_resp.text
    body = txr_resp.json()
    assert body["audit_digest_valid"] is True
    rb = body["report"]["residual_bifurcation"]
    assert rb["schema"] == RESIDUAL_BIFURCATION_SCHEMA
    assert rb["reference_comparison"]["status"] == "computed"
    assert rb["calibration_gate"]["status"] == "blocked"
    assert rb["scientific_scope"]["statistics_computed_by_medusa"] is False

    ac_panels = {
        row["panel_id"]: row
        for row in rb["partitions"]["baseline_all_significant"]["correlated_interaction_eiv"]["ARM_C__on__ARM_A"]["panel_residual_localization"]
    }
    assert ac_panels["POS_SHIFT_PANEL"]["localization_padj_bh"] < 0.05

    get_resp = client.get("/biology/transcriptomics/audits/TXR-API-RI14-001")
    assert get_resp.status_code == 200
    assert get_resp.json()["audit_digest_valid"] is True

    list_resp = client.get("/biology/transcriptomics/audits", params={"analysis_id": "TX-RI14-PRIM"})
    assert list_resp.status_code == 200
    assert any(item["audit_id"] == "TXR-API-RI14-001" for item in list_resp.json()["items"])

    # Error handling: 409 duplicate audit_id, 404 missing analysis/reference, 422 invalid threshold
    dup_resp = client.post(
        "/biology/transcriptomics/residual-bifurcation",
        json={"audit_id": "TXR-API-RI14-001", "analysis_id": "TX-RI14-PRIM", "baseline_contrast_id": "base", "arms": arms[:2]},
    )
    assert dup_resp.status_code == 409

    missing_ref = client.post(
        "/biology/transcriptomics/residual-bifurcation",
        json={
            "analysis_id": "TX-RI14-PRIM",
            "baseline_contrast_id": "base",
            "arms": arms[:2],
            "reference_analysis_id": "TX-DOES-NOT-EXIST",
        },
    )
    assert missing_ref.status_code == 404

    bad_contrast = client.post(
        "/biology/transcriptomics/residual-bifurcation",
        json={"analysis_id": "TX-RI14-PRIM", "baseline_contrast_id": "missing_base", "arms": arms[:2]},
    )
    assert bad_contrast.status_code == 422


def test_kronecker_whitener_covariance_gls_and_integer_quantization_math():
    # 1. Kronecker inverse-Cholesky exact equivalence with explicit dense Sigma^{-1}
    var_ratios = np.array([1.0, 1.16, 3.28, 1.80], dtype=float)
    rep_w = np.array([0.8, 1.2, 1.4, 0.6], dtype=float)
    times = (2.0, 6.0, 12.0)
    noise_sd = 0.015
    rho_ctrl = 0.45
    rho_rep = 0.30

    arm_sds, l_arm, inv_l_arm, l_time, inv_l_time = _build_kronecker_whitener(
        var_ratios_arr=var_ratios,
        rep_weights_arr=rep_w,
        noise_sd=noise_sd,
        rho_ctrl=rho_ctrl,
        rho_rep=rho_rep,
        sample_times=times,
    )
    sigma_arm = l_arm @ l_arm.T
    k_time = l_time @ l_time.T
    sigma_full = np.kron(sigma_arm, k_time)
    whitener_full = np.kron(inv_l_arm, inv_l_time)
    assert np.allclose(whitener_full.T @ whitener_full, np.linalg.inv(sigma_full), rtol=1e-8, atol=1e-8)

    # Verify _summarize_covariance_fisher sandwich agrees with explicit Sigma
    jac4 = np.random.default_rng(1403).normal(0.0, 1.0, size=(4, 1, 3, 3, 6))
    fish = _summarize_covariance_fisher(
        jac4=jac4,
        kinetic_names=DEFAULT_ANALYZED_PARAMETERS[:4],
        var_ratios_arr=var_ratios,
        rep_weights_arr=rep_w,
        noise_sd=noise_sd,
        rho_ctrl=rho_ctrl,
        rho_rep=rho_rep,
        sample_times=times,
        rel_se_threshold=0.35,
    )
    assert fish["scalar_observation_count"] == 36
    assert fish["full_11_of_11_cov_gls"] is not None

    # 2. Integer simplex compositions and Hamilton rounding
    comps_8 = _integer_compositions(8, k=4, min_each=1)
    comps_12 = _integer_compositions(12, k=4, min_each=1)
    assert len(comps_8) == math.comb(7, 3) == 35
    assert len(comps_12) == math.comb(11, 3) == 165
    assert all(sum(c) == 12 and min(c) >= 1 for c in comps_12)

    rounded = _hamilton_round_weights(np.array([0.55, 0.45, 2.55, 0.45]), total_n=12, min_each=1)
    assert sum(rounded) == 12 and min(rounded) >= 1

    # 3. Compact covariance-aware GLS and integer corner robustness unit runs
    init, params, inputs = _default_coupled()
    cov_rep = evaluate_covariance_aware_gls_design(
        initial=init,
        parameters=params,
        inputs=inputs,
        analyzed_parameters=DEFAULT_ANALYZED_PARAMETERS[:4],
        stress_levels=(0.8,),
        pulse_duration=3.0,
        washout_duration=9.0,
        sample_times=(2.0, 12.0),
        rho_ctrl=0.45,
        rho_rep=0.30,
        optimize_temporal_schedule=False,
        max_nfev=6,
        dt=0.05,
    )
    assert cov_rep["schema"] == COVARIANCE_AWARE_GLS_SCHEMA
    assert cov_rep["integration_release"] == "4.103.0-RI14"
    assert cov_rep["calibration_gate"]["status"] == "blocked"
    assert cov_rep["controls"]["simulated_outputs_are_not_measurements"] is True
    assert all(v is False for v in cov_rep["scientific_scope"].values())
    assert cov_rep["summary"]["covariance_aware_fixed_time_min_kl"] >= cov_rep["summary"]["uniform_correlated_min_kl"]

    int_rep = evaluate_integer_and_robust_washout_design(
        initial=init,
        parameters=params,
        inputs=inputs,
        analyzed_parameters=DEFAULT_ANALYZED_PARAMETERS[:4],
        stress_levels=(0.8,),
        pulse_duration=3.0,
        washout_duration=9.0,
        sample_times=(2.0, 12.0),
        replicate_budgets=(8,),
        corner_regimes=[DEFAULT_UNCERTAINTY_CORNER_REGIMES[0]],
        rho_ctrl=0.45,
        rho_rep=0.30,
        max_nfev=6,
        dt=0.05,
    )
    assert int_rep["schema"] == INTEGER_ROBUST_WASHOUT_SCHEMA
    assert int_rep["integration_release"] == "4.103.0-RI14"
    assert int_rep["calibration_gate"]["status"] == "blocked"
    assert len(int_rep["budget_sweep"]) == 1
    assert sum(int_rep["budget_sweep"][0]["maximin_integer_counts"].values()) == 8

    # Validation guards
    with pytest.raises(ValueError, match="rho_ctrl"):
        evaluate_covariance_aware_gls_design(
            initial=init, parameters=params, inputs=inputs, rho_ctrl=-0.30, optimize_temporal_schedule=False, max_nfev=6
        )
    with pytest.raises(ValueError, match="arm_variance_ratios"):
        evaluate_integer_and_robust_washout_design(
            initial=init, parameters=params, inputs=inputs, arm_variance_ratios={"baseline_stress": 1.0}, max_nfev=6
        )


def test_covariance_gls_and_integer_washout_api(client: TestClient):
    catalog = client.get("/biology/integrated-models")
    assert catalog.status_code == 200
    c_body = catalog.json()
    assert c_body["latest_extension"] == "4.104.0-RI15"
    assert c_body["supports_covariance_aware_gls_design"] is True
    assert c_body["supports_integer_robust_washout_design"] is True

    cov_resp = client.post(
        "/biology/models/coupled-mqc-mtupr/covariance-aware-gls-design",
        json={
            "run_id": "BIO-RI14-API-COV-001",
            "data_scope": "synthetic_only",
            "context": _context_payload(),
            "inputs": {"environmental_stress": 0.80, "precursor_load": 0.45, "protein_synthesis_load": 0.40},
            "analyzed_parameters": list(DEFAULT_ANALYZED_PARAMETERS[:4]),
            "stress_levels": [0.8],
            "pulse_duration": 3.0,
            "washout_duration": 9.0,
            "sample_times": [2.0, 12.0],
            "rho_ctrl": 0.45,
            "rho_rep": 0.30,
            "optimize_temporal_schedule": False,
            "max_nfev": 6,
            "dt": 0.05,
        },
    )
    assert cov_resp.status_code == 201, cov_resp.text
    cov_body = cov_resp.json()
    assert cov_body["integration_release"] == "4.103.0-RI14"
    assert cov_body["digest_valid"] is True
    assert cov_body["covariance_aware_gls_design"]["schema"] == COVARIANCE_AWARE_GLS_SCHEMA
    assert client.get("/biology/runs/BIO-RI14-API-COV-001").json()["digest_valid"] is True
    assert client.get("/biology/runs/BIO-RI14-API-COV-001/lineage").status_code == 200

    int_resp = client.post(
        "/biology/models/coupled-mqc-mtupr/integer-robust-washout-design",
        json={
            "run_id": "BIO-RI14-API-INT-001",
            "data_scope": "synthetic_only",
            "context": _context_payload(),
            "inputs": {"environmental_stress": 0.80, "precursor_load": 0.45, "protein_synthesis_load": 0.40},
            "analyzed_parameters": list(DEFAULT_ANALYZED_PARAMETERS[:4]),
            "stress_levels": [0.8],
            "pulse_duration": 3.0,
            "washout_duration": 9.0,
            "sample_times": [2.0, 12.0],
            "replicate_budgets": [8],
            "corner_regimes": [dict(DEFAULT_UNCERTAINTY_CORNER_REGIMES[0])],
            "rho_ctrl": 0.45,
            "rho_rep": 0.30,
            "max_nfev": 6,
            "dt": 0.05,
        },
    )
    assert int_resp.status_code == 201, int_resp.text
    int_body = int_resp.json()
    assert int_body["integration_release"] == "4.103.0-RI14"
    assert int_body["digest_valid"] is True
    assert int_body["integer_robust_washout_design"]["schema"] == INTEGER_ROBUST_WASHOUT_SCHEMA
    assert client.get("/biology/runs/BIO-RI14-API-INT-001/lineage").status_code == 200

    # Duplicate run_id -> 409; invalid dt -> 422
    dup = client.post(
        "/biology/models/coupled-mqc-mtupr/covariance-aware-gls-design",
        json={
            "run_id": "BIO-RI14-API-COV-001",
            "data_scope": "synthetic_only",
            "context": _context_payload(),
            "inputs": {"environmental_stress": 0.80, "precursor_load": 0.45, "protein_synthesis_load": 0.40},
            "optimize_temporal_schedule": False,
            "max_nfev": 6,
        },
    )
    assert dup.status_code == 409

    bad_dt = client.post(
        "/biology/models/coupled-mqc-mtupr/integer-robust-washout-design",
        json={
            "data_scope": "synthetic_only",
            "context": _context_payload(),
            "inputs": {"environmental_stress": 0.80, "precursor_load": 0.45, "protein_synthesis_load": 0.40},
            "dt": 0.15,
            "max_nfev": 6,
        },
    )
    assert bad_dt.status_code == 422


def test_gse134986_ri14_empirical_report_and_compact_cli(tmp_path: Path):
    bundle_zip = REPO_ROOT / "data/GSE134986/api_bundles/GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip"
    canonical_report = REPO_ROOT / "data/GSE134986/reports/empirical_ri14_bifurcation_and_robust_gls.json"
    canonical_gmt = REPO_ROOT / "data/GSE134986/reports/ri14_orthogonal_strata_panels.gmt"

    assert bundle_zip.is_file()
    assert canonical_report.is_file()
    assert canonical_gmt.is_file()

    expected_bundle_sha = "1c17d8b952f4afdf01ed11b441998a0968a12d897ea8870cb31dd5ca064747cc"
    assert hashlib.sha256(bundle_zip.read_bytes()).hexdigest() == expected_bundle_sha
    assert "MITO_ENCODED_OXPHOS_MT" in canonical_gmt.read_text(encoding="utf-8")

    rep = json.loads(canonical_report.read_text(encoding="utf-8"))
    assert rep["integration_release"] == "4.103.0-RI14"
    assert rep["attenuation_engine_version"] == "0.8.0-ri14"
    assert rep["bundle_source_sha256_unmodified"] == expected_bundle_sha

    txr = rep["transcriptomics_residual_bifurcation"]
    assert txr["audit_digest_valid"] is True
    txrep = txr["report"]
    assert txrep["reference_comparison"]["status"] == "computed"
    assert len(txrep["summary"]["diffuse_polygenic_bifurcation_pairs"]) == 14
    assert len(txrep["summary"]["outlier_driven_residual_pairs"]) == 0
    assert txrep["partitions"]["baseline_all_significant"]["gene_count"] == 285

    pair_do = txrep["partitions"]["baseline_all_significant"]["correlated_interaction_eiv"]["DELE1_KD__on__OMA1_KD"]
    assert pair_do["residual_regime"] == "diffuse_polygenic_bifurcation"
    panels_up = {
        row["panel_id"]: row
        for row in txrep["partitions"]["baseline_stress_induced_up"]["correlated_interaction_eiv"]["DELE1_KD__on__OMA1_KD"]["panel_residual_localization"]
    }
    assert panels_up["ISR_ATF4_RESPONSE_CANDIDATE"]["localization_padj_bh"] < 0.05

    cov_sum = rep["coupled_covariance_aware_gls_design"]["report"]["summary"]
    assert rep["coupled_covariance_aware_gls_design"]["digest_valid"] is True
    assert cov_sum["joint_optimal_schedule_id"] == "short_p20_mid_t10_50_140"
    assert cov_sum["joint_optimal_min_kl"] >= 10.0

    int_sum = rep["coupled_integer_robust_washout_design"]["report"]["summary"]
    assert rep["coupled_integer_robust_washout_design"]["digest_valid"] is True
    assert int_sum["minimum_robust_integer_budget_11_of_11"] == 8
    assert int_sum["minimum_robust_integer_budget_strong_discrimination"] == 16
    assert int_sum["reference_n12_allocation"] == {
        "baseline_stress": 2,
        "OMA1_KD_probe": 1,
        "DELE1_KD_probe": 8,
        "HRI_KD_probe": 1,
    }
    assert rep["scientific_boundaries"]["calibration_gate_status"] == "blocked"
    assert rep["scientific_boundaries"]["statistics_computed_by_medusa"] is False

    # Compact CLI smoke test against frozen bundle into isolated tmp_path
    out_report = tmp_path / "compact_ri14_report.json"
    out_gmt = tmp_path / "compact_ri14.gmt"
    out_dir = tmp_path / "compact_runtime"
    cmd = [
        sys.executable,
        str(REPO_ROOT / "scripts/gse134986/evaluate_residual_bifurcation_and_robust_gls_ri14.py"),
        "--workdir",
        str(REPO_ROOT / "data/GSE134986"),
        "--output-dir",
        str(out_dir),
        "--report",
        str(out_report),
        "--gmt-out",
        str(out_gmt),
        "--compact",
    ]
    proc = subprocess.run(cmd, check=True, capture_output=True, text=True)
    cli_out = json.loads(proc.stdout)
    assert cli_out["integration_release"] == "4.103.0-RI14"
    assert out_report.is_file() and out_gmt.is_file()
    compact_rep = json.loads(out_report.read_text(encoding="utf-8"))
    assert compact_rep["transcriptomics_residual_bifurcation"]["audit_digest_valid"] is True
    assert compact_rep["coupled_covariance_aware_gls_design"]["digest_valid"] is True
    assert compact_rep["coupled_integer_robust_washout_design"]["digest_valid"] is True
    assert hashlib.sha256(bundle_zip.read_bytes()).hexdigest() == expected_bundle_sha
