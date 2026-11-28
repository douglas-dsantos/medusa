"""FastAPI router exposing Etapa 7 / Marco 3 multi-omics contracts, workflows, and operational adapters."""

from __future__ import annotations

import json
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, UploadFile
from pydantic import ValidationError
from sqlalchemy.orm import Session

from medusa.bioinformatics.catalog import MODALITY_BY_ID, OMICS_MODALITY_SPECS
from medusa.bioinformatics.contracts import (
    EpigenomicsAnalysisMetadata,
    GenomicsAnalysisMetadata,
    LipidomicsAnalysisMetadata,
    MetabolomicsAnalysisMetadata,
    OmicsIntakeValidationRequest,
    ProteomicsAnalysisMetadata,
    SingleCellPseudobulkMetadata,
    SpatialOmicsAnalysisMetadata,
)
from medusa.bioinformatics.engine import (
    create_and_persist_multiomics_analysis,
    get_multiomics_analysis,
    list_bioinformatics_workflows,
    list_multiomics_analyses,
    validate_omics_intake,
)
from medusa.bioinformatics.storage import MAX_MANIFEST_BYTES, MAX_MATRIX_BYTES
from medusa.database import get_session
from medusa.security import Actor, require_roles

router = APIRouter(prefix="/bioinformatics", tags=["bioinformatics-multiomics"])


async def _read_bounded_upload(file: UploadFile, *, label: str, maximum: int) -> bytes:
    data = await file.read(maximum + 1)
    await file.close()
    if len(data) > maximum:
        raise HTTPException(413, f"{label} exceeds upload size limit ({maximum} bytes)")
    if not data:
        raise HTTPException(422, f"{label} cannot be empty")
    return data


def _parse_metadata_json(raw: str, model_cls):
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise HTTPException(422, f"metadata_json must be valid JSON: {exc.msg}")
    try:
        return model_cls.model_validate(parsed)
    except ValidationError as exc:
        raise HTTPException(422, exc.errors())


