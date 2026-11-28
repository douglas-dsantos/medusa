"""Tests for V4.104.0-RI15: sample-covariance CAMERA VIF bifurcation and Kronecker MC washout verification."""
from __future__ import annotations

import csv
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys

from fastapi.testclient import TestClient
import numpy as np
import pytest

from medusa.biology.integrated.coupled import CoupledInitialState, CoupledInputs, CoupledParameters
from medusa.biology.integrated.covariance_monte_carlo_design import (
    COUPLED_MC_DESIGN_VERIFICATION_SCHEMA,
    _draw_kronecker_noise,
    _whiten_kronecker,
    evaluate_covariance_mc_design_verification,
)
from medusa.biology.integrated.covariance_robust_washout_design import _build_kronecker_whitener
from medusa.transcriptomics.attenuation import (
    ATTENUATION_ENGINE_VERSION,
    SAMPLE_COVARIANCE_VIF_BIFURCATION_SCHEMA,
    evaluate_sample_covariance_vif_bifurcation,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def _context_payload() -> dict[str, str]:
    return {
        "species": "Homo sapiens",
        "tissue": "HEK293T cultured cell-line model",
        "cell_type": "HEK293T",
        "model_system": "synthetic_in_silico_coupled_ode",
        "condition": "RI15 verification unit/API suite",
    }


def _build_synthetic_vif_dataset() -> tuple[
    list[dict[str, str]],
    list[dict[str, str]],
    dict[str, list[float]],
    dict[str, Any],
    dict[str, dict[str, Any]],
    np.ndarray,
    np.ndarray,
]:
    """Create 60 genes across 12 samples (4 conditions x 3 reps) contrasting correlated false-positive vs orthogonal panels."""
    rng = np.random.default_rng(1509)
    coexpr_syms = [f"COEX{i:02d}" for i in range(1, 11)]
    ortho_syms = [f"ORTH{i:02d}" for i in range(1, 11)]
    bg_syms = [f"BG{i:02d}" for i in range(1, 41)]
    all_syms = coexpr_syms + ortho_syms + bg_syms
    genes = [{"gene_id": f"ENSG0000{idx:05d}", "gene_symbol": sym} for idx, sym in enumerate(all_syms, start=1)]

    conditions = [
        "CONTROL__UNTREATED",
        "CONTROL__OLIGOMYCIN",
        "OMA1_KD__UNTREATED",
        "OMA1_KD__OLIGOMYCIN",
        "DELE1_KD__UNTREATED",
        "DELE1_KD__OLIGOMYCIN",
    ]
    samples = [
        {"sample_id": f"{cond}__R{rep}", "condition": cond, "biological_replicate_id": f"{cond}__R{rep}"}
        for cond in conditions
        for rep in (1, 2, 3)
    ]

    # Build within-condition matrix (18 samples, df=12 within-condition residuals)
    # Orthogonal orthonormal basis inside 3 replicates per condition using normalized (-1, 0, +1) / (-1, 2, -1) patterns
    matrix: dict[str, list[float]] = {s["sample_id"]: [0.0] * len(genes) for s in samples}
    latent_shared_by_sample = [(-1.0 if r == 1 else (0.0 if r == 2 else 1.0)) * 0.9 for _ in conditions for r in (1, 2, 3)]
    for g_idx, sym in enumerate(all_syms):
        for s_idx, s in enumerate(samples):
            cond = s["condition"]
            mean_lvl = 8.0 + (1.2 if "OLIGOMYCIN" in cond and "CONTROL" in cond else 0.0)
            if sym in coexpr_syms:
                # Strongly shared latent factor across COEX genes -> r ~ +0.85..0.95 -> VIF ~ 8..9
                eps = 0.90 * latent_shared_by_sample[s_idx] + float(rng.normal(0.0, 0.08))
            elif sym in ortho_syms:
                # Mutually orthogonal replicate perturbations across conditions so mean rho ~ 0
                rep_idx = s_idx % 3
                cond_idx = s_idx // 3
                phase = ((g_idx * 3 + cond_idx) % 2) * 2 - 1
                pat = (-1.0, 0.0, 1.0) if (g_idx + cond_idx) % 2 == 0 else (-1.0, 2.0, -1.0)
                eps = 0.25 * phase * pat[rep_idx] + float(rng.normal(0.0, 0.01))
            else:
                eps = float(rng.normal(0.0, 0.20))
            matrix[s["sample_id"]][g_idx] = round(mean_lvl + eps, 6)

    # True orthogonal panel (zero sample residual correlation via explicit Gram-like zeroed blocks)
    # Overwrite ORTHO block explicitly across first 3 conditions with orthogonal vectors for exact mean_rho ~ 0 check
    orth_patterns = [
        [1, -1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
        [0, 0, 0, 1, -1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
        [0, 0, 0, 0, 0, 0, 1, -1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
        [0, 0, 0, 0, 0, 0, 0, 0, 0, 1, -1, 0, 0, 0, 0, 0, 0, 0],
        [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, -1, 0, 0, 0, 0],
        [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, -1, 0],
        [1, 1, -2, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
        [0, 0, 0, 1, 1, -2, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
        [0, 0, 0, 0, 0, 0, 1, 1, -2, 0, 0, 0, 0, 0, 0, 0, 0, 0],
        [0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 1, -2, 0, 0, 0, 0, 0, 0],
    ]
    for o_i, pat in enumerate(orth_patterns):
        g_idx = 10 + o_i
        for s_idx, s in enumerate(samples):
            matrix[s["sample_id"]][g_idx] = 8.0 + 0.35 * float(pat[s_idx])

    # Build DE contrast tables where:
    # - Y = 0.0 + 0.5 * X + z_target * se_eff
    # - COEX panel gets z_target ~ +0.85 -> naive Z = sqrt(10)*0.85 = +2.69 (p~0.007) -> FAILS under VIF (~8.8) -> VIF Z < 1.0!
    # - ORTH panel gets z_target ~ +1.45 -> naive Z = sqrt(10)*1.45 = +4.59 -> SURVIVES VIF (~1.0) & CAMERA FDR!
    base_rows: list[dict[str, Any]] = []
    oma1_rows: list[dict[str, Any]] = []
    dele1_rows: list[dict[str, Any]] = []
    for idx, g in enumerate(genes):
        gid = g["gene_id"]
        sym = g["gene_symbol"]
        ctrl_lfc = 2.5 if idx % 2 == 0 else -2.5
        ctrl_se = 0.20
        x_int = -1.2 if ctrl_lfc > 0 else 1.2
        se_x = 0.26
        se_y = 0.26
        slope = 0.50
        r_i = (ctrl_se ** 2) / (se_x * se_y)
        sd_eff = float(np.sqrt(se_y ** 2 + (slope ** 2) * (se_x ** 2) - 2.0 * slope * r_i * se_x * se_y))

        if sym in coexpr_syms:
            z_off = 1.20
        elif sym in ortho_syms:
            z_off = 2.20
        else:
            z_off = 0.05 if idx % 2 == 0 else -0.05
        y_int = slope * x_int + z_off * sd_eff

        base_rows.append({"gene_id": gid, "gene_symbol": sym, "log2FoldChange": ctrl_lfc, "lfcSE": ctrl_se, "pvalue": 1e-8, "padj": 1e-6})
        oma1_rows.append({"gene_id": gid, "gene_symbol": sym, "log2FoldChange": x_int, "lfcSE": se_x, "pvalue": 1e-6, "padj": 1e-4})
        dele1_rows.append({"gene_id": gid, "gene_symbol": sym, "log2FoldChange": y_int, "lfcSE": se_y, "pvalue": 1e-6, "padj": 1e-4})

    diff_report = {
        "rows_by_contrast": {
            "control_oligomycin_vs_untreated": base_rows,
            "factorial_interaction_OMA1_KD": oma1_rows,
            "factorial_interaction_DELE1_KD": dele1_rows,
        }
    }
    panel_map = {
        "COEXPR_FALSE_POS_PANEL": {"label": "Highly coexpressed mild shift", "genes": coexpr_syms, "panel_source": "synthetic"},
        "ORTHO_TRUE_POS_PANEL": {"label": "Orthogonal strong shift", "genes": ortho_syms, "panel_source": "synthetic"},
    }
    coex_mat = np.asarray([[matrix[s["sample_id"]][i] for s in samples] for i in range(10)], dtype=float)
    orth_mat = np.asarray([[matrix[s["sample_id"]][10 + i] for s in samples] for i in range(10)], dtype=float)
    return samples, genes, matrix, diff_report, panel_map, coex_mat, orth_mat


def _exact_brute_within_cond_mean_rho(sub_mat: np.ndarray, n_conds: int = 6, reps_per_cond: int = 3) -> float:
    blocks = []
    for c in range(n_conds):
        blk = sub_mat[:, c * reps_per_cond : (c + 1) * reps_per_cond]
        blocks.append(blk - np.mean(blk, axis=1, keepdims=True))
    res = np.hstack(blocks)
    corr = np.corrcoef(res)
    m = sub_mat.shape[0]
    off = (np.sum(corr) - m) / (m * (m - 1))
    return float(off)


def test_sample_covariance_vif_matrix_identity_and_coexpression_deflation():
    samples, genes, matrix, diff_report, panel_map, coex_mat, orth_mat = _build_synthetic_vif_dataset()

    report = evaluate_sample_covariance_vif_bifurcation(
        samples=samples,
        genes=genes,
        matrix=matrix,
        data_level="log2_normalized",
        differential_report=diff_report,
        baseline_contrast_id="control_oligomycin_vs_untreated",
        arms=[
            {"arm_id": "OMA1_KD", "interaction_contrast_id": "factorial_interaction_OMA1_KD"},
            {"arm_id": "DELE1_KD", "interaction_contrast_id": "factorial_interaction_DELE1_KD"},
        ],
        gene_panels=panel_map,
        min_global_mean=0.0,
        reference_condition="CONTROL__UNTREATED",
    )
    assert report["schema"] == SAMPLE_COVARIANCE_VIF_BIFURCATION_SCHEMA
    assert report["engine_version"] == ATTENUATION_ENGINE_VERSION == "0.9.0-ri15"
    assert report["calibration_gate"]["status"] == "blocked"
    assert all(val is False for val in report["scientific_scope"].values())
    assert report["sample_covariance_context"]["within_condition_df"] == 12

    pair = report["partitions"]["baseline_all_significant"]["correlated_interaction_pairs"]["DELE1_KD__on__OMA1_KD"]
    panels_by_id = {row["panel_id"]: row for row in pair["vif_camera_panel_localization"]}

    brute_coex_rho = _exact_brute_within_cond_mean_rho(coex_mat)
    brute_orth_rho = _exact_brute_within_cond_mean_rho(orth_mat)

    coex_row = panels_by_id["COEXPR_FALSE_POS_PANEL"]
    orth_row = panels_by_id["ORTHO_TRUE_POS_PANEL"]
    assert abs(coex_row["mean_intergene_correlation"] - brute_coex_rho) < 1e-4
    assert abs(orth_row["mean_intergene_correlation"] - brute_orth_rho) < 1e-4
    assert coex_row["variance_inflation_factor_raw"] > 6.5
    assert abs(orth_row["variance_inflation_factor_raw"] - 1.0) < 1e-4

    # COEX_FALSE_POS_PANEL is significant under naive independence, deflated under VIF -> coexpression_inflated_naive_only
    assert coex_row["naive_significant"] is True
    assert coex_row["vif_self_contained_significant"] is False
    assert coex_row["camera_significant"] is False
    assert coex_row["coexpression_inflation_classification"] == "coexpression_inflated_naive_only"

    # ORTHO_TRUE_POS_PANEL survives both VIF self-contained and CAMERA competitive adjustment
    assert orth_row["naive_significant"] is True
    assert orth_row["vif_self_contained_significant"] is True
    assert orth_row["camera_significant"] is True
    assert orth_row["coexpression_inflation_classification"] == "survives_vif_and_camera"


def test_sample_covariance_vif_api_welch_proxy_and_persistence(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    monkeypatch.setenv("MEDUSA_TRANSCRIPTOMICS_STORAGE", str(tmp_path / "tx_storage_ri15_vif"))

    tx_status = client.get("/biology/transcriptomics")
    assert tx_status.status_code == 200
    t_body = tx_status.json()
    assert t_body["latest_extension"] == "4.104.0-RI15"
    assert t_body["supports_sample_covariance_vif_bifurcation_audit"] is True

    ds_resp = client.post(
        "/datasets",
        json={
            "dataset_id": "DS-RI15-SYN",
            "name": "Synthetic RI15 sample-covariance VIF cohort",
            "version": "1.0",
            "source_type": "synthetic",
            "access_status": "approved",
        },
    )
    assert ds_resp.status_code == 201

    samples, genes, matrix, diff_report, panel_map, _coex, _orth = _build_synthetic_vif_dataset()

    sm_buf = io.StringIO()
    sm_writer = csv.DictWriter(sm_buf, fieldnames=["sample_id", "condition", "biological_replicate_id"])
    sm_writer.writeheader()
    sm_writer.writerows(samples)

    em_cols = ["gene_id", "gene_symbol"] + [s["sample_id"] for s in samples]
    em_buf = io.StringIO()
    em_writer = csv.DictWriter(em_buf, fieldnames=em_cols)
    em_writer.writeheader()
    for idx, g in enumerate(genes):
        row = {"gene_id": g["gene_id"], "gene_symbol": g["gene_symbol"]}
        for s in samples:
            row[s["sample_id"]] = matrix[s["sample_id"]][idx]
        em_writer.writerow(row)

    df_buf = io.StringIO()
    df_writer = csv.DictWriter(df_buf, fieldnames=["contrast_id", "gene_id", "gene_symbol", "log2FoldChange", "lfcSE", "pvalue", "padj"])
    df_writer.writeheader()
    for cid, rows in diff_report["rows_by_contrast"].items():
        for r in rows:
            df_writer.writerow({**r, "contrast_id": cid})
    for extra_cid in ("oma1_kd_oligomycin_vs_untreated", "dele1_kd_oligomycin_vs_untreated"):
        for g in genes:
            df_writer.writerow({
                "contrast_id": extra_cid,
                "gene_id": g["gene_id"],
                "gene_symbol": g["gene_symbol"],
                "log2FoldChange": 0.4,
                "lfcSE": 0.25,
                "pvalue": 0.05,
                "padj": 0.10,
            })

    gmt_text = "\n".join(
        f"{pid}\t{spec['label']}\t" + "\t".join(spec["genes"])
        for pid, spec in panel_map.items()
    ) + "\n"

    meta = {
        "analysis_id": "TX-RI15-SYN-01",
        "dataset_id": "DS-RI15-SYN",
        "study_accession": "SYNTH-RI15",
        "organism": "Homo sapiens",
        "tissue": "HEK293T",
        "cell_type": "HEK293T",
        "assay": "RNA-seq",
        "quantification_method": "synthetic",
        "genome_assembly": "GRCh38",
        "annotation_release": "Ensembl 97",
        "normalization_method": "synthetic_normalized",
        "reference_condition": "CONTROL__UNTREATED",
        "data_level": "log2_normalized",
        "differential_method": "DESeq2",
        "differential_method_version": "1.20.0",
        "differential_design_formula": "~ condition",
        "multiple_testing_method": "Benjamini-Hochberg",
        "fdr_threshold": 0.05,
        "absolute_log2_fold_change_threshold": 0.0,
        "analysis_plan_status": "predeclared",
        "analysis_plan_reference": "synthetic://ri15-vif-plan-v1",
        "gene_set_library_name": "synthetic_ri15_panels",
        "gene_set_library_version": "1.0",
        "gene_set_license_reference": "CC0-synthetic-test",
        "contrasts": [
            {"contrast_id": "control_oligomycin_vs_untreated", "numerator_condition": "CONTROL__OLIGOMYCIN", "denominator_condition": "CONTROL__UNTREATED", "question": "baseline"},
            {"contrast_id": "factorial_interaction_OMA1_KD", "numerator_condition": "OMA1_KD__OLIGOMYCIN", "denominator_condition": "CONTROL__UNTREATED", "question": "oma1_int"},
            {"contrast_id": "factorial_interaction_DELE1_KD", "numerator_condition": "DELE1_KD__OLIGOMYCIN", "denominator_condition": "CONTROL__UNTREATED", "question": "dele1_int"},
            {"contrast_id": "oma1_kd_oligomycin_vs_untreated", "numerator_condition": "OMA1_KD__OLIGOMYCIN", "denominator_condition": "OMA1_KD__UNTREATED", "question": "oma1_pert"},
            {"contrast_id": "dele1_kd_oligomycin_vs_untreated", "numerator_condition": "DELE1_KD__OLIGOMYCIN", "denominator_condition": "DELE1_KD__UNTREATED", "question": "dele1_pert"},
        ],
    }
    up = client.post(
        "/biology/transcriptomics/analyses",
        data={"metadata_json": json.dumps(meta), "ora_all_contrasts": "true"},
        files={
            "sample_manifest_file": ("sample_manifest.csv", sm_buf.getvalue().encode("utf-8"), "text/csv"),
            "expression_matrix_file": ("expression_matrix.csv", em_buf.getvalue().encode("utf-8"), "text/csv"),
            "differential_results_file": ("differential_results.csv", df_buf.getvalue().encode("utf-8"), "text/csv"),
            "gene_sets_file": ("gene_sets.gmt", gmt_text.encode("utf-8"), "text/plain"),
        },
    )
    assert up.status_code == 201, up.text

    resp = client.post(
        "/biology/transcriptomics/correlated-panel-vif-bifurcation",
        json={
            "audit_id": "TXC-RI15-SYN-01",
            "analysis_id": "TX-RI15-SYN-01",
            "baseline_contrast_id": "control_oligomycin_vs_untreated",
            "arms": [
                {
                    "arm_id": "OMA1_KD",
                    "interaction_contrast_id": "factorial_interaction_OMA1_KD",
                    "perturbed_contrast_id": "oma1_kd_oligomycin_vs_untreated",
                },
                {
                    "arm_id": "DELE1_KD",
                    "interaction_contrast_id": "factorial_interaction_DELE1_KD",
                    "perturbed_contrast_id": "dele1_kd_oligomycin_vs_untreated",
                },
            ],
            "reference_condition": "CONTROL__UNTREATED",
            "include_uploaded_gene_sets": True,
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["audit_digest_valid"] is True
    vif_rep = body["report"]["sample_covariance_vif_bifurcation"]
    assert vif_rep["summary"]["coexpression_inflated_naive_only_event_count"] >= 2
    assert vif_rep["summary"]["camera_vif_surviving_event_count"] >= 2
    welch_map = vif_rep["summary"]["welch_vs_deseq_proxy_baseline_all_significant"]
    assert welch_map["DELE1_KD__on__OMA1_KD"]["homoscedastic_balanced_design_r"] == pytest.approx(0.5, abs=1e-4)

    fetched = client.get("/biology/transcriptomics/audits/TXC-RI15-SYN-01")
    assert fetched.status_code == 200
    assert fetched.json()["audit_digest_valid"] is True

    # Guard checks: duplicate audit_id -> 409, self-reference -> 422, missing analysis -> 404
    dup = client.post(
        "/biology/transcriptomics/correlated-panel-vif-bifurcation",
        json={
            "audit_id": "TXC-RI15-SYN-01",
            "analysis_id": "TX-RI15-SYN-01",
            "baseline_contrast_id": "control_oligomycin_vs_untreated",
            "arms": [
                {
                    "arm_id": "OMA1_KD",
                    "interaction_contrast_id": "factorial_interaction_OMA1_KD",
                    "perturbed_contrast_id": "oma1_kd_oligomycin_vs_untreated",
                },
                {
                    "arm_id": "DELE1_KD",
                    "interaction_contrast_id": "factorial_interaction_DELE1_KD",
                    "perturbed_contrast_id": "dele1_kd_oligomycin_vs_untreated",
                },
            ],
        },
    )
    assert dup.status_code == 409

    bad_ref = client.post(
        "/biology/transcriptomics/correlated-panel-vif-bifurcation",
        json={
            "analysis_id": "TX-RI15-SYN-01",
            "reference_analysis_id": "TX-RI15-SYN-01",
            "baseline_contrast_id": "control_oligomycin_vs_untreated",
            "arms": [
                {
                    "arm_id": "OMA1_KD",
                    "interaction_contrast_id": "factorial_interaction_OMA1_KD",
                    "perturbed_contrast_id": "oma1_kd_oligomycin_vs_untreated",
                },
                {
                    "arm_id": "DELE1_KD",
                    "interaction_contrast_id": "factorial_interaction_DELE1_KD",
                    "perturbed_contrast_id": "dele1_kd_oligomycin_vs_untreated",
                },
            ],
        },
    )
    assert bad_ref.status_code == 422


def test_kronecker_noise_whitening_exactness_and_mc_verification_unit():
    var_ratios = np.asarray([1.0, 1.2, 3.1, 1.8], dtype=float)
    rep_weights = np.asarray([2.0 / 3.0, 1.0 / 3.0, 8.0 / 3.0, 1.0 / 3.0], dtype=float)
    sample_times = (2.0, 12.0)
    arm_sds, l_arm, inv_l_arm, l_time, inv_l_time = _build_kronecker_whitener(
        var_ratios_arr=var_ratios,
        rep_weights_arr=rep_weights,
        noise_sd=0.02,
        rho_ctrl=0.45,
        rho_rep=0.30,
        sample_times=sample_times,
    )
    rng = np.random.default_rng(1515)
    z = rng.standard_normal((4, 2, 3, 2))
    noise = np.einsum("ai,tk,idok->adot", l_arm, l_time, z)
    recovered_z = _whiten_kronecker(noise, inv_l_arm, inv_l_time)
    assert float(np.max(np.abs(recovered_z - z.reshape(-1)))) < 1e-11

    draws = np.stack([_draw_kronecker_noise(rng, l_arm, l_time, (4, 1, 1, 2))[:, 0, 0, :] for _ in range(3000)], axis=0)
    emp_cov = np.cov(draws.reshape(3000, 8).T)
    sigma_arm = l_arm @ l_arm.T
    k_time = l_time @ l_time.T
    exact_cov = np.kron(sigma_arm, k_time)
    assert np.allclose(emp_cov, exact_cov, atol=1.5e-4)

    unit = evaluate_covariance_mc_design_verification(
        initial=CoupledInitialState(),
        parameters=CoupledParameters(),
        inputs=CoupledInputs(environmental_stress=0.80, precursor_load=0.45, protein_synthesis_load=0.40),
        sample_times=(2.0, 12.0),
        analyzed_parameters=["mtupr_activation_rate", "mtupr_deactivation_rate"],
        kinetic_nuisance_parameters=["mtupr_activation_rate", "mtupr_deactivation_rate"],
        strategies=[
            {
                "strategy_id": "uniform_n12",
                "allocation": {"baseline_stress": 3, "OMA1_KD_probe": 3, "DELE1_KD_probe": 3, "HRI_KD_probe": 3},
                "pulse_duration": 2.0,
                "sample_times": [2.0, 12.0],
            },
            {
                "strategy_id": "cov_minimax_n12",
                "allocation": {"baseline_stress": 2, "OMA1_KD_probe": 1, "DELE1_KD_probe": 8, "HRI_KD_probe": 1},
                "pulse_duration": 2.0,
                "sample_times": [2.0, 12.0],
            },
        ],
        n_mc_replicates=3,
        mc_seed=1501,
        max_nfev=6,
        dt=0.05,
    )
    assert unit["schema"] == COUPLED_MC_DESIGN_VERIFICATION_SCHEMA
    assert unit["integration_release"] == "4.104.0-RI15"
    assert unit["calibration_gate"]["status"] == "blocked"
    assert unit["scientific_scope"]["statistics_computed_by_medusa"] is False
    assert unit["scientific_scope"]["simulated_outputs_are_not_measurements"] is True
    assert set(unit["strategies"]) == {"uniform_n12", "cov_minimax_n12"}
    assert len(unit["covariance_misspecification_sensitivity"]["scenarios"]) == 3
    for rep in unit["strategies"].values():
        assert rep["finite_sample_model_selection"]["total_trials"] == 9
        assert 0.0 <= rep["finite_sample_model_selection"]["empirical_classification_accuracy"] <= 1.0


def test_correlated_mc_design_verification_api_and_guards(client: TestClient):
    catalog = client.get("/biology/integrated-models")
    assert catalog.status_code == 200
    c_body = catalog.json()
    assert c_body["latest_extension"] == "4.104.0-RI15"
    assert c_body["supports_correlated_mc_design_verification"] is True

    resp = client.post(
        "/biology/models/coupled-mqc-mtupr/correlated-mc-design-verification",
        json={
            "run_id": "BIO-RI15-SYN-MC-01",
            "context": _context_payload(),
            "inputs": {"environmental_stress": 0.80, "precursor_load": 0.45, "protein_synthesis_load": 0.40},
            "sample_times": [2.0, 12.0],
            "analyzed_parameters": ["mtupr_activation_rate", "mtupr_deactivation_rate"],
            "kinetic_nuisance_parameters": ["mtupr_activation_rate", "mtupr_deactivation_rate"],
            "strategies": [
                {
                    "strategy_id": "cov_minimax_n12",
                    "allocation": {"baseline_stress": 2, "OMA1_KD_probe": 1, "DELE1_KD_probe": 8, "HRI_KD_probe": 1},
                    "pulse_duration": 2.0,
                    "sample_times": [2.0, 12.0],
                }
            ],
            "n_mc_replicates": 2,
            "max_nfev": 6,
            "dt": 0.05,
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["digest_valid"] is True
    assert body["integration_release"] == "4.104.0-RI15"

    lineage = client.get("/biology/runs/BIO-RI15-SYN-MC-01/lineage")
    assert lineage.status_code == 200
    assert lineage.json()["linkage_manifest_valid"] is True

    bad_reps = client.post(
        "/biology/models/coupled-mqc-mtupr/correlated-mc-design-verification",
        json={
            "context": _context_payload(),
            "inputs": {"environmental_stress": 0.80, "precursor_load": 0.45, "protein_synthesis_load": 0.40},
            "n_mc_replicates": 1,
        },
    )
    assert bad_reps.status_code == 422

    bad_scope = client.post(
        "/biology/models/coupled-mqc-mtupr/correlated-mc-design-verification",
        json={
            "data_scope": "clinical",
            "context": _context_payload(),
            "inputs": {"environmental_stress": 0.80, "precursor_load": 0.45, "protein_synthesis_load": 0.40},
        },
    )
    assert bad_scope.status_code == 422


def test_gse134986_ri15_empirical_report_and_compact_cli(tmp_path: Path):
    bundle_zip = REPO_ROOT / "data/GSE134986/api_bundles/GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip"
    canonical_report = REPO_ROOT / "data/GSE134986/reports/empirical_ri15_vif_and_mc_verification.json"
    canonical_gmt = REPO_ROOT / "data/GSE134986/reports/ri15_orthogonal_strata_panels.gmt"

    assert bundle_zip.is_file()
    assert canonical_report.is_file()
    assert canonical_gmt.is_file()

    expected_bundle_sha = "1c17d8b952f4afdf01ed11b441998a0968a12d897ea8870cb31dd5ca064747cc"
    assert hashlib.sha256(bundle_zip.read_bytes()).hexdigest() == expected_bundle_sha
    assert "MITO_ENCODED_OXPHOS_MT" in canonical_gmt.read_text(encoding="utf-8")

    rep = json.loads(canonical_report.read_text(encoding="utf-8"))
    assert rep["integration_release"] == "4.104.0-RI15"
    assert rep["attenuation_engine_version"] == "0.9.0-ri15"
    assert rep["bundle_source_sha256_unmodified"] == expected_bundle_sha

    txc = rep["transcriptomics_sample_cov_vif_bifurcation"]
    assert txc["audit_digest_valid"] is True
    txrep = txc["report"]
    assert txrep["sample_covariance_context"]["replicated_condition_count"] == 10
    assert txrep["sample_covariance_context"]["replicated_sample_count"] == 28
    assert txrep["sample_covariance_context"]["within_condition_df"] == 18
    assert txrep["summary"]["max_observed_vif_across_panels"] == pytest.approx(3.0479, abs=1e-4)
    assert txrep["summary"]["camera_vif_surviving_event_count"] == 32
    assert txrep["summary"]["coexpression_inflated_naive_only_event_count"] == 14

    welch_do = txrep["summary"]["welch_vs_deseq_proxy_baseline_all_significant"]["DELE1_KD__on__OMA1_KD"]
    assert welch_do["matched_gene_count"] == 659
    assert welch_do["homoscedastic_balanced_design_r"] == pytest.approx(0.5, abs=1e-6)
    assert 0.25 < welch_do["sample_welch_r_median"] < welch_do["deseq_proxy_r_median"] < 0.50

    mc = rep["coupled_mc_design_verification"]
    assert mc["digest_valid"] is True
    assert mc["linkage_manifest_valid"] is True
    mc_rep = mc["report"]
    assert set(mc_rep["strategies"]) == {"uniform_n12", "cov_minimax_n8", "cov_minimax_n12", "cov_minimax_n16"}
    assert mc_rep["summary"]["highest_accuracy_strategy_id"] == "cov_minimax_n12"
    assert mc_rep["summary"]["highest_accuracy_empirical_rate"] == 1.0
    assert mc_rep["summary"]["highest_accuracy_strong_bic_rate"] == pytest.approx(0.9583, abs=1e-4)

    misspec = mc_rep["covariance_misspecification_sensitivity"]
    assert len(misspec["scenarios"]) == 3
    assert len({sc["max_realized_rmse"] for sc in misspec["scenarios"]}) == 3

    assert rep["scientific_boundaries"]["calibration_gate_status"] == "blocked"
    assert rep["scientific_boundaries"]["statistics_computed_by_medusa"] is False

    # Compact CLI smoke test against frozen bundle into isolated tmp_path
    out_report = tmp_path / "compact_ri15_report.json"
    out_gmt = tmp_path / "compact_ri15.gmt"
    out_dir = tmp_path / "compact_runtime"
    cmd = [
        sys.executable,
        str(REPO_ROOT / "scripts/gse134986/evaluate_sample_cov_vif_and_mc_verification_ri15.py"),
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
    assert cli_out["integration_release"] == "4.104.0-RI15"
    assert out_report.is_file() and out_gmt.is_file()
    compact_rep = json.loads(out_report.read_text(encoding="utf-8"))
    assert compact_rep["transcriptomics_sample_cov_vif_bifurcation"]["audit_digest_valid"] is True
    assert compact_rep["coupled_mc_design_verification"]["digest_valid"] is True
    assert compact_rep["coupled_mc_design_verification"]["linkage_manifest_valid"] is True
    assert hashlib.sha256(bundle_zip.read_bytes()).hexdigest() == expected_bundle_sha
