"""Tests for Marco 5 (Etapas 10-12): 8-Organ Atlas, Tissue, Organ, Inter-Organ Axes & FAIR."""

from __future__ import annotations

from hashlib import sha256

from medusa.api.main import app
from medusa.mechanistic.cellml import import_cellml
from medusa.mechanistic.sbml import import_sbml
from medusa.security import Actor, get_current_actor


def _ctx(tissue: str = "cardiac myocardium", condition: str = "synthetic_physiology_test") -> dict:
    return {
        "species": "Homo sapiens",
        "tissue": tissue,
        "cell_type": "mixed_parenchymal_stromal_proxy",
        "model_system": "synthetic_in_silico",
        "condition": condition,
    }


def _evidence(ctx: dict, kind: str = "perturbation", source_id: str = "SYN-PHYS-EV-01") -> dict:
    return {
        "source_id": source_id,
        "evidence_kind": kind,
        "context": ctx,
        "assay_or_design": "synthetic physiological perturbation assay",
        "result_summary": "Directional physiological proxy response under controlled perturbation.",
        "limitations": "Synthetic research fixture only; uncalibrated.",
        "independent": False,
    }


def test_eight_organ_atlas_visuals_domains_ro_crate_and_domain_state(client):
    atlas_res = client.get("/biology/organs/atlas")
    assert atlas_res.status_code == 200, atlas_res.text
    atlas = atlas_res.json()
    assert atlas["total_organs"] == 8
    assert atlas["catalog_domain_coverage"]["total_registered_domains"] == 16
    assert atlas["catalog_domain_coverage"]["all_16_domains_mapped"] is True
    assert atlas["catalog_domain_coverage"]["uncovered_domain_ids"] == []
    assert atlas["visual_integrity"]["total_visuals"] == 8
    assert atlas["visual_integrity"]["all_verified"] is True
    assert atlas["epistemic_limits"]["prohibits_organ_age_estimate"] is True
    assert atlas["epistemic_limits"]["prohibits_composite_organ_health_score"] is True
    assert atlas["epistemic_limits"]["clinical_use_authorized"] is False

    for organ in atlas["organs"]:
        oid = organ["organ_id"]
        detail = client.get(f"/biology/organs/atlas/{oid}")
        assert detail.status_code == 200, detail.text
        assert detail.json()["organ_code"] == organ["organ_code"]
        assert len(detail.json()["annotated_structures"]) >= 7

        vis = client.get(f"/biology/organs/atlas/{oid}/visual")
        assert vis.status_code == 200
        assert vis.headers["content-type"] == "image/jpeg"
        assert vis.content[:2] == b"\xff\xd8"
        assert sha256(vis.content).hexdigest() == organ["visual_asset"]["expected_sha256"]
        assert vis.headers["X-MEDUSA-Asset-SHA256"] == organ["visual_asset"]["expected_sha256"]

    assert client.get("/biology/organs/atlas/ORG-UNKNOWN").status_code == 404
    assert client.get("/biology/organs/atlas/ORG-UNKNOWN/visual").status_code == 404

    crate_1 = client.get("/fair/organs/atlas/ro-crate")
    crate_2 = client.get("/fair/organs/atlas/ro-crate")
    assert crate_1.status_code == 200
    assert crate_1.json()["crate_digest"] == crate_2.json()["crate_digest"]
    by_id = {n["@id"]: n for n in crate_1.json()["ro_crate_metadata"]["@graph"]}
    assert by_id["./"]["medusaVisualIntegrityVerified"] is True
    assert by_id["./"]["medusaClinicalUseAuthorized"] is False
    assert "assets/organs/brain.jpeg" in by_id

    # DomainState(t) epistemic contract checks
    ok_ds = client.post(
        "/biology/organs/domain-state/evaluate",
        json={
            "organ_id": "ORG-HEART",
            "observed_slots": {"F": 0.72, "S": 0.68},
            "simulated_slots": {"M": 0.79, "H": 0.45},
            "longitudinal_perturbation_present": False,
        },
    )
    assert ok_ds.status_code == 200, ok_ds.text
    ds_body = ok_ds.json()
    assert ds_body["status"] == "domain_state_recorded_research_only"
    assert ds_body["slots"]["M"]["observed_value"] == "not_measured"
    assert ds_body["slots"]["M"]["simulated_proxy"] == 0.79
    assert ds_body["prohibited_outputs"]["organ_age_estimate"] is None

    blocked_ds = client.post(
        "/biology/organs/domain-state/evaluate",
        json={
            "organ_id": "ORG-HEART",
            "observed_slots": {"R": 0.65},
            "longitudinal_perturbation_present": False,
            "claims_organ_age_or_composite_score": True,
        },
    )
    assert blocked_ds.status_code == 200, blocked_ds.text
    assert blocked_ds.json()["status"] == "blocked"
    assert "resilience_R_requires_longitudinal_or_perturbation_protocol" in blocked_ds.json()["blockers"]
    assert "organ_age_or_composite_health_score_prohibited_without_external_validation" in blocked_ds.json()["blockers"]

    assert client.post(
        "/biology/organs/domain-state/evaluate",
        json={"organ_id": "ORG-HEART", "observed_slots": {"INVALID_AXIS": 0.1}},
    ).status_code == 422


