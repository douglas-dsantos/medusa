"""RO-Crate 1.1 packaging and FAIR metadata builders for MEDUSA."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from medusa.domain.models import (
    BiologicalModuleRun,
    Dataset,
    Measurement,
    ModelRun,
    MultiOmicsAnalysis,
    TranscriptomicsAnalysis,
    TranscriptomicsInterpretiveAudit,
)
from medusa.fair.prov import (
    _available_gse_modes,
    _dataset_access_condition,
    build_cellular_run_prov_graph,
    build_dataset_prov_graph,
    build_gse134986_prov_graph,
    build_multiomics_prov_graph,
    build_transcriptomics_prov_graph,
    canonical_json,
    file_sha256_and_size,
    guess_media_type,
    is_html_challenge_file,
    sha256_text,
)

RO_CRATE_CONTEXT = "https://w3id.org/ro/crate/1.1/context"
RO_CRATE_PROFILE = "https://w3id.org/ro/crate/1.1"
CORE_VERSION = "4.63.0"
INTEGRATION_RELEASE = "4.104.0-RI15"
ALEMBIC_HEAD = "0044_multiomics_bioinformatics_registry"
DEFAULT_LICENSE_URL = "https://spdx.org/licenses/CC-BY-4.0"


def _software_entity() -> dict[str, Any]:
    return {
        "@id": "#medusa-platform",
        "@type": "SoftwareApplication",
        "name": "MEDUSA Research Platform",
        "softwareVersion": f"{CORE_VERSION} ({INTEGRATION_RELEASE})",
        "description": (
            "Modular research platform for evidence synthesis, bioinformatics, and exploratory modeling. "
            "Clinical use is not authorized."
        ),
    }


def _provenance_part_entities(prov_digest: str, prov_jsonld_bytes: int, prov_ttl_bytes: int) -> list[dict[str, Any]]:
    return [
        {
            "@id": "prov_o.jsonld",
            "@type": "File",
            "name": "W3C PROV-O JSON-LD Provenance Graph",
            "encodingFormat": "application/ld+json",
            "contentSize": prov_jsonld_bytes,
            "sha256": prov_digest,
            "epistemologicalStatus": "derived",
            "about": {"@id": "./"},
        },
        {
            "@id": "prov_o.ttl",
            "@type": "File",
            "name": "W3C PROV-O Turtle Provenance Graph",
            "encodingFormat": "text/turtle",
            "contentSize": prov_ttl_bytes,
            "epistemologicalStatus": "derived",
            "about": {"@id": "./"},
        },
    ]


def _assemble_crate(
    *,
    name: str,
    description: str,
    date_published: str,
    license_ref: str,
    access_condition: str,
    parts: list[dict[str, Any]],
    prov_bundle: dict[str, Any],
    extra_root_fields: dict[str, Any] | None = None,
    epistemological_categories: list[str] | None = None,
) -> dict[str, Any]:
    prov_jsonld_text = json.dumps(prov_bundle["jsonld"], indent=2, sort_keys=True) + "\n"
    prov_parts = _provenance_part_entities(
        prov_bundle["prov_digest"],
        len(prov_jsonld_text.encode("utf-8")),
        len(prov_bundle["turtle"].encode("utf-8")),
    )
    all_parts = [*parts, *prov_parts]
    has_part = [{"@id": item["@id"]} for item in all_parts]

    root_dataset: dict[str, Any] = {
        "@id": "./",
        "@type": "Dataset",
        "name": name,
        "description": description,
        "datePublished": date_published,
        "license": {"@id": license_ref} if license_ref.startswith("http") else license_ref,
        "creator": {"@id": "#medusa-platform"},
        "hasPart": has_part,
        "medusaCoreVersion": CORE_VERSION,
        "medusaIntegrationRelease": INTEGRATION_RELEASE,
        "medusaAlembicHead": ALEMBIC_HEAD,
        "medusaAccessCondition": access_condition,
        "medusaClinicalUseAuthorized": False,
        "medusaEpistemologicalCategories": epistemological_categories
        or ["observed", "derived", "estimated", "simulated", "hypothesis"],
        "medusaProvDigest": prov_bundle["prov_digest"],
    }
    if extra_root_fields:
        root_dataset.update(extra_root_fields)

    descriptor = {
        "@id": "ro-crate-metadata.json",
        "@type": "CreativeWork",
        "conformsTo": {"@id": RO_CRATE_PROFILE},
        "about": {"@id": "./"},
    }
    metadata = {
        "@context": RO_CRATE_CONTEXT,
        "@graph": [descriptor, root_dataset, _software_entity(), *all_parts],
    }
    return metadata


def build_dataset_ro_crate(db: Session, dataset_id: str) -> dict[str, Any]:
    """Construct an RO-Crate 1.1 descriptor paired with W3C PROV-O for a Data Core dataset."""
    dataset = db.get(Dataset, dataset_id)
    if dataset is None:
        raise HTTPException(404, "Dataset not found")
    prov_bundle = build_dataset_prov_graph(db, dataset_id)

    measurements = db.scalars(
        select(Measurement).where(Measurement.dataset_id == dataset_id).order_by(Measurement.created_at)
    ).all()
    runs = db.scalars(
        select(ModelRun).where(ModelRun.dataset_id == dataset_id).order_by(ModelRun.created_at)
    ).all()
    analyses = db.scalars(
        select(TranscriptomicsAnalysis)
        .where(TranscriptomicsAnalysis.dataset_id == dataset_id)
        .order_by(TranscriptomicsAnalysis.created_at)
    ).all()
    mo_analyses = db.scalars(
        select(MultiOmicsAnalysis)
        .where(MultiOmicsAnalysis.dataset_id == dataset_id)
        .order_by(MultiOmicsAnalysis.created_at, MultiOmicsAnalysis.analysis_id)
    ).all()

    categories = sorted({m.provenance for m in measurements}) or ["observed"]
    if analyses or mo_analyses:
        categories = sorted(set(categories) | {"derived", "estimated"})

    access_cond = _dataset_access_condition(dataset)
    parts: list[dict[str, Any]] = [
        {
            "@id": f"records/dataset_{dataset.dataset_id}.json",
            "@type": "File",
            "name": f"Dataset record {dataset.dataset_id}",
            "encodingFormat": "application/json",
            "epistemologicalStatus": "observed",
            "accessCondition": access_cond,
            "sourceType": dataset.source_type,
        }
    ]
    if measurements:
        parts.append(
            {
                "@id": f"records/measurements_{dataset.dataset_id}.json",
                "@type": "File",
                "name": f"Dataset measurements summary ({len(measurements)} rows)",
                "encodingFormat": "application/json",
                "recordCount": len(measurements),
                "epistemologicalCategories": sorted({m.provenance for m in measurements}),
                "accessCondition": access_cond,
            }
        )
    for run in runs:
        parts.append(
            {
                "@id": f"records/model_run_{run.run_id}.json",
                "@type": "File",
                "name": f"ModelRun {run.run_id}",
                "encodingFormat": "application/json",
                "parametersDigest": run.parameters_digest,
                "codeDigest": run.code_digest,
                "runStatus": run.run_status,
                "epistemologicalStatus": "estimated",
            }
        )
    for tx in analyses:
        parts.append(
            {
                "@id": f"records/transcriptomics_{tx.analysis_id}.json",
                "@type": "File",
                "name": f"Transcriptomics analysis {tx.analysis_id}",
                "encodingFormat": "application/json",
                "sha256": tx.analysis_digest,
                "dataScope": tx.data_scope,
                "epistemologicalStatus": "estimated",
            }
        )
    for mo in mo_analyses:
        parts.append(
            {
                "@id": f"records/bioinformatics_{mo.modality}_{mo.analysis_id}.json",
                "@type": "File",
                "name": f"Multi-omics analysis ({mo.modality}) {mo.analysis_id}",
                "encodingFormat": "application/json",
                "sha256": mo.analysis_digest,
                "modality": mo.modality,
                "dataScope": mo.data_scope,
                "epistemologicalStatus": "estimated",
            }
        )

    date_iso = (
        dataset.created_at.replace(tzinfo=timezone.utc).isoformat()
        if dataset.created_at.tzinfo is None
        else dataset.created_at.astimezone(timezone.utc).isoformat()
    )
    metadata = _assemble_crate(
        name=f"MEDUSA Dataset Crate: {dataset.name} ({dataset.dataset_id})",
        description=(
            f"FAIR RO-Crate 1.1 package for MEDUSA dataset {dataset.dataset_id} "
            f"(source_type={dataset.source_type}, access_status={dataset.access_status}). "
            "Research-only; clinical use not authorized."
        ),
        date_published=date_iso,
        license_ref=dataset.license_reference or DEFAULT_LICENSE_URL,
        access_condition=access_cond,
        parts=parts,
        prov_bundle=prov_bundle,
        extra_root_fields={
            "medusaDatasetId": dataset.dataset_id,
            "medusaDatasetVersion": dataset.version,
            "medusaAuthorizationReference": dataset.authorization_reference,
        },
        epistemological_categories=categories,
    )
    crate_digest = sha256_text(canonical_json(metadata))
    return {
        "dataset_id": dataset.dataset_id,
        "fair_profile": RO_CRATE_PROFILE,
        "crate_digest": crate_digest,
        "prov_digest": prov_bundle["prov_digest"],
        "ro_crate_metadata": metadata,
        "prov_o": prov_bundle["jsonld"],
        "clinical_use_authorized": False,
    }


def build_transcriptomics_ro_crate(db: Session, analysis_id: str) -> dict[str, Any]:
    """Construct an RO-Crate 1.1 descriptor paired with W3C PROV-O for a TranscriptomicsAnalysis."""
    analysis = db.get(TranscriptomicsAnalysis, analysis_id)
    if analysis is None:
        raise HTTPException(404, "Transcriptomics analysis not found")
    dataset = db.get(Dataset, analysis.dataset_id)
    if dataset is None:
        raise HTTPException(404, "Dataset for transcriptomics analysis not found")
    prov_bundle = build_transcriptomics_prov_graph(db, analysis_id)

    audits = db.scalars(
        select(TranscriptomicsInterpretiveAudit)
        .where(TranscriptomicsInterpretiveAudit.analysis_id == analysis_id)
        .order_by(TranscriptomicsInterpretiveAudit.created_at)
    ).all()

    parts: list[dict[str, Any]] = []
    for role, item in sorted((analysis.artifact_manifest_json or {}).items()):
        parts.append(
            {
                "@id": item.get("relative_path", f"{analysis_id}/{role}"),
                "@type": "File",
                "name": f"Transcriptomics artifact ({role})",
                "encodingFormat": "text/plain" if role == "gene_sets" else "text/csv",
                "contentSize": item.get("size_bytes"),
                "sha256": item.get("sha256"),
                "epistemologicalStatus": "observed" if role == "sample_manifest" else "derived",
            }
        )
    for audit in audits:
        parts.append(
            {
                "@id": f"audits/{audit.audit_id}.json",
                "@type": "File",
                "name": f"Attenuation interpretive audit {audit.audit_id}",
                "encodingFormat": "application/json",
                "sha256": audit.audit_digest,
                "epistemologicalStatus": "estimated",
                "calibrationGateStatus": "blocked",
            }
        )

    date_iso = (
        analysis.created_at.replace(tzinfo=timezone.utc).isoformat()
        if analysis.created_at.tzinfo is None
        else analysis.created_at.astimezone(timezone.utc).isoformat()
    )
    metadata = _assemble_crate(
        name=f"MEDUSA Transcriptomics Crate: {analysis.analysis_id}",
        description=(
            f"FAIR RO-Crate 1.1 package for transcriptomics analysis {analysis.analysis_id} "
            f"(study={analysis.metadata_json.get('study_accession')}, "
            f"organism={analysis.metadata_json.get('organism')}). Research-only."
        ),
        date_published=date_iso,
        license_ref=dataset.license_reference or DEFAULT_LICENSE_URL,
        access_condition=_dataset_access_condition(dataset),
        parts=parts,
        prov_bundle=prov_bundle,
        extra_root_fields={
            "medusaAnalysisId": analysis.analysis_id,
            "medusaAnalysisDigest": analysis.analysis_digest,
            "medusaDataScope": analysis.data_scope,
            "medusaCalibrationGateStatus": "blocked",
        },
        epistemological_categories=["observed", "derived", "estimated"],
    )
    crate_digest = sha256_text(canonical_json(metadata))
    return {
        "analysis_id": analysis.analysis_id,
        "dataset_id": analysis.dataset_id,
        "fair_profile": RO_CRATE_PROFILE,
        "crate_digest": crate_digest,
        "prov_digest": prov_bundle["prov_digest"],
        "ro_crate_metadata": metadata,
        "prov_o": prov_bundle["jsonld"],
        "clinical_use_authorized": False,
    }


def build_multiomics_ro_crate(db: Session, analysis_id: str) -> dict[str, Any]:
    """Construct an RO-Crate 1.1 descriptor paired with W3C PROV-O for a MultiOmicsAnalysis."""
    analysis = db.get(MultiOmicsAnalysis, analysis_id)
    if analysis is None:
        raise HTTPException(404, "Multi-omics analysis not found")
    dataset = db.get(Dataset, analysis.dataset_id)
    if dataset is None:
        raise HTTPException(404, "Dataset for multi-omics analysis not found")
    prov_bundle = build_multiomics_prov_graph(db, analysis_id)

    from medusa.bioinformatics.storage import DERIVED_ARTIFACT_ROLES

    parts: list[dict[str, Any]] = []
    for role, item in sorted((analysis.artifact_manifest_json or {}).items()):
        parts.append(
            {
                "@id": item.get("relative_path", f"{analysis_id}/{role}"),
                "@type": "File",
                "name": f"Multi-omics ({analysis.modality}) artifact ({role})",
                "encodingFormat": "text/csv",
                "contentSize": item.get("size_bytes"),
                "sha256": item.get("sha256"),
                "epistemologicalStatus": "derived" if role in DERIVED_ARTIFACT_ROLES else "observed",
            }
        )
    parts.append(
        {
            "@id": f"reports/{analysis.analysis_id}_summary.json",
            "@type": "File",
            "name": f"Multi-omics QC and differential summary ({analysis.modality})",
            "encodingFormat": "application/json",
            "sha256": analysis.analysis_digest,
            "epistemologicalStatus": "estimated",
            "calibrationGateStatus": "blocked",
        }
    )

    date_iso = (
        analysis.created_at.replace(tzinfo=timezone.utc).isoformat()
        if analysis.created_at.tzinfo is None
        else analysis.created_at.astimezone(timezone.utc).isoformat()
    )
    metadata = _assemble_crate(
        name=f"MEDUSA Multi-Omics Crate ({analysis.modality}): {analysis.analysis_id}",
        description=(
            f"FAIR RO-Crate 1.1 package for {analysis.modality} analysis {analysis.analysis_id} "
            f"(study={analysis.metadata_json.get('study_accession')}, "
            f"organism={analysis.metadata_json.get('organism')}). Research-only."
        ),
        date_published=date_iso,
        license_ref=dataset.license_reference or DEFAULT_LICENSE_URL,
        access_condition=_dataset_access_condition(dataset),
        parts=parts,
        prov_bundle=prov_bundle,
        extra_root_fields={
            "medusaAnalysisId": analysis.analysis_id,
            "medusaModality": analysis.modality,
            "medusaAnalysisDigest": analysis.analysis_digest,
            "medusaDataScope": analysis.data_scope,
            "medusaCalibrationGateStatus": "blocked",
        },
        epistemological_categories=["observed", "derived", "estimated"],
    )
    crate_digest = sha256_text(canonical_json(metadata))
    return {
        "analysis_id": analysis.analysis_id,
        "dataset_id": analysis.dataset_id,
        "modality": analysis.modality,
        "fair_profile": RO_CRATE_PROFILE,
        "crate_digest": crate_digest,
        "prov_digest": prov_bundle["prov_digest"],
        "ro_crate_metadata": metadata,
        "prov_o": prov_bundle["jsonld"],
        "clinical_use_authorized": False,
    }


def build_cellular_run_ro_crate(db: Session, run_id: str) -> dict[str, Any]:
    """Construct an RO-Crate 1.1 descriptor paired with W3C PROV-O for a four-layer cellular run."""
    from medusa.cellular.modules import MODULE_BY_CODE

    row = db.get(BiologicalModuleRun, run_id)
    if row is None or row.module_code not in MODULE_BY_CODE:
        raise HTTPException(404, "Cellular module run not found")

    prov_bundle = build_cellular_run_prov_graph(db, run_id)
    layers = row.result_json.get("layers", {})
    parts = [
        {
            "@id": f"cellular/{row.run_id}_four_layer_report.json",
            "@type": "File",
            "name": f"Four-layer cellular execution report ({row.module_code})",
            "encodingFormat": "application/json",
            "sha256": row.run_digest,
            "epistemologicalStatus": "simulated",
            "calibrationGateStatus": "blocked",
        },
        {
            "@id": f"biology/cellular/modules/{row.module_code}/sbml",
            "@type": "File",
            "name": f"SBML L3V2 Core backbone ({row.module_code})",
            "encodingFormat": "application/sbml+xml",
            "epistemologicalStatus": "simulated",
        },
        {
            "@id": f"biology/cellular/modules/{row.module_code}/cellml",
            "@type": "File",
            "name": f"CellML 2.0 backbone ({row.module_code})",
            "encodingFormat": "application/cellml+xml",
            "epistemologicalStatus": "simulated",
        },
    ]
    date_iso = (
        row.created_at.replace(tzinfo=timezone.utc).isoformat()
        if row.created_at.tzinfo is None
        else row.created_at.astimezone(timezone.utc).isoformat()
    )
    metadata = _assemble_crate(
        name=f"MEDUSA Four-Layer Cellular Crate ({row.module_code}): {row.run_id}",
        description=(
            f"FAIR RO-Crate 1.1 package for Marco 4 cellular module '{row.module_code}' "
            f"(version {row.module_version}). Synthetic-only research artifact; calibration gate blocked."
        ),
        date_published=date_iso,
        license_ref=DEFAULT_LICENSE_URL,
        access_condition="synthetic_research_only",
        parts=parts,
        prov_bundle=prov_bundle,
        extra_root_fields={
            "medusaRunId": row.run_id,
            "medusaModuleCode": row.module_code,
            "medusaModuleVersion": row.module_version,
            "medusaRunDigest": row.run_digest,
            "medusaDataScope": row.data_scope,
            "medusaLayerCount": len(layers),
            "medusaLayer3ReviewStatus": row.provenance_json.get("layer_3_review_status"),
            "medusaCalibrationGateStatus": "blocked",
        },
        epistemological_categories=["derived", "simulated"],
    )
    crate_digest = sha256_text(canonical_json(metadata))
    return {
        "run_id": row.run_id,
        "module_code": row.module_code,
        "fair_profile": RO_CRATE_PROFILE,
        "crate_digest": crate_digest,
        "prov_digest": prov_bundle["prov_digest"],
        "ro_crate_metadata": metadata,
        "prov_o": prov_bundle["jsonld"],
        "clinical_use_authorized": False,
    }


def _collect_gse_crate_files(workdir: Path, modes: list[str]) -> list[Path]:
    files: list[Path] = []
    fixed_candidates = [
        workdir / "metadata" / "sample_manifest.csv",
        workdir / "metadata" / "runs_manifest.tsv",
        workdir / "metadata" / "reconciliation_report.json",
        workdir / "processed" / "processed_file_manifest.json",
        workdir / "processed" / "combined_matrix_manifest.json",
        workdir / "reference" / "ensembl_97" / "reference_manifest.json",
        workdir / "reference" / "ensembl_97" / "salmon_index_version.json",
        workdir / "quant" / "salmon" / "quant_manifest.json",
        workdir / "published_reference" / "supplementary_manifest.json",
        workdir / "api_bundles" / "api_bundle_manifest.json",
        workdir / "reports" / "research_dossier.json",
    ]
    files.extend(p for p in fixed_candidates if p.is_file())
    files.extend(sorted((workdir / "published_reference").glob("*.json")))
    files.extend(sorted((workdir / "published_reference").glob("1556365_SuppTable*.csv")))
    for mode_name in modes:
        mode_dir = workdir / "analysis" / mode_name
        files.extend(sorted(mode_dir.glob("*.*")))
    files.extend(sorted((workdir / "reports").glob("*")))

    unique: dict[Path, None] = {}
    for item in files:
        if item.is_file():
            unique[item.resolve()] = None
    return sorted(unique, key=lambda p: p.relative_to(workdir.resolve()).as_posix())


def build_gse134986_ro_crate(workdir: Path, *, mode: str = "all") -> dict[str, Any]:
    """Build RO-Crate 1.1 metadata and W3C PROV-O bundle for local GSE134986 artifacts."""
    workdir = workdir.resolve()
    prov_bundle = build_gse134986_prov_graph(workdir, mode=mode)
    modes = prov_bundle["modes_included"] or _available_gse_modes(workdir, mode)

    parts: list[dict[str, Any]] = []
    for file_path in _collect_gse_crate_files(workdir, modes):
        rel = file_path.relative_to(workdir).as_posix()
        sha, size = file_sha256_and_size(file_path)
        if rel.startswith("published_reference/") and file_path.suffix.lower() == ".csv":
            blocked = is_html_challenge_file(file_path)
            access_cond = "blocked_by_remote_pow_html" if blocked else "verified_published_csv"
            epistemic = "observed"
        elif rel.startswith(("metadata/", "reference/")):
            access_cond = "public_authorized"
            epistemic = "observed"
        elif rel.startswith(("processed/", "quant/")):
            access_cond = "public_authorized"
            epistemic = "derived"
        else:
            access_cond = "public_authorized"
            epistemic = "estimated"
        parts.append(
            {
                "@id": rel,
                "@type": "File",
                "name": file_path.name,
                "encodingFormat": guess_media_type(file_path),
                "contentSize": size,
                "sha256": sha,
                "epistemologicalStatus": epistemic,
                "accessCondition": access_cond,
            }
        )

    dossier = json.loads((workdir / "reports" / "research_dossier.json").read_text(encoding="utf-8"))
    metadata = _assemble_crate(
        name="MEDUSA GSE134986 Reproducibility & Interpretive Attenuation RO-Crate",
        description=(
            "FAIR RO-Crate 1.1 + W3C PROV-O package covering GSE134986 metadata, reference manifests, "
            "Salmon quantification provenance, DESeq2 analysis modes ("
            f"{', '.join(modes) or 'none'}), and RI5-RI15 attenuation/design reports. "
            "Cell-line HEK293T data only; does not authorize MQC/mtUPR calibration or clinical use."
        ),
        date_published="2026-11-14T00:00:00+00:00",
        license_ref=DEFAULT_LICENSE_URL,
        access_condition="public_authorized_with_gated_raw_and_pmc_pow",
        parts=parts,
        prov_bundle=prov_bundle,
        extra_root_fields={
            "medusaStudy": dossier.get("study", "GSE134986"),
            "medusaBioProject": dossier.get("bioproject", "PRJNA557038"),
            "medusaSraStudy": dossier.get("sra_study", "SRP216602"),
            "medusaModesIncluded": modes,
            "medusaCalibrationGateStatus": "blocked",
        },
        epistemological_categories=["observed", "derived", "estimated"],
    )
    crate_digest = sha256_text(canonical_json(metadata))
    return {
        "study": dossier.get("study", "GSE134986"),
        "modes_included": modes,
        "fair_profile": RO_CRATE_PROFILE,
        "crate_digest": crate_digest,
        "prov_digest": prov_bundle["prov_digest"],
        "part_count": len(parts),
        "ro_crate_metadata": metadata,
        "prov_o": prov_bundle["jsonld"],
        "prov_o_turtle": prov_bundle["turtle"],
        "clinical_use_authorized": False,
    }


def export_gse134986_fair_crate(
    workdir: Path,
    output_dir: Path | None = None,
    *,
    mode: str = "all",
) -> dict[str, Any]:
    """Persist RO-Crate 1.1 (`ro-crate-metadata.json`), `prov_o.jsonld`, `prov_o.ttl`, and manifest."""
    workdir = workdir.resolve()
    target_dir = (output_dir or (workdir / "fair")).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)

    bundle = build_gse134986_ro_crate(workdir, mode=mode)
    files_to_write = {
        "ro-crate-metadata.json": json.dumps(bundle["ro_crate_metadata"], indent=2, sort_keys=True) + "\n",
        "prov_o.jsonld": json.dumps(bundle["prov_o"], indent=2, sort_keys=True) + "\n",
        "prov_o.ttl": bundle["prov_o_turtle"],
    }

    written: dict[str, Any] = {}
    for filename, text in files_to_write.items():
        path = target_dir / filename
        path.write_text(text, encoding="utf-8")
        sha, size = file_sha256_and_size(path)
        written[filename] = {"path": str(path), "sha256": sha, "size_bytes": size}

    manifest = {
        "fair_profile": RO_CRATE_PROFILE,
        "prov_vocabulary": "http://www.w3.org/ns/prov#",
        "medusa_core_version": CORE_VERSION,
        "medusa_integration_release": INTEGRATION_RELEASE,
        "study": bundle["study"],
        "modes_included": bundle["modes_included"],
        "part_count": bundle["part_count"],
        "crate_digest": bundle["crate_digest"],
        "prov_digest": bundle["prov_digest"],
        "clinical_use_authorized": False,
        "exported_at_utc": datetime.now(timezone.utc).isoformat(),
        "generated_files": {
            name: {"filename": name, "sha256": meta["sha256"], "size_bytes": meta["size_bytes"]}
            for name, meta in written.items()
        },
    }
    manifest_path = target_dir / "fair_export_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    m_sha, m_size = file_sha256_and_size(manifest_path)
    manifest["manifest_sha256"] = m_sha
    manifest["manifest_size_bytes"] = m_size
    return manifest


def resolve_gse134986_workdir() -> Path:
    """Resolve GSE134986 workdir from env override or repo default."""
    env_dir = os.getenv("MEDUSA_GSE134986_WORKDIR")
    if env_dir:
        return Path(env_dir).resolve()
    return (Path(__file__).resolve().parents[3] / "data" / "GSE134986").resolve()

