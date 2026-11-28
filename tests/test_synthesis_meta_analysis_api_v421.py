from math import sqrt

import pytest

from medusa.security import Actor, get_current_actor


def _make_result(client, evidence_id, result_id, estimate, lower, upper):
    for suffix in ("A", "B"):
        response = client.post("/biological-network/nodes", json={
            "node_id": f"{evidence_id}-{suffix}", "label": f"{evidence_id}-{suffix}",
            "node_type": "protein", "organism_code": "synthetic", "domain_codes": ["DOM-001"], "synthetic": True,
        })
        assert response.status_code == 201, response.text
    response = client.post("/biological-network/edges", json={
        "edge_id": f"{evidence_id}-EDGE", "source_node_id": f"{evidence_id}-A",
        "target_node_id": f"{evidence_id}-B", "relation_type": "association",
        "evidence_class": "literature", "causal_status": "association_only",
        "source_type": "internal_reference", "source_reference": f"SYN-{evidence_id}",
    })
    assert response.status_code == 201, response.text
    response = client.post(f"/biological-network/edges/{evidence_id}-EDGE/evidence", json={
        "evidence_id": evidence_id, "source_type": "doi", "source_reference": f"10.5555/{evidence_id.lower()}",
        "evidence_class": "literature", "evidence_direction": "supports", "evidence_level": "E2",
        "study_design": "observational", "claim_scope": "statistical_association",
        "study_context": {"temporal_design": "longitudinal"}, "limitations": ["Synthetic API fixture"],
    })
    assert response.status_code == 201, response.text
    response = client.post(f"/biological-network/evidence/{evidence_id}/results", json={
        "result_id": result_id, "result_role": "primary", "result_label": "Primary synthetic study outcome",
        "source_locator": "Table 1", "population_description": f"Synthetic population {evidence_id}",
        "population_taxon_id": "9606", "exposure_or_intervention": "synthetic exposure",
        "comparator": "synthetic comparator", "outcome_label": "Synthetic biomarker",
        "outcome_ontology_system": "TEST", "outcome_ontology_code": "OUT-1",
        "timepoint_label": "12 weeks", "timepoint_value": 12, "timepoint_unit": "weeks",
        "analysis_population": "intention_to_treat", "effect_measure": "mean_difference",
        "estimate": estimate, "standard_error": 1.0 / sqrt(1.0),
        "ci_lower": lower, "ci_upper": upper, "ci_level": 0.95, "unit": "mg/dL",
        "sample_size_total": 40, "sample_size_exposure": 20, "sample_size_comparator": 20,
        "contrast_direction": "exposed_vs_unexposed", "notes": "Synthetic only",
    })
    assert response.status_code == 201, response.text


