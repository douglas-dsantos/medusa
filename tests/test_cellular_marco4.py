"""Tests for Marco 4 / Etapa 9 complete four-layer cellular hallmark modules."""

from __future__ import annotations

import pytest

from medusa.api.main import app
from medusa.mechanistic.cellml import import_cellml
from medusa.mechanistic.sbml import import_sbml
from medusa.security import Actor, get_current_actor


def _ctx(condition: str = "synthetic_cellular_test") -> dict:
    return {
        "species": "Homo sapiens",
        "tissue": "skeletal muscle",
        "cell_type": "myoblast synthetic proxy",
        "model_system": "synthetic_in_silico",
        "condition": condition,
    }


def _evidence(ctx: dict, kind: str = "perturbation", source_id: str = "SYN-CELL-EV-01") -> dict:
    return {
        "source_id": source_id,
        "evidence_kind": kind,
        "context": ctx,
        "assay_or_design": "synthetic perturbation assay",
        "result_summary": "Directional assay outcome under controlled perturbation.",
        "limitations": "Synthetic fixture only; uncalibrated.",
        "independent": False,
    }


def test_cellular_module_catalog_and_sbml_cellml_exports(client):
    res = client.get("/biology/cellular/modules")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["total"] == 4
    assert body["clinical_use_authorized"] is False

    codes = {item["module_code"] for item in body["modules"]}
    assert codes == {"autophagy_flux", "dna_repair_ddr", "epigenetic_remodeling", "stem_cell_dynamics"}
    assert all(len(item["layers"]) == 4 for item in body["modules"])
    assert all(item["calibration_gate_status"] == "blocked" for item in body["modules"])

    for code in sorted(codes):
        detail = client.get(f"/biology/cellular/modules/{code}")
        assert detail.status_code == 200, detail.text
        assert len(detail.json()["code_digest"]) == 64

        sbml_res = client.get(f"/biology/cellular/modules/{code}/sbml")
        assert sbml_res.status_code == 200
        assert "application/sbml+xml" in sbml_res.headers["content-type"]
        sbml_parsed = import_sbml(sbml_res.text)
        assert len(sbml_parsed["reactions"]) >= 2

        cellml_res = client.get(f"/biology/cellular/modules/{code}/cellml")
        assert cellml_res.status_code == 200
        assert "application/cellml+xml" in cellml_res.headers["content-type"]
        cellml_parsed = import_cellml(cellml_res.text)
        assert len(cellml_parsed["reactions"]) == len(sbml_parsed["reactions"])

    assert client.get("/biology/cellular/modules/nonexistent").status_code == 404