def test_physiology_module_catalog_and_sbml_cellml_roundtrip(synthetic_setup):
    cat = synthetic_setup.get("/biology/physiology/modules")
    assert cat.status_code == 200, cat.text
    body = cat.json()
    assert body["total"] == 13
    assert body["clinical_use_authorized"] is False

    assert synthetic_setup.get("/biology/physiology/modules?scale_level=tissue").json()["total"] == 1
    assert synthetic_setup.get("/biology/physiology/modules?scale_level=organ").json()["total"] == 8
    assert synthetic_setup.get("/biology/physiology/modules?scale_level=interorgan").json()["total"] == 4

    for mod in body["modules"]:
        code = mod["module_code"]
        assert len(mod["code_digest"]) == 64
        assert mod["calibration_gate_status"] == "blocked"
        detail = synthetic_setup.get(f"/biology/physiology/modules/{code}")
        assert detail.status_code == 200

        sbml = synthetic_setup.get(f"/biology/physiology/modules/{code}/sbml")
        cellml = synthetic_setup.get(f"/biology/physiology/modules/{code}/cellml")
        assert sbml.status_code == 200 and "application/sbml+xml" in sbml.headers["content-type"]
        assert cellml.status_code == 200 and "application/cellml+xml" in cellml.headers["content-type"]
        assert len(import_sbml(sbml.text)["reactions"]) == 3
        assert len(import_cellml(cellml.text)["reactions"]) == 3

    assert synthetic_setup.get("/biology/physiology/modules/does_not_exist").status_code == 404

    # Bridge organ_heart SBML export into /mechanistic-models & /mechanistic-runs
    heart_sbml = synthetic_setup.get("/biology/physiology/modules/organ_heart/sbml").text
    imported = synthetic_setup.post(
        "/mechanistic-models/import-sbml",
        content=heart_sbml,
        headers={"Content-Type": "application/xml"},
    )
    assert imported.status_code == 201, imported.text
    mech_run = synthetic_setup.post(
        "/mechanistic-runs",
        json={
            "run_id": "MECH-HEART-BRIDGE-001",
            "model_id": imported.json()["model_id"],
            "dataset_id": "DATASET-SYN-001",
            "initial_conditions": {"C_myocardium": 0.9, "C_strained": 0.1, "F_fibrotic": 0.0},
            "parameter_values": {},
            "timepoints": [0, 1, 2, 4],
        },
    )
    assert mech_run.status_code == 201, mech_run.text
    assert mech_run.json()["result"]["trajectory"][-1]["F_fibrotic"] > 0.0


