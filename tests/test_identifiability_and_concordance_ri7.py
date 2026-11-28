"""Unit, API, and synthetic GSE134986 concordance tests for V4.96.0-RI7."""
from __future__ import annotations

import csv
import json
from pathlib import Path
import subprocess
import sys

from fastapi.testclient import TestClient
import pytest

from medusa.biology.integrated.coupled import (
    CoupledInitialState,
    CoupledInputs,
    CoupledParameters,
)
from medusa.biology.integrated.identifiability import (
    OBSERVATION_LAYERS,
    analyze_identifiability_design,
    compare_observation_identifiability,
    compute_sensitivity_jacobian,
    evaluate_sensitivity_envelope,
)
from medusa.biology.integrated.perturbation import AttenuationModifiers

ROOT = Path(__file__).resolve().parents[1]


def _context() -> dict[str, str]:
    return {
        "species": "Homo sapiens",
        "tissue": "HEK293T synthetic cell culture",
        "cell_type": "HEK293T",
        "model_system": "synthetic_in_silico",
        "condition": "identifiability and sensitivity diagnostic",
    }


def _build_concordance_workdir(workdir: Path) -> None:
    """Create a self-contained 28-sample GSE134986 fixture exercising concordance & knockdown QC."""
    study_manifest = json.loads((ROOT / "docs" / "gse134986" / "study_manifest_v1.json").read_text(encoding="utf-8"))
    expected = study_manifest["expected_sample_titles"]
    assert len(expected) == 28

    meta_dir = workdir / "metadata"
    proc_dir = workdir / "processed"
    ana_dir = workdir / "analysis" / "historical-strict"
    for directory in (meta_dir, proc_dir, ana_dir):
        directory.mkdir(parents=True, exist_ok=True)

    sample_rows: list[dict[str, str]] = []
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
            pert, cond = "OMA1_KD", ("oligomycin" if "oligomycin" in title else "untreated")
        elif title.startswith("DELE1_KD_"):
            pert, cond = "DELE1_KD", ("oligomycin" if "oligomycin" in title else "untreated")
        else:
            pert, cond = "HRI_KD", ("oligomycin" if "oligomycin" in title else "untreated")
        sample_rows.append({
            "sample_id": gsm,
            "sample_title": title,
            "perturbation": pert,
            "condition": cond,
            "replicate_number": title.rsplit("_", 1)[-1],
        })

    with (meta_dir / "sample_manifest.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["sample_id", "sample_title", "perturbation", "condition", "replicate_number"])
        w.writeheader()
        w.writerows(sample_rows)

    genes = [
        ("ENSG00000162600", "OMA1", 64.0),
        ("ENSG00000081791", "DELE1", 48.0),
        ("ENSG00000086232", "EIF2AK1", 128.0),
        ("ENSG00000175197", "DDIT3", 96.0),
        ("ENSG00000162772", "ATF3", 80.0),
        ("ENSG00000128965", "CHAC1", 112.0),
        ("ENSG00000111640", "GAPDH", 512.0),
    ]
    sample_ids = [r["sample_id"] for r in sample_rows]

    def geo_count(row_info: dict[str, str], sym: str, base_count: float) -> float:
        pert = row_info["perturbation"]
        cond = row_info["condition"]
        if (pert == "OMA1_KD" and sym == "OMA1") or (pert == "DELE1_KD" and sym == "DELE1") or (pert == "HRI_KD" and sym == "EIF2AK1"):
            return 1.0
        if pert == "control" and cond == "oligomycin" and sym in {"DDIT3", "ATF3", "CHAC1"}:
            return base_count * 4.0
        return base_count

    import math

    with (proc_dir / "combined_normalized_counts.csv").open("w", newline="", encoding="utf-8") as f_norm, (
        proc_dir / "combined_log2_normalized_expression.csv"
    ).open("w", newline="", encoding="utf-8") as f_log2:
        wn = csv.writer(f_norm)
        wl = csv.writer(f_log2)
        wn.writerow(["gene_id", "gene_symbol", *sample_ids])
        wl.writerow(["gene_id", "gene_symbol", *sample_ids])
        for gid, sym, base_c in genes:
            counts = [geo_count(r, sym, base_c) for r in sample_rows]
            wn.writerow([gid, sym, *[f"{c:.4f}" for c in counts]])
            wl.writerow([gid, sym, *[f"{math.log2(c + 1.0):.6f}" for c in counts]])

    extra_deseq_gene = ("ENSG00000196365", "LONP1", 150.0)
    all_deseq_genes = [*genes, extra_deseq_gene]
    stratum_specs = [
        ("supp_table_1_dox50_vs_dox0_normalized_counts.csv", lambda r: r["condition"] in {"dox_0", "dox_50"}),
        ("supp_table_2_control_oligomycin_vs_untreated_normalized_counts.csv", lambda r: r["perturbation"] == "control" and r["condition"] in {"untreated", "oligomycin"}),
        ("supp_table_5_oma1_kd_oligomycin_vs_untreated_normalized_counts.csv", lambda r: r["perturbation"] == "OMA1_KD"),
        ("supp_table_6_dele1_kd_oligomycin_vs_untreated_normalized_counts.csv", lambda r: r["perturbation"] == "DELE1_KD"),
        ("supp_table_7_hri_kd_oligomycin_vs_untreated_normalized_counts.csv", lambda r: r["perturbation"] == "HRI_KD"),
    ]
    for fname, pred in stratum_specs:
        sub_rows = [r for r in sample_rows if pred(r)]
        with (ana_dir / fname).open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["gene_id", *[r["sample_id"] for r in sub_rows]])
            for gid, sym, base_c in all_deseq_genes:
                vals = [f"{geo_count(r, sym, base_c) * 1.15 + 2.0:.4f}" for r in sub_rows]
                w.writerow([gid, *vals])

    def write_de(fname: str, contrast: str, lfc_map: dict[str, tuple[float, float, str]]) -> None:
        with (ana_dir / fname).open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["gene_id", "contrast_id", "baseMean", "log2FoldChange", "lfcSE", "stat", "pvalue", "padj"])
            for gid, sym, base_c in all_deseq_genes:
                lfc, pval, padj_str = lfc_map.get(sym, (0.05, 0.80, "0.95"))
                w.writerow([gid, contrast, f"{base_c:.2f}", f"{lfc:.4f}", "0.25", "-4.0", f"{pval:.3e}", padj_str])

    write_de("supp_table_1_dox50_vs_dox0.csv", "DOX_50_vs_DOX_0", {"GAPDH": (0.1, 0.7, "0.85")})
    write_de("supp_table_2_control_oligomycin_vs_untreated.csv", "control_oligomycin_vs_untreated", {
        "DDIT3": (3.0, 1e-10, "1e-8"),
        "ATF3": (2.5, 1e-8, "1e-6"),
        "CHAC1": (2.8, 1e-9, "1e-7"),
    })
    for pert, kd_file, inter_file, base_file, target_sym in [
        ("OMA1_KD", "supp_table_5_oma1_kd_oligomycin_vs_untreated.csv", "factorial_interaction_OMA1_KD.csv", "factorial_baseline_OMA1_KD_vs_control.csv", "OMA1"),
        ("DELE1_KD", "supp_table_6_dele1_kd_oligomycin_vs_untreated.csv", "factorial_interaction_DELE1_KD.csv", "factorial_baseline_DELE1_KD_vs_control.csv", "DELE1"),
        ("HRI_KD", "supp_table_7_hri_kd_oligomycin_vs_untreated.csv", "factorial_interaction_HRI_KD.csv", "factorial_baseline_HRI_KD_vs_control.csv", "EIF2AK1"),
    ]:
        write_de(kd_file, f"{pert}_oligomycin_vs_untreated", {"DDIT3": (0.2, 0.5, "0.8"), "ATF3": (0.1, 0.6, "0.85"), "CHAC1": (0.3, 0.4, "0.7")})
        write_de(inter_file, f"factorial_interaction_{pert}", {"DDIT3": (-2.8, 1e-8, "1e-6"), "ATF3": (-2.4, 1e-7, "1e-5"), "CHAC1": (-2.5, 1e-7, "1e-5")})
        # Mirror DESeq2 Cook's padj=NA with strong negative log2FC and tiny p-value for DELE1/OMA1.
        padj_val = "1e-40" if pert == "HRI_KD" else "NA"
        write_de(base_file, f"factorial_baseline_{pert}_vs_control", {target_sym: (-5.5, 1e-20, padj_val)})


