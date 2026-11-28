from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from medusa.domain.models import (
    AuditEvent, BiologicalDomainModel, Dataset, EvidenceClaim, EvidenceSource,
    MechanismModel, Measurement, ModelRun, ModelRunEvent, ModelRunInput,
    ModelRunOutput, ModelVersion, ResearchStudy,
)
from medusa.domain.research_catalog import MECHANISMS
from medusa.domain.schemas import (
    EvidenceClaimCreate, EvidenceSourceCreate, ModelRunComplete,
    ModelRunCreate, ModelRunFail, StudyCreate,
)
from medusa.domain.services import add_audit, new_id

HALLMARKS_REFERENCE = "López-Otín et al., Cell (2023), DOI: 10.1016/j.cell.2022.11.001"

CORE_SOURCES = (
    {
        "source_id": "SRC-MCDONALD-2019", "source_type": "book",
        "title": "Biology of Aging", "authors": "Roger B. McDonald",
        "publication_year": 2019, "publisher": "CRC Press / Taylor & Francis",
        "isbn": "9780367141608", "edition_or_version": "2nd edition",
    },
    {
        "source_id": "SRC-GUYTON-2026", "source_type": "book",
        "title": "Guyton and Hall Textbook of Medical Physiology", "authors": "John E. Hall; Michael E. Hall",
        "publication_year": 2026, "publisher": "Elsevier",
        "isbn": "9780443111013", "edition_or_version": "15th edition",
    },
    {
        "source_id": "SRC-LEHNINGER-2021", "source_type": "book",
        "title": "Lehninger Principles of Biochemistry", "authors": "David L. Nelson; Michael M. Cox; Aaron A. Hoskins",
        "publication_year": 2021, "publisher": "Macmillan Learning",
        "isbn": "9781319322342", "edition_or_version": "8th edition",
    },
    {
        "source_id": "SRC-ALBERTS-2022", "source_type": "book",
        "title": "Molecular Biology of the Cell", "authors": "Bruce Alberts et al.",
        "publication_year": 2022, "publisher": "W. W. Norton & Company",
        "isbn": "9780393884821", "edition_or_version": "7th edition",
    },
    {
        "source_id": "SRC-ATALA-2019", "source_type": "book",
        "title": "Principles of Regenerative Medicine", "authors": "Anthony Atala; Robert Lanza; Antonios G. Mikos; Robert Nerem (editors)",
        "publication_year": 2019, "publisher": "Academic Press / Elsevier",
        "isbn": "9780128098806", "edition_or_version": "3rd edition",
    },
    {
        "source_id": "SRC-KLIPP-2009", "source_type": "book",
        "title": "Systems Biology: A Textbook", "authors": "Edda Klipp; Wolfram Liebermeister; Christoph Wierling; Axel Kowald; Hans Lehrach; Ralf Herwig",
        "publication_year": 2009, "publisher": "Wiley-VCH",
        "isbn": "9783527318742", "edition_or_version": "Textbook edition visible in supplied scan",
    },
    {
        "source_id": "SRC-HALLMARKS-2023", "source_type": "article",
        "title": "Hallmarks of Aging: An Expanding Universe", "authors": "Carlos López-Otín et al.",
        "publication_year": 2023, "publication": "Cell",
        "doi": "10.1016/j.cell.2022.11.001",
    },
)


def seed_core_sources(db: Session) -> None:
    for item in CORE_SOURCES:
        if db.get(EvidenceSource, item["source_id"]) is None:
            db.add(EvidenceSource(**item, created_by="medusa-system-seed"))
    db.commit()



def seed_mechanisms(db: Session) -> None:
    for mechanism in MECHANISMS:
        if db.get(MechanismModel, mechanism.code) is None:
            db.add(MechanismModel(
                mechanism_code=mechanism.code,
                name=mechanism.name,
                description=mechanism.description,
                taxonomy_reference=HALLMARKS_REFERENCE,
                taxonomy_version="Hallmarks 2023",
            ))
    db.commit()