@pytest.mark.parametrize("method", [
    "common_effect_inverse_variance",
    "random_effects_dersimonian_laird",
    "random_effects_reml",
    "random_effects_paule_mandel",
])
def test_end_to_end_meta_analysis_route_binds_and_persists_execution(client, method):
    for suffix, estimate, lower, upper in (
        ("A", 1.0, 1.0 - 1.959963984540054, 1.0 + 1.959963984540054),
        ("B", 3.0, 3.0 - 1.959963984540054, 3.0 + 1.959963984540054),
    ):
        _make_result(client, f"API-EVID-{suffix}", f"API-RESULT-{suffix}", estimate, lower, upper)

    app_actor = lambda username, role: (lambda: Actor(username, role))
    client.app.dependency_overrides[get_current_actor] = app_actor("protocol-curator", "curator")
    protocol = client.post("/biological-network/evidence-synthesis/protocol-versions", json={
        "protocol_version_id": "API-PROTO-V1", "protocol_id": "API-SYNTH-PROTOCOL",
        "protocol_version": "1.0.0", "protocol_title": "Synthetic API meta-analysis protocol",
        "review_type": "systematic_review", "question_framework": "PICO",
        "question": {"population": "Synthetic population", "intervention_or_exposure": "Synthetic exposure", "comparator": "Synthetic control", "outcome": "Synthetic biomarker"},
        "inclusion_criteria": ["Synthetic evidence with a confidence interval"],
        "exclusion_criteria": ["Non-synthetic evidence"], "primary_outcomes": ["Synthetic biomarker"],
        "secondary_outcomes": [], "eligible_study_designs": ["observational"],
        "target_domains": ["DOM-001"], "protocol_status": "registered",
        "registration_reference": "https://example.org/synthetic-api-protocol",
        "screening_policy": "dual_independent",
    })
    assert protocol.status_code == 201, protocol.text

    plan = client.post("/biological-network/evidence-synthesis/protocol-versions/API-PROTO-V1/analysis-plan", json={
        "plan_id": "API-PLAN-01", "synthesis_approach": "meta_analysis_if_eligible",
        "planned_effect_measures": ["mean_difference"], "statistical_model": "fixed_effects" if method == "common_effect_inverse_variance" else "random_effects",
        "heterogeneity_methods": ["q_test", "i_squared"] if method == "common_effect_inverse_variance" else ["q_test", "i_squared", "tau_squared", "prediction_interval"], "missing_data_strategy": "report_only",
        "missing_data_assumptions": "Missing data are described; no imputation is performed.",
        "dependence_handling": "select_one_per_study", "unit_harmonization": "separate_incompatible_units",
        "subgroup_plan": [], "sensitivity_plan": [] if method == "common_effect_inverse_variance" else [
            "tau_squared_estimator:der_simonian_laird_moments",
            "tau_squared_estimator:restricted_maximum_likelihood",
            "tau_squared_estimator:paule_mandel_empirical_quadratic",
            "random_effects_inference:hartung_knapp",
            "random_effects_inference:modified_hartung_knapp",
            "prediction_interval:cochrane_simple",
        ],
        "small_study_effects_plan": "Small-sample inference methods prospectively specified in sensitivity_plan.",
        "multiplicity_plan": "One prespecified synthetic outcome.",
        "planned_software": "MEDUSA V4.22.0 synthetic test fixture",
        "analysis_code_digest": "a" * 64, "plan_status": "finalized",
    })
    assert plan.status_code == 201, plan.text

    for result_suffix in ("A", "B"):
        for reviewer_suffix in ("1", "2"):
            client.app.dependency_overrides[get_current_actor] = app_actor(f"api-reviewer-{reviewer_suffix}", "researcher")
            selected = client.post("/biological-network/evidence-synthesis/protocol-versions/API-PROTO-V1/selections", json={
                "selection_id": f"API-SEL-{result_suffix}-{reviewer_suffix}",
                "result_id": f"API-RESULT-{result_suffix}", "screening_stage": "full_text",
                "decision": "include", "rationale": "Independent synthetic reviewer assessment of the full-text record.",
            })
            assert selected.status_code == 201, selected.text

    client.app.dependency_overrides[get_current_actor] = app_actor("protocol-curator", "curator")
    snapshot = client.post("/biological-network/evidence-synthesis/protocol-versions/API-PROTO-V1/selection-snapshots", json={"snapshot_id": "API-SNAPSHOT-01"})
    assert snapshot.status_code == 201, snapshot.text
    preflight = client.post("/biological-network/evidence-synthesis/selection-snapshots/API-SNAPSHOT-01/preflight", json={"package_id": "API-PACKAGE-01"})
    assert preflight.status_code == 201, preflight.text

    review_payload = []
    for suffix in ("A", "B"):
        review_payload.append({
            "result_id": f"API-RESULT-{suffix}", "study_unit_id": f"API-STUDY-{suffix}",
            "independence_status": "independent", "arm_structure": "single_arm",
            "variance_status": "reported_ci", "decision": "eligible_for_method_review",
            "rationale": "The synthetic study record is independently identified and reports a confidence interval.",
        })
    app_actor_curator = app_actor("meta-curator", "curator")
    client.app.dependency_overrides[get_current_actor] = app_actor_curator
    review = client.post("/biological-network/evidence-synthesis/preflight-packages/API-PACKAGE-01/eligibility-reviews", json={
        "review_id": "API-ELIGIBILITY-01", "adjudications": review_payload,
    })
    assert review.status_code == 201, review.text
    execution_payload = {"execution_id": "API-META-EXEC-01", "group_id": "G001", "method": method}
    if method != "common_effect_inverse_variance":
        execution_payload["inference_method"] = "modified_hartung_knapp"
    execution = client.post("/biological-network/evidence-synthesis/eligibility-reviews/API-ELIGIBILITY-01/execute-meta-analysis", json=execution_payload)
    assert execution.status_code == 201, execution.text
    body = execution.json()
    assert body["meta_analysis_performed"] is True
    assert body["output"]["pooled_estimate"] == 2.0
    assert body["output"]["number_of_studies"] == 2
    assert body["method"] == method
    assert body["parameters"]["eligibility_review_id"] == "API-ELIGIBILITY-01"
    if method != "common_effect_inverse_variance":
        assert body["output"]["confidence_interval_method"] == "modified_hartung_knapp"
        assert body["output"]["heterogeneity"]["tau_squared"] == pytest.approx(1.0)

    client.app.dependency_overrides[get_current_actor] = app_actor("api-viewer", "viewer")
    fetched = client.get("/biological-network/evidence-synthesis/executions/API-META-EXEC-01")
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["meta_analysis_performed"] is True
    assert fetched.json()["output_digest_valid"] is True


def test_meta_analysis_route_rejects_non_string_method_without_server_error(client):
    client.app.dependency_overrides[get_current_actor] = lambda: Actor("api-curator", "curator")
    response = client.post(
        "/biological-network/evidence-synthesis/eligibility-reviews/NO-REVIEW/execute-meta-analysis",
        json={"execution_id": "API-BAD-METHOD", "group_id": "G001", "method": []},
    )
    assert response.status_code == 422


def test_meta_analysis_route_rejects_non_string_inference_method_without_server_error(client):
    client.app.dependency_overrides[get_current_actor] = lambda: Actor("api-curator", "curator")
    response = client.post(
        "/biological-network/evidence-synthesis/eligibility-reviews/NO-REVIEW/execute-meta-analysis",
        json={"execution_id": "API-BAD-INFERENCE", "group_id": "G001", "method": "common_effect_inverse_variance", "inference_method": {}},
    )
    assert response.status_code == 422
