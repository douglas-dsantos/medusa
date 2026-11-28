from datetime import datetime
import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from medusa.database import Base
from medusa.domain.models import AuditEvent, Measurement
from medusa.domain.schemas import MeasurementCreate, VariableCreate, DatasetCreate


def base_measurement(**overrides):
    value = {
        "measurement_id": "MEA-SYN-001",
        "subject_id": "SUBJ-SYN-001",
        "dataset_id": "DATASET-SYN-001",
        "domain_id": "DOM-002",
        "variable_code": "SYNTHETIC_FEATURE_01",
        "value": 1.0,
        "unit": "arbitrary_unit",
        "observed_at": "2026-01-01T10:00:00Z",
        "method_id": "METHOD-SYN-001",
        "provenance": "observed",
    }
    value.update(overrides)
    return value


def test_naive_datetime_rejected():
    with pytest.raises(ValidationError):
        MeasurementCreate(**base_measurement(observed_at=datetime(2026, 1, 1)))


def test_non_finite_measurement_rejected():
    with pytest.raises(ValidationError):
        MeasurementCreate(**base_measurement(value=float("nan")))


def test_derived_measurement_requires_transformation_and_parent():
    with pytest.raises(ValidationError):
        MeasurementCreate(**base_measurement(provenance="derived"))


def test_estimated_measurement_requires_model_and_parent():
    with pytest.raises(ValidationError):
        MeasurementCreate(**base_measurement(
            provenance="estimated", model_version_id="MODEL-1", parent_measurement_ids=["MEA-0"]
        ))


def test_variable_requires_canonical_unit_in_allowed_units():
    with pytest.raises(ValidationError):
        VariableCreate(
            variable_code="TEST_VAR",
            domain_id="DOM-002",
            display_name="Test variable",
            canonical_unit="mg/L",
            allowed_units=["g/L"],
            context_of_use="Contract test",
        )


def test_approved_non_synthetic_dataset_requires_reference():
    with pytest.raises(ValidationError):
        DatasetCreate(
            dataset_id="DATA-PUB-001",
            name="Public dataset",
            version="1",
            source_type="public_authorized",
            access_status="approved",
        )


def test_audit_events_are_orm_append_only():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(AuditEvent(
            event_id="AUD-1",
            actor_id="test",
            action="test.created",
            resource_type="test",
            resource_id="1",
            reason="Testing append-only behavior",
            details={},
        ))
        session.commit()

        record = session.get(AuditEvent, "AUD-1")
        record.reason = "tampered"
        with pytest.raises(ValueError, match="append-only"):
            session.commit()
        session.rollback()

        record = session.get(AuditEvent, "AUD-1")
        session.delete(record)
        with pytest.raises(ValueError, match="append-only"):
            session.flush()
        session.rollback()
    engine.dispose()



def test_variable_rejects_non_finite_bounds():
    with pytest.raises(ValidationError):
        VariableCreate(
            variable_code="TEST_VAR",
            domain_id="DOM-002",
            display_name="Test variable",
            canonical_unit="mg/L",
            allowed_units=["mg/L"],
            min_value=float("nan"),
            context_of_use="Contract test",
        )



def test_measurement_is_orm_append_only():
    from datetime import datetime, timezone

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(Measurement(
            measurement_id="MEA-SYN-001",
            subject_id="SUBJ-SYN-001",
            dataset_id="DATASET-SYN-001",
            domain_id="DOM-002",
            variable_code="SYNTHETIC_FEATURE_01",
            value=1.0,
            unit="arbitrary_unit",
            observed_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
            method_id="METHOD-SYN-001",
            provenance="observed",
            quality_status="valid",
        ))
        session.commit()
        row = session.get(Measurement, "MEA-SYN-001")
        row.value = 2.0
        with pytest.raises(ValueError, match="append-only"):
            session.flush()
        session.rollback()
        row = session.get(Measurement, "MEA-SYN-001")
        session.delete(row)
        with pytest.raises(ValueError, match="append-only"):
            session.flush()
        session.rollback()
    engine.dispose()


def test_model_run_requires_dependency_manifest_and_rejects_secret_keys():
    from medusa.domain.schemas import ModelRunCreate

    base = {
        "run_id": "RUN-CONTRACT-001",
        "model_version_id": "MODEL-001",
        "dataset_id": "DATASET-SYN-001",
        "parameters": {"alpha": 0.1},
        "environment_manifest": {"python": "3.12", "platform": "test", "dependencies": {"numpy": "2.0"}},
        "input_measurement_ids": ["MEA-SYN-001"],
    }
    ModelRunCreate(**base)

    invalid_env = dict(base)
    invalid_env["environment_manifest"] = {"python": "3.12", "platform": "test"}
    with pytest.raises(ValidationError):
        ModelRunCreate(**invalid_env)

    invalid_secret = dict(base)
    invalid_secret["parameters"] = {"api_key": "do-not-store"}
    with pytest.raises(ValidationError):
        ModelRunCreate(**invalid_secret)