def create_study(
    db: Session, payload: StudyCreate, *, actor_id: str, request_id: str | None = None
) -> ResearchStudy:
    if db.get(ResearchStudy, payload.study_id):
        raise HTTPException(409, "study_id already exists")
    if payload.dataset_id:
        dataset = db.get(Dataset, payload.dataset_id)
        if dataset is None:
            raise HTTPException(422, "Unknown dataset_id")
        if dataset.access_status != "approved":
            raise HTTPException(403, "Study dataset is not approved")
        if dataset.source_type != "synthetic":
            raise HTTPException(403, "This release only permits synthetic datasets in study workflows")
    if payload.study_type in {"interventional", "preclinical"} and payload.study_status == "active":
        if payload.ethics_status not in {"approved", "documented_not_required"}:
            raise HTTPException(422, "Active interventional/preclinical studies require documented oversight status")
    record = ResearchStudy(**payload.model_dump(), created_by=actor_id)
    db.add(record)
    add_audit(
        db, action="study.created", resource_type="research_study",
        resource_id=record.study_id, reason="Research study registered",
        request_id=request_id, actor_id=actor_id,
        details={"study_type": record.study_type, "species": record.species},
    )
    db.commit()
    db.refresh(record)
    return record


def create_evidence_source(
    db: Session, payload: EvidenceSourceCreate, *, actor_id: str, request_id: str | None = None
) -> EvidenceSource:
    if db.get(EvidenceSource, payload.source_id):
        raise HTTPException(409, "source_id already exists")
    for field, value in (("doi", payload.doi), ("pmid", payload.pmid), ("isbn", payload.isbn)):
        if value:
            existing = db.scalar(select(EvidenceSource).where(getattr(EvidenceSource, field) == value))
            if existing:
                raise HTTPException(409, f"{field} is already registered as {existing.source_id}")
    record = EvidenceSource(**payload.model_dump(), created_by=actor_id)
    db.add(record)
    add_audit(
        db, action="evidence_source.created", resource_type="evidence_source",
        resource_id=record.source_id, reason="Bibliographic source registered",
        request_id=request_id, actor_id=actor_id,
        details={"source_type": record.source_type, "publication_year": record.publication_year},
    )
    db.commit()
    db.refresh(record)
    return record


def create_evidence_claim(
    db: Session, payload: EvidenceClaimCreate, *, actor_id: str,
    actor_role: str, request_id: str | None = None
) -> EvidenceClaim:
    if db.get(EvidenceClaim, payload.claim_id):
        raise HTTPException(409, "claim_id already exists")
    if db.get(EvidenceSource, payload.source_id) is None:
        raise HTTPException(422, "Unknown source_id")
    if payload.supersedes_claim_id:
        predecessor = db.get(EvidenceClaim, payload.supersedes_claim_id)
        if predecessor is None:
            raise HTTPException(422, "Unknown supersedes_claim_id")
        if predecessor.claim_id == payload.claim_id:
            raise HTTPException(422, "An evidence claim cannot supersede itself")
    if payload.study_id and db.get(ResearchStudy, payload.study_id) is None:
        raise HTTPException(422, "Unknown study_id")
    if payload.mechanism_code and db.get(MechanismModel, payload.mechanism_code) is None:
        raise HTTPException(422, "Unknown mechanism_code")
    if payload.domain_id and db.get(BiologicalDomainModel, payload.domain_id) is None:
        raise HTTPException(422, "Unknown domain_id")
    if payload.claim_status == "curated":
        if actor_role not in {"curator", "admin"}:
            raise HTTPException(403, "Only curators/admins can publish curated claims")
        if payload.evidence_level == "E0" or not payload.reviewer_notes:
            raise HTTPException(422, "Curated claims require a non-E0 evidence level and reviewer_notes")
    record = EvidenceClaim(**payload.model_dump(), created_by=actor_id, reviewed_by=(actor_id if payload.claim_status == "curated" else None))
    db.add(record)
    add_audit(
        db, action="evidence_claim.created", resource_type="evidence_claim",
        resource_id=record.claim_id, reason="Evidence claim registered",
        request_id=request_id, actor_id=actor_id,
        details={"evidence_level": record.evidence_level, "claim_status": record.claim_status},
    )
    db.commit()
    db.refresh(record)
    return record


