from medusa.security import Actor, get_current_actor


def test_mechanisms_and_seed_sources_are_available(client):
    mechanisms = client.get("/mechanisms")
    assert mechanisms.status_code == 200
    assert len(mechanisms.json()) == 12

    sources = client.get("/evidence-sources")
    assert sources.status_code == 200
    assert len(sources.json()["items"]) == 7
    assert {"SRC-MCDONALD-2019", "SRC-HALLMARKS-2023"}.issubset(
        {item["source_id"] for item in sources.json()["items"]}
    )


def test_curator_can_register_source_and_researcher_can_create_draft_claim(client):
    client.app.dependency_overrides[get_current_actor] = lambda: Actor("test-curator", "curator")
    source = client.post("/evidence-sources", json={
        "source_id": "SRC-TEST-001",
        "source_type": "article",
        "title": "Synthetic paper used for API validation",
        "authors": "Test Author",
        "publication_year": 2025,
        "doi": "10.5555/medusa.test.001",
    })
    assert source.status_code == 201, source.text

    client.app.dependency_overrides[get_current_actor] = lambda: Actor("test-researcher", "researcher")
    claim = client.post("/evidence-claims", json={
        "claim_id": "CLM-TEST-001",
        "statement": "This is a synthetic claim used only to validate registry behavior.",
        "claim_type": "methodological",
        "evidence_level": "E1",
        "claim_status": "draft",
        "source_id": "SRC-TEST-001",
        "mechanism_code": "AGE-07",
        "domain_id": "DOM-002",
        "species": "synthetic",
        "tissue_or_context": "software test",
        "study_design": "synthetic test fixture",
        "outcome": "No biological outcome; contract validation only.",
        "limitations": ["Synthetic example; not scientific evidence."],
    })
    assert claim.status_code == 201, claim.text
    assert claim.json()["claim_status"] == "draft"


def test_researcher_cannot_register_bibliographic_source(client):
    response = client.post("/evidence-sources", json={
        "source_id": "SRC-DENIED-001",
        "source_type": "article",
        "title": "Should be blocked",
        "doi": "10.5555/medusa.denied.001",
    })
    assert response.status_code == 403


def test_curated_claim_requires_review_fields_and_curator_role(client):
    client.app.dependency_overrides[get_current_actor] = lambda: Actor("test-curator", "curator")
    payload = {
        "claim_id": "CLM-CURATED-001",
        "statement": "A synthetic example of a reviewed scientific statement for schema validation.",
        "claim_type": "association",
        "evidence_level": "E4",
        "claim_status": "curated",
        "source_id": "SRC-HALLMARKS-2023",
        "mechanism_code": "AGE-11",
        "domain_id": "DOM-012",
        "limitations": ["Example only; no new biological assertion."],
        "reviewer_notes": "Reviewed for API contract test only.",
    }
    response = client.post("/evidence-claims", json=payload)
    assert response.status_code == 201, response.text
    assert response.json()["claim_status"] == "curated"


def test_active_human_study_requires_ethics_status(client):
    invalid = client.post("/studies", json={
        "study_id": "STUDY-HUMAN-001",
        "title": "Synthetic protocol validation study",
        "objective": "Verify that human studies must document ethics status before activation.",
        "study_type": "observational",
        "study_status": "active",
        "species": "Homo sapiens",
        "protocol_version": "0.1",
        "ethics_status": "pending",
    })
    assert invalid.status_code == 422

    valid = client.post("/studies", json={
        "study_id": "STUDY-SYN-001",
        "title": "Synthetic computational validation study",
        "objective": "Test study registry behavior with wholly synthetic records.",
        "study_type": "in_silico",
        "study_status": "planned",
        "species": "synthetic",
        "protocol_version": "0.1",
        "ethics_status": "not_applicable",
    })
    assert valid.status_code == 201, valid.text


