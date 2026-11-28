from __future__ import annotations

from fastapi.testclient import TestClient

import medusa.api.main as main
from medusa.domain.models import BiologicalDataClassification
from medusa.security import Actor, get_current_actor


def _role(role: str, username: str | None = None):
    main.app.dependency_overrides[get_current_actor] = lambda: Actor(username or f"test-{role}", role)


def test_empty_governance_assessment_is_insufficient_data(client: TestClient):
    summary = client.get("/governance/summary")
    assert summary.status_code == 200, summary.text
    assert summary.json()["status"] == "insufficient_data"

    _role("curator")
    created = client.post("/governance/assessments")
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["status"] == "insufficient_data"
    fetched = client.get(f"/governance/assessments/{body['assessment_id']}")
    assert fetched.status_code == 200
    assert fetched.json()["report_digest_valid"] is True
    assert fetched.json()["immutable"] is True


def test_contract_is_versioned_digest_bound_and_admin_activation_only(client: TestClient):
    _role("curator")
    draft_payload = {
        "contract_id": "CONTRACT-DATASET-001",
        "resource_type": "dataset",
        "contract_version": "1.0.0",
        "status": "draft",
        "required_fields": ["dataset_id", "source_type", "access_status"],
        "field_types": {"dataset_id": "string", "source_type": "string", "access_status": "string"},
        "classification_allowlist": ["synthetic", "public_authorized", "restricted_pseudonymized"],
        "provenance_required": True,
        "description": "Dataset registry contract for governance tests.",
    }
    created = client.post("/governance/data-contracts", json=draft_payload)
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["contract_digest_valid"] is True
    assert body["status"] == "draft"
    assert len(body["contract_digest"]) == 64

    fetched = client.get(f"/governance/data-contracts/{body['contract_id']}")
    assert fetched.status_code == 200
    assert fetched.json()["contract_digest_valid"] is True

    duplicate = client.post("/governance/data-contracts", json=draft_payload)
    assert duplicate.status_code == 409

    active_payload = {**draft_payload, "contract_id": "CONTRACT-DATASET-002", "contract_version": "1.1.0", "status": "active", "supersedes_contract_id": "CONTRACT-DATASET-001"}
    forbidden = client.post("/governance/data-contracts", json=active_payload)
    assert forbidden.status_code == 403

    _role("admin")
    activated = client.post("/governance/data-contracts", json=active_payload)
    assert activated.status_code == 201, activated.text
    assert activated.json()["status"] == "active"

    listed = client.get("/governance/data-contracts?resource_type=dataset")
    assert listed.status_code == 200
    assert listed.json()["count"] == 2


def test_contract_schema_rejects_required_field_without_type(client: TestClient):
    _role("curator")
    response = client.post("/governance/data-contracts", json={
        "contract_id": "CONTRACT-BAD-001", "resource_type": "dataset", "contract_version": "1.0.0",
        "required_fields": ["dataset_id"], "field_types": {},
    })
    assert response.status_code == 422


def test_dataset_classification_attestation_and_readiness(client: TestClient, synthetic_setup: TestClient):
    _role("curator")
    response = client.post("/governance/classifications", json={
        "classification_id": "CLASS-DATASET-SYN-001", "resource_type": "dataset",
        "resource_id": "DATASET-SYN-001", "classification": "synthetic", "access_status": "approved",
        "basis": "synthetic_generation", "rationale": "Generated only for software contract testing.",
        "terms_reviewed": False,
    })
    assert response.status_code == 201, response.text
    assert response.json()["immutable"] is True

    fetched = client.get("/governance/classifications?resource_type=dataset&resource_id=DATASET-SYN-001")
    assert fetched.status_code == 200
    assert fetched.json()["count"] == 1

    summary = client.get("/governance/summary")
    assert summary.status_code == 200
    checks = {row["check"]: row for row in summary.json()["checks"]}
    assert checks["dataset_classification_coverage"]["status"] == "pass"
    assert checks["active_data_contract_coverage"]["status"] == "warning"
    assert summary.json()["status"] == "warning"


def test_public_authorized_requires_license_and_terms_review(client: TestClient, synthetic_setup: TestClient):
    _role("curator")
    response = client.post("/governance/classifications", json={
        "classification_id": "CLASS-PUBLIC-BAD", "resource_type": "dataset",
        "resource_id": "DATASET-SYN-001", "classification": "public_authorized", "access_status": "approved",
        "basis": "curator_review", "rationale": "Attempt without source terms.",
        "terms_reviewed": False,
    })
    assert response.status_code == 422


