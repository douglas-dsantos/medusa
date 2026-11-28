"""FastAPI router exposing FAIR (RO-Crate 1.1 + W3C PROV-O) provenance and crate views."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Body, Depends, Header, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from medusa.database import get_session
from medusa.domain.services import add_audit
from medusa.fair.prov import (
    PROV_NS,
    build_cellular_run_prov_graph,
    build_dataset_prov_graph,
    build_gse134986_prov_graph,
    build_mechanistic_run_prov_graph,
    build_model_run_prov_graph,
    build_multiomics_prov_graph,
    build_transcriptomics_prov_graph,
)
from medusa.fair.ro_crate import (
    CORE_VERSION,
    INTEGRATION_RELEASE,
    RO_CRATE_PROFILE,
    build_cellular_run_ro_crate,
    build_dataset_ro_crate,
    build_gse134986_ro_crate,
    build_multiomics_ro_crate,
    build_transcriptomics_ro_crate,
    resolve_gse134986_workdir,
)
from medusa.security import Actor, require_roles

router = APIRouter(prefix="/fair", tags=["fair-provenance"])


class FairCrateExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    export_label: str = Field(default="ro-crate-1.1", min_length=2, max_length=120)
    include_prov_o: bool = True


def _format_prov_response(bundle: dict, output_format: str):
    if output_format == "turtle":
        return Response(content=bundle["turtle"], media_type="text/turtle; charset=utf-8")
    payload = {key: val for key, val in bundle.items() if key != "turtle"}
    return payload


@router.get("/status")
def fair_status(actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    return {
        "component": "fair-provenance-ro-crate",
        "ro_crate_profile": RO_CRATE_PROFILE,
        "prov_vocabulary": PROV_NS,
        "supported_prov_formats": ["jsonld", "turtle"],
        "core_version": CORE_VERSION,
        "integration_release": INTEGRATION_RELEASE,
        "clinical_use_authorized": False,
        "requested_by": actor.username,
    }


@router.get("/datasets/{dataset_id}/prov")
def get_dataset_prov(
    dataset_id: str,
    format: Literal["jsonld", "turtle"] = Query(default="jsonld"),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    bundle = build_dataset_prov_graph(db, dataset_id)
    return _format_prov_response(bundle, format)


@router.get("/datasets/{dataset_id}/ro-crate")
def get_dataset_ro_crate(
    dataset_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    return build_dataset_ro_crate(db, dataset_id)


@router.post("/datasets/{dataset_id}/ro-crate/export", status_code=201)
def record_dataset_ro_crate_export(
    dataset_id: str,
    payload: FairCrateExportRequest = Body(default_factory=FairCrateExportRequest),
    x_request_id: str | None = Header(default=None),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    crate = build_dataset_ro_crate(db, dataset_id)
    add_audit(
        db,
        action="fair.ro_crate_exported",
        resource_type="dataset",
        resource_id=dataset_id,
        reason=f"FAIR RO-Crate 1.1 export generated ({payload.export_label})",
        request_id=x_request_id,
        actor_id=actor.username,
        details={
            "export_label": payload.export_label,
            "include_prov_o": payload.include_prov_o,
            "crate_digest": crate["crate_digest"],
            "prov_digest": crate["prov_digest"],
        },
    )
    db.commit()
    response = {
        "export_label": payload.export_label,
        "dataset_id": dataset_id,
        "fair_profile": crate["fair_profile"],
        "crate_digest": crate["crate_digest"],
        "prov_digest": crate["prov_digest"],
        "ro_crate_metadata": crate["ro_crate_metadata"],
        "clinical_use_authorized": False,
    }
    if payload.include_prov_o:
        response["prov_o"] = crate["prov_o"]
    return response


@router.get("/model-runs/{run_id}/prov")
def get_model_run_prov(
    run_id: str,
    format: Literal["jsonld", "turtle"] = Query(default="jsonld"),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    bundle = build_model_run_prov_graph(db, run_id)
    return _format_prov_response(bundle, format)


@router.get("/mechanistic-runs/{run_id}/prov")
def get_mechanistic_run_prov(
    run_id: str,
    format: Literal["jsonld", "turtle"] = Query(default="jsonld"),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    bundle = build_mechanistic_run_prov_graph(db, run_id)
    return _format_prov_response(bundle, format)


@router.get("/cellular/runs/{run_id}/prov")
def get_cellular_run_prov(
    run_id: str,
    format: Literal["jsonld", "turtle"] = Query(default="jsonld"),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    bundle = build_cellular_run_prov_graph(db, run_id)
    return _format_prov_response(bundle, format)


@router.get("/cellular/runs/{run_id}/ro-crate")
def get_cellular_run_ro_crate(
    run_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    return build_cellular_run_ro_crate(db, run_id)


@router.get("/transcriptomics/analyses/{analysis_id}/prov")
def get_transcriptomics_prov(
    analysis_id: str,
    format: Literal["jsonld", "turtle"] = Query(default="jsonld"),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    bundle = build_transcriptomics_prov_graph(db, analysis_id)
    return _format_prov_response(bundle, format)


@router.get("/transcriptomics/analyses/{analysis_id}/ro-crate")
def get_transcriptomics_ro_crate(
    analysis_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    return build_transcriptomics_ro_crate(db, analysis_id)


@router.get("/bioinformatics/analyses/{analysis_id}/prov")
def get_multiomics_prov(
    analysis_id: str,
    format: Literal["jsonld", "turtle"] = Query(default="jsonld"),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    bundle = build_multiomics_prov_graph(db, analysis_id)
    return _format_prov_response(bundle, format)


@router.get("/bioinformatics/analyses/{analysis_id}/ro-crate")
def get_multiomics_ro_crate(
    analysis_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    return build_multiomics_ro_crate(db, analysis_id)


@router.get("/gse134986/prov")
def get_gse134986_prov(
    mode: Literal["all", "historical-strict", "modern-reanalysis"] = Query(default="all"),
    format: Literal["jsonld", "turtle"] = Query(default="jsonld"),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    bundle = build_gse134986_prov_graph(resolve_gse134986_workdir(), mode=mode)
    return _format_prov_response(bundle, format)


@router.get("/gse134986/ro-crate")
def get_gse134986_ro_crate(
    mode: Literal["all", "historical-strict", "modern-reanalysis"] = Query(default="all"),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    crate = build_gse134986_ro_crate(resolve_gse134986_workdir(), mode=mode)
    return {k: v for k, v in crate.items() if k != "prov_o_turtle"}

