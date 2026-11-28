"""Tests for Marco 6 (Etapa 13 Intervention Hypotheses & Etapa 14 Validation Layers 3-4 / Gates G0-G5)."""

from __future__ import annotations

from medusa.api.main import app
from medusa.biology.api import MODULES
from medusa.biology.integrated.registry import MODEL_SPECS
from medusa.security import Actor, get_current_actor


def _ctx(tissue: str = "skeletal muscle", condition: str = "marco6_test") -> dict:
    return {
        "species": "Mus musculus",
        "tissue": tissue,
        "cell_type": "myofiber_and_progenitor_proxy",
        "model_system": "synthetic_in_silico",
        "condition": condition,
    }


def _evidence(
    ctx: dict,
    *,
    kind: str = "perturbation",
    source_id: str = "SYN-M6-EV-01",
    independent: bool = False,
) -> dict:
    return {
        "source_id": source_id,
        "evidence_kind": kind,
        "context": ctx,
        "assay_or_design": "Controlled perturbation or validation fixture",
        "result_summary": "Directional functional and molecular response within bounded research context.",
        "limitations": "Preclinical/research scope only; uncalibrated for clinical translation.",
        "independent": independent,
    }


def _full_safety_assessments() -> list[dict]:
    risk_codes = (
        "loss_of_cell_identity",
        "genomic_instability",
        "tumorigenicity_abnormal_proliferation",
        "immune_reaction",
        "fibrosis",
        "ectopic_tissue",
        "arrhythmogenesis",
        "organ_toxicity",
        "impaired_barrier_or_vascular_integration",
        "transient_benefit",
        "lack_of_durability",
    )
    return [
        {
            "risk_code": code,
            "severity": "low",
            "mitigation_or_monitoring": f"Pre-specified longitudinal safety assay panel for {code}.",
            "evidence_basis": "preclinical_monitoring_design",
        }
        for code in risk_codes
    ]


def _base_hypothesis_payload(ctx: dict, **overrides) -> dict:
    payload = {
        "run_id": "INTV-HYP-001",
        "hypothesis_code": "H13-EPIGEN-LINEAGE-01",
        "title": "Partial chromatin maintenance hypothesis with lineage identity safeguard",
        "scientific_question": "Does pulsed chromatin-maintenance perturbation preserve skeletal muscle progenitor reserve without identity loss?",
        "estimand_or_target_outcome": "Maintenance of Pax7+ myogenic identity alongside contractile force proxy in synthetic tissue.",
        "modality_code": "epigenetic_or_lineage_stability_modulation",
        "intended_use": "research_exploration",
        "context": ctx,
        "target_mechanism_codes": ["AGE-03", "AGE-09"],
        "target_organ_ids": ["ORG-MUSCLE"],
        "target_domain_ids": ["DOM-008"],
        "off_target_organ_ids": ["ORG-LIVER"],
        "off_target_domain_ids": ["DOM-004"],
        "selectivity_hypothesis": {
            "expected_selectivity_rationale": "Pulsed tissue-restricted hypothetical drive to avoid continuous dedifferentiation.",
            "selectivity_index_assumption": 4.2,
            "pleiotropy_concerns": ["transient_cell_cycle_entry", "ecm_remodeling_shift"],
            "compensatory_feedback_routes": ["liver_muscle_endocrine_cori_feedback"],
            "cell_identity_safeguard_assessed": True,
            "durability_follow_up_planned": True,
        },
        "safety_risk_assessments": _full_safety_assessments(),
        "negative_and_contradictory_evidence": [
            {
                "source_id": "NEG-LIT-2025-01",
                "summary": "Continuous reprogramming protocols induced loss of somatic identity and dysplasia in murine liver/intestine.",
                "context_match": "analogous_species_or_tissue",
                "resolution_status": "partially_explained",
            }
        ],
        "evidence_records": [_evidence(ctx, kind="perturbation", source_id="PERT-M6-01")],
        "physiology_or_cellular_model_code": "epigenetic_remodeling",
        "counterfactual_parameter_multipliers": {"k_het_maint": 1.25},
        "counterfactual_input_multipliers": {"cofactor_supply": 1.2},
        "duration": 6.0,
        "dt": 0.05,
        "claims": ["Hypothesized lineage-preserving kinetic shift pending external functional replication."],
    }
    payload.update(overrides)
    return payload


