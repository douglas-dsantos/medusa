from __future__ import annotations

import json
from datetime import timezone
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, UploadFile
from pydantic import Field, ValidationError, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from medusa.biology.integrated.registry import ensure_model_versions
from medusa.biology.persistence import get_run, run_to_dict
from medusa.config import settings
from medusa.database import get_session
from medusa.domain.models import (
    Dataset, EvidenceClaim, ModelVersion, VariableDefinition,
    TranscriptomicsAnalysis, TranscriptomicsAnalysisLink, TranscriptomicsInterpretiveAudit,
)
from medusa.domain.services import add_audit
from medusa.security import Actor, require_roles

from .attenuation import (
    audit_cross_layer_concordance,
    audit_report_digest,
    evaluate_condition_replicate_dispersion,
    evaluate_cross_arm_effect_scaling,
    evaluate_multi_arm_epistasis_decomposition,
    evaluate_perturbation_attenuation,
    evaluate_replicate_dispersion_leverage,
    evaluate_correlated_disjoint_eiv_audit,
    evaluate_correlated_residual_bifurcation_audit,
    evaluate_sample_covariance_vif_bifurcation,
    evaluate_selection_free_affine_scaling,
)
from .contracts import StrictModel, TranscriptomicsMetadata
from .gse134986_reports import collect_gse134986_ri_reports, get_gse134986_ri_report_detail
from .pipeline import (
    SIGNATURES,
    analysis_digest,
    canonical_json,
    execute_transcriptomics_pipeline,
    parse_differential_results,
    parse_expression_matrix,
    parse_gmt_bytes,
    parse_sample_manifest,
)
from .storage import (
    MAX_DIFFERENTIAL_BYTES, MAX_EXPRESSION_BYTES, MAX_GENE_SETS_BYTES,
    MAX_SAMPLE_MANIFEST_BYTES, delete_artifacts, persist_artifacts, storage_root, verify_artifacts,
)

router = APIRouter(prefix="/biology/transcriptomics", tags=["transcriptomics-research"])