def test_autophagy_flux_distinguishes_blockade_and_blocks_static_lc3_claims(client):
    ctx = _ctx("autophagy_clamp_test")
    productive = client.post(
        "/biology/cellular/autophagy/run",
        json={
            "run_id": "CELL-AUTO-PROD-001",
            "context": ctx,
            "duration": 4.0,
            "dt": 0.02,
            "inputs": {"ampk_activation": 0.85, "mtorc1_activity": 0.1, "lysosomal_stress": 0.05, "fusion_blockade": 0.0},
            "evidence_records": [_evidence(ctx, kind="perturbation")],
            "assay_qc": {
                "flux_assay_mode": "lysosomal_inhibitor_clamp",
                "bafilomycin_or_cq_delta": "observed_increase",
                "lysosomal_ph_or_cathepsin_qc": "passed",
                "lc3_ii_trend": "increased",
                "p62_trend": "decreased",
                "claims_autophagic_flux_change": True,
            },
        },
    )
    assert productive.status_code == 201, productive.text
    p_body = productive.json()
    assert p_body["digest_valid"] is True
    assert p_body["clinical_use_authorized"] is False
    layers = p_body["result"]["layers"]
    assert set(layers) == {
        "layer_1_structural_context",
        "layer_2_mechanistic_dynamics",
        "layer_3_evidence_and_assay_qc",
        "layer_4_governance_and_fair",
    }
    assert layers["layer_1_structural_context"]["mechanism_codes"] == ["AGE-05"]
    assert layers["layer_2_mechanistic_dynamics"]["epistemological_status"] == "simulated"
    assert layers["layer_2_mechanistic_dynamics"]["local_sensitivity_screen"]["practical_identifiability_assessed"] is False
    assert layers["layer_3_evidence_and_assay_qc"]["status"] == "exploratory_review_ready"
    assert layers["layer_4_governance_and_fair"]["calibration_gate"]["status"] == "blocked"

    # Fusion blockade raises autophagosome pool while suppressing autolysosome clearance
    blocked_flux = client.post(
        "/biology/cellular/autophagy/run",
        json={
            "run_id": "CELL-AUTO-BLK-001",
            "context": ctx,
            "duration": 4.0,
            "dt": 0.02,
            "inputs": {"ampk_activation": 0.85, "mtorc1_activity": 0.1, "lysosomal_stress": 0.2, "fusion_blockade": 0.9},
            "assay_qc": {
                "flux_assay_mode": "static_marker_only",
                "bafilomycin_or_cq_delta": "not_measured",
                "lysosomal_ph_or_cathepsin_qc": "passed",
                "lc3_ii_trend": "increased",
                "p62_trend": "accumulated",
                "claims_autophagic_flux_change": True,
            },
        },
    )
    assert blocked_flux.status_code == 201, blocked_flux.text
    b_layers = blocked_flux.json()["result"]["layers"]
    assert (
        b_layers["layer_2_mechanistic_dynamics"]["final_state"]["autophagosome_pool"]
        > layers["layer_2_mechanistic_dynamics"]["final_state"]["autophagosome_pool"]
    )
    assert (
        b_layers["layer_2_mechanistic_dynamics"]["final_state"]["autolysosome_pool"]
        < layers["layer_2_mechanistic_dynamics"]["final_state"]["autolysosome_pool"]
    )
    assert b_layers["layer_3_evidence_and_assay_qc"]["status"] == "blocked"
    assert "static_lc3_p62_cannot_infer_autophagic_flux" in b_layers["layer_3_evidence_and_assay_qc"]["blockers"]


def test_dna_repair_saturation_and_mutation_clock_gates(client):
    ctx = _ctx("ddr_saturation_test")
    ok_res = client.post(
        "/biology/cellular/dna-repair/run",
        json={
            "run_id": "CELL-DDR-OK-001",
            "context": ctx,
            "duration": 5.0,
            "dt": 0.02,
            "inputs": {"genotoxic_ros_load": 0.75, "replication_stress": 0.6, "telomere_uncapping_load": 0.35},
            "assay_qc": {
                "damage_assay_type": "panel_multi_assay",
                "pathway_specificity_measured": "both_nhej_and_hr",
                "cell_cycle_phase_controlled": True,
                "telomere_dysfunction_confounder_checked": True,
                "claims_biological_age_from_mutation_rate": False,
            },
        },
    )
    assert ok_res.status_code == 201, ok_res.text
    layers = ok_res.json()["result"]["layers"]
    assert layers["layer_1_structural_context"]["mechanism_codes"] == ["AGE-01", "AGE-02"]
    assert layers["layer_3_evidence_and_assay_qc"]["status"] == "exploratory_review_ready"
    assert layers["layer_3_evidence_and_assay_qc"]["mechanism_specific_assessment"]["mutation_clock_age_claims_blocked"] is True

    bad_res = client.post(
        "/biology/cellular/dna-repair/run",
        json={
            "run_id": "CELL-DDR-BLK-001",
            "context": ctx,
            "duration": 2.0,
            "dt": 0.02,
            "assay_qc": {
                "damage_assay_type": "gamma_h2ax_foci",
                "pathway_specificity_measured": "both_nhej_and_hr",
                "cell_cycle_phase_controlled": False,
                "telomere_dysfunction_confounder_checked": False,
                "claims_biological_age_from_mutation_rate": True,
            },
        },
    )
    assert bad_res.status_code == 201, bad_res.text
    l3 = bad_res.json()["result"]["layers"]["layer_3_evidence_and_assay_qc"]
    assert l3["status"] == "blocked"
    assert "mutation_rate_or_ddr_foci_cannot_establish_biological_age" in l3["blockers"]
    assert "hr_pathway_interpretation_requires_cell_cycle_phase_control" in l3["blockers"]