def test_curated_claim_can_supersede_prior_draft_without_mutation(client):
    draft = client.post("/evidence-claims", json={
        "claim_id": "CLM-VERSION-001",
        "statement": "Draft claim used to test immutable evidence versioning behavior.",
        "claim_type": "methodological",
        "evidence_level": "E1",
        "claim_status": "draft",
        "source_id": "SRC-HALLMARKS-2023",
        "limitations": ["Synthetic software test only."],
    })
    assert draft.status_code == 201, draft.text

    client.app.dependency_overrides[get_current_actor] = lambda: Actor("review-curator", "curator")
    curated = client.post("/evidence-claims", json={
        "claim_id": "CLM-VERSION-002",
        "statement": "Reviewed successor claim used to test immutable evidence versioning behavior.",
        "claim_type": "methodological",
        "evidence_level": "E1",
        "claim_status": "curated",
        "source_id": "SRC-HALLMARKS-2023",
        "supersedes_claim_id": "CLM-VERSION-001",
        "limitations": ["Synthetic software test only."],
        "reviewer_notes": "Reviewed for versioning test only.",
    })
    assert curated.status_code == 201, curated.text
    rows = client.get("/evidence-claims").json()["items"]
    successor = next(row for row in rows if row["claim_id"] == "CLM-VERSION-002")
    assert successor["supersedes_claim_id"] == "CLM-VERSION-001"


def test_outputs_from_failed_run_cannot_be_reused_as_model_inputs(synthetic_setup):
    observed = synthetic_setup.post("/measurements", json={
        "measurement_id": "MEA-SYN-001",
        "subject_id": "SUBJ-SYN-001",
        "dataset_id": "DATASET-SYN-001",
        "domain_id": "DOM-002",
        "variable_code": "SYNTHETIC_FEATURE_01",
        "value": 1.25,
        "unit": "arbitrary_unit",
        "observed_at": "2026-01-01T10:00:00Z",
        "method_id": "METHOD-SYN-001",
        "provenance": "observed",
        "quality_status": "valid",
    })
    assert observed.status_code == 201, observed.text
    model = synthetic_setup.post("/model-versions", json={
        "model_version_id": "MODEL-FAILED-001",
        "model_name": "Synthetic test model",
        "version": "0.1",
        "purpose": "Validate failed-run quarantine behavior",
        "validation_status": "experimental",
        "code_digest": "b" * 64,
    })
    assert model.status_code == 201, model.text
    manifest = {"python": "3.12", "platform": "test", "dependencies": {"numpy": "test"}}
    run = synthetic_setup.post("/model-runs", json={
        "run_id": "RUN-FAILED-001",
        "model_version_id": "MODEL-FAILED-001",
        "dataset_id": "DATASET-SYN-001",
        "environment_manifest": manifest,
        "parameters": {"example": 1},
        "input_measurement_ids": ["MEA-SYN-001"],
    })
    assert run.status_code == 201, run.text
    assert synthetic_setup.post("/model-runs/RUN-FAILED-001/start", json={}).status_code == 200
    output = {
        "measurement_id": "MEA-SYN-FAILED-OUTPUT",
        "subject_id": "SUBJ-SYN-001",
        "dataset_id": "DATASET-SYN-001",
        "domain_id": "DOM-002",
        "variable_code": "SYNTHETIC_FEATURE_01",
        "value": 2.5,
        "unit": "arbitrary_unit",
        "observed_at": "2026-01-01T10:05:00Z",
        "method_id": "METHOD-SYN-001",
        "provenance": "estimated",
        "quality_status": "valid",
        "model_version_id": "MODEL-FAILED-001",
        "model_run_id": "RUN-FAILED-001",
        "parent_measurement_ids": ["MEA-SYN-001"],
    }
    assert synthetic_setup.post("/measurements", json=output).status_code == 201
    failed = synthetic_setup.post("/model-runs/RUN-FAILED-001/fail", json={"failure_code": "TEST_FAILURE"})
    assert failed.status_code == 200, failed.text

    second = synthetic_setup.post("/model-runs", json={
        "run_id": "RUN-FAILED-CONSUMER-001",
        "model_version_id": "MODEL-FAILED-001",
        "dataset_id": "DATASET-SYN-001",
        "environment_manifest": manifest,
        "parameters": {},
        "input_measurement_ids": ["MEA-SYN-FAILED-OUTPUT"],
    })
    assert second.status_code == 422
    assert "did not succeed" in second.text