def test_marco6_catalog_and_rbac_boundaries(validation_setup):
    client = validation_setup
    assert len(MODULES) == 10
    assert len(MODEL_SPECS) == 3

    cat_res = client.get("/biology/interventions/catalog")
    assert cat_res.status_code == 200, cat_res.text
    cat = cat_res.json()
    assert cat["milestone"] == "Marco 6"
    assert cat["clinical_use_authorized"] is False
    assert cat["therapeutic_recommendation_authorized"] is False
    assert cat["rejuvenation_claim_authorized"] is False
    assert len(cat["modalities"]) == 6
    assert len(cat["safety_risk_domains"]) == 11
    assert len(cat["validation_layers"]) == 4
    assert [g["gate"] for g in cat["promotion_gates"]] == ["G0", "G1", "G2", "G3", "G4", "G5"]

    ctx = _ctx()
    app.dependency_overrides[get_current_actor] = lambda: Actor("m6-viewer", "viewer")
    try:
        assert client.post("/biology/interventions/hypotheses/run", json=_base_hypothesis_payload(ctx)).status_code == 403
        assert (
            client.post(
                "/biology/validation-layers/evaluate",
                json={
                    "subject_label": "Viewer forbidden test",
                    "objective": "Verify RBAC denies viewer mutations.",
                    "model_version_id": "MODEL-VALIDATION-001",
                    "layer3_internal_checks": {"split_unit": "participant"},
                    "layer4_external_biological": {"target_context": ctx},
                },
            ).status_code
            == 403
        )
    finally:
        app.dependency_overrides[get_current_actor] = lambda: Actor("validation-tester", "researcher")


def test_etapa13_intervention_hypothesis_safety_counterfactual_and_blocking(validation_setup):
    client = validation_setup
    ctx = _ctx()

    # 1. Valid research hypothesis with full safety matrix, spillover organs & counterfactual RK4 screen
    ok_res = client.post(
        "/biology/interventions/hypotheses/run",
        json=_base_hypothesis_payload(ctx, dataset_id="DATASET-SYN-001"),
    )
    assert ok_res.status_code == 201, ok_res.text
    ok_body = ok_res.json()
    assert ok_body["digest_valid"] is True
    assert ok_body["clinical_use_authorized"] is False

    res = ok_body["result"]
    assert res["hypothesis_status"] == "hypothesis_registered_research_only"
    assert res["therapeutic_recommendation_authorized"] is False
    assert res["rejuvenation_claim_authorized"] is False

    l1 = res["layers"]["layer_1_hypothesis_scope_and_selectivity_map"]
    assert "ORG-ENDOCRINE" in l1["coupled_spillover_organs_to_monitor"] or "ORG-LIVER" in l1["coupled_spillover_organs_to_monitor"]
    assert l1["selectivity_hypothesis"]["selectivity_index_epistemological_status"] == "assumed_prior_not_measured"

    l2 = res["layers"]["layer_2_counterfactual_in_silico_screen"]
    assert l2["status"] == "executed_counterfactual_screen"
    assert l2["counterfactual_hypothesis_only"] is True
    assert l2["supports_prescribing"] is False
    assert l2["simulated_outputs_cannot_validate_interventions"] is True
    assert set(l2["state_deltas_perturbed_minus_baseline"]) == set(l2["baseline_final_state"])

    l3 = res["layers"]["layer_3_safety_selectivity_and_negative_evidence"]
    assert l3["status"] == "exploratory_hypothesis_ready_for_validation"
    assert l3["negative_and_contradictory_evidence"]["negative_evidence_visible"] is True
    assert l3["negative_and_contradictory_evidence"]["total_items"] == 1
    assert res["layers"]["layer_4_governance_and_fair"]["calibration_gate"]["status"] == "blocked"

    # Duplicate run_id -> 409
    dup = client.post("/biology/interventions/hypotheses/run", json=_base_hypothesis_payload(ctx))
    assert dup.status_code == 409

    # 2. Epistemic / Safety blockers: missing critical risk, forbidden claim, therapeutic intended_use, replicated null
    blocked_res = client.post(
        "/biology/interventions/hypotheses/run",
        json=_base_hypothesis_payload(
            ctx,
            run_id="INTV-HYP-BLK-001",
            intended_use="therapeutic_recommendation",
            title="Systemic rejuvenation cure clinical protocol to prescribe in humans",
            target_organ_ids=["ORG-HEART"],
            safety_risk_assessments=[
                {
                    "risk_code": "transient_benefit",
                    "severity": "moderate",
                    "mitigation_or_monitoring": "Follow-up pending.",
                }
            ],
            negative_and_contradictory_evidence=[
                {
                    "source_id": "NULL-REPLICATION-2026",
                    "summary": "Independent cardiac replication showed arrhythmogenic drift and null contractile gain.",
                    "context_match": "direct_context",
                    "resolution_status": "replicated_null_or_adverse",
                }
            ],
            evidence_records=[_evidence(ctx, kind="observational", source_id="OBS-M6-01")],
            claims=["This intervention has a direct causal effect on systemic rejuvenation and should be approved for clinical use."],
        ),
    )
    assert blocked_res.status_code == 201, blocked_res.text
    b_result = blocked_res.json()["result"]
    assert b_result["hypothesis_status"] == "blocked"
    blockers = b_result["layers"]["layer_3_safety_selectivity_and_negative_evidence"]["blockers"]
    assert "intended_use_outside_research_exploration" in blockers
    assert "prohibited_therapeutic_prescribing_claim" in blockers
    assert "prohibited_rejuvenation_claim" in blockers
    assert "causal_claim_without_perturbation_or_rescue_evidence" in blockers
    assert any(b.startswith("missing_mandatory_safety_assessments:") and "arrhythmogenesis" in b for b in blockers)
    assert any(b.startswith("replicated_null_or_adverse_evidence_recorded:") for b in blockers)


