"""FastAPI router exposing Marco 4 four-layer cellular hallmark modules and SBML/CellML exports."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from sqlalchemy.orm import Session

from medusa.cellular.contracts import (
    AutophagyRunIn,
    DnaRepairRunIn,
    EpigeneticRunIn,
    StemCellRunIn,
)
from medusa.cellular.core import (
    CELLULAR_INTEGRATION_RELEASE,
    execute_cellular_module,
    get_cellular_run_detail,
    get_cellular_run_lineage,
    list_cellular_runs,
)
from medusa.cellular.modules import (
    AUTOPHAGY_SPEC,
    CELLULAR_MODULES,
    DNA_REPAIR_SPEC,
    EPIGENETIC_SPEC,
    MODULE_BY_CODE,
    STEM_CELL_SPEC,
)
from medusa.database import get_session
from medusa.mechanistic.cellml import export_cellml
from medusa.mechanistic.sbml import export_sbml
from medusa.security import Actor, require_roles

router = APIRouter(prefix="/biology/cellular", tags=["cellular-4layer-modules"])
_ALLOWED_CODES = set(MODULE_BY_CODE)


def _get_spec_or_404(module_code: str):
    spec = MODULE_BY_CODE.get(module_code)
    if spec is None:
        raise HTTPException(404, f"Unknown four-layer cellular module: {module_code}")
    return spec


def _run_module(spec, payload, db: Session, actor: Actor, x_request_id: str | None) -> dict:
    payload_dict = payload.model_dump(mode="json")
    context_obj = payload.context.to_domain()
    evidence_records = [item.to_domain() for item in payload.evidence_records]
    return execute_cellular_module(
        db,
        spec=spec,
        payload_dict=payload_dict,
        context_obj=context_obj,
        evidence_records=evidence_records,
        actor_id=actor.username,
        request_id=x_request_id,
    )


@router.get("/modules")
def list_cellular_modules(
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    return {
        "etapa": "Etapa 9 — Four-Layer Cellular Modules",
        "integration_release": CELLULAR_INTEGRATION_RELEASE,
        "total": len(CELLULAR_MODULES),
        "modules": [spec.catalog_summary() for spec in CELLULAR_MODULES],
        "clinical_use_authorized": False,
        "requested_by": actor.username,
    }


@router.get("/modules/{module_code}")
def get_cellular_module(
    module_code: str,
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    spec = _get_spec_or_404(module_code)
    return {
        **spec.catalog_summary(),
        "compartments": list(spec.compartments),
        "structural_nodes": list(spec.structural_nodes),
        "structural_edges": list(spec.structural_edges),
        "mechanistic_template": spec.mechanistic_template,
        "required_calibration_data": list(spec.required_calibration_data),
        "calibration_block_reason": spec.calibration_block_reason,
        "requested_by": actor.username,
    }


@router.get("/modules/{module_code}/sbml")
def export_cellular_module_sbml(
    module_code: str,
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    spec = _get_spec_or_404(module_code)
    xml_text = export_sbml(spec.model_version_id, spec.model_name, spec.mechanistic_template)
    return Response(content=xml_text, media_type="application/sbml+xml")


@router.get("/modules/{module_code}/cellml")
def export_cellular_module_cellml(
    module_code: str,
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    spec = _get_spec_or_404(module_code)
    xml_text = export_cellml(spec.model_version_id, spec.model_name, spec.mechanistic_template)
    return Response(content=xml_text, media_type="application/cellml+xml")


@router.post("/autophagy/run", status_code=201)
def run_autophagy_module(
    payload: AutophagyRunIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    return _run_module(AUTOPHAGY_SPEC, payload, db, actor, x_request_id)


@router.post("/dna-repair/run", status_code=201)
def run_dna_repair_module(
    payload: DnaRepairRunIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    return _run_module(DNA_REPAIR_SPEC, payload, db, actor, x_request_id)


@router.post("/epigenetic/run", status_code=201)
def run_epigenetic_module(
    payload: EpigeneticRunIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    return _run_module(EPIGENETIC_SPEC, payload, db, actor, x_request_id)


@router.post("/stem-cell/run", status_code=201)
def run_stem_cell_module(
    payload: StemCellRunIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    return _run_module(STEM_CELL_SPEC, payload, db, actor, x_request_id)


@router.get("/runs")
def read_cellular_runs(
    module_code: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    return list_cellular_runs(db, allowed_module_codes=_ALLOWED_CODES, module_code=module_code, limit=limit)


@router.get("/runs/{run_id}")
def read_cellular_run(
    run_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    return get_cellular_run_detail(db, run_id=run_id, allowed_module_codes=_ALLOWED_CODES)


@router.get("/runs/{run_id}/lineage")
def read_cellular_run_lineage(
    run_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    return get_cellular_run_lineage(db, run_id=run_id, allowed_module_codes=_ALLOWED_CODES)

