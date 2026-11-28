"""Deterministic multi-omics intake, adapter execution, Data Core persistence, and workflow status helpers."""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from datetime import timezone
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from medusa.bioinformatics.adapters import (
    execute_epigenomics_adapter,
    execute_genomics_adapter,
    execute_lipidomics_adapter,
    execute_metabolomics_adapter,
    execute_proteomics_adapter,
    execute_single_cell_pseudobulk_adapter,
    execute_spatial_omics_adapter,
)
from medusa.bioinformatics.adapters.common import check_batch_confounding
from medusa.bioinformatics.catalog import MODALITY_BY_ID, OMICS_MODALITY_SPECS
from medusa.bioinformatics.contracts import (
    BaseOmicsAnalysisMetadata,
    EpigenomicsAnalysisMetadata,
    GenomicsAnalysisMetadata,
    LipidomicsAnalysisMetadata,
    MetabolomicsAnalysisMetadata,
    OmicsIntakeValidationRequest,
    ProteomicsAnalysisMetadata,
    SingleCellPseudobulkMetadata,
    SpatialOmicsAnalysisMetadata,
)
from medusa.bioinformatics.storage import delete_artifacts, persist_artifacts, verify_artifacts
from medusa.biology.integrated.registry import ensure_model_versions
from medusa.config import settings
from medusa.domain.catalog import DOMAINS
from medusa.domain.models import (
    Dataset,
    EvidenceClaim,
    ModelVersion,
    MultiOmicsAnalysis,
    MultiOmicsAnalysisLink,
    VariableDefinition,
)
from medusa.domain.services import add_audit
from medusa.fair.prov import canonical_json, sha256_text
from medusa.fair.ro_crate import resolve_gse134986_workdir

DOMAIN_IDS: frozenset[str] = frozenset(d.id for d in DOMAINS)
INTEGRATION_RELEASE_BIOINFORMATICS = "4.104.0-RI15-M3"


def validate_omics_intake(request: OmicsIntakeValidationRequest) -> dict[str, Any]:
    """Validate a multi-omics study intake payload against Etapa 7 modality, QC, and governance gates."""
    spec = MODALITY_BY_ID[request.modality]
    errors: list[str] = []
    warnings: list[str] = []

    if request.data_level not in spec.valid_data_levels:
        errors.append(
            f"Invalid data_level '{request.data_level}' for modality '{request.modality}'. "
            f"Allowed: {list(spec.valid_data_levels)}"
        )
    if request.feature_namespace not in spec.feature_namespaces:
        errors.append(
            f"Unsupported feature_namespace '{request.feature_namespace}' for modality '{request.modality}'. "
            f"Supported: {list(spec.feature_namespaces)}"
        )
    missing_refs = [f for f in spec.required_reference_fields if not request.reference_metadata.get(f)]
    if missing_refs:
        errors.append(f"Missing required reference metadata fields: {', '.join(missing_refs)}")

    unknown_domains = [d for d in request.domain_ids if d not in DOMAIN_IDS]
    if unknown_domains:
        errors.append(f"Unknown MEDUSA biological domain_ids: {', '.join(unknown_domains)}")

    if request.modality == "transcriptomics" and request.data_level in {
        "normalized_counts",
        "log2_normalized",
        "vst",
        "rlog",
        "tpm",
        "fpkm",
    }:
        warnings.append(
            "Transformed/normalized transcriptomics matrices cannot be routed to raw-count differential engines (e.g. DESeq2)."
        )

    samples_raw = [s.model_dump() for s in request.samples]
    cond_reps: dict[str, set[str]] = defaultdict(set)
    cond_donors: dict[str, set[str]] = defaultdict(set)
    for sample in samples_raw:
        cond_reps[sample["condition"]].add(sample["biological_replicate_id"])
        if sample.get("donor_or_subject_id"):
            cond_donors[sample["condition"]].add(sample["donor_or_subject_id"])

    under_replicated = sorted(c for c, reps in cond_reps.items() if len(reps) < 2)
    if under_replicated:
        warnings.append(f"Conditions with <2 distinct biological replicates: {', '.join(under_replicated)}")

    if request.modality in {"single_cell", "spatial_omics"} and not cond_donors:
        warnings.append(
            f"Modality '{request.modality}' should specify donor_or_subject_id to enforce donor-level aggregation and avoid pseudoreplication."
        )

    batch_audit = check_batch_confounding(samples_raw)
    if batch_audit["confounded"]:
        warnings.append("Condition and batch appear completely confounded (no batch shared across all conditions).")

    if request.missing_value_fraction > 0.5:
        errors.append("missing_value_fraction exceeds 0.50 blocking threshold.")
    elif request.missing_value_fraction > 0.25:
        warnings.append("Elevated missing_value_fraction (>0.25); inspect MAR vs MNAR assumptions before inference.")

    if request.artifact_sha256 is None:
        warnings.append("No artifact_sha256 declared; provide file SHA-256 before formal dataset sealing.")

    gate_status = "ready_for_downstream_qc" if not errors else "blocked"
    payload_for_digest = request.model_dump(mode="json")
    intake_digest = sha256_text(canonical_json(payload_for_digest))

    return {
        "intake_status": gate_status,
        "intake_digest": intake_digest,
        "modality": request.modality,
        "modality_display_name": spec.display_name,
        "epistemological_status": request.epistemological_status,
        "data_scope": request.data_scope,
        "errors": errors,
        "warnings": warnings,
        "qc_summary": {
            "sample_count": len(samples_raw),
            "feature_count": request.feature_count,
            "missing_value_fraction": request.missing_value_fraction,
            "conditions": {
                c: {"distinct_biological_replicates": len(reps)} for c, reps in sorted(cond_reps.items())
            },
            "batch_audit": batch_audit,
        },
        "modality_prohibited_inferences": list(spec.prohibited_inferences),
        "calibration_gate": {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": "Molecular intake alone does not provide functional/physiological calibration measurements.",
        },
        "biological_validation_passed": False,
        "clinical_use_authorized": False,
    }


