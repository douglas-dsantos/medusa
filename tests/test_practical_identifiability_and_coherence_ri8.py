"""Unit, API, coherence, and synthetic pathway-core CLI tests for V4.97.0-RI8."""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path
import subprocess
import sys
import zipfile

from fastapi.testclient import TestClient

from medusa.biology.integrated.coupled import (
    CoupledInitialState,
    CoupledInputs,
    CoupledParameters,
)
from medusa.biology.integrated.perturbation import AttenuationModifiers
from medusa.biology.integrated.practical_identifiability import (
    CANDIDATE_LAB_ASSAYS,
    CHI2_THRESHOLD_95_1DF,
    compare_practical_identifiability_layers,
    rank_experimental_assay_designs,
)
from medusa.transcriptomics.attenuation import (
    ATTENUATION_ENGINE_VERSION,
    audit_cross_layer_concordance,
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
        "condition": "RI8 practical identifiability and assay design test",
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


def test_practical_identifiability_profile_likelihood_and_api_persistence(client: TestClient):
    comparison = compare_practical_identifiability_layers(
        initial=CoupledInitialState(),
        parameters=CoupledParameters(),
        inputs=CoupledInputs(),
        perturbation_scenarios=_fast_scenarios(),
        target_parameters=["energy_damage_sensitivity", "damage_rate"],
        nuisance_parameters=[
            "energy_damage_sensitivity",
            "damage_rate",
            "stress_to_isr_coupling",
            "mitophagy_activation_rate",
        ],
        noise_sd=0.015,
        seed=2026,
        relative_span=0.50,
        grid_points=5,
        duration=10.0,
        dt=0.05,
        max_output_points=201,
        max_nfev=30,
    )
    assert comparison["schema"] == "medusa.biology.coupled_practical_identifiability.v1"
    assert comparison["calibration_gate"]["status"] == "blocked"
    assert comparison["calibration_gate"]["eligible_for_parameter_calibration"] is False
    assert comparison["scientific_scope"]["parameter_calibration_performed"] is False
    assert comparison["scientific_scope"]["clinical_use_authorized"] is False

    summary = comparison["comparative_summary"]
    assert summary["bounded_count_transcript_only"] == 0
    assert summary["bounded_count_multilayer"] == 2
    assert set(summary["newly_practically_identifiable_parameters"]) == {
        "energy_damage_sensitivity",
        "damage_rate",
    }
    tx_ed = summary["per_parameter_gain"]["energy_damage_sensitivity"]
    assert tx_ed["transcript_only_classification"] == "practically_unidentifiable_flat"
    assert tx_ed["multilayer_classification"] == "practically_identifiable_bounded"
    assert tx_ed["multilayer_max_delta_chi2"] > CHI2_THRESHOLD_95_1DF

    catalog = client.get("/biology/integrated-models")
    assert catalog.status_code == 200
    c_body = catalog.json()
    assert c_body["latest_extension"] == "4.104.0-RI15"
    assert c_body["supports_practical_identifiability"] is True
    assert c_body["supports_assay_design_ranking"] is True
    assert "mitochondrial_damage_mitophagy" in c_body["candidate_lab_assays"]

    bad_scope = client.post(
        "/biology/models/coupled-mqc-mtupr/practical-identifiability",
        json={"data_scope": "public_authorized", "context": _context()},
    )
    assert bad_scope.status_code == 422

    bad_even_grid = client.post(
        "/biology/models/coupled-mqc-mtupr/practical-identifiability",
        json={"data_scope": "synthetic_only", "context": _context(), "grid_points": 6},
    )
    assert bad_even_grid.status_code == 422

    resp = client.post(
        "/biology/models/coupled-mqc-mtupr/practical-identifiability",
        json={
            "run_id": "BIO-RI8-PRAC-TEST",
            "data_scope": "synthetic_only",
            "context": _context(),
            "perturbation_scenarios": _scenario_payload(),
            "target_parameters": ["energy_damage_sensitivity", "damage_rate"],
            "nuisance_parameters": [
                "energy_damage_sensitivity",
                "damage_rate",
                "stress_to_isr_coupling",
                "mitophagy_activation_rate",
            ],
            "grid_points": 5,
            "max_nfev": 30,
            "duration": 10.0,
            "dt": 0.05,
            "max_output_points": 201,
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["integration_release"] == "4.97.0-RI8"
    assert body["digest_valid"] is True
    assert body["parameter_calibration_performed"] is False
    assert body["clinical_use_authorized"] is False
    assert body["practical_identifiability"]["comparative_summary"]["bounded_count_multilayer"] == 2

    dup = client.post(
        "/biology/models/coupled-mqc-mtupr/practical-identifiability",
        json={
            "run_id": "BIO-RI8-PRAC-TEST",
            "context": _context(),
            "grid_points": 5,
            "max_nfev": 25,
            "duration": 3.0,
        },
    )
    assert dup.status_code == 409

    lineage = client.get("/biology/runs/BIO-RI8-PRAC-TEST/lineage")
    assert lineage.status_code == 200
    assert lineage.json()["digest_valid"] is True
    assert lineage.json()["linkage_manifest_valid"] is True


def test_assay_design_ranking_math_and_api_persistence(client: TestClient):
    unit_rank = rank_experimental_assay_designs(
        initial=CoupledInitialState(),
        parameters=CoupledParameters(),
        inputs=CoupledInputs(),
        duration=5.0,
        dt=0.01,
        max_output_points=101,
    )
    assert unit_rank["schema"] == "medusa.biology.coupled_assay_design_ranking.v1"
    assert unit_rank["baseline_summary"]["numerical_rank"] < len(unit_rank["analyzed_parameters"])
    assert "energy_damage_sensitivity" in unit_rank["baseline_summary"]["unidentifiable_parameters"]
    assert len(unit_rank["ranked_assays"]) == len(CANDIDATE_LAB_ASSAYS)
    assert [row["rank_position"] for row in unit_rank["ranked_assays"]] == list(range(1, len(CANDIDATE_LAB_ASSAYS) + 1))
    assert unit_rank["top_recommended_single_focus_assay"] == "mitochondrial_damage_mitophagy"

    resp = client.post(
        "/biology/models/coupled-mqc-mtupr/assay-design-ranking",
        json={
            "run_id": "BIO-RI8-ASSAY-TEST",
            "data_scope": "synthetic_only",
            "context": _context(),
            "duration": 5.0,
            "dt": 0.01,
            "max_output_points": 101,
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["integration_release"] == "4.97.0-RI8"
    assert body["digest_valid"] is True
    assert body["parameter_calibration_performed"] is False
    assert body["biological_validation_claimed"] is False
    assert body["clinical_use_authorized"] is False
    ranking = body["assay_design_ranking"]
    assert ranking["calibration_gate"]["status"] == "blocked"
    top_assay = ranking["ranked_assays"][0]
    assert top_assay["rank_gain"] >= 1
    assert "energy_damage_sensitivity" in top_assay["resolved_unidentifiable_parameters"]

    dup = client.post(
        "/biology/models/coupled-mqc-mtupr/assay-design-ranking",
        json={"run_id": "BIO-RI8-ASSAY-TEST", "context": _context(), "duration": 5.0},
    )
    assert dup.status_code == 409

    lineage = client.get("/biology/runs/BIO-RI8-ASSAY-TEST/lineage")
    assert lineage.status_code == 200
    assert lineage.json()["digest_valid"] is True
    assert lineage.json()["linkage_manifest_valid"] is True


def test_panel_direction_coherence_and_model_polarity_diagnostics(client: TestClient):
    tx_status = client.get("/biology/transcriptomics")
    assert tx_status.status_code == 200
    assert tx_status.json()["latest_extension"] == "4.104.0-RI15"
    assert tx_status.json()["supports_panel_coherence_diagnostics"] is True

    # Construct an empirical matrix mimicking real GSE134986:
    # - ISR_ATF4_RESPONSE_CANDIDATE coherently induced & attenuated cleanly
    # - MTUPR_PROTEOSTASIS_CANDIDATE predominantly repressed at baseline + OMA1 overshoot (> 1.15)
    # - MITO_IMPORT_ISR_CONTEXT_CANDIDATE below baseline magnitude threshold
    isr_genes = SIGNATURES["ISR_ATF4_RESPONSE_CANDIDATE"]["genes"]
    mtupr_genes = SIGNATURES["MTUPR_PROTEOSTASIS_CANDIDATE"]["genes"]
    import_genes = SIGNATURES["MITO_IMPORT_ISR_CONTEXT_CANDIDATE"]["genes"]

    base_rows = []
    kd_rows = []
    for sym in isr_genes:
        base_rows.append({"gene_id": sym, "gene_symbol": sym, "log2FoldChange": 2.0, "pvalue": 1e-6, "padj": 1e-5})
        kd_rows.append({"gene_id": sym, "gene_symbol": sym, "log2FoldChange": 0.5, "pvalue": 1e-3, "padj": 1e-2})

    # 5 downregulated (ATF5, HSPD1, HSPE1, CLPP, DNAJA3) vs 2 upregulated (HSPA9, LONP1),
    # yielding negative signed baseline mean (-0.50) and overshoot past zero (+0.80) under KD.
    mtupr_base_lfcs = [-1.0, -0.8, -0.7, 0.2, 0.9, -1.1, -1.0]
    mtupr_kd_lfcs = [0.7, 0.8, 0.9, 0.1, 0.6, 0.9, 1.0]
    for sym, b_lfc, k_lfc in zip(mtupr_genes, mtupr_base_lfcs, mtupr_kd_lfcs):
        base_rows.append({"gene_id": sym, "gene_symbol": sym, "log2FoldChange": b_lfc, "pvalue": 1e-5, "padj": 1e-4})
        kd_rows.append({"gene_id": sym, "gene_symbol": sym, "log2FoldChange": k_lfc, "pvalue": 1e-3, "padj": 1e-2})

    for sym in import_genes:
        base_rows.append({"gene_id": sym, "gene_symbol": sym, "log2FoldChange": 0.05, "pvalue": 0.5, "padj": 0.8})
        kd_rows.append({"gene_id": sym, "gene_symbol": sym, "log2FoldChange": 0.03, "pvalue": 0.6, "padj": 0.9})

    diff_report = {
        "rows_by_contrast": {
            "control_oligomycin_vs_untreated": base_rows,
            "oma1_kd_oligomycin_vs_untreated": kd_rows,
        }
    }
    atten = evaluate_perturbation_attenuation(
        differential_report=diff_report,
        baseline_contrast_id="control_oligomycin_vs_untreated",
        perturbed_contrast_id="oma1_kd_oligomycin_vs_untreated",
    )
    assert atten["engine_version"] == ATTENUATION_ENGINE_VERSION == "0.9.0-ri15"
    by_sig = {p["signature_id"]: p for p in atten["panels"]}

    isr_p = by_sig["ISR_ATF4_RESPONSE_CANDIDATE"]
    assert isr_p["baseline_direction_coherence"] == 1.0
    assert isr_p["baseline_dominant_direction"] == "upregulated"
    assert isr_p["coherence_classification"] == "coherent_induction_attenuated"

    mt_p = by_sig["MTUPR_PROTEOSTASIS_CANDIDATE"]
    assert mt_p["classification"] == "attenuated_toward_baseline"
    assert mt_p["baseline_positive_count"] == 2
    assert mt_p["baseline_negative_count"] == 5
    assert mt_p["baseline_dominant_direction"] == "downregulated"
    assert mt_p["directional_attenuation_fraction"] > 1.15
    assert mt_p["coherence_classification"] == "overshoot_or_baseline_reversal"

    audit = audit_cross_layer_concordance(
        analysis_id="TX-COH-UNIT",
        dataset_id="SYNTH-COH",
        data_scope="synthetic_only",
        attenuation_report=atten,
        baseline_run={
            "run_id": "BIO-BASE",
            "result": {
                "initial_state": {"isr_activity": 0.1, "mtupr_program": 0.1, "import_competence": 0.9},
                "final_state": {"isr_activity": 0.5, "mtupr_program": 0.42, "import_competence": 0.54},
            },
        },
        perturbed_run={
            "run_id": "BIO-PERT",
            "result": {
                "initial_state": {"isr_activity": 0.1, "mtupr_program": 0.1, "import_competence": 0.9},
                "final_state": {"isr_activity": 0.13, "mtupr_program": 0.23, "import_competence": 0.58},
            },
        },
    )
    checks_by_sig = {c["signature_id"]: c for c in audit["qualitative_proxy_checks"]}
    assert checks_by_sig["ISR_ATF4_RESPONSE_CANDIDATE"]["empirical_baseline_polarity_aligned_with_proxy"] is True
    assert checks_by_sig["MTUPR_PROTEOSTASIS_CANDIDATE"]["empirical_baseline_polarity_aligned_with_proxy"] is False
    assert checks_by_sig["MTUPR_PROTEOSTASIS_CANDIDATE"]["baseline_reversal_or_overshoot"] is True
    assert audit["proxy_check_summary"]["coherent_aligned_consistent_count"] == 1
    assert audit["proxy_check_summary"]["heterogeneous_or_polarity_discordant_count"] >= 1


def _build_synthetic_ri8_workdir(workdir: Path) -> None:
    """Create minimal DESeq2 CSVs + Ensembl annotation + RI5 ZIP to test pathway-core-audit CLI."""
    ref_dir = workdir / "reference" / "ensembl_97"
    analysis_dir = workdir / "analysis" / "historical-strict"
    bundle_dir = workdir / "api_bundles"
    ref_dir.mkdir(parents=True, exist_ok=True)
    analysis_dir.mkdir(parents=True, exist_ok=True)
    bundle_dir.mkdir(parents=True, exist_ok=True)

    # 16 genes:
    # - 3 shared 3-KD baseline-induced genes (G01 SLC7A11, G02 SESN2, G03 STC2) - G01/G02 also in DOX
    # - 2 shared 3-KD baseline-repressed genes (G04 HSPA8, G05 HSP90AA1) - G04 also in DOX
    # - 1 OMA1-only (G06), 1 DELE1-only (G07), 1 HRI-only (G08 ATF3)
    # - 8 null background genes (G09..G16), plus M01..M05 to cover MTUPR mixed polarity in bundle
    gene_specs = [
        ("ENSG00000151012", "SLC7A11", 1.8, -1.4, 1e-4, -1.5, 1e-4, -1.6, 1e-4, 1.5, 1e-3),
        ("ENSG00000130766", "SESN2", 2.0, -1.5, 1e-4, -1.6, 1e-4, -1.4, 1e-4, 1.7, 1e-3),
        ("ENSG00000113739", "STC2", 1.4, -1.0, 2e-3, -1.1, 2e-3, -1.2, 2e-3, 0.2, 0.8),
        ("ENSG00000109971", "HSPA8", -1.2, 0.9, 5e-4, 0.9, 5e-4, 1.0, 5e-4, -0.8, 2e-3),
        ("ENSG00000080824", "HSP90AA1", -0.9, 0.7, 1e-3, 0.8, 1e-3, 0.8, 1e-3, 0.1, 0.9),
        ("ENSG00000144381", "HSPD1", -0.5, 0.4, 1e-2, 0.1, 0.6, 0.2, 0.5, 0.05, 0.9),
        ("ENSG00000115541", "HSPE1", -0.6, 0.1, 0.5, 0.5, 1e-2, 0.2, 0.4, 0.04, 0.9),
        ("ENSG00000162772", "ATF3", 1.9, -0.3, 0.4, -0.3, 0.4, -1.2, 1e-3, 0.2, 0.7),
        ("ENSG00000169136", "ATF5", -0.9, 0.5, 0.2, 0.4, 0.2, 0.4, 0.2, 0.0, 0.9),
        ("ENSG00000196365", "LONP1", 0.9, -0.4, 0.3, -0.4, 0.3, -0.4, 0.3, 0.0, 0.9),
        ("ENSG00000113013", "HSPA9", 0.1, -0.1, 0.7, -0.1, 0.7, -0.1, 0.7, 0.0, 0.9),
        ("ENSG00000125656", "CLPP", -0.3, 0.2, 0.6, 0.2, 0.6, 0.2, 0.6, 0.0, 0.9),
        ("ENSG00000103423", "DNAJA3", -0.1, 0.1, 0.8, 0.1, 0.8, 0.1, 0.8, 0.0, 0.9),
    ] + [
        (f"ENSG000009000{idx:02d}", f"BG{idx:02d}", 0.1, -0.05, 0.85, -0.05, 0.85, -0.05, 0.85, 0.05, 0.85)
        for idx in range(1, 21)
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

    # Compact RI5 multi-contrast bundle ZIP
    samples = [
        ("S1", "control_untreated", "R1"),
        ("S2", "control_untreated", "R2"),
        ("S3", "control_oligomycin", "R3"),
        ("S4", "control_oligomycin", "R4"),
        ("S5", "oma1_kd_oligomycin", "R5"),
        ("S6", "oma1_kd_oligomycin", "R6"),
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

    gmt_text = "\n".join(
        f"{sig_id}\t{spec['label']}\t" + "\t".join(spec["genes"])
        for sig_id, spec in SIGNATURES.items()
    ) + "\n"

    metadata = {
        "analysis_id": "TX-SYNTH-RI8-BUNDLE",
        "dataset_id": "GSE134986-SYNTH-RI8",
        "study_accession": "GSE134986",
        "organism": "Homo sapiens",
        "tissue": "HEK293T synthetic",
        "assay": "RNA-seq",
        "data_level": "normalized_counts",
        "normalization_method": "DESeq2 median of ratios",
        "differential_method": "DESeq2",
        "differential_method_version": "1.20.0",
        "differential_design_formula": "~ group",
        "multiple_testing_method": "Benjamini-Hochberg",
        "fdr_threshold": 0.05,
        "absolute_log2_fold_change_threshold": 0.0,
        "gene_set_library_name": "SYNTHETIC_RI8_CURATED_PANELS",
        "gene_set_library_version": "1.0",
        "gene_set_license_reference": "synthetic_in_silico_test_fixture",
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
        ],
    }

    with zipfile.ZipFile(bundle_dir / "GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip", "w") as zf:
        zf.writestr("sample_manifest.csv", sm_buf.getvalue())
        zf.writestr("expression_matrix.csv", em_buf.getvalue())
        zf.writestr("differential_results.csv", dr_buf.getvalue())
        zf.writestr("gene_sets.gmt", gmt_text)
        zf.writestr("metadata.json", json.dumps(metadata))


def test_discover_pathway_core_end_to_end_on_synthetic_workdir(tmp_path: Path):
    workdir = tmp_path / "gse134986_ri8"
    _build_synthetic_ri8_workdir(workdir)

    subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/gse134986/workflow.py"),
            "--workdir",
            str(workdir),
            "pathway-core-audit",
            "--grid-points",
            "5",
            "--max-nfev",
            "25",
            "--duration",
            "3.0",
            "--dt",
            "0.05",
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    report = json.loads(
        (workdir / "reports" / "empirical_ri8_pathway_core_and_practical_identifiability.json").read_text(encoding="utf-8")
    )
    assert report["integration_release"] == "4.97.0-RI8"
    assert report["scientific_scope"]["statistics_computed_by_medusa"] is False
    assert report["scientific_scope"]["parameter_calibration_performed"] is False
    assert report["scientific_scope"]["clinical_use_authorized"] is False

    core = report["pathway_core_discovery"]
    assert core["interaction_universe_gene_count"] == 33
    assert core["per_knockdown_significant_counts"]["OMA1_KD"] == 6
    assert core["per_knockdown_significant_counts"]["DELE1_KD"] == 6
    assert core["per_knockdown_significant_counts"]["HRI_KD"] == 6
    assert core["per_knockdown_significant_counts"]["shared_all_three"] == 5
    assert core["shared_core_direction_breakdown"] == {
        "baseline_induced_attenuated": 3,
        "baseline_repressed_buffered": 2,
        "mixed_or_discordant_interaction_direction": 0,
    }
    dox = core["dox_confounder_overlap"]["shared_3kd_core_on_tested_universe"]
    assert dox["overlap_count"] == 3
    assert set(dox["overlapping_gene_symbols"]) == {"SLC7A11", "SESN2", "HSPA8"}
    assert dox["fisher_two_sided_pvalue"] < 0.01

    live = report["live_ri8_api_diagnostics"]
    assert Path(live["isolated_sqlite_db"]).is_file()
    assert live["api_catalog_extensions"]["integrated_models_latest_extension"] == "4.104.0-RI15"
    assert live["api_catalog_extensions"]["transcriptomics_latest_extension"] == "4.104.0-RI15"
    assert live["practical_identifiability_run"]["digest_valid"] is True
    assert live["practical_identifiability_run"]["linkage_manifest_valid"] is True
    assert live["assay_design_ranking_run"]["digest_valid"] is True
    assert live["assay_design_ranking_run"]["assay_design_ranking"]["top_recommended_single_focus_assay"] == "mitochondrial_damage_mitophagy"

    oma1_audit = live["transcriptomics_coherence_audit"]["perturbation_audits"]["OMA1_KD"]
    assert oma1_audit["audit_digest_valid"] is True
    assert oma1_audit["panels"]["MTUPR_PROTEOSTASIS_CANDIDATE"]["baseline_dominant_direction"] == "downregulated"
    assert oma1_audit["panels"]["MTUPR_PROTEOSTASIS_CANDIDATE"]["coherence_classification"] == "coherent_repression_attenuated"

