from fastapi.testclient import TestClient

import medusa.api.main as main
from medusa.security import Actor, get_current_actor


def _role(role: str, username: str):
    main.app.dependency_overrides[get_current_actor] = lambda: Actor(username, role)


def _setup_evidence(client: TestClient, evidence_id="EVID-V412-001"):
    _role("researcher", "v412-researcher")
    for node_id, domain in (("NODE-V412-A", "DOM-001"), ("NODE-V412-B", "DOM-002")):
        response = client.post("/biological-network/nodes", json={
            "node_id": node_id, "label": node_id, "node_type": "process",
            "organism_code": "synthetic", "domain_codes": [domain],
            "description": "Synthetic software test node; not a biological claim.", "synthetic": True,
        })
        assert response.status_code == 201, response.text
    edge = client.post("/biological-network/edges", json={
        "edge_id": "EDGE-V412-001", "source_node_id": "NODE-V412-A",
        "target_node_id": "NODE-V412-B", "relation_type": "association",
        "evidence_class": "literature", "causal_status": "association_only",
        "source_type": "internal_reference", "source_reference": "SYNTHETIC-V412-EDGE",
        "evidence_note": "Synthetic test relation only.",
    })
    assert edge.status_code == 201, edge.text
    evidence = client.post("/biological-network/edges/EDGE-V412-001/evidence", json={
        "evidence_id": evidence_id, "source_type": "internal_reference",
        "source_reference": f"SYNTHETIC-{evidence_id}", "evidence_class": "literature",
        "evidence_direction": "unclear", "evidence_level": "E1",
        "study_design": "observational", "claim_scope": "statistical_association",
        "domain_codes": ["DOM-001", "DOM-002"], "mechanism_codes": ["AGE-07"],
        "study_context": {"context": "synthetic software test only"},
        "limitations": ["No biological inference; synthetic software test."],
    })
    assert evidence.status_code == 201, evidence.text
    return evidence.json()


def _register_taxon(client, taxon_id="9606", scientific_name="Homo sapiens"):
    _role("curator", "v412-taxonomy-curator")
    response = client.post("/biological-identifiers/taxa", json={
        "taxon_id": taxon_id, "scientific_name": scientific_name, "rank": "species",
        "source_release": "synthetic-test-taxonomy-v1",
        "source_reference": "SYNTHETIC-TAXONOMY-TEST-ONLY",
    })
    assert response.status_code == 201, response.text
    return response.json()


def _context_payload(context_id, order, age, label):
    return {
        "context_id": context_id, "taxon_id": "9606", "domain_code": "DOM-001",
        "tissue_label": "Synthetic tissue context", "tissue_ontology_id": "TEST:TISSUE",
        "cell_type_label": "Synthetic cell type", "cell_type_ontology_id": "TEST:CELL",
        "life_stage": "adult" if age < 50 else "aged", "age_min": age,
        "age_max": age + 1, "age_unit": "year", "study_population": "in_vivo",
        "temporal_design": "longitudinal", "intervention_category": "none", "timepoint_label": label,
        "timepoint_order": order, "time_from_baseline": order * 2,
        "follow_up_duration": 4, "time_unit": "year",
        "study_period_start_year": 2018 + order, "study_period_end_year": 2019 + order,
        "sample_size": 40,
    }


def test_contexts_capture_taxon_tissue_life_stage_and_timepoints(client):
    _setup_evidence(client)
    _register_taxon(client)
    _role("researcher", "v412-context-author")
    for payload in (_context_payload("CTX-V412-T0", 0, 45, "baseline"),
                    _context_payload("CTX-V412-T1", 1, 55, "follow-up")):
        response = client.post("/biological-network/evidence/EVID-V412-001/contexts", json=payload)
        assert response.status_code == 201, response.text
        assert response.json()["context_digest_valid"] is True
        assert response.json()["record_scope"] == "aggregate_study_context_only"
    listed = client.get("/biological-network/evidence/EVID-V412-001/contexts")
    assert listed.status_code == 200
    assert listed.json()["count"] == 2
    assert [x["timepoint_order"] for x in listed.json()["contexts"]] == [0, 1]