def test_identifiability_math_rank_deficiency_and_multilayer_gain():
    initial = CoupledInitialState()
    params = CoupledParameters()
    inputs = CoupledInputs(environmental_stress=0.80, precursor_load=0.45, protein_synthesis_load=0.40)

    with pytest.raises(ValueError, match="unknown CoupledParameters"):
        compare_observation_identifiability(
            initial=initial, parameters=params, inputs=inputs, parameter_names=["nonexistent_rate"]
        )
    with pytest.raises(ValueError, match="sample fraction"):
        compare_observation_identifiability(
            initial=initial, parameters=params, inputs=inputs, sample_fractions=[0.0, 1.0]
        )

    jac, obs_labels, pnames = compute_sensitivity_jacobian(
        initial=initial,
        parameters=params,
        inputs=inputs,
        scenarios=(("baseline_stress", AttenuationModifiers()),),
        observables=OBSERVATION_LAYERS["transcript_proxies_only"],
        sample_fractions=(1.0,),
        parameter_names=("stress_to_isr_coupling", "isr_activation_rate", "energy_damage_sensitivity"),
        duration=2.0,
        dt=0.02,
        max_output_points=51,
    )
    assert jac.shape == (3, 3)
    assert len(obs_labels) == 3
    assert len(pnames) == 3

    underdetermined = analyze_identifiability_design(
        design_id="endpoint_3_obs_vs_5_params",
        initial=initial,
        parameters=params,
        inputs=inputs,
        scenarios=(("baseline_stress", AttenuationModifiers()),),
        observables=OBSERVATION_LAYERS["transcript_proxies_only"],
        sample_fractions=(1.0,),
        parameter_names=(
            "stress_to_isr_coupling",
            "isr_activation_rate",
            "isr_deactivation_rate",
            "damage_rate",
            "energy_damage_sensitivity",
        ),
        duration=4.0,
        dt=0.02,
        max_output_points=101,
    )
    assert underdetermined["observation_count"] == 3
    assert underdetermined["numerical_rank"] <= 3
    assert underdetermined["rank_deficient"] is True
    for detail in underdetermined["parameter_summary"].values():
        assert detail["identifiable_subspace_fraction"] + detail["nullspace_fraction"] == pytest.approx(1.0, abs=1e-4)

    comparison = compare_observation_identifiability(
        initial=initial,
        parameters=params,
        inputs=inputs,
        duration=4.0,
        dt=0.02,
        max_output_points=101,
    )
    ranks = comparison["comparative_summary"]["rank_by_design"]
    assert ranks["single_condition_endpoint_transcript_proxies"] <= 3
    assert comparison["comparative_summary"]["rank_gain_from_perturbations_and_timecourse"] > 0
    assert ranks["multi_perturbation_timecourse_multilayer_readouts"] >= ranks["multi_perturbation_timecourse_transcript_proxies"]
    assert comparison["calibration_gate"]["eligible_for_parameter_calibration"] is False
    assert comparison["calibration_gate"]["status"] == "blocked"

    mods = AttenuationModifiers(
        stress_to_isr_scale=0.15,
        isr_activation_scale=0.25,
        mtupr_activation_scale=0.65,
        damage_to_import_scale=0.30,
    )
    env_a = evaluate_sensitivity_envelope(
        initial=initial, parameters=params, inputs=inputs, modifiers=mods,
        relative_spread=0.15, sample_count=8, seed=2026, duration=4.0, dt=0.02, max_output_points=101,
    )
    env_b = evaluate_sensitivity_envelope(
        initial=initial, parameters=params, inputs=inputs, modifiers=mods,
        relative_spread=0.15, sample_count=8, seed=2026, duration=4.0, dt=0.02, max_output_points=101,
    )
    assert env_a == env_b
    assert env_a["sample_count_converged"] == 8
    assert env_a["proxy_envelopes"]["isr_activity"]["sign_invariant_under_envelope"] is True
    assert env_a["proxy_envelopes"]["isr_activity"]["direction_classification"] == "consistently_negative"
    assert env_a["proxy_envelopes"]["mtupr_program"]["direction_classification"] == "consistently_negative"


