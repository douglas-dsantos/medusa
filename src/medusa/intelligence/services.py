from __future__ import annotations

from datetime import timezone
from hashlib import sha256
import json
from typing import Callable

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from medusa.domain.models import (
    AuditEvent, Dataset, IntelligenceReport, Measurement, VariableDefinition, StudyVisit, MissingnessRecord, MeasurementMethod,
)
from medusa.domain.schemas import IntelligenceRunCreate
from medusa.domain.services import add_audit
from medusa.intelligence.age_engine import analyze_age_associations
from medusa.intelligence.cell_engine import analyze_cell_profile
from medusa.intelligence.causal_engine import assess_causal_readiness
from medusa.intelligence.common import ENGINE_VERSION
from medusa.intelligence.molecular_engine import analyze_molecular_profile
from medusa.intelligence.network_engine import analyze_network_associations
from medusa.intelligence.longitudinal_engine import analyze_longitudinal_trajectories, LONGITUDINAL_ENGINE_VERSION
from medusa.intelligence.organ_engine import analyze_domain_profile
from medusa.intelligence.tissue_engine import analyze_tissue_profile
from medusa.intelligence.types import IntelligencePoint

ENGINE_DISPATCH: dict[str, Callable] = {
    "age": analyze_age_associations,
    "molecular": analyze_molecular_profile,
    "cell": analyze_cell_profile,
    "tissue": analyze_tissue_profile,
    "organ": analyze_domain_profile,
    "network": analyze_network_associations,
    "causal": assess_causal_readiness,
    "longitudinal": analyze_longitudinal_trajectories,
}


def _canonical_digest(value: object) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False, default=str)
    return sha256(encoded.encode("utf-8")).hexdigest()


def intelligence_report_to_dict(record: IntelligenceReport) -> dict:
    return {
        "run_id": record.run_id,
        "engine_name": record.engine_name,
        "engine_version": record.engine_version,
        "dataset_id": record.dataset_id,
        "input_measurement_count": len(record.input_measurement_ids),
        "input_measurement_ids": record.input_measurement_ids,
        "run_status": record.run_status,
        "input_digest": record.input_digest,
        "report_digest": record.report_digest,
        "report": record.report_payload,
        "requested_by": record.requested_by,
        "created_at": record.created_at.isoformat(),
    }