def test_epigenetic_drift_and_clock_and_deconvolution_guards(client):
    ctx = _ctx("epigenetic_test")
    res_high_stress = client.post(
        "/biology/cellular/epigenetic/run",
        json={
            "run_id": "CELL-EPI-STRESS-001",
            "context": ctx,
            "duration": 4.0,
            "dt": 0.02,
            "inputs": {"replication_turnover": 0.85, "inflammatory_chromatin_stress": 0.75, "cofactor_supply": 0.2},
            "assay_qc": {
                "assay_platform": "cut_and_run_chip",
                "cell_type_composition_deconvolved": True,
                "batch_control_verified": True,
                "bisulfite_conversion_qc_passed": True,
                "cofactor_state_measured": True,
                "claims_epigenetic_clock_biological_age": False,
            },
        },
    )
    assert res_high_stress.status_code == 201, res_high_stress.text
    s_layers = res_high_stress.json()["result"]["layers"]
    assert s_layers["layer_3_evidence_and_assay_qc"]["status"] == "exploratory_review_ready"
    assert s_layers["layer_2_mechanistic_dynamics"]["final_state"]["epigenetic_drift_proxy"] > 0.10

    blocked = client.post(
        "/biology/cellular/epigenetic/run",
        json={
            "run_id": "CELL-EPI-BLK-001",
            "context": ctx,
            "duration": 2.0,
            "dt": 0.02,
            "assay_qc": {
                "assay_platform": "clock_composite_only",
                "cell_type_composition_deconvolved": False,
                "batch_control_verified": False,
                "bisulfite_conversion_qc_passed": True,
                "cofactor_state_measured": False,
                "claims_epigenetic_clock_biological_age": True,
            },
        },
    )
    assert blocked.status_code == 201, blocked.text
    b_l3 = blocked.json()["result"]["layers"]["layer_3_evidence_and_assay_qc"]
    assert b_l3["status"] == "blocked"
    assert "epigenetic_clock_biological_age_claims_blocked" in b_l3["blockers"]
    assert "uncorrected_cell_type_composition_confounding" in b_l3["blockers"]
    assert "epigenomic_batch_effect_control_not_verified" in b_l3["blockers"]