def _run_event(db: Session, run: ModelRun, event_type: str, actor_id: str, details: dict | None = None) -> None:
    db.add(ModelRunEvent(
        event_id=new_id("MRE"), run_id=run.run_id, event_type=event_type,
        actor_id=actor_id, details=details or {},
    ))


def create_model_run(
    db: Session, payload: ModelRunCreate, *, actor_id: str, request_id: str | None = None
) -> ModelRun:
    if db.get(ModelRun, payload.run_id):
        raise HTTPException(409, "run_id already exists")
    model = db.get(ModelVersion, payload.model_version_id)
    if model is None:
        raise HTTPException(422, "Unknown model_version_id")
    if model.validation_status == "retired":
        raise HTTPException(409, "Retired model versions cannot be executed")
    if not model.code_digest:
        raise HTTPException(422, "ModelVersion must have code_digest before a reproducible run can be registered")
    dataset = db.get(Dataset, payload.dataset_id)
    if dataset is None or dataset.access_status != "approved":
        raise HTTPException(422, "Model run requires an existing approved dataset")
    if dataset.source_type != "synthetic":
        raise HTTPException(403, "This release only permits synthetic data for model runs")
    if payload.study_id:
        study = db.get(ResearchStudy, payload.study_id)
        if study is None:
            raise HTTPException(422, "Unknown study_id")
        if study.dataset_id and study.dataset_id != payload.dataset_id:
            raise HTTPException(422, "Model run dataset does not match study dataset")
    inputs: list[Measurement] = []
    for measurement_id in payload.input_measurement_ids:
        item = db.get(Measurement, measurement_id)
        if item is None:
            raise HTTPException(422, f"Unknown input measurement: {measurement_id}")
        if item.dataset_id != payload.dataset_id:
            raise HTTPException(422, "All model inputs must belong to the run dataset")
        if item.quality_status != "valid":
            raise HTTPException(422, f"Input measurement {measurement_id} is not marked valid")
        if item.model_run_id:
            producing_run = db.get(ModelRun, item.model_run_id)
            if producing_run is None or producing_run.run_status != "succeeded":
                raise HTTPException(422, f"Input measurement {measurement_id} comes from a run that did not succeed")
        inputs.append(item)
    canonical_parameters = json.dumps(payload.parameters, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    parameters_digest = hashlib.sha256(canonical_parameters.encode("utf-8")).hexdigest()
    record = ModelRun(
        run_id=payload.run_id,
        model_version_id=payload.model_version_id,
        study_id=payload.study_id,
        dataset_id=payload.dataset_id,
        run_status="queued",
        parameters=payload.parameters,
        parameters_digest=parameters_digest,
        environment_manifest=payload.environment_manifest,
        random_seed=payload.random_seed,
        code_digest=model.code_digest,
        requested_by=actor_id,
    )
    db.add(record)
    db.flush()
    for item in inputs:
        db.add(ModelRunInput(run_id=record.run_id, measurement_id=item.measurement_id))
    _run_event(db, record, "queued", actor_id, {"input_count": len(inputs), "parameters_digest": parameters_digest})
    add_audit(
        db, action="model_run.queued", resource_type="model_run", resource_id=record.run_id,
        reason="Reproducible model run registered", request_id=request_id, actor_id=actor_id,
        details={"model_version_id": record.model_version_id, "input_count": len(inputs)},
    )
    db.commit()
    db.refresh(record)
    return record


def start_model_run(db: Session, run_id: str, *, actor_id: str, request_id: str | None = None) -> ModelRun:
    run = db.get(ModelRun, run_id)
    if run is None:
        raise HTTPException(404, "Model run not found")
    if run.run_status != "queued":
        raise HTTPException(409, f"Cannot start model run in state {run.run_status}")
    run.run_status = "running"
    run.started_at = datetime.now(timezone.utc)
    _run_event(db, run, "started", actor_id)
    add_audit(db, action="model_run.started", resource_type="model_run", resource_id=run_id,
              reason="Model run started", request_id=request_id, actor_id=actor_id)
    db.commit()
    db.refresh(run)
    return run


def complete_model_run(
    db: Session, run_id: str, payload: ModelRunComplete, *, actor_id: str, request_id: str | None = None
) -> ModelRun:
    run = db.get(ModelRun, run_id)
    if run is None:
        raise HTTPException(404, "Model run not found")
    if run.run_status != "running":
        raise HTTPException(409, f"Cannot complete model run in state {run.run_status}")
    registered = set(db.scalars(select(ModelRunOutput.measurement_id).where(ModelRunOutput.run_id == run_id)).all())
    requested = set(payload.output_measurement_ids)
    if not requested or requested != registered:
        raise HTTPException(422, "output_measurement_ids must exactly match outputs registered for this run")
    run.run_status = "succeeded"
    run.completed_at = datetime.now(timezone.utc)
    run.result_summary = payload.result_summary
    _run_event(db, run, "succeeded", actor_id, {"output_count": len(requested)})
    add_audit(db, action="model_run.succeeded", resource_type="model_run", resource_id=run_id,
              reason="Model run completed", request_id=request_id, actor_id=actor_id,
              details={"output_count": len(requested)})
    db.commit()
    db.refresh(run)
    return run


def fail_model_run(
    db: Session, run_id: str, payload: ModelRunFail, *, actor_id: str, request_id: str | None = None
) -> ModelRun:
    run = db.get(ModelRun, run_id)
    if run is None:
        raise HTTPException(404, "Model run not found")
    if run.run_status not in {"queued", "running"}:
        raise HTTPException(409, f"Cannot fail model run in state {run.run_status}")
    partial_output_count = len(db.scalars(
        select(ModelRunOutput.measurement_id).where(ModelRunOutput.run_id == run_id)
    ).all())
    run.run_status = "failed"
    run.failure_code = payload.failure_code
    run.completed_at = datetime.now(timezone.utc)
    _run_event(db, run, "failed", actor_id, {
        "failure_code": payload.failure_code,
        "safe_message": payload.safe_message,
        "partial_output_count": partial_output_count,
    })
    add_audit(db, action="model_run.failed", resource_type="model_run", resource_id=run_id,
              reason="Model run failed", request_id=request_id, actor_id=actor_id,
              details={"failure_code": payload.failure_code, "partial_output_count": partial_output_count})
    db.commit()
    db.refresh(run)
    return run


def model_run_to_dict(db: Session, run: ModelRun) -> dict:
    inputs = db.scalars(select(ModelRunInput.measurement_id).where(ModelRunInput.run_id == run.run_id)).all()
    outputs = db.scalars(select(ModelRunOutput.measurement_id).where(ModelRunOutput.run_id == run.run_id)).all()
    events = db.scalars(select(ModelRunEvent).where(ModelRunEvent.run_id == run.run_id).order_by(ModelRunEvent.created_at)).all()
    return {
        "run_id": run.run_id,
        "model_version_id": run.model_version_id,
        "study_id": run.study_id,
        "dataset_id": run.dataset_id,
        "run_status": run.run_status,
        "parameters": run.parameters,
        "parameters_digest": run.parameters_digest,
        "environment_manifest": run.environment_manifest,
        "random_seed": run.random_seed,
        "code_digest": run.code_digest,
        "requested_by": run.requested_by,
        "input_measurement_ids": list(inputs),
        "output_measurement_ids": list(outputs),
        "result_summary": run.result_summary,
        "failure_code": run.failure_code,
        "created_at": run.created_at.isoformat(),
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "completed_at": run.completed_at.isoformat() if run.completed_at else None,
        "events": [{"event_type": e.event_type, "actor_id": e.actor_id, "created_at": e.created_at.isoformat(), "details": e.details} for e in events],
    }
