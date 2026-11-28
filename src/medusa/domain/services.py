from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from medusa.config import settings
from medusa.domain.catalog import DOMAINS
from medusa.domain.models import (
    AuditEvent, BiologicalDomainModel, Dataset, Measurement, MeasurementLineage,
    MeasurementMethod, ModelVersion, ResearchSubject, VariableDefinition, ModelRun, ModelRunInput, ModelRunOutput,
    StudyVisit, MissingnessRecord,
)
from medusa.domain.schemas import (
    DatasetCreate, MeasurementCreate, MethodCreate, ModelVersionCreate,
    SubjectCreate, VariableCreate, StudyVisitCreate, StudyVisitStatusUpdate, MissingnessRecordCreate,
)


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:16]}"


def seed_domains(db: Session) -> None:
    for domain in DOMAINS:
        existing = db.get(BiologicalDomainModel, domain.id)
        if existing is None:
            db.add(BiologicalDomainModel(
                domain_id=domain.id,
                name=domain.name,
                category=domain.category,
                description=domain.description,
            ))
    db.commit()


def add_audit(
    db: Session,
    *,
    action: str,
    resource_type: str,
    resource_id: str,
    reason: str,
    request_id: str | None = None,
    details: dict | None = None,
    actor_id: str,
) -> None:
    db.add(AuditEvent(
        event_id=new_id("AUD"),
        actor_id=actor_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        request_id=request_id,
        reason=reason,
        details=details or {},
    ))


def create_dataset(db: Session, payload: DatasetCreate, *, actor_id: str, request_id: str | None = None) -> Dataset:
    if db.get(Dataset, payload.dataset_id):
        raise HTTPException(409, "dataset_id already exists")

    if payload.source_type != "synthetic":
        if not settings.allow_non_synthetic_data:
            raise HTTPException(
                403,
                "Non-synthetic datasets are disabled. Do not enable this without "
                "institutional, ethical, legal, and security review.",
            )
        if payload.access_status != "approved" or not payload.authorization_reference:
            raise HTTPException(403, "Non-synthetic dataset lacks an approval reference")

    record = Dataset(**payload.model_dump())
    db.add(record)
    add_audit(
        db, action="dataset.created", resource_type="dataset",
        resource_id=record.dataset_id, reason="Dataset registered",
        request_id=request_id, actor_id=actor_id, details={"source_type": record.source_type},
    )
    db.commit()
    db.refresh(record)
    return record


def create_subject(db: Session, payload: SubjectCreate, *, actor_id: str, request_id: str | None = None) -> ResearchSubject:
    if db.get(ResearchSubject, payload.subject_id):
        raise HTTPException(409, "subject_id already exists")
    dataset = db.get(Dataset, payload.dataset_id)
    if dataset is None:
        raise HTTPException(422, "Unknown dataset_id")
    if dataset.access_status != "approved":
        raise HTTPException(403, "Dataset is not approved for this prototype workflow")
    if dataset.source_type != "synthetic":
        if not settings.allow_non_synthetic_data:
            raise HTTPException(403, "Non-synthetic subject registration is disabled")
        if payload.pseudonymization_method == "synthetic":
            raise HTTPException(422, "Non-synthetic datasets require a documented pseudonymization method")
    elif payload.pseudonymization_method != "synthetic":
        raise HTTPException(422, "Synthetic datasets must use pseudonymization_method='synthetic'")

    record = ResearchSubject(**payload.model_dump())
    db.add(record)
    add_audit(
        db, action="subject.created", resource_type="research_subject",
        resource_id=record.subject_id, reason="Pseudonymous research subject registered",
        request_id=request_id, actor_id=actor_id, details={"dataset_id": record.dataset_id},
    )
    db.commit()
    db.refresh(record)
    return record


def visit_to_dict(record: StudyVisit) -> dict:
    def normalized(value):
        if value is None:
            return None
        return (value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)).isoformat()
    return {
        "visit_id": record.visit_id,
        "subject_id": record.subject_id,
        "dataset_id": record.dataset_id,
        "visit_code": record.visit_code,
        "visit_label": record.visit_label,
        "planned_at": normalized(record.planned_at),
        "window_start_at": normalized(record.window_start_at),
        "window_end_at": normalized(record.window_end_at),
        "actual_at": normalized(record.actual_at),
        "visit_status": record.visit_status,
        "missing_reason": record.missing_reason,
        "protocol_version": record.protocol_version,
        "created_at": normalized(record.created_at),
        "updated_at": normalized(record.updated_at),
    }