def test_stem_cell_exhaustion_safety_datacore_lineage_and_fair(validation_setup):
    client = validation_setup
    app.dependency_overrides[get_current_actor] = lambda: Actor("cell-curator", "curator")
    src = client.post(
        "/evidence-sources",
        json={
            "source_id": "SRC-CELL-001",
            "source_type": "article",
            "title": "Synthetic Stem Niche Dynamics Reference",
            "publication_year": 2026,
            "doi": "10.0000/medusa-synthetic-stem-001",
        },
    )
    assert src.status_code == 201, src.text
    claim = client.post(
        "/evidence-claims",
        json={
            "claim_id": "CLAIM-CELL-001",
            "source_id": "SRC-CELL-001",
            "mechanism_code": "AGE-09",
            "domain_id": "DOM-009",
            "statement": "Inflammatory niche stress shifts cycling stem cells toward exhaustion in synthetic models.",
            "claim_type": "methodological",
            "evidence_level": "E3",
            "claim_status": "curated",
            "reviewer_notes": "Synthetic fixture reviewed for Marco 4 lineage testing.",
        },
    )
    assert claim.status_code == 201, claim.text

    meas = client.post(
        "/measurements",
        json={
            "measurement_id": "MEAS-CELL-IN-001",
            "subject_id": "SUBJ-SYN-001",
            "dataset_id": "DATASET-SYN-001",
            "domain_id": "DOM-002",
            "variable_code": "SYNTHETIC_FEATURE_01",
            "value": 0.42,
            "unit": "arbitrary_unit",
            "observed_at": "2026-11-14T12:00:00Z",
            "method_id": "METHOD-SYN-001",
            "provenance": "observed",
            "quality_status": "valid",
        },
    )
    assert meas.status_code == 201, meas.text

    app.dependency_overrides[get_current_actor] = lambda: Actor("cell-researcher", "researcher")
    ctx = _ctx("stem_exhaustion_test")
    ok_res = client.post(
        "/biology/cellular/stem-cell/run",
        json={
            "run_id": "CELL-STEM-001",
            "dataset_id": "DATASET-SYN-001",
            "domain_ids": ["DOM-009", "DOM-016"],
            "context": ctx,
            "duration": 6.0,
            "dt": 0.02,
            "inputs": {"regenerative_demand": 0.75, "niche_inflammation": 0.65, "asymmetric_division_fraction": 0.35},
            "output_variable_codes": {"quiescent_pool": "SYNTHETIC_FEATURE_01"},
            "input_measurement_ids": ["MEAS-CELL-IN-001"],
            "evidence_links": [{"claim_id": "CLAIM-CELL-001", "relation": "quiescence_exhaustion_context"}],
            "assay_qc": {
                "functional_potency_assay": "serial_transplantation",
                "genomic_stability_checked": True,
                "niche_inflammation_controlled": True,
                "asymmetric_division_verified": True,
                "claims_clinical_regeneration_or_rejuvenation": False,
            },
        },
    )
    assert ok_res.status_code == 201, ok_res.text
    body = ok_res.json()
    assert body["digest_valid"] is True
    l2 = body["result"]["layers"]["layer_2_mechanistic_dynamics"]
    assert l2["final_state"]["quiescent_pool"] < l2["initial_state"]["quiescent_pool"]
    assert l2["final_state"]["exhausted_pool"] > l2["initial_state"]["exhausted_pool"]
    assert l2["conservation_and_balance"]["exhaustion_warning"].startswith("Quiescent stem depletion")

    # Verify Data Core lineage & cross-compatibility with /biology/runs/{run_id}
    lineage = client.get("/biology/cellular/runs/CELL-STEM-001/lineage")
    assert lineage.status_code == 200, lineage.text
    l_body = lineage.json()
    assert l_body["linkage_manifest_valid"] is True
    assert {item["link_kind"] for item in l_body["links"]} == {
        "model_component",
        "output_variable",
        "input_measurement",
        "evidence_context",
    }
    assert client.get("/biology/runs/CELL-STEM-001").status_code == 200
    assert client.get("/biology/cellular/runs?module_code=stem_cell_dynamics").json()["total_returned"] == 1

    # Verify FAIR PROV-O & RO-Crate 1.1 for the cellular run
    prov_res = client.get("/fair/cellular/runs/CELL-STEM-001/prov?format=jsonld")
    assert prov_res.status_code == 200, prov_res.text
    assert prov_res.json()["prov_digest"] == client.get("/fair/cellular/runs/CELL-STEM-001/prov").json()["prov_digest"]

    ttl_res = client.get("/fair/cellular/runs/CELL-STEM-001/prov?format=turtle")
    assert ttl_res.status_code == 200
    assert "urn:medusa:cellular-run:CELL-STEM-001" in ttl_res.text

    crate = client.get("/fair/cellular/runs/CELL-STEM-001/ro-crate")
    assert crate.status_code == 200, crate.text
    crate_meta = crate.json()["ro_crate_metadata"]
    by_id = {item["@id"]: item for item in crate_meta["@graph"]}
    assert by_id["./"]["medusaCalibrationGateStatus"] == "blocked"
    assert by_id["./"]["medusaClinicalUseAuthorized"] is False
    assert by_id["./"]["medusaLayerCount"] == 4

    # Surface marker alone + missing genomic stability must block Layer 3
    blocked = client.post(
        "/biology/cellular/stem-cell/run",
        json={
            "run_id": "CELL-STEM-BLK-001",
            "context": ctx,
            "duration": 2.0,
            "dt": 0.02,
            "assay_qc": {
                "functional_potency_assay": "surface_marker_flow_only",
                "genomic_stability_checked": False,
                "niche_inflammation_controlled": False,
                "asymmetric_division_verified": False,
                "claims_clinical_regeneration_or_rejuvenation": True,
            },
        },
    )
    assert blocked.status_code == 201, blocked.text
    b_l3 = blocked.json()["result"]["layers"]["layer_3_evidence_and_assay_qc"]
    assert b_l3["status"] == "blocked"
    assert "surface_marker_or_transcriptome_cannot_establish_functional_potency" in b_l3["blockers"]
    assert "genomic_stability_and_safety_monitoring_required_per_atala_standard" in b_l3["blockers"]
    assert "clinical_regeneration_or_rejuvenation_claims_blocked" in b_l3["blockers"]

    # RBAC check & duplicate ID check
    assert client.post("/biology/cellular/stem-cell/run", json={
        "run_id": "CELL-STEM-001",
        "context": ctx,
    }).status_code == 409

    app.dependency_overrides[get_current_actor] = lambda: Actor("cell-viewer", "viewer")
    assert client.get("/biology/cellular/runs/CELL-STEM-001").status_code == 200
    assert client.post("/biology/cellular/autophagy/run", json={"context": ctx}).status_code == 403

    # Verify cellular module SBML/CellML exports import into /mechanistic-models cleanly and simulate
    app.dependency_overrides[get_current_actor] = lambda: Actor("cell-researcher", "researcher")
    auto_cellml = client.get("/biology/cellular/modules/autophagy_flux/cellml").text
    imported = client.post(
        "/mechanistic-models/import-cellml",
        content=auto_cellml,
        headers={"Content-Type": "application/xml"},
    )
    assert imported.status_code == 201, imported.text
    mech_id = imported.json()["model_id"]
    mech_run = client.post(
        "/mechanistic-runs",
        json={
            "run_id": "MECH-RUN-AUTO-BRIDGE-001",
            "model_id": mech_id,
            "dataset_id": "DATASET-SYN-001",
            "initial_conditions": {"A_phagophore": 1.0, "A_lysosome": 0.1, "C_recycled": 0.0},
            "parameter_values": {},
            "timepoints": [0, 1, 2, 4, 6],
        },
    )
    assert mech_run.status_code == 201, mech_run.text
    assert mech_run.json()["result"]["trajectory"][-1]["C_recycled"] > 0.0

    # Verify context mismatch & causal-without-perturbation enforcement + validation error boundaries
    mismatched_ctx = _ctx("other_condition")
    mismatch_res = client.post(
        "/biology/cellular/autophagy/run",
        json={
            "run_id": "CELL-AUTO-MISMATCH-001",
            "context": ctx,
            "evidence_records": [_evidence(mismatched_ctx, kind="observational", source_id="SRC-MM-1")],
            "claims": ["Causal flux reversal demonstrated"],
        },
    )
    assert mismatch_res.status_code == 201, mismatch_res.text
    mm_l3 = mismatch_res.json()["result"]["layers"]["layer_3_evidence_and_assay_qc"]
    assert mm_l3["status"] == "blocked"
    assert "evidence_context_mismatch:SRC-MM-1" in mm_l3["blockers"]
    assert "causal_claim_without_perturbation_or_rescue_evidence" in mm_l3["blockers"]

    assert client.post(
        "/biology/cellular/dna-repair/run",
        json={"context": ctx, "parameters": {"unknown_param": 0.5}},
    ).status_code == 422
    assert client.post(
        "/biology/cellular/epigenetic/run",
        json={"context": ctx, "dataset_id": "DATASET-DOES-NOT-EXIST"},
    ).status_code == 422