def create_intelligence_report(
    db: Session,
    payload: IntelligenceRunCreate,
    *,
    actor_id: str,
    request_id: str | None = None,
) -> IntelligenceReport:
    if db.get(IntelligenceReport, payload.run_id):
        raise HTTPException(409, "intelligence run_id already exists")

    dataset = db.get(Dataset, payload.dataset_id)
    if dataset is None:
        raise HTTPException(422, "Unknown dataset_id")
    if dataset.source_type != "synthetic":
        raise HTTPException(403, "V3.3.0 Biological Intelligence accepts synthetic datasets only")
    if dataset.access_status != "approved":
        raise HTTPException(403, "Dataset is not approved")

    records = db.scalars(
        select(Measurement).where(Measurement.measurement_id.in_(payload.measurement_ids))
    ).all()
    by_id = {row.measurement_id: row for row in records}
    missing_ids = sorted(set(payload.measurement_ids) - set(by_id))
    if missing_ids:
        raise HTTPException(422, f"Unknown measurement_ids: {missing_ids[:10]}")

    variable_codes = {row.variable_code for row in records}
    variables = db.scalars(
        select(VariableDefinition).where(VariableDefinition.variable_code.in_(variable_codes))
    ).all()
    variable_by_code = {row.variable_code: row for row in variables}
    method_ids = {row.method_id for row in records}
    methods = db.scalars(select(MeasurementMethod).where(MeasurementMethod.method_id.in_(method_ids))).all()
    method_by_id = {row.method_id: row for row in methods}

    visit_context: list[dict] = []
    visit_by_id: dict[str, StudyVisit] = {}
    missingness_by_visit: dict[str, list[dict]] = {}
    if payload.engine_name == "longitudinal":
        selected_subject_ids = sorted({row.subject_id for row in records})
        visit_rows = db.scalars(
            select(StudyVisit).where(
                StudyVisit.dataset_id == payload.dataset_id,
                StudyVisit.subject_id.in_(selected_subject_ids),
            ).order_by(StudyVisit.subject_id, StudyVisit.planned_at)
        ).all()
        visit_by_id = {row.visit_id: row for row in visit_rows}
        visit_ids = list(visit_by_id)
        if visit_ids:
            missingness_rows = db.scalars(
                select(MissingnessRecord).where(MissingnessRecord.visit_id.in_(visit_ids))
            ).all()
            for missing in missingness_rows:
                missingness_by_visit.setdefault(missing.visit_id, []).append({
                    "variable_code": missing.variable_code,
                    "missingness_type": missing.missingness_type,
                })
        for visit in visit_rows:
            planned = visit.planned_at.replace(tzinfo=timezone.utc) if visit.planned_at.tzinfo is None else visit.planned_at.astimezone(timezone.utc)
            actual = visit.actual_at.replace(tzinfo=timezone.utc) if visit.actual_at and visit.actual_at.tzinfo is None else (visit.actual_at.astimezone(timezone.utc) if visit.actual_at else None)
            visit_context.append({
                "visit_id": visit.visit_id,
                "subject_id": visit.subject_id,
                "visit_code": visit.visit_code,
                "planned_at": planned.isoformat(),
                "actual_at": actual.isoformat() if actual else None,
                "visit_status": visit.visit_status,
                "missing_reason": visit.missing_reason,
                "missingness_records": missingness_by_visit.get(visit.visit_id, []),
            })

    points: list[IntelligencePoint] = []
    for measurement_id in payload.measurement_ids:
        row = by_id[measurement_id]
        if row.dataset_id != payload.dataset_id:
            raise HTTPException(422, "All selected measurements must belong to dataset_id")
        if row.quality_status != "valid":
            raise HTTPException(422, f"Measurement {measurement_id} is not quality_status='valid'")
        if row.provenance not in {"observed", "derived"}:
            raise HTTPException(422, "V3.3.2 engines accept observed/derived inputs only; model outputs are excluded")
        variable = variable_by_code.get(row.variable_code)
        if variable is None:
            raise HTTPException(422, f"Missing variable definition for {row.variable_code}")
        timestamp = row.observed_at
        if timestamp.tzinfo is None:
            # SQLite can return naive timestamps even when the original input was aware.
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        points.append(IntelligencePoint(
            measurement_id=row.measurement_id,
            subject_id=row.subject_id,
            dataset_id=row.dataset_id,
            domain_id=row.domain_id,
            variable_code=row.variable_code,
            value=float(row.value),
            unit=row.unit,
            observed_at=timestamp,
            provenance=row.provenance,
            quality_status=row.quality_status,
            biological_scale=variable.biological_scale,
            visit_id=row.visit_id,
            visit_date=(
                (visit_by_id[row.visit_id].actual_at.replace(tzinfo=timezone.utc)
                 if visit_by_id[row.visit_id].actual_at.tzinfo is None
                 else visit_by_id[row.visit_id].actual_at.astimezone(timezone.utc)).date()
                if row.visit_id and row.visit_id in visit_by_id and visit_by_id[row.visit_id].actual_at
                else None
            ),
            replicate_group_id=row.replicate_group_id,
            replicate_type=row.replicate_type,
            method_version=method_by_id[row.method_id].method_version if row.method_id in method_by_id else None,
        ))

    engine = ENGINE_DISPATCH[payload.engine_name]
    try:
        if payload.engine_name == "longitudinal":
            result = engine(points, payload.parameters, visit_context=visit_context)
        else:
            result = engine(points, payload.parameters)
        # Engine output must be finite JSON before any record is committed.
        json.dumps(result, sort_keys=True, allow_nan=False)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    run_status = "completed"
    if payload.engine_name == "longitudinal":
        features = result.get("features", [])
        if features and all(x.get("subject_count_with_estimable_trajectory", 0) == 0 for x in features):
            run_status = "insufficient_sample"
    elif payload.engine_name == "age":
        target_results = result.get("target_results", [])
        if target_results and all(x.get("status") == "insufficient_for_exploratory_association" for x in target_results):
            run_status = "insufficient_sample"
    elif payload.engine_name == "network":
        associations = result.get("associations", [])
        if associations and all(x.get("status") == "insufficient_for_exploratory_association" for x in associations):
            run_status = "insufficient_sample"

    digest_inputs = [
        {
            "measurement_id": p.measurement_id,
            "subject_id": p.subject_id,
            "dataset_id": p.dataset_id,
            "domain_id": p.domain_id,
            "variable_code": p.variable_code,
            "value": p.value,
            "unit": p.unit,
            "observed_at": p.observed_at.isoformat(),
            "provenance": p.provenance,
            "quality_status": p.quality_status,
            "biological_scale": p.biological_scale,
            "visit_id": p.visit_id,
            "visit_date": p.visit_date.isoformat() if p.visit_date else None,
            "replicate_group_id": p.replicate_group_id,
            "replicate_type": p.replicate_type,
            "method_version": p.method_version,
        }
        for p in sorted(points, key=lambda x: x.measurement_id)
    ]
    selected_engine_version = LONGITUDINAL_ENGINE_VERSION if payload.engine_name == "longitudinal" else ENGINE_VERSION
    input_digest = _canonical_digest({
        "engine": payload.engine_name,
        "engine_version": selected_engine_version,
        "dataset_id": payload.dataset_id,
        "measurements": digest_inputs,
        "visit_context": visit_context if payload.engine_name == "longitudinal" else None,
        "parameters": payload.parameters,
    })
    report_digest = _canonical_digest({"input_digest": input_digest, "run_status": run_status, "report": result})

    record = IntelligenceReport(
        run_id=payload.run_id,
        engine_name=payload.engine_name,
        engine_version=selected_engine_version,
        dataset_id=payload.dataset_id,
        input_measurement_ids=payload.measurement_ids,
        parameters=payload.parameters,
        run_status=run_status,
        input_digest=input_digest,
        report_digest=report_digest,
        report_payload=result,
        requested_by=actor_id,
    )
    db.add(record)
    add_audit(
        db,
        action="intelligence_report.created",
        resource_type="intelligence_report",
        resource_id=record.run_id,
        reason=f"{payload.engine_name} engine executed on synthetic data",
        request_id=request_id,
        actor_id=actor_id,
        details={"engine_name": payload.engine_name, "run_status": run_status, "input_digest": input_digest},
    )
    db.commit()
    db.refresh(record)
    return record