@router.get("/modalities")
def list_modalities(actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    return {
        "etapa": "Etapa 7 — Bioinformatics Engine",
        "total": len(OMICS_MODALITY_SPECS),
        "items": [spec.to_dict() for spec in OMICS_MODALITY_SPECS],
        "clinical_use_authorized": False,
        "requested_by": actor.username,
    }


@router.get("/modalities/{modality_id}")
def get_modality(
    modality_id: str,
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    spec = MODALITY_BY_ID.get(modality_id)
    if spec is None:
        raise HTTPException(404, f"Unknown omics modality: {modality_id}")
    return {
        **spec.to_dict(),
        "clinical_use_authorized": False,
        "requested_by": actor.username,
    }


@router.get("/workflows")
def get_workflows(actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    payload = list_bioinformatics_workflows()
    payload["requested_by"] = actor.username
    return payload


@router.post("/intake/validate")
def validate_intake(
    payload: OmicsIntakeValidationRequest,
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    result = validate_omics_intake(payload)
    result["validated_by"] = actor.username
    return result


async def _ingest_multiomics_upload(
    *,
    db: Session,
    actor: Actor,
    modality: Literal[
        "genomics",
        "epigenomics",
        "proteomics",
        "metabolomics",
        "lipidomics",
        "single_cell",
        "spatial_omics",
    ],
    metadata_cls,
    metadata_json: str,
    manifest_file: UploadFile,
    manifest_label: str,
    matrix_file: UploadFile,
    matrix_label: str,
    x_request_id: str | None,
):
    metadata = _parse_metadata_json(metadata_json, metadata_cls)
    manifest_bytes = await _read_bounded_upload(manifest_file, label=manifest_label, maximum=MAX_MANIFEST_BYTES)
    matrix_bytes = await _read_bounded_upload(matrix_file, label=matrix_label, maximum=MAX_MATRIX_BYTES)
    return create_and_persist_multiomics_analysis(
        db=db,
        actor_id=actor.username,
        modality=modality,
        metadata=metadata,
        manifest_bytes=manifest_bytes,
        matrix_bytes=matrix_bytes,
        request_id=x_request_id,
    )


@router.post("/analyses/genomics", status_code=201)
async def create_genomics_analysis(
    metadata_json: str = Form(...),
    sample_manifest_file: UploadFile = File(...),
    variant_table_file: UploadFile = File(...),
    x_request_id: str | None = Header(default=None),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    return await _ingest_multiomics_upload(
        db=db,
        actor=actor,
        modality="genomics",
        metadata_cls=GenomicsAnalysisMetadata,
        metadata_json=metadata_json,
        manifest_file=sample_manifest_file,
        manifest_label="sample_manifest_file",
        matrix_file=variant_table_file,
        matrix_label="variant_table_file",
        x_request_id=x_request_id,
    )


@router.post("/analyses/epigenomics", status_code=201)
async def create_epigenomics_analysis(
    metadata_json: str = Form(...),
    sample_manifest_file: UploadFile = File(...),
    region_matrix_file: UploadFile = File(...),
    x_request_id: str | None = Header(default=None),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    return await _ingest_multiomics_upload(
        db=db,
        actor=actor,
        modality="epigenomics",
        metadata_cls=EpigenomicsAnalysisMetadata,
        metadata_json=metadata_json,
        manifest_file=sample_manifest_file,
        manifest_label="sample_manifest_file",
        matrix_file=region_matrix_file,
        matrix_label="region_matrix_file",
        x_request_id=x_request_id,
    )


@router.post("/analyses/proteomics", status_code=201)
async def create_proteomics_analysis(
    metadata_json: str = Form(...),
    sample_manifest_file: UploadFile = File(...),
    quant_matrix_file: UploadFile = File(...),
    x_request_id: str | None = Header(default=None),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    return await _ingest_multiomics_upload(
        db=db,
        actor=actor,
        modality="proteomics",
        metadata_cls=ProteomicsAnalysisMetadata,
        metadata_json=metadata_json,
        manifest_file=sample_manifest_file,
        manifest_label="sample_manifest_file",
        matrix_file=quant_matrix_file,
        matrix_label="quant_matrix_file",
        x_request_id=x_request_id,
    )


@router.post("/analyses/metabolomics", status_code=201)
async def create_metabolomics_analysis(
    metadata_json: str = Form(...),
    sample_manifest_file: UploadFile = File(...),
    quant_matrix_file: UploadFile = File(...),
    x_request_id: str | None = Header(default=None),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    return await _ingest_multiomics_upload(
        db=db,
        actor=actor,
        modality="metabolomics",
        metadata_cls=MetabolomicsAnalysisMetadata,
        metadata_json=metadata_json,
        manifest_file=sample_manifest_file,
        manifest_label="sample_manifest_file",
        matrix_file=quant_matrix_file,
        matrix_label="quant_matrix_file",
        x_request_id=x_request_id,
    )


@router.post("/analyses/lipidomics", status_code=201)
async def create_lipidomics_analysis(
    metadata_json: str = Form(...),
    sample_manifest_file: UploadFile = File(...),
    quant_matrix_file: UploadFile = File(...),
    x_request_id: str | None = Header(default=None),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    return await _ingest_multiomics_upload(
        db=db,
        actor=actor,
        modality="lipidomics",
        metadata_cls=LipidomicsAnalysisMetadata,
        metadata_json=metadata_json,
        manifest_file=sample_manifest_file,
        manifest_label="sample_manifest_file",
        matrix_file=quant_matrix_file,
        matrix_label="quant_matrix_file",
        x_request_id=x_request_id,
    )


@router.post("/analyses/single-cell", status_code=201)
async def create_single_cell_analysis(
    metadata_json: str = Form(...),
    cell_manifest_file: UploadFile = File(...),
    counts_matrix_file: UploadFile = File(...),
    x_request_id: str | None = Header(default=None),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    return await _ingest_multiomics_upload(
        db=db,
        actor=actor,
        modality="single_cell",
        metadata_cls=SingleCellPseudobulkMetadata,
        metadata_json=metadata_json,
        manifest_file=cell_manifest_file,
        manifest_label="cell_manifest_file",
        matrix_file=counts_matrix_file,
        matrix_label="counts_matrix_file",
        x_request_id=x_request_id,
    )


@router.post("/analyses/spatial-omics", status_code=201)
async def create_spatial_omics_analysis(
    metadata_json: str = Form(...),
    spatial_manifest_file: UploadFile = File(...),
    spot_counts_file: UploadFile = File(...),
    x_request_id: str | None = Header(default=None),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    return await _ingest_multiomics_upload(
        db=db,
        actor=actor,
        modality="spatial_omics",
        metadata_cls=SpatialOmicsAnalysisMetadata,
        metadata_json=metadata_json,
        manifest_file=spatial_manifest_file,
        manifest_label="spatial_manifest_file",
        matrix_file=spot_counts_file,
        matrix_label="spot_counts_file",
        x_request_id=x_request_id,
    )


@router.get("/analyses")
def get_multiomics_analyses(
    dataset_id: str | None = Query(default=None),
    modality: Literal[
        "genomics",
        "epigenomics",
        "transcriptomics",
        "proteomics",
        "metabolomics",
        "lipidomics",
        "single_cell",
        "spatial_omics",
    ] | None = Query(default=None),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    items = list_multiomics_analyses(db, dataset_id=dataset_id, modality=modality)
    return {
        "total": len(items),
        "items": items,
        "clinical_use_authorized": False,
        "requested_by": actor.username,
    }


@router.get("/analyses/{analysis_id}")
def get_single_multiomics_analysis(
    analysis_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    result = get_multiomics_analysis(db, analysis_id)
    result["requested_by"] = actor.username
    return result