def create_study_visit(db: Session, payload: StudyVisitCreate, *, actor_id: str, request_id: str | None = None) -> StudyVisit:
    if db.get(StudyVisit, payload.visit_id):
        raise HTTPException(409, "visit_id already exists")
    subject = db.get(ResearchSubject, payload.subject_id)
    if subject is None:
        raise HTTPException(422, "Unknown subject_id")
    if subject.dataset_id != payload.dataset_id:
        raise HTTPException(422, "subject_id does not belong to dataset_id")
    dataset = db.get(Dataset, payload.dataset_id)
    if dataset is None:
        raise HTTPException(422, "Unknown dataset_id")
    if dataset.source_type != "synthetic":
        raise HTTPException(403, "V3.3.2 visit registry accepts synthetic datasets only")
    if dataset.access_status != "approved":
        raise HTTPException(403, "Dataset is not approved")
    record_data = payload.model_dump()
    record_data["planned_at"] = payload.planned_at.astimezone(timezone.utc)
    record_data["window_start_at"] = payload.window_start_at.astimezone(timezone.utc) if payload.window_start_at else None
    record_data["window_end_at"] = payload.window_end_at.astimezone(timezone.utc) if payload.window_end_at else None
    record_data["actual_at"] = payload.actual_at.astimezone(timezone.utc) if payload.actual_at else None
    record = StudyVisit(**record_data)
    db.add(record)
    add_audit(
        db, action="study_visit.created", resource_type="study_visit", resource_id=record.visit_id,
        reason="Synthetic study visit registered", request_id=request_id, actor_id=actor_id,
        details={"subject_id": record.subject_id, "visit_status": record.visit_status},
    )
    db.commit()
    db.refresh(record)
    return record


def update_study_visit(db: Session, visit_id: str, payload: StudyVisitStatusUpdate, *, actor_id: str, request_id: str | None = None) -> StudyVisit:
    record = db.get(StudyVisit, visit_id)
    if record is None:
        raise HTTPException(404, "Study visit not found")
    if record.visit_status != "planned":
        raise HTTPException(409, "Only planned visits can receive a status transition")
    record.visit_status = payload.visit_status
    record.actual_at = payload.actual_at.astimezone(timezone.utc) if payload.actual_at else None
    record.missing_reason = payload.missing_reason
    add_audit(
        db, action="study_visit.status_changed", resource_type="study_visit", resource_id=record.visit_id,
        reason="Synthetic visit status updated", request_id=request_id, actor_id=actor_id,
        details={"from": "planned", "to": record.visit_status, "missing_reason": record.missing_reason},
    )
    db.commit()
    db.refresh(record)
    return record


def create_missingness_record(db: Session, payload: MissingnessRecordCreate, *, actor_id: str, request_id: str | None = None) -> MissingnessRecord:
    if db.get(MissingnessRecord, payload.missingness_id):
        raise HTTPException(409, "missingness_id already exists")
    visit = db.get(StudyVisit, payload.visit_id)
    if visit is None:
        raise HTTPException(422, "Unknown visit_id")
    if payload.variable_code and db.get(VariableDefinition, payload.variable_code) is None:
        raise HTTPException(422, "Unknown variable_code")
    record = MissingnessRecord(**payload.model_dump(), recorded_by=actor_id)
    db.add(record)
    add_audit(
        db, action="missingness_record.created", resource_type="missingness_record",
        resource_id=record.missingness_id, reason="Controlled missingness reason recorded",
        request_id=request_id, actor_id=actor_id,
        details={"visit_id": record.visit_id, "variable_code": record.variable_code, "missingness_type": record.missingness_type},
    )
    db.commit()
    db.refresh(record)
    return record


def missingness_to_dict(record: MissingnessRecord) -> dict:
    return {
        "missingness_id": record.missingness_id,
        "visit_id": record.visit_id,
        "variable_code": record.variable_code,
        "missingness_type": record.missingness_type,
        "recorded_by": record.recorded_by,
        "recorded_at": record.recorded_at.isoformat(),
    }