def test_stratification_keeps_contexts_separate_and_does_not_sum_sample_sizes(client):
    _setup_evidence(client)
    _register_taxon(client)
    _role("researcher", "v412-context-author")
    for payload in (_context_payload("CTX-V412-S0", 0, 45, "baseline"),
                    _context_payload("CTX-V412-S1", 1, 55, "follow-up")):
        assert client.post("/biological-network/evidence/EVID-V412-001/contexts", json=payload).status_code == 201
    response = client.post("/biological-network/contextual-evidence/stratify", json={
        "mechanism_codes": ["AGE-07"],
        "group_by": ["taxon_id", "domain_code", "tissue_label", "life_stage", "age_unit", "time_unit"],
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["summary"]["context_record_count"] == 2
    assert body["summary"]["distinct_evidence_count"] == 1
    assert body["summary"]["longitudinal_evidence_series_count"] == 1
    assert len(body["strata"]) == 2
    assert body["pooling_performed"] is False
    assert body["statistical_heterogeneity_estimated"] is False
    assert all(x["sample_size_range_not_summed"]["minimum"] == 40 for x in body["strata"])
    assert "not summed" in body["strata"][0]["sample_size_range_not_summed"]["interpretation"]


def test_context_rejects_unknown_taxon_and_inconsistent_domain(client):
    _setup_evidence(client)
    _role("researcher", "v412-context-author")
    bad_taxon = _context_payload("CTX-V412-BAD-TAXON", 0, 44, "baseline")
    bad_taxon["taxon_id"] = "999999999"
    response = client.post("/biological-network/evidence/EVID-V412-001/contexts", json=bad_taxon)
    assert response.status_code == 422
    bad_domain = _context_payload("CTX-V412-BAD-DOMAIN", 0, 44, "baseline")
    bad_domain["domain_code"] = "DOM-003"
    response = client.post("/biological-network/evidence/EVID-V412-001/contexts", json=bad_domain)
    assert response.status_code == 422


def test_context_schema_rejects_individual_identifiers_and_invalid_age_range(client):
    _setup_evidence(client)
    _register_taxon(client)
    _role("researcher", "v412-context-author")
    payload = _context_payload("CTX-V412-PII", 0, 45, "baseline")
    payload["participant_id"] = "PERSON-123"
    assert client.post("/biological-network/evidence/EVID-V412-001/contexts", json=payload).status_code == 422
    payload = _context_payload("CTX-V412-AGE", 0, 45, "baseline")
    payload["age_min"] = 70
    payload["age_max"] = 60
    assert client.post("/biological-network/evidence/EVID-V412-001/contexts", json=payload).status_code == 422


def test_context_assessment_is_curator_only_immutable_and_digest_verified(client):
    _setup_evidence(client)
    _register_taxon(client)
    _role("researcher", "v412-context-author")
    assert client.post("/biological-network/evidence/EVID-V412-001/contexts", json=
        _context_payload("CTX-V412-ASSESS", 0, 45, "baseline")).status_code == 201
    payload = {"evidence_ids": ["EVID-V412-001"], "group_by": ["taxon_id", "life_stage"]}
    _role("researcher", "v412-researcher")
    denied = client.post("/biological-network/contextual-evidence/assessments", json=payload)
    assert denied.status_code == 403
    _role("curator", "v412-curator")
    created = client.post("/biological-network/contextual-evidence/assessments", json=payload)
    assert created.status_code == 201, created.text
    assessment_id = created.json()["assessment_id"]
    read = client.get(f"/biological-network/contextual-evidence/assessments/{assessment_id}")
    assert read.status_code == 200
    assert read.json()["report_digest_valid"] is True
    assert read.json()["immutable"] is True


def test_filters_can_select_taxon_and_mechanism_without_cross_context_pooling(client):
    _setup_evidence(client)
    _register_taxon(client)
    _role("researcher", "v412-context-author")
    assert client.post("/biological-network/evidence/EVID-V412-001/contexts", json=
        _context_payload("CTX-V412-FILTER", 0, 45, "baseline")).status_code == 201
    response = client.post("/biological-network/contextual-evidence/stratify", json={
        "taxon_ids": ["9606"], "mechanism_codes": ["AGE-07"],
        "life_stages": ["adult"], "group_by": ["taxon_id", "study_design", "claim_scope"],
    })
    assert response.status_code == 200, response.text
    assert response.json()["summary"]["context_record_count"] == 1
    assert response.json()["strata"][0]["dimensions"]["claim_scope"] == "statistical_association"


def test_mechanism_map_snapshot_embeds_context_digest_and_timepoint_order(client):
    _setup_evidence(client)
    _register_taxon(client)
    _role("researcher", "v412-context-author")
    for payload in (_context_payload("CTX-V412-MAP0", 0, 45, "baseline"),
                    _context_payload("CTX-V412-MAP1", 1, 55, "follow-up")):
        assert client.post("/biological-network/evidence/EVID-V412-001/contexts", json=payload).status_code == 201
    response = client.get("/biological-network/mechanism-maps?scope_type=mechanism&mechanism_codes=AGE-07")
    assert response.status_code == 200, response.text
    evidence = response.json()["edges"][0]["evidence"][0]
    assert evidence["study_context_count"] == 2
    assert [x["timepoint_order"] for x in evidence["study_contexts"]] == [0, 1]
    assert all(x["context_digest_valid"] for x in evidence["study_contexts"])


def test_contexts_are_included_in_immutable_mechanism_map_snapshot(client):
    _setup_evidence(client)
    _register_taxon(client)
    _role("researcher", "v412-context-author")
    assert client.post("/biological-network/evidence/EVID-V412-001/contexts", json=
        _context_payload("CTX-V412-SNAPSHOT", 0, 45, "baseline")).status_code == 201
    _role("curator", "v412-snapshot-curator")
    response = client.post("/biological-network/mechanism-maps/snapshots", json={
        "scope_type": "mechanism", "mechanism_codes": ["AGE-07"], "limit": 100,
    })
    assert response.status_code == 201, response.text
    snapshot = response.json()["snapshot"]
    evidence = snapshot["edges"][0]["evidence"][0]
    assert evidence["study_context_count"] == 1
    assert evidence["study_contexts"][0]["context_id"] == "CTX-V412-SNAPSHOT"


def test_repeated_cross_sectional_timepoints_are_not_called_longitudinal(client):
    _setup_evidence(client)
    _register_taxon(client)
    _role("researcher", "v412-context-author")
    first = _context_payload("CTX-V412-RCS0", 0, 45, "survey-1")
    second = _context_payload("CTX-V412-RCS1", 1, 55, "survey-2")
    first["temporal_design"] = "repeated_cross_sectional"
    second["temporal_design"] = "repeated_cross_sectional"
    for payload in (first, second):
        assert client.post("/biological-network/evidence/EVID-V412-001/contexts", json=payload).status_code == 201
    response = client.post("/biological-network/contextual-evidence/stratify", json={
        "evidence_ids": ["EVID-V412-001"],
        "group_by": ["temporal_design", "life_stage", "age_unit"],
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["summary"]["ordered_timepoint_sequence_count"] == 1
    assert body["summary"]["longitudinal_evidence_series_count"] == 0
    assert body["longitudinal_series"] == []
    assert body["ordered_timepoint_sequences"][0]["temporal_design"] == "repeated_cross_sectional"


def test_tissue_and_cell_filters_are_applied_and_limit_is_reported(client):
    _setup_evidence(client)
    _register_taxon(client)
    _role("researcher", "v412-context-author")
    for payload in (_context_payload("CTX-V412-LIMIT0", 0, 45, "baseline"),
                    _context_payload("CTX-V412-LIMIT1", 1, 55, "follow-up")):
        assert client.post("/biological-network/evidence/EVID-V412-001/contexts", json=payload).status_code == 201
    response = client.post("/biological-network/contextual-evidence/stratify", json={
        "tissue_query": "Synthetic tissue", "cell_type_query": "Synthetic cell",
        "group_by": ["tissue_label", "cell_type_label"], "limit": 1,
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["summary"]["context_record_count"] == 1
    assert body["summary"]["query_limit_reached"] is True
    assert body["summary"]["scope_may_be_truncated"] is True
    assert body["status"] == "warning"


def test_hypothesis_candidate_digest_includes_contextual_strata(client):
    _setup_evidence(client)
    _register_taxon(client)
    _role("researcher", "v412-context-author")
    assert client.post("/biological-network/evidence/EVID-V412-001/contexts", json=
        _context_payload("CTX-V412-CANDIDATE", 0, 45, "baseline")).status_code == 201
    _role("curator", "v412-independent-reviewer")
    review = client.post("/biological-network/evidence/EVID-V412-001/reviews", json={
        "review_id": "REV-V412-CANDIDATE", "review_decision": "supports",
        "quality_assessment": "moderate", "review_status": "accepted",
        "notes": "Synthetic software review; not a biological assessment.",
    })
    assert review.status_code == 201, review.text
    response = client.post("/biological-network/mechanistic-hypothesis-candidates", json={
        "candidate_id": "CAND-V412-CONTEXT", "edge_id": "EDGE-V412-001",
        "mechanism_code": "AGE-07", "source_domain_code": "DOM-001",
        "target_domain_code": "DOM-002",
        "hypothesis_statement": "Synthetic context-dependent hypothesis retained only for model-design workflow testing.",
        "limitations": ["Synthetic evidence and review; no biological inference is supported."],
    })
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["input_digest_valid"] is True
    assert body["model_execution_status"] == "not_executable"
    evidence_review_context = body["review_context"][0]
    assert evidence_review_context["study_contexts"][0]["context_id"] == "CTX-V412-CANDIDATE"
