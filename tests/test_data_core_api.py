from datetime import datetime, timezone


def observed_payload(**overrides):
    data = {
        "measurement_id": "MEA-SYN-001",
        "subject_id": "SUBJ-SYN-001",
        "dataset_id": "DATASET-SYN-001",
        "domain_id": "DOM-002",
        "variable_code": "SYNTHETIC_FEATURE_01",
        "value": 1.25,
        "unit": "arbitrary_unit",
        "observed_at": datetime(2026, 1, 1, tzinfo=timezone.utc).isoformat(),
        "method_id": "METHOD-SYN-001",
        "provenance": "observed",
        "quality_status": "valid",
    }
    data.update(overrides)
    return data


def test_health_and_domain_catalog(client):
    assert client.get("/").json()["version"] == "4.63.0"
    domains = client.get("/domains").json()
    assert len(domains) == 16


def test_register_and_read_observed_measurement(synthetic_setup):
    response = synthetic_setup.post("/measurements", json=observed_payload())
    assert response.status_code == 201, response.text
    record = response.json()["record"]
    assert record["provenance"] == "observed"
    assert record["parent_measurement_ids"] == []

    read = synthetic_setup.get("/measurements/MEA-SYN-001")
    assert read.status_code == 200
    assert read.json()["measurement_id"] == "MEA-SYN-001"


def test_duplicate_measurement_is_rejected(synthetic_setup):
    first = synthetic_setup.post("/measurements", json=observed_payload())
    second = synthetic_setup.post("/measurements", json=observed_payload())
    assert first.status_code == 201
    assert second.status_code == 409


def test_wrong_domain_or_unit_is_rejected(synthetic_setup):
    wrong_domain = synthetic_setup.post(
        "/measurements", json=observed_payload(domain_id="DOM-001")
    )
    assert wrong_domain.status_code == 422

    wrong_unit = synthetic_setup.post(
        "/measurements",
        json=observed_payload(measurement_id="MEA-SYN-002", unit="unknown_unit")
    )
    assert wrong_unit.status_code == 422


def test_derived_measurement_requires_and_records_lineage(synthetic_setup):
    first = synthetic_setup.post("/measurements", json=observed_payload())
    assert first.status_code == 201

    derived = observed_payload(
        measurement_id="MEA-SYN-002",
        value=2.5,
        provenance="derived",
        transformation_id="TRANSFORM-SYN-001",
        parent_measurement_ids=["MEA-SYN-001"],
    )
    response = synthetic_setup.post("/measurements", json=derived)
    assert response.status_code == 201, response.text
    assert response.json()["record"]["parent_measurement_ids"] == ["MEA-SYN-001"]


def test_estimated_requires_registered_model_and_parent(synthetic_setup):
    base = synthetic_setup.post("/measurements", json=observed_payload())
    assert base.status_code == 201

    payload = {
        "model_version_id": "AGE-ENGINE-0.1",
        "model_name": "Synthetic demonstration model",
        "version": "0.1",
        "purpose": "Software testing only",
        "validation_status": "experimental",
        "code_digest": "a" * 64,
    }
    assert synthetic_setup.post("/model-versions", json=payload).status_code == 201

    run = synthetic_setup.post("/model-runs", json={
        "run_id": "RUN-SYN-001",
        "model_version_id": "AGE-ENGINE-0.1",
        "dataset_id": "DATASET-SYN-001",
        "parameters": {"alpha": 0.25},
        "environment_manifest": {"python": "3.12", "platform": "test", "dependencies": {"fastapi": "test"}},
        "random_seed": 42,
        "input_measurement_ids": ["MEA-SYN-001"],
    })
    assert run.status_code == 201, run.text
    assert synthetic_setup.post("/model-runs/RUN-SYN-001/start", json={}).status_code == 200

    estimate = observed_payload(
        measurement_id="MEA-SYN-003",
        value=2.0,
        provenance="estimated",
        model_version_id="AGE-ENGINE-0.1",
        model_run_id="RUN-SYN-001",
        parent_measurement_ids=["MEA-SYN-001"],
    )
    response = synthetic_setup.post("/measurements", json=estimate)
    assert response.status_code == 201, response.text
    assert response.json()["record"]["provenance"] == "estimated"
    completed = synthetic_setup.post("/model-runs/RUN-SYN-001/complete", json={
        "result_summary": {"synthetic_test": True},
        "output_measurement_ids": ["MEA-SYN-003"],
    })
    assert completed.status_code == 200, completed.text
    assert completed.json()["run_status"] == "succeeded"


def test_audit_event_created_without_payload_content(synthetic_setup):
    synthetic_setup.post("/measurements", json=observed_payload())
    from medusa.security import Actor, get_current_actor
    synthetic_setup.app.dependency_overrides[get_current_actor] = lambda: Actor("test-admin", "admin")
    result = synthetic_setup.get(
        "/audit-events", params={"resource_type": "measurement"}
    ).json()
    assert result["total_returned"] == 1
    event = result["items"][0]
    assert event["action"] == "measurement.created"
    assert "value" not in event["details"]


