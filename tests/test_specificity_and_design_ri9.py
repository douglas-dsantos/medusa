"""Unit, API, GMT confounder-specificity, and design-optimization tests for V4.98.0-RI9."""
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
from medusa.biology.integrated.design_optimizer import (
    ATOMIC_ASSAY_IDS,
    MULTI_STRESS_DESIGN_SCHEMA,
    NOISE_SWEEP_SCHEMA,
    SEQUENTIAL_SCHEDULE_SCHEMA,
    evaluate_multi_stress_practical_identifiability,
    optimize_sequential_assay_schedule,
    sweep_practical_identifiability_noise,
)
from medusa.biology.integrated.perturbation import AttenuationModifiers
from medusa.transcriptomics.attenuation import (
    ATTENUATION_ENGINE_VERSION,
    evaluate_perturbation_attenuation,
)
from medusa.transcriptomics.pipeline import SIGNATURES, parse_gmt_bytes

ROOT = Path(__file__).resolve().parents[1]


def _context() -> dict[str, str]:
    return {
        "species": "Homo sapiens",
        "tissue": "HEK293T synthetic cell culture",
        "cell_type": "HEK293T",
        "model_system": "synthetic_in_silico",
        "condition": "RI9 multi-dose design optimization and confounder specificity test",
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


def test_design_optimizer_multi_dose_schedule_and_noise_sweep_api(client: TestClient):
    bio_status = client.get("/biology/integrated-models")
    assert bio_status.status_code == 200
    b_body = bio_status.json()
    assert b_body["latest_extension"] == "4.104.0-RI15"
    assert b_body["supports_design_optimization"] is True
    assert b_body["supports_noise_breakdown_sweep"] is True

    # 1) Multi-dose + early kinetics resolves stress_to_isr_coupling over single-dose coarse baseline.
    design_cmp = evaluate_multi_stress_practical_identifiability(
        initial=CoupledInitialState(),
        parameters=CoupledParameters(),
        inputs=CoupledInputs(environmental_stress=0.80),
        perturbation_scenarios=_fast_scenarios(),
        target_parameters=["stress_to_isr_coupling", "energy_damage_sensitivity"],
        nuisance_parameters=[
            "stress_to_isr_coupling",
            "energy_damage_sensitivity",
            "damage_rate",
            "mitophagy_activation_rate",
        ],
        relative_span=0.65,
        grid_points=5,
        duration=10.0,
        dt=0.05,
        max_nfev=25,
    )
    assert design_cmp["schema"] == MULTI_STRESS_DESIGN_SCHEMA
    assert design_cmp["calibration_gate"]["status"] == "blocked"
    assert design_cmp["scientific_scope"]["parameter_calibration_performed"] is False
    cmp_sum = design_cmp["comparative_summary"]
    assert cmp_sum["bounded_count_optimized_multilayer"] >= cmp_sum["bounded_count_baseline_multilayer"]
    assert (
        cmp_sum["per_parameter_gain"]["stress_to_isr_coupling"]["optimized_multi_dose_multilayer_classification"]
        == "practically_identifiable_bounded"
    )
    assert (
        cmp_sum["per_parameter_gain"]["energy_damage_sensitivity"]["optimized_multi_dose_transcript_only_classification"]
        == "practically_unidentifiable_flat"
    )

    # 2) Sequential greedy assay scheduler returns atomic non-duplicate steps with positive D-optimality gains.
    schedule = optimize_sequential_assay_schedule(
        initial=CoupledInitialState(),
        parameters=CoupledParameters(),
        inputs=CoupledInputs(environmental_stress=0.80),
        stress_levels=[0.25, 0.80],
        perturbation_scenarios=_fast_scenarios(),
        sample_fractions=[0.05, 0.15, 0.35, 0.70, 1.0],
        duration=5.0,
        dt=0.02,
        max_output_points=101,
    )
    assert schedule["schema"] == SEQUENTIAL_SCHEDULE_SCHEMA
    assert schedule["recommended_acquisition_order"] == [s["selected_assay_id"] for s in schedule["steps"]]
    assert set(schedule["recommended_acquisition_order"]) == set(ATOMIC_ASSAY_IDS)
    assert all(s["marginal_delta_log10_d_optimality"] > 0 for s in schedule["steps"])
    assert schedule["steps"][-1]["cumulative_nullspace_dimension"] == 0

    # 3) API contract guards and persistence for /design-optimization & /noise-breakdown-sweep.
    bad_scope = client.post(
        "/biology/models/coupled-mqc-mtupr/design-optimization",
        json={"data_scope": "public_authorized", "context": _context()},
    )
    assert bad_scope.status_code == 422

    bad_noise = client.post(
        "/biology/models/coupled-mqc-mtupr/noise-breakdown-sweep",
        json={"data_scope": "synthetic_only", "context": _context(), "noise_sd_levels": [0.015]},
    )
    assert bad_noise.status_code == 422

    opt_resp = client.post(
        "/biology/models/coupled-mqc-mtupr/design-optimization",
        json={
            "run_id": "BIO-RI9-DESIGN-OPT-TEST",
            "data_scope": "synthetic_only",
            "context": _context(),
            "inputs": {"environmental_stress": 0.80, "precursor_load": 0.45, "protein_synthesis_load": 0.40},
            "perturbation_scenarios": _scenario_payload(),
            "target_parameters": ["energy_damage_sensitivity"],
            "nuisance_parameters": ["energy_damage_sensitivity", "damage_rate"],
            "schedule_max_steps": 2,
            "grid_points": 5,
            "max_nfev": 25,
            "duration": 5.0,
            "dt": 0.05,
            "max_output_points": 101,
        },
    )
    assert opt_resp.status_code == 201, opt_resp.text
    opt_body = opt_resp.json()
    assert opt_body["integration_release"] == "4.98.0-RI9"
    assert opt_body["digest_valid"] is True
    assert opt_body["parameter_calibration_performed"] is False
    assert len(opt_body["design_optimization"]["sequential_assay_schedule"]["steps"]) == 2

    dup_opt = client.post(
        "/biology/models/coupled-mqc-mtupr/design-optimization",
        json={
            "run_id": "BIO-RI9-DESIGN-OPT-TEST",
            "context": _context(),
            "target_parameters": ["energy_damage_sensitivity"],
            "nuisance_parameters": ["energy_damage_sensitivity"],
            "grid_points": 5,
            "max_nfev": 20,
            "duration": 3.0,
        },
    )
    assert dup_opt.status_code == 409

    opt_lineage = client.get("/biology/runs/BIO-RI9-DESIGN-OPT-TEST/lineage")
    assert opt_lineage.status_code == 200
    assert opt_lineage.json()["digest_valid"] is True
    assert opt_lineage.json()["linkage_manifest_valid"] is True

    sweep_unit = sweep_practical_identifiability_noise(
        initial=CoupledInitialState(),
        parameters=CoupledParameters(),
        inputs=CoupledInputs(environmental_stress=0.80),
        perturbation_scenarios=_fast_scenarios(),
        target_parameters=["energy_damage_sensitivity"],
        nuisance_parameters=["energy_damage_sensitivity", "damage_rate"],
        noise_sd_levels=[0.005, 0.20],
        grid_points=5,
        duration=5.0,
        dt=0.05,
        max_nfev=20,
    )
    assert sweep_unit["schema"] == NOISE_SWEEP_SCHEMA
    assert sweep_unit["sweep"][0]["multilayer_bounded_count"] == 1
    assert sweep_unit["sweep"][1]["multilayer_bounded_count"] == 0

    sweep_resp = client.post(
        "/biology/models/coupled-mqc-mtupr/noise-breakdown-sweep",
        json={
            "run_id": "BIO-RI9-NOISE-SWEEP-TEST",
            "data_scope": "synthetic_only",
            "context": _context(),
            "inputs": {"environmental_stress": 0.80, "precursor_load": 0.45, "protein_synthesis_load": 0.40},
            "perturbation_scenarios": _scenario_payload(),
            "target_parameters": ["energy_damage_sensitivity"],
            "nuisance_parameters": ["energy_damage_sensitivity", "damage_rate"],
            "noise_sd_levels": [0.005, 0.20],
            "grid_points": 5,
            "max_nfev": 20,
            "duration": 5.0,
            "dt": 0.05,
        },
    )
    assert sweep_resp.status_code == 201, sweep_resp.text
    sweep_body = sweep_resp.json()
    assert sweep_body["integration_release"] == "4.98.0-RI9"
    assert sweep_body["digest_valid"] is True
    assert sweep_body["noise_breakdown_sweep"]["breakdown_summary"]["multilayer_first_breakdown_noise_sd"] == 0.20


def test_parse_gmt_bytes_and_confounder_specificity_audit_api(
    client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("MEDUSA_TRANSCRIPTOMICS_STORAGE", str(tmp_path / "tx_storage"))
    tx_status = client.get("/biology/transcriptomics")
    assert tx_status.status_code == 200
    assert tx_status.json()["latest_extension"] == "4.104.0-RI15"
    assert tx_status.json()["supports_uploaded_gmt_attenuation_panels"] is True
    assert tx_status.json()["supports_confounder_specificity_audit"] is True

    parsed = parse_gmt_bytes(b"SET_A\tPanel A desc\tGENE1\tgene2\nSET_B\tPanel B desc\tGENE3\n")
    assert set(parsed) == {"SET_A", "SET_B"}
    assert parsed["SET_A"]["genes"] == ["GENE1", "GENE2"]

    with pytest.raises(ValueError, match="no gene sets"):
        parse_gmt_bytes(b"\n\n")

    ds_resp = client.post(
        "/datasets",
        json={
            "dataset_id": "DS-RI9-TX-SPEC",
            "name": "Synthetic RI9 specificity dataset",
            "version": "1.0",
            "source_type": "synthetic",
            "access_status": "approved",
            "authorization_reference": "SYNTH-RI9",
            "license_reference": "CC0",
            "protocol_code": "PROTO-RI9",
        },
    )
    assert ds_resp.status_code == 201

    samples = [
        ("S1", "control_untreated", "R1"),
        ("S2", "control_untreated", "R2"),
        ("S3", "control_oligomycin", "R3"),
        ("S4", "control_oligomycin", "R4"),
        ("S5", "oma1_kd_oligomycin", "R5"),
        ("S6", "oma1_kd_oligomycin", "R6"),
        ("S7", "control_dox0", "R7"),
        ("S8", "control_dox0", "R8"),
        ("S9", "control_dox50", "R9"),
        ("S10", "control_dox50", "R10"),
    ]
    # 4 DOX-shared induced core genes (G1..G4), 4 DOX-independent repressed core genes (R1..R4),
    # 10 background null genes (BG1..BG10), plus ATF4/SLC7A11 so builtin ISR panel matches >= 1 gene.
    gene_rows = [
        ("G001", "SLC7A11", 2.0, 1e-5, 0.3, 1e-2, 1.8, 1e-5),
        ("G002", "SESN2", 2.1, 1e-5, 0.2, 2e-2, 1.9, 1e-5),
        ("G003", "STC2", 1.7, 1e-5, 0.1, 0.10, 1.5, 1e-5),
        ("G004", "PSAT1", 1.8, 1e-5, 0.2, 0.10, 1.6, 1e-5),
        ("R001", "SQLE", -1.1, 1e-5, -0.1, 0.20, -0.05, 0.90),
        ("R002", "HMGCS1", -1.0, 1e-5, -0.1, 0.25, -0.02, 0.95),
        ("R003", "INSIG1", -1.3, 1e-5, -0.2, 0.15, -0.04, 0.92),
        ("R004", "HSPH1", -0.9, 1e-5, 0.1, 0.30, -0.10, 0.85),
    ] + [
        (f"B{i:03d}", f"BG{i:02d}", 0.05, 0.85, 0.02, 0.90, 0.03, 0.88)
        for i in range(1, 31)
    ]

    sm_buf = io.StringIO()
    sm_w = csv.writer(sm_buf)
    sm_w.writerow(["sample_id", "condition", "biological_replicate_id"])
    sm_w.writerows(samples)

    em_buf = io.StringIO()
    em_w = csv.writer(em_buf)
    em_w.writerow(["gene_id", "gene_symbol", *[s[0] for s in samples]])
    for idx, row in enumerate(gene_rows):
        em_w.writerow([row[0], row[1], *[str(50 + idx) for _ in samples]])

    dr_buf = io.StringIO()
    dr_w = csv.writer(dr_buf)
    dr_w.writerow(["gene_id", "gene_symbol", "contrast_id", "log2FoldChange", "pvalue", "padj"])
    for gid, sym, b_lfc, b_p, k_lfc, k_p, d_lfc, d_p in gene_rows:
        dr_w.writerow([gid, sym, "control_oligomycin_vs_untreated", str(b_lfc), str(b_p), str(b_p)])
        dr_w.writerow([gid, sym, "oma1_kd_oligomycin_vs_untreated", str(k_lfc), str(k_p), str(k_p)])
        dr_w.writerow([gid, sym, "control_dox50_vs_dox0", str(d_lfc), str(d_p), str(d_p)])

    gmt_bytes = (
        "CORE_DOX_SHARED_PANEL\tDOX-shared induced core\tSLC7A11\tSESN2\tSTC2\tPSAT1\n"
        "CORE_DOX_INDEP_REPRESSED\tDOX-independent repressed core\tSQLE\tHMGCS1\tINSIG1\tHSPH1\n"
    ).encode("utf-8")

    metadata = {
        "analysis_id": "TX-RI9-SPEC-TEST",
        "dataset_id": "DS-RI9-TX-SPEC",
        "study_accession": "SYNTH-RI9",
        "organism": "Homo sapiens",
        "tissue": "HeLa",
        "cell_type": "HeLa",
        "assay": "RNA-seq",
        "genome_assembly": "GRCh38",
        "annotation_release": "Ensembl 97",
        "quantification_method": "Salmon",
        "quantification_version": "1.10.0",
        "differential_method": "DESeq2 Wald",
        "differential_method_version": "1.44.0",
        "differential_design_formula": "~ condition",
        "multiple_testing_method": "BH",
        "gene_set_library_name": "RI9 Synthetic Test Panels",
        "gene_set_library_version": "1.0",
        "gene_set_license_reference": "CC0-1.0",
        "data_level": "raw_counts",
        "reference_condition": "control_untreated",
        "contrasts": [
            {
                "contrast_id": "control_oligomycin_vs_untreated",
                "numerator_condition": "control_oligomycin",
                "denominator_condition": "control_untreated",
            },
            {
                "contrast_id": "oma1_kd_oligomycin_vs_untreated",
                "numerator_condition": "oma1_kd_oligomycin",
                "denominator_condition": "control_untreated",
            },
            {
                "contrast_id": "control_dox50_vs_dox0",
                "numerator_condition": "control_dox50",
                "denominator_condition": "control_dox0",
            },
        ],
    }

    # Upload ONE analysis without gene_sets_file to verify 422 guard on include_uploaded_gene_sets=True
    meta_no_gmt = {k: v for k, v in metadata.items() if not k.startswith("gene_set_")}
    meta_no_gmt["analysis_id"] = "TX-RI9-NO-GMT"
    up_no_gmt = client.post(
        "/biology/transcriptomics/analyses",
        data={"metadata_json": json.dumps(meta_no_gmt)},
        files={
            "sample_manifest_file": ("sample_manifest.csv", sm_buf.getvalue().encode(), "text/csv"),
            "expression_matrix_file": ("expression_matrix.csv", em_buf.getvalue().encode(), "text/csv"),
            "differential_results_file": ("differential_results.csv", dr_buf.getvalue().encode(), "text/csv"),
        },
    )
    assert up_no_gmt.status_code == 201
    missing_gmt_audit = client.post(
        "/biology/transcriptomics/audits",
        json={
            "analysis_id": "TX-RI9-NO-GMT",
            "baseline_contrast_id": "control_oligomycin_vs_untreated",
            "perturbed_contrast_id": "oma1_kd_oligomycin_vs_untreated",
            "include_uploaded_gene_sets": True,
        },
    )
    assert missing_gmt_audit.status_code == 422

    # Upload analysis WITH gene_sets_file
    up_resp = client.post(
        "/biology/transcriptomics/analyses",
        data={"metadata_json": json.dumps(metadata), "ora_all_contrasts": "true"},
        files={
            "sample_manifest_file": ("sample_manifest.csv", sm_buf.getvalue().encode(), "text/csv"),
            "expression_matrix_file": ("expression_matrix.csv", em_buf.getvalue().encode(), "text/csv"),
            "differential_results_file": ("differential_results.csv", dr_buf.getvalue().encode(), "text/csv"),
            "gene_sets_file": ("gene_sets.gmt", gmt_bytes, "text/plain"),
        },
    )
    assert up_resp.status_code == 201, up_resp.text

    # Guard: confounder_contrast_id cannot equal baseline_contrast_id
    bad_conf = client.post(
        "/biology/transcriptomics/audits",
        json={
            "analysis_id": "TX-RI9-SPEC-TEST",
            "baseline_contrast_id": "control_oligomycin_vs_untreated",
            "perturbed_contrast_id": "oma1_kd_oligomycin_vs_untreated",
            "confounder_contrast_id": "control_oligomycin_vs_untreated",
        },
    )
    assert bad_conf.status_code == 422

    # Valid RI9 audit with uploaded GMT panels + DOX confounder specificity
    audit_resp = client.post(
        "/biology/transcriptomics/audits",
        json={
            "audit_id": "TXA-RI9-SPEC-LIVE",
            "analysis_id": "TX-RI9-SPEC-TEST",
            "baseline_contrast_id": "control_oligomycin_vs_untreated",
            "perturbed_contrast_id": "oma1_kd_oligomycin_vs_untreated",
            "confounder_contrast_id": "control_dox50_vs_dox0",
            "include_uploaded_gene_sets": True,
            "fdr_threshold": 0.05,
        },
    )
    assert audit_resp.status_code == 201, audit_resp.text
    a_body = audit_resp.json()
    assert a_body["audit_digest_valid"] is True
    atten = a_body["report"]["attenuation_summary"]
    assert atten["engine_version"] == ATTENUATION_ENGINE_VERSION == "0.9.0-ri15"
    assert atten["confounder_contrast_id"] == "control_dox50_vs_dox0"
    assert atten["confounder_specificity"]["shared_significant_count"] == 4
    assert atten["confounder_specificity"]["fisher_overlap"]["fisher_p_greater"] < 0.01

    panels_by_id = {p["signature_id"]: p for p in atten["panels"]}
    assert set(panels_by_id) >= {"CORE_DOX_SHARED_PANEL", "CORE_DOX_INDEP_REPRESSED", *SIGNATURES}

    dox_shared = panels_by_id["CORE_DOX_SHARED_PANEL"]
    assert dox_shared["panel_source"] == "uploaded_gmt"
    assert dox_shared["coherence_classification"] == "coherent_induction_attenuated"
    assert dox_shared["confounder_overlap"]["specificity_classification"] == "shared_with_confounder"
    assert dox_shared["confounder_overlap"]["fisher_overlap_against_common_universe"]["fisher_p_greater"] < 0.01

    dox_indep = panels_by_id["CORE_DOX_INDEP_REPRESSED"]
    assert dox_indep["panel_source"] == "uploaded_gmt"
    assert dox_indep["coherence_classification"] == "coherent_repression_attenuated"
    assert dox_indep["confounder_overlap"]["specificity_classification"] == "baseline_dominant_confounder_depleted"
    assert dox_indep["confounder_overlap"]["baseline_only_specific_count"] == 4


def _build_synthetic_ri9_workdir(workdir: Path) -> None:
    """Create minimal synthetic DESeq2 tables + RI5 ZIP with control_dox50_vs_dox0 for CLI testing."""
    ref_dir = workdir / "reference" / "ensembl_97"
    analysis_dir = workdir / "analysis" / "historical-strict"
    bundle_dir = workdir / "api_bundles"
    ref_dir.mkdir(parents=True, exist_ok=True)
    analysis_dir.mkdir(parents=True, exist_ok=True)
    bundle_dir.mkdir(parents=True, exist_ok=True)

    gene_specs = [
        ("ENSG00000151012", "SLC7A11", 1.8, -1.4, 1e-4, -1.5, 1e-4, -1.6, 1e-4, 1.5, 1e-3),
        ("ENSG00000130766", "SESN2", 2.0, -1.5, 1e-4, -1.6, 1e-4, -1.4, 1e-4, 1.7, 1e-3),
        ("ENSG00000113739", "STC2", 1.4, -1.0, 2e-3, -1.1, 2e-3, -1.2, 2e-3, 0.2, 0.8),
        ("ENSG00000104549", "SQLE", -1.1, 0.9, 5e-4, 0.9, 5e-4, 1.0, 5e-4, -0.05, 0.9),
        ("ENSG00000112972", "HMGCS1", -0.9, 0.7, 1e-3, 0.8, 1e-3, 0.8, 1e-3, 0.1, 0.9),
        ("ENSG00000186480", "INSIG1", -1.2, 1.0, 5e-4, 0.9, 5e-4, 0.8, 5e-4, -0.02, 0.95),
        ("ENSG00000144381", "HSPD1", -0.5, 0.4, 1e-2, 0.1, 0.6, 0.2, 0.5, 0.05, 0.9),
        ("ENSG00000115541", "HSPE1", -0.6, 0.1, 0.5, 0.5, 1e-2, 0.2, 0.4, 0.04, 0.9),
        ("ENSG00000162772", "ATF3", 1.9, -0.3, 0.4, -0.3, 0.4, -1.2, 1e-3, 0.2, 0.7),
    ] + [
        (f"ENSG000009000{idx:02d}", f"BG{idx:02d}", 0.05, -0.02, 0.85, -0.02, 0.85, -0.02, 0.85, 0.02, 0.85)
        for idx in range(1, 16)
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
        "factorial_interaction_DELE1_KD.csv": ("factorial_interaction_DELE1_KD", 5, 6),
        "factorial_interaction_HRI_KD.csv": ("factorial_interaction_HRI_KD", 7, 8),
        "supp_table_1_dox50_vs_dox0.csv": ("control_dox50_vs_dox0", 9, 10),
    }
    for fname, (cid, lfc_idx, padj_idx) in tables.items():
        with (analysis_dir / fname).open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(header)
            for row in gene_specs:
                padj = 1e-4 if padj_idx is None else row[padj_idx]
                writer.writerow([row[0], cid, "200.0", str(row[lfc_idx]), "0.2", "3.0", str(padj), str(padj)])

    samples = [
        ("S1", "control_untreated", "R1"),
        ("S2", "control_untreated", "R2"),
        ("S3", "control_oligomycin", "R3"),
        ("S4", "control_oligomycin", "R4"),
        ("S5", "oma1_kd_oligomycin", "R5"),
        ("S6", "oma1_kd_oligomycin", "R6"),
        ("S7", "control_dox0", "R7"),
        ("S8", "control_dox0", "R8"),
        ("S9", "control_dox50", "R9"),
        ("S10", "control_dox50", "R10"),
    ]
    sm_buf = io.StringIO()
    sm_w = csv.writer(sm_buf)
    sm_w.writerow(["sample_id", "condition", "biological_replicate_id"])
    sm_w.writerows(samples)

    em_buf = io.StringIO()
    em_w = csv.writer(em_buf)
    em_w.writerow(["gene_id", "gene_symbol", *[s[0] for s in samples]])
    for idx, row in enumerate(gene_specs):
        em_w.writerow([row[0], row[1], *[str(100 + idx) for _ in samples]])

    dr_buf = io.StringIO()
    dr_w = csv.writer(dr_buf)
    dr_w.writerow(["gene_id", "gene_symbol", "contrast_id", "log2FoldChange", "pvalue", "padj"])
    for row in gene_specs:
        gid, sym, base_lfc = row[0], row[1], row[2]
        oma1_kd_lfc = base_lfc + row[3]
        dr_w.writerow([gid, sym, "control_oligomycin_vs_untreated", str(base_lfc), "1e-4", "1e-4"])
        dr_w.writerow([gid, sym, "oma1_kd_oligomycin_vs_untreated", str(oma1_kd_lfc), "1e-3", "1e-3"])
        dr_w.writerow([gid, sym, "factorial_interaction_OMA1_KD", str(row[3]), str(row[4]), str(row[4])])
        dr_w.writerow([gid, sym, "control_dox50_vs_dox0", str(row[9]), str(row[10]), str(row[10])])

    gmt_text = "\n".join(
        f"{sig_id}\t{spec['label']}\t" + "\t".join(spec["genes"])
        for sig_id, spec in SIGNATURES.items()
    ) + "\n"

    metadata = {
        "analysis_id": "TX-SYNTH-RI9-BUNDLE",
        "dataset_id": "GSE134986-SYNTH-RI9",
        "study_accession": "GSE134986",
        "organism": "Homo sapiens",
        "tissue": "HeLa",
        "cell_type": "HeLa",
        "assay": "RNA-seq",
        "genome_assembly": "GRCh38",
        "annotation_release": "Ensembl 97",
        "quantification_method": "Salmon",
        "quantification_version": "1.10.0",
        "differential_method": "DESeq2 Wald",
        "differential_method_version": "1.44.0",
        "differential_design_formula": "~ condition",
        "multiple_testing_method": "BH",
        "gene_set_library_name": "RI9 Synthetic Test Panels",
        "gene_set_library_version": "1.0",
        "gene_set_license_reference": "CC0-1.0",
        "data_level": "raw_counts",
        "reference_condition": "control_untreated",
        "contrasts": [
            {
                "contrast_id": "control_oligomycin_vs_untreated",
                "numerator_condition": "control_oligomycin",
                "denominator_condition": "control_untreated",
            },
            {
                "contrast_id": "oma1_kd_oligomycin_vs_untreated",
                "numerator_condition": "oma1_kd_oligomycin",
                "denominator_condition": "control_untreated",
            },
            {
                "contrast_id": "factorial_interaction_OMA1_KD",
                "numerator_condition": "oma1_kd_oligomycin",
                "denominator_condition": "control_oligomycin",
            },
            {
                "contrast_id": "control_dox50_vs_dox0",
                "numerator_condition": "control_dox50",
                "denominator_condition": "control_dox0",
            },
        ],
    }

    with zipfile.ZipFile(bundle_dir / "GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip", "w") as archive:
        archive.writestr("metadata.json", json.dumps(metadata, indent=2).encode("utf-8"))
        archive.writestr("sample_manifest.csv", sm_buf.getvalue().encode("utf-8"))
        archive.writestr("expression_matrix.csv", em_buf.getvalue().encode("utf-8"))
        archive.writestr("differential_results.csv", dr_buf.getvalue().encode("utf-8"))
        archive.writestr("gene_sets.gmt", gmt_text.encode("utf-8"))


def test_specificity_design_audit_cli_end_to_end(tmp_path: Path):
    workdir = tmp_path / "gse134986_ri9"
    _build_synthetic_ri9_workdir(workdir)

    subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/gse134986/workflow.py"),
            "--workdir",
            str(workdir),
            "specificity-design-audit",
            "--target-parameters",
            "energy_damage_sensitivity",
            "--noise-levels",
            "0.005",
            "0.20",
            "--grid-points",
            "5",
            "--max-nfev",
            "20",
            "--duration",
            "5.0",
            "--dt",
            "0.05",
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    report = json.loads((workdir / "reports" / "empirical_ri9_specificity_and_design.json").read_text(encoding="utf-8"))
    assert report["integration_release"] == "4.98.0-RI9"
    assert report["scientific_scope"]["statistics_computed_by_medusa"] is False
    assert report["scientific_scope"]["parameter_calibration_performed"] is False
    assert report["scientific_scope"]["clinical_use_authorized"] is False
    assert (workdir / "reports" / "ri9_specificity_panels.gmt").is_file()

    derived = report["derived_gmt_summary"]["derived_ri9_sets"]
    assert set(derived["OMA1_DELE1_HRI_CORE_ALL"]["genes"]) == {"SLC7A11", "SESN2", "STC2", "SQLE", "HMGCS1", "INSIG1"}
    assert set(derived["OMA1_DELE1_HRI_DOX_SHARED"]["genes"]) == {"SLC7A11", "SESN2"}
    assert set(derived["OMA1_DELE1_HRI_DOX_INDEP_REPRESSED"]["genes"]) == {"SQLE", "HMGCS1", "INSIG1"}

    live = report["live_ri9_api_audit"]
    assert Path(live["isolated_sqlite_db"]).is_file()
    assert live["api_catalog_extensions"]["transcriptomics_latest_extension"] == "4.104.0-RI15"
    assert live["api_catalog_extensions"]["integrated_models_latest_extension"] == "4.104.0-RI15"

    oma1 = live["specificity_audits"]["OMA1_KD"]
    assert oma1["audit_digest_valid"] is True
    assert oma1["confounder_contrast_id"] == "control_dox50_vs_dox0"
    assert oma1["panels"]["OMA1_DELE1_HRI_DOX_INDEP_REPRESSED"]["confounder_overlap"]["specificity_classification"] == (
        "baseline_dominant_confounder_depleted"
    )
    assert oma1["panels"]["OMA1_DELE1_HRI_DOX_SHARED"]["confounder_overlap"]["specificity_classification"] == (
        "shared_with_confounder"
    )
    assert live["design_optimization_run"]["digest_valid"] is True
    assert live["design_optimization_run"]["linkage_manifest_valid"] is True
    assert live["noise_breakdown_sweep_run"]["digest_valid"] is True
    assert live["noise_breakdown_sweep_run"]["linkage_manifest_valid"] is True