def test_etapa10_tissue_microenvironment_ecm_and_epistemic_guards(client):
    ctx = _ctx("skeletal muscle interstitium", "ecm_stiffening_test")
    permissive = client.post(
        "/biology/physiology/tissue/run",
        json={
            "run_id": "TISS-PERM-001",
            "context": ctx,
            "duration": 5.0,
            "dt": 0.02,
            "inputs": {
                "mechanical_strain_load": 0.15,
                "inflammatory_sasp_drive": 0.10,
                "angiogenic_support": 0.85,
                "matrix_turnover_clearance": 0.85,
            },
            "evidence_records": [_evidence(ctx, kind="perturbation")],
        },
    )
    assert permissive.status_code == 201, permissive.text
    p_layers = permissive.json()["result"]["layers"]
    assert p_layers["layer_3_evidence_and_assay_qc"]["status"] == "exploratory_review_ready"
    p_final = p_layers["layer_2_mechanistic_dynamics"]["final_state"]

    fibrotic = client.post(
        "/biology/physiology/tissue/run",
        json={
            "run_id": "TISS-FIBR-001",
            "context": ctx,
            "duration": 5.0,
            "dt": 0.02,
            "inputs": {
                "mechanical_strain_load": 0.85,
                "inflammatory_sasp_drive": 0.85,
                "angiogenic_support": 0.15,
                "matrix_turnover_clearance": 0.15,
            },
            "assay_qc": {
                "ecm_quantification_mode": "mrna_ecm_signature_only",
                "stiffness_or_crosslinking_measured": False,
                "vascular_perfusion_measured": False,
                "cell_composition_deconvolved": False,
                "functional_tissue_assay_performed": False,
                "host_safety_biocompatibility_checked": False,
                "claims_tissue_regeneration_from_molecular_or_cell_survival_only": True,
            },
        },
    )
    assert fibrotic.status_code == 201, fibrotic.text
    f_layers = fibrotic.json()["result"]["layers"]
    f_final = f_layers["layer_2_mechanistic_dynamics"]["final_state"]
    assert f_final["ecm_stiffness_crosslink"] > p_final["ecm_stiffness_crosslink"]
    assert f_final["fibrotic_scar"] > p_final["fibrotic_scar"]
    assert f_final["functional_parenchyma"] < p_final["functional_parenchyma"]
    assert f_layers["layer_2_mechanistic_dynamics"]["conservation_and_balance"]["microenvironment_hostility_flag"] is True

    f_l3 = f_layers["layer_3_evidence_and_assay_qc"]
    assert f_l3["status"] == "blocked"
    assert "ecm_mechanical_crosslinking_cannot_be_inferred_from_mrna_only" in f_l3["blockers"]
    assert "uncorrected_tissue_cell_composition_confounding" in f_l3["blockers"]
    assert "host_safety_fibrosis_and_biocompatibility_monitoring_required_per_atala" in f_l3["blockers"]
    assert "molecular_or_cell_survival_cannot_establish_tissue_regeneration" in f_l3["blockers"]


def test_etapa11_all_eight_organs_simulation_guyton_masking_and_safety_gates(client):
    organs = ("brain", "heart", "liver", "muscle", "lungs", "kidneys", "endocrine", "immune")
    for organ_code in organs:
        ctx = _ctx(tissue=f"{organ_code}_parenchyma", condition=f"{organ_code}_reserve_test")
        res = client.post(
            f"/biology/physiology/organs/{organ_code}/run",
            json={
                "run_id": f"ORG-{organ_code.upper()}-001",
                "context": ctx,
                "duration": 4.0,
                "dt": 0.02,
                "inputs": {
                    "metabolic_stress_load": 0.70,
                    "inflammatory_injury_drive": 0.55,
                    "vascular_nutrient_supply": 0.45,
                    "compensatory_gain": 0.90,
                    "reparative_support": 0.30,
                },
            },
        )
        assert res.status_code == 201, f"{organ_code}: {res.text}"
        body = res.json()
        assert body["digest_valid"] is True
        layers = body["result"]["layers"]
        l2 = layers["layer_2_mechanistic_dynamics"]
        for val in l2["final_state"].values():
            assert 0.0 <= val <= 1.0
        assert l2["domain_state_projection"]["observed_values_mixed"] is False
        assert l2["domain_state_projection"]["vector"]["R"] == "not_assessable_without_longitudinal_perturbation"
        assert l2["conservation_and_balance"]["compensatory_masking_detected"] is True

    # Heart specific blockers: age clock claim, mRNA-only functional recovery claim, missing safety
    ctx = _ctx("myocardium", "heart_safety_block_test")
    blocked = client.post(
        "/biology/physiology/organs/heart/run",
        json={
            "run_id": "ORG-HEART-BLK-001",
            "context": ctx,
            "duration": 2.0,
            "dt": 0.02,
            "assay_qc": {
                "functional_assay_type": "molecular_transcriptomic_proxy_only",
                "longitudinal_perturbation_present": False,
                "homeostatic_compensators_measured": False,
                "off_target_safety_checked": False,
                "claims_organ_biological_age_or_score": True,
                "claims_functional_recovery_without_functional_assay": True,
            },
            "claims": ["Cardiac biological age decreased and resilience restored"],
        },
    )
    assert blocked.status_code == 201, blocked.text
    b_l3 = blocked.json()["result"]["layers"]["layer_3_evidence_and_assay_qc"]
    assert b_l3["status"] == "blocked"
    assert "organ_biological_age_or_score_claims_blocked" in b_l3["blockers"]
    assert "molecular_change_cannot_establish_organ_functional_recovery" in b_l3["blockers"]
    assert "resilience_R_requires_longitudinal_or_perturbation_protocol" in b_l3["blockers"]
    assert any(b.startswith("organ_safety_monitoring_required:arrhythmogenesis") for b in b_l3["blockers"])
    assert client.post("/biology/physiology/organs/nonexistent/run", json={"context": ctx}).status_code == 404