def test_restricted_pseudonymized_requires_authorization_and_governance_refs():
    from medusa.domain.schemas import BiologicalDataClassificationCreate
    from pydantic import ValidationError

    try:
        BiologicalDataClassificationCreate(
            classification_id="CLASS-RESTRICTED-001", resource_type="dataset", resource_id="D1",
            classification="restricted_pseudonymized", access_status="approved", basis="review",
            rationale="Missing governance references.",
        )
    except ValidationError:
        pass
    else:
        raise AssertionError("Restricted approved classification must require authorization/governance references")


def test_classification_requires_existing_resource_and_supersedes_same_resource(client: TestClient, synthetic_setup: TestClient):
    _role("curator")
    missing = client.post("/governance/classifications", json={
        "classification_id": "CLASS-MISSING-001", "resource_type": "dataset", "resource_id": "DOES-NOT-EXIST",
        "classification": "synthetic", "basis": "test", "rationale": "Missing target.",
    })
    assert missing.status_code == 404

    first = client.post("/governance/classifications", json={
        "classification_id": "CLASS-SUPERSEDE-001", "resource_type": "dataset", "resource_id": "DATASET-SYN-001",
        "classification": "synthetic", "access_status": "approved", "basis": "synthetic_generation",
        "rationale": "Initial classification.",
    })
    assert first.status_code == 201, first.text
    second = client.post("/governance/classifications", json={
        "classification_id": "CLASS-SUPERSEDE-002", "resource_type": "dataset", "resource_id": "DATASET-SYN-001",
        "classification": "synthetic", "access_status": "denied", "basis": "review_update",
        "rationale": "Newer denial attestation.", "supersedes_classification_id": "CLASS-SUPERSEDE-001",
    })
    assert second.status_code == 201, second.text
    wrong_target = client.post("/governance/classifications", json={
        "classification_id": "CLASS-SUPERSEDE-003", "resource_type": "dataset", "resource_id": "DATASET-SYN-001",
        "classification": "synthetic", "access_status": "denied", "basis": "review_update",
        "rationale": "Invalid supersedes link.", "supersedes_classification_id": "CLASS-MISSING-001",
    })
    assert wrong_target.status_code == 422
    summary = client.get("/governance/summary")
    assert summary.status_code == 200
    assert summary.json()["status"] == "fail"


def test_governance_endpoints_enforce_roles(client: TestClient):
    researcher = client.post("/governance/data-contracts", json={
        "contract_id": "CONTRACT-RESEARCHER-001", "resource_type": "dataset", "contract_version": "1.0.0",
    })
    assert researcher.status_code == 403
    assert client.get("/governance/summary").status_code == 200
    assert client.post("/governance/assessments").status_code == 403


def test_active_contract_must_be_replaced_by_new_current_version(client: TestClient, synthetic_setup: TestClient):
    base = {
        "resource_type": "dataset", "required_fields": ["dataset_id"],
        "field_types": {"dataset_id": "string"}, "classification_allowlist": ["synthetic"],
    }
    _role("admin")
    first = client.post("/governance/data-contracts", json={
        **base, "contract_id": "CONTRACT-CURRENT-001", "contract_version": "1.0.0", "status": "active",
    })
    assert first.status_code == 201, first.text
    _role("curator")
    successor_draft = client.post("/governance/data-contracts", json={
        **base, "contract_id": "CONTRACT-CURRENT-002", "contract_version": "1.1.0", "status": "draft",
        "supersedes_contract_id": "CONTRACT-CURRENT-001",
    })
    assert successor_draft.status_code == 201, successor_draft.text
    summary = client.get("/governance/summary")
    checks = {row["check"]: row for row in summary.json()["checks"]}
    assert checks["active_data_contract_coverage"]["status"] == "warning"


def test_dataset_classification_mismatch_is_a_governance_failure(client: TestClient, synthetic_setup: TestClient):
    _role("curator")
    created = client.post("/governance/classifications", json={
        "classification_id": "CLASS-MISMATCH-001", "resource_type": "dataset", "resource_id": "DATASET-SYN-001",
        "classification": "public_authorized", "access_status": "pending", "basis": "unverified_source",
        "rationale": "Intentional test mismatch against the dataset source_type.",
    })
    assert created.status_code == 201, created.text
    summary = client.get("/governance/summary")
    checks = {row["check"]: row for row in summary.json()["checks"]}
    assert checks["dataset_classification_coverage"]["status"] == "fail"
    assert summary.json()["status"] == "fail"