def test_etapa14_validation_layers_blocking_mrna_leakage_and_contradictory_evidence(validation_setup):
    client = validation_setup
    ctx = _ctx(tissue="hepatic parenchyma", condition="hep_mrna_leakage_test")

    # Scenario A: Row-level leakage + synthetic-only + mRNA-only proxy -> MUST BLOCK G3, G4, G5 & calibration_gate
    blocked_res = client.post(
        "/biology/validation-layers/evaluate",
        json={
            "run_id": "VAL4-BLK-001",
            "subject_label": "Uncalibrated hepatic RNA proxy screen",
            "objective": "Demonstrate automatic G3 and G4 blocks when row splitting, mRNA-only, and synthetic-only are used.",
            "intended_use": "research_exploration",
            "model_version_id": "MODEL-VALIDATION-001",
            "dataset_id": "DATASET-SYN-001",
            "layer1_2_internal_verified": False,
            "layer3_internal_checks": {
                "split_unit": "row_or_sample_only",
                "repeated_measures_present": True,
                "preprocessing_fitted_on_training_only": False,
                "external_dataset_distinct_from_training": False,
                "calibration_assessed": False,
                "residual_and_failure_modes_documented": False,
                "out_of_distribution_bounds_declared": False,
                "synthetic_only_source": True,
            },
            "layer4_external_biological": {
                "target_context": ctx,
                "protein_or_functional_assays": [
                    {
                        "assay_id": "RNA-SEQ-ONLY-01",
                        "readout_type": "mrna_only_proxy",
                        "context": ctx,
                        "expected_direction": "increase",
                        "observed_direction": "increase",
                        "sample_size": 18,
                        "independent_cohort_or_lab": False,
                        "limitations": "mRNA differential abundance without protein/functional endpoint.",
                    }
                ],
                "independent_external_cohorts_count": 0,
                "independent_labs_count": 0,
                "cross_species_or_platform_compatibility_assessed": False,
                "subgroup_fairness_or_heterogeneity_assessed": False,
            },
            "g5_utility_safety": {
                "benefit_risk_dossier_present": True,
                "clinical_certification_authorized": True,
            },
        },
    )
    assert blocked_res.status_code == 201, blocked_res.text
    res = blocked_res.json()["result"]
    assert res["clinical_use_authorized"] is False
    assert res["calibration_gate"]["status"] == "blocked"
    gates = res["promotion_gates"]
    assert gates["G2"]["status"] == "blocked"
    assert gates["G3"]["status"] == "blocked"
    assert "anti_leakage_row_split_violation_with_repeated_measures" in gates["G3"]["blockers"]
    assert "preprocessing_not_fitted_on_training_partition_only" in gates["G3"]["blockers"]
    assert gates["G4"]["status"] == "blocked"
    assert "synthetic_outputs_cannot_pass_layer4_external_biological_validation" in gates["G4"]["blockers"]
    assert "mrna_or_simulated_proxies_alone_insufficient_without_protein_or_functional_readout" in gates["G4"]["blockers"]
    assert gates["G5"]["status"] == "blocked"
    assert "self_asserted_clinical_certification_rejected_anvisa_rdc_657_2022_required" in gates["G5"]["blockers"]

    # Scenario B: Contradictory orthogonal external results outweigh concordant -> evidence_strength="contradictory", G4 blocked
    contra_res = client.post(
        "/biology/validation-layers/evaluate",
        json={
            "run_id": "VAL4-CONTRA-001",
            "subject_label": "Contradictory external orthogonal hepatic study",
            "objective": "Verify contradictory external assays block G4 and remain visible.",
            "model_version_id": "MODEL-VALIDATION-001",
            "layer1_2_internal_verified": True,
            "layer3_internal_checks": {
                "split_unit": "participant",
                "repeated_measures_present": True,
                "preprocessing_fitted_on_training_only": True,
                "external_dataset_distinct_from_training": True,
                "calibration_assessed": True,
                "residual_and_failure_modes_documented": True,
                "out_of_distribution_bounds_declared": True,
                "synthetic_only_source": False,
            },
            "layer4_external_biological": {
                "target_context": ctx,
                "protein_or_functional_assays": [
                    {
                        "assay_id": "PROT-CONCORD-01",
                        "readout_type": "protein_abundance_or_activity",
                        "context": ctx,
                        "expected_direction": "increase",
                        "observed_direction": "increase",
                        "effect_size_reported": 0.41,
                        "sample_size": 24,
                        "independent_cohort_or_lab": True,
                        "limitations": "Cohort A Western blot/targeted MS confirmation.",
                    },
                    {
                        "assay_id": "FUNC-CONFLICT-02",
                        "readout_type": "physiological_functional_assay",
                        "context": ctx,
                        "expected_direction": "increase",
                        "observed_direction": "opposite",
                        "effect_size_reported": -0.28,
                        "sample_size": 30,
                        "independent_cohort_or_lab": True,
                        "negative_or_contradictory": True,
                        "limitations": "Cohort B independent lab found functional decline rather than improvement.",
                    },
                ],
                "independent_external_cohorts_count": 2,
                "independent_labs_count": 2,
                "cross_species_or_platform_compatibility_assessed": True,
                "subgroup_fairness_or_heterogeneity_assessed": True,
            },
            "evidence_records": [_evidence(ctx, kind="independent_validation", source_id="EXT-CONFLICT-01", independent=True)],
        },
    )
    assert contra_res.status_code == 201, contra_res.text
    c_res = contra_res.json()["result"]
    assert c_res["evidence_strength"] == "contradictory"
    assert c_res["promotion_gates"]["G3"]["status"] == "passed"
    assert c_res["promotion_gates"]["G4"]["status"] == "blocked"
    assert "contradictory_or_null_external_evidence_prevents_g4_promotion" in c_res["promotion_gates"]["G4"]["blockers"]
    assert c_res["layer_4_external_biological_validation"]["negative_or_contradictory_count"] == 1