def test_identifiability_and_sensitivity_envelope_api_persistence_and_guards(client: TestClient):
    catalog = client.get("/biology/integrated-models")
    assert catalog.status_code == 200
    c_body = catalog.json()
    assert c_body["integration_release"] == "4.93.0-RI2"
    assert c_body["latest_extension"] == "4.104.0-RI15"
    assert c_body["supports_identifiability_audit"] is True
    assert c_body["supports_sensitivity_envelope"] is True
    assert c_body["supports_practical_identifiability"] is True
    assert c_body["supports_assay_design_ranking"] is True
    assert "transcript_proxies_only" in c_body["observation_layers"]

    bad_scope = client.post(
        "/biology/models/coupled-mqc-mtupr/identifiability-audit",
        json={"data_scope": "public_authorized", "context": _context()},
    )
    assert bad_scope.status_code == 422

    bad_frac = client.post(
        "/biology/models/coupled-mqc-mtupr/identifiability-audit",
        json={"context": _context(), "sample_fractions": [0.0, 1.0]},
    )
    assert bad_frac.status_code == 422

    ident_resp = client.post(
        "/biology/models/coupled-mqc-mtupr/identifiability-audit",
        json={
            "run_id": "BIO-RI7-IDENT-TEST",
            "context": _context(),
            "inputs": {"environmental_stress": 0.8, "precursor_load": 0.45, "protein_synthesis_load": 0.4},
            "compare_layers": True,
            "duration": 3.0,
            "dt": 0.02,
            "max_output_points": 76,
        },
    )
    assert ident_resp.status_code == 201, ident_resp.text
    ident_body = ident_resp.json()
    assert ident_body["integration_release"] == "4.96.0-RI7"
    assert ident_body["digest_valid"] is True
    assert ident_body["parameter_calibration_performed"] is False
    assert ident_body["biological_validation_claimed"] is False
    assert ident_body["clinical_use_authorized"] is False

    dup_ident = client.post(
        "/biology/models/coupled-mqc-mtupr/identifiability-audit",
        json={"run_id": "BIO-RI7-IDENT-TEST", "context": _context(), "duration": 2.0, "dt": 0.02},
    )
    assert dup_ident.status_code == 409

    lineage = client.get("/biology/runs/BIO-RI7-IDENT-TEST/lineage")
    assert lineage.status_code == 200
    assert lineage.json()["digest_valid"] is True
    assert lineage.json()["linkage_manifest_valid"] is True

    single_resp = client.post(
        "/biology/models/coupled-mqc-mtupr/identifiability-audit",
        json={
            "run_id": "BIO-RI7-IDENT-SINGLE",
            "context": _context(),
            "compare_layers": False,
            "observation_layer": "transcript_and_translation",
            "parameter_names": ["stress_to_isr_coupling", "isr_activation_rate", "translation_activation_rate"],
            "duration": 3.0,
            "dt": 0.02,
            "max_output_points": 76,
        },
    )
    assert single_resp.status_code == 201, single_resp.text
    assert "transcript_and_translation" in single_resp.json()["identifiability"]["designs"]

    env_resp = client.post(
        "/biology/models/coupled-mqc-mtupr/sensitivity-envelope",
        json={
            "run_id": "BIO-RI7-ENV-TEST",
            "perturbation_label": "OMA1_KD_test_envelope",
            "context": _context(),
            "inputs": {"environmental_stress": 0.8, "precursor_load": 0.45, "protein_synthesis_load": 0.4},
            "modifiers": {"stress_to_isr_scale": 0.15, "isr_activation_scale": 0.25, "mtupr_activation_scale": 0.65, "damage_to_import_scale": 0.3},
            "relative_spread": 0.15,
            "sample_count": 6,
            "seed": 2026,
            "duration": 3.0,
            "dt": 0.02,
            "max_output_points": 76,
        },
    )
    assert env_resp.status_code == 201, env_resp.text
    env_body = env_resp.json()
    assert env_body["integration_release"] == "4.96.0-RI7"
    assert env_body["digest_valid"] is True
    assert env_body["envelope"]["sample_count_converged"] == 6
    assert env_body["parameter_calibration_performed"] is False
    assert env_body["clinical_use_authorized"] is False

    env_lineage = client.get("/biology/runs/BIO-RI7-ENV-TEST/lineage")
    assert env_lineage.status_code == 200
    assert env_lineage.json()["digest_valid"] is True
    assert env_lineage.json()["linkage_manifest_valid"] is True


