from fastapi.testclient import TestClient

import medusa.api.main as main
from medusa.security import Actor, get_current_actor


def _role(role: str, username: str):
    main.app.dependency_overrides[get_current_actor] = lambda: Actor(username, role)


def _setup_evidences(client: TestClient, ids=("EVID-V413-A", "EVID-V413-B")):
    _role("researcher", "v413-evidence-author")
    for node_id, domain in (("NODE-V413-A", "DOM-001"), ("NODE-V413-B", "DOM-002")):
        response = client.post("/biological-network/nodes", json={
            "node_id": node_id, "label": node_id, "node_type": "process",
            "organism_code": "synthetic", "domain_codes": [domain],
            "description": "Synthetic software test node; not a biological assertion.",
            "synthetic": True,
        })
        assert response.status_code == 201, response.text
    edge = client.post("/biological-network/edges", json={
        "edge_id": "EDGE-V413", "source_node_id": "NODE-V413-A",
        "target_node_id": "NODE-V413-B", "relation_type": "association",
        "evidence_class": "literature", "causal_status": "association_only",
        "source_type": "internal_reference", "source_reference": "SYNTHETIC-V413-EDGE",
        "evidence_note": "Synthetic test relation only.",
    })
    assert edge.status_code == 201, edge.text
    for evidence_id in ids:
        response = client.post("/biological-network/edges/EDGE-V413/evidence", json={
            "evidence_id": evidence_id, "source_type": "internal_reference",
            "source_reference": f"SYNTHETIC-{evidence_id}", "evidence_class": "literature",
            "evidence_direction": "unclear", "evidence_level": "E1",
            "study_design": "observational", "claim_scope": "statistical_association",
            "domain_codes": ["DOM-001", "DOM-002"], "mechanism_codes": ["AGE-07"],
            "study_context": {"context": "synthetic software test only"},
            "limitations": ["No biological inference; synthetic software test."],
        })
        assert response.status_code == 201, response.text


def _register_taxon(client, taxon_id="9606", scientific_name="Homo sapiens"):
    _role("curator", f"curator-taxon-{taxon_id}")
    response = client.post("/biological-identifiers/taxa", json={
        "taxon_id": taxon_id, "scientific_name": scientific_name, "rank": "species",
        "source_release": "synthetic-taxonomy-v1",
        "source_reference": "SYNTHETIC-TAXONOMY-ONLY",
    })
    assert response.status_code in (201, 409), response.text


def _context(context_id, taxon="9606", tissue="TEST:LIVER", cell="TEST:CELL", age=(45, 50), stage="adult"):
    return {
        "context_id": context_id, "taxon_id": taxon, "domain_code": "DOM-001",
        "tissue_label": "Synthetic liver tissue", "tissue_ontology_id": tissue,
        "cell_type_label": "Synthetic cell type", "cell_type_ontology_id": cell,
        "life_stage": stage, "age_min": age[0], "age_max": age[1], "age_unit": "year",
        "study_population": "in_vivo", "temporal_design": "longitudinal",
        "intervention_category": "none", "timepoint_label": "baseline", "timepoint_order": 0,
        "time_from_baseline": 0, "follow_up_duration": 2, "time_unit": "year",
        "sample_size": 50,
    }