def _multiomics_digest_basis(
    *,
    analysis_id: str,
    dataset_id: str,
    modality: str,
    data_scope: str,
    metadata: dict[str, Any],
    sample_manifest: list[dict[str, Any]],
    qc_report: dict[str, Any],
    result_report: dict[str, Any],
    artifact_manifest: dict[str, Any],
    links: list[dict[str, Any]],
) -> dict[str, Any]:
    stable_links = [
        {
            key: item.get(key)
            for key in (
                "link_id",
                "link_kind",
                "model_version_id",
                "claim_id",
                "variable_code",
                "relation",
                "context_json",
                "rationale",
            )
        }
        for item in links
    ]
    stable_links.sort(key=lambda x: x["link_id"])
    return {
        "analysis_id": analysis_id,
        "dataset_id": dataset_id,
        "modality": modality,
        "data_scope": data_scope,
        "metadata": metadata,
        "sample_manifest": sample_manifest,
        "qc_report": qc_report,
        "result_report": result_report,
        "artifact_manifest": artifact_manifest,
        "links": stable_links,
        "integration_release": INTEGRATION_RELEASE_BIOINFORMATICS,
    }


def _validate_and_build_links(
    db: Session,
    metadata: BaseOmicsAnalysisMetadata,
    actor_id: str,
) -> list[dict[str, Any]]:
    links: list[dict[str, Any]] = []
    if metadata.model_version_ids:
        ensure_model_versions(db, actor_id=actor_id)
        for model_id in metadata.model_version_ids:
            if db.get(ModelVersion, model_id) is None:
                raise HTTPException(422, f"Unknown or unsupported model_version_id: {model_id}")
            links.append(
                {
                    "link_id": f"MOL-{uuid4().hex[:20]}",
                    "link_kind": "model_component",
                    "model_version_id": model_id,
                    "relation": "candidate_proxy_mapping",
                    "context_json": {"mapping_status": "interpretive_only_not_calibration"},
                    "rationale": "Model component linked as interpretive target only; no state or parameter is updated.",
                    "created_by": actor_id,
                }
            )
    for claim_id in metadata.evidence_claim_ids:
        claim = db.get(EvidenceClaim, claim_id)
        if claim is None:
            raise HTTPException(422, f"Unknown evidence claim_id: {claim_id}")
        links.append(
            {
                "link_id": f"MOL-{uuid4().hex[:20]}",
                "link_kind": "evidence_context",
                "claim_id": claim_id,
                "relation": "background_context",
                "context_json": {
                    "claim_status": claim.claim_status,
                    "evidence_level": claim.evidence_level,
                    "claim_type": claim.claim_type,
                    "species": claim.species,
                    "automatic_adjudication": False,
                },
                "rationale": "Claim linked for source context only; analysis does not promote or adjudicate claims.",
                "created_by": actor_id,
            }
        )
    for variable_code in metadata.variable_context_codes:
        variable = db.get(VariableDefinition, variable_code)
        if variable is None:
            raise HTTPException(422, f"Unknown Data Core variable_code: {variable_code}")
        links.append(
            {
                "link_id": f"MOL-{uuid4().hex[:20]}",
                "link_kind": "variable_context",
                "variable_code": variable_code,
                "relation": "candidate_observable_context",
                "context_json": {
                    "canonical_unit": variable.canonical_unit,
                    "measurement_kind": variable.measurement_kind,
                    "context_of_use": variable.context_of_use,
                },
                "rationale": "Variable linked as observable context only; no clinical Measurement row is generated.",
                "created_by": actor_id,
            }
        )
    return links


