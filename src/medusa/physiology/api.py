"""Marco 5 FastAPI routers for 8-Organ Atlas, Tissue/Organ/Inter-Organ 4-layer models, and FAIR exports."""

from __future__ import annotations

from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from sqlalchemy.orm import Session

from medusa.cellular.core import FourLayerModuleSpec
from medusa.database import get_session
from medusa.mechanistic.cellml import export_cellml
from medusa.mechanistic.sbml import export_sbml
from medusa.physiology.atlas import (
    REPO_ROOT,
    ORGAN_BY_CODE,
    ORGAN_BY_ID,
    atlas_summary_payload,
    evaluate_domain_state_vector,
    serialize_organ_entry,
)
from medusa.physiology.contracts import (
    DomainStateEvalIn,
    InterOrganAxisRunIn,
    OrganRunIn,
    PhysiologyRunBaseIn,
    TissueRunIn,
)
from medusa.physiology.core import (
    execute_physiology_module,
    get_physiology_run_detail,
    get_physiology_run_lineage,
    list_physiology_runs,
    spec_code_digest,
)
from medusa.physiology.fair import (
    build_organ_atlas_ro_crate,
    build_physiology_run_prov_graph,
    build_physiology_run_ro_crate,
)
from medusa.physiology.modules import (
    AXIS_MODULE_BY_CODE,
    ORGAN_MODULE_BY_CODE,
    PHYSIOLOGY_MODULES,
    PHYSIOLOGY_MODULE_BY_CODE,
    PHYSIOLOGY_SCALE_BY_CODE,
    TISSUE_MICROENV_SPEC,
)
from medusa.security import Actor, require_roles

router = APIRouter(prefix="/biology", tags=["biology-physiology-atlas"])
fair_router = APIRouter(prefix="/fair", tags=["fair"])

_ALLOWED_CODES: set[str] = set(PHYSIOLOGY_MODULE_BY_CODE)


def _lookup_organ(organ_key: str):
    entry = ORGAN_BY_ID.get(organ_key.upper()) or ORGAN_BY_CODE.get(organ_key.lower())
    if entry is None:
        raise HTTPException(404, f"Unknown organ in 8-Organ Atlas: {organ_key}")
    return entry


def _lookup_spec(module_code: str) -> FourLayerModuleSpec:
    spec = PHYSIOLOGY_MODULE_BY_CODE.get(module_code)
    if spec is None:
        raise HTTPException(404, f"Unknown physiology module_code: {module_code}")
    return spec


def _serialize_spec(spec: FourLayerModuleSpec) -> dict:
    return {
        "module_code": spec.module_code,
        "scale_level": PHYSIOLOGY_SCALE_BY_CODE[spec.module_code],
        "endpoint": spec.endpoint,
        "module_version": spec.module_version,
        "model_version_id": spec.model_version_id,
        "model_name": spec.model_name,
        "title": spec.title,
        "description": spec.description,
        "literature_basis": spec.literature_basis,
        "mechanism_codes": list(spec.mechanism_codes),
        "default_domain_ids": list(spec.default_domain_ids),
        "compartments": list(spec.compartments),
        "state_names": list(spec.state_names),
        "state_units": dict(spec.state_units),
        "state_bounds": {k: list(v) for k, v in spec.state_bounds.items()},
        "default_initial": dict(spec.default_initial),
        "default_parameters": dict(spec.default_parameters),
        "parameter_bounds": {k: list(v) for k, v in spec.parameter_bounds.items()},
        "default_inputs": dict(spec.default_inputs),
        "input_bounds": {k: list(v) for k, v in spec.input_bounds.items()},
        "structural_nodes": list(spec.structural_nodes),
        "structural_edges": list(spec.structural_edges),
        "code_digest": spec_code_digest(spec),
        "layers": [
            "layer_1_structural_context",
            "layer_2_mechanistic_dynamics",
            "layer_3_evidence_and_assay_qc",
            "layer_4_governance_and_fair",
        ],
        "calibration_gate_status": "blocked",
        "clinical_use_authorized": False,
        "required_calibration_data": list(spec.required_calibration_data),
        "interchange": {
            "sbml_l3v2": f"/biology/physiology/modules/{spec.module_code}/sbml",
            "cellml_2_0": f"/biology/physiology/modules/{spec.module_code}/cellml",
        },
    }


def _run_spec(
    spec: FourLayerModuleSpec,
    payload: PhysiologyRunBaseIn,
    db: Session,
    actor: Actor,
    x_request_id: str | None,
) -> dict:
    try:
        ctx_obj = payload.context.to_domain()
        ev_objs = [ev.to_domain() for ev in payload.evidence_records]
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return execute_physiology_module(
        db,
        spec=spec,
        payload_dict=payload.model_dump(mode="json"),
        context_obj=ctx_obj,
        evidence_records=ev_objs,
        actor_id=actor.username,
        request_id=x_request_id,
    )


# ---------------------------------------------------------------------------
# Etapa 11 Atlas & DomainState(t) Endpoints
# ---------------------------------------------------------------------------

