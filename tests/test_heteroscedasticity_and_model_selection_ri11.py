"""Unit, API, transcriptomics heteroscedasticity/EIV scaling, and model-selection tests for V4.100.0-RI11."""
from __future__ import annotations

import csv
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import zipfile

from fastapi.testclient import TestClient
import pytest

from medusa.biology.integrated.coupled import (
    CoupledInitialState,
    CoupledInputs,
    CoupledParameters,
)
from medusa.biology.integrated.hypothesis_identifiability import (
    HYPOTHESIS_DISCRIMINATION_SCHEMA,
    HYPOTHESIS_FRONTIER_SCHEMA,
    evaluate_hypothesis_discrimination,
    evaluate_joint_nuisance_identifiability_frontier,
)
from medusa.transcriptomics.attenuation import (
    ATTENUATION_ENGINE_VERSION,
    evaluate_condition_replicate_dispersion,
    evaluate_cross_arm_effect_scaling,
)
from medusa.transcriptomics.pipeline import SIGNATURES

ROOT = Path(__file__).resolve().parents[1]


def _context() -> dict[str, str]:
    return {
        "species": "Homo sapiens",
        "tissue": "HEK293T synthetic cell culture",
        "cell_type": "HEK293T",
        "model_system": "synthetic_in_silico",
        "condition": "RI11 joint nuisance frontier and competing hypothesis discrimination test",
    }


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_condition_replicate_dispersion_unit_and_api(
    client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("MEDUSA_TRANSCRIPTOMICS_STORAGE", str(tmp_path / "tx_storage_ri11_disp"))

    tx_status = client.get("/biology/transcriptomics")
    assert tx_status.status_code == 200
    t_body = tx_status.json()
    assert t_body["latest_extension"] == "4.104.0-RI15"
    assert t_body["supports_replicate_dispersion_audit"] is True
    assert t_body["supports_cross_arm_effect_scaling_audit"] is True

    # 12 expressed genes (mean >= 7.0 on log2 scale) + 2 low-expression genes filtered out at min_global_mean=5.0
    genes = [
        {"gene_id": "ENSG00000162772", "gene_symbol": "ATF3"},
        {"gene_id": "ENSG00000070669", "gene_symbol": "ASNS"},
        {"gene_id": "ENSG00000151012", "gene_symbol": "SLC7A11"},
        {"gene_id": "ENSG00000130766", "gene_symbol": "SESN2"},
        *[
            {"gene_id": f"ENSG00000910{idx:03d}", "gene_symbol": f"BG{idx:02d}"}
            for idx in range(1, 9)
        ],
        {"gene_id": "ENSG00000990001", "gene_symbol": "LOW01"},
        {"gene_id": "ENSG00000990002", "gene_symbol": "LOW02"},
    ]
    samples = [
        {"sample_id": "S_CU_1", "condition": "CONTROL__UNTREATED", "biological_replicate_id": "R1"},
        {"sample_id": "S_CU_2", "condition": "CONTROL__UNTREATED", "biological_replicate_id": "R2"},
        {"sample_id": "S_CU_3", "condition": "CONTROL__UNTREATED", "biological_replicate_id": "R3"},
        {"sample_id": "S_OU_1", "condition": "OMA1_KD__UNTREATED", "biological_replicate_id": "R4"},
        {"sample_id": "S_OU_2", "condition": "OMA1_KD__UNTREATED", "biological_replicate_id": "R5"},
        {"sample_id": "S_OU_3", "condition": "OMA1_KD__UNTREATED", "biological_replicate_id": "R6"},
        {"sample_id": "S_DU_1", "condition": "DELE1_KD__UNTREATED", "biological_replicate_id": "R7"},
        {"sample_id": "S_DU_2", "condition": "DELE1_KD__UNTREATED", "biological_replicate_id": "R8"},
        {"sample_id": "S_DU_3", "condition": "DELE1_KD__UNTREATED", "biological_replicate_id": "R9"},
        {"sample_id": "S_CO_1", "condition": "CONTROL__OLIGOMYCIN", "biological_replicate_id": "R10"},
        {"sample_id": "S_CO_2", "condition": "CONTROL__OLIGOMYCIN", "biological_replicate_id": "R11"},
        {"sample_id": "S_CO_3", "condition": "CONTROL__OLIGOMYCIN", "biological_replicate_id": "R12"},
        {"sample_id": "S_SINGLE", "condition": "SINGLETON__COND", "biological_replicate_id": "R13"},
    ]
    offsets = {
        "S_CU_1": -0.10, "S_CU_2": 0.00, "S_CU_3": 0.10,
        "S_OU_1": -0.11, "S_OU_2": 0.00, "S_OU_3": 0.11,
        "S_DU_1": -0.32, "S_DU_2": 0.00, "S_DU_3": 0.32,
        "S_CO_1": -0.10, "S_CO_2": 0.00, "S_CO_3": 0.10,
        "S_SINGLE": 0.05,
    }
    base_means = [7.5 + 0.1 * idx for idx in range(12)] + [0.8, 1.1]
    matrix = {
        s["sample_id"]: [round(base_means[g_idx] + offsets[s["sample_id"]], 6) for g_idx in range(len(genes))]
        for s in samples
    }

    unit_report = evaluate_condition_replicate_dispersion(
        samples=samples,
        genes=genes,
        matrix=matrix,
        data_level="log2_normalized",
        reference_condition="CONTROL__UNTREATED",
        min_global_mean=5.0,
        heteroscedastic_variance_ratio_threshold=1.5,
    )
    assert unit_report["schema"] == "medusa.transcriptomics.replicate_dispersion_audit.v1"
    assert unit_report["engine_version"] == ATTENUATION_ENGINE_VERSION == "0.9.0-ri15"
    assert unit_report["total_gene_count"] == 14
    assert unit_report["expressed_gene_count"] == 12
    assert unit_report["max_variance_ratio_condition"] == "DELE1_KD__UNTREATED"
    assert unit_report["elevated_dispersion_conditions"] == ["DELE1_KD__UNTREATED"]
    assert unit_report["conditions"]["CONTROL__UNTREATED"]["heteroscedasticity_flag"] == "comparable_to_reference"
    assert unit_report["conditions"]["DELE1_KD__UNTREATED"]["heteroscedasticity_flag"] == "elevated_dispersion"
    assert unit_report["conditions"]["DELE1_KD__UNTREATED"]["median_variance_ratio_vs_reference"] > 8.0
    assert unit_report["conditions"]["SINGLETON__COND"]["dispersion_status"] == "insufficient_replicates"
    assert "ISR_ATF4_RESPONSE_CANDIDATE" in unit_report["conditions"]["DELE1_KD__UNTREATED"]["panel_dispersion"]
    assert unit_report["calibration_gate"]["status"] == "blocked"
    assert unit_report["scientific_scope"]["statistics_computed_by_medusa"] is False
    assert unit_report["scientific_scope"]["descriptive_replicate_qc_only"] is True

    # Non-log abundance scale conversion + validation guards
    tpm_matrix = {sid: [2.0 ** val for val in vals] for sid, vals in matrix.items()}
    tpm_report = evaluate_condition_replicate_dispersion(
        samples=samples,
        genes=genes,
        matrix=tpm_matrix,
        data_level="tpm",
        reference_condition="CONTROL__UNTREATED",
        min_global_mean=5.0,
    )
    assert tpm_report["dispersion_scale"] == "log2(tpm+1)"
    assert tpm_report["max_variance_ratio_condition"] == "DELE1_KD__UNTREATED"

    with pytest.raises(ValueError, match="Unknown reference_condition"):
        evaluate_condition_replicate_dispersion(
            samples=samples, genes=genes, matrix=matrix, data_level="log2_normalized", reference_condition="MISSING"
        )
    with pytest.raises(ValueError, match="requires at least 2 replicates"):
        evaluate_condition_replicate_dispersion(
            samples=samples, genes=genes, matrix=matrix, data_level="log2_normalized", reference_condition="SINGLETON__COND"
        )
    with pytest.raises(ValueError, match="> 1.0"):
        evaluate_condition_replicate_dispersion(
            samples=samples, genes=genes, matrix=matrix, data_level="log2_normalized", heteroscedastic_variance_ratio_threshold=1.0
        )

    # API test on expression-only upload (no differential_results_file required!)
    ds_resp = client.post(
        "/datasets",
        json={
            "dataset_id": "DS-RI11-DISP",
            "name": "Synthetic RI11 Dispersion Dataset",
            "version": "1.0",
            "source_type": "synthetic",
            "access_status": "approved",
            "authorization_reference": "SYNTH-RI11-DISP",
            "license_reference": "CC0-SYNTHETIC",
            "protocol_code": "MEDUSA-RI11-DISP-TEST",
        },
    )
    assert ds_resp.status_code == 201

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
        "analysis_id": "TX-RI11-EXPR-ONLY",
        "dataset_id": "DS-RI11-DISP",
        "study_accession": "SYNTH-RI11-DISP",
        "organism": "Homo sapiens",
        "tissue": "HEK293T synthetic",
        "assay": "RNA-seq",
        "data_level": "log2_normalized",
        "normalization_method": "DESeq2",
        "reference_condition": "CONTROL__UNTREATED",
        "contrasts": [],
    }
    up_resp = client.post(
        "/biology/transcriptomics/analyses",
        data={"metadata_json": json.dumps(meta)},
        files={
            "sample_manifest_file": ("sample_manifest.csv", sm_buf.getvalue().encode("utf-8"), "text/csv"),
            "expression_matrix_file": ("expression_matrix.csv", em_buf.getvalue().encode("utf-8"), "text/csv"),
        },
    )
    assert up_resp.status_code == 201, up_resp.text

    disp_resp = client.post(
        "/biology/transcriptomics/replicate-dispersion",
        json={
            "audit_id": "TXV-RI11-DISP-001",
            "analysis_id": "TX-RI11-EXPR-ONLY",
            "reference_condition": "CONTROL__UNTREATED",
            "min_global_mean": 5.0,
            "heteroscedastic_variance_ratio_threshold": 1.5,
        },
    )
    assert disp_resp.status_code == 201, disp_resp.text
    disp_body = disp_resp.json()
    assert disp_body["audit_digest_valid"] is True
    assert disp_body["baseline_contrast_id"] == "DISPERSION_REF:CONTROL__UNTREATED"
    assert disp_body["perturbed_contrast_id"] == "DISPERSION_MAX:DELE1_KD__UNTREATED"
    rep = disp_body["report"]["replicate_dispersion"]
    assert rep["elevated_dispersion_conditions"] == ["DELE1_KD__UNTREATED"]

    get_disp = client.get("/biology/transcriptomics/audits/TXV-RI11-DISP-001")
    assert get_disp.status_code == 200
    assert get_disp.json()["audit_digest_valid"] is True

    # Guardrails: 409 duplicate audit_id, 404 unknown analysis_id, 422 bad reference condition
    dup_resp = client.post(
        "/biology/transcriptomics/replicate-dispersion",
        json={"audit_id": "TXV-RI11-DISP-001", "analysis_id": "TX-RI11-EXPR-ONLY"},
    )
    assert dup_resp.status_code == 409
    miss_resp = client.post(
        "/biology/transcriptomics/replicate-dispersion",
        json={"analysis_id": "TX-DOES-NOT-EXIST"},
    )
    assert miss_resp.status_code == 404
    bad_ref_resp = client.post(
        "/biology/transcriptomics/replicate-dispersion",
        json={"analysis_id": "TX-RI11-EXPR-ONLY", "reference_condition": "UNKNOWN_COND"},
    )
    assert bad_ref_resp.status_code == 422