def multiomics_row_to_dict(db: Session, row: MultiOmicsAnalysis) -> dict[str, Any]:
    links = db.scalars(
        select(MultiOmicsAnalysisLink)
        .where(MultiOmicsAnalysisLink.analysis_id == row.analysis_id)
        .order_by(MultiOmicsAnalysisLink.link_id)
    ).all()
    link_dicts = [
        {
            "link_id": item.link_id,
            "link_kind": item.link_kind,
            "model_version_id": item.model_version_id,
            "claim_id": item.claim_id,
            "variable_code": item.variable_code,
            "relation": item.relation,
            "context": item.context_json,
            "rationale": item.rationale,
            "created_by": item.created_by,
            "created_at": (
                item.created_at.replace(tzinfo=timezone.utc).isoformat()
                if item.created_at.tzinfo is None
                else item.created_at.isoformat()
            ),
        }
        for item in links
    ]
    digest_links = [
        {
            "link_id": item.link_id,
            "link_kind": item.link_kind,
            "model_version_id": item.model_version_id,
            "claim_id": item.claim_id,
            "variable_code": item.variable_code,
            "relation": item.relation,
            "context_json": item.context_json,
            "rationale": item.rationale,
        }
        for item in links
    ]
    basis = _multiomics_digest_basis(
        analysis_id=row.analysis_id,
        dataset_id=row.dataset_id,
        modality=row.modality,
        data_scope=row.data_scope,
        metadata=row.metadata_json,
        sample_manifest=row.sample_manifest_json,
        qc_report=row.qc_report_json,
        result_report=row.result_report_json,
        artifact_manifest=row.artifact_manifest_json,
        links=digest_links,
    )
    created = row.created_at.replace(tzinfo=timezone.utc) if row.created_at.tzinfo is None else row.created_at
    return {
        "analysis_id": row.analysis_id,
        "dataset_id": row.dataset_id,
        "modality": row.modality,
        "study_accession": row.study_accession,
        "analysis_status": row.analysis_status,
        "data_scope": row.data_scope,
        "metadata": row.metadata_json,
        "sample_manifest": row.sample_manifest_json,
        "qc_report": row.qc_report_json,
        "results": row.result_report_json,
        "artifacts": row.artifact_manifest_json,
        "artifact_integrity": verify_artifacts(row.artifact_manifest_json),
        "analysis_digest": row.analysis_digest,
        "analysis_digest_valid": row.analysis_digest == sha256_text(canonical_json(basis)),
        "links": link_dicts,
        "created_by": row.created_by,
        "created_at": created.isoformat(),
        "immutable": True,
        "parameter_calibration_performed": False,
        "biological_validation_passed": False,
        "clinical_use_authorized": False,
    }


def _check_dataset_governance(db: Session, dataset_id: str) -> Dataset:
    dataset = db.get(Dataset, dataset_id)
    if dataset is None:
        raise HTTPException(404, "Dataset not found")
    if dataset.access_status != "approved":
        raise HTTPException(403, "Dataset is not approved for bioinformatics research")
    if dataset.source_type == "restricted_pseudonymized":
        raise HTTPException(403, "Restricted pseudonymized datasets are not accepted by this prototype endpoint")
    if dataset.source_type == "public_authorized":
        if not settings.allow_non_synthetic_data:
            raise HTTPException(
                403,
                "Non-synthetic datasets are disabled; complete institutional/legal/security review before enabling",
            )
        if not dataset.authorization_reference or not dataset.license_reference:
            raise HTTPException(403, "Public dataset requires both authorization_reference and license_reference")
    elif dataset.source_type != "synthetic":
        raise HTTPException(403, "Unsupported dataset source_type")
    return dataset