def test_non_synthetic_dataset_blocked_by_default(client):
    response = client.post("/datasets", json={
        "dataset_id": "DATASET-PUB-001",
        "name": "Public dataset not yet enabled",
        "version": "1",
        "source_type": "public_authorized",
        "access_status": "approved",
        "authorization_reference": "DEMO-REFERENCE-ONLY",
    })
    assert response.status_code == 403


def test_subject_identifier_must_be_pseudonymous_format(synthetic_setup):
    response = synthetic_setup.post("/subjects", json={
        "subject_id": "Person Name",
        "dataset_id": "DATASET-SYN-001",
    })
    assert response.status_code == 422


def test_lineage_cannot_cross_subjects(synthetic_setup):
    assert synthetic_setup.post("/measurements", json=observed_payload()).status_code == 201
    assert synthetic_setup.post("/subjects", json={
        "subject_id": "SUBJ-SYN-002",
        "dataset_id": "DATASET-SYN-001",
    }).status_code == 201

    child = observed_payload(
        measurement_id="MEA-SYN-002",
        subject_id="SUBJ-SYN-002",
        provenance="derived",
        transformation_id="TRANSFORM-SYN-001",
        parent_measurement_ids=["MEA-SYN-001"],
    )
    response = synthetic_setup.post("/measurements", json=child)
    assert response.status_code == 422


def test_visit_registry_status_missingness_and_measurement_linkage(synthetic_setup):
    planned = synthetic_setup.post("/visits", json={
        "visit_id": "VISIT-SYN-001",
        "subject_id": "SUBJ-SYN-001",
        "dataset_id": "DATASET-SYN-001",
        "visit_code": "V0",
        "visit_label": "Baseline synthetic visit",
        "planned_at": "2026-01-01T10:00:00+00:00",
        "window_start_at": "2026-01-01T09:00:00+00:00",
        "window_end_at": "2026-01-01T11:00:00+00:00",
    })
    assert planned.status_code == 201, planned.text
    assert planned.json()["visit"]["visit_status"] == "planned"

    updated = synthetic_setup.patch("/visits/VISIT-SYN-001/status", json={
        "visit_status": "completed",
        "actual_at": "2026-01-01T10:15:00+00:00",
    })
    assert updated.status_code == 200, updated.text
    assert updated.json()["visit"]["visit_status"] == "completed"

    missingness = synthetic_setup.post("/missingness-records", json={
        "missingness_id": "MISS-SYN-001",
        "visit_id": "VISIT-SYN-001",
        "variable_code": "SYNTHETIC_FEATURE_01",
        "missingness_type": "assay_failure",
    })
    assert missingness.status_code == 201, missingness.text

    linked = synthetic_setup.post("/measurements", json=observed_payload(
        measurement_id="MEA-SYN-VISIT-001",
        visit_id="VISIT-SYN-001",
        replicate_group_id="TECH-GROUP-A",
        replicate_type="technical",
    ))
    assert linked.status_code == 201, linked.text
    assert linked.json()["record"]["visit_id"] == "VISIT-SYN-001"
    assert linked.json()["record"]["replicate_type"] == "technical"

    items = synthetic_setup.get("/visits?subject_id=SUBJ-SYN-001").json()["items"]
    assert len(items) == 1
    missing_items = synthetic_setup.get("/missingness-records?visit_id=VISIT-SYN-001").json()["items"]
    assert missing_items[0]["missingness_type"] == "assay_failure"


def test_measurement_cannot_link_to_planned_or_mismatched_visit(synthetic_setup):
    response = synthetic_setup.post("/visits", json={
        "visit_id": "VISIT-SYN-PLAN",
        "subject_id": "SUBJ-SYN-001",
        "dataset_id": "DATASET-SYN-001",
        "visit_code": "V1",
        "visit_label": "Planned follow-up",
        "planned_at": "2026-02-01T10:00:00+00:00",
    })
    assert response.status_code == 201
    measurement = synthetic_setup.post("/measurements", json=observed_payload(
        measurement_id="MEA-SYN-PLANNED",
        observed_at="2026-02-01T10:00:00+00:00",
        visit_id="VISIT-SYN-PLAN",
    ))
    assert measurement.status_code == 422
    assert "completed visits" in measurement.text


def test_visit_registry_is_synthetic_only(client):
    response = client.post("/datasets", json={
        "dataset_id": "DATASET-VISIT-PUBLIC", "name": "External", "version": "1",
        "source_type": "public_authorized", "access_status": "approved",
        "authorization_reference": "AUTHORIZED-FIXTURE",
    })
    assert response.status_code == 403


def test_measurement_method_version_is_registered_and_returned(synthetic_setup):
    response = synthetic_setup.post("/methods", json={
        "method_id": "METHOD-SYN-VERSIONED",
        "name": "Synthetic assay fixture",
        "method_type": "software_fixture",
        "method_version": "2.1.0",
    })
    assert response.status_code == 201, response.text
    assert response.json()["method_version"] == "2.1.0"
