"""Unit, API, correlated/disjoint York EIV, compact washout Pareto, and heteroscedastic GLS tests for V4.102.0-RI13."""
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

from medusa.biology.integrated.coupled import (
    CoupledInitialState,
    CoupledInputs,
    CoupledParameters,
)
from medusa.biology.integrated.heteroscedastic_washout_design import (
    COMPACT_WASHOUT_PARETO_SCHEMA,
    DEFAULT_MINIMAL_WASHOUT_ASSAYS,
    HETEROSCEDASTIC_GLS_SCHEMA,
    evaluate_compact_washout_pareto_frontier,
    evaluate_heteroscedastic_gls_reallocation,
)
from medusa.transcriptomics.attenuation import (
    ATTENUATION_ENGINE_VERSION,
    _york_affine_fit,
    _york_origin_fit,
    evaluate_correlated_disjoint_eiv_audit,
)
from medusa.transcriptomics.pipeline import SIGNATURES

ROOT = Path(__file__).resolve().parents[1]


def _context() -> dict[str, str]:
    return {
        "species": "Homo sapiens",
        "tissue": "HEK293T synthetic cell culture",
        "cell_type": "HEK293T",
        "model_system": "synthetic_in_silico",
        "condition": "RI13 correlated/disjoint EIV, compact washout Pareto and heteroscedastic GLS test",
    }


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_york_correlated_errors_unmasking_symmetry_and_validation():
    rng = np.random.default_rng(1301)
    n = 90
    x_true = np.linspace(-2.5, 2.5, n)
    sb = 0.28
    s_ind = 0.12
    het_sd = 0.20
    sx = np.full(n, float(np.hypot(sb, s_ind)), dtype=float)
    sy = np.full(n, float(np.hypot(sb, s_ind)), dtype=float)
    r_vec = np.full(n, float((sb ** 2) / (sx[0] * sy[0])), dtype=float)

    c_err = rng.normal(0.0, sb, size=n)
    x_obs = x_true + c_err + rng.normal(0.0, s_ind, size=n)
    y_obs = -0.18 + 1.15 * x_true + c_err + rng.normal(0.0, s_ind, size=n) + rng.normal(0.0, het_sd, size=n)

    uncorr = _york_affine_fit(x_obs, y_obs, sx, sy)
    corr = _york_affine_fit(x_obs, y_obs, sx, sy, r=r_vec)
    corr_rev = _york_affine_fit(y_obs, x_obs, sy, sx, r=r_vec)
    orig_uncorr = _york_origin_fit(x_obs, y_obs, sx, sy)
    orig_corr = _york_origin_fit(x_obs, y_obs, sx, sy, r=r_vec)

    assert uncorr["i2_percent"] < 5.0
    assert corr["i2_percent"] >= 35.0
    assert corr["cochran_q"] > uncorr["cochran_q"]
    assert orig_corr["i2_percent"] > orig_uncorr["i2_percent"]
    assert abs(corr["slope"] - 1.15) < 0.12
    assert abs(corr["intercept"] - (-0.18)) < 0.08
    # Reciprocal symmetry of exact York (2004) correlated MLE
    assert abs(corr["slope"] * corr_rev["slope"] - 1.0) < 1e-4
    assert abs(corr_rev["intercept"] + corr["intercept"] / corr["slope"]) < 1e-4

    with pytest.raises(ValueError, match="length matching"):
        _york_affine_fit(x_obs, y_obs, sx, sy, r=np.zeros(n - 1))
    with pytest.raises(ValueError, match="strictly in"):
        _york_origin_fit(x_obs, y_obs, sx, sy, r=np.ones(n))