def test_marco6_end_to_end_datacore_validation_lab_promotion_and_fair_exports(validation_setup, monkeypatch):
    from dataclasses import replace
    import medusa.domain.services as domain_services

    client = validation_setup
    ctx = _ctx(tissue="skeletal muscle", condition="e2e_independent_validation")

    # 1. Verify non-synthetic dataset registration is blocked by default, then enable in isolated test scope
    app.dependency_overrides[get_current_actor] = lambda: Actor("m6-curator", "curator")
    pub_ds_payload = {
        "dataset_id": "DATASET-PUB-EXT-M6",
        "name": "Approved External Functional Proteomics Validation Fixture",
        "version": "1.0.0",
        "source_type": "public_authorized",
        "access_status": "approved",
        "authorization_reference": "EXT-AUTH-M6-2026",
        "license_reference": "CC-BY-4.0",
    }
    assert client.post("/datasets", json=pub_ds_payload).status_code == 403
    monkeypatch.setattr(
        domain_services,
        "settings",
        replace(domain_services.settings, allow_non_synthetic_data=True),
    )
    assert client.post("/datasets", json=pub_ds_payload).status_code == 201
    assert (
        client.post(
            "/evidence-sources",
            json={
                "source_id": "SRC-M6-001",
                "source_type": "article",
                "title": "Independent Multi-Lab Skeletal Muscle Functional Replication",
                "publication_year": 2026,
                "doi": "10.0000/medusa-m6-rep-001",
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/evidence-claims",
            json={
                "claim_id": "CLAIM-M6-001",
                "source_id": "SRC-M6-001",
                "mechanism_code": "AGE-03",
                "domain_id": "DOM-008",
                "statement": "Targeted protein complex maintenance replicated across 2 independent cohorts in murine muscle.",
                "claim_type": "translational",
                "evidence_level": "E4",
                "claim_status": "curated",
                "reviewer_notes": "Marco 6 fixture.",
            },
        ).status_code
        == 201
    )

    app.dependency_overrides[get_current_actor] = lambda: Actor("m6-researcher", "researcher")
    assert (
        client.post(
            "/validation-protocols",
            json={
                "protocol_id": "VAL-PROTO-M6-001",
                "title": "Internal anti-leakage pre-registration for Marco 6 linkage",
                "objective": "Verify grouped participant holdout predictions with zero leakage before Layer 4.",
                "model_version_id": "MODEL-VALIDATION-001",
                "evaluation_dataset_id": "DATASET-SYN-001",
                "task_type": "regression",
                "validation_type": "internal",
                "split_strategy": "grouped_holdout",
                "evaluation_partition": "test",
                "outcome_name": "contractile_proxy",
                "min_sample_size": 6,
                "min_cluster_count": 3,
                "min_subgroup_size": 2,
                "bootstrap_replicates": 50,
                "random_seed": 42,
                "forbidden_predictors": ["post_outcome_marker"],
                "preprocessing_requirements": ["training_scaler"],
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/validation-protocols/VAL-PROTO-M6-001/evaluate",
            json={
                "validation_run_id": "VAL-RUN-M6-001",
                "y_true": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
                "y_pred": [1.05, 1.95, 3.05, 3.95, 5.1, 5.9],
                "sample_ids": [f"S-{i}" for i in range(6)],
                "group_ids": [f"PARTICIPANT-{i}" for i in range(6)],
                "feature_names": ["baseline_reserve", "stimulation_load"],
                "preprocessing_fit_partition": "training",
                "preprocessing_digest": "c" * 64,
                "partition_manifest": {
                    "training": ["PARTICIPANT-TR-1", "PARTICIPANT-TR-2"],
                    "validation": ["PARTICIPANT-VA-1"],
                    "test": [f"PARTICIPANT-{i}" for i in range(6)],
                },
                "execution_environment": {"python": "3.12"},
            },
        ).status_code
        == 201
    )

    hyp_res = client.post(
        "/biology/interventions/hypotheses/run",
        json=_base_hypothesis_payload(
            ctx,
            run_id="INTV-M6-E2E-001",
            evidence_links=[{"claim_id": "CLAIM-M6-001", "relation": "mechanistic_context"}],
        ),
    )
    assert hyp_res.status_code == 201, hyp_res.text

    # 2. Execute Etapa 14 Validation Layers 3-4 with orthogonal protein + functional readouts across 2 labs
    val34_res = client.post(
        "/biology/validation-layers/evaluate",
        json={
            "run_id": "VAL4-E2E-PASS-001",
            "subject_label": "H13-EPIGEN-LINEAGE-01 multi-lab validation",
            "objective": "Verify Layer 3 anti-leakage + Layer 4 orthogonal protein and physiological concordance.",
            "intended_use": "research_exploration",
            "model_version_id": "MODEL-VALIDATION-001",
            "dataset_id": "DATASET-PUB-EXT-M6",
            "intervention_run_id": "INTV-M6-E2E-001",
            "validation_run_id": "VAL-RUN-M6-001",
            "layer1_2_internal_verified": True,
            "layer3_internal_checks": {
                "split_unit": "participant",
                "repeated_measures_present": True,
                "preprocessing_fitted_on_training_only": True,
                "external_dataset_distinct_from_training": True,
                "calibration_assessed": True,
                "residual_and_failure_modes_documented": True,
                "out_of_distribution_bounds_declared": True,
                "synthetic_only_source": False,
            },
            "layer4_external_biological": {
                "target_context": ctx,
                "protein_or_functional_assays": [
                    {
                        "assay_id": "PROT-MS-PAX7-COHORT1",
                        "readout_type": "protein_abundance_or_activity",
                        "context": ctx,
                        "expected_direction": "increase",
                        "observed_direction": "increase",
                        "effect_size_reported": 0.58,
                        "sample_size": 32,
                        "independent_cohort_or_lab": True,
                        "dataset_or_accession": "EXT-COHORT-LAB-A",
                        "limitations": "Murine targeted proteomics; species-specific magnitude.",
                    },
                    {
                        "assay_id": "FUNC-TETANIC-FORCE-COHORT2",
                        "readout_type": "physiological_functional_assay",
                        "context": ctx,
                        "expected_direction": "increase",
                        "observed_direction": "increase",
                        "effect_size_reported": 0.44,
                        "sample_size": 28,
                        "independent_cohort_or_lab": True,
                        "dataset_or_accession": "EXT-COHORT-LAB-B",
                        "limitations": "Ex vivo isometric force assay in independent laboratory.",
                    },
                ],
                "independent_external_cohorts_count": 2,
                "independent_labs_count": 2,
                "cross_species_or_platform_compatibility_assessed": True,
                "subgroup_fairness_or_heterogeneity_assessed": True,
            },
            "g5_utility_safety": {
                "benefit_risk_dossier_present": True,
                "clinical_certification_authorized": False,
            },
            "evidence_records": [
                _evidence(ctx, kind="perturbation", source_id="PERT-M6-01", independent=False),
                _evidence(ctx, kind="independent_validation", source_id="IND-M6-02", independent=True),
            ],
            "evidence_links": [{"claim_id": "CLAIM-M6-001", "relation": "independent_replication"}],
            "claims": ["External orthogonal protein and contractile force endpoints replicate the hypothesized direction in murine muscle."],
        },
    )
    assert val34_res.status_code == 201, val34_res.text
    v_data = val34_res.json()
    assert v_data["digest_valid"] is True
    assert v_data["clinical_use_authorized"] is False

    v_res = v_data["result"]
    assert v_res["evidence_strength"] == "strong_research_grade"
    assert v_res["calibration_gate"]["status"] == "exploratory_biological_concordance_met_research_only"
    assert v_res["calibration_gate"]["g0_through_g4_passed"] is True
    assert v_res["calibration_gate"]["g5_status"] == "blocked"
    assert v_res["calibration_gate"]["clinical_use_authorized"] is False
    for gate_key in ("G0", "G1", "G2", "G3", "G4"):
        assert v_res["promotion_gates"][gate_key]["status"] == "passed"
    assert v_res["promotion_gates"]["G5"]["status"] == "blocked"

    # 3. Verify GET listing, detail, Data Core semantic lineage, PROV-O JSON-LD/Turtle, and RO-Crate 1.1
    list_res = client.get("/biology/interventions/runs")
    assert list_res.status_code == 200
    assert list_res.json()["total"] >= 2

    det_res = client.get("/biology/interventions/runs/VAL4-E2E-PASS-001")
    assert det_res.status_code == 200
    assert det_res.json()["digest_valid"] is True

    lin_res = client.get("/biology/interventions/runs/VAL4-E2E-PASS-001/lineage")
    assert lin_res.status_code == 200
    lin = lin_res.json()
    assert lin["linkage_manifest_valid"] is True
    assert lin["link_count"] >= 3

    prov_json = client.get("/fair/interventions/runs/VAL4-E2E-PASS-001/prov?format=jsonld")
    assert prov_json.status_code == 200
    p_body = prov_json.json()
    assert p_body["clinical_use_authorized"] is False
    assert p_body["counts"]["entities"] >= 4
    assert "urn:medusa:validation-run:VAL-RUN-M6-001" in str(p_body["prov_jsonld"])

    prov_ttl = client.get("/fair/interventions/runs/VAL4-E2E-PASS-001/prov?format=turtle")
    assert prov_ttl.status_code == 200
    assert "text/turtle" in prov_ttl.headers["content-type"]
    assert "prov:Entity" in prov_ttl.text

    crate_res = client.get("/fair/interventions/runs/VAL4-E2E-PASS-001/ro-crate")
    assert crate_res.status_code == 200
    crate = crate_res.json()
    assert crate["clinical_use_authorized"] is False
    assert len(crate["ro_crate_sha256"]) == 64

    # 4. 404 & 422 checks
    assert client.get("/biology/interventions/runs/DOES-NOT-EXIST").status_code == 404
    assert client.post(
        "/biology/interventions/hypotheses/run",
        json=_base_hypothesis_payload(ctx, run_id="INTV-BAD-SPEC", physiology_or_cellular_model_code="nonexistent_model"),
    ).status_code == 422
