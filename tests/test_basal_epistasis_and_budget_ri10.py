"""Unit, API, basal-vs-stress epistasis, minimal budget, and mode discriminability tests for V4.99.0-RI10."""
from __future__ import annotations

import csv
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
from medusa.biology.integrated.epistasis_design import (
    MINIMAL_BUDGET_SCHEMA,
    PERTURBATION_DISCRIMINATION_SCHEMA,
    evaluate_minimal_assay_budget,
    evaluate_perturbation_mode_discriminability,
)
from medusa.biology.integrated.perturbation import AttenuationModifiers
from medusa.transcriptomics.attenuation import (
    ATTENUATION_ENGINE_VERSION,
    evaluate_multi_arm_epistasis_decomposition,
    evaluate_perturbation_attenuation,
)
from medusa.transcriptomics.pipeline import SIGNATURES

ROOT = Path(__file__).resolve().parents[1]


def _context() -> dict[str, str]:
    return {
        "species": "Homo sapiens",
        "tissue": "HEK293T synthetic cell culture",
        "cell_type": "HEK293T",
        "model_system": "synthetic_in_silico",
        "condition": "RI10 minimal assay budget and perturbation mode discriminability test",
    }


def _fast_scenarios() -> list[tuple[str, AttenuationModifiers]]:
    return [
        ("baseline_stress", AttenuationModifiers()),
        (
            "oma1_kd_probe",
            AttenuationModifiers(
                stress_to_isr_scale=0.15,
                isr_activation_scale=0.25,
                mtupr_activation_scale=0.65,
                damage_to_import_scale=0.30,
            ),
        ),
        (
            "hri_kd_probe",
            AttenuationModifiers(
                stress_to_isr_scale=0.25,
                isr_activation_scale=0.20,
                mtupr_activation_scale=0.70,
                damage_to_import_scale=0.85,
            ),
        ),
    ]


def _scenario_payload() -> list[dict]:
    return [
        {"label": label, "modifiers": mods.__dict__}
        for label, mods in _fast_scenarios()
    ]