_ADAPTER_DISPATCH: dict[str, dict[str, Any]] = {
    "genomics": {
        "prefix": "MO-GEN",
        "metadata_cls": GenomicsAnalysisMetadata,
        "runner": lambda m, man, mat: execute_genomics_adapter(
            metadata=m,
            sample_manifest_bytes=man,
            variant_table_bytes=mat,
        ),
        "manifest_key": "sample_manifest",
        "matrix_key": "variant_table",
        "derived_keys": (("derived_gene_burden", "derived_gene_burden_bytes"),),
    },
    "epigenomics": {
        "prefix": "MO-EPIGEN",
        "metadata_cls": EpigenomicsAnalysisMetadata,
        "runner": lambda m, man, mat: execute_epigenomics_adapter(
            metadata=m,
            sample_manifest_bytes=man,
            region_matrix_bytes=mat,
        ),
        "manifest_key": "sample_manifest",
        "matrix_key": "region_matrix",
        "derived_keys": (),
    },
    "proteomics": {
        "prefix": "MO-PROT",
        "metadata_cls": ProteomicsAnalysisMetadata,
        "runner": lambda m, man, mat: execute_proteomics_adapter(
            metadata=m,
            sample_manifest_bytes=man,
            quant_matrix_bytes=mat,
        ),
        "manifest_key": "sample_manifest",
        "matrix_key": "quant_matrix",
        "derived_keys": (),
    },
    "metabolomics": {
        "prefix": "MO-METAB",
        "metadata_cls": MetabolomicsAnalysisMetadata,
        "runner": lambda m, man, mat: execute_metabolomics_adapter(
            metadata=m,
            sample_manifest_bytes=man,
            quant_matrix_bytes=mat,
        ),
        "manifest_key": "sample_manifest",
        "matrix_key": "quant_matrix",
        "derived_keys": (),
    },
    "lipidomics": {
        "prefix": "MO-LIPID",
        "metadata_cls": LipidomicsAnalysisMetadata,
        "runner": lambda m, man, mat: execute_lipidomics_adapter(
            metadata=m,
            sample_manifest_bytes=man,
            quant_matrix_bytes=mat,
        ),
        "manifest_key": "sample_manifest",
        "matrix_key": "quant_matrix",
        "derived_keys": (),
    },
    "single_cell": {
        "prefix": "MO-SC",
        "metadata_cls": SingleCellPseudobulkMetadata,
        "runner": lambda m, man, mat: execute_single_cell_pseudobulk_adapter(
            metadata=m,
            cell_manifest_bytes=man,
            counts_matrix_bytes=mat,
        ),
        "manifest_key": "cell_manifest",
        "matrix_key": "counts_matrix",
        "derived_keys": (("derived_pseudobulk_counts", "derived_pseudobulk_counts_bytes"),),
    },
    "spatial_omics": {
        "prefix": "MO-SPAT",
        "metadata_cls": SpatialOmicsAnalysisMetadata,
        "runner": lambda m, man, mat: execute_spatial_omics_adapter(
            metadata=m,
            spatial_manifest_bytes=man,
            spot_counts_bytes=mat,
        ),
        "manifest_key": "spatial_manifest",
        "matrix_key": "spot_counts",
        "derived_keys": (("derived_spatial_pseudobulk_counts", "derived_spatial_pseudobulk_counts_bytes"),),
    },
}