def create_method(db: Session, payload: MethodCreate, *, actor_id: str, request_id: str | None = None) -> MeasurementMethod:
    if db.get(MeasurementMethod, payload.method_id):
        raise HTTPException(409, "method_id already exists")
    record = MeasurementMethod(**payload.model_dump())
    db.add(record)
    add_audit(
        db, action="method.created", resource_type="measurement_method",
        resource_id=record.method_id, reason="Measurement method registered",
        request_id=request_id, actor_id=actor_id,
    )
    db.commit()
    db.refresh(record)
    return record


def create_variable(db: Session, payload: VariableCreate, *, actor_id: str, request_id: str | None = None) -> VariableDefinition:
    if db.get(VariableDefinition, payload.variable_code):
        raise HTTPException(409, "variable_code already exists")
    if db.get(BiologicalDomainModel, payload.domain_id) is None:
        raise HTTPException(422, "Unknown domain_id")
    record = VariableDefinition(**payload.model_dump())
    db.add(record)
    add_audit(
        db, action="variable.created", resource_type="variable_definition",
        resource_id=record.variable_code, reason="Variable definition registered",
        request_id=request_id, actor_id=actor_id, details={"domain_id": record.domain_id},
    )
    db.commit()
    db.refresh(record)
    return record


def create_model_version(
    db: Session, payload: ModelVersionCreate, *, actor_id: str, request_id: str | None = None
) -> ModelVersion:
    if db.get(ModelVersion, payload.model_version_id):
        raise HTTPException(409, "model_version_id already exists")
    if payload.training_dataset_id and db.get(Dataset, payload.training_dataset_id) is None:
        raise HTTPException(422, "Unknown training_dataset_id")
    record = ModelVersion(**payload.model_dump())
    db.add(record)
    add_audit(
        db, action="model_version.created", resource_type="model_version",
        resource_id=record.model_version_id, reason="Model version registered",
        request_id=request_id, actor_id=actor_id, details={"validation_status": record.validation_status},
    )
    db.commit()
    db.refresh(record)
    return record


