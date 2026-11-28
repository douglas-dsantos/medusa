"""Unit, API, LOSO replicate leverage, orthogonal affine EIV scaling, and washout-recovery design tests for V4.101.0-RI12."""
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
from medusa.biology.integrated.washout_recovery_design import (
    WASHOUT_DISCRIMINATION_SCHEMA,
    WASHOUT_FRONTIER_SCHEMA,
    evaluate_washout_hypothesis_discrimination,
    evaluate_washout_recovery_frontier,
)
from medusa.transcriptomics.attenuation import (
    ATTENUATION_ENGINE_VERSION,
    evaluate_replicate_dispersion_leverage,
    evaluate_selection_free_affine_scaling,
)
from medusa.transcriptomics.pipeline import SIGNATURES

ROOT = Path(__file__).resolve().parents[1]


def _context() -> dict[str, str]:
    return {
        "species": "Homo sapiens",
        "tissue": "HEK293T synthetic cell culture",
        "cell_type": "HEK293T",
        "model_system": "synthetic_in_silico",
        "condition": "RI12 washout-recovery identifiability and hypothesis discrimination test",
    }


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_replicate_dispersion_leverage_unit_and_api(
    client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("MEDUSA_TRANSCRIPTOMICS_STORAGE", str(tmp_path / "tx_storage_ri12_lev"))

    tx_status = client.get("/biology/transcriptomics")
    assert tx_status.status_code == 200
    t_body = tx_status.json()
    assert t_body["latest_extension"] == "4.104.0-RI15"
    assert t_body["supports_replicate_leverage_audit"] is True
    assert t_body["supports_selection_free_affine_scaling_audit"] is True

    genes = [
        {"gene_id": "ENSG00000162772", "gene_symbol": "ATF3"},
        {"gene_id": "ENSG00000070669", "gene_symbol": "ASNS"},
        {"gene_id": "ENSG00000151012", "gene_symbol": "SLC7A11"},
        {"gene_id": "ENSG00000130766", "gene_symbol": "SESN2"},
        *[
            {"gene_id": f"ENSG00000920{idx:03d}", "gene_symbol": f"BG{idx:02d}"}
            for idx in range(1, 17)
        ],
    ]
    samples = [
        {"sample_id": "C_1", "condition": "CONTROL__UNTREATED", "biological_replicate_id": "R1"},
        {"sample_id": "C_2", "condition": "CONTROL__UNTREATED", "biological_replicate_id": "R2"},
        {"sample_id": "C_3", "condition": "CONTROL__UNTREATED", "biological_replicate_id": "R3"},
        {"sample_id": "D_1", "condition": "DELE1_KD__UNTREATED", "biological_replicate_id": "R4"},
        {"sample_id": "D_2", "condition": "DELE1_KD__UNTREATED", "biological_replicate_id": "R5"},
        {"sample_id": "D_3", "condition": "DELE1_KD__UNTREATED", "biological_replicate_id": "R6"},
        {"sample_id": "F_1", "condition": "DIFFUSE_HET__COND", "biological_replicate_id": "R7"},
        {"sample_id": "F_2", "condition": "DIFFUSE_HET__COND", "biological_replicate_id": "R8"},
        {"sample_id": "F_3", "condition": "DIFFUSE_HET__COND", "biological_replicate_id": "R9"},
        {"sample_id": "T_1", "condition": "TWO_REP__COND", "biological_replicate_id": "R10"},
        {"sample_id": "T_2", "condition": "TWO_REP__COND", "biological_replicate_id": "R11"},
    ]
    matrix: dict[str, list[float]] = {}
    base_offsets = {0: -0.09, 1: 0.0, 2: 0.09}
    for rep_idx, sid in enumerate(["C_1", "C_2", "C_3"]):
        matrix[sid] = [8.5 + base_offsets[rep_idx] * ((g_idx % 2) * 2 - 1) for g_idx in range(len(genes))]

    # DELE1_KD__UNTREATED: first 4 genes share concordant -0.66 shift across all 3 replicates,
    # while D_3 carries inflated global replicate variance + 3 extreme dropouts on BG01-BG03.
    d1, d2, d3 = [], [], []
    for g_idx in range(len(genes)):
        if g_idx < 4:
            d1.append(8.5 - 0.68)
            d2.append(8.5 - 0.64)
            d3.append(8.5 - 0.66)
        elif g_idx < 7:
            d1.append(8.5 - 0.04)
            d2.append(8.5 + 0.04)
            d3.append(8.5 - 6.5)
        else:
            step = 0.05 if (g_idx % 2 == 0) else -0.05
            d1.append(8.5 - step)
            d2.append(8.5 + step)
            d3.append(8.5 + 0.52 * (-1 if g_idx % 3 == 0 else 1))
    matrix["D_1"], matrix["D_2"], matrix["D_3"] = d1, d2, d3

    # DIFFUSE_HET__COND: elevated dispersion spread across all 3 replicates (no single-rep collapse).
    for rep_idx, sid in enumerate(["F_1", "F_2", "F_3"]):
        scale = [-0.36, 0.02, 0.34][rep_idx]
        matrix[sid] = [8.5 + scale * (1.0 if g_idx % 2 == 0 else -1.0) for g_idx in range(len(genes))]

    matrix["T_1"] = [8.4 for _ in genes]
    matrix["T_2"] = [8.6 for _ in genes]

    unit_report = evaluate_replicate_dispersion_leverage(
        samples=samples,
        genes=genes,
        matrix=matrix,
        data_level="log2_normalized",
        reference_condition="CONTROL__UNTREATED",
        min_global_mean=5.0,
        heteroscedastic_variance_ratio_threshold=1.5,
        extreme_deviation_log2_threshold=4.0,
        gene_panels=SIGNATURES,
    )
    assert unit_report["schema"] == "medusa.transcriptomics.replicate_leverage_audit.v1"
    assert unit_report["engine_version"] == ATTENUATION_ENGINE_VERSION == "0.9.0-ri15"
    assert unit_report["calibration_gate"]["status"] == "blocked"
    assert all(val is False for val in unit_report["scientific_scope"].values())

    d_cond = unit_report["conditions"]["DELE1_KD__UNTREATED"]
    assert d_cond["dispersion_leverage_class"] == "single_replicate_dispersion_driver"
    assert d_cond["dominant_leverage_sample"]["omitted_sample_id"] == "D_3"
    assert d_cond["dominant_leverage_sample"]["extreme_deviation_gene_count"] == 3
    assert d_cond["dominant_leverage_sample"]["variance_reduction_fraction"] >= 0.75

    f_cond = unit_report["conditions"]["DIFFUSE_HET__COND"]
    assert f_cond["dispersion_leverage_class"] == "multi_replicate_diffuse_heteroscedasticity"
    assert unit_report["conditions"]["TWO_REP__COND"]["leverage_status"] == "insufficient_replicates_for_loso"

    isr_panel = unit_report["panel_replicate_concordance"]["ISR_ATF4_RESPONSE_CANDIDATE"]["conditions"]["DELE1_KD__UNTREATED"]
    assert isr_panel["all_replicates_same_sign"] is True
    assert isr_panel["concordant_basal_shift"] is True
    assert abs(isr_panel["condition_mean_shift"] - (-0.66)) < 0.03

    # Upload expression-only analysis to FastAPI & verify endpoints
    assert client.post(
        "/datasets",
        json={
            "dataset_id": "DS-RI12-LEV",
            "name": "Synthetic RI12 Leverage Dataset",
            "version": "1.0",
            "source_type": "synthetic",
            "access_status": "approved",
            "authorization_reference": "SYNTH-RI12-LEV",
            "license_reference": "CC0-SYNTHETIC",
            "protocol_code": "MEDUSA-RI12-LEV-TEST",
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

    meta = {
        "analysis_id": "TX-RI12-LEV-EXPR",
        "dataset_id": "DS-RI12-LEV",
        "study_accession": "SYNTH-RI12-LEV",
        "organism": "Homo sapiens",
        "tissue": "HEK293T synthetic",
        "assay": "RNA-seq",
        "data_level": "log2_normalized",
        "normalization_method": "DESeq2",
        "reference_condition": "CONTROL__UNTREATED",
        "contrasts": [],
    }
    assert client.post(
        "/biology/transcriptomics/analyses",
        data={"metadata_json": json.dumps(meta)},
        files={
            "sample_manifest_file": ("sample_manifest.csv", sm_buf.getvalue().encode("utf-8"), "text/csv"),
            "expression_matrix_file": ("expression_matrix.csv", em_buf.getvalue().encode("utf-8"), "text/csv"),
        },
    ).status_code == 201

    lev_resp = client.post(
        "/biology/transcriptomics/replicate-leverage",
        json={
            "audit_id": "TXL-RI12-SYNTH-001",
            "analysis_id": "TX-RI12-LEV-EXPR",
            "reference_condition": "CONTROL__UNTREATED",
            "min_global_mean": 5.0,
            "heteroscedastic_variance_ratio_threshold": 1.5,
            "extreme_deviation_log2_threshold": 4.0,
        },
    )
    assert lev_resp.status_code == 201, lev_resp.text
    lev_body = lev_resp.json()
    assert lev_body["audit_digest_valid"] is True
    assert lev_body["perturbed_contrast_id"] == "LEVERAGE_DRIVER:DELE1_KD__UNTREATED:D_3"
    get_lev = client.get("/biology/transcriptomics/audits/TXL-RI12-SYNTH-001")
    assert get_lev.status_code == 200
    assert get_lev.json()["audit_digest"] == lev_body["audit_digest"]
    assert get_lev.json()["audit_digest_valid"] is True

    # Guardrails
    assert client.post(
        "/biology/transcriptomics/replicate-leverage",
        json={"audit_id": "TXL-RI12-SYNTH-001", "analysis_id": "TX-RI12-LEV-EXPR"},
    ).status_code == 409
    assert client.post(
        "/biology/transcriptomics/replicate-leverage",
        json={"analysis_id": "TX-MISSING-404"},
    ).status_code == 404
    assert client.post(
        "/biology/transcriptomics/replicate-leverage",
        json={"analysis_id": "TX-RI12-LEV-EXPR", "extreme_deviation_log2_threshold": 0.0},
    ).status_code == 422


def test_selection_free_affine_scaling_unit_and_api(
    client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("MEDUSA_TRANSCRIPTOMICS_STORAGE", str(tmp_path / "tx_storage_ri12_aff"))

    rng = np.random.default_rng(123)
    genes = [{"gene_id": f"ENSG00000830{i:03d}", "gene_symbol": f"AG{i:03d}"} for i in range(60)]
    rows_base, rows_basal, rows_x, rows_y = [], [], [], []
    for i, g in enumerate(genes):
        gid = g["gene_id"]
        se = 0.03
        # Genes 0..29: upregulated under baseline stress, homogeneous through-origin scaling y = 0.65 * x
        if i < 30:
            base_lfc = 1.0 + 0.12 * i
            x_true = -0.70 * base_lfc
            y_true = 0.65 * x_true
            basal_padj = 0.70
        # Genes 30..59: repressed under baseline stress, strong affine offset y = 0.25 + 0.35 * x
        else:
            j = i - 30
            base_lfc = -(0.8 + 0.10 * j)
            x_true = -0.60 * base_lfc
            y_true = 0.25 + 0.35 * x_true
            basal_padj = 0.001 if j < 10 else 0.65
        rows_base.append({"gene_id": gid, "gene_symbol": g["gene_symbol"], "log2FoldChange": base_lfc, "lfcSE": se, "padj": 0.001})
        rows_basal.append({"gene_id": gid, "gene_symbol": g["gene_symbol"], "log2FoldChange": 0.30, "lfcSE": se, "padj": basal_padj})
        rows_x.append({"gene_id": gid, "gene_symbol": g["gene_symbol"], "log2FoldChange": float(x_true + rng.normal(0.0, 0.01)), "lfcSE": se, "padj": 0.01})
        rows_y.append({"gene_id": gid, "gene_symbol": g["gene_symbol"], "log2FoldChange": float(y_true + rng.normal(0.0, 0.01)), "lfcSE": se, "padj": 0.01})

    diff_report = {
        "rows_by_contrast": {
            "base": rows_base,
            "basal": rows_basal,
            "pert_x": rows_basal,
            "pert_y": rows_basal,
            "inter_x": rows_x,
            "inter_y": rows_y,
        }
    }
    arms = [
        {"arm_id": "ARM_X", "perturbed_contrast_id": "pert_x", "interaction_contrast_id": "inter_x"},
        {"arm_id": "ARM_Y", "perturbed_contrast_id": "pert_y", "interaction_contrast_id": "inter_y"},
    ]
    unit_aff = evaluate_selection_free_affine_scaling(
        differential_report=diff_report,
        baseline_contrast_id="base",
        arms=arms,
        basal_perturbation_contrast_id="basal",
        fdr_threshold=0.05,
        lfc_threshold=0.0,
        gene_panels=SIGNATURES,
    )
    assert unit_aff["schema"] == "medusa.transcriptomics.selection_free_affine_scaling_audit.v1"
    assert unit_aff["conditioning_design"] == "orthogonal_baseline_and_panel_stratification"
    assert unit_aff["calibration_gate"]["status"] == "blocked"

    up_pair = unit_aff["partitions"]["baseline_stress_induced_up"]["pairwise_affine_vs_origin"]["ARM_Y__on__ARM_X"]
    assert up_pair["model_classification"] == "through_origin_homogeneous_partial"
    assert abs(up_pair["origin_slope"] - 0.65) < 0.04
    assert up_pair["delta_chi2_intercept"] < 6.0

    dn_pair = unit_aff["partitions"]["baseline_stress_repressed_down"]["pairwise_affine_vs_origin"]["ARM_Y__on__ARM_X"]
    assert dn_pair["model_classification"] == "affine_offset_dominant"
    assert abs(dn_pair["affine_intercept"] - 0.25) < 0.05
    assert abs(dn_pair["affine_slope"] - 0.35) < 0.06
    assert dn_pair["delta_chi2_intercept"] > 20.0
    assert dn_pair["intercept_z"] > 4.0
    assert dn_pair["affine_i2_percent"] < 25.0
    assert dn_pair["delta_i2_percent"] > 20.0

    assert unit_aff["partitions"]["baseline_sig_excluding_basal_sig"]["gene_count"] == 50
    assert unit_aff["partitions"]["baseline_and_basal_shared_sig"]["gene_count"] == 10
    assert "baseline_abs_lfc_q4_largest" in unit_aff["partitions"]

    # API test
    assert client.post(
        "/datasets",
        json={
            "dataset_id": "DS-RI12-AFF",
            "name": "Synthetic RI12 Affine Dataset",
            "version": "1.0",
            "source_type": "synthetic",
            "access_status": "approved",
            "authorization_reference": "SYNTH-RI12-AFF",
            "license_reference": "CC0-SYNTHETIC",
            "protocol_code": "MEDUSA-RI12-AFF-TEST",
        },
    ).status_code == 201

    sm_csv = "sample_id,condition,biological_replicate_id\nS1,ctrl_u,R1\nS2,ctrl_o,R2\nS3,ax_o,R3\nS4,ay_o,R4\nS5,ax_u,R5\n"
    em_lines = ["gene_id,gene_symbol,S1,S2,S3,S4,S5"] + [
        f"{g['gene_id']},{g['gene_symbol']},8.0,8.1,8.0,8.2,7.9" for g in genes
    ]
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
        "analysis_id": "TX-RI12-AFF-001",
        "dataset_id": "DS-RI12-AFF",
        "study_accession": "SYNTH-RI12-AFF",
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
        "reference_condition": "ctrl_u",
        "contrasts": [
            {"contrast_id": "base", "numerator_condition": "ctrl_o", "denominator_condition": "ctrl_u", "question": "base"},
            {"contrast_id": "basal", "numerator_condition": "ax_u", "denominator_condition": "ctrl_u", "question": "basal"},
            {"contrast_id": "pert_x", "numerator_condition": "ax_o", "denominator_condition": "ax_u", "question": "px"},
            {"contrast_id": "pert_y", "numerator_condition": "ay_o", "denominator_condition": "ax_u", "question": "py"},
            {"contrast_id": "inter_x", "numerator_condition": "ax_o", "denominator_condition": "ctrl_o", "question": "x"},
            {"contrast_id": "inter_y", "numerator_condition": "ay_o", "denominator_condition": "ctrl_o", "question": "y"},
        ],
    }
    up_aff_resp = client.post(
        "/biology/transcriptomics/analyses",
        data={"metadata_json": json.dumps(meta)},
        files={
            "sample_manifest_file": ("sample_manifest.csv", sm_csv.encode("utf-8"), "text/csv"),
            "expression_matrix_file": ("expression_matrix.csv", "\n".join(em_lines).encode("utf-8"), "text/csv"),
            "differential_results_file": ("differential_results.csv", de_buf.getvalue().encode("utf-8"), "text/csv"),
        },
    )
    assert up_aff_resp.status_code == 201, up_aff_resp.text

    aff_resp = client.post(
        "/biology/transcriptomics/affine-scaling",
        json={
            "audit_id": "TXF-RI12-SYNTH-001",
            "analysis_id": "TX-RI12-AFF-001",
            "baseline_contrast_id": "base",
            "basal_perturbation_contrast_id": "basal",
            "arms": [
                {"arm_id": "ARM_X", "perturbed_contrast_id": "pert_x", "interaction_contrast_id": "inter_x"},
                {"arm_id": "ARM_Y", "perturbed_contrast_id": "pert_y", "interaction_contrast_id": "inter_y"},
            ],
        },
    )
    assert aff_resp.status_code == 201, aff_resp.text
    aff_body = aff_resp.json()
    assert aff_body["audit_digest_valid"] is True
    get_aff = client.get("/biology/transcriptomics/audits/TXF-RI12-SYNTH-001")
    assert get_aff.status_code == 200
    assert get_aff.json()["audit_digest"] == aff_body["audit_digest"]
    assert get_aff.json()["audit_digest_valid"] is True

    # Guardrail: basal == baseline -> 422
    assert client.post(
        "/biology/transcriptomics/affine-scaling",
        json={
            "analysis_id": "TX-RI12-AFF-001",
            "baseline_contrast_id": "base",
            "basal_perturbation_contrast_id": "base",
            "arms": [
                {"arm_id": "ARM_X", "perturbed_contrast_id": "pert_x", "interaction_contrast_id": "inter_x"},
                {"arm_id": "ARM_Y", "perturbed_contrast_id": "pert_y", "interaction_contrast_id": "inter_y"},
            ],
        },
    ).status_code == 422


def test_washout_recovery_frontier_and_discrimination_unit_and_api(client: TestClient):
    b_status = client.get("/biology/integrated-models")
    assert b_status.status_code == 200
    b_body = b_status.json()
    assert b_body["latest_extension"] == "4.104.0-RI15"
    assert b_body["supports_washout_recovery_frontier"] is True
    assert b_body["supports_washout_hypothesis_discrimination"] is True

    init = CoupledInitialState()
    params = CoupledParameters()
    inputs = CoupledInputs(environmental_stress=0.80, precursor_load=0.45, protein_synthesis_load=0.40)

    wf_unit = evaluate_washout_recovery_frontier(
        initial=init,
        parameters=params,
        inputs=inputs,
        schedule_ids=["sustained_k3_ri11_288", "washout_k3_equal_288"],
        grid_points=5,
        max_nfev=20,
    )
    assert wf_unit["schema"] == WASHOUT_FRONTIER_SCHEMA
    assert wf_unit["integration_release"] == "4.101.0-RI12"
    assert wf_unit["calibration_gate"]["status"] == "blocked"
    assert wf_unit["scientific_scope"]["simulated_outputs_are_not_measurements"] is True

    by_sched = {item["schedule_id"]: item for item in wf_unit["fisher_schur_schedules"]}
    sust = by_sched["sustained_k3_ri11_288"]
    wash = by_sched["washout_k3_equal_288"]
    assert sust["scalar_observation_count"] == wash["scalar_observation_count"] == 288
    assert sust["has_washout_phase"] is False and wash["has_washout_phase"] is True
    assert sust["well_conditioned_joint_nuisance_count"] == 10
    assert "mtupr_deactivation_rate" in sust["blinded_parameters_joint"]
    assert wash["well_conditioned_joint_nuisance_count"] == 11
    assert wash["blinded_parameters_joint"] == []
    assert wash["parameter_table"]["mtupr_deactivation_rate"]["rel_se_joint_nuisance"] < 0.25
    assert wf_unit["summary"]["minimum_equal_budget_11_of_11_schedule"] == "washout_k3_equal_288"

    prof_sust = wf_unit["nonlinear_nuisance_profiles"]["sustained_k3_ri11_288"]["profiles"]["mtupr_deactivation_rate"]
    prof_wash = wf_unit["nonlinear_nuisance_profiles"]["washout_k3_equal_288"]["profiles"]["mtupr_deactivation_rate"]
    assert prof_sust["classification"] == "practically_unidentifiable_flat"
    assert prof_wash["classification"] == "practically_identifiable_bounded"
    assert prof_wash["relative_ci95_width"] is not None and prof_wash["relative_ci95_width"] < 1.0

    # FastAPI endpoint: washout-recovery-frontier
    wf_resp = client.post(
        "/biology/models/coupled-mqc-mtupr/washout-recovery-frontier",
        json={
            "run_id": "BIO-RI12-WF-001",
            "data_scope": "synthetic_only",
            "context": _context(),
            "inputs": {"environmental_stress": 0.80, "precursor_load": 0.45, "protein_synthesis_load": 0.40},
            "schedule_ids": ["sustained_k3_ri11_288", "washout_k3_equal_288"],
            "run_nonlinear_profiles": False,
        },
    )
    assert wf_resp.status_code == 201, wf_resp.text
    wf_api = wf_resp.json()
    assert wf_api["integration_release"] == "4.101.0-RI12"
    assert wf_api["digest_valid"] is True
    assert wf_api["washout_recovery_frontier"]["summary"]["minimum_equal_budget_11_of_11_schedule"] == "washout_k3_equal_288"
    assert client.get("/biology/runs/BIO-RI12-WF-001/lineage").status_code == 200

    # Discrimination unit + FastAPI
    wh_unit = evaluate_washout_hypothesis_discrimination(
        initial=init,
        parameters=params,
        inputs=inputs,
        schedule_ids=["sustained_k3_ri11_288", "washout_k3_equal_288"],
        mc_seeds=[7],
        max_nfev=20,
    )
    assert wh_unit["schema"] == WASHOUT_DISCRIMINATION_SCHEMA
    assert wh_unit["summary"]["equal_budget_washout_min_ncp_gain_over_sustained"] >= 1.80
    wash_disc = wh_unit["summary"]["washout_equal_288"]
    sust_disc = wh_unit["summary"]["sustained_288"]
    assert wash_disc["min_pairwise_noncentrality"] >= 14.0
    assert wash_disc["min_expected_delta_bic"] >= 18.0
    assert (
        wash_disc["kl_noncentrality_matrix"]["H1_partial_oma1_leakage"]["H2_oma1_independent_bypass"]
        / sust_disc["kl_noncentrality_matrix"]["H1_partial_oma1_leakage"]["H2_oma1_independent_bypass"]
    ) >= 4.0
    assert wash_disc["mc_accuracy"] == 1.0

    wh_resp = client.post(
        "/biology/models/coupled-mqc-mtupr/washout-hypothesis-discrimination",
        json={
            "run_id": "BIO-RI12-WH-001",
            "data_scope": "synthetic_only",
            "context": _context(),
            "inputs": {"environmental_stress": 0.80, "precursor_load": 0.45, "protein_synthesis_load": 0.40},
            "schedule_ids": ["sustained_k3_ri11_288", "washout_k3_equal_288"],
            "mc_seeds": [7],
        },
    )
    assert wh_resp.status_code == 201, wh_resp.text
    wh_api = wh_resp.json()
    assert wh_api["integration_release"] == "4.101.0-RI12"
    assert wh_api["digest_valid"] is True
    assert client.get("/biology/runs/BIO-RI12-WH-001/lineage").status_code == 200

    # Guardrail: overlapping profile target & nuisance -> 422
    assert client.post(
        "/biology/models/coupled-mqc-mtupr/washout-recovery-frontier",
        json={
            "data_scope": "synthetic_only",
            "context": _context(),
            "profile_target_parameters": ["mtupr_deactivation_rate"],
            "profile_nuisance_parameters": ["mtupr_deactivation_rate"],
        },
    ).status_code == 422


def test_gse134986_ri12_live_campaign_and_guardrails(tmp_path: Path):
    work = ROOT / "data" / "GSE134986"
    bundle_zip = work / "api_bundles" / "GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip"
    if not bundle_zip.is_file():
        pytest.skip("Local GSE134986 multi-contrast RI5 bundle not present")

    sha_before = _sha256_file(bundle_zip)
    out_dir = tmp_path / "ri12_live_runtime"
    report_path = tmp_path / "empirical_ri12_heteroscedasticity_and_washout.json"
    gmt_path = tmp_path / "ri12_orthogonal_strata_panels.gmt"

    proc = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "gse134986" / "workflow.py"),
            "--workdir",
            str(work),
            "heteroscedasticity-washout-audit",
            "--mode",
            "historical-strict",
            "--output-dir",
            str(out_dir),
            "--report",
            str(report_path),
            "--gmt-out",
            str(gmt_path),
            "--mc-seeds",
            "7",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    summary_stdout = json.loads(proc.stdout)
    assert summary_stdout["integration_release"] == "4.101.0-RI12"
    assert _sha256_file(bundle_zip) == sha_before

    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["schema"] == "medusa.gse134986.empirical_ri12_heteroscedasticity_and_washout.v1"
    assert report["bundle_source_sha256_unmodified"] == sha_before
    assert report["transcriptomics_replicate_leverage"]["persisted_get_matches"] is True
    assert report["transcriptomics_affine_scaling"]["persisted_get_matches"] is True

    lev = report["transcriptomics_replicate_leverage"]["report"]
    assert lev["conditions"]["DELE1_KD__UNTREATED"]["dispersion_leverage_class"] == "single_replicate_dispersion_driver"
    assert lev["conditions"]["DELE1_KD__UNTREATED"]["dominant_leverage_sample"]["omitted_sample_id"] == "GSM3983157"
    assert lev["conditions"]["HRI_KD__UNTREATED"]["dominant_leverage_sample"]["omitted_sample_id"] == "GSM3983162"
    isr_ext = lev["panel_replicate_concordance"]["ISR_ATF4_EXTENDED_CANDIDATE"]["conditions"]["DELE1_KD__UNTREATED"]
    assert isr_ext["all_replicates_same_sign"] is True
    assert isr_ext["concordant_basal_shift"] is True
    assert isr_ext["replicate_shift_sd"] < 0.02
    isr_core = lev["panel_replicate_concordance"]["ISR_ATF4_RESPONSE_CANDIDATE"]["conditions"]["DELE1_KD__UNTREATED"]
    assert isr_core["all_replicates_same_sign"] is True
    assert isr_core["replicate_shift_sd"] < 0.02

    aff = report["transcriptomics_affine_scaling"]["report"]
    dn_oma1_dele1 = aff["partitions"]["baseline_stress_repressed_down"]["pairwise_affine_vs_origin"]["OMA1_KD__on__DELE1_KD"]
    assert dn_oma1_dele1["model_classification"] == "affine_offset_dominant"
    assert dn_oma1_dele1["delta_chi2_intercept"] > 100.0
    assert dn_oma1_dele1["affine_i2_percent"] < 5.0

    wf = report["coupled_washout_recovery_frontier"]["report"]
    assert wf["summary"]["minimum_equal_budget_11_of_11_schedule"] == "washout_k3_equal_288"
    wh = report["coupled_washout_hypothesis_discrimination"]["report"]
    assert wh["summary"]["equal_budget_washout_min_ncp_gain_over_sustained"] >= 1.80
    assert wh["summary"]["washout_equal_288"]["min_expected_delta_bic"] >= 18.0