class InterpretiveAuditIn(StrictModel):
    audit_id: str | None = Field(default=None, min_length=6, max_length=120, pattern=r"^TXA-[A-Za-z0-9][A-Za-z0-9_-]{2,112}$")
    analysis_id: str = Field(min_length=6, max_length=120, pattern=r"^TX-[A-Za-z0-9][A-Za-z0-9_-]{2,112}$")
    baseline_contrast_id: str = Field(min_length=2, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
    perturbed_contrast_id: str = Field(min_length=2, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
    interaction_contrast_id: str | None = Field(default=None, min_length=2, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
    baseline_run_id: str | None = Field(default=None, min_length=3, max_length=120)
    perturbed_run_id: str | None = Field(default=None, min_length=3, max_length=120)
    fdr_threshold: float = Field(default=0.05, gt=0.0, lt=1.0)
    absolute_log2_fold_change_threshold: float = Field(default=0.0, ge=0.0, le=100.0)
    include_uploaded_gene_sets: bool = False
    confounder_contrast_id: str | None = Field(
        default=None, min_length=2, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$"
    )
    basal_perturbation_contrast_id: str | None = Field(
        default=None, min_length=2, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$"
    )

    @model_validator(mode="after")
    def validate_audit_contract(self):
        if self.baseline_contrast_id == self.perturbed_contrast_id:
            raise ValueError("baseline_contrast_id and perturbed_contrast_id must differ")
        if self.interaction_contrast_id and self.interaction_contrast_id in {
            self.baseline_contrast_id, self.perturbed_contrast_id
        }:
            raise ValueError("interaction_contrast_id must differ from baseline_contrast_id and perturbed_contrast_id")
        if self.confounder_contrast_id and self.confounder_contrast_id in {
            self.baseline_contrast_id, self.perturbed_contrast_id
        }:
            raise ValueError("confounder_contrast_id must differ from baseline_contrast_id and perturbed_contrast_id")
        if self.basal_perturbation_contrast_id and self.basal_perturbation_contrast_id in {
            c
            for c in (
                self.baseline_contrast_id,
                self.perturbed_contrast_id,
                self.interaction_contrast_id,
                self.confounder_contrast_id,
            )
            if c
        }:
            raise ValueError(
                "basal_perturbation_contrast_id must differ from baseline, perturbed, interaction, and confounder contrasts"
            )
        if (self.baseline_run_id is None) != (self.perturbed_run_id is None):
            raise ValueError("baseline_run_id and perturbed_run_id must both be provided or both be omitted")
        if self.baseline_run_id and self.baseline_run_id == self.perturbed_run_id:
            raise ValueError("baseline_run_id and perturbed_run_id must be distinct")
        return self


class EpistasisArmIn(StrictModel):
    arm_id: str = Field(min_length=2, max_length=60, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
    perturbed_contrast_id: str = Field(min_length=2, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
    interaction_contrast_id: str = Field(min_length=2, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
    basal_perturbation_contrast_id: str | None = Field(
        default=None, min_length=2, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$"
    )


def _validate_unique_arm_contrasts(arms: list[EpistasisArmIn], initial_used: set[str]) -> None:
    arm_ids = [arm.arm_id for arm in arms]
    if len(set(arm_ids)) != len(arm_ids):
        raise ValueError("arms arm_id values must be unique")
    used = set(initial_used)
    for arm in arms:
        for cid in (arm.perturbed_contrast_id, arm.interaction_contrast_id, arm.basal_perturbation_contrast_id):
            if not cid:
                continue
            if cid in used:
                raise ValueError(f"Contrast '{cid}' is duplicated across roles or arms")
            used.add(cid)


class EpistasisDecompositionIn(StrictModel):
    audit_id: str | None = Field(default=None, min_length=6, max_length=120, pattern=r"^TXE-[A-Za-z0-9][A-Za-z0-9_-]{2,112}$")
    analysis_id: str = Field(min_length=6, max_length=120, pattern=r"^TX-[A-Za-z0-9][A-Za-z0-9_-]{2,112}$")
    baseline_contrast_id: str = Field(min_length=2, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
    arms: list[EpistasisArmIn] = Field(min_length=2, max_length=6)
    confounder_contrast_id: str | None = Field(
        default=None, min_length=2, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$"
    )
    fdr_threshold: float = Field(default=0.05, gt=0.0, lt=1.0)
    absolute_log2_fold_change_threshold: float = Field(default=0.0, ge=0.0, le=100.0)
    subthreshold_padj_cutoff: float = Field(default=0.20, gt=0.0, lt=1.0)
    include_uploaded_gene_sets: bool = False

    @model_validator(mode="after")
    def validate_epistasis_contract(self):
        if self.subthreshold_padj_cutoff < self.fdr_threshold:
            raise ValueError("subthreshold_padj_cutoff must be greater than or equal to fdr_threshold")
        if self.confounder_contrast_id and self.confounder_contrast_id == self.baseline_contrast_id:
            raise ValueError("confounder_contrast_id must differ from baseline_contrast_id")
        _validate_unique_arm_contrasts(self.arms, {c for c in (self.baseline_contrast_id, self.confounder_contrast_id) if c})
        return self


class ReplicateDispersionAuditIn(StrictModel):
    audit_id: str | None = Field(default=None, min_length=6, max_length=120, pattern=r"^TXV-[A-Za-z0-9][A-Za-z0-9_-]{2,112}$")
    analysis_id: str = Field(min_length=6, max_length=120, pattern=r"^TX-[A-Za-z0-9][A-Za-z0-9_-]{2,112}$")
    reference_condition: str | None = Field(default=None, min_length=1, max_length=120)
    min_global_mean: float = Field(default=5.0, ge=0.0, le=1_000_000.0)
    heteroscedastic_variance_ratio_threshold: float = Field(default=1.5, gt=1.0, le=100.0)
    include_uploaded_gene_sets: bool = False


class EffectScalingAuditIn(StrictModel):
    audit_id: str | None = Field(default=None, min_length=6, max_length=120, pattern=r"^TXS-[A-Za-z0-9][A-Za-z0-9_-]{2,112}$")
    analysis_id: str = Field(min_length=6, max_length=120, pattern=r"^TX-[A-Za-z0-9][A-Za-z0-9_-]{2,112}$")
    baseline_contrast_id: str = Field(min_length=2, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
    arms: list[EpistasisArmIn] = Field(min_length=2, max_length=6)
    fdr_threshold: float = Field(default=0.05, gt=0.0, lt=1.0)
    absolute_log2_fold_change_threshold: float = Field(default=0.0, ge=0.0, le=100.0)
    include_uploaded_gene_sets: bool = False

    @model_validator(mode="after")
    def validate_scaling_contract(self):
        _validate_unique_arm_contrasts(self.arms, {self.baseline_contrast_id})
        return self


class ReplicateLeverageAuditIn(StrictModel):
    audit_id: str | None = Field(default=None, min_length=6, max_length=120, pattern=r"^TXL-[A-Za-z0-9][A-Za-z0-9_-]{2,112}$")
    analysis_id: str = Field(min_length=6, max_length=120, pattern=r"^TX-[A-Za-z0-9][A-Za-z0-9_-]{2,112}$")
    reference_condition: str | None = Field(default=None, min_length=1, max_length=120)
    min_global_mean: float = Field(default=5.0, ge=0.0, le=1_000_000.0)
    heteroscedastic_variance_ratio_threshold: float = Field(default=1.5, gt=1.0, le=100.0)
    extreme_deviation_log2_threshold: float = Field(default=4.0, gt=0.0, le=50.0)
    top_outlier_genes_limit: int = Field(default=10, ge=1, le=50)
    include_uploaded_gene_sets: bool = False


class AffineScalingAuditIn(StrictModel):
    audit_id: str | None = Field(default=None, min_length=6, max_length=120, pattern=r"^TXF-[A-Za-z0-9][A-Za-z0-9_-]{2,112}$")
    analysis_id: str = Field(min_length=6, max_length=120, pattern=r"^TX-[A-Za-z0-9][A-Za-z0-9_-]{2,112}$")
    baseline_contrast_id: str = Field(min_length=2, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
    arms: list[EpistasisArmIn] = Field(min_length=2, max_length=6)
    basal_perturbation_contrast_id: str | None = Field(
        default=None, min_length=2, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$"
    )
    fdr_threshold: float = Field(default=0.05, gt=0.0, lt=1.0)
    absolute_log2_fold_change_threshold: float = Field(default=0.0, ge=0.0, le=100.0)
    include_uploaded_gene_sets: bool = False

    @model_validator(mode="after")
    def validate_affine_scaling_contract(self):
        if self.basal_perturbation_contrast_id and self.basal_perturbation_contrast_id == self.baseline_contrast_id:
            raise ValueError("basal_perturbation_contrast_id must differ from baseline_contrast_id")
        forbidden = {c for c in (self.baseline_contrast_id, self.basal_perturbation_contrast_id) if c}
        _validate_unique_arm_contrasts(self.arms, forbidden)
        return self


def _request_id(value: str | None) -> str | None:
    return value.strip()[:160] if value and value.strip() else None


async def _read_upload(file: UploadFile | None, *, label: str, maximum: int, required: bool = False) -> bytes | None:
    if file is None:
        if required:
            raise HTTPException(422, f"{label} is required")
        return None
    data = await file.read(maximum + 1)
    await file.close()
    if len(data) > maximum:
        raise HTTPException(413, f"{label} exceeds the upload size limit ({maximum} bytes)")
    if not data:
        raise HTTPException(422, f"{label} is empty")
    return data


def _links_for_analysis(db: Session, metadata: TranscriptomicsMetadata, actor_id: str) -> list[dict]:
    links: list[dict] = []
    if metadata.model_version_ids:
        registered = set(ensure_model_versions(db, actor_id=actor_id))
        for model_id in metadata.model_version_ids:
            if model_id not in registered or db.get(ModelVersion, model_id) is None:
                raise HTTPException(422, f"Unknown or unsupported model_version_id: {model_id}")
            links.append({
                "link_id": f"TXL-{uuid4().hex[:20]}",
                "link_kind": "model_component",
                "model_version_id": model_id,
                "relation": "candidate_proxy_mapping",
                "context_json": {"mapping_status": "interpretive_only_not_calibration"},
                "rationale": "Model is linked as an interpretation target only; no model state or parameter is updated.",
                "created_by": actor_id,
            })
    for claim_id in metadata.evidence_claim_ids:
        claim = db.get(EvidenceClaim, claim_id)
        if claim is None:
            raise HTTPException(422, f"Unknown evidence claim_id: {claim_id}")
        links.append({
            "link_id": f"TXL-{uuid4().hex[:20]}",
            "link_kind": "evidence_context",
            "claim_id": claim_id,
            "relation": "background_context",
            "context_json": {
                "claim_status": claim.claim_status,
                "evidence_level": claim.evidence_level,
                "claim_type": claim.claim_type,
                "species": claim.species,
                "tissue_or_context": claim.tissue_or_context,
                "automatic_adjudication": False,
            },
            "rationale": "Claim linked for source context only; this analysis does not promote, curate or adjudicate the claim.",
            "created_by": actor_id,
        })
    for variable_code in metadata.variable_context_codes:
        variable = db.get(VariableDefinition, variable_code)
        if variable is None:
            raise HTTPException(422, f"Unknown Data Core variable_code: {variable_code}")
        links.append({
            "link_id": f"TXL-{uuid4().hex[:20]}",
            "link_kind": "variable_context",
            "variable_code": variable_code,
            "relation": "candidate_observable_context",
            "context_json": {
                "canonical_unit": variable.canonical_unit,
                "measurement_kind": variable.measurement_kind,
                "context_of_use": variable.context_of_use,
            },
            "rationale": "Variable linked as context only; no Measurement row is automatically created from transcriptomic scores.",
            "created_by": actor_id,
        })
    return links


def _analysis_digest_basis(
    *, analysis_id: str, dataset_id: str, data_scope: str, metadata: dict,
    sample_manifest: list[dict], qc_report: dict, result_report: dict,
    artifact_manifest: dict, links: list[dict],
) -> dict:
    stable_links = []
    for item in links:
        stable_links.append({key: item.get(key) for key in (
            "link_id", "link_kind", "model_version_id", "claim_id", "variable_code",
            "relation", "context_json", "rationale",
        )})
    stable_links.sort(key=lambda x: x["link_id"])
    return {
        "analysis_id": analysis_id,
        "dataset_id": dataset_id,
        "data_scope": data_scope,
        "metadata": metadata,
        "sample_manifest": sample_manifest,
        "qc_report": qc_report,
        "result_report": result_report,
        "artifact_manifest": artifact_manifest,
        "links": stable_links,
        "integration_release": "4.93.0-RI3",
    }


def _analysis_to_dict(db: Session, row: TranscriptomicsAnalysis) -> dict:
    links = db.scalars(
        select(TranscriptomicsAnalysisLink)
        .where(TranscriptomicsAnalysisLink.analysis_id == row.analysis_id)
        .order_by(TranscriptomicsAnalysisLink.link_id)
    ).all()
    link_dicts = [{
        "link_id": x.link_id,
        "link_kind": x.link_kind,
        "model_version_id": x.model_version_id,
        "claim_id": x.claim_id,
        "variable_code": x.variable_code,
        "relation": x.relation,
        "context": x.context_json,
        "rationale": x.rationale,
        "created_by": x.created_by,
        "created_at": x.created_at.replace(tzinfo=timezone.utc).isoformat() if x.created_at.tzinfo is None else x.created_at.isoformat(),
    } for x in links]
    # Digest links omit DB-only created_by/created_at fields; reconstruct the same canonical link shape.
    digest_links = [{
        "link_id": x.link_id,
        "link_kind": x.link_kind,
        "model_version_id": x.model_version_id,
        "claim_id": x.claim_id,
        "variable_code": x.variable_code,
        "relation": x.relation,
        "context_json": x.context_json,
        "rationale": x.rationale,
    } for x in links]
    basis = _analysis_digest_basis(
        analysis_id=row.analysis_id, dataset_id=row.dataset_id, data_scope=row.data_scope,
        metadata=row.metadata_json, sample_manifest=row.sample_manifest_json,
        qc_report=row.qc_report_json, result_report=row.result_report_json,
        artifact_manifest=row.artifact_manifest_json, links=digest_links,
    )
    created = row.created_at.replace(tzinfo=timezone.utc) if row.created_at.tzinfo is None else row.created_at
    return {
        "analysis_id": row.analysis_id,
        "dataset_id": row.dataset_id,
        "analysis_status": row.analysis_status,
        "data_scope": row.data_scope,
        "metadata": row.metadata_json,
        "sample_manifest": row.sample_manifest_json,
        "qc_report": row.qc_report_json,
        "results": row.result_report_json,
        "artifacts": row.artifact_manifest_json,
        "artifact_integrity": verify_artifacts(row.artifact_manifest_json),
        "analysis_digest": row.analysis_digest,
        "analysis_digest_valid": row.analysis_digest == analysis_digest(basis),
        "links": link_dicts,
        "created_by": row.created_by,
        "created_at": created.isoformat(),
        "immutable": True,
        "statistics_computed_by_medusa": False,
        "parameter_calibration_performed": False,
        "clinical_use_authorized": False,
    }


@router.get("")
def get_transcriptomics_status(
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    return {
        "integration_release": "4.93.0-RI3",
        "milestone_extension": "4.94.0-RI5",
        "latest_extension": "4.104.0-RI15",
        "supports_multi_contrast_ora": True,
        "supports_cross_contrast_attenuation_audit": True,
        "supports_unmatched_differential_gene_ids": True,
        "supports_panel_coherence_diagnostics": True,
        "supports_uploaded_gmt_attenuation_panels": True,
        "supports_confounder_specificity_audit": True,
        "supports_basal_perturbation_decomposition": True,
        "supports_epistasis_decomposition": True,
        "supports_replicate_dispersion_audit": True,
        "supports_cross_arm_effect_scaling_audit": True,
        "supports_replicate_leverage_audit": True,
        "supports_selection_free_affine_scaling_audit": True,
        "supports_correlated_disjoint_scaling_audit": True,
        "supports_residual_bifurcation_audit": True,
        "supports_sample_covariance_vif_bifurcation_audit": True,
        "statistics_computed_by_medusa": False,
        "parameter_calibration_performed": False,
        "clinical_use_authorized": False,
    }


@router.post("/analyses", status_code=201)
async def import_transcriptomics_analysis(
    metadata_json: str = Form(...),
    sample_manifest_file: UploadFile = File(...),
    expression_matrix_file: UploadFile = File(...),
    differential_results_file: UploadFile | None = File(default=None),
    gene_sets_file: UploadFile | None = File(default=None),
    ora_all_contrasts: bool = Form(default=False),
    x_request_id: str | None = Header(default=None),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    try:
        metadata = TranscriptomicsMetadata.model_validate_json(metadata_json)
    except ValidationError as exc:
        raise HTTPException(422, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(422, f"metadata_json is invalid: {exc}")

    dataset = db.get(Dataset, metadata.dataset_id)
    if dataset is None:
        raise HTTPException(422, f"Unknown dataset_id: {metadata.dataset_id}")
    if dataset.access_status != "approved":
        raise HTTPException(403, "Dataset is not approved for transcriptomics research")
    if dataset.source_type == "restricted_pseudonymized":
        raise HTTPException(403, "Restricted pseudonymized datasets are not accepted by this prototype endpoint")
    if dataset.source_type == "public_authorized":
        if not settings.allow_non_synthetic_data:
            raise HTTPException(403, "Non-synthetic datasets are disabled; complete institutional/legal/security review before enabling")
        if not dataset.authorization_reference or not dataset.license_reference:
            raise HTTPException(403, "Public dataset requires both authorization_reference and license_reference")
    elif dataset.source_type != "synthetic":
        raise HTTPException(403, "Unsupported dataset source_type")

    sample_bytes = await _read_upload(sample_manifest_file, label="sample_manifest.csv", maximum=MAX_SAMPLE_MANIFEST_BYTES, required=True)
    matrix_bytes = await _read_upload(expression_matrix_file, label="expression_matrix.csv", maximum=MAX_EXPRESSION_BYTES, required=True)
    differential_bytes = await _read_upload(differential_results_file, label="differential_results.csv", maximum=MAX_DIFFERENTIAL_BYTES)
    gene_sets_bytes = await _read_upload(gene_sets_file, label="gene_sets.gmt", maximum=MAX_GENE_SETS_BYTES)

    assert sample_bytes is not None and matrix_bytes is not None
    dataset_context = {
        "dataset_id": dataset.dataset_id,
        "dataset_name": dataset.name,
        "dataset_version": dataset.version,
        "source_type": dataset.source_type,
        "access_status": dataset.access_status,
        "authorization_reference": dataset.authorization_reference,
        "license_reference": dataset.license_reference,
        "protocol_code": dataset.protocol_code,
        "created_at": dataset.created_at.isoformat() if dataset.created_at else None,
    }
    try:
        report = execute_transcriptomics_pipeline(
            metadata=metadata,
            sample_manifest_bytes=sample_bytes,
            expression_matrix_bytes=matrix_bytes,
            dataset_context=dataset_context,
            differential_results_bytes=differential_bytes,
            gene_sets_bytes=gene_sets_bytes,
            ora_all_contrasts=ora_all_contrasts,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc))

    if db.get(TranscriptomicsAnalysis, metadata.analysis_id) is not None:
        raise HTTPException(409, "analysis_id already exists")
    try:
        links = _links_for_analysis(db, metadata, actor.username)
    except ValueError as exc:
        raise HTTPException(409, str(exc))

    artifacts_input = {
        "sample_manifest": sample_bytes,
        "expression_matrix": matrix_bytes,
        "differential_results": differential_bytes,
        "gene_sets": gene_sets_bytes,
    }
    try:
        artifact_manifest = persist_artifacts(metadata.analysis_id, artifacts_input)
    except FileExistsError:
        raise HTTPException(409, "Artifact directory already exists for this analysis_id")
    except OSError as exc:
        raise HTTPException(500, f"Could not persist transcriptomics artifacts: {exc}")

    report["calibration_gate"] = {
        **report["calibration_gate"],
        "data_scope": dataset.source_type,
        "dataset_id": dataset.dataset_id,
        "artifact_manifest_present": bool(artifact_manifest),
    }
    basis = _analysis_digest_basis(
        analysis_id=metadata.analysis_id, dataset_id=dataset.dataset_id,
        data_scope=dataset.source_type, metadata=metadata.model_dump(mode="json"),
        sample_manifest=report["sample_manifest"], qc_report=report["qc_report"],
        result_report=report, artifact_manifest=artifact_manifest, links=links,
    )
    digest = analysis_digest(basis)
    row = TranscriptomicsAnalysis(
        analysis_id=metadata.analysis_id,
        dataset_id=dataset.dataset_id,
        analysis_status="completed",
        data_scope=dataset.source_type,
        metadata_json=metadata.model_dump(mode="json"),
        sample_manifest_json=report["sample_manifest"],
        qc_report_json=report["qc_report"],
        result_report_json=report,
        artifact_manifest_json=artifact_manifest,
        analysis_digest=digest,
        created_by=actor.username,
    )
    db.add(row)
    for item in links:
        db.add(TranscriptomicsAnalysisLink(analysis_id=metadata.analysis_id, **item))
    add_audit(
        db,
        action="transcriptomics.analysis.imported",
        resource_type="transcriptomics_analysis",
        resource_id=metadata.analysis_id,
        reason="Transcriptomics matrix and analysis artifacts imported with provenance and calibration gate",
        request_id=_request_id(x_request_id),
        actor_id=actor.username,
        details={
            "dataset_id": dataset.dataset_id,
            "data_scope": dataset.source_type,
            "analysis_digest": digest,
            "artifact_count": len(artifact_manifest),
            "gene_count": report["gene_identity"]["gene_count"],
            "sample_count": report["qc_report"]["sample_count"],
            "calibration_gate": "blocked",
        },
    )
    try:
        db.commit()
        db.refresh(row)
    except IntegrityError:
        db.rollback()
        delete_artifacts(metadata.analysis_id)
        raise HTTPException(409, "Could not persist immutable transcriptomics analysis")
    except Exception:
        db.rollback()
        delete_artifacts(metadata.analysis_id)
        raise
    return _analysis_to_dict(db, row)


@router.get("/analyses/{analysis_id}")
def get_transcriptomics_analysis(
    analysis_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    row = db.get(TranscriptomicsAnalysis, analysis_id)
    if row is None:
        raise HTTPException(404, "Transcriptomics analysis not found")
    return _analysis_to_dict(db, row)


@router.get("/analyses")
def list_transcriptomics_analyses(
    dataset_id: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    stmt = select(TranscriptomicsAnalysis).order_by(TranscriptomicsAnalysis.created_at.desc()).limit(limit)
    if dataset_id:
        stmt = stmt.where(TranscriptomicsAnalysis.dataset_id == dataset_id)
    rows = db.scalars(stmt).all()
    return {"total_returned": len(rows), "items": [
        {"analysis_id": row.analysis_id, "dataset_id": row.dataset_id,
         "analysis_status": row.analysis_status, "data_scope": row.data_scope,
         "analysis_digest": row.analysis_digest, "created_by": row.created_by,
         "created_at": row.created_at.replace(tzinfo=timezone.utc).isoformat() if row.created_at.tzinfo is None else row.created_at.isoformat()}
        for row in rows
    ]}


def _read_stored_artifact(artifact_manifest: dict, key: str) -> bytes:
    item = artifact_manifest.get(key)
    if not item or "relative_path" not in item:
        raise HTTPException(422, f"Required transcriptomics artifact '{key}' is missing")
    root = storage_root()
    relative = Path(item["relative_path"])
    if relative.is_absolute() or ".." in relative.parts:
        raise HTTPException(409, f"Artifact '{key}' has an unsafe relative path")
    path = (root / relative).resolve()
    if root not in path.parents or not path.is_file():
        raise HTTPException(409, f"Artifact '{key}' is missing on disk")
    return path.read_bytes()


def _load_validated_ode_run(db: Session, run_id: str) -> dict:
    row = get_run(db, run_id)
    if row is None:
        raise HTTPException(404, f"Biological simulation run not found: {run_id}")
    run_dict = run_to_dict(row)
    if not run_dict["digest_valid"]:
        raise HTTPException(409, f"Biological simulation run failed digest integrity check: {run_id}")
    if row.module_code != "coupled_mqc_mtupr_isr":
        raise HTTPException(422, f"Biological run {run_id} must use module_code 'coupled_mqc_mtupr_isr'")
    return run_dict


def _audit_digest_basis(
    *,
    audit_id: str,
    analysis_id: str,
    dataset_id: str,
    data_scope: str,
    baseline_run_id: str | None,
    perturbed_run_id: str | None,
    baseline_contrast_id: str,
    perturbed_contrast_id: str,
    interaction_contrast_id: str | None,
    request_payload: dict,
    report: dict,
) -> dict:
    return {
        "audit_id": audit_id,
        "analysis_id": analysis_id,
        "dataset_id": dataset_id,
        "data_scope": data_scope,
        "baseline_run_id": baseline_run_id,
        "perturbed_run_id": perturbed_run_id,
        "baseline_contrast_id": baseline_contrast_id,
        "perturbed_contrast_id": perturbed_contrast_id,
        "interaction_contrast_id": interaction_contrast_id,
        "request": request_payload,
        "report": report,
        "integration_release": "4.94.0-RI5",
    }


def _audit_to_dict(row: TranscriptomicsInterpretiveAudit) -> dict:
    basis = _audit_digest_basis(
        audit_id=row.audit_id,
        analysis_id=row.analysis_id,
        dataset_id=row.dataset_id,
        data_scope=row.data_scope,
        baseline_run_id=row.baseline_run_id,
        perturbed_run_id=row.perturbed_run_id,
        baseline_contrast_id=row.baseline_contrast_id,
        perturbed_contrast_id=row.perturbed_contrast_id,
        interaction_contrast_id=row.interaction_contrast_id,
        request_payload=row.request_json,
        report=row.report_json,
    )
    created = row.created_at.replace(tzinfo=timezone.utc) if row.created_at.tzinfo is None else row.created_at
    return {
        "audit_id": row.audit_id,
        "analysis_id": row.analysis_id,
        "dataset_id": row.dataset_id,
        "data_scope": row.data_scope,
        "audit_status": row.audit_status,
        "baseline_contrast_id": row.baseline_contrast_id,
        "perturbed_contrast_id": row.perturbed_contrast_id,
        "interaction_contrast_id": row.interaction_contrast_id,
        "baseline_run_id": row.baseline_run_id,
        "perturbed_run_id": row.perturbed_run_id,
        "request": row.request_json,
        "report": row.report_json,
        "audit_digest": row.audit_digest,
        "audit_digest_valid": row.audit_digest == audit_report_digest(basis),
        "created_by": row.created_by,
        "created_at": created.isoformat(),
        "immutable": True,
        "statistics_computed_by_medusa": False,
        "parameter_calibration_performed": False,
        "clinical_use_authorized": False,
    }


def _load_analysis_artifacts_context(
    analysis: TranscriptomicsAnalysis,
    *,
    require_differential: bool,
    include_uploaded_gene_sets: bool,
) -> tuple[TranscriptomicsMetadata, list[dict], list[dict], dict[str, list[float]], dict | None, dict[str, dict]]:
    integrity = verify_artifacts(analysis.artifact_manifest_json)
    if not integrity["valid"]:
        raise HTTPException(409, "Stored transcriptomics artifacts failed integrity verification")
    if require_differential and "differential_results" not in analysis.artifact_manifest_json:
        raise HTTPException(422, "Transcriptomics analysis does not contain imported differential_results.csv")

    metadata = TranscriptomicsMetadata(**analysis.metadata_json)
    sample_bytes = _read_stored_artifact(analysis.artifact_manifest_json, "sample_manifest")
    matrix_bytes = _read_stored_artifact(analysis.artifact_manifest_json, "expression_matrix")
    panels: dict[str, dict] = {
        pid: {**spec, "panel_source": "builtin_candidate_signature"}
        for pid, spec in SIGNATURES.items()
    }
    if include_uploaded_gene_sets:
        if "gene_sets" not in analysis.artifact_manifest_json:
            raise HTTPException(422, "Transcriptomics analysis does not contain imported gene_sets.gmt")
        gmt_bytes = _read_stored_artifact(analysis.artifact_manifest_json, "gene_sets")
        for set_name, entry in parse_gmt_bytes(gmt_bytes).items():
            if set_name in panels:
                continue
            panels[set_name] = {
                "label": entry["description"] or set_name,
                "genes": entry["genes"],
                "candidate_model_proxy": None,
                "panel_source": "uploaded_gmt",
                "limitation": "Uploaded GMT panel evaluated descriptively for cross-contrast attenuation and specificity only.",
            }
    samples = parse_sample_manifest(sample_bytes)
    genes, matrix, _gene_report = parse_expression_matrix(matrix_bytes, samples, metadata.data_level)
    differential: dict | None = None
    if "differential_results" in analysis.artifact_manifest_json:
        diff_bytes = _read_stored_artifact(analysis.artifact_manifest_json, "differential_results")
        differential = parse_differential_results(diff_bytes, metadata, genes)
    return metadata, samples, genes, matrix, differential, panels


def _load_analysis_differential_and_panels(
    analysis: TranscriptomicsAnalysis,
    *,
    include_uploaded_gene_sets: bool,
) -> tuple[dict, dict[str, dict]]:
    _meta, _samples, _genes, _matrix, differential, panels = _load_analysis_artifacts_context(
        analysis,
        require_differential=True,
        include_uploaded_gene_sets=include_uploaded_gene_sets,
    )
    assert differential is not None
    return differential, panels


def _persist_interpretive_audit_record(
    *,
    db: Session,
    audit_id: str,
    analysis: TranscriptomicsAnalysis,
    baseline_run_id: str | None,
    perturbed_run_id: str | None,
    baseline_contrast_id: str,
    perturbed_contrast_id: str,
    interaction_contrast_id: str | None,
    request_payload: dict,
    report: dict,
    actor_id: str,
    x_request_id: str | None,
    action: str,
    reason: str,
    details: dict,
) -> dict:
    basis = _audit_digest_basis(
        audit_id=audit_id,
        analysis_id=analysis.analysis_id,
        dataset_id=analysis.dataset_id,
        data_scope=analysis.data_scope,
        baseline_run_id=baseline_run_id,
        perturbed_run_id=perturbed_run_id,
        baseline_contrast_id=baseline_contrast_id,
        perturbed_contrast_id=perturbed_contrast_id,
        interaction_contrast_id=interaction_contrast_id,
        request_payload=request_payload,
        report=report,
    )
    digest = audit_report_digest(basis)
    row = TranscriptomicsInterpretiveAudit(
        audit_id=audit_id,
        analysis_id=analysis.analysis_id,
        dataset_id=analysis.dataset_id,
        baseline_run_id=baseline_run_id,
        perturbed_run_id=perturbed_run_id,
        data_scope=analysis.data_scope,
        audit_status="completed",
        baseline_contrast_id=baseline_contrast_id,
        perturbed_contrast_id=perturbed_contrast_id,
        interaction_contrast_id=interaction_contrast_id,
        request_json=request_payload,
        report_json=report,
        audit_digest=digest,
        created_by=actor_id,
    )
    db.add(row)
    add_audit(
        db,
        action=action,
        resource_type="transcriptomics_interpretive_audit",
        resource_id=audit_id,
        reason=reason,
        request_id=_request_id(x_request_id),
        actor_id=actor_id,
        details={**details, "audit_digest": digest, "calibration_gate": "blocked"},
    )
    try:
        db.commit()
        db.refresh(row)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Could not persist immutable transcriptomics interpretive audit")
    except Exception:
        db.rollback()
        raise
    return _audit_to_dict(row)


@router.post("/audits", status_code=201)
def create_interpretive_audit(
    payload: InterpretiveAuditIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    audit_id = payload.audit_id or f"TXA-{uuid4().hex[:20]}"
    if db.get(TranscriptomicsInterpretiveAudit, audit_id) is not None:
        raise HTTPException(409, "audit_id already exists")

    analysis = db.get(TranscriptomicsAnalysis, payload.analysis_id)
    if analysis is None:
        raise HTTPException(404, "Transcriptomics analysis not found")

    baseline_run = _load_validated_ode_run(db, payload.baseline_run_id) if payload.baseline_run_id else None
    perturbed_run = _load_validated_ode_run(db, payload.perturbed_run_id) if payload.perturbed_run_id else None

    try:
        differential, panels = _load_analysis_differential_and_panels(
            analysis, include_uploaded_gene_sets=payload.include_uploaded_gene_sets
        )
        attenuation_report = evaluate_perturbation_attenuation(
            differential_report=differential,
            baseline_contrast_id=payload.baseline_contrast_id,
            perturbed_contrast_id=payload.perturbed_contrast_id,
            interaction_contrast_id=payload.interaction_contrast_id,
            confounder_contrast_id=payload.confounder_contrast_id,
            basal_perturbation_contrast_id=payload.basal_perturbation_contrast_id,
            fdr_threshold=payload.fdr_threshold,
            lfc_threshold=payload.absolute_log2_fold_change_threshold,
            gene_panels=panels,
        )
    except HTTPException:
        raise
    except (ValueError, ValidationError) as exc:
        raise HTTPException(422, str(exc))

    report = audit_cross_layer_concordance(
        analysis_id=analysis.analysis_id,
        dataset_id=analysis.dataset_id,
        data_scope=analysis.data_scope,
        attenuation_report=attenuation_report,
        baseline_run=baseline_run,
        perturbed_run=perturbed_run,
        baseline_run_id=payload.baseline_run_id,
        perturbed_run_id=payload.perturbed_run_id,
    )
    return _persist_interpretive_audit_record(
        db=db,
        audit_id=audit_id,
        analysis=analysis,
        baseline_run_id=payload.baseline_run_id,
        perturbed_run_id=payload.perturbed_run_id,
        baseline_contrast_id=payload.baseline_contrast_id,
        perturbed_contrast_id=payload.perturbed_contrast_id,
        interaction_contrast_id=payload.interaction_contrast_id,
        request_payload=payload.model_dump(mode="json"),
        report=report,
        actor_id=actor.username,
        x_request_id=x_request_id,
        action="transcriptomics.interpretive_audit.created",
        reason="Descriptive cross-contrast attenuation and qualitative ODE-proxy audit created",
        details={
            "analysis_id": analysis.analysis_id,
            "dataset_id": analysis.dataset_id,
            "baseline_contrast_id": payload.baseline_contrast_id,
            "perturbed_contrast_id": payload.perturbed_contrast_id,
            "interaction_contrast_id": payload.interaction_contrast_id,
            "confounder_contrast_id": payload.confounder_contrast_id,
            "basal_perturbation_contrast_id": payload.basal_perturbation_contrast_id,
            "include_uploaded_gene_sets": payload.include_uploaded_gene_sets,
            "baseline_run_id": payload.baseline_run_id,
            "perturbed_run_id": payload.perturbed_run_id,
        },
    )


@router.post("/epistasis-decomposition", status_code=201)
def create_epistasis_decomposition_audit(
    payload: EpistasisDecompositionIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    audit_id = payload.audit_id or f"TXE-{uuid4().hex[:20]}"
    if db.get(TranscriptomicsInterpretiveAudit, audit_id) is not None:
        raise HTTPException(409, "audit_id already exists")

    analysis = db.get(TranscriptomicsAnalysis, payload.analysis_id)
    if analysis is None:
        raise HTTPException(404, "Transcriptomics analysis not found")

    try:
        differential, panels = _load_analysis_differential_and_panels(
            analysis, include_uploaded_gene_sets=payload.include_uploaded_gene_sets
        )
        report = evaluate_multi_arm_epistasis_decomposition(
            analysis_id=analysis.analysis_id,
            dataset_id=analysis.dataset_id,
            data_scope=analysis.data_scope,
            differential_report=differential,
            baseline_contrast_id=payload.baseline_contrast_id,
            arms=[arm.model_dump(mode="json") for arm in payload.arms],
            confounder_contrast_id=payload.confounder_contrast_id,
            fdr_threshold=payload.fdr_threshold,
            lfc_threshold=payload.absolute_log2_fold_change_threshold,
            subthreshold_padj_cutoff=payload.subthreshold_padj_cutoff,
            gene_panels=panels,
        )
    except HTTPException:
        raise
    except (ValueError, ValidationError) as exc:
        raise HTTPException(422, str(exc))

    arm_tag = f"MULTI_ARM:{'+'.join(arm.arm_id for arm in payload.arms)}"[:160]
    return _persist_interpretive_audit_record(
        db=db,
        audit_id=audit_id,
        analysis=analysis,
        baseline_run_id=None,
        perturbed_run_id=None,
        baseline_contrast_id=payload.baseline_contrast_id,
        perturbed_contrast_id=arm_tag,
        interaction_contrast_id=payload.confounder_contrast_id,
        request_payload=payload.model_dump(mode="json"),
        report=report,
        actor_id=actor.username,
        x_request_id=x_request_id,
        action="transcriptomics.epistasis_decomposition.created",
        reason="Descriptive multi-arm basal-vs-stress epistasis decomposition audit created",
        details={
            "analysis_id": analysis.analysis_id,
            "dataset_id": analysis.dataset_id,
            "baseline_contrast_id": payload.baseline_contrast_id,
            "arm_ids": [arm.arm_id for arm in payload.arms],
            "confounder_contrast_id": payload.confounder_contrast_id,
            "include_uploaded_gene_sets": payload.include_uploaded_gene_sets,
        },
    )


@router.post("/replicate-dispersion", status_code=201)
def create_replicate_dispersion_audit(
    payload: ReplicateDispersionAuditIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    audit_id = payload.audit_id or f"TXV-{uuid4().hex[:20]}"
    if db.get(TranscriptomicsInterpretiveAudit, audit_id) is not None:
        raise HTTPException(409, "audit_id already exists")

    analysis = db.get(TranscriptomicsAnalysis, payload.analysis_id)
    if analysis is None:
        raise HTTPException(404, "Transcriptomics analysis not found")

    try:
        metadata, samples, genes, matrix, _differential, panels = _load_analysis_artifacts_context(
            analysis,
            require_differential=False,
            include_uploaded_gene_sets=payload.include_uploaded_gene_sets,
        )
        dispersion_report = evaluate_condition_replicate_dispersion(
            samples=samples,
            genes=genes,
            matrix=matrix,
            data_level=metadata.data_level,
            reference_condition=payload.reference_condition or metadata.reference_condition,
            min_global_mean=payload.min_global_mean,
            heteroscedastic_variance_ratio_threshold=payload.heteroscedastic_variance_ratio_threshold,
            gene_panels=panels,
        )
    except HTTPException:
        raise
    except (ValueError, ValidationError) as exc:
        raise HTTPException(422, str(exc))

    report = {
        "analysis_id": analysis.analysis_id,
        "dataset_id": analysis.dataset_id,
        "data_scope": analysis.data_scope,
        "replicate_dispersion": dispersion_report,
    }
    ref_tag = f"DISPERSION_REF:{dispersion_report['reference_condition']}"[:160]
    worst_tag = f"DISPERSION_MAX:{dispersion_report['max_variance_ratio_condition']}"[:160]
    scale_tag = f"SCALE:{dispersion_report['dispersion_scale']}"[:160]
    return _persist_interpretive_audit_record(
        db=db,
        audit_id=audit_id,
        analysis=analysis,
        baseline_run_id=None,
        perturbed_run_id=None,
        baseline_contrast_id=ref_tag,
        perturbed_contrast_id=worst_tag,
        interaction_contrast_id=scale_tag,
        request_payload=payload.model_dump(mode="json"),
        report=report,
        actor_id=actor.username,
        x_request_id=x_request_id,
        action="transcriptomics.replicate_dispersion.created",
        reason="Descriptive condition-wise replicate dispersion and heteroscedasticity audit created",
        details={
            "analysis_id": analysis.analysis_id,
            "dataset_id": analysis.dataset_id,
            "reference_condition": dispersion_report["reference_condition"],
            "max_variance_ratio_condition": dispersion_report["max_variance_ratio_condition"],
            "max_median_variance_ratio_vs_reference": dispersion_report["max_median_variance_ratio_vs_reference"],
        },
    )


@router.post("/effect-scaling", status_code=201)
def create_effect_scaling_audit(
    payload: EffectScalingAuditIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    audit_id = payload.audit_id or f"TXS-{uuid4().hex[:20]}"
    if db.get(TranscriptomicsInterpretiveAudit, audit_id) is not None:
        raise HTTPException(409, "audit_id already exists")

    analysis = db.get(TranscriptomicsAnalysis, payload.analysis_id)
    if analysis is None:
        raise HTTPException(404, "Transcriptomics analysis not found")

    try:
        differential, panels = _load_analysis_differential_and_panels(
            analysis, include_uploaded_gene_sets=payload.include_uploaded_gene_sets
        )
        scaling_report = evaluate_cross_arm_effect_scaling(
            differential_report=differential,
            baseline_contrast_id=payload.baseline_contrast_id,
            arms=[arm.model_dump() for arm in payload.arms],
            fdr_threshold=payload.fdr_threshold,
            lfc_threshold=payload.absolute_log2_fold_change_threshold,
            gene_panels=panels,
        )
    except HTTPException:
        raise
    except (ValueError, ValidationError) as exc:
        raise HTTPException(422, str(exc))

    report = {
        "analysis_id": analysis.analysis_id,
        "dataset_id": analysis.dataset_id,
        "data_scope": analysis.data_scope,
        "effect_scaling": scaling_report,
    }
    arm_tag = f"EIV_SCALING:{'+'.join(arm.arm_id for arm in payload.arms)}"[:160]
    return _persist_interpretive_audit_record(
        db=db,
        audit_id=audit_id,
        analysis=analysis,
        baseline_run_id=None,
        perturbed_run_id=None,
        baseline_contrast_id=payload.baseline_contrast_id,
        perturbed_contrast_id=arm_tag,
        interaction_contrast_id=None,
        request_payload=payload.model_dump(mode="json"),
        report=report,
        actor_id=actor.username,
        x_request_id=x_request_id,
        action="transcriptomics.effect_scaling.created",
        reason="Descriptive lfcSE-aware cross-arm EIV effect scaling audit created",
        details={
            "analysis_id": analysis.analysis_id,
            "dataset_id": analysis.dataset_id,
            "baseline_contrast_id": payload.baseline_contrast_id,
            "arm_ids": [arm.arm_id for arm in payload.arms],
            "include_uploaded_gene_sets": payload.include_uploaded_gene_sets,
        },
    )


@router.post("/replicate-leverage", status_code=201)
def create_replicate_leverage_audit(
    payload: ReplicateLeverageAuditIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    audit_id = payload.audit_id or f"TXL-{uuid4().hex[:20]}"
    if db.get(TranscriptomicsInterpretiveAudit, audit_id) is not None:
        raise HTTPException(409, "audit_id already exists")

    analysis = db.get(TranscriptomicsAnalysis, payload.analysis_id)
    if analysis is None:
        raise HTTPException(404, "Transcriptomics analysis not found")

    try:
        metadata, samples, genes, matrix, _differential, panels = _load_analysis_artifacts_context(
            analysis,
            require_differential=False,
            include_uploaded_gene_sets=payload.include_uploaded_gene_sets,
        )
        leverage_report = evaluate_replicate_dispersion_leverage(
            samples=samples,
            genes=genes,
            matrix=matrix,
            data_level=metadata.data_level,
            reference_condition=payload.reference_condition or metadata.reference_condition,
            min_global_mean=payload.min_global_mean,
            heteroscedastic_variance_ratio_threshold=payload.heteroscedastic_variance_ratio_threshold,
            extreme_deviation_log2_threshold=payload.extreme_deviation_log2_threshold,
            top_outlier_genes_limit=payload.top_outlier_genes_limit,
            gene_panels=panels,
        )
    except HTTPException:
        raise
    except (ValueError, ValidationError) as exc:
        raise HTTPException(422, str(exc))

    report = {
        "analysis_id": analysis.analysis_id,
        "dataset_id": analysis.dataset_id,
        "data_scope": analysis.data_scope,
        "replicate_leverage": leverage_report,
    }
    drivers = leverage_report["summary"]["single_replicate_dispersion_drivers"]
    ref_tag = f"LEVERAGE_REF:{leverage_report['reference_condition']}"[:160]
    drv_tag = (
        f"LEVERAGE_DRIVER:{drivers[0]['condition']}:{drivers[0]['omitted_sample_id']}"[:160]
        if drivers
        else "LEVERAGE_DRIVER:none"
    )
    scale_tag = f"SCALE:{leverage_report['dispersion_scale']}"[:160]
    return _persist_interpretive_audit_record(
        db=db,
        audit_id=audit_id,
        analysis=analysis,
        baseline_run_id=None,
        perturbed_run_id=None,
        baseline_contrast_id=ref_tag,
        perturbed_contrast_id=drv_tag,
        interaction_contrast_id=scale_tag,
        request_payload=payload.model_dump(mode="json"),
        report=report,
        actor_id=actor.username,
        x_request_id=x_request_id,
        action="transcriptomics.replicate_leverage.created",
        reason="Descriptive Leave-One-Sample-Out replicate dispersion leverage audit created",
        details={
            "analysis_id": analysis.analysis_id,
            "dataset_id": analysis.dataset_id,
            "reference_condition": leverage_report["reference_condition"],
            "single_replicate_driver_count": len(drivers),
            "include_uploaded_gene_sets": payload.include_uploaded_gene_sets,
        },
    )


@router.post("/affine-scaling", status_code=201)
def create_affine_scaling_audit(
    payload: AffineScalingAuditIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    audit_id = payload.audit_id or f"TXF-{uuid4().hex[:20]}"
    if db.get(TranscriptomicsInterpretiveAudit, audit_id) is not None:
        raise HTTPException(409, "audit_id already exists")

    analysis = db.get(TranscriptomicsAnalysis, payload.analysis_id)
    if analysis is None:
        raise HTTPException(404, "Transcriptomics analysis not found")

    try:
        differential, panels = _load_analysis_differential_and_panels(
            analysis, include_uploaded_gene_sets=payload.include_uploaded_gene_sets
        )
        affine_report = evaluate_selection_free_affine_scaling(
            differential_report=differential,
            baseline_contrast_id=payload.baseline_contrast_id,
            arms=[arm.model_dump() for arm in payload.arms],
            basal_perturbation_contrast_id=payload.basal_perturbation_contrast_id,
            fdr_threshold=payload.fdr_threshold,
            lfc_threshold=payload.absolute_log2_fold_change_threshold,
            gene_panels=panels,
        )
    except HTTPException:
        raise
    except (ValueError, ValidationError) as exc:
        raise HTTPException(422, str(exc))

    report = {
        "analysis_id": analysis.analysis_id,
        "dataset_id": analysis.dataset_id,
        "data_scope": analysis.data_scope,
        "affine_scaling": affine_report,
    }
    arm_tag = f"AFFINE_EIV:{'+'.join(arm.arm_id for arm in payload.arms)}"[:160]
    return _persist_interpretive_audit_record(
        db=db,
        audit_id=audit_id,
        analysis=analysis,
        baseline_run_id=None,
        perturbed_run_id=None,
        baseline_contrast_id=payload.baseline_contrast_id,
        perturbed_contrast_id=arm_tag,
        interaction_contrast_id=payload.basal_perturbation_contrast_id,
        request_payload=payload.model_dump(mode="json"),
        report=report,
        actor_id=actor.username,
        x_request_id=x_request_id,
        action="transcriptomics.affine_scaling.created",
        reason="Descriptive selection-free orthogonal-conditioning affine EIV scaling audit created",
        details={
            "analysis_id": analysis.analysis_id,
            "dataset_id": analysis.dataset_id,
            "baseline_contrast_id": payload.baseline_contrast_id,
            "basal_perturbation_contrast_id": payload.basal_perturbation_contrast_id,
            "arm_ids": [arm.arm_id for arm in payload.arms],
            "include_uploaded_gene_sets": payload.include_uploaded_gene_sets,
        },
    )


@router.get("/audits/{audit_id}")
def get_interpretive_audit(
    audit_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    row = db.get(TranscriptomicsInterpretiveAudit, audit_id)
    if row is None:
        raise HTTPException(404, "Transcriptomics interpretive audit not found")
    return _audit_to_dict(row)


class CorrelatedDisjointScalingAuditIn(StrictModel):
    audit_id: str | None = Field(default=None, min_length=6, max_length=120, pattern=r"^TXD-[A-Za-z0-9][A-Za-z0-9_-]{2,112}$")
    analysis_id: str = Field(min_length=6, max_length=120, pattern=r"^TX-[A-Za-z0-9][A-Za-z0-9_-]{2,112}$")
    baseline_contrast_id: str = Field(min_length=2, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
    arms: list[EpistasisArmIn] = Field(min_length=2, max_length=6)
    reference_condition: str | None = Field(default=None, min_length=1, max_length=120)
    omitted_sample_ids: list[str] | None = None
    auto_omit_leverage_drivers: bool = True
    min_global_mean: float = Field(default=5.0, ge=0.0, le=1_000_000.0)
    heteroscedastic_variance_ratio_threshold: float = Field(default=1.5, gt=1.0, le=100.0)
    fdr_threshold: float = Field(default=0.05, gt=0.0, lt=1.0)
    absolute_log2_fold_change_threshold: float = Field(default=0.0, ge=0.0, le=100.0)
    include_uploaded_gene_sets: bool = False

    @model_validator(mode="after")
    def validate_correlated_disjoint_contract(self):
        _validate_unique_arm_contrasts(self.arms, {self.baseline_contrast_id})
        if self.omitted_sample_ids is not None and len(set(self.omitted_sample_ids)) != len(self.omitted_sample_ids):
            raise ValueError("omitted_sample_ids entries must be unique")
        return self


@router.post("/correlated-disjoint-scaling", status_code=201)
def create_correlated_disjoint_scaling_audit(
    payload: CorrelatedDisjointScalingAuditIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    audit_id = payload.audit_id or f"TXD-{uuid4().hex[:20]}"
    if db.get(TranscriptomicsInterpretiveAudit, audit_id) is not None:
        raise HTTPException(409, "audit_id already exists")

    analysis = db.get(TranscriptomicsAnalysis, payload.analysis_id)
    if analysis is None:
        raise HTTPException(404, "Transcriptomics analysis not found")

    try:
        metadata, samples, genes, matrix, differential, panels = _load_analysis_artifacts_context(
            analysis,
            require_differential=True,
            include_uploaded_gene_sets=payload.include_uploaded_gene_sets,
        )
        assert differential is not None
        cd_report = evaluate_correlated_disjoint_eiv_audit(
            differential_report=differential,
            baseline_contrast_id=payload.baseline_contrast_id,
            arms=[arm.model_dump() for arm in payload.arms],
            samples=samples,
            genes=genes,
            matrix=matrix,
            data_level=metadata.data_level,
            reference_condition=payload.reference_condition,
            omitted_sample_ids=payload.omitted_sample_ids,
            auto_omit_leverage_drivers=payload.auto_omit_leverage_drivers,
            min_global_mean=payload.min_global_mean,
            heteroscedastic_variance_ratio_threshold=payload.heteroscedastic_variance_ratio_threshold,
            fdr_threshold=payload.fdr_threshold,
            absolute_log2_fold_change_threshold=payload.absolute_log2_fold_change_threshold,
            gene_panels=panels,
        )
    except HTTPException:
        raise
    except (ValueError, ValidationError) as exc:
        raise HTTPException(422, str(exc))

    report = {
        "analysis_id": analysis.analysis_id,
        "dataset_id": analysis.dataset_id,
        "data_scope": analysis.data_scope,
        "correlated_disjoint_scaling": cd_report,
    }
    arm_tag = f"CORR_DISJOINT_EIV:{'+'.join(arm.arm_id for arm in payload.arms)}"[:160]
    return _persist_interpretive_audit_record(
        db=db,
        audit_id=audit_id,
        analysis=analysis,
        baseline_run_id=None,
        perturbed_run_id=None,
        baseline_contrast_id=payload.baseline_contrast_id,
        perturbed_contrast_id=arm_tag,
        interaction_contrast_id=None,
        request_payload=payload.model_dump(mode="json"),
        report=report,
        actor_id=actor.username,
        x_request_id=x_request_id,
        action="transcriptomics.correlated_disjoint_scaling.created",
        reason="Correlated shared-control York EIV, disjoint stress scaling, and LOSO audit created",
        details={
            "analysis_id": analysis.analysis_id,
            "dataset_id": analysis.dataset_id,
            "baseline_contrast_id": payload.baseline_contrast_id,
            "arm_ids": [arm.arm_id for arm in payload.arms],
            "effective_omitted_sample_ids": cd_report["loso_matrix_sensitivity"]["effective_omitted_sample_ids"],
        },
    )


class ResidualBifurcationAuditIn(StrictModel):
    audit_id: str | None = Field(default=None, min_length=6, max_length=120, pattern=r"^TXR-[A-Za-z0-9][A-Za-z0-9_-]{2,112}$")
    analysis_id: str = Field(min_length=6, max_length=120, pattern=r"^TX-[A-Za-z0-9][A-Za-z0-9_-]{2,112}$")
    baseline_contrast_id: str = Field(min_length=2, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
    arms: list[EpistasisArmIn] = Field(min_length=2, max_length=6)
    reference_analysis_id: str | None = Field(default=None, min_length=6, max_length=120, pattern=r"^TX-[A-Za-z0-9][A-Za-z0-9_-]{2,112}$")
    reference_label: str | None = Field(default=None, min_length=2, max_length=80)
    fdr_threshold: float = Field(default=0.05, gt=0.0, lt=1.0)
    absolute_log2_fold_change_threshold: float = Field(default=0.0, ge=0.0, le=100.0)
    z_outlier_threshold: float = Field(default=3.0, ge=1.5, le=10.0)
    top_drivers_limit: int = Field(default=15, ge=3, le=50)
    include_uploaded_gene_sets: bool = False

    @model_validator(mode="after")
    def validate_residual_bifurcation_contract(self):
        _validate_unique_arm_contrasts(self.arms, {self.baseline_contrast_id})
        if self.reference_analysis_id and self.reference_analysis_id == self.analysis_id:
            raise ValueError("reference_analysis_id must differ from analysis_id")
        return self


@router.post("/residual-bifurcation", status_code=201)
def create_residual_bifurcation_audit(
    payload: ResidualBifurcationAuditIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    audit_id = payload.audit_id or f"TXR-{uuid4().hex[:20]}"
    if db.get(TranscriptomicsInterpretiveAudit, audit_id) is not None:
        raise HTTPException(409, "audit_id already exists")

    analysis = db.get(TranscriptomicsAnalysis, payload.analysis_id)
    if analysis is None:
        raise HTTPException(404, "Transcriptomics analysis not found")

    ref_diff = None
    if payload.reference_analysis_id:
        ref_analysis = db.get(TranscriptomicsAnalysis, payload.reference_analysis_id)
        if ref_analysis is None:
            raise HTTPException(404, f"Reference transcriptomics analysis not found: {payload.reference_analysis_id}")
        _, _, _, _, ref_diff, _ = _load_analysis_artifacts_context(
            ref_analysis,
            require_differential=True,
            include_uploaded_gene_sets=False,
        )

    try:
        differential, panels = _load_analysis_differential_and_panels(
            analysis, include_uploaded_gene_sets=payload.include_uploaded_gene_sets
        )
        rb_report = evaluate_correlated_residual_bifurcation_audit(
            differential_report=differential,
            baseline_contrast_id=payload.baseline_contrast_id,
            arms=[arm.model_dump() for arm in payload.arms],
            fdr_threshold=payload.fdr_threshold,
            absolute_log2_fold_change_threshold=payload.absolute_log2_fold_change_threshold,
            z_outlier_threshold=payload.z_outlier_threshold,
            top_drivers_limit=payload.top_drivers_limit,
            gene_panels=panels,
            reference_differential_report=ref_diff,
            reference_label=payload.reference_label or payload.reference_analysis_id,
        )
    except HTTPException:
        raise
    except (ValueError, ValidationError) as exc:
        raise HTTPException(422, str(exc))

    report = {
        "analysis_id": analysis.analysis_id,
        "dataset_id": analysis.dataset_id,
        "data_scope": analysis.data_scope,
        "residual_bifurcation": rb_report,
    }
    arm_tag = f"RESIDUAL_BIF:{'+'.join(arm.arm_id for arm in payload.arms)}"[:160]
    return _persist_interpretive_audit_record(
        db=db,
        audit_id=audit_id,
        analysis=analysis,
        baseline_run_id=None,
        perturbed_run_id=None,
        baseline_contrast_id=payload.baseline_contrast_id,
        perturbed_contrast_id=arm_tag,
        interaction_contrast_id=(payload.reference_analysis_id[:160] if payload.reference_analysis_id else None),
        request_payload=payload.model_dump(mode="json"),
        report=report,
        actor_id=actor.username,
        x_request_id=x_request_id,
        action="transcriptomics.residual_bifurcation.created",
        reason="Correlated DL random-effects EIV, outlier trimming, and module residual localization audit created",
        details={
            "analysis_id": analysis.analysis_id,
            "dataset_id": analysis.dataset_id,
            "baseline_contrast_id": payload.baseline_contrast_id,
            "arm_ids": [arm.arm_id for arm in payload.arms],
            "reference_analysis_id": payload.reference_analysis_id,
        },
    )


class SampleCovarianceVifAuditIn(StrictModel):
    audit_id: str | None = Field(default=None, min_length=6, max_length=120, pattern=r"^TXC-[A-Za-z0-9][A-Za-z0-9_-]{2,112}$")
    analysis_id: str = Field(min_length=6, max_length=120, pattern=r"^TX-[A-Za-z0-9][A-Za-z0-9_-]{2,112}$")
    baseline_contrast_id: str = Field(min_length=2, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
    arms: list[EpistasisArmIn] = Field(min_length=2, max_length=6)
    reference_analysis_id: str | None = Field(default=None, min_length=6, max_length=120, pattern=r"^TX-[A-Za-z0-9][A-Za-z0-9_-]{2,112}$")
    reference_label: str | None = Field(default=None, min_length=2, max_length=80)
    reference_condition: str | None = Field(default=None, min_length=1, max_length=120)
    fdr_threshold: float = Field(default=0.05, gt=0.0, lt=1.0)
    absolute_log2_fold_change_threshold: float = Field(default=0.0, ge=0.0, le=100.0)
    z_outlier_threshold: float = Field(default=3.0, ge=1.5, le=10.0)
    top_drivers_limit: int = Field(default=15, ge=3, le=50)
    min_global_mean: float = Field(default=0.0, ge=0.0, le=50.0)
    include_uploaded_gene_sets: bool = False

    @model_validator(mode="after")
    def validate_sample_cov_vif_contract(self):
        _validate_unique_arm_contrasts(self.arms, {self.baseline_contrast_id})
        if self.reference_analysis_id and self.reference_analysis_id == self.analysis_id:
            raise ValueError("reference_analysis_id must differ from analysis_id")
        return self


@router.post("/correlated-panel-vif-bifurcation", status_code=201)
def create_sample_covariance_vif_audit(
    payload: SampleCovarianceVifAuditIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    audit_id = payload.audit_id or f"TXC-{uuid4().hex[:20]}"
    if db.get(TranscriptomicsInterpretiveAudit, audit_id) is not None:
        raise HTTPException(409, "audit_id already exists")

    analysis = db.get(TranscriptomicsAnalysis, payload.analysis_id)
    if analysis is None:
        raise HTTPException(404, "Transcriptomics analysis not found")

    ref_diff = None
    if payload.reference_analysis_id:
        ref_analysis = db.get(TranscriptomicsAnalysis, payload.reference_analysis_id)
        if ref_analysis is None:
            raise HTTPException(404, f"Reference transcriptomics analysis not found: {payload.reference_analysis_id}")
        _, _, _, _, ref_diff, _ = _load_analysis_artifacts_context(
            ref_analysis,
            require_differential=True,
            include_uploaded_gene_sets=False,
        )

    try:
        metadata, samples, genes, matrix, differential, panels = _load_analysis_artifacts_context(
            analysis,
            require_differential=True,
            include_uploaded_gene_sets=payload.include_uploaded_gene_sets,
        )
        assert differential is not None
        vif_report = evaluate_sample_covariance_vif_bifurcation(
            samples=samples,
            genes=genes,
            matrix=matrix,
            data_level=metadata.data_level,
            differential_report=differential,
            baseline_contrast_id=payload.baseline_contrast_id,
            arms=[arm.model_dump() for arm in payload.arms],
            fdr_threshold=payload.fdr_threshold,
            absolute_log2_fold_change_threshold=payload.absolute_log2_fold_change_threshold,
            z_outlier_threshold=payload.z_outlier_threshold,
            top_drivers_limit=payload.top_drivers_limit,
            min_global_mean=payload.min_global_mean,
            reference_condition=payload.reference_condition,
            gene_panels=panels,
            reference_differential_report=ref_diff,
            reference_label=payload.reference_label or payload.reference_analysis_id,
        )
    except HTTPException:
        raise
    except (ValueError, ValidationError) as exc:
        raise HTTPException(422, str(exc))

    report = {
        "analysis_id": analysis.analysis_id,
        "dataset_id": analysis.dataset_id,
        "data_scope": analysis.data_scope,
        "sample_covariance_vif_bifurcation": vif_report,
    }
    arm_tag = f"COV_VIF:{'+'.join(arm.arm_id for arm in payload.arms)}"[:160]
    return _persist_interpretive_audit_record(
        db=db,
        audit_id=audit_id,
        analysis=analysis,
        baseline_run_id=None,
        perturbed_run_id=None,
        baseline_contrast_id=payload.baseline_contrast_id,
        perturbed_contrast_id=arm_tag,
        interaction_contrast_id=(payload.reference_analysis_id[:160] if payload.reference_analysis_id else None),
        request_payload=payload.model_dump(mode="json"),
        report=report,
        actor_id=actor.username,
        x_request_id=x_request_id,
        action="transcriptomics.sample_covariance_vif_bifurcation.created",
        reason="Sample-covariance CAMERA VIF residual localization and Welch SE correlation proxy audit created",
        details={
            "analysis_id": analysis.analysis_id,
            "dataset_id": analysis.dataset_id,
            "baseline_contrast_id": payload.baseline_contrast_id,
            "arm_ids": [arm.arm_id for arm in payload.arms],
            "reference_analysis_id": payload.reference_analysis_id,
        },
    )


@router.get("/audits")
def list_interpretive_audits(
    analysis_id: str | None = None,
    dataset_id: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    stmt = select(TranscriptomicsInterpretiveAudit).order_by(TranscriptomicsInterpretiveAudit.created_at.desc()).limit(limit)
    if analysis_id:
        stmt = stmt.where(TranscriptomicsInterpretiveAudit.analysis_id == analysis_id)
    if dataset_id:
        stmt = stmt.where(TranscriptomicsInterpretiveAudit.dataset_id == dataset_id)
    rows = db.scalars(stmt).all()
    return {
        "total_returned": len(rows),
        "items": [
            {
                "audit_id": row.audit_id,
                "analysis_id": row.analysis_id,
                "dataset_id": row.dataset_id,
                "audit_status": row.audit_status,
                "data_scope": row.data_scope,
                "baseline_contrast_id": row.baseline_contrast_id,
                "perturbed_contrast_id": row.perturbed_contrast_id,
                "interaction_contrast_id": row.interaction_contrast_id,
                "baseline_run_id": row.baseline_run_id,
                "perturbed_run_id": row.perturbed_run_id,
                "audit_digest": row.audit_digest,
                "created_by": row.created_by,
                "created_at": (
                    row.created_at.replace(tzinfo=timezone.utc).isoformat()
                    if row.created_at.tzinfo is None
                    else row.created_at.isoformat()
                ),
            }
            for row in rows
        ],
    }


@router.get("/gse134986/ri-reports")
def get_gse134986_ri_reports_summary(
    include_payloads: bool = Query(default=False),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    return collect_gse134986_ri_reports(include_payloads=include_payloads)


@router.get("/gse134986/ri-reports/{stage}")
def get_gse134986_ri_report_stage(
    stage: str,
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    detail = get_gse134986_ri_report_detail(stage)
    if detail is None:
        raise HTTPException(404, f"GSE134986 empirical report stage not found: {stage}")
    return detail