@router.get("/organs/atlas")
def get_organs_atlas(
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    return atlas_summary_payload()


@router.get("/organs/atlas/{organ_key}")
def get_organ_detail(
    organ_key: str,
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    entry = _lookup_organ(organ_key)
    data = serialize_organ_entry(entry)
    data["clinical_use_authorized"] = False
    return data


@router.get("/organs/atlas/{organ_key}/visual")
def get_organ_visual(
    organ_key: str,
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    entry = _lookup_organ(organ_key)
    asset = entry.visual_asset
    full_path = REPO_ROOT / asset.repo_relative_path
    if not full_path.is_file():
        raise HTTPException(404, f"Organ visual file not found: {asset.repo_relative_path}")
    return Response(
        content=full_path.read_bytes(),
        media_type=asset.media_type,
        headers={
            "X-MEDUSA-Organ-Id": entry.organ_id,
            "X-MEDUSA-Asset-SHA256": asset.expected_sha256,
            "X-MEDUSA-Visual-Asset": asset.repo_relative_path,
            "X-MEDUSA-Desktop-Source": quote(asset.desktop_source_filename),
        },
    )


@router.post("/organs/domain-state/evaluate")
def evaluate_domain_state(
    payload: DomainStateEvalIn,
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    try:
        return evaluate_domain_state_vector(
            organ_id=payload.organ_id,
            observed_slots=payload.observed_slots,
            simulated_slots=payload.simulated_slots,
            longitudinal_perturbation_present=payload.longitudinal_perturbation_present,
            claims_organ_age_or_composite_score=payload.claims_organ_age_or_composite_score,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


# ---------------------------------------------------------------------------
# Etapas 10-12 Catalog, SBML/CellML Interchange & 4-Layer Module Execution
# ---------------------------------------------------------------------------

@router.get("/physiology/modules")
def list_physiology_modules(
    scale_level: Literal["tissue", "organ", "interorgan"] | None = Query(default=None),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    items = [
        _serialize_spec(spec)
        for spec in PHYSIOLOGY_MODULES
        if scale_level is None or PHYSIOLOGY_SCALE_BY_CODE[spec.module_code] == scale_level
    ]
    return {
        "total": len(items),
        "scale_level": scale_level,
        "clinical_use_authorized": False,
        "modules": items,
    }


@router.get("/physiology/modules/{module_code}")
def get_physiology_module(
    module_code: str,
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    return _serialize_spec(_lookup_spec(module_code))


@router.get("/physiology/modules/{module_code}/sbml")
def export_physiology_module_sbml(
    module_code: str,
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    spec = _lookup_spec(module_code)
    xml_text = export_sbml(spec.model_version_id, spec.model_name, spec.mechanistic_template)
    return Response(content=xml_text, media_type="application/sbml+xml")


@router.get("/physiology/modules/{module_code}/cellml")
def export_physiology_module_cellml(
    module_code: str,
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    spec = _lookup_spec(module_code)
    xml_text = export_cellml(spec.model_version_id, spec.model_name, spec.mechanistic_template)
    return Response(content=xml_text, media_type="application/cellml+xml")


@router.post("/physiology/tissue/run", status_code=201)
def run_tissue_module(
    payload: TissueRunIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    return _run_spec(TISSUE_MICROENV_SPEC, payload, db, actor, x_request_id)


@router.post("/physiology/organs/{organ_code}/run", status_code=201)
def run_organ_module(
    organ_code: str,
    payload: OrganRunIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    spec = ORGAN_MODULE_BY_CODE.get(organ_code.lower())
    if spec is None:
        raise HTTPException(404, f"Unknown organ_code for simulation: {organ_code}")
    return _run_spec(spec, payload, db, actor, x_request_id)


@router.post("/physiology/interorgan/{axis_code}/run", status_code=201)
def run_interorgan_axis_module(
    axis_code: str,
    payload: InterOrganAxisRunIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    spec = AXIS_MODULE_BY_CODE.get(axis_code.lower())
    if spec is None:
        raise HTTPException(404, f"Unknown inter-organ axis_code: {axis_code}")
    return _run_spec(spec, payload, db, actor, x_request_id)


@router.get("/physiology/runs")
def read_physiology_runs(
    module_code: str | None = Query(default=None),
    scale_level: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    return list_physiology_runs(
        db,
        allowed_module_codes=_ALLOWED_CODES,
        module_code=module_code,
        scale_level=scale_level,
        limit=limit,
    )


@router.get("/physiology/runs/{run_id}")
def read_physiology_run(
    run_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    return get_physiology_run_detail(db, run_id=run_id, allowed_module_codes=_ALLOWED_CODES)


@router.get("/physiology/runs/{run_id}/lineage")
def read_physiology_run_lineage(
    run_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    return get_physiology_run_lineage(db, run_id=run_id, allowed_module_codes=_ALLOWED_CODES)


# ---------------------------------------------------------------------------
# FAIR Endpoints for 8-Organ Atlas & Physiology Runs
# ---------------------------------------------------------------------------

@fair_router.get("/organs/atlas/ro-crate")
def read_organ_atlas_ro_crate(
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    return build_organ_atlas_ro_crate()


@fair_router.get("/physiology/runs/{run_id}/prov")
def read_physiology_run_prov(
    run_id: str,
    format: Literal["jsonld", "turtle"] = Query(default="jsonld"),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    payload = build_physiology_run_prov_graph(db, run_id)
    if format == "turtle":
        return Response(content=payload["turtle"], media_type="text/turtle")
    return {k: v for k, v in payload.items() if k != "turtle"}


@fair_router.get("/physiology/runs/{run_id}/ro-crate")
def read_physiology_run_ro_crate(
    run_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    return build_physiology_run_ro_crate(db, run_id)