def create_and_persist_multiomics_analysis(
    *,
    db: Session,
    actor_id: str,
    modality: Literal[
        "genomics",
        "epigenomics",
        "proteomics",
        "metabolomics",
        "lipidomics",
        "single_cell",
        "spatial_omics",
    ],
    metadata: BaseOmicsAnalysisMetadata,
    manifest_bytes: bytes,
    matrix_bytes: bytes,
    request_id: str | None = None,
) -> dict[str, Any]:
    """Execute modality adapter, store hashed artifacts, persist append-only Data Core record & audit log."""
    dataset = _check_dataset_governance(db, metadata.dataset_id)
    unknown_domains = [d for d in metadata.domain_ids if d not in DOMAIN_IDS]
    if unknown_domains:
        raise HTTPException(422, f"Unknown MEDUSA domain_ids: {', '.join(unknown_domains)}")

    spec = _ADAPTER_DISPATCH.get(modality)
    if spec is None:
        raise HTTPException(422, f"Unsupported operational adapter modality: {modality}")

    analysis_id = metadata.analysis_id or f"{spec['prefix']}-{uuid4().hex[:12].upper()}"
    if db.get(MultiOmicsAnalysis, analysis_id) is not None:
        raise HTTPException(409, "analysis_id already exists")

    try:
        if not isinstance(metadata, spec["metadata_cls"]):
            raise ValueError(f"Metadata payload does not match modality '{modality}'")
        adapter_out = spec["runner"](metadata, manifest_bytes, matrix_bytes)
        artifacts_in: dict[str, bytes | None] = {
            spec["manifest_key"]: manifest_bytes,
            spec["matrix_key"]: matrix_bytes,
        }
        for artifact_role, out_key in spec["derived_keys"]:
            artifacts_in[artifact_role] = adapter_out.get(out_key)
    except ValueError as exc:
        raise HTTPException(422, str(exc))

    links = _validate_and_build_links(db, metadata, actor_id)
    try:
        artifact_manifest = persist_artifacts(analysis_id, artifacts_in)
    except FileExistsError:
        raise HTTPException(409, "Artifact directory already exists for this analysis_id")
    except OSError as exc:
        raise HTTPException(500, f"Could not persist multi-omics artifacts: {exc}")

    qc_status = adapter_out["qc_report"].get("status", "")
    analysis_status = "blocked" if str(qc_status).startswith("blocked") else "completed"
    metadata_dump = metadata.model_dump(mode="json")
    metadata_dump["analysis_id"] = analysis_id
    basis = _multiomics_digest_basis(
        analysis_id=analysis_id,
        dataset_id=dataset.dataset_id,
        modality=modality,
        data_scope=dataset.source_type,
        metadata=metadata_dump,
        sample_manifest=adapter_out["sample_manifest"],
        qc_report=adapter_out["qc_report"],
        result_report=adapter_out["result_report"],
        artifact_manifest=artifact_manifest,
        links=links,
    )
    digest = sha256_text(canonical_json(basis))

    row = MultiOmicsAnalysis(
        analysis_id=analysis_id,
        dataset_id=dataset.dataset_id,
        modality=modality,
        analysis_status=analysis_status,
        data_scope=dataset.source_type,
        study_accession=metadata.study_accession,
        metadata_json=metadata_dump,
        sample_manifest_json=adapter_out["sample_manifest"],
        qc_report_json=adapter_out["qc_report"],
        result_report_json=adapter_out["result_report"],
        artifact_manifest_json=artifact_manifest,
        analysis_digest=digest,
        created_by=actor_id,
    )
    try:
        db.add(row)
        db.flush()
        for link in links:
            db.add(
                MultiOmicsAnalysisLink(
                    link_id=link["link_id"],
                    analysis_id=analysis_id,
                    link_kind=link["link_kind"],
                    model_version_id=link.get("model_version_id"),
                    claim_id=link.get("claim_id"),
                    variable_code=link.get("variable_code"),
                    relation=link["relation"],
                    context_json=link["context_json"],
                    rationale=link["rationale"],
                    created_by=actor_id,
                )
            )
        add_audit(
            db,
            action="bioinformatics.analysis_created",
            resource_type="multiomics_analysis",
            resource_id=analysis_id,
            reason=f"Executed {modality} quantification/QC adapter for study {metadata.study_accession}",
            request_id=request_id,
            actor_id=actor_id,
            details={
                "dataset_id": dataset.dataset_id,
                "modality": modality,
                "analysis_status": analysis_status,
                "analysis_digest": digest,
                "artifact_keys": sorted(artifact_manifest),
            },
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        delete_artifacts(analysis_id)
        raise HTTPException(409, f"Could not persist multi-omics analysis: {exc}")
    except Exception:
        db.rollback()
        delete_artifacts(analysis_id)
        raise

    db.refresh(row)
    return multiomics_row_to_dict(db, row)


def list_multiomics_analyses(
    db: Session,
    *,
    dataset_id: str | None = None,
    modality: str | None = None,
) -> list[dict[str, Any]]:
    stmt = select(MultiOmicsAnalysis).order_by(MultiOmicsAnalysis.created_at.desc())
    if dataset_id:
        stmt = stmt.where(MultiOmicsAnalysis.dataset_id == dataset_id)
    if modality:
        stmt = stmt.where(MultiOmicsAnalysis.modality == modality)
    rows = db.scalars(stmt).all()
    return [
        {
            "analysis_id": r.analysis_id,
            "dataset_id": r.dataset_id,
            "modality": r.modality,
            "study_accession": r.study_accession,
            "analysis_status": r.analysis_status,
            "data_scope": r.data_scope,
            "analysis_digest": r.analysis_digest,
            "created_by": r.created_by,
            "created_at": (
                r.created_at.replace(tzinfo=timezone.utc).isoformat()
                if r.created_at.tzinfo is None
                else r.created_at.isoformat()
            ),
            "clinical_use_authorized": False,
        }
        for r in rows
    ]


def get_multiomics_analysis(db: Session, analysis_id: str) -> dict[str, Any]:
    row = db.get(MultiOmicsAnalysis, analysis_id)
    if row is None:
        raise HTTPException(404, "Multi-omics analysis not found")
    return multiomics_row_to_dict(db, row)


def _read_mode_summary(analysis_dir: Path) -> dict[str, Any]:
    if not analysis_dir.is_dir():
        return {"available": False}
    sw_path = analysis_dir / "software_versions.csv"
    versions = {}
    if sw_path.is_file():
        with sw_path.open("r", encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
            if rows:
                versions = dict(rows[0])
    csv_count = len(list(analysis_dir.glob("*.csv")))
    return {
        "available": True,
        "software_versions": versions,
        "csv_artifact_count": csv_count,
    }


def list_bioinformatics_workflows(workdir: Path | None = None) -> dict[str, Any]:
    """Summarize live Marco 3 workflow state cleanly alongside all Etapa 7 modalities."""
    root = (workdir or resolve_gse134986_workdir()).resolve()
    dossier_path = root / "reports" / "research_dossier.json"
    mode_cmp_path = root / "reports" / "mode_comparison_historical-strict_vs_modern-reanalysis.json"
    fair_manifest_path = root / "fair" / "fair_export_manifest.json"
    supp_cmp_path = root / "published_reference" / "comparison_report.json"

    gse_state: dict[str, Any] = {"workdir_present": root.is_dir()}
    if dossier_path.is_file():
        dossier = json.loads(dossier_path.read_text(encoding="utf-8"))
        gse_state["dossier_status"] = dossier.get("status")
        gse_state["unmet_requirements"] = dossier.get("unmet_requirements", [])
    gse_state["analysis_modes"] = {
        "historical-strict": _read_mode_summary(root / "analysis" / "historical-strict"),
        "modern-reanalysis": _read_mode_summary(root / "analysis" / "modern-reanalysis"),
    }
    gse_state["mode_comparison_report_present"] = mode_cmp_path.is_file()
    gse_state["fair_crate_exported"] = fair_manifest_path.is_file()
    if supp_cmp_path.is_file():
        supp_report = json.loads(supp_cmp_path.read_text(encoding="utf-8"))
        gse_state["published_reference_statuses"] = {
            k: v.get("status") for k, v in sorted((supp_report.get("comparisons") or {}).items())
        }

    operational_modalities = [s.modality_id for s in OMICS_MODALITY_SPECS if s.implementation_status.startswith("operational")]
    return {
        "etapa": "Etapa 7 / Marco 3 — Bioinformatics Engine",
        "total_modalities": len(OMICS_MODALITY_SPECS),
        "operational_modalities": operational_modalities,
        "operational_pilots": [s.modality_id for s in OMICS_MODALITY_SPECS if s.implementation_status == "operational_pilot"],
        "operational_adapters": [s.modality_id for s in OMICS_MODALITY_SPECS if s.implementation_status == "operational_adapter"],
        "contract_ready_modalities": [s.modality_id for s in OMICS_MODALITY_SPECS if s.implementation_status == "contract_defined_pipeline_planned"],
        "gse134986_pilot": gse_state,
        "clinical_use_authorized": False,
    }