def test_etapa12_interorgan_axes_tradeoffs_and_non_transitivity_guards(client):
    axes = ("cardiorenal", "liver_muscle_endocrine", "gut_immune_brain", "cardiopulmonary")
    for axis_code in axes:
        ctx = _ctx(tissue=f"{axis_code}_axis", condition=f"{axis_code}_coupling")
        res = client.post(
            f"/biology/physiology/interorgan/{axis_code}/run",
            json={
                "run_id": f"AXS-{axis_code.upper()}-001",
                "context": ctx,
                "duration": 5.0,
                "dt": 0.02,
                "parameters": {"k_tradeoff_spillover": 0.90},
                "inputs": {
                    "organ_a_perturbation_stress": 0.15,
                    "organ_b_perturbation_stress": 0.70,
                    "mediator_amplification": 0.75,
                    "targeted_organ_a_intervention": 0.95,
                },
                "evidence_records": [_evidence(ctx, kind="perturbation")],
            },
        )
        assert res.status_code == 201, f"{axis_code}: {res.text}"
        cons = res.json()["result"]["layers"]["layer_2_mechanistic_dynamics"]["conservation_and_balance"]
        assert cons["interorgan_tradeoff_detected"] is True
        assert res.json()["result"]["layers"]["layer_3_evidence_and_assay_qc"]["status"] == "exploratory_review_ready"

    # Epistemology blockers: causal transitivity from topology + single-organ organism benefit + unperturbed causality
    ctx = _ctx("cardiorenal_systemic", "non_transitivity_test")
    blocked = client.post(
        "/biology/physiology/interorgan/cardiorenal/run",
        json={
            "run_id": "AXS-CR-BLK-001",
            "context": ctx,
            "duration": 2.0,
            "dt": 0.02,
            "evidence_records": [_evidence(ctx, kind="observational")],
            "claims": ["Graph reachability proves heart causes whole-body rejuvenation"],
            "assay_qc": {
                "study_context_match_verified": False,
                "perturbation_or_rescue_present": False,
                "systemic_functional_end_points_measured": False,
                "claims_causal_transitivity_from_topology": True,
                "claims_organism_benefit_from_single_organ_only": True,
            },
        },
    )
    assert blocked.status_code == 201, blocked.text
    b_l3 = blocked.json()["result"]["layers"]["layer_3_evidence_and_assay_qc"]
    assert b_l3["status"] == "blocked"
    assert "causal_transitivity_from_topology_blocked" in b_l3["blockers"]
    assert "interorgan_sender_receiver_context_mismatch" in b_l3["blockers"]
    assert "causal_interorgan_inference_requires_perturbation_or_rescue" in b_l3["blockers"]
    assert "organism_benefit_cannot_be_inferred_from_single_organ_only" in b_l3["blockers"]
    assert client.post("/biology/physiology/interorgan/unknown_axis/run", json={"context": ctx}).status_code == 404


