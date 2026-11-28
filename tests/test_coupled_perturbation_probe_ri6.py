"""Contract, scientific-boundary, and end-to-end workflow tests for V4.95.0-RI6."""
from __future__ import annotations

import csv
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import zipfile

from fastapi.testclient import TestClient
import pytest

from medusa.biology.integrated import (
    AttenuationModifiers,
    CoupledInitialState,
    CoupledInputs,
    CoupledParameters,
    apply_attenuation_modifiers,
    simulate_paired_attenuation_probe,
)

ROOT = Path(__file__).resolve().parents[1]


def _load_script(rel_path: str, name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel_path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _probe_context() -> dict[str, str]:
    return {
        "species": "Homo sapiens",
        "tissue": "HEK293T synthetic cell culture",
        "cell_type": "HEK293T",
        "model_system": "synthetic_in_silico",
        "condition": "oligomycin stress vs attenuation probe",
    }


def _create_synthetic_gse134986_workdir(workdir: Path) -> None:
    """Create a complete synthetic 28-sample GSE134986 tree including PoW HTML supplements."""
    study_manifest = json.loads((ROOT / "docs" / "gse134986" / "study_manifest_v1.json").read_text(encoding="utf-8"))
    expected = study_manifest["expected_sample_titles"]
    assert len(expected) == 28

    meta_dir = workdir / "metadata"
    proc_dir = workdir / "processed"
    quant_dir = workdir / "quant" / "salmon"
    pub_dir = workdir / "published_reference"
    ana_dir = workdir / "analysis" / "historical-strict"
    ref_dir = workdir / "reference" / "ensembl_97"
    fq_dir = workdir / "fastq"
    for d in (meta_dir, proc_dir, quant_dir, pub_dir, ana_dir, ref_dir, fq_dir):
        d.mkdir(parents=True, exist_ok=True)

    sample_rows = []
    quant_samples = []
    for gsm, title in expected.items():
        if title.startswith("WT_DOX_0_"):
            pert, cond = "control", "dox_0"
        elif title.startswith("WT_DOX_50_"):
            pert, cond = "control", "dox_50"
        elif title.startswith("WT_untreated_"):
            pert, cond = "control", "untreated"
        elif title.startswith("WT_oligomycin_"):
            pert, cond = "control", "oligomycin"
        elif title.startswith("OMA1_KD_"):
            pert = "OMA1_KD"
            cond = "oligomycin" if "oligomycin" in title else "untreated"
        elif title.startswith("DELE1_KD_"):
            pert = "DELE1_KD"
            cond = "oligomycin" if "oligomycin" in title else "untreated"
        else:
            pert = "HRI_KD"
            cond = "oligomycin" if "oligomycin" in title else "untreated"
        rep = title.rsplit("_", 1)[-1]
        sample_rows.append({
            "sample_id": gsm,
            "sample_title": title,
            "perturbation": pert,
            "condition": cond,
            "replicate_number": rep,
        })
        fq_path = fq_dir / f"{gsm}.fastq.gz"
        fq_bytes = f"@{gsm}\nACGT\n+\nIIII\n".encode("utf-8")
        fq_path.write_bytes(fq_bytes)
        q_dir = quant_dir / gsm
        q_dir.mkdir(exist_ok=True)
        q_path = q_dir / "quant.sf"
        q_path.write_text("Name\tLength\tEffectiveLength\tTPM\tNumReads\nENST1\t1000\t800\t10\t20\n", encoding="utf-8")
        quant_samples.append({
            "sample_id": gsm,
            "run_accessions": [f"SRR_{gsm}"],
            "quant_sf": str(q_path),
            "quant_sf_sha256": hashlib.sha256(q_path.read_bytes()).hexdigest(),
            "input_fastq_artifacts": [{
                "path": str(fq_path),
                "sha256": hashlib.sha256(fq_bytes).hexdigest(),
                "md5": hashlib.md5(fq_bytes, usedforsecurity=False).hexdigest(),
                "size_bytes": len(fq_bytes),
            }],
        })

    with (meta_dir / "sample_manifest.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["sample_id", "sample_title", "perturbation", "condition", "replicate_number"])
        w.writeheader()
        w.writerows(sample_rows)

    (quant_dir / "quant_manifest.json").write_text(
        json.dumps({"version": "0.14.1", "option_noLengthCorrection": True, "samples": quant_samples}),
        encoding="utf-8",
    )

    matrix_genes = [
        ("ENSG00000175197", "DDIT3"),
        ("ENSG00000162772", "ATF3"),
        ("ENSG00000128965", "CHAC1"),
        ("ENSG00000070669", "ASNS"),
        ("ENSG00000101255", "TRIB3"),
        ("ENSG00000151012", "SLC7A11"),
        ("ENSG00000087074", "PPP1R15A"),
        ("ENSG00000115414", "ATF5"),
        ("ENSG00000144381", "HSPD1"),
        ("ENSG00000115541", "HSPE1"),
        ("ENSG00000111640", "GAPDH"),
        ("ENSG00000075624", "ACTB"),
    ]
    # External genes present in DESeq2 tables + Ensembl 97 annotation but omitted from normalized matrix.
    external_genes = [
        ("ENSG00000196365", "LONP1"),
        ("ENSG00000125656", "CLPP"),
    ]
    all_annotated = matrix_genes + external_genes
    with (ref_dir / "gene_annotation.tsv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["gene_id", "gene_symbol"])
        for gid, sym in all_annotated:
            w.writerow([gid, sym])

    sample_ids = [r["sample_id"] for r in sample_rows]
    matrix_path = proc_dir / "combined_log2_normalized_expression.csv"
    with matrix_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["gene_id", "gene_symbol", *sample_ids])
        for idx, (gid, sym) in enumerate(matrix_genes):
            vals = []
            for r in sample_rows:
                base = 6.0 + idx * 0.2
                if sym in {"DDIT3", "ATF3", "CHAC1", "ASNS", "TRIB3", "SLC7A11", "PPP1R15A"} and r["perturbation"] == "control" and r["condition"] == "oligomycin":
                    vals.append(f"{base + 2.5:.3f}")
                else:
                    vals.append(f"{base:.3f}")
            w.writerow([gid, sym, *vals])

    (proc_dir / "combined_matrix_manifest.json").write_text(
        json.dumps({"log2_matrix": {"sha256": hashlib.sha256(matrix_path.read_bytes()).hexdigest()}}),
        encoding="utf-8",
    )

    # Blocked PMC PoW HTML supplements (matching real-world acquisition barrier).
    pow_html = b"<!DOCTYPE html><html><script id='cloudpmc-viewer-pow'>POW_CHALLENGE='x'</script></html>"
    supp_files = []
    for tbl in ("1", "2", "5", "6", "7"):
        fname = f"1556365_SuppTable{tbl}.csv"
        fpath = pub_dir / fname
        fpath.write_bytes(pow_html)
        supp_files.append({
            "table": tbl,
            "filename": fname,
            "sha256": hashlib.sha256(pow_html).hexdigest(),
            "size_bytes": len(pow_html),
            "url": f"https://pmc.ncbi.nlm.nih.gov/articles/instance/example/{fname}",
        })
    (pub_dir / "supplementary_manifest.json").write_text(json.dumps({"files": supp_files}), encoding="utf-8")

    with (ana_dir / "software_versions.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["R_version", "tximport", "DESeq2"])
        w.writeheader()
        w.writerow({"R_version": "3.5.1", "tximport": "1.8.0", "DESeq2": "1.20.0"})

    with (ana_dir / "replication_run_summary.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["analysis", "n_samples", "n_genes"])
        w.writeheader()
        for t in ("1", "2", "5", "6", "7"):
            w.writerow({"analysis": f"supp_{t}", "n_samples": "6", "n_genes": str(len(all_annotated))})

    def write_de(filename: str, cid: str, isr_lfc: float, padj: float, ext_lfc: float = 0.2) -> None:
        with (ana_dir / filename).open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=["gene_id", "contrast_id", "baseMean", "log2FoldChange", "lfcSE", "stat", "pvalue", "padj"])
            w.writeheader()
            for gid, sym in all_annotated:
                is_isr = sym in {"DDIT3", "ATF3", "CHAC1", "ASNS", "TRIB3", "SLC7A11", "PPP1R15A"}
                is_ext = sym in {"LONP1", "CLPP"}
                lfc = isr_lfc if is_isr else (ext_lfc if is_ext else 0.05)
                p = padj if (is_isr or (is_ext and abs(ext_lfc) > 1.0)) else 0.85
                w.writerow({
                    "gene_id": gid,
                    "contrast_id": cid,
                    "baseMean": "120.0",
                    "log2FoldChange": str(lfc),
                    "lfcSE": "0.2",
                    "stat": "3.0",
                    "pvalue": str(p / 2.0),
                    "padj": str(p),
                })

    write_de("supp_table_1_dox50_vs_dox0.csv", "control_dox50_vs_dox0", 0.2, 0.7)
    write_de("supp_table_2_control_oligomycin_vs_untreated.csv", "control_oligomycin_vs_untreated", 3.1, 1e-6, ext_lfc=2.0)
    write_de("supp_table_5_oma1_kd_oligomycin_vs_untreated.csv", "oma1_kd_oligomycin_vs_untreated", 0.4, 0.35, ext_lfc=0.2)
    write_de("supp_table_6_dele1_kd_oligomycin_vs_untreated.csv", "dele1_kd_oligomycin_vs_untreated", 0.5, 0.30, ext_lfc=0.2)
    write_de("supp_table_7_hri_kd_oligomycin_vs_untreated.csv", "hri_kd_oligomycin_vs_untreated", 0.6, 0.25, ext_lfc=0.2)
    write_de("factorial_interaction_OMA1_KD.csv", "factorial_interaction_OMA1_KD", -2.7, 1e-4, ext_lfc=-1.8)
    write_de("factorial_interaction_DELE1_KD.csv", "factorial_interaction_DELE1_KD", -2.6, 1e-4, ext_lfc=-1.8)
    write_de("factorial_interaction_HRI_KD.csv", "factorial_interaction_HRI_KD", -2.5, 1e-4, ext_lfc=-1.8)


def test_paired_attenuation_probe_math_and_api_chain(client: TestClient, synthetic_setup: TestClient):
    status = client.get("/biology/integrated-models")
    assert status.status_code == 200
    status_body = status.json()
    assert status_body["integration_release"] == "4.93.0-RI2"
    assert status_body["milestone_extension"] == "4.95.0-RI6"
    assert status_body["latest_extension"] == "4.104.0-RI15"
    assert status_body["supports_perturbation_probe"] is True
    assert status_body["supports_identifiability_audit"] is True
    assert status_body["supports_sensitivity_envelope"] is True
    assert status_body["supports_practical_identifiability"] is True
    assert status_body["supports_assay_design_ranking"] is True

    tx_status = client.get("/biology/transcriptomics")
    assert tx_status.status_code == 200
    assert tx_status.json()["milestone_extension"] == "4.94.0-RI5"
    assert tx_status.json()["latest_extension"] == "4.104.0-RI15"
    assert tx_status.json()["supports_unmatched_differential_gene_ids"] is True
    assert tx_status.json()["supports_panel_coherence_diagnostics"] is True

    with pytest.raises(ValueError, match="within \\[0, 1\\]"):
        AttenuationModifiers(stress_to_isr_scale=1.5)

    base_params = CoupledParameters()
    mods = AttenuationModifiers(
        stress_to_isr_scale=0.15,
        isr_activation_scale=0.25,
        mtupr_activation_scale=0.65,
        damage_to_import_scale=0.30,
    )
    modified = apply_attenuation_modifiers(base_params, mods)
    assert modified.stress_to_isr_coupling == pytest.approx(base_params.stress_to_isr_coupling * 0.15)
    assert modified.isr_activation_rate == pytest.approx(base_params.isr_activation_rate * 0.25)

    unit_probe = simulate_paired_attenuation_probe(
        initial=CoupledInitialState(),
        parameters=base_params,
        inputs=CoupledInputs(environmental_stress=0.80, precursor_load=0.45, protein_synthesis_load=0.40),
        modifiers=mods,
        duration=5.0,
        dt=0.01,
        max_output_points=101,
    )
    deltas = unit_probe["attenuation_summary"]["state_deltas"]
    assert deltas["isr_activity"]["delta"] < 0
    assert deltas["mtupr_program"]["delta"] < 0
    assert unit_probe["attenuation_summary"]["scientific_scope"]["calibration_performed"] is False

    # Bad modifier range is rejected via strict schema validation.
    bad_probe = synthetic_setup.post(
        "/biology/models/coupled-mqc-mtupr/perturbation-probe",
        json={"context": _probe_context(), "modifiers": {"stress_to_isr_scale": -0.1}},
    )
    assert bad_probe.status_code == 422

    probe_resp = synthetic_setup.post(
        "/biology/models/coupled-mqc-mtupr/perturbation-probe",
        json={
            "baseline_run_id": "BIO-RI6-PROBE-BASE-001",
            "perturbed_run_id": "BIO-RI6-PROBE-PERT-001",
            "perturbation_label": "synthetic_oma1_kd_probe",
            "context": _probe_context(),
            "inputs": {"environmental_stress": 0.80, "precursor_load": 0.45, "protein_synthesis_load": 0.40},
            "modifiers": {
                "stress_to_isr_scale": 0.15,
                "isr_activation_scale": 0.25,
                "mtupr_activation_scale": 0.65,
                "damage_to_import_scale": 0.30,
            },
            "duration": 5.0,
            "dt": 0.01,
            "max_output_points": 101,
        },
    )
    assert probe_resp.status_code == 201, probe_resp.text
    body = probe_resp.json()
    assert body["baseline_run_id"] == "BIO-RI6-PROBE-BASE-001"
    assert body["perturbed_run_id"] == "BIO-RI6-PROBE-PERT-001"
    assert body["baseline_run"]["digest_valid"] is True
    assert body["perturbed_run"]["digest_valid"] is True
    assert body["parameter_calibration_performed"] is False
    assert body["biological_validation_claimed"] is False
    assert body["attenuation_summary"]["state_deltas"]["isr_activity"]["delta"] < 0


def test_allow_unmatched_differential_gene_ids_is_opt_in_and_expands_ora_universe(synthetic_setup: TestClient, monkeypatch, tmp_path):
    monkeypatch.setenv("MEDUSA_TRANSCRIPTOMICS_STORAGE", str(tmp_path / "tx_store"))
    samples_csv = (
        "sample_id,condition,biological_replicate_id\n"
        "S1,control,B1\nS2,control,B2\nS3,control,B3\n"
        "S4,stress,B4\nS5,stress,B5\nS6,stress,B6\n"
    ).encode("utf-8")
    matrix_csv = (
        "gene_id,gene_symbol,S1,S2,S3,S4,S5,S6\n"
        "ENSG00000175197,DDIT3,5.0,5.1,4.9,8.0,8.2,7.9\n"
        "ENSG00000111640,GAPDH,6.0,6.1,5.9,6.0,6.1,6.0\n"
        "ENSG00000075624,ACTB,6.2,6.0,6.1,6.2,6.1,6.0\n"
    ).encode("utf-8")
    # Contains ENSG00000162772 (ATF3) and ENSG00000128965 (CHAC1) outside the expression matrix.
    de_csv = (
        "gene_id,gene_symbol,contrast_id,log2FoldChange,pvalue,padj\n"
        "ENSG00000175197,DDIT3,stress_vs_control,3.0,1e-6,1e-4\n"
        "ENSG00000162772,ATF3,stress_vs_control,2.8,1e-6,1e-4\n"
        "ENSG00000128965,CHAC1,stress_vs_control,2.5,1e-5,1e-3\n"
        "ENSG00000111640,GAPDH,stress_vs_control,0.05,0.8,0.9\n"
        "ENSG00000075624,ACTB,stress_vs_control,0.02,0.9,0.95\n"
    ).encode("utf-8")
    gmt = b"EXTERNAL_ONLY_PANEL\tsynthetic\tATF3\tCHAC1\tDDIT3\nHOUSEKEEPING\tsynthetic\tGAPDH\tACTB\n"

    base_meta = {
        "analysis_id": "TX-RI6-UNMATCHED-STRICT",
        "dataset_id": "DATASET-SYN-001",
        "study_accession": "SYNTH-RI6",
        "organism": "Homo sapiens",
        "tissue": "cultured cells",
        "cell_type": "HEK293T",
        "assay": "RNA-seq",
        "data_level": "log2_normalized",
        "normalization_method": "DESeq2",
        "transformation_method": "log2_plus_1",
        "reference_condition": "control",
        "contrasts": [{"contrast_id": "stress_vs_control", "numerator_condition": "stress", "denominator_condition": "control"}],
        "differential_method": "DESeq2",
        "differential_method_version": "1.20.0",
        "differential_design_formula": "~ condition",
        "multiple_testing_method": "Benjamini-Hochberg",
        "gene_set_library_name": "synthetic_panel",
        "gene_set_library_version": "1.0",
        "gene_set_license_reference": "CC0",
    }

    strict_resp = synthetic_setup.post(
        "/biology/transcriptomics/analyses",
        data={"metadata_json": json.dumps(base_meta)},
        files={
            "sample_manifest_file": ("sample_manifest.csv", samples_csv, "text/csv"),
            "expression_matrix_file": ("expression_matrix.csv", matrix_csv, "text/csv"),
            "differential_results_file": ("differential_results.csv", de_csv, "text/csv"),
            "gene_sets_file": ("gene_sets.gmt", gmt, "text/plain"),
        },
    )
    assert strict_resp.status_code == 422
    assert "unknown gene_id" in strict_resp.text

    opt_in_meta = {**base_meta, "analysis_id": "TX-RI6-UNMATCHED-OPTIN", "allow_unmatched_differential_gene_ids": True}
    ok_resp = synthetic_setup.post(
        "/biology/transcriptomics/analyses",
        data={"metadata_json": json.dumps(opt_in_meta)},
        files={
            "sample_manifest_file": ("sample_manifest.csv", samples_csv, "text/csv"),
            "expression_matrix_file": ("expression_matrix.csv", matrix_csv, "text/csv"),
            "differential_results_file": ("differential_results.csv", de_csv, "text/csv"),
            "gene_sets_file": ("gene_sets.gmt", gmt, "text/plain"),
        },
    )
    assert ok_resp.status_code == 201, ok_resp.text
    results = ok_resp.json()["results"]
    diff_report = results["differential_report"]
    assert diff_report["gene_universe_mode"] == "expression_matrix_and_external_differential_symbols"
    assert diff_report["unmatched_differential_gene_ids_count"] == 2
    assert diff_report["expanded_ora_universe_symbol_count"] == 5
    ora_sets = {row["gene_set"]: row for row in results["enrichment_report"]["results"]}
    assert ora_sets["EXTERNAL_ONLY_PANEL"]["overlap_count"] == 3


def test_build_ri5_bundle_and_ingest_empirical_audit_end_to_end(tmp_path: Path):
    workdir = tmp_path / "gse_synth"
    _create_synthetic_gse134986_workdir(workdir)

    base_cmd = [
        sys.executable,
        str(ROOT / "scripts/gse134986/build_api_bundles.py"),
        "--sample-manifest", str(workdir / "metadata" / "sample_manifest.csv"),
        "--log2-matrix", str(workdir / "processed" / "combined_log2_normalized_expression.csv"),
        "--matrix-manifest", str(workdir / "processed" / "combined_matrix_manifest.json"),
        "--quant-manifest", str(workdir / "quant" / "salmon" / "quant_manifest.json"),
        "--supplementary-manifest", str(workdir / "published_reference" / "supplementary_manifest.json"),
        "--analysis-dir", str(workdir / "analysis" / "historical-strict"),
        "--analysis-mode", "historical-strict",
        "--outdir", str(workdir / "api_bundles"),
    ]
    # Strict mode without --allow-pending-supplements must still reject PMC PoW HTML.
    strict_run = subprocess.run(base_cmd, check=False, capture_output=True, text=True)
    assert strict_run.returncode != 0

    subprocess.run([
        sys.executable,
        str(ROOT / "scripts/gse134986/workflow.py"),
        "--workdir", str(workdir),
        "build-ri5-bundle",
        "--allow-pending-supplements",
    ], check=True, capture_output=True, text=True)

    bundle_zip = workdir / "api_bundles" / "GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip"
    assert bundle_zip.is_file()
    manifest = json.loads((workdir / "api_bundles" / "api_bundle_manifest.json").read_text(encoding="utf-8"))
    assert manifest["published_supplements_status"] == "blocked_by_pmc_pow_challenge"
    assert manifest["multi_contrast_ri5_bundle"]["contrast_count"] == 8

    with zipfile.ZipFile(bundle_zip, "r") as zf:
        meta = json.loads(zf.read("metadata.json").decode("utf-8"))
        assert meta["allow_unmatched_differential_gene_ids"] is True
        assert meta["reference_condition"] == "CONTROL__UNTREATED"

    # Run end-to-end ingestion into an isolated SQLite DB via workflow CLI.
    subprocess.run([
        sys.executable,
        str(ROOT / "scripts/gse134986/workflow.py"),
        "--workdir", str(workdir),
        "ingest-empirical-audit",
    ], check=True, capture_output=True, text=True)

    summary = json.loads((workdir / "reports" / "empirical_ri6_audit_summary.json").read_text(encoding="utf-8"))
    assert summary["integration_release"] == "4.95.0-RI6"
    assert summary["analysis_digest_valid"] is True
    assert summary["artifact_integrity_valid"] is True
    assert summary["published_supplements_status"] == "blocked_by_pmc_pow_challenge"
    assert summary["contrast_count"] == 8
    assert summary["differential_summary"]["gene_universe_mode"] == "expression_matrix_and_external_differential_symbols"
    assert summary["differential_summary"]["unmatched_differential_gene_ids_count"] == 2
    assert summary["audit_count"] == 3
    for audit in summary["audits"]:
        assert audit["audit_digest_valid"] is True
        assert audit["panel_classifications"]["ISR_ATF4_RESPONSE_CANDIDATE"]["classification"] == "attenuated_toward_baseline"
        checks = {c["signature_id"]: c for c in audit["qualitative_proxy_checks"]}
        assert checks["ISR_ATF4_RESPONSE_CANDIDATE"]["qualitative_status"] == "directionally_consistent_attenuation"
    assert (workdir / "api_ingest" / "medusa_empirical_ingest.sqlite").is_file()


def test_consolidate_chat_history_handles_conversations_json_and_html_dir(tmp_path: Path):
    mod = _load_script("scripts/consolidate_chat_history.py", "ri6_chat_history")
    assert mod.REPO_ROOT == ROOT
    assert mod.DEFAULT_OUTPUT_DIR == ROOT / "docs" / "history"
    share8_json = tmp_path / "share8.json"
    share8_json.write_text(
        json.dumps({
            "title": "Informações sobre chimpanzé fêmea (8)",
            "url": "https://chatgpt.com/share/6af77cae-61e8-83e9-ad9e-7aa6489a6a6d",
            "mainText": "Chat 8 verbatim test body.",
        }),
        encoding="utf-8",
    )
    conversations_json = tmp_path / "conversations.json"
    conversations_json.write_text(
        json.dumps([
            {
                "title": "Informações sobre chimpanzé fêmea",
                "conversation_id": "6ae95f96-f824-83e9-8fc5-e48454bf37f1",
                "create_time": 1700000000.0,
                "current_node": "n2",
                "mapping": {
                    "n1": {
                        "id": "n1",
                        "parent": None,
                        "message": {"id": "m1", "author": {"role": "user"}, "content": {"parts": ["Vamos evoluir MEDUSA"]}},
                    },
                    "n2": {
                        "id": "n2",
                        "parent": "n1",
                        "message": {"id": "m2", "author": {"role": "assistant"}, "content": {"parts": ["MEDUSA V3.3.2 concluída"]}},
                    },
                },
            }
        ]),
        encoding="utf-8",
    )
    saved_dir = tmp_path / "saved_html"
    saved_dir.mkdir()
    (saved_dir / "chat_manual.html").write_text("<html><body><p>Manual backup text</p></body></html>", encoding="utf-8")

    out_dir = tmp_path / "history_out"
    result = mod.consolidate_history(
        output_dir=out_dir,
        share8_json=share8_json,
        conversations_json=conversations_json,
        html_dir=saved_dir,
    )
    assert result["summary"]["retrieved_verbatim_count"] == 1
    assert result["summary"]["ingested_from_conversations_json_count"] == 1
    assert result["summary"]["ingested_from_html_dir_count"] == 1
    assert (out_dir / "PROJECT_EVOLUTION_INDEX.md").is_file()
    assert (out_dir / "CHAT_08_VERBATIM.md").is_file()
    assert (out_dir / "imported_saved_pages" / "chat_manual.txt").read_text(encoding="utf-8").strip() == "Manual backup text"