def test_cross_arm_effect_scaling_lfcse_eiv_unit_and_api(
    client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("MEDUSA_TRANSCRIPTOMICS_STORAGE", str(tmp_path / "tx_storage_ri11_scale"))

    # Build synthetic genes:
    # - 8 core significant in all 3 arms: DELE1 ~= HRI ~= -2.0, OMA1 ~= -1.0 (uniform 0.5x scaling, I2 ~ 0%)
    # - 8 DELE1+HRI significant, OMA1 subthreshold (padj=0.14) yet still LFC ~= -0.90 vs -1.80 (uniform 0.5x!)
    # - 8 HET_BIMODAL custom panel: alternating zero slope (0.04) and full slope (0.95) with tiny lfcSE=0.08 -> I2 >> 50%
    rows_spec: list[tuple[str, str, float, float, float, float, float, float, float, float]] = []
    # (gid, sym, base_lfc, base_padj, oma1_lfc, oma1_se, oma1_padj, dele1_lfc, dele1_se, dele1_padj) -> HRI matches DELE1
    for i in range(1, 9):
        mag = 1.6 + 0.15 * i
        rows_spec.append((f"G_CORE{i:02d}", f"CORE{i:02d}", mag, 1e-5, -0.5 * mag, 0.20, 1e-3, -mag, 0.20, 1e-5))
    for i in range(1, 9):
        mag = 1.4 + 0.15 * i
        rows_spec.append((f"G_SUB{i:02d}", f"SUB{i:02d}", mag, 1e-5, -0.5 * mag, 0.22, 0.14, -mag, 0.22, 1e-4))
    for i in range(1, 9):
        mag = 2.0 + 0.10 * i
        oma1_factor = 0.05 if (i % 2 == 1) else 0.90
        rows_spec.append((f"G_HET{i:02d}", f"HET{i:02d}", mag, 1e-5, -oma1_factor * mag, 0.08, 1e-3, -mag, 0.08, 1e-5))

    rows_by_contrast = {
        "control_oligomycin_vs_untreated": [
            {"gene_id": g, "gene_symbol": s, "log2FoldChange": bl, "lfcSE": 0.15, "pvalue": bp, "padj": bp}
            for g, s, bl, bp, *_ in rows_spec
        ],
        "factorial_interaction_OMA1_KD": [
            {"gene_id": g, "gene_symbol": s, "log2FoldChange": ol, "lfcSE": os_, "pvalue": op, "padj": op}
            for g, s, _, _, ol, os_, op, *_ in rows_spec
        ],
        "factorial_interaction_DELE1_KD": [
            {"gene_id": g, "gene_symbol": s, "log2FoldChange": dl, "lfcSE": ds, "pvalue": dp, "padj": dp}
            for g, s, *_, dl, ds, dp in rows_spec
        ],
        "factorial_interaction_HRI_KD": [
            {"gene_id": g, "gene_symbol": s, "log2FoldChange": dl * 0.98, "lfcSE": ds, "pvalue": dp, "padj": dp}
            for g, s, *_, dl, ds, dp in rows_spec
        ],
    }
    custom_panels = {
        **SIGNATURES,
        "HET_BIMODAL": {
            "label": "Synthetic heterogeneous bimodal panel",
            "genes": [f"HET{i:02d}" for i in range(1, 9)],
        },
    }
    arms = [
        {"arm_id": "OMA1_KD", "perturbed_contrast_id": "oma1_o_vs_ctrl_u", "interaction_contrast_id": "factorial_interaction_OMA1_KD"},
        {"arm_id": "DELE1_KD", "perturbed_contrast_id": "dele1_o_vs_ctrl_u", "interaction_contrast_id": "factorial_interaction_DELE1_KD"},
        {"arm_id": "HRI_KD", "perturbed_contrast_id": "hri_o_vs_ctrl_u", "interaction_contrast_id": "factorial_interaction_HRI_KD"},
    ]

    unit_scale = evaluate_cross_arm_effect_scaling(
        differential_report={"rows_by_contrast": rows_by_contrast},
        baseline_contrast_id="control_oligomycin_vs_untreated",
        arms=arms,
        fdr_threshold=0.05,
        lfc_threshold=0.0,
        gene_panels=custom_panels,
    )
    assert unit_scale["schema"] == "medusa.transcriptomics.cross_arm_effect_scaling_audit.v1"
    assert unit_scale["engine_version"] == ATTENUATION_ENGINE_VERSION == "0.9.0-ri15"
    non_oma1 = unit_scale["partitions"]["DELE1_KD+HRI_KD_excluding_OMA1_KD"]
    assert non_oma1["gene_count"] == 8
    oma1_on_dele1 = non_oma1["pairwise_eiv_scaling"]["OMA1_KD__on__DELE1_KD"]
    assert oma1_on_dele1["eiv_status"] == "eiv_york_weighted"
    assert oma1_on_dele1["lfcse_available"] is True
    assert oma1_on_dele1["slope"] == pytest.approx(0.50, abs=0.02)
    assert oma1_on_dele1["i2_percent"] == 0.0
    assert oma1_on_dele1["scaling_classification"] == "homogeneous_partial_attenuation"

    hri_on_dele1 = non_oma1["pairwise_eiv_scaling"]["HRI_KD__on__DELE1_KD"]
    assert hri_on_dele1["slope"] == pytest.approx(0.98, abs=0.02)
    assert hri_on_dele1["scaling_classification"] == "unit_collinear_1to1"

    bimodal = unit_scale["partitions"]["panel:HET_BIMODAL"]["pairwise_eiv_scaling"]["OMA1_KD__on__DELE1_KD"]
    assert bimodal["i2_percent"] >= 50.0
    assert bimodal["scaling_classification"] == "heterogeneous_partial_or_bimodal_attenuation"

    # Fallback without lfcSE -> OLS fallback cleanly preserves slope
    no_se_rows = {
        cid: [{k: v for k, v in row.items() if k != "lfcSE"} for row in rows]
        for cid, rows in rows_by_contrast.items()
    }
    fallback_scale = evaluate_cross_arm_effect_scaling(
        differential_report={"rows_by_contrast": no_se_rows},
        baseline_contrast_id="control_oligomycin_vs_untreated",
        arms=arms,
        gene_panels=custom_panels,
    )
    fb_pair = fallback_scale["partitions"]["DELE1_KD+HRI_KD_excluding_OMA1_KD"]["pairwise_eiv_scaling"]["OMA1_KD__on__DELE1_KD"]
    assert fb_pair["eiv_status"] == "ols_fallback_no_lfcse"
    assert fb_pair["lfcse_available"] is False
    assert fb_pair["i2_percent"] is None
    assert fb_pair["slope"] == pytest.approx(0.50, abs=0.02)

    # API test uploading differential_results.csv WITH lfcSE column + custom GMT
    ds_resp = client.post(
        "/datasets",
        json={
            "dataset_id": "DS-RI11-EIV",
            "name": "Synthetic RI11 EIV Effect Scaling Dataset",
            "version": "1.0",
            "source_type": "synthetic",
            "access_status": "approved",
            "authorization_reference": "SYNTH-RI11-EIV",
            "license_reference": "CC0-SYNTHETIC",
            "protocol_code": "MEDUSA-RI11-EIV-TEST",
        },
    )
    assert ds_resp.status_code == 201

    samples = [
        ("S1", "ctrl_u", "R1"),
        ("S2", "ctrl_o", "R2"),
        ("S3", "oma1_o", "R3"),
        ("S4", "dele1_o", "R4"),
        ("S5", "hri_o", "R5"),
    ]
    sm_buf = io.StringIO()
    sm_w = csv.writer(sm_buf)
    sm_w.writerow(["sample_id", "condition", "biological_replicate_id"])
    sm_w.writerows(samples)

    em_buf = io.StringIO()
    em_w = csv.writer(em_buf)
    em_w.writerow(["gene_id", "gene_symbol", *[s[0] for s in samples]])
    for idx, row in enumerate(rows_spec):
        em_w.writerow([row[0], row[1], *[str(50.0 + idx) for _ in samples]])

    dr_buf = io.StringIO()
    dr_w = csv.writer(dr_buf)
    dr_w.writerow(["gene_id", "gene_symbol", "contrast_id", "log2FoldChange", "lfcSE", "pvalue", "padj"])
    for cid, cid_rows in rows_by_contrast.items():
        for r in cid_rows:
            dr_w.writerow([r["gene_id"], r["gene_symbol"], cid, r["log2FoldChange"], r["lfcSE"], r["pvalue"], r["padj"]])
    for g, s, bl, bp, *_ in rows_spec:
        for cid in ("oma1_o_vs_ctrl_u", "dele1_o_vs_ctrl_u", "hri_o_vs_ctrl_u"):
            dr_w.writerow([g, s, cid, bl * 0.4, 0.20, 1e-3, 1e-3])

    gmt_text = (
        "CORE_PANEL\tCore panel\tCORE01\tCORE02\tCORE03\tCORE04\n"
        "HET_BIMODAL\tHeterogeneous bimodal panel\t" + "\t".join(f"HET{i:02d}" for i in range(1, 9)) + "\n"
    )
    contrasts_meta = [
        {"contrast_id": "control_oligomycin_vs_untreated", "numerator_condition": "ctrl_o", "denominator_condition": "ctrl_u"},
        {"contrast_id": "oma1_o_vs_ctrl_u", "numerator_condition": "oma1_o", "denominator_condition": "ctrl_u"},
        {"contrast_id": "dele1_o_vs_ctrl_u", "numerator_condition": "dele1_o", "denominator_condition": "ctrl_u"},
        {"contrast_id": "hri_o_vs_ctrl_u", "numerator_condition": "hri_o", "denominator_condition": "ctrl_u"},
        {"contrast_id": "factorial_interaction_OMA1_KD", "numerator_condition": "oma1_o", "denominator_condition": "ctrl_o"},
        {"contrast_id": "factorial_interaction_DELE1_KD", "numerator_condition": "dele1_o", "denominator_condition": "ctrl_o"},
        {"contrast_id": "factorial_interaction_HRI_KD", "numerator_condition": "hri_o", "denominator_condition": "ctrl_o"},
    ]
    tx_meta = {
        "analysis_id": "TX-RI11-EIV-TEST",
        "dataset_id": "DS-RI11-EIV",
        "study_accession": "SYNTH-RI11-EIV",
        "organism": "Homo sapiens",
        "tissue": "HEK293T synthetic",
        "assay": "RNA-seq",
        "data_level": "normalized_counts",
        "normalization_method": "DESeq2",
        "differential_method": "DESeq2",
        "differential_method_version": "1.20.0",
        "differential_design_formula": "~ perturbation * condition",
        "multiple_testing_method": "Benjamini-Hochberg",
        "fdr_threshold": 0.05,
        "absolute_log2_fold_change_threshold": 0.0,
        "gene_set_library_name": "SYNTHETIC_RI11_PANELS",
        "gene_set_library_version": "1.0",
        "gene_set_license_reference": "CC0-SYNTHETIC",
        "contrasts": contrasts_meta,
    }
    up_resp = client.post(
        "/biology/transcriptomics/analyses",
        data={"metadata_json": json.dumps(tx_meta), "ora_all_contrasts": "true"},
        files={
            "sample_manifest_file": ("sample_manifest.csv", sm_buf.getvalue().encode("utf-8"), "text/csv"),
            "expression_matrix_file": ("expression_matrix.csv", em_buf.getvalue().encode("utf-8"), "text/csv"),
            "differential_results_file": ("differential_results.csv", dr_buf.getvalue().encode("utf-8"), "text/csv"),
            "gene_sets_file": ("gene_sets.gmt", gmt_text.encode("utf-8"), "text/plain"),
        },
    )
    assert up_resp.status_code == 201, up_resp.text
    get_an = client.get("/biology/transcriptomics/analyses/TX-RI11-EIV-TEST")
    assert get_an.status_code == 200
    assert get_an.json()["analysis_digest_valid"] is True

    scale_resp = client.post(
        "/biology/transcriptomics/effect-scaling",
        json={
            "audit_id": "TXS-RI11-SCALE-001",
            "analysis_id": "TX-RI11-EIV-TEST",
            "baseline_contrast_id": "control_oligomycin_vs_untreated",
            "arms": arms,
            "include_uploaded_gene_sets": True,
        },
    )
    assert scale_resp.status_code == 201, scale_resp.text
    s_body = scale_resp.json()
    assert s_body["audit_digest_valid"] is True
    assert client.get("/biology/transcriptomics/audits/TXS-RI11-SCALE-001").json()["audit_digest_valid"] is True
    eff = s_body["report"]["effect_scaling"]
    assert any(
        item["partition_id"] == "DELE1_KD+HRI_KD_excluding_OMA1_KD" and item["pair_key"] == "OMA1_KD__on__DELE1_KD"
        for item in eff["summary"]["homogeneous_partial_attenuation_findings"]
    )
    assert any(
        item["partition_id"] == "panel:HET_BIMODAL" and item["pair_key"] == "OMA1_KD__on__DELE1_KD"
        for item in eff["summary"]["heterogeneous_divergence_findings"]
    )

    # Guardrails: 409 duplicate audit_id, 404 missing analysis_id, 422 unknown baseline or duplicate contrast
    assert client.post(
        "/biology/transcriptomics/effect-scaling",
        json={
            "audit_id": "TXS-RI11-SCALE-001",
            "analysis_id": "TX-RI11-EIV-TEST",
            "baseline_contrast_id": "control_oligomycin_vs_untreated",
            "arms": arms,
        },
    ).status_code == 409
    assert client.post(
        "/biology/transcriptomics/effect-scaling",
        json={
            "analysis_id": "TX-MISSING-AN",
            "baseline_contrast_id": "control_oligomycin_vs_untreated",
            "arms": arms,
        },
    ).status_code == 404
    assert client.post(
        "/biology/transcriptomics/effect-scaling",
        json={
            "analysis_id": "TX-RI11-EIV-TEST",
            "baseline_contrast_id": "unknown_contrast",
            "arms": arms,
        },
    ).status_code == 422


def test_joint_nuisance_frontier_and_hypothesis_discrimination_unit_and_api(client: TestClient):
    bio_status = client.get("/biology/integrated-models")
    assert bio_status.status_code == 200
    b_body = bio_status.json()
    assert b_body["latest_extension"] == "4.104.0-RI15"
    assert b_body["supports_joint_nuisance_frontier"] is True
    assert b_body["supports_hypothesis_discrimination"] is True

    inputs = CoupledInputs(environmental_stress=0.80, precursor_load=0.45, protein_synthesis_load=0.40)

    # 1) Joint 11-parameter + nuisance frontier unit & API verification
    unit_frontier = evaluate_joint_nuisance_identifiability_frontier(
        initial=CoupledInitialState(),
        parameters=CoupledParameters(),
        inputs=inputs,
        design_ids=["transcript_only_stress", "ri10_k2_minimal_stress", "ri11_k3_proteostasis_plus_basal"],
        run_nonlinear_profiles=True,
        profile_design_ids=["ri10_k2_minimal_stress", "ri11_k3_proteostasis_plus_basal"],
        profile_target_parameters=["proteostasis_induction_rate", "translation_activation_rate"],
        grid_points=5,
        max_nfev=20,
        duration=5.0,
        dt=0.05,
    )
    assert unit_frontier["schema"] == HYPOTHESIS_FRONTIER_SCHEMA
    assert unit_frontier["integration_release"] == "4.100.0-RI11"
    by_id = {d["design_id"]: d for d in unit_frontier["design_frontier"]}
    assert by_id["ri11_k3_proteostasis_plus_basal"]["well_conditioned_joint_nuisance_count"] >= 9
    assert (
        by_id["ri11_k3_proteostasis_plus_basal"]["well_conditioned_joint_nuisance_count"]
        > by_id["ri10_k2_minimal_stress"]["well_conditioned_joint_nuisance_count"]
        > by_id["transcript_only_stress"]["well_conditioned_joint_nuisance_count"]
    )
    assert (
        by_id["ri11_k3_proteostasis_plus_basal"]["condition_number_joint_nuisance"]
        < by_id["ri10_k2_minimal_stress"]["condition_number_joint_nuisance"]
    )
    assert (
        unit_frontier["nonlinear_profile_confirmation"]["ri10_k2_minimal_stress"]["profiles"][
            "proteostasis_induction_rate"
        ]["classification"]
        == "practically_unidentifiable_flat"
    )
    assert (
        unit_frontier["nonlinear_profile_confirmation"]["ri11_k3_proteostasis_plus_basal"]["profiles"][
            "proteostasis_induction_rate"
        ]["classification"]
        == "practically_identifiable_bounded"
    )
    assert unit_frontier["recommended_frontier_unlock"]["design_id"] == "ri11_k3_proteostasis_plus_basal"
    assert unit_frontier["calibration_gate"]["status"] == "blocked"
    assert unit_frontier["scientific_scope"]["parameter_calibration_performed"] is False

    f_resp = client.post(
        "/biology/models/coupled-mqc-mtupr/joint-nuisance-frontier",
        json={
            "run_id": "BIO-RI11-FRONTIER-TEST",
            "data_scope": "synthetic_only",
            "context": _context(),
            "inputs": {"environmental_stress": 0.80, "precursor_load": 0.45, "protein_synthesis_load": 0.40},
            "design_ids": ["ri10_k2_minimal_stress", "ri11_k3_proteostasis_plus_basal"],
            "run_nonlinear_profiles": False,
            "duration": 5.0,
            "dt": 0.05,
        },
    )
    assert f_resp.status_code == 201, f_resp.text
    f_body = f_resp.json()
    assert f_body["digest_valid"] is True
    assert f_body["integration_release"] == "4.100.0-RI11"
    assert f_body["joint_nuisance_frontier"]["recommended_frontier_unlock"]["design_id"] == "ri11_k3_proteostasis_plus_basal"
    assert client.get("/biology/runs/BIO-RI11-FRONTIER-TEST/lineage").json()["linkage_manifest_valid"] is True

    # Validation & duplicate guards on joint-nuisance-frontier
    assert client.post(
        "/biology/models/coupled-mqc-mtupr/joint-nuisance-frontier",
        json={
            "run_id": "BIO-RI11-FRONTIER-TEST",
            "data_scope": "synthetic_only",
            "context": _context(),
            "run_nonlinear_profiles": False,
        },
    ).status_code == 409
    assert client.post(
        "/biology/models/coupled-mqc-mtupr/joint-nuisance-frontier",
        json={
            "data_scope": "synthetic_only",
            "context": _context(),
            "design_ids": ["nonexistent_design"],
            "run_nonlinear_profiles": False,
        },
    ).status_code == 422

    # 2) Competing hypothesis discrimination (H1 vs H2 vs H3) unit & API verification
    unit_hyp = evaluate_hypothesis_discrimination(
        initial=CoupledInitialState(),
        parameters=CoupledParameters(),
        inputs=inputs,
        design_ids=["ri10_k2_minimal_stress", "ri11_k3_proteostasis_plus_basal"],
        mc_seeds=[7],
        max_nfev=15,
        duration=5.0,
        dt=0.05,
    )
    assert unit_hyp["schema"] == HYPOTHESIS_DISCRIMINATION_SCHEMA
    assert unit_hyp["integration_release"] == "4.100.0-RI11"
    cmp_map = {item["design_id"]: item for item in unit_hyp["design_comparisons"]}
    assert (
        cmp_map["ri11_k3_proteostasis_plus_basal"]["min_pairwise_noncentrality"]
        > cmp_map["ri10_k2_minimal_stress"]["min_pairwise_noncentrality"]
    )
    assert cmp_map["ri11_k3_proteostasis_plus_basal"]["strong_bic_separability_unlocked"] is True
    assert cmp_map["ri11_k3_proteostasis_plus_basal"]["mc_accuracy"] == 1.0
    assert unit_hyp["recommended_discrimination_design"] == "ri11_k3_proteostasis_plus_basal"
    assert unit_hyp["calibration_gate"]["status"] == "blocked"
    assert unit_hyp["scientific_scope"]["simulated_outputs_are_not_measurements"] is True

    h_resp = client.post(
        "/biology/models/coupled-mqc-mtupr/hypothesis-discrimination",
        json={
            "run_id": "BIO-RI11-HYPDISC-TEST",
            "data_scope": "synthetic_only",
            "context": _context(),
            "inputs": {"environmental_stress": 0.80, "precursor_load": 0.45, "protein_synthesis_load": 0.40},
            "design_ids": ["ri10_k2_minimal_stress", "ri11_k3_proteostasis_plus_basal"],
            "mc_seeds": [7],
            "max_nfev": 15,
            "duration": 5.0,
            "dt": 0.05,
        },
    )
    assert h_resp.status_code == 201, h_resp.text
    h_body = h_resp.json()
    assert h_body["digest_valid"] is True
    assert h_body["integration_release"] == "4.100.0-RI11"
    assert h_body["hypothesis_discrimination"]["recommended_discrimination_design"] == "ri11_k3_proteostasis_plus_basal"
    assert client.get("/biology/runs/BIO-RI11-HYPDISC-TEST/lineage").json()["linkage_manifest_valid"] is True

    assert client.post(
        "/biology/models/coupled-mqc-mtupr/hypothesis-discrimination",
        json={
            "run_id": "BIO-RI11-HYPDISC-TEST",
            "data_scope": "synthetic_only",
            "context": _context(),
            "mc_seeds": [7],
        },
    ).status_code == 409
    assert client.post(
        "/biology/models/coupled-mqc-mtupr/hypothesis-discrimination",
        json={
            "data_scope": "synthetic_only",
            "context": _context(),
            "design_ids": ["unknown_design"],
        },
    ).status_code == 422


def _build_synthetic_ri11_workdir(workdir: Path) -> Path:
    """Create minimal GSE134986-shaped directory preserving lfcSE on CSVs while frozen RI5 ZIP omits lfcSE."""
    ref_dir = workdir / "reference" / "ensembl_97"
    analysis_dir = workdir / "analysis" / "historical-strict"
    bundle_dir = workdir / "api_bundles"
    ref_dir.mkdir(parents=True, exist_ok=True)
    analysis_dir.mkdir(parents=True, exist_ok=True)
    bundle_dir.mkdir(parents=True, exist_ok=True)

    gene_specs = [
        # (gid, sym, base_lfc, oma1_i, oma1_se, oma1_p, dele1_i, dele1_se, dele1_p, hri_i, hri_se, hri_p)
        (f"ENSG00000100{i:03d}", f"CORE{i:02d}", 1.8 + 0.1 * i, -(0.9 + 0.05 * i), 0.22, 1e-3, -(1.8 + 0.1 * i), 0.20, 1e-5, -(1.76 + 0.1 * i), 0.20, 1e-5)
        for i in range(1, 9)
    ] + [
        (f"ENSG00000200{i:03d}", f"SUB{i:02d}", 1.5 + 0.1 * i, -(0.75 + 0.05 * i), 0.22, 0.14, -(1.5 + 0.1 * i), 0.20, 2e-4, -(1.48 + 0.1 * i), 0.20, 2e-4)
        for i in range(1, 9)
    ] + [
        (f"ENSG00000300{i:03d}", f"BG{i:02d}", 0.02, -0.01, 0.25, 0.90, -0.02, 0.25, 0.90, -0.01, 0.25, 0.90)
        for i in range(1, 9)
    ]

    with (ref_dir / "gene_annotation.tsv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t")
        writer.writerow(["gene_id", "gene_symbol"])
        for row in gene_specs:
            writer.writerow([row[0], row[1]])

    de_header = ["gene_id", "contrast_id", "baseMean", "log2FoldChange", "lfcSE", "stat", "pvalue", "padj"]
    de_tables = {
        "supp_table_2_control_oligomycin_vs_untreated.csv": ("control_oligomycin_vs_untreated", 2, None, None),
        "supp_table_5_oma1_kd_oligomycin_vs_untreated.csv": ("oma1_kd_oligomycin_vs_untreated", 2, None, None),
        "supp_table_6_dele1_kd_oligomycin_vs_untreated.csv": ("dele1_kd_oligomycin_vs_untreated", 2, None, None),
        "supp_table_7_hri_kd_oligomycin_vs_untreated.csv": ("hri_kd_oligomycin_vs_untreated", 2, None, None),
        "factorial_interaction_OMA1_KD.csv": ("factorial_interaction_OMA1_KD", 3, 4, 5),
        "factorial_interaction_DELE1_KD.csv": ("factorial_interaction_DELE1_KD", 6, 7, 8),
        "factorial_interaction_HRI_KD.csv": ("factorial_interaction_HRI_KD", 9, 10, 11),
    }
    for fname, (cid, lfc_i, se_i, padj_i) in de_tables.items():
        with (analysis_dir / fname).open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(de_header)
            for row in gene_specs:
                padj = (1e-5 if not row[1].startswith("BG") else 0.9) if padj_i is None else row[padj_i]
                lfc = row[lfc_i] if fname == "supp_table_2_control_oligomycin_vs_untreated.csv" or padj_i is not None else row[lfc_i] * 0.5
                lfcse = 0.18 if se_i is None else row[se_i]
                writer.writerow([row[0], cid, "250.0", str(lfc), str(lfcse), "3.5", str(padj), str(padj)])

    # Multi-replicate samples showing elevated DELE1_KD__UNTREATED variance
    samples = [
        ("CU1", "CONTROL__UNTREATED", "R1", -0.10),
        ("CU2", "CONTROL__UNTREATED", "R2", 0.00),
        ("CU3", "CONTROL__UNTREATED", "R3", 0.10),
        ("OU1", "OMA1_KD__UNTREATED", "R4", -0.11),
        ("OU2", "OMA1_KD__UNTREATED", "R5", 0.00),
        ("OU3", "OMA1_KD__UNTREATED", "R6", 0.11),
        ("DU1", "DELE1_KD__UNTREATED", "R7", -0.28),
        ("DU2", "DELE1_KD__UNTREATED", "R8", 0.00),
        ("DU3", "DELE1_KD__UNTREATED", "R9", 0.28),
        ("HU1", "HRI_KD__UNTREATED", "R10", -0.14),
        ("HU2", "HRI_KD__UNTREATED", "R11", 0.00),
        ("HU3", "HRI_KD__UNTREATED", "R12", 0.14),
        ("CO1", "CONTROL__OLIGOMYCIN", "R13", -0.10),
        ("CO2", "CONTROL__OLIGOMYCIN", "R14", 0.00),
        ("CO3", "CONTROL__OLIGOMYCIN", "R15", 0.10),
        ("OO1", "OMA1_KD__OLIGOMYCIN", "R16", -0.10),
        ("OO2", "OMA1_KD__OLIGOMYCIN", "R17", 0.00),
        ("OO3", "OMA1_KD__OLIGOMYCIN", "R18", 0.10),
        ("DO1", "DELE1_KD__OLIGOMYCIN", "R19", -0.10),
        ("DO2", "DELE1_KD__OLIGOMYCIN", "R20", 0.00),
        ("DO3", "DELE1_KD__OLIGOMYCIN", "R21", 0.10),
        ("HO1", "HRI_KD__OLIGOMYCIN", "R22", -0.10),
        ("HO2", "HRI_KD__OLIGOMYCIN", "R23", 0.00),
        ("HO3", "HRI_KD__OLIGOMYCIN", "R24", 0.10),
    ]
    sm_buf = io.StringIO()
    sm_w = csv.writer(sm_buf)
    sm_w.writerow(["sample_id", "condition", "biological_replicate_id"])
    for sid, cond, rep, _ in samples:
        sm_w.writerow([sid, cond, rep])

    em_buf = io.StringIO()
    em_w = csv.writer(em_buf)
    em_w.writerow(["gene_id", "gene_symbol", *[s[0] for s in samples]])
    for idx, row in enumerate(gene_specs):
        em_w.writerow([row[0], row[1], *[str(round(8.0 + 0.05 * idx + s[3], 5)) for s in samples]])

    # Also write normalized_counts tables for DESeq2 two-group cross-check
    nc_groups = (
        ("CONTROL__UNTREATED", "CONTROL__OLIGOMYCIN", "supp_table_2_control_oligomycin_vs_untreated_normalized_counts.csv"),
        ("DELE1_KD__UNTREATED", "DELE1_KD__OLIGOMYCIN", "supp_table_6_dele1_kd_oligomycin_vs_untreated_normalized_counts.csv"),
    )
    for u_cond, o_cond, nc_name in nc_groups:
        grp_s = [s for s in samples if s[1] in {u_cond, o_cond}]
        with (analysis_dir / nc_name).open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["gene_id", *[s[0] for s in grp_s]])
            for idx, row in enumerate(gene_specs):
                writer.writerow([row[0], *[str(round(2.0 ** (8.0 + 0.05 * idx + s[3]), 4)) for s in grp_s]])

    # Frozen RI5 ZIP intentionally omits lfcSE to verify RI11 reconstructs lfcSE from analysis CSVs without mutating ZIP
    dr_buf = io.StringIO()
    dr_w = csv.writer(dr_buf)
    dr_w.writerow(["gene_id", "gene_symbol", "contrast_id", "log2FoldChange", "pvalue", "padj"])
    for row in gene_specs:
        dr_w.writerow([row[0], row[1], "control_oligomycin_vs_untreated", str(row[2]), "1e-5", "1e-5"])

    gmt_text = "\n".join(
        f"{sig_id}\t{spec['label']}\t" + "\t".join(spec["genes"])
        for sig_id, spec in SIGNATURES.items()
    ) + "\n"
    metadata = {
        "analysis_id": "TX-SYNTH-RI5-MULTI",
        "dataset_id": "GSE134986-SYNTH-RI11",
        "study_accession": "GSE134986",
        "organism": "Homo sapiens",
        "tissue": "HEK293T synthetic",
        "assay": "RNA-seq",
        "data_level": "log2_normalized",
        "normalization_method": "DESeq2",
        "reference_condition": "CONTROL__UNTREATED",
        "differential_method": "DESeq2",
        "differential_method_version": "1.20.0",
        "differential_design_formula": "~ perturbation * condition",
        "multiple_testing_method": "Benjamini-Hochberg",
        "fdr_threshold": 0.05,
        "absolute_log2_fold_change_threshold": 0.0,
        "gene_set_library_name": "SYNTHETIC_RI11_Panels",
        "gene_set_library_version": "1.0",
        "gene_set_license_reference": "synthetic_in_silico",
        "contrasts": [
            {"contrast_id": "control_oligomycin_vs_untreated", "numerator_condition": "CONTROL__OLIGOMYCIN", "denominator_condition": "CONTROL__UNTREATED"},
        ],
    }

    zip_path = bundle_dir / "GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        archive.writestr("metadata.json", json.dumps(metadata, indent=2).encode("utf-8"))
        archive.writestr("sample_manifest.csv", sm_buf.getvalue().encode("utf-8"))
        archive.writestr("expression_matrix.csv", em_buf.getvalue().encode("utf-8"))
        archive.writestr("differential_results.csv", dr_buf.getvalue().encode("utf-8"))
        archive.writestr("gene_sets.gmt", gmt_text.encode("utf-8"))
    return zip_path