def create_measurement(
    db: Session, payload: MeasurementCreate, *, actor_id: str, request_id: str | None = None
) -> Measurement:
    if db.get(Measurement, payload.measurement_id):
        raise HTTPException(409, "measurement_id already exists")

    subject = db.get(ResearchSubject, payload.subject_id)
    if subject is None:
        raise HTTPException(422, "Unknown subject_id")
    if subject.dataset_id != payload.dataset_id:
        raise HTTPException(422, "subject_id does not belong to dataset_id")

    dataset = db.get(Dataset, payload.dataset_id)
    if dataset is None:
        raise HTTPException(422, "Unknown dataset_id")
    if dataset.access_status != "approved":
        raise HTTPException(403, "Dataset is not approved")
    if dataset.source_type != "synthetic" and not settings.allow_non_synthetic_data:
        raise HTTPException(403, "Non-synthetic measurement registration is disabled")

    if payload.visit_id:
        visit = db.get(StudyVisit, payload.visit_id)
        if visit is None:
            raise HTTPException(422, "Unknown visit_id")
        if visit.subject_id != payload.subject_id or visit.dataset_id != payload.dataset_id:
            raise HTTPException(422, "visit_id must belong to the same subject and dataset")
        if visit.visit_status != "completed" or visit.actual_at is None:
            raise HTTPException(422, "Measurements can only be linked to completed visits")
        visit_day = visit.actual_at.replace(tzinfo=timezone.utc) if visit.actual_at.tzinfo is None else visit.actual_at.astimezone(timezone.utc)
        observed_day = payload.observed_at.astimezone(timezone.utc)
        if visit_day.date() != observed_day.date():
            raise HTTPException(422, "observed_at must fall on the linked visit's UTC calendar date")

    variable = db.get(VariableDefinition, payload.variable_code)
    if variable is None:
        raise HTTPException(422, "Unknown variable_code")
    if variable.domain_id != payload.domain_id:
        raise HTTPException(422, "variable_code does not belong to domain_id")
    if payload.unit not in variable.allowed_units:
        raise HTTPException(422, "unit is not allowed for variable_code")
    if variable.min_value is not None and payload.value < variable.min_value:
        raise HTTPException(422, "value is below protocol-defined variable minimum")
    if variable.max_value is not None and payload.value > variable.max_value:
        raise HTTPException(422, "value is above protocol-defined variable maximum")

    if db.get(MeasurementMethod, payload.method_id) is None:
        raise HTTPException(422, "Unknown method_id")

    if payload.model_version_id and db.get(ModelVersion, payload.model_version_id) is None:
        raise HTTPException(422, "Unknown model_version_id")

    model_run = None
    if payload.provenance in {"estimated", "simulated"}:
        model_run = db.get(ModelRun, payload.model_run_id)
        if model_run is None:
            raise HTTPException(422, "Unknown model_run_id")
        if model_run.run_status != "running":
            raise HTTPException(409, "Model run must be running before outputs can be registered")
        if model_run.model_version_id != payload.model_version_id:
            raise HTTPException(422, "Output model_version_id does not match model run")
        if model_run.dataset_id != payload.dataset_id:
            raise HTTPException(422, "Output dataset_id does not match model run")
        registered_inputs = set(db.scalars(
            select(ModelRunInput.measurement_id).where(ModelRunInput.run_id == model_run.run_id)
        ).all())
        if not set(payload.parent_measurement_ids).issubset(registered_inputs):
            raise HTTPException(422, "Output parents must be registered inputs of the model run")

    parents = []
    for parent_id in payload.parent_measurement_ids:
        parent = db.get(Measurement, parent_id)
        if parent is None:
            raise HTTPException(422, f"Unknown parent_measurement_id: {parent_id}")
        if parent.subject_id != payload.subject_id or parent.dataset_id != payload.dataset_id:
            raise HTTPException(422, "Lineage parents must belong to the same subject and dataset")
        parents.append(parent)

    record_data = payload.model_dump(exclude={"parent_measurement_ids"})
    record_data["observed_at"] = payload.observed_at.astimezone(timezone.utc)
    record = Measurement(**record_data)
    db.add(record)
    db.flush()

    for parent in parents:
        db.add(MeasurementLineage(
            child_measurement_id=record.measurement_id,
            parent_measurement_id=parent.measurement_id,
            transformation_id=payload.transformation_id,
        ))

    if model_run is not None:
        db.add(ModelRunOutput(run_id=model_run.run_id, measurement_id=record.measurement_id))

    add_audit(
        db, action="measurement.created", resource_type="measurement",
        resource_id=record.measurement_id, reason="Measurement registered",
        request_id=request_id, actor_id=actor_id,
        details={
            "subject_id": record.subject_id,
            "domain_id": record.domain_id,
            "provenance": record.provenance,
            "parent_count": len(parents),
        },
    )
    db.commit()
    db.refresh(record)
    return record


def measurement_to_dict(db: Session, record: Measurement) -> dict:
    parents = db.scalars(
        select(MeasurementLineage.parent_measurement_id).where(
            MeasurementLineage.child_measurement_id == record.measurement_id
        )
    ).all()
    producing_run = db.get(ModelRun, record.model_run_id) if record.model_run_id else None
    measurement_method = db.get(MeasurementMethod, record.method_id)
    return {
        "measurement_id": record.measurement_id,
        "subject_id": record.subject_id,
        "dataset_id": record.dataset_id,
        "visit_id": record.visit_id,
        "replicate_group_id": record.replicate_group_id,
        "replicate_type": record.replicate_type,
        "domain_id": record.domain_id,
        "variable_code": record.variable_code,
        "value": record.value,
        "unit": record.unit,
        "observed_at": (
            record.observed_at.replace(tzinfo=timezone.utc)
            if record.observed_at.tzinfo is None
            else record.observed_at.astimezone(timezone.utc)
        ).isoformat(),
        "method_id": record.method_id,
        "method_version": measurement_method.method_version if measurement_method else None,
        "provenance": record.provenance,
        "quality_status": record.quality_status,
        "uncertainty": record.uncertainty,
        "model_version_id": record.model_version_id,
        "model_run_id": record.model_run_id,
        "model_run_status": producing_run.run_status if producing_run else None,
        "transformation_id": record.transformation_id,
        "parent_measurement_ids": list(parents),
        "created_at": record.created_at.isoformat(),
    }
