from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from medusa.domain.models import (
    Dataset, MechanismModel, MechanisticModelRecord, MechanisticRunRecord,
)
from medusa.domain.services import add_audit
from medusa.mechanistic.engine import ENGINE_VERSION, canonical_digest, run_mechanistic_model
from medusa.mechanistic.schemas import MechanisticModelCreate, MechanisticRunCreate


def mechanistic_model_to_dict(record: MechanisticModelRecord) -> dict[str, Any]:
    return {
        "model_id": record.model_id,
        "name": record.name,
        "version": record.version,
        "purpose": record.purpose,
        "definition": record.definition_json,
        "definition_digest": record.definition_digest,
        "linked_mechanism_codes": record.linked_mechanism_codes,
        "engine_version": record.engine_version,
        "created_by": record.created_by,
        "created_at": record.created_at.isoformat(),
        "interpretation_status": "mathematical_hypothesis_not_biological_validation",
    }


def mechanistic_run_to_dict(record: MechanisticRunRecord) -> dict[str, Any]:
    return {
        "run_id": record.run_id,
        "model_id": record.model_id,
        "dataset_id": record.dataset_id,
        "input_digest": record.input_digest,
        "result_digest": record.result_digest,
        "result": record.result_payload,
        "requested_by": record.requested_by,
        "created_at": record.created_at.isoformat(),
    }


def create_mechanistic_model(
    db: Session, payload: MechanisticModelCreate, *, actor_id: str, request_id: str | None = None,
) -> MechanisticModelRecord:
    if db.get(MechanisticModelRecord, payload.model_id):
        raise HTTPException(409, "model_id already exists")
    existing_name_version = db.scalar(select(MechanisticModelRecord).where(
        MechanisticModelRecord.name == payload.name,
        MechanisticModelRecord.version == payload.version,
    ))
    if existing_name_version:
        raise HTTPException(409, "A model with this name and version is already registered")
    for code in payload.linked_mechanism_codes:
        if db.get(MechanismModel, code) is None:
            raise HTTPException(422, f"Unknown linked mechanism code: {code}")

    definition = {
        "states": [x.model_dump() for x in payload.states],
        "parameters": [x.model_dump() for x in payload.parameters],
        "reactions": [x.model_dump() for x in payload.reactions],
        "time_unit": payload.time_unit,
        "reference_notes": payload.reference_notes,
        "model_scope": "restricted_mass_action_ode",
    }
    digest_input = {
        "model_id": payload.model_id, "name": payload.name, "version": payload.version,
        "purpose": payload.purpose, "definition": definition,
        "linked_mechanism_codes": payload.linked_mechanism_codes,
        "engine_version": ENGINE_VERSION,
    }
    digest = canonical_digest(digest_input)
    record = MechanisticModelRecord(
        model_id=payload.model_id, name=payload.name, version=payload.version,
        purpose=payload.purpose, definition_json=definition,
        definition_digest=digest, linked_mechanism_codes=payload.linked_mechanism_codes,
        engine_version=ENGINE_VERSION, created_by=actor_id,
    )
    db.add(record)
    add_audit(
        db, action="mechanistic_model.created", resource_type="mechanistic_model",
        resource_id=record.model_id, reason="Versioned mechanistic model registered",
        request_id=request_id, actor_id=actor_id,
        details={"definition_digest": digest, "linked_mechanism_codes": payload.linked_mechanism_codes},
    )
    db.commit()
    db.refresh(record)
    return record


def create_mechanistic_run(
    db: Session, payload: MechanisticRunCreate, *, actor_id: str, request_id: str | None = None,
) -> MechanisticRunRecord:
    if db.get(MechanisticRunRecord, payload.run_id):
        raise HTTPException(409, "run_id already exists")
    model = db.get(MechanisticModelRecord, payload.model_id)
    if model is None:
        raise HTTPException(404, "Mechanistic model not found")
    dataset = db.get(Dataset, payload.dataset_id)
    if dataset is None:
        raise HTTPException(422, "Unknown dataset_id")
    if dataset.source_type != "synthetic" or dataset.access_status != "approved":
        raise HTTPException(403, "Mechanistic modeling in this release accepts approved synthetic datasets only")
    try:
        result = run_mechanistic_model(
            model.definition_json,
            initial_conditions=payload.initial_conditions,
            parameter_values=payload.parameter_values,
            timepoints=payload.timepoints,
            relative_perturbation=payload.relative_perturbation,
            rtol=payload.rtol,
            atol=payload.atol,
            global_sensitivity_trajectories=payload.global_sensitivity_trajectories,
            global_sensitivity_levels=payload.global_sensitivity_levels,
            global_sensitivity_seed=payload.global_sensitivity_seed,
            uncertainty_samples=payload.uncertainty_samples,
            uncertainty_seed=payload.uncertainty_seed,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    run_parameters = {
        "relative_perturbation": payload.relative_perturbation,
        "rtol": payload.rtol,
        "atol": payload.atol,
        "global_sensitivity_trajectories": payload.global_sensitivity_trajectories,
        "global_sensitivity_levels": payload.global_sensitivity_levels,
        "global_sensitivity_seed": payload.global_sensitivity_seed,
        "uncertainty_samples": payload.uncertainty_samples,
        "uncertainty_seed": payload.uncertainty_seed,
    }
    input_manifest = {
        "model_id": model.model_id,
        "model_definition_digest": model.definition_digest,
        "dataset_id": dataset.dataset_id,
        "initial_conditions": payload.initial_conditions,
        "parameter_values": payload.parameter_values,
        "timepoints": payload.timepoints,
        "run_parameters": run_parameters,
        "engine_version": ENGINE_VERSION,
    }
    input_digest = canonical_digest(input_manifest)
    result_digest = canonical_digest(result)
    record = MechanisticRunRecord(
        run_id=payload.run_id, model_id=model.model_id, dataset_id=dataset.dataset_id,
        initial_conditions=payload.initial_conditions,
        parameter_values=result["parameters_used"], timepoints=payload.timepoints,
        run_parameters=run_parameters, result_payload=result,
        input_digest=input_digest, result_digest=result_digest, requested_by=actor_id,
    )
    db.add(record)
    add_audit(
        db, action="mechanistic_run.completed", resource_type="mechanistic_run",
        resource_id=record.run_id, reason="Synthetic mechanistic ODE simulation completed",
        request_id=request_id, actor_id=actor_id,
        details={"model_id": model.model_id, "input_digest": input_digest, "result_digest": result_digest},
    )
    db.commit()
    db.refresh(record)
    return record