def _add_context(client, evidence_id, payload):
    _role("researcher", "v413-context-author")
    response = client.post(f"/biological-network/evidence/{evidence_id}/contexts", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _create_and_accept_mapping(client, mapping_id, kind, source_ns, source_id, target_ns, target_id, taxon=None):
    _role("researcher", f"author-{mapping_id}")
    payload = {
        "mapping_id": mapping_id, "mapping_kind": kind,
        "source_namespace": source_ns, "source_identifier": source_id,
        "source_label": source_id, "target_namespace": target_ns,
        "target_identifier": target_id, "target_label": target_id,
        "mapping_relation": "exact", "taxon_id": taxon,
        "source_reference": "SYNTHETIC-CURATED-MAPPING-TEST",
    }
    response = client.post("/biological-network/context-ontology-mappings", json=payload)
    assert response.status_code == 201, response.text
    assert response.json()["mapping_digest_valid"] is True
    _role("curator", f"reviewer-{mapping_id}")
    review = client.post(f"/biological-network/context-ontology-mappings/{mapping_id}/reviews", json={
        "decision": "accepted", "notes": "Synthetic test cross-reference reviewed independently."
    })
    assert review.status_code == 201, review.text
    return response.json()


def test_mapping_requires_taxon_for_life_stage_and_independent_review(client):
    _register_taxon(client)
    _role("researcher", "mapping-author")
    invalid = client.post("/biological-network/context-ontology-mappings", json={
        "mapping_id": "MAP-LIFE-NO-TAXON", "mapping_kind": "life_stage",
        "source_namespace": "MEDUSA_LIFE_STAGE", "source_identifier": "adult",
        "source_label": "adult", "target_namespace": "TEST_STAGE", "target_identifier": "adult-human",
        "target_label": "adult human", "mapping_relation": "exact",
        "source_reference": "SYNTHETIC-MAPPING",
    })
    assert invalid.status_code == 422
    payload = {
        "mapping_id": "MAP-TISSUE-SELF", "mapping_kind": "tissue",
        "source_namespace": "TEST", "source_identifier": "LIVER", "source_label": "liver",
        "target_namespace": "UBERON", "target_identifier": "0002107", "target_label": "liver",
        "mapping_relation": "exact", "source_reference": "SYNTHETIC-MAPPING",
    }
    created = client.post("/biological-network/context-ontology-mappings", json=payload)
    assert created.status_code == 201, created.text
    assert created.json()["mapping_digest_valid"] is True
    _role("curator", "mapping-author")
    self_review = client.post("/biological-network/context-ontology-mappings/MAP-TISSUE-SELF/reviews", json={
        "decision": "accepted", "notes": "Self-review should be rejected."
    })
    assert self_review.status_code == 409
    _role("curator", "independent-mapping-reviewer")
    accepted = client.post("/biological-network/context-ontology-mappings/MAP-TISSUE-SELF/reviews", json={
        "decision": "accepted", "notes": "Independent synthetic mapping review."
    })
    assert accepted.status_code == 201, accepted.text
    listed = client.get("/biological-network/context-ontology-mappings?mapping_kind=tissue")
    assert listed.status_code == 200
    assert listed.json()["mappings"][0]["review_status"] == "accepted"


def test_latest_rejected_mapping_overrides_previous_acceptance(client):
    _register_taxon(client)
    _create_and_accept_mapping(client, "MAP-LATEST-REVIEW", "tissue", "TEST", "LIVER", "UBERON", "0002107")
    _role("curator", "second-independent-reviewer")
    rejected = client.post("/biological-network/context-ontology-mappings/MAP-LATEST-REVIEW/reviews", json={
        "decision": "rejected", "notes": "Synthetic test rejection supersedes earlier review."
    })
    assert rejected.status_code == 201
    listing = client.get("/biological-network/context-ontology-mappings")
    item = next(x for x in listing.json()["mappings"] if x["mapping_id"] == "MAP-LATEST-REVIEW")
    assert item["review_status"] == "rejected"


def test_cohort_flow_reports_attrition_and_missingness_without_inference(client):
    _setup_evidences(client, ("EVID-V413-FLOW",))
    _role("researcher", "flow-author")
    payload = {
        "flow_id": "FLOW-V413-001", "cohort_code": "COHORT-SYNTHETIC-01",
        "temporal_design": "longitudinal", "screened_n": 120, "eligible_n": 110,
        "enrolled_n": 100, "baseline_n": 96, "followed_up_n": 90,
        "completed_n": 84, "analyzed_n": 80,
        "missingness_by_variable": {"SYN_FEATURE": {"missing_count": 12, "denominator": 96, "reason": "assay_failure"}},
        "missingness_mechanism": "MAR_suspected",
        "missingness_basis": "Study authors described covariate-related missingness in the methods.",
        "denominator_notes": "Aggregate counts only; no participant-level records.",
    }
    created = client.post("/biological-network/evidence/EVID-V413-FLOW/cohort-flow", json=payload)
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["flow_digest_valid"] is True
    assert body["baseline_to_completed_attrition_percent"] == 12.5
    assert body["missingness_by_variable"]["SYN_FEATURE"]["missing_percent"] == 12.5
    assert body["missingness_mechanism_is_reported_or_suspected_not_inferred"] is True
    assert body["stage_attrition"][3]["transition"] == "baseline_to_followed_up"
    assert body["stage_attrition"][3]["attrition_percent"] == 6.25
    assert client.get("/biological-network/evidence/EVID-V413-FLOW/cohort-flow").json()["aggregate_only"] is True


def test_cohort_flow_rejects_inconsistent_counts_and_missingness(client):
    _setup_evidences(client, ("EVID-V413-BADFLOW",))
    _role("researcher", "bad-flow-author")
    payload = {"flow_id": "FLOW-V413-BAD", "cohort_code": "COHORT-BAD",
        "screened_n": 100, "eligible_n": 120,
        "missingness_by_variable": {"X": {"missing_count": 20, "denominator": 10, "reason": "unknown"}}}
    response = client.post("/biological-network/evidence/EVID-V413-BADFLOW/cohort-flow", json=payload)
    assert response.status_code == 422


def test_contextually_comparable_evidence_uses_accepted_ontology_crossrefs(client):
    _setup_evidences(client)
    _register_taxon(client)
    _create_and_accept_mapping(client, "MAP-V413-TISSUE", "tissue", "TEST", "LIVER", "UBERON", "0002107")
    _create_and_accept_mapping(client, "MAP-V413-CELL", "cell_type", "TEST", "HEPATOCYTE", "CL", "0000182")
    _create_and_accept_mapping(client, "MAP-V413-STAGE", "life_stage", "MEDUSA_LIFE_STAGE", "adult", "TEST_STAGE", "adult-human", "9606")
    _add_context(client, "EVID-V413-A", _context("CTX-V413-A", tissue="TEST:LIVER", cell="TEST:HEPATOCYTE"))
    _add_context(client, "EVID-V413-B", _context("CTX-V413-B", tissue="UBERON:0002107", cell="CL:0000182"))
    _role("researcher", "flow-comparison-author")
    for evidence_id, flow_id, baseline, completed, missing in (
        ("EVID-V413-A", "FLOW-V413-COMP-A", 100, 90, 10),
        ("EVID-V413-B", "FLOW-V413-COMP-B", 80, 64, 8),
    ):
        flow = client.post(f"/biological-network/evidence/{evidence_id}/cohort-flow", json={
            "flow_id": flow_id, "cohort_code": flow_id, "baseline_n": baseline,
            "completed_n": completed, "missingness_by_variable": {
                "SYN_FEATURE": {"missing_count": missing, "denominator": baseline, "reason": "not_collected"}
            },
            "missingness_mechanism": "not_reported",
        })
        assert flow.status_code == 201, flow.text
    _role("curator", "comparability-curator")
    report = client.post("/biological-network/cohort-comparability/assessments", json={
        "evidence_ids": ["EVID-V413-A", "EVID-V413-B"]
    })
    assert report.status_code == 201, report.text
    body = report.json()
    assert body["status"] == "contextually_comparable", body["report"]["pairwise_comparisons"][0]["context_comparisons"][0]
    assert body["report"]["pooling_performed"] is False
    assert body["report"]["meta_analysis_performed"] is False
    flow_comparison = body["report"]["pairwise_comparisons"][0]["cohort_flow_comparisons"][0]
    assert flow_comparison["baseline_to_completed_attrition_difference_percentage_points"] == -10.0
    assert flow_comparison["missingness_variable_comparisons"]["SYN_FEATURE"]["difference_percentage_points"] == 0.0
    assert body["report_digest_valid"] is True
    assessment_id = body["assessment_id"]
    read = client.get(f"/biological-network/cohort-comparability/assessments/{assessment_id}")
    assert read.status_code == 200
    assert read.json()["report_digest_valid"] is True


def test_cross_species_contexts_are_partial_not_equivalent_or_poolable(client):
    _setup_evidences(client)
    _register_taxon(client, "9606", "Homo sapiens")
    _register_taxon(client, "10090", "Mus musculus")
    _create_and_accept_mapping(client, "MAP-V413-CROSS-TISSUE", "tissue", "TEST", "LIVER", "UBERON", "0002107")
    _create_and_accept_mapping(client, "MAP-V413-CROSS-CELL", "cell_type", "TEST", "HEPATOCYTE", "CL", "0000182")
    _create_and_accept_mapping(client, "MAP-V413-STAGE-HUMAN", "life_stage", "MEDUSA_LIFE_STAGE", "adult", "TEST_STAGE", "adult-human", "9606")
    _create_and_accept_mapping(client, "MAP-V413-STAGE-MOUSE", "life_stage", "MEDUSA_LIFE_STAGE", "adult", "TEST_STAGE", "adult-mouse", "10090")
    _add_context(client, "EVID-V413-A", _context("CTX-V413-HUMAN", "9606", "TEST:LIVER", "TEST:HEPATOCYTE"))
    _add_context(client, "EVID-V413-B", _context("CTX-V413-MOUSE", "10090", "TEST:LIVER", "TEST:HEPATOCYTE"))
    _role("curator", "cross-species-curator")
    report = client.post("/biological-network/cohort-comparability/assessments", json={
        "evidence_ids": ["EVID-V413-A", "EVID-V413-B"]
    })
    assert report.status_code == 201, report.text
    assert report.json()["status"] == "partially_contextually_comparable"
    pair = report.json()["report"]["pairwise_comparisons"][0]
    assert pair["pooling_allowed"] is False
    assert any("cross_species" in x for x in pair["context_comparisons"][0]["partial_reasons"])


def test_no_contexts_yields_insufficient_comparability(client):
    _setup_evidences(client)
    _role("curator", "insufficient-curator")
    report = client.post("/biological-network/cohort-comparability/assessments", json={
        "evidence_ids": ["EVID-V413-A", "EVID-V413-B"]
    })
    assert report.status_code == 201, report.text
    assert report.json()["status"] == "insufficient_context"


def test_assessment_rejects_duplicate_evidence_ids_and_is_curator_only(client):
    _setup_evidences(client)
    _role("researcher", "not-a-curator")
    denied = client.post("/biological-network/cohort-comparability/assessments", json={
        "evidence_ids": ["EVID-V413-A", "EVID-V413-B"]
    })
    assert denied.status_code == 403
    _role("curator", "duplicate-id-curator")
    duplicate = client.post("/biological-network/cohort-comparability/assessments", json={
        "evidence_ids": ["EVID-V413-A", "EVID-V413-A"]
    })
    assert duplicate.status_code == 422


def test_different_tissue_terms_without_accepted_cross_reference_are_not_comparable(client):
    _setup_evidences(client)
    _register_taxon(client)
    _add_context(client, "EVID-V413-A", _context("CTX-V413-TISSUE-A", tissue="TEST:LIVER"))
    _add_context(client, "EVID-V413-B", _context("CTX-V413-TISSUE-B", tissue="TEST:KIDNEY"))
    _role("curator", "tissue-conflict-curator")
    report = client.post("/biological-network/cohort-comparability/assessments", json={
        "evidence_ids": ["EVID-V413-A", "EVID-V413-B"]
    })
    assert report.status_code == 201, report.text
    assert report.json()["status"] == "contextually_not_comparable"
    assert report.json()["report"]["pooling_performed"] is False


def test_non_exact_ontology_mapping_keeps_comparison_partial(client):
    _setup_evidences(client)
    _register_taxon(client)
    _role("researcher", "mapping-author-nonexact")
    payload = {
        "mapping_id": "MAP-V413-NARROWER", "mapping_kind": "tissue",
        "source_namespace": "TEST", "source_identifier": "LIVER-SUBREGION", "source_label": "liver subregion",
        "target_namespace": "UBERON", "target_identifier": "0002107", "target_label": "liver",
        "mapping_relation": "narrower", "source_reference": "SYNTHETIC-MAPPING-ONLY",
    }
    assert client.post("/biological-network/context-ontology-mappings", json=payload).status_code == 201
    _role("curator", "nonexact-mapping-reviewer")
    assert client.post("/biological-network/context-ontology-mappings/MAP-V413-NARROWER/reviews", json={
        "decision": "accepted", "notes": "Accepted as a broader target cross-reference, not an exact equivalence."
    }).status_code == 201
    _add_context(client, "EVID-V413-A", _context("CTX-V413-NARROW", tissue="TEST:LIVER-SUBREGION"))
    _add_context(client, "EVID-V413-B", _context("CTX-V413-BROAD", tissue="UBERON:0002107"))
    _role("curator", "nonexact-comparability-curator")
    report = client.post("/biological-network/cohort-comparability/assessments", json={
        "evidence_ids": ["EVID-V413-A", "EVID-V413-B"]
    })
    assert report.status_code == 201, report.text
    assert report.json()["status"] == "partially_contextually_comparable"


def test_cohort_flow_rejects_participant_level_fields_and_duplicate_cohort(client):
    _setup_evidences(client, ("EVID-V413-FLOW-DUP",))
    _role("researcher", "flow-guard-author")
    payload = {"flow_id": "FLOW-V413-DUP-1", "cohort_code": "COHORT-DUP",
               "baseline_n": 10, "completed_n": 9}
    first = client.post("/biological-network/evidence/EVID-V413-FLOW-DUP/cohort-flow", json=payload)
    assert first.status_code == 201, first.text
    second = client.post("/biological-network/evidence/EVID-V413-FLOW-DUP/cohort-flow", json={
        **payload, "flow_id": "FLOW-V413-DUP-2"
    })
    assert second.status_code == 409
    with_pii = client.post("/biological-network/evidence/EVID-V413-FLOW-DUP/cohort-flow", json={
        **payload, "flow_id": "FLOW-V413-PII", "participant_id": "PERSON-123"
    })
    assert with_pii.status_code == 422


def test_comparability_missing_evidence_returns_404(client):
    _setup_evidences(client)
    _role("curator", "missing-evidence-curator")
    response = client.post("/biological-network/cohort-comparability/assessments", json={
        "evidence_ids": ["EVID-V413-A", "EVID-DOES-NOT-EXIST"]
    })
    assert response.status_code == 404


def test_life_stage_mapping_database_contract_requires_taxon(client):
    # The API schema and underlying table both enforce taxon scope for life-stage mappings.
    from medusa.domain.models import BiologicalContextOntologyMapping
    # Schema guard is independently inspected here; API guard is tested above.
    assert BiologicalContextOntologyMapping.__table__.c.taxon_id.nullable is True
    constraint = next(c for c in BiologicalContextOntologyMapping.__table__.constraints
                      if c.name == "ck_bioconmap_lifestage_taxon")
    assert "taxon_id IS NOT NULL" in str(constraint.sqltext)