def test_correlated_disjoint_eiv_unit_and_api(
    client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("MEDUSA_TRANSCRIPTOMICS_STORAGE", str(tmp_path / "tx_storage_ri13_cd"))

    tx_status = client.get("/biology/transcriptomics")
    assert tx_status.status_code == 200
    t_body = tx_status.json()
    assert t_body["latest_extension"] == "4.104.0-RI15"
    assert ATTENUATION_ENGINE_VERSION == "0.9.0-ri15"
    assert t_body["supports_correlated_disjoint_scaling_audit"] is True

    rng = np.random.default_rng(1302)
    genes = [
        {"gene_id": "ENSG00000162772", "gene_symbol": "ATF3"},
        {"gene_id": "ENSG00000070669", "gene_symbol": "ASNS"},
        {"gene_id": "ENSG00000151012", "gene_symbol": "SLC7A11"},
        {"gene_id": "ENSG00000130766", "gene_symbol": "SESN2"},
        *[
            {"gene_id": f"ENSG00000930{idx:03d}", "gene_symbol": f"BG{idx:03d}"}
            for idx in range(1, 57)
        ],
    ]
    n_genes = len(genes)

    samples = [
        {"sample_id": "C_U_1", "condition": "CONTROL__UNTREATED", "biological_replicate_id": "R1"},
        {"sample_id": "C_U_2", "condition": "CONTROL__UNTREATED", "biological_replicate_id": "R2"},
        {"sample_id": "C_U_3", "condition": "CONTROL__UNTREATED", "biological_replicate_id": "R3"},
        {"sample_id": "C_O_1", "condition": "CONTROL__OLIGOMYCIN", "biological_replicate_id": "R4"},
        {"sample_id": "C_O_2", "condition": "CONTROL__OLIGOMYCIN", "biological_replicate_id": "R5"},
        {"sample_id": "C_O_3", "condition": "CONTROL__OLIGOMYCIN", "biological_replicate_id": "R6"},
        {"sample_id": "A_U_1", "condition": "ARM_A__UNTREATED", "biological_replicate_id": "R7"},
        {"sample_id": "A_U_2", "condition": "ARM_A__UNTREATED", "biological_replicate_id": "R8"},
        {"sample_id": "A_U_3", "condition": "ARM_A__UNTREATED", "biological_replicate_id": "R9"},
        {"sample_id": "A_O_1", "condition": "ARM_A__OLIGOMYCIN", "biological_replicate_id": "R10"},
        {"sample_id": "A_O_2", "condition": "ARM_A__OLIGOMYCIN", "biological_replicate_id": "R11"},
        {"sample_id": "A_O_3", "condition": "ARM_A__OLIGOMYCIN", "biological_replicate_id": "R12"},
        {"sample_id": "B_U_1", "condition": "ARM_B__UNTREATED", "biological_replicate_id": "R13"},
        {"sample_id": "B_U_2", "condition": "ARM_B__UNTREATED", "biological_replicate_id": "R14"},
        {"sample_id": "B_U_3", "condition": "ARM_B__UNTREATED", "biological_replicate_id": "R15"},
        {"sample_id": "B_O_1", "condition": "ARM_B__OLIGOMYCIN", "biological_replicate_id": "R16"},
        {"sample_id": "B_O_2", "condition": "ARM_B__OLIGOMYCIN", "biological_replicate_id": "R17"},
        {"sample_id": "B_O_3", "condition": "ARM_B__OLIGOMYCIN", "biological_replicate_id": "R18"},
    ]

    matrix: dict[str, list[float]] = {}
    for cond_prefix in ("C_U", "C_O", "A_O", "B_U", "B_O"):
        for rep_idx, offset in enumerate((-0.09, 0.0, 0.09), start=1):
            matrix[f"{cond_prefix}_{rep_idx}"] = [
                8.5 + offset * (1.0 if g_idx % 2 == 0 else -1.0) for g_idx in range(n_genes)
            ]

    # Single-replicate leverage driver in ARM_A__UNTREATED (A_U_3)
    matrix["A_U_1"] = [8.48 + (-0.03 if g_idx % 2 == 0 else 0.03) for g_idx in range(n_genes)]
    matrix["A_U_2"] = [8.52 + (0.03 if g_idx % 2 == 0 else -0.03) for g_idx in range(n_genes)]
    matrix["A_U_3"] = [
        8.5 - 6.0 if (10 <= g_idx < 14) else (8.5 + 0.55 * (1.0 if g_idx % 3 == 0 else -1.0))
        for g_idx in range(n_genes)
    ]

    sb = 0.28
    s_ind = 0.12
    sx_val = float(np.hypot(sb, s_ind))
    rows_base, rows_inter_a, rows_inter_b, rows_pert_a, rows_pert_b = [], [], [], [], []
    for idx, g in enumerate(genes):
        gid = g["gene_id"]
        gsym = g["gene_symbol"]
        b_true = (0.7 + 0.05 * (idx // 2)) if (idx % 2 == 0) else -(0.7 + 0.05 * (idx // 2))
        c_err = float(rng.normal(0.0, sb))
        b_obs = b_true - c_err + float(rng.normal(0.0, 0.05))
        x_true = -0.85 * b_true
        y_true = -0.14 + 1.10 * x_true + float(rng.normal(0.0, 0.21))
        x_obs = x_true + c_err + float(rng.normal(0.0, s_ind))
        y_obs = y_true + c_err + float(rng.normal(0.0, s_ind))

        rows_base.append({"gene_id": gid, "gene_symbol": gsym, "log2FoldChange": b_obs, "lfcSE": sb, "padj": 0.001})
        rows_inter_a.append({"gene_id": gid, "gene_symbol": gsym, "log2FoldChange": x_obs, "lfcSE": sx_val, "padj": 0.001})
        rows_inter_b.append({"gene_id": gid, "gene_symbol": gsym, "log2FoldChange": y_obs, "lfcSE": sx_val, "padj": 0.001})

        pa_obs = 0.005 + 0.08 * b_true + float(rng.normal(0.0, 0.05))
        pb_obs = -0.25 + 0.06 * b_true + float(rng.normal(0.0, 0.14))
        rows_pert_a.append({"gene_id": gid, "gene_symbol": gsym, "log2FoldChange": pa_obs, "lfcSE": 0.08, "padj": 0.25})
        rows_pert_b.append({"gene_id": gid, "gene_symbol": gsym, "log2FoldChange": pb_obs, "lfcSE": 0.08, "padj": 0.01})

    diff_report = {
        "rows_by_contrast": {
            "base": rows_base,
            "inter_a": rows_inter_a,
            "inter_b": rows_inter_b,
            "pert_a": rows_pert_a,
            "pert_b": rows_pert_b,
        }
    }
    arms = [
        {"arm_id": "ARM_A", "perturbed_contrast_id": "pert_a", "interaction_contrast_id": "inter_a"},
        {"arm_id": "ARM_B", "perturbed_contrast_id": "pert_b", "interaction_contrast_id": "inter_b"},
    ]

    unit = evaluate_correlated_disjoint_eiv_audit(
        differential_report=diff_report,
        baseline_contrast_id="base",
        arms=arms,
        samples=samples,
        genes=genes,
        matrix=matrix,
        data_level="log2_normalized",
        reference_condition="CONTROL__UNTREATED",
        auto_omit_leverage_drivers=True,
        gene_panels=SIGNATURES,
    )
    assert unit["schema"] == "medusa.transcriptomics.correlated_disjoint_scaling_audit.v1"
    assert unit["engine_version"] == "0.9.0-ri15" == ATTENUATION_ENGINE_VERSION
    assert unit["calibration_gate"]["status"] == "blocked"
    assert unit["calibration_gate"]["eligible_for_parameter_calibration"] is False
    assert all(v is False for v in unit["scientific_scope"].values())

    loso = unit["loso_matrix_sensitivity"]
    assert loso["status"] == "computed"
    assert loso["auto_detected_leverage_drivers"] == ["A_U_3"]
    assert loso["condition_full_vs_loso"]["ARM_A__UNTREATED"]["variance_reduction_fraction"] >= 0.70

    all_sig = unit["partitions"]["baseline_all_significant"]
    pair_ba = all_sig["correlated_interaction_eiv"]["ARM_B__on__ARM_A"]
    assert pair_ba["uncorrelated_eiv"]["affine_i2_percent"] < 15.0
    assert pair_ba["correlated_shared_control_eiv"]["affine_i2_percent"] >= 25.0
    assert pair_ba["masking_resolved_by_correlation"] is True

    sym_chk = all_sig["reciprocal_symmetry_checks"]["ARM_A__ARM_B"]
    assert abs(sym_chk["correlated_affine_slope_product"] - 1.0) < 1e-4
    assert abs(sym_chk["correlated_affine_intercept_consistency_diff"]) < 1e-4

    disj_a = all_sig["disjoint_perturbed_vs_baseline"]["ARM_A"]
    disj_b = all_sig["disjoint_perturbed_vs_baseline"]["ARM_B"]
    assert disj_a["shared_sample_overlap"] == 0
    assert disj_b["shared_sample_overlap"] == 0
    assert disj_b["disjoint_classification"] == "complete_stress_block_with_constitutive_offset"
    assert len(unit["summary"]["i2_unmasked_by_shared_control_correlation"]) >= 2

    # FastAPI end-to-end test
    assert client.post(
        "/datasets",
        json={
            "dataset_id": "DS-RI13-CD",
            "name": "Synthetic RI13 Correlated/Disjoint Dataset",
            "version": "1.0",
            "source_type": "synthetic",
            "access_status": "approved",
            "authorization_reference": "SYNTH-RI13-CD",
            "license_reference": "CC0-SYNTHETIC",
            "protocol_code": "MEDUSA-RI13-CD-TEST",
        },
    ).status_code == 201

    sm_buf = io.StringIO()
    sm_w = csv.writer(sm_buf)
    sm_w.writerow(["sample_id", "condition", "biological_replicate_id"])
    for s in samples:
        sm_w.writerow([s["sample_id"], s["condition"], s["biological_replicate_id"]])

    em_buf = io.StringIO()
    em_w = csv.writer(em_buf)
    em_w.writerow(["gene_id", "gene_symbol", *[s["sample_id"] for s in samples]])
    for g_idx, g in enumerate(genes):
        em_w.writerow([g["gene_id"], g["gene_symbol"], *[str(matrix[s["sample_id"]][g_idx]) for s in samples]])

    de_buf = io.StringIO()
    de_w = csv.DictWriter(
        de_buf,
        fieldnames=["gene_id", "gene_symbol", "contrast_id", "baseMean", "log2FoldChange", "lfcSE", "pvalue", "padj"],
    )
    de_w.writeheader()
    for cid, rlist in diff_report["rows_by_contrast"].items():
        for row in rlist:
            de_w.writerow({
                "gene_id": row["gene_id"],
                "gene_symbol": row["gene_symbol"],
                "contrast_id": cid,
                "baseMean": 100.0,
                "log2FoldChange": row["log2FoldChange"],
                "lfcSE": row["lfcSE"],
                "pvalue": 1e-4,
                "padj": row["padj"],
            })

    meta = {
        "analysis_id": "TX-RI13-CD-001",
        "dataset_id": "DS-RI13-CD",
        "study_accession": "SYNTH-RI13-CD",
        "organism": "Homo sapiens",
        "tissue": "HEK293T synthetic",
        "assay": "RNA-seq",
        "data_level": "log2_normalized",
        "normalization_method": "DESeq2",
        "differential_method": "DESeq2",
        "differential_method_version": "1.20.0",
        "differential_design_formula": "~ perturbation * condition",
        "multiple_testing_method": "Benjamini-Hochberg",
        "fdr_threshold": 0.05,
        "absolute_log2_fold_change_threshold": 0.0,
        "reference_condition": "CONTROL__UNTREATED",
        "contrasts": [
            {"contrast_id": "base", "numerator_condition": "CONTROL__OLIGOMYCIN", "denominator_condition": "CONTROL__UNTREATED", "question": "baseline"},
            {"contrast_id": "inter_a", "numerator_condition": "ARM_A__OLIGOMYCIN", "denominator_condition": "CONTROL__OLIGOMYCIN", "question": "inter_a"},
            {"contrast_id": "inter_b", "numerator_condition": "ARM_B__OLIGOMYCIN", "denominator_condition": "CONTROL__OLIGOMYCIN", "question": "inter_b"},
            {"contrast_id": "pert_a", "numerator_condition": "ARM_A__OLIGOMYCIN", "denominator_condition": "ARM_A__UNTREATED", "question": "pert_a"},
            {"contrast_id": "pert_b", "numerator_condition": "ARM_B__OLIGOMYCIN", "denominator_condition": "ARM_B__UNTREATED", "question": "pert_b"},
        ],
    }
    up_cd_resp = client.post(
        "/biology/transcriptomics/analyses",
        data={"metadata_json": json.dumps(meta)},
        files={
            "sample_manifest_file": ("sample_manifest.csv", sm_buf.getvalue().encode("utf-8"), "text/csv"),
            "expression_matrix_file": ("expression_matrix.csv", em_buf.getvalue().encode("utf-8"), "text/csv"),
            "differential_results_file": ("differential_results.csv", de_buf.getvalue().encode("utf-8"), "text/csv"),
        },
    )
    assert up_cd_resp.status_code == 201, up_cd_resp.text

    resp = client.post(
        "/biology/transcriptomics/correlated-disjoint-scaling",
        json={
            "audit_id": "TXD-SYNTH-RI13",
            "analysis_id": "TX-RI13-CD-001",
            "baseline_contrast_id": "base",
            "arms": arms,
            "reference_condition": "CONTROL__UNTREATED",
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["audit_id"] == "TXD-SYNTH-RI13"
    assert body["audit_digest_valid"] is True
    assert body["report"]["correlated_disjoint_scaling"]["loso_matrix_sensitivity"]["auto_detected_leverage_drivers"] == ["A_U_3"]

    get_body = client.get("/biology/transcriptomics/audits/TXD-SYNTH-RI13").json()
    assert get_body["audit_digest_valid"] is True
    assert get_body["audit_digest"] == body["audit_digest"]

    # Auto TXD- prefix check + duplicate 409 + validation 422
    auto_resp = client.post(
        "/biology/transcriptomics/correlated-disjoint-scaling",
        json={"analysis_id": "TX-RI13-CD-001", "baseline_contrast_id": "base", "arms": arms},
    )
    assert auto_resp.status_code == 201
    assert auto_resp.json()["audit_id"].startswith("TXD-")

    assert client.post(
        "/biology/transcriptomics/correlated-disjoint-scaling",
        json={"audit_id": "TXD-SYNTH-RI13", "analysis_id": "TX-RI13-CD-001", "baseline_contrast_id": "base", "arms": arms},
    ).status_code == 409

    assert client.post(
        "/biology/transcriptomics/correlated-disjoint-scaling",
        json={"analysis_id": "TX-RI13-CD-001", "baseline_contrast_id": "missing_contrast", "arms": arms},
    ).status_code == 422


def test_compact_washout_pareto_and_heteroscedastic_gls_unit_and_api(client: TestClient):
    bio_status = client.get("/biology/integrated-models")
    assert bio_status.status_code == 200
    b_body = bio_status.json()
    assert b_body["latest_extension"] == "4.104.0-RI15"
    assert b_body["supports_compact_washout_pareto"] is True
    assert b_body["supports_heteroscedastic_washout_gls"] is True

    init = CoupledInitialState()
    params = CoupledParameters()
    inputs = CoupledInputs(environmental_stress=0.80, precursor_load=0.45, protein_synthesis_load=0.40)

    pareto_unit = evaluate_compact_washout_pareto_frontier(
        initial=init,
        parameters=params,
        inputs=inputs,
        schedule_ids=(
            "sustained_k3_ri11_288",
            "washout_k3_full_288",
            "washout_k3_compact_192",
            "washout_k3_single_dose_96",
        ),
        max_nfev=8,
        dt=0.05,
    )
    assert pareto_unit["schema"] == COMPACT_WASHOUT_PARETO_SCHEMA
    assert pareto_unit["integration_release"] == "4.102.0-RI13"
    assert pareto_unit["calibration_gate"]["status"] == "blocked"
    assert all(v is False for v in pareto_unit["scientific_scope"].values())

    p_sum = pareto_unit["summary"]
    assert p_sum["unique_k_le_3_full_11_subsets"] == [list(DEFAULT_MINIMAL_WASHOUT_ASSAYS)]
    assert p_sum["minimum_11_of_11_pareto_schedule"] == "washout_k3_single_dose_96"
    assert p_sum["minimum_11_of_11_and_strong_discrimination_schedule"] == "washout_k3_compact_192"
    assert p_sum["minimum_strong_11_observation_count"] == 192
    assert p_sum["sustained_dominated_by_equal_budget_washout"] is True
    assert "sustained_k3_ri11_288" not in p_sum["pareto_optimal_schedule_ids"]
    assert "washout_k3_compact_192" in p_sum["pareto_optimal_schedule_ids"]

    gls_unit = evaluate_heteroscedastic_gls_reallocation(
        initial=init,
        parameters=params,
        inputs=inputs,
        max_nfev=8,
        dt=0.05,
    )
    assert gls_unit["schema"] == HETEROSCEDASTIC_GLS_SCHEMA
    assert gls_unit["integration_release"] == "4.102.0-RI13"
    assert gls_unit["calibration_gate"]["status"] == "blocked"
    assert all(v is False for v in gls_unit["scientific_scope"].values())

    g_sum = gls_unit["summary"]
    assert g_sum["scalar_observation_count"] == 192
    assert g_sum["worst_naive_se_underestimation_pct"] >= 50.0
    assert g_sum["max_gls_se_reduction_vs_sandwich_pct"] >= 5.0
    assert g_sum["neyman_heteroscedastic_min_pairwise_kl"] < g_sum["uniform_heteroscedastic_min_pairwise_kl"]
    assert g_sum["minimax_heteroscedastic_min_pairwise_kl"] > g_sum["uniform_heteroscedastic_min_pairwise_kl"]
    assert g_sum["minimax_kl_gain_over_uniform_pct"] >= 20.0
    assert g_sum["minimax_joint_11_of_11_preserved"] is True

    with pytest.raises(ValueError, match="Unknown arm_variance_ratios"):
        evaluate_heteroscedastic_gls_reallocation(
            initial=init,
            parameters=params,
            inputs=inputs,
            arm_variance_ratios={"NON_EXISTENT_ARM": 2.0},
            max_nfev=8,
        )

    # FastAPI endpoints: compact-washout-pareto & heteroscedastic-gls-reallocation
    pareto_resp = client.post(
        "/biology/models/coupled-mqc-mtupr/compact-washout-pareto",
        json={
            "run_id": "BIO-RI13-PARETO-001",
            "data_scope": "synthetic_only",
            "context": _context(),
            "inputs": {"environmental_stress": 0.80, "precursor_load": 0.45, "protein_synthesis_load": 0.40},
            "schedule_ids": ["sustained_k3_ri11_288", "washout_k3_compact_192"],
            "max_nfev": 8,
        },
    )
    assert pareto_resp.status_code == 201, pareto_resp.text
    p_api = pareto_resp.json()
    assert p_api["integration_release"] == "4.102.0-RI13"
    assert p_api["digest_valid"] is True
    assert p_api["compact_washout_pareto"]["summary"]["minimum_11_of_11_and_strong_discrimination_schedule"] == "washout_k3_compact_192"
    assert client.get("/biology/runs/BIO-RI13-PARETO-001/lineage").status_code == 200

    gls_resp = client.post(
        "/biology/models/coupled-mqc-mtupr/heteroscedastic-gls-reallocation",
        json={
            "run_id": "BIO-RI13-GLS-001",
            "data_scope": "synthetic_only",
            "context": _context(),
            "inputs": {"environmental_stress": 0.80, "precursor_load": 0.45, "protein_synthesis_load": 0.40},
            "arm_variance_ratios": {
                "baseline_stress": 1.0,
                "OMA1_KD_probe": 1.16,
                "DELE1_KD_probe": 3.28,
                "HRI_KD_probe": 1.80,
            },
            "max_nfev": 8,
        },
    )
    assert gls_resp.status_code == 201, gls_resp.text
    g_api = gls_resp.json()
    assert g_api["integration_release"] == "4.102.0-RI13"
    assert g_api["digest_valid"] is True
    assert g_api["heteroscedastic_gls_reallocation"]["summary"]["minimax_joint_11_of_11_preserved"] is True
    assert client.get("/biology/runs/BIO-RI13-GLS-001/lineage").status_code == 200

    # Validation guardrail on FastAPI -> 422
    assert client.post(
        "/biology/models/coupled-mqc-mtupr/heteroscedastic-gls-reallocation",
        json={
            "data_scope": "synthetic_only",
            "context": _context(),
            "arm_variance_ratios": {"UNKNOWN_ARM": 2.5},
        },
    ).status_code == 422


def test_gse134986_ri13_live_campaign_and_guardrails(tmp_path: Path):
    work = ROOT / "data" / "GSE134986"
    bundle_zip = work / "api_bundles" / "GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip"
    if not bundle_zip.is_file():
        pytest.skip("Local GSE134986 multi-contrast RI5 bundle not present")

    sha_before = _sha256_file(bundle_zip)
    out_dir = tmp_path / "ri13_live_runtime"
    report_path = tmp_path / "empirical_ri13_correlated_eiv_and_gls_washout.json"
    gmt_path = tmp_path / "ri13_orthogonal_strata_panels.gmt"

    proc = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "gse134986" / "workflow.py"),
            "--workdir",
            str(work),
            "correlated-gls-washout-audit",
            "--mode",
            "historical-strict",
            "--output-dir",
            str(out_dir),
            "--report",
            str(report_path),
            "--gmt-out",
            str(gmt_path),
            "--schedule-ids",
            "sustained_k3_ri11_288",
            "washout_k3_compact_192",
            "--max-nfev",
            "8",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    summary_stdout = json.loads(proc.stdout)
    assert summary_stdout["integration_release"] == "4.102.0-RI13"
    assert summary_stdout["i2_unmasked_count"] >= 20
    assert summary_stdout["disjoint_offset_blocks_count"] >= 8
    assert summary_stdout["minimum_11_of_11_and_strong_discrimination_schedule"] == "washout_k3_compact_192"
    assert summary_stdout["minimax_kl_gain_over_uniform_pct"] >= 25.0
    assert _sha256_file(bundle_zip) == sha_before

    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["schema"] == "medusa.gse134986.correlated_eiv_and_gls_washout_audit.v1"
    assert report["bundle_source_sha256_unmodified"] == sha_before
    assert report["transcriptomics_correlated_disjoint_scaling"]["audit_digest_valid"] is True
    assert report["coupled_compact_washout_pareto"]["digest_valid"] is True
    assert report["coupled_heteroscedastic_gls_reallocation"]["digest_valid"] is True

    loso = report["transcriptomics_correlated_disjoint_scaling"]["report"]["loso_matrix_sensitivity"]
    assert loso["auto_detected_leverage_drivers"] == ["GSM3983157", "GSM3983162"]
    assert all(
        report["scientific_boundaries"][k] is val
        for k, val in {
            "statistics_computed_by_medusa": False,
            "parameter_calibration_performed": False,
            "mechanistic_validation_claimed": False,
            "clinical_use_authorized": False,
            "simulated_outputs_are_not_measurements": True,
        }.items()
    )

    # Verify full generated empirical RI13 report when present on disk
    canonical_report = work / "reports" / "empirical_ri13_correlated_eiv_and_gls_washout.json"
    if canonical_report.is_file():
        full_rep = json.loads(canonical_report.read_text(encoding="utf-8"))
        assert full_rep["integration_release"] == "4.102.0-RI13"
        assert full_rep["coupled_compact_washout_pareto"]["report"]["summary"]["minimum_11_of_11_pareto_schedule"] == "washout_k3_single_dose_96"
        assert full_rep["coupled_compact_washout_pareto"]["report"]["summary"]["minimum_11_of_11_and_strong_discrimination_schedule"] == "washout_k3_compact_192"
        assert full_rep["coupled_heteroscedastic_gls_reallocation"]["report"]["summary"]["minimax_kl_gain_over_uniform_pct"] >= 35.0