def test_minimal_assay_budget_math_and_api_persistence(client: TestClient):
    bio_status = client.get("/biology/integrated-models")
    assert bio_status.status_code == 200
    b_body = bio_status.json()
    assert b_body["latest_extension"] == "4.104.0-RI15"
    assert b_body["supports_minimal_assay_budget"] is True
    assert b_body["supports_perturbation_mode_discriminability"] is True

    # 1) Minimal assay budget proves bioenergetics + mitophagy pair reaches full boundedness with sparse timepoints.
    unit_budget = evaluate_minimal_assay_budget(
        initial=CoupledInitialState(),
        parameters=CoupledParameters(),
        inputs=CoupledInputs(environmental_stress=0.80, precursor_load=0.45, protein_synthesis_load=0.40),
        perturbation_scenarios=_fast_scenarios(),
        target_parameters=["energy_damage_sensitivity", "mitophagy_activation_rate"],
        nuisance_parameters=["energy_damage_sensitivity", "mitophagy_activation_rate"],
        candidate_assay_ids=["bioenergetics_ocr_atp", "mitochondrial_damage_mitophagy"],
        timepoint_schedules=[[0.15, 1.0], [0.15, 0.50, 1.0]],
        noise_sd=0.015,
        relative_span=0.65,
        grid_points=5,
        duration=8.0,
        dt=0.05,
        max_nfev=25,
        evaluate_k1_profiles=True,
        max_pair_profiles=1,
    )
    assert unit_budget["schema"] == MINIMAL_BUDGET_SCHEMA
    min_design = unit_budget["minimum_budget_design"]
    assert min_design["all_targets_practically_bounded"] is True
    assert set(min_design["minimal_assay_ids"]) == {"bioenergetics_ocr_atp", "mitochondrial_damage_mitophagy"}
    assert min_design["minimal_sample_fractions"] == [0.15, 1.0]
    assert min_design["scalar_observation_reduction_percent"] > 40.0
    assert unit_budget["calibration_gate"]["status"] == "blocked"
    assert unit_budget["scientific_scope"]["parameter_calibration_performed"] is False

    # 2) Guardrails: synthetic-only scope + odd grid_points + unknown assay_id
    bad_scope = client.post(
        "/biology/models/coupled-mqc-mtupr/minimal-assay-budget",
        json={"data_scope": "public_authorized", "context": _context()},
    )
    assert bad_scope.status_code == 422

    bad_grid = client.post(
        "/biology/models/coupled-mqc-mtupr/minimal-assay-budget",
        json={"context": _context(), "grid_points": 6},
    )
    assert bad_grid.status_code == 422

    bad_assay = client.post(
        "/biology/models/coupled-mqc-mtupr/minimal-assay-budget",
        json={"context": _context(), "candidate_assay_ids": ["nonexistent_assay"]},
    )
    assert bad_assay.status_code == 422

    # 3) Live persistence + lineage audit
    resp = client.post(
        "/biology/models/coupled-mqc-mtupr/minimal-assay-budget",
        json={
            "run_id": "BIO-RI10-BUDGET-TEST",
            "data_scope": "synthetic_only",
            "context": _context(),
            "inputs": {"environmental_stress": 0.80, "precursor_load": 0.45, "protein_synthesis_load": 0.40},
            "perturbation_scenarios": _scenario_payload(),
            "target_parameters": ["energy_damage_sensitivity", "mitophagy_activation_rate"],
            "nuisance_parameters": ["energy_damage_sensitivity", "mitophagy_activation_rate"],
            "candidate_assay_ids": ["bioenergetics_ocr_atp", "mitochondrial_damage_mitophagy"],
            "timepoint_schedules": [[0.15, 1.0], [0.15, 0.50, 1.0]],
            "grid_points": 5,
            "max_nfev": 25,
            "duration": 6.0,
            "dt": 0.05,
            "evaluate_k1_profiles": True,
            "max_pair_profiles": 1,
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["integration_release"] == "4.99.0-RI10"
    assert body["digest_valid"] is True
    assert body["parameter_calibration_performed"] is False
    assert body["clinical_use_authorized"] is False
    assert body["minimal_assay_budget"]["minimum_budget_design"]["all_targets_practically_bounded"] is True

    dup = client.post(
        "/biology/models/coupled-mqc-mtupr/minimal-assay-budget",
        json={
            "run_id": "BIO-RI10-BUDGET-TEST",
            "context": _context(),
            "target_parameters": ["energy_damage_sensitivity"],
            "nuisance_parameters": ["energy_damage_sensitivity"],
            "candidate_assay_ids": ["bioenergetics_ocr_atp"],
            "timepoint_schedules": [[0.15, 1.0]],
            "grid_points": 5,
            "max_nfev": 20,
            "duration": 4.0,
            "max_pair_profiles": 1,
        },
    )
    assert dup.status_code == 409

    lineage = client.get("/biology/runs/BIO-RI10-BUDGET-TEST/lineage")
    assert lineage.status_code == 200
    assert lineage.json()["digest_valid"] is True
    assert lineage.json()["linkage_manifest_valid"] is True


def test_perturbation_mode_discriminability_math_and_api(client: TestClient):
    unit_disc = evaluate_perturbation_mode_discriminability(
        initial=CoupledInitialState(),
        parameters=CoupledParameters(),
        inputs=CoupledInputs(environmental_stress=0.80, precursor_load=0.45, protein_synthesis_load=0.40),
        duration=8.0,
        dt=0.05,
        noise_sd=0.015,
    )
    assert unit_disc["schema"] == PERTURBATION_DISCRIMINATION_SCHEMA
    tx_layer = unit_disc["layers"]["transcript_proxies_only"]
    ml_layer = unit_disc["layers"]["multilayer_bioenergetic_proteostasis"]
    mb_layer = unit_disc["layers"]["minimal_mito_bio_budget"]
    assert mb_layer["minimum_pairwise_snr"] >= tx_layer["minimum_pairwise_snr"]
    assert ml_layer["minimum_pairwise_snr"] >= mb_layer["minimum_pairwise_snr"]

    gains_by_pair = {row["pair_id"]: row for row in unit_disc["cross_layer_gains"]}
    basal_pair = gains_by_pair["dele1_kd_stress_only_probe__vs__dele1_kd_basal_preshifted_probe"]
    assert basal_pair["gain_factor_vs_transcript_only"]["minimal_mito_bio_budget"] > 1.3
    assert basal_pair["gain_factor_vs_transcript_only"]["multilayer_bioenergetic_proteostasis"] > 1.5
    oma1_dele1_pair = gains_by_pair["oma1_kd_probe__vs__dele1_kd_stress_only_probe"]
    assert oma1_dele1_pair["transcript_only_snr"] < 3.0

    # Validation guard: duplicate mode labels or bad initial override
    bad_dup = client.post(
        "/biology/models/coupled-mqc-mtupr/perturbation-mode-discriminability",
        json={
            "context": _context(),
            "modes": [
                {"label": "dup_mode", "modifiers": {}},
                {"label": "dup_mode", "modifiers": {"isr_activation_scale": 0.4}},
            ],
        },
    )
    assert bad_dup.status_code == 422

    bad_init = client.post(
        "/biology/models/coupled-mqc-mtupr/perturbation-mode-discriminability",
        json={
            "context": _context(),
            "modes": [
                {"label": "m1", "modifiers": {}, "initial_overrides": {"unknown_state": 0.5}},
                {"label": "m2", "modifiers": {"isr_activation_scale": 0.4}},
            ],
        },
    )
    assert bad_init.status_code == 422

    resp = client.post(
        "/biology/models/coupled-mqc-mtupr/perturbation-mode-discriminability",
        json={
            "run_id": "BIO-RI10-MODEDISC-TEST",
            "data_scope": "synthetic_only",
            "context": _context(),
            "inputs": {"environmental_stress": 0.80, "precursor_load": 0.45, "protein_synthesis_load": 0.40},
            "duration": 6.0,
            "dt": 0.05,
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["integration_release"] == "4.99.0-RI10"
    assert body["digest_valid"] is True
    assert body["mode_discriminability"]["calibration_gate"]["status"] == "blocked"
    assert body["parameter_calibration_performed"] is False

    dup = client.post(
        "/biology/models/coupled-mqc-mtupr/perturbation-mode-discriminability",
        json={"run_id": "BIO-RI10-MODEDISC-TEST", "context": _context(), "duration": 4.0},
    )
    assert dup.status_code == 409

    lineage = client.get("/biology/runs/BIO-RI10-MODEDISC-TEST/lineage")
    assert lineage.status_code == 200
    assert lineage.json()["digest_valid"] is True
    assert lineage.json()["linkage_manifest_valid"] is True


def test_basal_decomposition_and_multi_arm_epistasis_penetrance_api(
    client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("MEDUSA_TRANSCRIPTOMICS_STORAGE", str(tmp_path / "tx_storage_ri10"))

    tx_status = client.get("/biology/transcriptomics")
    assert tx_status.status_code == 200
    t_body = tx_status.json()
    assert t_body["latest_extension"] == "4.104.0-RI15"
    assert t_body["supports_basal_perturbation_decomposition"] is True
    assert t_body["supports_epistasis_decomposition"] is True

    # Register approved dataset
    ds_resp = client.post(
        "/datasets",
        json={
            "dataset_id": "DS-RI10-EPISTASIS",
            "name": "Synthetic RI10 Basal & Epistasis Dataset",
            "version": "1.0",
            "source_type": "synthetic",
            "access_status": "approved",
            "authorization_reference": "SYNTH-RI10-AUTH",
            "license_reference": "CC0-SYNTHETIC",
            "protocol_code": "MEDUSA-RI10-TEST",
        },
    )
    assert ds_resp.status_code == 201

    # Construct 32 synthetic genes covering:
    # - 3-KD core: ATF3, ASNS, CHAC1 (pure stress attenuation) + SLC7A11 (basal shifted in DELE1)
    # - DELE1∩HRI without FDR-sig OMA1 (12 genes SUB01..SUB12): OMA1 has same negative sign & subthreshold padj=0.12
    # - DELE1-only de_novo_stress_sensitized (DN01..DN02) & basal-pre-shifted without baseline stress (BP01..BP02)
    # - Confounder DOX-shared (ATF3, SLC7A11) vs independent (ASNS, CHAC1, SUB01..SUB12)
    # - HRI-only divergent (DIV01..DIV03) + 12 background genes
    gene_specs = [
        # (gid, sym, base_oligo, base_padj, oma1_kd, oma1_inter, oma1_padj, oma1_basal, oma1_bpadj,
        #  dele1_kd, dele1_inter, dele1_padj, dele1_basal, dele1_bpadj,
        #  hri_kd, hri_inter, hri_padj, hri_basal, hri_bpadj, dox_lfc, dox_padj)
        ("G_ATF3", "ATF3", 2.4, 1e-6, 0.6, -1.8, 1e-4, 0.02, 0.9, 0.7, -1.7, 1e-4, 0.05, 0.85, 0.5, -1.9, 1e-4, 0.01, 0.9, 1.8, 1e-4),
        ("G_ASNS", "ASNS", 2.1, 1e-6, 0.5, -1.6, 1e-4, -0.04, 0.9, 0.6, -1.5, 1e-4, 0.10, 0.80, 0.4, -1.7, 1e-4, -0.02, 0.9, 0.05, 0.9),
        ("G_CHAC1", "CHAC1", 2.6, 1e-6, 0.7, -1.9, 1e-4, 0.03, 0.9, 0.8, -1.8, 1e-4, 0.04, 0.90, 0.6, -2.0, 1e-4, 0.03, 0.9, -0.02, 0.95),
        ("G_SLC7A11", "SLC7A11", 2.0, 1e-5, 0.5, -1.5, 1e-4, -0.05, 0.85, 0.4, -1.6, 1e-4, 1.35, 1e-4, 0.5, -1.5, 1e-4, 0.02, 0.9, 1.6, 1e-4),
        ("G_DN01", "DN01", 0.1, 0.85, 0.05, -0.05, 0.85, 0.02, 0.9, -1.1, -1.2, 2e-4, 0.05, 0.85, 0.04, -0.06, 0.8, 0.01, 0.9, 0.02, 0.9),
        ("G_DN02", "DN02", -0.08, 0.88, -0.04, 0.04, 0.88, 0.01, 0.9, 1.2, 1.28, 3e-4, -0.03, 0.90, -0.02, 0.06, 0.8, 0.02, 0.9, -0.01, 0.9),
        ("G_BP01", "BP01", 0.06, 0.90, 0.05, -0.01, 0.9, 0.02, 0.9, -1.3, -1.36, 1e-4, 1.15, 5e-4, 0.02, -0.04, 0.9, 0.03, 0.9, 0.02, 0.9),
        ("G_BP02", "BP02", -0.05, 0.92, -0.04, 0.01, 0.9, -0.01, 0.9, 1.1, 1.15, 2e-4, -1.20, 4e-4, -0.02, 0.03, 0.9, -0.02, 0.9, 0.01, 0.95),
    ] + [
        (f"G_SUB{i:02d}", f"SUB{i:02d}", 1.7, 1e-4, 1.0, -0.7, 0.12, 0.02, 0.9, 0.4, -1.3, 5e-4, 0.03, 0.9, 0.3, -1.4, 4e-4, 0.01, 0.9, 0.05, 0.85)
        for i in range(1, 13)
    ] + [
        (f"G_DIV{i:02d}", f"DIV{i:02d}", 1.5, 1e-4, 1.6, 0.1, 0.85, 0.01, 0.9, 1.55, 0.05, 0.88, 0.02, 0.9, 0.2, -1.3, 5e-4, 0.01, 0.9, 0.02, 0.9)
        for i in range(1, 4)
    ] + [
        (f"G_BG{i:02d}", f"BG{i:02d}", 0.04, 0.9, 0.03, -0.01, 0.9, 0.01, 0.9, 0.02, -0.02, 0.9, 0.02, 0.9, 0.03, -0.01, 0.9, 0.01, 0.9, 0.02, 0.9)
        for i in range(1, 13)
    ]

    samples = [
        ("S1", "ctrl_u", "R1"),
        ("S2", "ctrl_o", "R2"),
        ("S3", "dele1_u", "R3"),
        ("S4", "dele1_o", "R4"),
        ("S5", "oma1_u", "R5"),
        ("S6", "oma1_o", "R6"),
        ("S7", "hri_u", "R7"),
        ("S8", "hri_o", "R8"),
        ("S9", "ctrl_dox", "R9"),
    ]
    sm_buf = io.StringIO()
    sm_w = csv.writer(sm_buf)
    sm_w.writerow(["sample_id", "condition", "biological_replicate_id"])
    sm_w.writerows(samples)

    em_buf = io.StringIO()
    em_w = csv.writer(em_buf)
    em_w.writerow(["gene_id", "gene_symbol", *[s[0] for s in samples]])
    for idx, row in enumerate(gene_specs):
        em_w.writerow([row[0], row[1], *[str(50.0 + idx) for _ in samples]])

    contrasts = [
        ("control_oligomycin_vs_untreated", "ctrl_o", "ctrl_u", 2, 3),
        ("oma1_kd_oligomycin_vs_untreated", "oma1_o", "ctrl_u", 4, 3),
        ("factorial_interaction_OMA1_KD", "oma1_o", "ctrl_o", 5, 6),
        ("factorial_baseline_OMA1_KD_vs_control", "oma1_u", "ctrl_u", 7, 8),
        ("dele1_kd_oligomycin_vs_untreated", "dele1_o", "ctrl_u", 9, 3),
        ("factorial_interaction_DELE1_KD", "dele1_o", "ctrl_o", 10, 11),
        ("factorial_baseline_DELE1_KD_vs_control", "dele1_u", "ctrl_u", 12, 13),
        ("hri_kd_oligomycin_vs_untreated", "hri_o", "ctrl_u", 14, 3),
        ("factorial_interaction_HRI_KD", "hri_o", "ctrl_o", 15, 16),
        ("factorial_baseline_HRI_KD_vs_control", "hri_u", "ctrl_u", 17, 18),
        ("control_dox50_vs_dox0", "ctrl_dox", "ctrl_u", 19, 20),
    ]
    dr_buf = io.StringIO()
    dr_w = csv.writer(dr_buf)
    dr_w.writerow(["gene_id", "gene_symbol", "contrast_id", "log2FoldChange", "pvalue", "padj"])
    for cid, _, _, lfc_idx, padj_idx in contrasts:
        for row in gene_specs:
            dr_w.writerow([row[0], row[1], cid, str(row[lfc_idx]), str(row[padj_idx]), str(row[padj_idx])])

    gmt_text = (
        "CORE_PANEL\tSynthetic 3-KD core\tATF3\tASNS\tCHAC1\tSLC7A11\n"
        "SUBTHRESHOLD_OMA1_PANEL\tDELE1-HRI overlap with subthreshold OMA1\tSUB01\tSUB02\tSUB03\tSUB04\n"
        "DELE1_BASAL_PANEL\tDELE1 basally shifted set\tSLC7A11\tBP01\tBP02\n"
    )
    metadata = {
        "analysis_id": "TX-RI10-EPI-TEST",
        "dataset_id": "DS-RI10-EPISTASIS",
        "study_accession": "SYNTH-RI10",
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
        "gene_set_library_name": "SYNTHETIC_RI10_PANELS",
        "gene_set_library_version": "1.0",
        "gene_set_license_reference": "CC0-SYNTHETIC",
        "contrasts": [
            {"contrast_id": cid, "numerator_condition": num, "denominator_condition": den}
            for cid, num, den, _, _ in contrasts
        ],
    }

    up_resp = client.post(
        "/biology/transcriptomics/analyses",
        data={"metadata_json": json.dumps(metadata), "ora_all_contrasts": "true"},
        files={
            "sample_manifest_file": ("sample_manifest.csv", sm_buf.getvalue().encode("utf-8"), "text/csv"),
            "expression_matrix_file": ("expression_matrix.csv", em_buf.getvalue().encode("utf-8"), "text/csv"),
            "differential_results_file": ("differential_results.csv", dr_buf.getvalue().encode("utf-8"), "text/csv"),
            "gene_sets_file": ("gene_sets.gmt", gmt_text.encode("utf-8"), "text/plain"),
        },
    )
    assert up_resp.status_code == 201, up_resp.text

    # 1) Single-arm InterpretiveAudit with basal_perturbation_contrast_id
    bad_basal_audit = client.post(
        "/biology/transcriptomics/audits",
        json={
            "analysis_id": "TX-RI10-EPI-TEST",
            "baseline_contrast_id": "control_oligomycin_vs_untreated",
            "perturbed_contrast_id": "dele1_kd_oligomycin_vs_untreated",
            "basal_perturbation_contrast_id": "control_oligomycin_vs_untreated",
        },
    )
    assert bad_basal_audit.status_code == 422

    audit_resp = client.post(
        "/biology/transcriptomics/audits",
        json={
            "audit_id": "TXA-RI10-DELE1-BASAL",
            "analysis_id": "TX-RI10-EPI-TEST",
            "baseline_contrast_id": "control_oligomycin_vs_untreated",
            "perturbed_contrast_id": "dele1_kd_oligomycin_vs_untreated",
            "interaction_contrast_id": "factorial_interaction_DELE1_KD",
            "confounder_contrast_id": "control_dox50_vs_dox0",
            "basal_perturbation_contrast_id": "factorial_baseline_DELE1_KD_vs_control",
            "include_uploaded_gene_sets": True,
        },
    )
    assert audit_resp.status_code == 201, audit_resp.text
    a_body = audit_resp.json()
    assert a_body["audit_digest_valid"] is True
    atten = a_body["report"]["attenuation_summary"]
    assert atten["engine_version"] == ATTENUATION_ENGINE_VERSION == "0.9.0-ri15"
    basal_dec = atten["basal_perturbation_decomposition"]
    assert basal_dec["basal_significant_count"] == 3
    assert basal_dec["stratum_counts"]["pure_stress_attenuation"] == 15
    assert basal_dec["stratum_counts"]["basal_knockdown_pre_shifted_with_baseline_and_interaction"] == 1
    assert basal_dec["stratum_counts"]["basal_knockdown_pre_shifted_interaction_without_baseline"] == 2
    assert basal_dec["stratum_counts"]["de_novo_stress_sensitized"] == 2

    # 2) Multi-arm EpistasisDecomposition API + quantitative subthreshold penetrance
    bad_epi = client.post(
        "/biology/transcriptomics/epistasis-decomposition",
        json={
            "analysis_id": "TX-RI10-EPI-TEST",
            "baseline_contrast_id": "control_oligomycin_vs_untreated",
            "subthreshold_padj_cutoff": 0.01,
            "fdr_threshold": 0.05,
            "arms": [
                {"arm_id": "A1", "perturbed_contrast_id": "oma1_kd_oligomycin_vs_untreated", "interaction_contrast_id": "factorial_interaction_OMA1_KD"},
                {"arm_id": "A2", "perturbed_contrast_id": "dele1_kd_oligomycin_vs_untreated", "interaction_contrast_id": "factorial_interaction_DELE1_KD"},
            ],
        },
    )
    assert bad_epi.status_code == 422

    epi_payload = {
        "audit_id": "TXE-RI10-3KD-SYNTH",
        "analysis_id": "TX-RI10-EPI-TEST",
        "baseline_contrast_id": "control_oligomycin_vs_untreated",
        "confounder_contrast_id": "control_dox50_vs_dox0",
        "fdr_threshold": 0.05,
        "subthreshold_padj_cutoff": 0.20,
        "include_uploaded_gene_sets": True,
        "arms": [
            {
                "arm_id": "OMA1_KD",
                "perturbed_contrast_id": "oma1_kd_oligomycin_vs_untreated",
                "interaction_contrast_id": "factorial_interaction_OMA1_KD",
                "basal_perturbation_contrast_id": "factorial_baseline_OMA1_KD_vs_control",
            },
            {
                "arm_id": "DELE1_KD",
                "perturbed_contrast_id": "dele1_kd_oligomycin_vs_untreated",
                "interaction_contrast_id": "factorial_interaction_DELE1_KD",
                "basal_perturbation_contrast_id": "factorial_baseline_DELE1_KD_vs_control",
            },
            {
                "arm_id": "HRI_KD",
                "perturbed_contrast_id": "hri_kd_oligomycin_vs_untreated",
                "interaction_contrast_id": "factorial_interaction_HRI_KD",
                "basal_perturbation_contrast_id": "factorial_baseline_HRI_KD_vs_control",
            },
        ],
    }
    epi_resp = client.post("/biology/transcriptomics/epistasis-decomposition", json=epi_payload)
    assert epi_resp.status_code == 201, epi_resp.text
    epi_body = epi_resp.json()
    assert epi_body["audit_digest_valid"] is True
    assert epi_body["immutable"] is True

    # Reload via existing GET /audits/{audit_id} confirms digest & immutability
    reloaded = client.get("/biology/transcriptomics/audits/TXE-RI10-3KD-SYNTH")
    assert reloaded.status_code == 200
    assert reloaded.json()["audit_digest_valid"] is True

    epi_rep = epi_body["report"]
    assert epi_rep["calibration_gate"]["status"] == "blocked"
    assert epi_rep["scientific_scope"]["parameter_calibration_performed"] is False
    parts = {p["partition_id"]: p for p in epi_rep["combinatorial_epistasis_partitions"]}

    core_part = parts["OMA1_KD+DELE1_KD+HRI_KD"]
    assert core_part["gene_count"] == 4
    assert core_part["per_arm_basal_significant_counts"]["DELE1_KD"] == 1
    assert core_part["confounder_significant_count"] == 2

    sub_part = parts["DELE1_KD+HRI_KD"]
    assert sub_part["gene_count"] == 12
    miss_oma1 = sub_part["missing_arm_subthreshold_penetrance"][0]
    assert miss_oma1["missing_arm"] == "OMA1_KD"
    assert miss_oma1["same_sign_in_missing_arm_count"] == 12
    assert miss_oma1["same_sign_fraction"] == 1.0
    assert miss_oma1["missing_arm_same_sign_and_subthreshold_count"] == 12
    assert miss_oma1["penetrance_classification"] == "predominantly_quantitative_subthreshold_penetrance"
    assert miss_oma1["two_sided_binomial_sign_test_pvalue"] < 0.001

    hri_only = parts["HRI_KD"]
    assert hri_only["gene_count"] == 3
    for row in hri_only["missing_arm_subthreshold_penetrance"]:
        assert row["penetrance_classification"] == "arm_selective_or_qualitatively_divergent"


def _build_synthetic_ri10_workdir(workdir: Path) -> None:
    """Create minimal DESeq2 CSVs including factorial_baseline_*_KD_vs_control and RI5 ZIP for CLI testing."""
    ref_dir = workdir / "reference" / "ensembl_97"
    analysis_dir = workdir / "analysis" / "historical-strict"
    bundle_dir = workdir / "api_bundles"
    ref_dir.mkdir(parents=True, exist_ok=True)
    analysis_dir.mkdir(parents=True, exist_ok=True)
    bundle_dir.mkdir(parents=True, exist_ok=True)

    # 20 genes covering core, DELE1 basal remodeling, and DELE1∩HRI subthreshold OMA1 penetrance
    gene_specs = [
        # (gid, sym, base_lfc, oma1_i, oma1_p, oma1_b, oma1_bp, dele1_i, dele1_p, dele1_b, dele1_bp, hri_i, hri_p, hri_b, hri_bp, dox_l, dox_p)
        ("ENSG00000151012", "SLC7A11", 1.8, -1.4, 1e-4, 0.02, 0.9, -1.5, 1e-4, 1.3, 1e-4, -1.6, 1e-4, 0.01, 0.9, 1.5, 1e-3),
        ("ENSG00000130766", "SESN2", 2.0, -1.5, 1e-4, 0.01, 0.9, -1.6, 1e-4, 0.03, 0.9, -1.4, 1e-4, 0.02, 0.9, 1.7, 1e-3),
        ("ENSG00000104549", "SQLE", -1.1, 0.9, 5e-4, 0.01, 0.9, 0.9, 5e-4, 0.02, 0.9, 1.0, 5e-4, 0.01, 0.9, -0.02, 0.9),
        ("ENSG00000112972", "BP01", 0.05, 0.01, 0.9, 0.01, 0.9, -1.2, 1e-4, 1.1, 1e-4, 0.01, 0.9, 0.01, 0.9, 0.01, 0.9),
        ("ENSG00000113739", "DN01", 0.04, 0.01, 0.9, 0.01, 0.9, -1.1, 1e-4, 0.02, 0.9, 0.01, 0.9, 0.01, 0.9, 0.01, 0.9),
    ] + [
        (f"ENSG00000800{idx:03d}", f"SUB{idx:02d}", 1.6, -0.65, 0.11, 0.01, 0.9, -1.25, 2e-4, 0.02, 0.9, -1.30, 2e-4, 0.01, 0.9, 0.02, 0.9)
        for idx in range(1, 7)
    ] + [
        (f"ENSG00000900{idx:03d}", f"BG{idx:02d}", 0.03, -0.01, 0.9, 0.01, 0.9, -0.02, 0.9, 0.02, 0.9, -0.01, 0.9, 0.01, 0.9, 0.01, 0.9)
        for idx in range(1, 10)
    ]

    with (ref_dir / "gene_annotation.tsv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t")
        writer.writerow(["gene_id", "gene_symbol"])
        for row in gene_specs:
            writer.writerow([row[0], row[1]])

    header = ["gene_id", "contrast_id", "baseMean", "log2FoldChange", "lfcSE", "stat", "pvalue", "padj"]
    tables = {
        "supp_table_2_control_oligomycin_vs_untreated.csv": ("control_oligomycin_vs_untreated", 2, None),
        "factorial_interaction_OMA1_KD.csv": ("factorial_interaction_OMA1_KD", 3, 4),
        "factorial_baseline_OMA1_KD_vs_control.csv": ("factorial_baseline_OMA1_KD_vs_control", 5, 6),
        "factorial_interaction_DELE1_KD.csv": ("factorial_interaction_DELE1_KD", 7, 8),
        "factorial_baseline_DELE1_KD_vs_control.csv": ("factorial_baseline_DELE1_KD_vs_control", 9, 10),
        "factorial_interaction_HRI_KD.csv": ("factorial_interaction_HRI_KD", 11, 12),
        "factorial_baseline_HRI_KD_vs_control.csv": ("factorial_baseline_HRI_KD_vs_control", 13, 14),
        "supp_table_1_dox50_vs_dox0.csv": ("control_dox50_vs_dox0", 15, 16),
    }
    for fname, (cid, lfc_idx, padj_idx) in tables.items():
        with (analysis_dir / fname).open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(header)
            for row in gene_specs:
                padj = 1e-4 if (padj_idx is None and row[1] not in {"BP01", "DN01"} and not row[1].startswith("BG")) else (0.9 if padj_idx is None else row[padj_idx])
                writer.writerow([row[0], cid, "200.0", str(row[lfc_idx]), "0.2", "3.0", str(padj), str(padj)])

    samples = [
        ("S1", "CONTROL__UNTREATED", "R1"),
        ("S2", "CONTROL__OLIGOMYCIN", "R2"),
        ("S3", "OMA1_KD__OLIGOMYCIN", "R3"),
        ("S4", "DELE1_KD__OLIGOMYCIN", "R4"),
        ("S5", "HRI_KD__OLIGOMYCIN", "R5"),
        ("S6", "OMA1_KD__UNTREATED", "R6"),
        ("S7", "DELE1_KD__UNTREATED", "R7"),
        ("S8", "HRI_KD__UNTREATED", "R8"),
        ("S9", "CONTROL__DOX_0", "R9"),
        ("S10", "CONTROL__DOX_50", "R10"),
    ]
    sm_buf = io.StringIO()
    sm_w = csv.writer(sm_buf)
    sm_w.writerow(["sample_id", "condition", "biological_replicate_id"])
    sm_w.writerows(samples)

    em_buf = io.StringIO()
    em_w = csv.writer(em_buf)
    em_w.writerow(["gene_id", "gene_symbol", *[s[0] for s in samples]])
    for idx, row in enumerate(gene_specs):
        em_w.writerow([row[0], row[1], *[str(80 + idx) for _ in samples]])

    dr_buf = io.StringIO()
    dr_w = csv.writer(dr_buf)
    dr_w.writerow(["gene_id", "gene_symbol", "contrast_id", "log2FoldChange", "pvalue", "padj"])
    for row in gene_specs:
        gid, sym, base_lfc = row[0], row[1], row[2]
        base_p = 1e-4 if (sym not in {"BP01", "DN01"} and not sym.startswith("BG")) else 0.9
        dr_w.writerow([gid, sym, "control_oligomycin_vs_untreated", str(base_lfc), str(base_p), str(base_p)])
        dr_w.writerow([gid, sym, "oma1_kd_oligomycin_vs_untreated", str(base_lfc + row[3]), "1e-3", "1e-3"])
        dr_w.writerow([gid, sym, "dele1_kd_oligomycin_vs_untreated", str(base_lfc + row[7]), "1e-3", "1e-3"])
        dr_w.writerow([gid, sym, "hri_kd_oligomycin_vs_untreated", str(base_lfc + row[11]), "1e-3", "1e-3"])
        dr_w.writerow([gid, sym, "factorial_interaction_OMA1_KD", str(row[3]), str(row[4]), str(row[4])])
        dr_w.writerow([gid, sym, "factorial_interaction_DELE1_KD", str(row[7]), str(row[8]), str(row[8])])
        dr_w.writerow([gid, sym, "factorial_interaction_HRI_KD", str(row[11]), str(row[12]), str(row[12])])
        dr_w.writerow([gid, sym, "control_dox50_vs_dox0", str(row[15]), str(row[16]), str(row[16])])

    gmt_text = "\n".join(
        f"{sig_id}\t{spec['label']}\t" + "\t".join(spec["genes"])
        for sig_id, spec in SIGNATURES.items()
    ) + "\n"
    metadata = {
        "analysis_id": "TX-SYNTH-RI5-MULTI",
        "dataset_id": "GSE134986-SYNTH-RI10",
        "study_accession": "GSE134986",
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
        "gene_set_library_name": "SYNTHETIC_RI10_Panels",
        "gene_set_library_version": "1.0",
        "gene_set_license_reference": "synthetic_in_silico",
        "contrasts": [
            {"contrast_id": "control_oligomycin_vs_untreated", "numerator_condition": "CONTROL__OLIGOMYCIN", "denominator_condition": "CONTROL__UNTREATED"},
            {"contrast_id": "oma1_kd_oligomycin_vs_untreated", "numerator_condition": "OMA1_KD__OLIGOMYCIN", "denominator_condition": "OMA1_KD__UNTREATED"},
            {"contrast_id": "dele1_kd_oligomycin_vs_untreated", "numerator_condition": "DELE1_KD__OLIGOMYCIN", "denominator_condition": "DELE1_KD__UNTREATED"},
            {"contrast_id": "hri_kd_oligomycin_vs_untreated", "numerator_condition": "HRI_KD__OLIGOMYCIN", "denominator_condition": "HRI_KD__UNTREATED"},
            {"contrast_id": "factorial_interaction_OMA1_KD", "numerator_condition": "OMA1_KD__OLIGOMYCIN", "denominator_condition": "CONTROL__OLIGOMYCIN"},
            {"contrast_id": "factorial_interaction_DELE1_KD", "numerator_condition": "DELE1_KD__OLIGOMYCIN", "denominator_condition": "CONTROL__OLIGOMYCIN"},
            {"contrast_id": "factorial_interaction_HRI_KD", "numerator_condition": "HRI_KD__OLIGOMYCIN", "denominator_condition": "CONTROL__OLIGOMYCIN"},
            {"contrast_id": "control_dox50_vs_dox0", "numerator_condition": "CONTROL__DOX_50", "denominator_condition": "CONTROL__DOX_0"},
        ],
    }

    with zipfile.ZipFile(bundle_dir / "GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip", "w") as archive:
        archive.writestr("metadata.json", json.dumps(metadata, indent=2).encode("utf-8"))
        archive.writestr("sample_manifest.csv", sm_buf.getvalue().encode("utf-8"))
        archive.writestr("expression_matrix.csv", em_buf.getvalue().encode("utf-8"))
        archive.writestr("differential_results.csv", dr_buf.getvalue().encode("utf-8"))
        archive.writestr("gene_sets.gmt", gmt_text.encode("utf-8"))


def test_epistasis_budget_audit_cli_end_to_end(tmp_path: Path):
    workdir = tmp_path / "gse134986_ri10"
    _build_synthetic_ri10_workdir(workdir)

    subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/gse134986/workflow.py"),
            "--workdir",
            str(workdir),
            "epistasis-budget-audit",
            "--target-parameters",
            "energy_damage_sensitivity",
            "mitophagy_activation_rate",
            "--grid-points",
            "5",
            "--max-nfev",
            "20",
            "--duration",
            "5.0",
            "--dt",
            "0.05",
            "--skip-k1-profiles",
            "--max-pair-profiles",
            "1",
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    report = json.loads((workdir / "reports" / "empirical_ri10_basal_epistasis_and_budget.json").read_text(encoding="utf-8"))
    assert report["integration_release"] == "4.99.0-RI10"
    assert report["scientific_scope"]["statistics_computed_by_medusa"] is False
    assert report["scientific_scope"]["parameter_calibration_performed"] is False
    assert report["scientific_scope"]["clinical_use_authorized"] is False
    assert set(report["added_basal_knockdown_contrasts"]) == {
        "factorial_baseline_OMA1_KD_vs_control",
        "factorial_baseline_DELE1_KD_vs_control",
        "factorial_baseline_HRI_KD_vs_control",
    }
    assert (workdir / "reports" / "ri10_basal_stress_panels.gmt").is_file()
    derived = report["derived_gmt_summary"]["derived_ri10_sets"]
    assert set(derived["DELE1_HRI_NON_OMA1_OVERLAP"]["genes"]) == {f"SUB{i:02d}" for i in range(1, 7)}
    assert set(derived["DELE1_BASAL_AND_INTERACTION_PRESHIFTED"]["genes"]) == {"BP01", "SLC7A11"}
    assert set(derived["DELE1_DE_NOVO_STRESS_SENSITIZED"]["genes"]) == {"DN01"}

    live = report["live_ri10_api_audit"]
    assert Path(live["isolated_sqlite_db"]).is_file()
    assert live["api_catalog_extensions"]["transcriptomics_latest_extension"] == "4.104.0-RI15"
    assert live["api_catalog_extensions"]["integrated_models_latest_extension"] == "4.104.0-RI15"
    assert "factorial_interaction_DELE1_KD" in live["derived_ri10_ora_enrichment"]
    assert "DELE1_HRI_NON_OMA1_OVERLAP" in live["derived_ri10_ora_enrichment"]["factorial_interaction_DELE1_KD"]
    assert live["epistasis_decomposition_audit"]["audit_digest_valid"] is True
    assert live["minimal_assay_budget_run"]["digest_valid"] is True
    assert live["minimal_assay_budget_run"]["linkage_manifest_valid"] is True
    assert live["mode_discriminability_run"]["digest_valid"] is True
    assert live["mode_discriminability_run"]["linkage_manifest_valid"] is True