def test_external_snapshot_digest_mismatch_is_detected(client: TestClient):
    from medusa.domain.models import BiologicalExternalReferenceFetch
    from sqlalchemy.orm import Session
    from medusa.database import get_session

    generator = main.app.dependency_overrides[get_session]()
    db: Session = next(generator)
    try:
        db.add(BiologicalExternalReferenceFetch(
            fetch_id="FETCH-GOV-MISMATCH-001", source_catalog="hgnc", query_type="symbol",
            query_value="SYNTHETIC1", requested_uri="https://example.invalid/hgnc/SYNTHETIC1",
            request_digest="a" * 64, fetch_status="success", http_status=200,
            source_release="test-release", response_count=1, response_digest="b" * 64,
            response_json={"symbol": "SYNTHETIC1"}, requested_by="test-researcher",
        ))
        db.commit()
    finally:
        generator.close()

    summary = client.get("/governance/summary")
    assert summary.status_code == 200
    assert summary.json()["status"] == "fail"
    _role("curator")
    assessed = client.post("/governance/assessments")
    assert assessed.status_code == 201, assessed.text
    checks = {row["check"]: row for row in assessed.json()["report"]["checks"]}
    assert checks["external_snapshot_digest_consistency"]["status"] == "fail"
    assert "FETCH-GOV-MISMATCH-001" in checks["external_snapshot_digest_consistency"]["details"]["mismatch_fetch_ids"]


def test_active_dataset_contract_is_checked_against_actual_fields_and_classification(client: TestClient, synthetic_setup: TestClient):
    _role("admin")
    contract = client.post("/governance/data-contracts", json={
        "contract_id": "CONTRACT-DATASET-CONFORM-001", "resource_type": "dataset",
        "contract_version": "1.0.0", "status": "active",
        "required_fields": ["dataset_id", "name", "version", "source_type", "access_status"],
        "field_types": {"dataset_id": "string", "name": "string", "version": "string", "source_type": "string", "access_status": "string"},
        "classification_allowlist": ["public_authorized"], "provenance_required": False,
    })
    assert contract.status_code == 201, contract.text

    _role("curator")
    classification = client.post("/governance/classifications", json={
        "classification_id": "CLASS-DATASET-CONFORM-001", "resource_type": "dataset",
        "resource_id": "DATASET-SYN-001", "classification": "synthetic", "access_status": "approved",
        "basis": "synthetic_generation", "rationale": "Dataset generated only for testing.",
    })
    assert classification.status_code == 201, classification.text

    assessed = client.post("/governance/assessments")
    assert assessed.status_code == 201, assessed.text
    checks = {row["check"]: row for row in assessed.json()["report"]["checks"]}
    assert checks["active_data_contract_coverage"]["status"] == "pass"
    assert checks["data_contract_conformance"]["status"] == "fail"
    dataset_contract_result = next(x for x in checks["data_contract_conformance"]["details"] if x["resource_type"] == "dataset")
    assert dataset_contract_result["classification_allowlist_violations"] == ["DATASET-SYN-001"]


def test_active_contract_can_require_explicit_classification_attestations(client: TestClient, synthetic_setup: TestClient):
    _role("admin")
    contract = client.post("/governance/data-contracts", json={
        "contract_id": "CONTRACT-CLASSIFICATION-REQUIRED-001", "resource_type": "dataset",
        "contract_version": "1.0.0", "status": "active",
        "required_fields": ["dataset_id", "source_type"],
        "field_types": {"dataset_id": "string", "source_type": "string"},
        "classification_allowlist": ["synthetic"], "provenance_required": False,
    })
    assert contract.status_code == 201, contract.text
    _role("curator")
    report = client.post("/governance/assessments")
    assert report.status_code == 201, report.text
    checks = {row["check"]: row for row in report.json()["report"]["checks"]}
    dataset_conformance = next(row for row in checks["data_contract_conformance"]["details"] if row["resource_type"] == "dataset")
    assert dataset_conformance["status"] == "fail"
    assert dataset_conformance["classification_attestations_missing"] == ["DATASET-SYN-001"]