def test_gse134986_ri11_script_end_to_end(tmp_path: Path):
    workdir = tmp_path / "gse134986_ri11"
    zip_path = _build_synthetic_ri11_workdir(workdir)
    zip_sha_before = _sha256_file(zip_path)

    subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/gse134986/workflow.py"),
            "--workdir",
            str(workdir),
            "heteroscedasticity-hypothesis-audit",
            "--mc-seeds",
            "7",
            "--frontier-grid-points",
            "5",
            "--frontier-max-nfev",
            "20",
            "--hypothesis-max-nfev",
            "15",
            "--duration",
            "5.0",
            "--dt",
            "0.05",
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    assert _sha256_file(zip_path) == zip_sha_before
    report_file = workdir / "reports" / "empirical_ri11_heteroscedasticity_and_model_selection.json"
    gmt_file = workdir / "reports" / "ri11_scaling_panels.gmt"
    assert report_file.is_file()
    assert gmt_file.is_file()

    report = json.loads(report_file.read_text(encoding="utf-8"))
    assert report["integration_release"] == "4.100.0-RI11"
    assert report["bundle_source_sha256_unmodified"] == zip_sha_before
    assert report["scientific_scope"]["statistics_computed_by_medusa"] is False
    assert report["scientific_scope"]["parameter_calibration_performed"] is False
    assert report["scientific_scope"]["simulated_outputs_are_not_measurements"] is True
    assert report["scientific_scope"]["clinical_use_authorized"] is False

    ext = report["api_catalog_extensions"]
    assert ext["transcriptomics_latest_extension"] == "4.104.0-RI15"
    assert ext["integrated_models_latest_extension"] == "4.104.0-RI15"
    assert ext["supports_replicate_dispersion_audit"] is True
    assert ext["supports_cross_arm_effect_scaling_audit"] is True
    assert ext["supports_joint_nuisance_frontier"] is True
    assert ext["supports_hypothesis_discrimination"] is True

    disp_sec = report["transcriptomics_replicate_dispersion"]
    assert disp_sec["audit_digest_valid"] is True
    assert disp_sec["report"]["max_variance_ratio_condition"] == "DELE1_KD__UNTREATED"
    assert "DELE1_KD__UNTREATED" in disp_sec["report"]["elevated_dispersion_conditions"]
    assert "DELE1_KD" in disp_sec["deseq2_within_genotype_crosscheck"]

    scale_sec = report["transcriptomics_cross_arm_effect_scaling"]
    assert scale_sec["audit_digest_valid"] is True
    assert len(scale_sec["report"]["summary"]["homogeneous_partial_attenuation_findings"]) >= 1

    frontier_sec = report["coupled_joint_nuisance_frontier"]
    assert frontier_sec["digest_valid"] is True
    assert frontier_sec["lineage_valid"] is True
    assert frontier_sec["report"]["recommended_frontier_unlock"]["design_id"] == "ri11_k3_proteostasis_plus_basal"

    hyp_sec = report["coupled_hypothesis_discrimination"]
    assert hyp_sec["digest_valid"] is True
    assert hyp_sec["lineage_valid"] is True
    assert hyp_sec["report"]["recommended_discrimination_design"] == "ri11_k3_proteostasis_plus_basal"