def test_physiology_datacore_lineage_fair_prov_ro_crate_and_rbac(validation_setup):
    client = validation_setup
    app.dependency_overrides[get_current_actor] = lambda: Actor("phys-curator", "curator")
    assert client.post(
        "/evidence-sources",
        json={
            "source_id": "SRC-PHYS-001",
            "source_type": "article",
            "title": "Synthetic Cardiorenal Homeostasis Fixture",
            "publication_year": 2026,
            "doi": "10.0000/medusa-synthetic-phys-001",
        },
    ).status_code == 201
    assert client.post(
        "/evidence-claims",
        json={
            "claim_id": "CLAIM-PHYS-001",
            "source_id": "SRC-PHYS-001",
            "mechanism_code": "AGE-11",
            "domain_id": "DOM-002",
            "statement": "Sympathetic hyperactivation preserves cardiac output while aggravating myocardial remodeling.",
            "claim_type": "methodological",
            "evidence_level": "E3",
            "claim_status": "curated",
            "reviewer_notes": "Synthetic fixture reviewed for Marco 5 lineage tests.",
        },
    ).status_code == 201
    assert client.post(
        "/measurements",
        json={
            "measurement_id": "MEAS-PHYS-IN-001",
            "subject_id": "SUBJ-SYN-001",
            "dataset_id": "DATASET-SYN-001",
            "domain_id": "DOM-002",
            "variable_code": "SYNTHETIC_FEATURE_01",
            "value": 0.65,
            "unit": "arbitrary_unit",
            "observed_at": "2026-11-14T14:00:00Z",
            "method_id": "METHOD-SYN-001",
            "provenance": "observed",
            "quality_status": "valid",
        },
    ).status_code == 201

    app.dependency_overrides[get_current_actor] = lambda: Actor("phys-researcher", "researcher")
    ctx = _ctx("myocardium", "heart_datacore_fair_test")
    run_res = client.post(
        "/biology/physiology/organs/heart/run",
        json={
            "run_id": "ORG-HEART-DC-001",
            "dataset_id": "DATASET-SYN-001",
            "domain_ids": ["DOM-002", "DOM-003"],
            "context": ctx,
            "duration": 4.0,
            "dt": 0.02,
            "output_variable_codes": {"contractile_ejection_reserve": "SYNTHETIC_FEATURE_01"},
            "input_measurement_ids": ["MEAS-PHYS-IN-001"],
            "evidence_links": [{"claim_id": "CLAIM-PHYS-001", "relation": "guyton_compensation_context"}],
        },
    )
    assert run_res.status_code == 201, run_res.text
    run_body = run_res.json()
    assert run_body["digest_valid"] is True
    assert run_body["result"]["layers"]["layer_4_governance_and_fair"]["fair_exports"]["prov_jsonld"] == (
        "/fair/physiology/runs/ORG-HEART-DC-001/prov?format=jsonld"
    )

    lineage = client.get("/biology/physiology/runs/ORG-HEART-DC-001/lineage")
    assert lineage.status_code == 200, lineage.text
    l_body = lineage.json()
    assert l_body["linkage_manifest_valid"] is True
    assert {item["link_kind"] for item in l_body["links"]} == {
        "model_component",
        "output_variable",
        "input_measurement",
        "evidence_context",
    }

    assert client.get("/biology/runs/ORG-HEART-DC-001").status_code == 200
    assert client.get("/biology/physiology/runs?scale_level=organ").json()["total_returned"] == 1

    # FAIR PROV-O (JSON-LD & Turtle) and RO-Crate 1.1 determinism
    prov1 = client.get("/fair/physiology/runs/ORG-HEART-DC-001/prov?format=jsonld")
    prov2 = client.get("/fair/physiology/runs/ORG-HEART-DC-001/prov?format=jsonld")
    assert prov1.status_code == 200
    assert prov1.json()["prov_digest"] == prov2.json()["prov_digest"]
    graph_ids = {node["@id"] for node in prov1.json()["jsonld"]["@graph"]}
    assert "urn:medusa:physiology-run:ORG-HEART-DC-001" in graph_ids
    assert "urn:medusa:organ-visual:ORG-HEART" in graph_ids
    assert "urn:medusa:measurement:MEAS-PHYS-IN-001" in graph_ids
    assert "urn:medusa:evidence-claim:CLAIM-PHYS-001" in graph_ids

    ttl = client.get("/fair/physiology/runs/ORG-HEART-DC-001/prov?format=turtle")
    assert ttl.status_code == 200
    assert "urn:medusa:physiology-run:ORG-HEART-DC-001" in ttl.text

    crate = client.get("/fair/physiology/runs/ORG-HEART-DC-001/ro-crate")
    assert crate.status_code == 200
    crate_nodes = {n["@id"]: n for n in crate.json()["ro_crate_metadata"]["@graph"]}
    assert crate_nodes["./"]["medusaScaleLevel"] == "organ"
    assert crate_nodes["./"]["medusaCalibrationGateStatus"] == "blocked"
    assert crate_nodes["./"]["medusaClinicalUseAuthorized"] is False
    assert "assets/organs/heart.jpeg" in crate_nodes

    # Duplicate, RBAC, and validation boundaries
    assert client.post("/biology/physiology/organs/heart/run", json={"run_id": "ORG-HEART-DC-001", "context": ctx}).status_code == 409
    assert client.post("/biology/physiology/tissue/run", json={"context": ctx, "parameters": {"unknown_p": 0.5}}).status_code == 422
    assert client.post("/biology/physiology/organs/liver/run", json={"context": ctx, "dataset_id": "DATASET-MISSING"}).status_code == 422

    app.dependency_overrides[get_current_actor] = lambda: Actor("phys-viewer", "viewer")
    assert client.get("/biology/physiology/runs/ORG-HEART-DC-001").status_code == 200
    assert client.post("/biology/physiology/tissue/run", json={"context": ctx}).status_code == 403
