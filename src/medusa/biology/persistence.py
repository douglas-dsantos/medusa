from __future__ import annotations

import hashlib
import json
from datetime import timezone
from typing import Any
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from medusa.domain.models import BiologicalModuleRun, BiologicalRunLink
from medusa.domain.services import add_audit


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def semantic_link_record(item: dict[str, Any]) -> dict[str, Any]:
    """Canonical, DB-independent representation of a typed biological run link."""
    return {
        "link_id": item.get("link_id"),
        "link_kind": item.get("link_kind"),
        "model_version_id": item.get("model_version_id"),
        "variable_code": item.get("variable_code"),
        "measurement_id": item.get("measurement_id"),
        "claim_id": item.get("claim_id"),
        "relation": item.get("relation"),
        "link_context_json": item.get("link_context_json") or {},
        "note": item.get("note"),
    }


def semantic_link_manifest_digest(links: list[dict[str, Any]]) -> str:
    records = [semantic_link_record(item) for item in links]
    records.sort(key=lambda item: str(item.get("link_id", "")))
    return hashlib.sha256(canonical_json(records).encode("utf-8")).hexdigest()


def digest_run(*, run_id: str, module_code: str, module_version: str,
               input_payload: dict, result_payload: dict, provenance: dict) -> str:
    basis = {
        "run_id": run_id,
        "module_code": module_code,
        "module_version": module_version,
        "input": input_payload,
        "result": result_payload,
        "provenance": provenance,
        "data_scope": "synthetic_only",
    }
    return hashlib.sha256(canonical_json(basis).encode("utf-8")).hexdigest()


def append_run(db: Session, *, module_code: str, module_version: str,
               input_payload: dict, result_payload: dict, actor_id: str,
               request_id: str | None = None, run_id: str | None = None,
               integration_release: str = "4.93.0-RI1",
               extra_provenance: dict[str, Any] | None = None,
               links: list[dict[str, Any]] | None = None) -> BiologicalModuleRun:
    run_id = run_id or f"BIO-{uuid4().hex[:20]}"
    if db.get(BiologicalModuleRun, run_id) is not None:
        raise HTTPException(409, "biology run_id already exists")
    provenance = {
        "created_by": actor_id,
        "request_id": request_id,
        "application_core": "4.63.0",
        "integration_release": integration_release,
        "execution_mode": "research_only",
        "data_scope": "synthetic_only",
        "clinical_use_authorized": False,
        "source_inputs_are_experimental_observations": False,
    }
    if extra_provenance:
        provenance.update(extra_provenance)
    semantic_links = [semantic_link_record(item) for item in (links or [])]
    semantic_links.sort(key=lambda item: str(item.get("link_id", "")))
    provenance["link_count"] = len(semantic_links)
    provenance["linkage_manifest_sha256"] = semantic_link_manifest_digest(semantic_links)
    try:
        run_digest = digest_run(
            run_id=run_id, module_code=module_code, module_version=module_version,
            input_payload=input_payload, result_payload=result_payload, provenance=provenance,
        )
    except (TypeError, ValueError) as exc:
        raise HTTPException(422, f"Run payload is not canonical-JSON serializable: {exc}")
    row = BiologicalModuleRun(
        run_id=run_id, module_code=module_code, module_version=module_version,
        input_json=input_payload, result_json=result_payload, provenance_json=provenance,
        run_digest=run_digest, run_status="completed", data_scope="synthetic_only",
        created_by=actor_id,
    )
    db.add(row)
    for item in links or []:
        db.add(BiologicalRunLink(**item, run_id=run_id, created_by=actor_id))
    add_audit(
        db, action="biology.module_run.created", resource_type="biology_module_run",
        resource_id=run_id, reason=f"Research-only execution of {module_code}",
        request_id=request_id, actor_id=actor_id,
        details={"module_version": module_version, "run_digest": run_digest,
                 "data_scope": "synthetic_only", "link_count": len(links or [])},
    )
    try:
        db.commit()
        db.refresh(row)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Could not persist immutable biology module run")
    return row


def verify_run(row: BiologicalModuleRun) -> bool:
    expected = digest_run(
        run_id=row.run_id, module_code=row.module_code, module_version=row.module_version,
        input_payload=row.input_json, result_payload=row.result_json, provenance=row.provenance_json,
    )
    return expected == row.run_digest


def run_to_dict(row: BiologicalModuleRun) -> dict[str, Any]:
    created_at = row.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    return {
        "run_id": row.run_id,
        "module_code": row.module_code,
        "module_version": row.module_version,
        "run_status": row.run_status,
        "input": row.input_json,
        "result": row.result_json,
        "provenance": row.provenance_json,
        "run_digest": row.run_digest,
        "digest_valid": verify_run(row),
        "created_by": row.created_by,
        "created_at": created_at.isoformat(),
        "immutable": True,
        "clinical_use_authorized": False,
    }


def get_run(db: Session, run_id: str) -> BiologicalModuleRun | None:
    return db.get(BiologicalModuleRun, run_id)


def list_runs(db: Session, *, module_code: str | None = None, limit: int = 50) -> list[BiologicalModuleRun]:
    stmt = select(BiologicalModuleRun).order_by(BiologicalModuleRun.created_at.desc()).limit(limit)
    if module_code:
        stmt = stmt.where(BiologicalModuleRun.module_code == module_code)
    return list(db.scalars(stmt).all())