def test_gse134986_audit_concordance_end_to_end_on_synthetic_28_sample_tree(tmp_path: Path):
    workdir = tmp_path / "gse134986_ri7"
    _build_concordance_workdir(workdir)

    subprocess.run([
        sys.executable,
        str(ROOT / "scripts/gse134986/workflow.py"),
        "--workdir", str(workdir),
        "audit-concordance",
        "--envelope-samples", "6",
        "--relative-spread", "0.15",
    ], check=True, capture_output=True, text=True)

    report = json.loads(
        (workdir / "reports" / "empirical_ri7_concordance_and_identifiability.json").read_text(encoding="utf-8")
    )
    assert report["integration_release"] == "4.96.0-RI7"
    geo = report["geo_vs_deseq2_concordance"]
    assert geo["samples_compared_count"] == 28
    assert geo["deseq2_only_outside_geo_matrix_union_count"] == 1
    assert geo["spearman_rho_summary"]["min"] > 0.99

    kd = report["knockdowns_and_factorial_consistency"]
    assert kd["dox_control_stratum"]["sample_count"] == 4
    assert kd["dox_control_stratum"]["disjoint_from_oligomycin_factorial"] is True
    for pert in ("OMA1_KD", "DELE1_KD", "HRI_KD"):
        assert kd["knockdowns"][pert]["target_mrna_depletion_verified"] is True
        assert kd["knockdowns"][pert]["pairwise_delta_vs_factorial_interaction"]["common_gene_count"] == 8

    ident = report["coupled_model_identifiability_and_envelopes"]
    assert ident["identifiability_digest_valid"] is True
    assert ident["identifiability_linkage_valid"] is True
    assert set(ident["sensitivity_envelopes"]) == {"OMA1_KD", "DELE1_KD", "HRI_KD"}
    for pert_env in ident["sensitivity_envelopes"].values():
        assert pert_env["digest_valid"] is True
        assert pert_env["linkage_manifest_valid"] is True
        assert pert_env["proxy_envelopes"]["isr_activity"]["direction_classification"] == "consistently_negative"
    assert report["scientific_scope"]["parameter_calibration_performed"] is False
    assert report["scientific_scope"]["clinical_use_authorized"] is False
