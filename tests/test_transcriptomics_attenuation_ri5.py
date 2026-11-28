"""Contract, scientific-boundary, and API tests for V4.94.0-RI5 multi-contrast attenuation audits."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from medusa.transcriptomics.attenuation import evaluate_perturbation_attenuation

ROOT = Path(__file__).resolve().parents[1]


def _load_script(rel_path: str, name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel_path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _make_ri5_upload_files() -> dict[str, tuple[str, bytes, str]]:
    sample_manifest = (
        "sample_id,condition,biological_replicate_id,batch\n"
        "S1,control_untreated,BR1,B1\n"
        "S2,control_untreated,BR2,B1\n"
        "S3,control_oligo,BR3,B1\n"
        "S4,control_oligo,BR4,B1\n"
        "S5,kd_untreated,BR5,B1\n"
        "S6,kd_untreated,BR6,B1\n"
        "S7,kd_oligo,BR7,B1\n"
        "S8,kd_oligo,BR8,B1\n"
    ).encode("utf-8")

    genes = [
        ("ENSG00000175197", "DDIT3"),
        ("ENSG00000162772", "ATF3"),
        ("ENSG00000128965", "CHAC1"),
        ("ENSG00000070669", "ASNS"),
        ("ENSG00000101255", "TRIB3"),
        ("ENSG00000151012", "SLC7A11"),
        ("ENSG00000087074", "PPP1R15A"),
        ("ENSG00000168209", "DDIT4"),
        ("ENSG00000105329", "TGFB1"),
        ("ENSG00000111640", "GAPDH"),
        ("ENSG00000075624", "ACTB"),
    ]
    expr_lines = ["gene_id,gene_symbol,S1,S2,S3,S4,S5,S6,S7,S8"]
    for idx, (gid, sym) in enumerate(genes):
        base = 6.0 + idx * 0.25
        # Strong log2 induction in control_oligo (S3/S4), blunted in kd_oligo (S7/S8) for first 8 stress genes.
        ctrl_oligo = base + (3.2 if idx < 8 else 0.1)
        kd_oligo = base + (0.6 if idx < 8 else 0.05)
        expr_lines.append(
            f"{gid},{sym},{base:.3f},{base + 0.12:.3f},{ctrl_oligo:.3f},{ctrl_oligo + 0.14:.3f},"
            f"{base + 0.05:.3f},{base + 0.18:.3f},{kd_oligo:.3f},{kd_oligo + 0.10:.3f}"
        )
    expression_csv = ("\n".join(expr_lines) + "\n").encode("utf-8")

    de_lines = ["gene_id,gene_symbol,contrast_id,log2FoldChange,pvalue,padj"]
    for idx, (gid, sym) in enumerate(genes):
        if idx < 8:
            de_lines.append(f"{gid},{sym},control_oligo_vs_untreated,3.15,1e-8,1e-6")
            de_lines.append(f"{gid},{sym},kd_oligo_vs_untreated,0.45,0.22,0.35")
            de_lines.append(f"{gid},{sym},interaction_kd,-2.70,1e-6,1e-4")
        else:
            de_lines.append(f"{gid},{sym},control_oligo_vs_untreated,0.08,0.70,0.85")
            de_lines.append(f"{gid},{sym},kd_oligo_vs_untreated,0.05,0.78,0.90")
            de_lines.append(f"{gid},{sym},interaction_kd,-0.03,0.90,0.95")
    differential_csv = ("\n".join(de_lines) + "\n").encode("utf-8")

    gmt = (
        "HALLMARK_ISR_CONTEXT\tsynthetic\tDDIT3\tATF3\tCHAC1\tASNS\tTRIB3\tSLC7A11\tPPP1R15A\n"
        "HOUSEKEEPING_CTRL\tsynthetic\tGAPDH\tACTB\n"
    ).encode("utf-8")

    return {
        "sample_manifest_file": ("sample_manifest.csv", sample_manifest, "text/csv"),
        "expression_matrix_file": ("expression_matrix.csv", expression_csv, "text/csv"),
        "differential_results_file": ("differential_results.csv", differential_csv, "text/csv"),
        "gene_sets_file": ("gene_sets.gmt", gmt, "text/plain"),
    }


def _ri5_metadata(analysis_id: str, dataset_id: str) -> dict:
    return {
        "analysis_id": analysis_id,
        "dataset_id": dataset_id,
        "study_accession": "SYNTH-GSE134986-RI5",
        "organism": "Homo sapiens",
        "tissue": "cultured cells",
        "cell_type": "HeLa synthetic fixture",
        "assay": "RNA-seq",
        "data_level": "log2_normalized",
        "normalization_method": "DESeq2_median_of_ratios",
        "transformation_method": "log2_plus_1",
        "reference_condition": "control_untreated",
        "contrasts": [
            {
                "contrast_id": "control_oligo_vs_untreated",
                "numerator_condition": "control_oligo",
                "denominator_condition": "control_untreated",
            },
            {
                "contrast_id": "kd_oligo_vs_untreated",
                "numerator_condition": "kd_oligo",
                "denominator_condition": "kd_untreated",
            },
            {
                "contrast_id": "interaction_kd",
                "numerator_condition": "kd_oligo",
                "denominator_condition": "control_oligo",
            },
        ],
        "differential_method": "DESeq2",
        "differential_method_version": "1.20.0",
        "differential_design_formula": "~ perturbation + condition + perturbation:condition",
        "multiple_testing_method": "Benjamini-Hochberg",
        "gene_set_library_name": "synthetic_isr_panel",
        "gene_set_library_version": "1.0",
        "gene_set_license_reference": "CC0-synthetic-fixture",
        "model_version_ids": ["MEDUSA-BIO-MTUPR-ISR-1.0.0"],
    }


def test_evaluate_perturbation_attenuation_classifies_panels_and_edge_cases():
    diff_report = {
        "rows_by_contrast": {
            "base": [
                {"gene_id": "G1", "gene_symbol": "ATF3", "log2FoldChange": 3.0, "padj": 1e-5},
                {"gene_id": "G2", "gene_symbol": "DDIT3", "log2FoldChange": 3.5, "padj": 1e-6},
                {"gene_id": "G3", "gene_symbol": "CHAC1", "log2FoldChange": 2.8, "padj": 1e-4},
                {"gene_id": "G4", "gene_symbol": "ATF5", "log2FoldChange": 2.0, "padj": 1e-4},
                {"gene_id": "G5", "gene_symbol": "HSPD1", "log2FoldChange": 2.2, "padj": 1e-4},
                {"gene_id": "G6", "gene_symbol": "LONP1", "log2FoldChange": 1.8, "padj": 1e-4},
                {"gene_id": "G7", "gene_symbol": "OMA1", "log2FoldChange": 0.1, "padj": 0.9},
            ],
            "pert": [
                {"gene_id": "G1", "gene_symbol": "ATF3", "log2FoldChange": 0.5, "padj": 0.3},
                {"gene_id": "G2", "gene_symbol": "DDIT3", "log2FoldChange": 0.6, "padj": 0.25},
                {"gene_id": "G3", "gene_symbol": "CHAC1", "log2FoldChange": 0.4, "padj": 0.4},
                {"gene_id": "G4", "gene_symbol": "ATF5", "log2FoldChange": 2.9, "padj": 1e-5},
                {"gene_id": "G5", "gene_symbol": "HSPD1", "log2FoldChange": 3.1, "padj": 1e-5},
                {"gene_id": "G6", "gene_symbol": "LONP1", "log2FoldChange": 2.6, "padj": 1e-5},
                {"gene_id": "G7", "gene_symbol": "OMA1", "log2FoldChange": 0.2, "padj": 0.8},
            ],
            "inter": [
                {"gene_id": "G1", "gene_symbol": "ATF3", "log2FoldChange": -2.5, "padj": 1e-4},
                {"gene_id": "G2", "gene_symbol": "DDIT3", "log2FoldChange": -2.9, "padj": 1e-5},
                {"gene_id": "G3", "gene_symbol": "CHAC1", "log2FoldChange": -2.4, "padj": 1e-4},
                {"gene_id": "G4", "gene_symbol": "ATF5", "log2FoldChange": 0.9, "padj": 0.02},
                {"gene_id": "G5", "gene_symbol": "HSPD1", "log2FoldChange": 0.9, "padj": 0.02},
                {"gene_id": "G6", "gene_symbol": "LONP1", "log2FoldChange": 0.8, "padj": 0.03},
                {"gene_id": "G7", "gene_symbol": "OMA1", "log2FoldChange": 0.1, "padj": 0.9},
            ],
        }
    }
    report = evaluate_perturbation_attenuation(
        differential_report=diff_report,
        baseline_contrast_id="base",
        perturbed_contrast_id="pert",
        interaction_contrast_id="inter",
        fdr_threshold=0.05,
        lfc_threshold=0.0,
    )
    by_panel = {p["signature_id"]: p for p in report["panels"]}
    isr = by_panel["ISR_ATF4_RESPONSE_CANDIDATE"]
    mtupr = by_panel["MTUPR_PROTEOSTASIS_CANDIDATE"]
    mito = by_panel["MITO_IMPORT_ISR_CONTEXT_CANDIDATE"]
    assert isr["classification"] == "attenuated_toward_baseline"
    assert isr["directional_attenuation_fraction"] > 0.75
    assert isr["interaction_opposed_baseline_direction_count"] == 3
    assert mtupr["classification"] == "amplified_beyond_baseline"
    assert mito["classification"] == "insufficient_baseline_shift"
    assert report["scientific_scope"] == {
        "statistics_computed_by_medusa": False,
        "parameter_calibration_performed": False,
        "mechanistic_validation_claimed": False,
        "clinical_use_authorized": False,
    }


def test_ri5_status_multi_contrast_ora_and_cross_layer_audit_flow(synthetic_setup: TestClient, tmp_path, monkeypatch):
    monkeypatch.setenv("MEDUSA_TRANSCRIPTOMICS_STORAGE", str(tmp_path / "tx_store"))

    status_resp = synthetic_setup.get("/biology/transcriptomics")
    assert status_resp.status_code == 200, status_resp.text
    status_body = status_resp.json()
    assert status_body["milestone_extension"] == "4.94.0-RI5"
    assert status_body["supports_multi_contrast_ora"] is True
    assert status_body["supports_cross_contrast_attenuation_audit"] is True
    assert status_body["clinical_use_authorized"] is False

    files = _make_ri5_upload_files()
    meta_json = json.dumps(_ri5_metadata("TX-RI5-FAIL-SINGLE", "DATASET-SYN-001"))
    # Default contract preserves RI3 single-contrast guard when ora_all_contrasts is omitted/false.
    single_err = synthetic_setup.post(
        "/biology/transcriptomics/analyses",
        data={"metadata_json": meta_json},
        files=files,
    )
    assert single_err.status_code == 422

    # Opt-in multi-contrast ORA runs independently across all declared contrasts.
    multi_meta = json.dumps(_ri5_metadata("TX-RI5-MULTI-001", "DATASET-SYN-001"))
    created = synthetic_setup.post(
        "/biology/transcriptomics/analyses",
        data={"metadata_json": multi_meta, "ora_all_contrasts": "true"},
        files=files,
    )
    assert created.status_code == 201, created.text
    analysis = created.json()
    enrich = analysis["results"]["enrichment_report"]
    assert enrich["status"] == "multi_contrast_exploratory_ora_completed"
    assert enrich["contrast_count"] == 3
    assert set(enrich["contrast_results"]) == {
        "control_oligo_vs_untreated",
        "kd_oligo_vs_untreated",
        "interaction_kd",
    }

    # Create paired synthetic ODE runs representing baseline stress vs attenuated ISR activation.
    ode_context = {
        "species": "Homo sapiens",
        "tissue": "cultured cells",
        "cell_type": "HeLa synthetic fixture",
        "model_system": "synthetic in_silico",
        "condition": "synthetic attenuation fixture",
    }
    base_ode = synthetic_setup.post("/biology/models/coupled-mqc-mtupr/simulate", json={
        "run_id": "BIO-RI5-BASE-001",
        "context": ode_context,
        "duration": 2.0,
        "dt": 0.01,
        "inputs": {"environmental_stress": 0.75, "precursor_load": 0.4, "protein_synthesis_load": 0.5},
        "parameters": {"isr_activation_rate": 0.45, "mtupr_activation_rate": 0.30},
    })
    assert base_ode.status_code == 201, base_ode.text

    pert_ode = synthetic_setup.post("/biology/models/coupled-mqc-mtupr/simulate", json={
        "run_id": "BIO-RI5-PERT-001",
        "context": ode_context,
        "duration": 2.0,
        "dt": 0.01,
        "inputs": {"environmental_stress": 0.75, "precursor_load": 0.4, "protein_synthesis_load": 0.5},
        "parameters": {"isr_activation_rate": 0.02, "mtupr_activation_rate": 0.05},
    })
    assert pert_ode.status_code == 201, pert_ode.text

    audit_resp = synthetic_setup.post("/biology/transcriptomics/audits", json={
        "audit_id": "TXA-RI5-AUDIT-001",
        "analysis_id": "TX-RI5-MULTI-001",
        "baseline_contrast_id": "control_oligo_vs_untreated",
        "perturbed_contrast_id": "kd_oligo_vs_untreated",
        "interaction_contrast_id": "interaction_kd",
        "baseline_run_id": "BIO-RI5-BASE-001",
        "perturbed_run_id": "BIO-RI5-PERT-001",
        "fdr_threshold": 0.05,
    })
    assert audit_resp.status_code == 201, audit_resp.text
    audit = audit_resp.json()
    assert audit["audit_digest_valid"] is True
    assert audit["immutable"] is True
    assert audit["statistics_computed_by_medusa"] is False
    assert audit["parameter_calibration_performed"] is False
    assert audit["clinical_use_authorized"] is False
    report = audit["report"]
    assert report["calibration_gate"]["eligible_for_parameter_calibration"] is False
    assert report["calibration_gate"]["status"] == "blocked"
    assert len(report["unmeasured_mechanistic_layers"]) >= 5
    checks = {c["signature_id"]: c for c in report["qualitative_proxy_checks"]}
    assert checks["ISR_ATF4_RESPONSE_CANDIDATE"]["qualitative_status"] == "directionally_consistent_attenuation"
    assert checks["ISR_ATF4_RESPONSE_CANDIDATE"]["simulated_delta"] < 0

    fetched = synthetic_setup.get("/biology/transcriptomics/audits/TXA-RI5-AUDIT-001")
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["audit_digest"] == audit["audit_digest"]

    listed = synthetic_setup.get("/biology/transcriptomics/audits", params={"analysis_id": "TX-RI5-MULTI-001"})
    assert listed.status_code == 200, listed.text
    assert listed.json()["total_returned"] == 1
    assert listed.json()["items"][0]["audit_id"] == "TXA-RI5-AUDIT-001"

    # Tampered artifact on disk must block subsequent interpretive audits.
    diff_path = tmp_path / "tx_store" / "TX-RI5-MULTI-001" / "differential_results.csv"
    diff_path.write_text("tampered\n", encoding="utf-8")
    tampered = synthetic_setup.post("/biology/transcriptomics/audits", json={
        "audit_id": "TXA-RI5-AUDIT-TAMPER",
        "analysis_id": "TX-RI5-MULTI-001",
        "baseline_contrast_id": "control_oligo_vs_untreated",
        "perturbed_contrast_id": "kd_oligo_vs_untreated",
    })
    assert tampered.status_code == 409


def test_ri5_interpretive_audit_requires_paired_runs_and_enforces_db_triggers(synthetic_setup: TestClient, tmp_path):
    import os
    import subprocess
    import sys
    from datetime import datetime, timezone
    from sqlalchemy.orm import Session
    from medusa.domain.models import Dataset, TranscriptomicsAnalysis, TranscriptomicsInterpretiveAudit

    # Contract checks: single ODE run without partner must fail validation.
    bad = synthetic_setup.post("/biology/transcriptomics/audits", json={
        "analysis_id": "TX-RI5-MISSING",
        "baseline_contrast_id": "c1",
        "perturbed_contrast_id": "c2",
        "baseline_run_id": "BIO-ONLY-ONE",
    })
    assert bad.status_code == 422

    # SQLite Alembic 0043 migration + append-only trigger check.
    db_path = tmp_path / "ri5_trigger.db"
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path}"}
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=str(ROOT), env=env, check=True)

    engine = create_engine(f"sqlite:///{db_path}")
    now = datetime.now(timezone.utc)
    try:
        with Session(engine) as session:
            session.add(Dataset(
                dataset_id="DS-T",
                name="test",
                version="1",
                source_type="synthetic",
                access_status="approved",
                created_at=now,
            ))
            session.add(TranscriptomicsAnalysis(
                analysis_id="TX-TRIG-1",
                dataset_id="DS-T",
                analysis_status="completed",
                data_scope="synthetic",
                metadata_json={},
                sample_manifest_json=[],
                qc_report_json={},
                result_report_json={},
                artifact_manifest_json={},
                analysis_digest="a" * 64,
                created_by="tester",
                created_at=now,
            ))
            session.add(TranscriptomicsInterpretiveAudit(
                audit_id="TXA-TRIG-1",
                analysis_id="TX-TRIG-1",
                dataset_id="DS-T",
                data_scope="synthetic",
                audit_status="completed",
                baseline_contrast_id="b",
                perturbed_contrast_id="p",
                request_json={},
                report_json={},
                audit_digest="b" * 64,
                created_by="tester",
                created_at=now,
            ))
            session.commit()

        with engine.begin() as conn:
            with pytest.raises(IntegrityError):
                conn.execute(text(
                    "UPDATE transcriptomics_interpretive_audits SET audit_status='blocked' WHERE audit_id='TXA-TRIG-1'"
                ))
    finally:
        engine.dispose()


def test_summarize_deseq2_factorial_script_runs_on_synthetic_workdir(tmp_path):
    mod = _load_script("scripts/gse134986/summarize_deseq2_factorial.py", "ri5_factorial_summary")
    workdir = tmp_path / "gse134986"
    ref_dir = workdir / "reference" / "ensembl_97"
    ana_dir = workdir / "analysis" / "historical-strict"
    ref_dir.mkdir(parents=True)
    ana_dir.mkdir(parents=True)

    (ref_dir / "gene_annotation.tsv").write_text(
        "gene_id\tgene_symbol\n"
        "ENSG1\tDDIT3\n"
        "ENSG2\tATF3\n"
        "ENSG3\tCHAC1\n",
        encoding="utf-8",
    )

    def write_csv(filename: str, contrast: str, lfcs: list[float], padjs: list[float]) -> None:
        lines = ["gene_id,contrast_id,baseMean,log2FoldChange,lfcSE,stat,pvalue,padj"]
        for gid, lfc, padj in zip(("ENSG1", "ENSG2", "ENSG3"), lfcs, padjs):
            lines.append(f"{gid},{contrast},100.0,{lfc},0.2,3.0,{padj},{padj}")
        (ana_dir / filename).write_text("\n".join(lines) + "\n", encoding="utf-8")

    write_csv("supp_table_2_control_oligomycin_vs_untreated.csv", "control_oligomycin_vs_untreated", [3.0, 2.8, 2.5], [1e-6, 1e-5, 1e-5])
    for pert, fname, lfc_vals in [
        ("OMA1_KD", "supp_table_5_oma1_kd_oligomycin_vs_untreated.csv", [0.4, 0.3, 0.2]),
        ("DELE1_KD", "supp_table_6_dele1_kd_oligomycin_vs_untreated.csv", [0.5, 0.4, 0.3]),
        ("HRI_KD", "supp_table_7_hri_kd_oligomycin_vs_untreated.csv", [0.6, 0.5, 0.4]),
    ]:
        write_csv(fname, f"{pert}_oligomycin_vs_untreated", lfc_vals, [0.4, 0.5, 0.6])
        write_csv(f"factorial_oligomycin_effect_{pert}.csv", f"factorial_oligomycin_effect_{pert}", lfc_vals, [0.4, 0.5, 0.6])
        write_csv(f"factorial_interaction_{pert}.csv", f"factorial_interaction_{pert}", [-2.6, -2.5, -2.3], [1e-4, 1e-4, 1e-4])
        write_csv(f"factorial_baseline_{pert}_vs_control.csv", f"factorial_baseline_{pert}_vs_control", [0.0, 0.1, -0.1], [0.9, 0.8, 0.8])

    report = mod.summarize_deseq2_factorial(workdir=workdir, mode="historical-strict")
    assert report["schema"] == "medusa.gse134986.factorial_attenuation_summary.v1"
    assert len(report["report_sha256"]) == 64
    assert report["scientific_scope"]["parameter_calibration_performed"] is False
    for pert in ("OMA1_KD", "DELE1_KD", "HRI_KD"):
        panels = {
            p["signature_id"]: p
            for p in report["perturbations"][pert]["separate_two_group_attenuation"]["panels"]
        }
        assert panels["ISR_ATF4_RESPONSE_CANDIDATE"]["classification"] == "attenuated_toward_baseline"
        assert report["perturbations"][pert]["factorial_model_summary"]["interaction_significant_count"] == 3
