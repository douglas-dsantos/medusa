"""W3C PROV-O JSON-LD and Turtle provenance graph builders for MEDUSA."""

from __future__ import annotations

import csv
import hashlib
import json
import mimetypes
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from medusa.domain.models import (
    AuditEvent,
    BiologicalModuleRun,
    BiologicalRunLink,
    Dataset,
    Measurement,
    MeasurementLineage,
    MechanisticModelRecord,
    MechanisticRunRecord,
    ModelRun,
    ModelRunEvent,
    ModelRunInput,
    ModelRunOutput,
    ModelVersion,
    MultiOmicsAnalysis,
    MultiOmicsAnalysisLink,
    ResearchSubject,
    TranscriptomicsAnalysis,
    TranscriptomicsAnalysisLink,
    TranscriptomicsInterpretiveAudit,
)


PROV_NS = "http://www.w3.org/ns/prov#"
MEDUSA_NS = "https://medusa.research.local/vocab#"
DCTERMS_NS = "http://purl.org/dc/terms/"
SCHEMA_NS = "https://schema.org/"
XSD_NS = "http://www.w3.org/2001/XMLSchema#"

PROV_O_CONTEXT: dict[str, Any] = {
    "prov": PROV_NS,
    "medusa": MEDUSA_NS,
    "dcterms": DCTERMS_NS,
    "schema": SCHEMA_NS,
    "xsd": XSD_NS,
    "id": "@id",
    "type": "@type",
}

_SAFE_TOKEN_RE = re.compile(r"[^A-Za-z0-9._-]+")
_HTML_SIGNALS = ("<html", "<!doctype html", "awswaf", "challenge", "javascript is disabled")


def canonical_json(value: Any) -> str:
    """Return canonical sorted JSON suitable for deterministic SHA-256 digests."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def sha256_text(text: str) -> str:
    """Return hex SHA-256 digest for UTF-8 text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def file_sha256_and_size(path: Path) -> tuple[str, int]:
    """Stream-compute SHA-256 and byte size without loading large files into RAM."""
    digest = hashlib.sha256()
    total = 0
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
            total += len(chunk)
    return digest.hexdigest(), total


def is_html_challenge_file(path: Path, sniff_bytes: int = 2048) -> bool:
    """Detect HTML/anti-bot challenge placeholders saved in place of tabular downloads."""
    if not path.is_file():
        return False
    try:
        snippet = path.read_bytes()[:sniff_bytes].decode("utf-8", errors="ignore").lstrip().lower()
    except OSError:
        return False
    return snippet.startswith("<") and any(token in snippet for token in _HTML_SIGNALS)


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc).isoformat()
    return dt.astimezone(timezone.utc).isoformat()


def _iri(kind: str, raw_id: str) -> str:
    """Construct a clean deterministic MEDUSA URN/URI safe for JSON-LD and Turtle."""
    cleaned = _SAFE_TOKEN_RE.sub("-", raw_id.strip()) or "item"
    return f"urn:medusa:{kind}:{quote(cleaned, safe='.-_:/')}"


def _turtle_escape(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\r", "\\r")
        .replace("\t", "\\t")
    )


def _format_turtle_object(value: Any) -> str:
    if isinstance(value, dict) and "@id" in value:
        return f"<{value['@id']}>"
    if isinstance(value, dict) and "@value" in value:
        datatype = value.get("@type")
        escaped = _turtle_escape(str(value["@value"]))
        if datatype:
            return f'"{escaped}"^^<{datatype}>' if ":" not in datatype else f'"{escaped}"^^{datatype}'
        return f'"{escaped}"'
    if isinstance(value, bool):
        return f'"{str(value).lower()}"^^xsd:boolean'
    if isinstance(value, int):
        return f'"{value}"^^xsd:integer'
    if isinstance(value, float):
        return f'"{value}"^^xsd:double'
    return f'"{_turtle_escape(str(value))}"'


class ProvGraphBuilder:
    """Deterministic W3C PROV-O graph accumulator serializing to JSON-LD and Turtle."""

    def __init__(self) -> None:
        self._nodes: dict[str, dict[str, Any]] = {}

    def _ensure_node(self, node_id: str, primary_type: str) -> dict[str, Any]:
        existing = self._nodes.get(node_id)
        if existing is None:
            existing = {"@id": node_id, "@type": [primary_type]}
            self._nodes[node_id] = existing
        else:
            types = existing["@type"]
            if primary_type not in types:
                types.append(primary_type)
        return existing

    def _set_props(self, node: dict[str, Any], props: dict[str, Any]) -> None:
        for key, value in props.items():
            if value is None:
                continue
            if isinstance(value, list):
                existing = node.setdefault(key, [])
                for item in value:
                    if item is not None and item not in existing:
                        existing.append(item)
            else:
                node[key] = value

    def add_entity(self, entity_id: str, **props: Any) -> str:
        node = self._ensure_node(entity_id, "prov:Entity")
        self._set_props(node, props)
        return entity_id

    def add_activity(self, activity_id: str, **props: Any) -> str:
        node = self._ensure_node(activity_id, "prov:Activity")
        self._set_props(node, props)
        return activity_id

    def add_agent(self, agent_id: str, agent_subtype: str = "prov:SoftwareAgent", **props: Any) -> str:
        node = self._ensure_node(agent_id, "prov:Agent")
        if agent_subtype and agent_subtype not in node["@type"]:
            node["@type"].append(agent_subtype)
        self._set_props(node, props)
        return agent_id

    def link(self, subject_id: str, predicate: str, object_id: str) -> None:
        node = self._nodes[subject_id]
        refs = node.setdefault(predicate, [])
        ref = {"@id": object_id}
        if ref not in refs:
            refs.append(ref)

    def to_jsonld(self) -> dict[str, Any]:
        ordered_ids = sorted(self._nodes)
        graph = []
        for node_id in ordered_ids:
            raw = dict(self._nodes[node_id])
            raw["@type"] = sorted(raw["@type"]) if len(raw["@type"]) > 1 else raw["@type"][0]
            ordered_node = {"@id": raw.pop("@id"), "@type": raw.pop("@type")}
            for key in sorted(raw):
                ordered_node[key] = raw[key]
            graph.append(ordered_node)
        return {"@context": PROV_O_CONTEXT, "@graph": graph}

    def to_turtle(self) -> str:
        lines = [
            f"@prefix prov: <{PROV_NS}> .",
            f"@prefix medusa: <{MEDUSA_NS}> .",
            f"@prefix dcterms: <{DCTERMS_NS}> .",
            f"@prefix schema: <{SCHEMA_NS}> .",
            f"@prefix xsd: <{XSD_NS}> .",
            "",
        ]
        for node in self.to_jsonld()["@graph"]:
            types = node["@type"] if isinstance(node["@type"], list) else [node["@type"]]
            type_list = ", ".join(types)
            triples = [f"<{node['@id']}> a {type_list}"]
            for pred, val in node.items():
                if pred in {"@id", "@type"}:
                    continue
                values = val if isinstance(val, list) else [val]
                formatted = ", ".join(_format_turtle_object(v) for v in values)
                triples.append(f"    {pred} {formatted}")
            lines.append(" ;\n".join(triples) + " .\n")
        return "\n".join(lines).rstrip() + "\n"

    def counts(self) -> dict[str, int]:
        graph = self.to_jsonld()["@graph"]
        def has_type(node: dict[str, Any], target: str) -> bool:
            raw = node["@type"]
            return target in raw if isinstance(raw, list) else raw == target

        return {
            "total_nodes": len(graph),
            "entities": sum(1 for n in graph if has_type(n, "prov:Entity")),
            "activities": sum(1 for n in graph if has_type(n, "prov:Activity")),
            "agents": sum(1 for n in graph if has_type(n, "prov:Agent")),
        }


def _dataset_access_condition(dataset: Dataset) -> str:
    if dataset.source_type == "restricted_pseudonymized":
        return "restricted_pseudonymized_requires_governance_approval"
    if dataset.source_type == "public_authorized":
        return f"public_authorized:{dataset.access_status}"
    return f"synthetic_research_only:{dataset.access_status}"


def _add_platform_agent(builder: ProvGraphBuilder) -> str:
    return builder.add_agent(
        _iri("agent", "medusa-platform-4.63.0-RI15"),
        agent_subtype="prov:SoftwareAgent",
        **{
            "schema:name": "MEDUSA Research Platform",
            "schema:softwareVersion": "4.63.0 / 4.104.0-RI15",
            "medusa:clinicalUseAuthorized": False,
        },
    )


def _attach_model_run_to_prov(
    builder: ProvGraphBuilder,
    db: Session,
    run: ModelRun,
    platform_agent_iri: str,
    *,
    dataset_iri: str | None = None,
) -> str:
    activity_iri = _iri("model-run", run.run_id)
    version = db.get(ModelVersion, run.model_version_id)
    model_agent_iri = _iri("model-version", run.model_version_id)
    builder.add_agent(
        model_agent_iri,
        agent_subtype="prov:SoftwareAgent",
        **{
            "dcterms:identifier": run.model_version_id,
            "schema:name": version.model_name if version else run.model_version_id,
            "schema:version": version.version if version else None,
            "medusa:validationStatus": version.validation_status if version else "experimental",
            "medusa:codeDigest": version.code_digest if version else None,
            "medusa:clinicalUseAuthorized": False,
        },
    )
    actor_agent_iri = _iri("actor", run.requested_by)
    builder.add_agent(
        actor_agent_iri,
        agent_subtype="prov:Person",
        **{"dcterms:identifier": run.requested_by},
    )
    builder.add_activity(
        activity_iri,
        **{
            "dcterms:identifier": run.run_id,
            "medusa:runStatus": run.run_status,
            "medusa:parametersDigest": run.parameters_digest,
            "medusa:codeDigest": run.code_digest,
            "prov:startedAtTime": _iso(run.started_at or run.created_at),
            "prov:endedAtTime": _iso(run.completed_at),
            "medusa:clinicalUseAuthorized": False,
        },
    )
    builder.link(activity_iri, "prov:wasAssociatedWith", model_agent_iri)
    builder.link(activity_iri, "prov:wasAssociatedWith", actor_agent_iri)
    builder.link(activity_iri, "prov:wasAssociatedWith", platform_agent_iri)
    if dataset_iri:
        builder.link(activity_iri, "prov:used", dataset_iri)

    inputs = db.scalars(select(ModelRunInput).where(ModelRunInput.run_id == run.run_id)).all()
    for inp in inputs:
        m_iri = _iri("measurement", inp.measurement_id)
        builder.add_entity(m_iri, **{"dcterms:identifier": inp.measurement_id, "medusa:inputRole": inp.input_role})
        builder.link(activity_iri, "prov:used", m_iri)

    outputs = db.scalars(select(ModelRunOutput).where(ModelRunOutput.run_id == run.run_id)).all()
    for out in outputs:
        m_iri = _iri("measurement", out.measurement_id)
        builder.add_entity(m_iri, **{"dcterms:identifier": out.measurement_id, "medusa:outputRole": out.output_role})
        builder.link(m_iri, "prov:wasGeneratedBy", activity_iri)
    return activity_iri


def _attach_measurement_to_prov(
    builder: ProvGraphBuilder,
    db: Session,
    m: Measurement,
    dataset: Dataset,
    dataset_iri: str,
) -> str:
    m_iri = _iri("measurement", m.measurement_id)
    restricted = dataset.source_type == "restricted_pseudonymized"
    builder.add_entity(
        m_iri,
        **{
            "dcterms:identifier": m.measurement_id,
            "medusa:epistemologicalStatus": m.provenance,
            "medusa:qualityStatus": m.quality_status,
            "medusa:domainId": m.domain_id,
            "medusa:variableCode": m.variable_code,
            "medusa:unit": m.unit,
            "medusa:methodId": m.method_id,
            "medusa:transformationId": m.transformation_id,
            "medusa:subjectRef": "redacted_pseudonymized_subject" if restricted else m.subject_id,
            "prov:generatedAtTime": _iso(m.created_at),
            "medusa:clinicalUseAuthorized": False,
        },
    )
    builder.link(m_iri, "prov:wasDerivedFrom", dataset_iri)
    if m.model_run_id:
        builder.link(m_iri, "prov:wasGeneratedBy", _iri("model-run", m.model_run_id))

    parents = db.scalars(
        select(MeasurementLineage).where(MeasurementLineage.child_measurement_id == m.measurement_id)
    ).all()
    for lin in parents:
        parent_iri = _iri("measurement", lin.parent_measurement_id)
        builder.add_entity(parent_iri, **{"dcterms:identifier": lin.parent_measurement_id})
        builder.link(m_iri, "prov:wasDerivedFrom", parent_iri)
    return m_iri


def _attach_transcriptomics_to_prov(
    builder: ProvGraphBuilder,
    db: Session,
    analysis: TranscriptomicsAnalysis,
    platform_agent_iri: str,
) -> str:
    tx_iri = _iri("transcriptomics-analysis", analysis.analysis_id)
    act_iri = _iri("transcriptomics-activity", analysis.analysis_id)
    ds_iri = _iri("dataset", analysis.dataset_id)
    builder.add_entity(ds_iri, **{"dcterms:identifier": analysis.dataset_id})
    builder.add_agent(
        _iri("actor", analysis.created_by),
        agent_subtype="prov:Person",
        **{"dcterms:identifier": analysis.created_by},
    )
    builder.add_activity(
        act_iri,
        **{
            "dcterms:identifier": f"TX-RUN-{analysis.analysis_id}",
            "prov:startedAtTime": _iso(analysis.created_at),
            "medusa:dataScope": analysis.data_scope,
            "medusa:quantificationMethod": analysis.metadata_json.get("quantification_method"),
            "medusa:differentialMethod": analysis.metadata_json.get("differential_method"),
        },
    )
    builder.link(act_iri, "prov:used", ds_iri)
    builder.link(act_iri, "prov:wasAssociatedWith", platform_agent_iri)
    builder.link(act_iri, "prov:wasAssociatedWith", _iri("actor", analysis.created_by))

    builder.add_entity(
        tx_iri,
        **{
            "dcterms:identifier": analysis.analysis_id,
            "medusa:epistemologicalStatus": "estimated",
            "medusa:analysisStatus": analysis.analysis_status,
            "medusa:dataScope": analysis.data_scope,
            "medusa:sha256": analysis.analysis_digest,
            "medusa:studyAccession": analysis.metadata_json.get("study_accession"),
            "medusa:organism": analysis.metadata_json.get("organism"),
            "medusa:tissue": analysis.metadata_json.get("tissue"),
            "medusa:clinicalUseAuthorized": False,
            "prov:generatedAtTime": _iso(analysis.created_at),
        },
    )
    builder.link(tx_iri, "prov:wasGeneratedBy", act_iri)
    builder.link(tx_iri, "prov:wasDerivedFrom", ds_iri)

    for artifact_key, artifact_info in sorted((analysis.artifact_manifest_json or {}).items()):
        art_iri = _iri("transcriptomics-artifact", f"{analysis.analysis_id}/{artifact_key}")
        builder.add_entity(
            art_iri,
            **{
                "dcterms:identifier": artifact_info.get("relative_path", artifact_key),
                "medusa:artifactRole": artifact_key,
                "medusa:sha256": artifact_info.get("sha256"),
                "medusa:sizeBytes": artifact_info.get("size_bytes"),
                "medusa:epistemologicalStatus": "derived" if artifact_key != "sample_manifest" else "observed",
            },
        )
        builder.link(art_iri, "prov:wasGeneratedBy", act_iri)
        builder.link(tx_iri, "prov:used", art_iri)

    audits = db.scalars(
        select(TranscriptomicsInterpretiveAudit)
        .where(TranscriptomicsInterpretiveAudit.analysis_id == analysis.analysis_id)
        .order_by(TranscriptomicsInterpretiveAudit.created_at)
    ).all()
    for audit in audits:
        audit_iri = _iri("transcriptomics-audit", audit.audit_id)
        builder.add_entity(
            audit_iri,
            **{
                "dcterms:identifier": audit.audit_id,
                "medusa:epistemologicalStatus": "estimated",
                "medusa:auditStatus": audit.audit_status,
                "medusa:sha256": audit.audit_digest,
                "medusa:baselineContrast": audit.baseline_contrast_id,
                "medusa:perturbedContrast": audit.perturbed_contrast_id,
                "medusa:interactionContrast": audit.interaction_contrast_id,
                "medusa:clinicalUseAuthorized": False,
                "prov:generatedAtTime": _iso(audit.created_at),
            },
        )
        builder.link(audit_iri, "prov:wasDerivedFrom", tx_iri)
    return tx_iri


def _attach_multiomics_to_prov(
    builder: ProvGraphBuilder,
    analysis: MultiOmicsAnalysis,
    platform_agent_iri: str,
    dataset: Dataset | None = None,
) -> str:
    mo_iri = _iri("multiomics-analysis", analysis.analysis_id)
    act_iri = _iri("multiomics-activity", analysis.analysis_id)
    ds_iri = _iri("dataset", analysis.dataset_id)
    builder.add_entity(ds_iri, **{"dcterms:identifier": analysis.dataset_id})
    builder.add_agent(
        _iri("actor", analysis.created_by),
        agent_subtype="prov:Person",
        **{"dcterms:identifier": analysis.created_by},
    )
    meta = analysis.metadata_json or {}
    builder.add_activity(
        act_iri,
        **{
            "dcterms:identifier": f"MO-RUN-{analysis.analysis_id}",
            "prov:startedAtTime": _iso(analysis.created_at),
            "medusa:modality": analysis.modality,
            "medusa:dataScope": analysis.data_scope,
            "medusa:dataLevel": meta.get("data_level"),
            "medusa:featureNamespace": meta.get("feature_namespace"),
            "medusa:quantificationOrAssayMethod": meta.get("quantification_or_assay_method"),
        },
    )
    builder.link(act_iri, "prov:used", ds_iri)
    builder.link(act_iri, "prov:wasAssociatedWith", platform_agent_iri)
    builder.link(act_iri, "prov:wasAssociatedWith", _iri("actor", analysis.created_by))

    entity_props: dict[str, Any] = {
        "dcterms:identifier": analysis.analysis_id,
        "medusa:modality": analysis.modality,
        "medusa:epistemologicalStatus": "estimated",
        "medusa:analysisStatus": analysis.analysis_status,
        "medusa:dataScope": analysis.data_scope,
        "medusa:sha256": analysis.analysis_digest,
        "medusa:studyAccession": meta.get("study_accession"),
        "medusa:organism": meta.get("organism"),
        "medusa:tissue": meta.get("tissue"),
        "medusa:calibrationGateStatus": "blocked",
        "medusa:clinicalUseAuthorized": False,
        "prov:generatedAtTime": _iso(analysis.created_at),
    }
    if dataset is not None and dataset.source_type == "restricted_pseudonymized":
        entity_props["medusa:subjectPrivacyStatus"] = "redacted_pseudonymized_subject"
    builder.add_entity(mo_iri, **entity_props)
    builder.link(mo_iri, "prov:wasGeneratedBy", act_iri)
    builder.link(mo_iri, "prov:wasDerivedFrom", ds_iri)

    for artifact_key, artifact_info in sorted((analysis.artifact_manifest_json or {}).items()):
        art_iri = _iri("multiomics-artifact", f"{analysis.analysis_id}/{artifact_key}")
        from medusa.bioinformatics.storage import DERIVED_ARTIFACT_ROLES

        is_derived = artifact_key in DERIVED_ARTIFACT_ROLES
        builder.add_entity(
            art_iri,
            **{
                "dcterms:identifier": artifact_info.get("relative_path", artifact_key),
                "medusa:modality": analysis.modality,
                "medusa:artifactRole": artifact_key,
                "medusa:sha256": artifact_info.get("sha256"),
                "medusa:sizeBytes": artifact_info.get("size_bytes"),
                "medusa:epistemologicalStatus": "derived" if is_derived else "observed",
            },
        )
        if is_derived:
            builder.link(art_iri, "prov:wasGeneratedBy", act_iri)
            builder.link(mo_iri, "prov:wasDerivedFrom", art_iri)
        else:
            builder.link(act_iri, "prov:used", art_iri)
            builder.link(mo_iri, "prov:used", art_iri)

    return mo_iri


def build_dataset_prov_graph(db: Session, dataset_id: str) -> dict[str, Any]:
    """Build deterministic W3C PROV-O JSON-LD & Turtle graph for a Data Core dataset."""
    dataset = db.get(Dataset, dataset_id)
    if dataset is None:
        raise HTTPException(404, "Dataset not found")

    builder = ProvGraphBuilder()
    platform_agent = _add_platform_agent(builder)
    ds_iri = _iri("dataset", dataset.dataset_id)
    subject_count = db.scalar(
        select(func.count()).select_from(ResearchSubject).where(ResearchSubject.dataset_id == dataset.dataset_id)
    ) or 0
    builder.add_entity(
        ds_iri,
        **{
            "dcterms:identifier": dataset.dataset_id,
            "schema:name": dataset.name,
            "schema:version": dataset.version,
            "dcterms:license": dataset.license_reference,
            "medusa:sourceType": dataset.source_type,
            "medusa:accessStatus": dataset.access_status,
            "medusa:accessCondition": _dataset_access_condition(dataset),
            "medusa:authorizationReference": dataset.authorization_reference,
            "medusa:subjectCount": int(subject_count),
            "prov:generatedAtTime": _iso(dataset.created_at),
            "medusa:clinicalUseAuthorized": False,
        },
    )
    builder.link(ds_iri, "prov:wasAttributedTo", platform_agent)

    runs = db.scalars(
        select(ModelRun).where(ModelRun.dataset_id == dataset.dataset_id).order_by(ModelRun.created_at)
    ).all()
    for run in runs:
        _attach_model_run_to_prov(builder, db, run, platform_agent, dataset_iri=ds_iri)

    measurements = db.scalars(
        select(Measurement).where(Measurement.dataset_id == dataset.dataset_id).order_by(Measurement.created_at)
    ).all()
    for m in measurements:
        _attach_measurement_to_prov(builder, db, m, dataset, ds_iri)

    tx_analyses = db.scalars(
        select(TranscriptomicsAnalysis)
        .where(TranscriptomicsAnalysis.dataset_id == dataset.dataset_id)
        .order_by(TranscriptomicsAnalysis.created_at)
    ).all()
    for tx in tx_analyses:
        _attach_transcriptomics_to_prov(builder, db, tx, platform_agent)

    mo_analyses = db.scalars(
        select(MultiOmicsAnalysis)
        .where(MultiOmicsAnalysis.dataset_id == dataset.dataset_id)
        .order_by(MultiOmicsAnalysis.created_at, MultiOmicsAnalysis.analysis_id)
    ).all()
    for mo in mo_analyses:
        _attach_multiomics_to_prov(builder, mo, platform_agent, dataset=dataset)

    audit_count = db.scalar(
        select(func.count())
        .select_from(AuditEvent)
        .where(AuditEvent.resource_type == "dataset", AuditEvent.resource_id == dataset.dataset_id)
    ) or 0

    jsonld = builder.to_jsonld()
    turtle = builder.to_turtle()
    prov_digest = sha256_text(canonical_json(jsonld))
    return {
        "dataset_id": dataset.dataset_id,
        "prov_vocabulary": PROV_NS,
        "prov_digest": prov_digest,
        "summary": {
            **builder.counts(),
            "model_run_count": len(runs),
            "measurement_count": len(measurements),
            "transcriptomics_analysis_count": len(tx_analyses),
            "multiomics_analysis_count": len(mo_analyses),
            "dataset_audit_event_count": int(audit_count),
            "access_condition": _dataset_access_condition(dataset),
        },
        "jsonld": jsonld,
        "turtle": turtle,
        "clinical_use_authorized": False,
    }


def build_model_run_prov_graph(db: Session, run_id: str) -> dict[str, Any]:
    """Build deterministic W3C PROV-O graph for an individual ModelRun."""
    run = db.get(ModelRun, run_id)
    if run is None:
        raise HTTPException(404, "Model run not found")
    dataset = db.get(Dataset, run.dataset_id)
    if dataset is None:
        raise HTTPException(404, "Dataset for model run not found")

    builder = ProvGraphBuilder()
    platform_agent = _add_platform_agent(builder)
    ds_iri = _iri("dataset", dataset.dataset_id)
    builder.add_entity(
        ds_iri,
        **{
            "dcterms:identifier": dataset.dataset_id,
            "schema:name": dataset.name,
            "medusa:accessCondition": _dataset_access_condition(dataset),
            "medusa:clinicalUseAuthorized": False,
        },
    )
    _attach_model_run_to_prov(builder, db, run, platform_agent, dataset_iri=ds_iri)

    inputs = db.scalars(select(ModelRunInput).where(ModelRunInput.run_id == run.run_id)).all()
    outputs = db.scalars(select(ModelRunOutput).where(ModelRunOutput.run_id == run.run_id)).all()
    for m_id in {row.measurement_id for row in (*inputs, *outputs)}:
        m = db.get(Measurement, m_id)
        if m is not None:
            _attach_measurement_to_prov(builder, db, m, dataset, ds_iri)

    events = db.scalars(
        select(ModelRunEvent).where(ModelRunEvent.run_id == run.run_id).order_by(ModelRunEvent.created_at)
    ).all()
    jsonld = builder.to_jsonld()
    turtle = builder.to_turtle()
    return {
        "run_id": run.run_id,
        "dataset_id": run.dataset_id,
        "model_version_id": run.model_version_id,
        "prov_vocabulary": PROV_NS,
        "prov_digest": sha256_text(canonical_json(jsonld)),
        "summary": {
            **builder.counts(),
            "input_count": len(inputs),
            "output_count": len(outputs),
            "event_count": len(events),
        },
        "jsonld": jsonld,
        "turtle": turtle,
        "clinical_use_authorized": False,
    }


def build_transcriptomics_prov_graph(db: Session, analysis_id: str) -> dict[str, Any]:
    """Build deterministic W3C PROV-O graph for a TranscriptomicsAnalysis and its audits."""
    analysis = db.get(TranscriptomicsAnalysis, analysis_id)
    if analysis is None:
        raise HTTPException(404, "Transcriptomics analysis not found")
    dataset = db.get(Dataset, analysis.dataset_id)
    if dataset is None:
        raise HTTPException(404, "Dataset for transcriptomics analysis not found")

    builder = ProvGraphBuilder()
    platform_agent = _add_platform_agent(builder)
    ds_iri = _iri("dataset", dataset.dataset_id)
    builder.add_entity(
        ds_iri,
        **{
            "dcterms:identifier": dataset.dataset_id,
            "schema:name": dataset.name,
            "medusa:accessCondition": _dataset_access_condition(dataset),
            "medusa:clinicalUseAuthorized": False,
        },
    )
    tx_iri = _attach_transcriptomics_to_prov(builder, db, analysis, platform_agent)

    links = db.scalars(
        select(TranscriptomicsAnalysisLink).where(TranscriptomicsAnalysisLink.analysis_id == analysis.analysis_id)
    ).all()
    for link in links:
        target = link.model_version_id or link.claim_id or link.variable_code or link.link_id
        target_iri = _iri("platform-link", target)
        builder.add_entity(
            target_iri,
            **{
                "dcterms:identifier": target,
                "medusa:linkKind": link.link_kind,
                "medusa:relation": link.relation,
            },
        )
        builder.link(tx_iri, "prov:wasDerivedFrom", target_iri)

    jsonld = builder.to_jsonld()
    turtle = builder.to_turtle()
    return {
        "analysis_id": analysis.analysis_id,
        "dataset_id": analysis.dataset_id,
        "prov_vocabulary": PROV_NS,
        "prov_digest": sha256_text(canonical_json(jsonld)),
        "summary": {**builder.counts(), "link_count": len(links)},
        "jsonld": jsonld,
        "turtle": turtle,
        "clinical_use_authorized": False,
    }


def build_multiomics_prov_graph(db: Session, analysis_id: str) -> dict[str, Any]:
    """Build deterministic W3C PROV-O graph for a MultiOmicsAnalysis and its platform links."""
    analysis = db.get(MultiOmicsAnalysis, analysis_id)
    if analysis is None:
        raise HTTPException(404, "Multi-omics analysis not found")
    dataset = db.get(Dataset, analysis.dataset_id)
    if dataset is None:
        raise HTTPException(404, "Dataset for multi-omics analysis not found")

    builder = ProvGraphBuilder()
    platform_agent = _add_platform_agent(builder)
    ds_iri = _iri("dataset", dataset.dataset_id)
    builder.add_entity(
        ds_iri,
        **{
            "dcterms:identifier": dataset.dataset_id,
            "schema:name": dataset.name,
            "medusa:accessCondition": _dataset_access_condition(dataset),
            "medusa:clinicalUseAuthorized": False,
        },
    )
    mo_iri = _attach_multiomics_to_prov(builder, analysis, platform_agent, dataset=dataset)

    links = db.scalars(
        select(MultiOmicsAnalysisLink)
        .where(MultiOmicsAnalysisLink.analysis_id == analysis.analysis_id)
        .order_by(MultiOmicsAnalysisLink.link_id)
    ).all()
    for link in links:
        target = link.model_version_id or link.claim_id or link.variable_code or link.link_id
        target_iri = _iri("platform-link", target)
        builder.add_entity(
            target_iri,
            **{
                "dcterms:identifier": target,
                "medusa:linkKind": link.link_kind,
                "medusa:relation": link.relation,
            },
        )
        builder.link(mo_iri, "prov:wasDerivedFrom", target_iri)

    jsonld = builder.to_jsonld()
    turtle = builder.to_turtle()
    return {
        "analysis_id": analysis.analysis_id,
        "dataset_id": analysis.dataset_id,
        "modality": analysis.modality,
        "prov_vocabulary": PROV_NS,
        "prov_digest": sha256_text(canonical_json(jsonld)),
        "summary": {**builder.counts(), "link_count": len(links)},
        "jsonld": jsonld,
        "turtle": turtle,
        "clinical_use_authorized": False,
    }


def build_mechanistic_run_prov_graph(db: Session, run_id: str) -> dict[str, Any]:
    """Build deterministic W3C PROV-O graph for an Etapa 8 MechanisticRunRecord."""
    run = db.get(MechanisticRunRecord, run_id)
    if run is None:
        raise HTTPException(404, "Mechanistic run not found")
    model = db.get(MechanisticModelRecord, run.model_id)
    if model is None:
        raise HTTPException(404, "Mechanistic model not found")
    dataset = db.get(Dataset, run.dataset_id)
    if dataset is None:
        raise HTTPException(404, "Dataset for mechanistic run not found")

    builder = ProvGraphBuilder()
    platform_agent = _add_platform_agent(builder)
    ds_iri = _iri("dataset", dataset.dataset_id)
    builder.add_entity(
        ds_iri,
        **{
            "dcterms:identifier": dataset.dataset_id,
            "schema:name": dataset.name,
            "medusa:accessCondition": _dataset_access_condition(dataset),
            "medusa:clinicalUseAuthorized": False,
        },
    )

    model_iri = _iri("mechanistic-model", model.model_id)
    builder.add_entity(
        model_iri,
        **{
            "dcterms:identifier": model.model_id,
            "schema:name": model.name,
            "schema:version": model.version,
            "medusa:definitionDigest": model.definition_digest,
            "medusa:engineVersion": model.engine_version,
            "medusa:linkedMechanisms": ",".join(model.linked_mechanism_codes or []),
            "medusa:clinicalUseAuthorized": False,
        },
    )

    actor_iri = _iri("actor", run.requested_by)
    builder.add_agent(actor_iri, agent_subtype="prov:Person", **{"dcterms:identifier": run.requested_by})

    act_iri = _iri("mechanistic-run", run.run_id)
    builder.add_activity(
        act_iri,
        **{
            "dcterms:identifier": run.run_id,
            "medusa:inputDigest": run.input_digest,
            "medusa:resultDigest": run.result_digest,
            "prov:startedAtTime": _iso(run.created_at),
            "medusa:clinicalUseAuthorized": False,
        },
    )
    builder.link(act_iri, "prov:used", ds_iri)
    builder.link(act_iri, "prov:used", model_iri)
    builder.link(act_iri, "prov:wasAssociatedWith", actor_iri)
    builder.link(act_iri, "prov:wasAssociatedWith", platform_agent)

    out_iri = _iri("mechanistic-output", run.run_id)
    builder.add_entity(
        out_iri,
        **{
            "dcterms:identifier": run.run_id,
            "medusa:epistemologicalStatus": "simulated",
            "medusa:resultDigest": run.result_digest,
            "medusa:calibrationGateStatus": "blocked",
            "medusa:clinicalUseAuthorized": False,
        },
    )
    builder.link(out_iri, "prov:wasGeneratedBy", act_iri)
    builder.link(out_iri, "prov:wasDerivedFrom", model_iri)

    jsonld = builder.to_jsonld()
    turtle = builder.to_turtle()
    return {
        "run_id": run.run_id,
        "model_id": model.model_id,
        "dataset_id": dataset.dataset_id,
        "prov_vocabulary": PROV_NS,
        "prov_digest": sha256_text(canonical_json(jsonld)),
        "summary": builder.counts(),
        "jsonld": jsonld,
        "turtle": turtle,
        "clinical_use_authorized": False,
    }


def build_cellular_run_prov_graph(db: Session, run_id: str) -> dict[str, Any]:
    """Build deterministic W3C PROV-O graph for an Etapa 9 four-layer cellular module run."""
    from medusa.cellular.modules import MODULE_BY_CODE

    row = db.get(BiologicalModuleRun, run_id)
    if row is None or row.module_code not in MODULE_BY_CODE:
        raise HTTPException(404, "Cellular module run not found")

    builder = ProvGraphBuilder()
    platform_agent = _add_platform_agent(builder)
    actor_iri = _iri("actor", row.created_by)
    builder.add_agent(actor_iri, agent_subtype="prov:Person", **{"dcterms:identifier": row.created_by})

    model_version_id = str(row.provenance_json.get("model_version_id") or row.module_code)
    model_agent = _iri("model-version", model_version_id)
    builder.add_agent(
        model_agent,
        agent_subtype="prov:SoftwareAgent",
        **{
            "dcterms:identifier": model_version_id,
            "medusa:moduleCode": row.module_code,
            "schema:version": row.module_version,
            "medusa:codeDigest": row.provenance_json.get("model_code_digest"),
            "medusa:clinicalUseAuthorized": False,
        },
    )

    act_iri = _iri("cellular-run", row.run_id)
    builder.add_activity(
        act_iri,
        **{
            "dcterms:identifier": row.run_id,
            "medusa:moduleCode": row.module_code,
            "medusa:dataScope": row.data_scope,
            "medusa:layer3ReviewStatus": row.provenance_json.get("layer_3_review_status"),
            "medusa:calibrationGateStatus": "blocked",
            "prov:startedAtTime": _iso(row.created_at),
            "medusa:clinicalUseAuthorized": False,
        },
    )
    builder.link(act_iri, "prov:wasAssociatedWith", platform_agent)
    builder.link(act_iri, "prov:wasAssociatedWith", actor_iri)
    builder.link(act_iri, "prov:wasAssociatedWith", model_agent)

    dataset_id = row.provenance_json.get("dataset_id")
    if dataset_id:
        ds = db.get(Dataset, dataset_id)
        ds_iri = _iri("dataset", str(dataset_id))
        builder.add_entity(
            ds_iri,
            **{
                "dcterms:identifier": str(dataset_id),
                "schema:name": ds.name if ds else str(dataset_id),
                "medusa:accessCondition": _dataset_access_condition(ds) if ds else "synthetic_research_only",
                "medusa:clinicalUseAuthorized": False,
            },
        )
        builder.link(act_iri, "prov:used", ds_iri)

    out_iri = _iri("cellular-output", row.run_id)
    builder.add_entity(
        out_iri,
        **{
            "dcterms:identifier": row.run_id,
            "medusa:runDigest": row.run_digest,
            "medusa:epistemologicalStatus": "simulated",
            "medusa:layerCount": 4,
            "medusa:calibrationGateStatus": "blocked",
            "medusa:clinicalUseAuthorized": False,
        },
    )
    builder.link(out_iri, "prov:wasGeneratedBy", act_iri)

    links = db.scalars(
        select(BiologicalRunLink)
        .where(BiologicalRunLink.run_id == row.run_id)
        .order_by(BiologicalRunLink.link_id)
    ).all()
    for link in links:
        target = link.model_version_id or link.variable_code or link.measurement_id or link.claim_id or link.link_id
        target_iri = _iri("cellular-link", target)
        builder.add_entity(
            target_iri,
            **{
                "dcterms:identifier": target,
                "medusa:linkKind": link.link_kind,
                "medusa:relation": link.relation,
            },
        )
        builder.link(out_iri, "prov:wasDerivedFrom", target_iri)

    jsonld = builder.to_jsonld()
    turtle = builder.to_turtle()
    return {
        "run_id": row.run_id,
        "module_code": row.module_code,
        "prov_vocabulary": PROV_NS,
        "prov_digest": sha256_text(canonical_json(jsonld)),
        "summary": {**builder.counts(), "link_count": len(links)},
        "jsonld": jsonld,
        "turtle": turtle,
        "clinical_use_authorized": False,
    }


def _read_json_if_exists(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _available_gse_modes(workdir: Path, requested_mode: str = "all") -> list[str]:
    candidates = ("historical-strict", "modern-reanalysis")
    if requested_mode != "all":
        return [requested_mode] if (workdir / "analysis" / requested_mode).is_dir() else []
    return [mode for mode in candidates if (workdir / "analysis" / mode).is_dir()]


def build_gse134986_prov_graph(workdir: Path, *, mode: str = "all") -> dict[str, Any]:
    """Build deterministic W3C PROV-O provenance graph for the local GSE134986 workspace."""
    workdir = workdir.resolve()
    dossier_path = workdir / "reports" / "research_dossier.json"
    if not dossier_path.is_file():
        raise HTTPException(404, f"GSE134986 research_dossier.json not found under {workdir}")

    dossier = json.loads(dossier_path.read_text(encoding="utf-8"))
    builder = ProvGraphBuilder()
    platform_agent = _add_platform_agent(builder)

    study_iri = _iri("study", "GSE134986")
    builder.add_entity(
        study_iri,
        **{
            "dcterms:identifier": "GSE134986",
            "schema:name": "Guo et al. Nature 2020 Mitochondrial Stress ISR RNA-seq (HEK293T)",
            "medusa:bioproject": dossier.get("bioproject", "PRJNA557038"),
            "medusa:sraStudy": dossier.get("sra_study", "SRP216602"),
            "medusa:epistemologicalStatus": "observed",
            "medusa:accessCondition": "public_authorized",
            "medusa:clinicalUseAuthorized": False,
        },
    )

    quant_manifest = _read_json_if_exists(workdir / "quant" / "salmon" / "quant_manifest.json")
    salmon_agent_iri = _iri("software", "salmon-quant")
    builder.add_agent(
        salmon_agent_iri,
        agent_subtype="prov:SoftwareAgent",
        **{
            "schema:name": "Salmon",
            "schema:softwareVersion": quant_manifest.get("version") if quant_manifest else "0.14.1",
            "medusa:noLengthCorrection": bool(quant_manifest.get("option_noLengthCorrection")) if quant_manifest else True,
        },
    )
    quant_act_iri = _iri("gse-activity", "GSE134986/salmon-quant")
    builder.add_activity(
        quant_act_iri,
        **{
            "schema:name": "Salmon transcript-level quantification across 28 HEK293T GSM samples",
            "medusa:sampleCount": len(quant_manifest.get("samples", [])) if quant_manifest else 0,
        },
    )
    builder.link(quant_act_iri, "prov:used", study_iri)
    builder.link(quant_act_iri, "prov:wasAssociatedWith", salmon_agent_iri)

    quant_entity_iri = _iri("gse-artifact", "GSE134986/quant/salmon/quant_manifest.json")
    q_sha, q_size = file_sha256_and_size(workdir / "quant" / "salmon" / "quant_manifest.json") if (workdir / "quant" / "salmon" / "quant_manifest.json").is_file() else (None, 0)
    builder.add_entity(
        quant_entity_iri,
        **{
            "dcterms:identifier": "quant/salmon/quant_manifest.json",
            "medusa:sha256": q_sha,
            "medusa:sizeBytes": q_size,
            "medusa:epistemologicalStatus": "derived",
            "medusa:accessCondition": "open_local_artifact",
        },
    )
    builder.link(quant_entity_iri, "prov:wasGeneratedBy", quant_act_iri)
    builder.link(quant_entity_iri, "prov:wasDerivedFrom", study_iri)

    ref_manifest_path = workdir / "reference" / "ensembl_97" / "reference_manifest.json"
    if ref_manifest_path.is_file():
        r_sha, r_size = file_sha256_and_size(ref_manifest_path)
        ref_iri = _iri("gse-artifact", "GSE134986/reference/ensembl_97/reference_manifest.json")
        builder.add_entity(
            ref_iri,
            **{
                "dcterms:identifier": "reference/ensembl_97/reference_manifest.json",
                "medusa:annotationRelease": "Ensembl 97 (GRCh38)",
                "medusa:sha256": r_sha,
                "medusa:sizeBytes": r_size,
                "medusa:epistemologicalStatus": "observed",
            },
        )
        builder.link(quant_act_iri, "prov:used", ref_iri)

    active_modes = _available_gse_modes(workdir, mode)
    for mode_name in active_modes:
        mode_dir = workdir / "analysis" / mode_name
        sw_rows = []
        sw_path = mode_dir / "software_versions.csv"
        if sw_path.is_file():
            with sw_path.open("r", encoding="utf-8", newline="") as handle:
                sw_rows = list(csv.DictReader(handle))
        sw_info = sw_rows[0] if sw_rows else {}
        mode_agent_iri = _iri("software", f"r-deseq2-{mode_name}")
        builder.add_agent(
            mode_agent_iri,
            agent_subtype="prov:SoftwareAgent",
            **{
                "schema:name": f"tximport + DESeq2 ({mode_name})",
                "medusa:rVersion": sw_info.get("R"),
                "medusa:tximportVersion": sw_info.get("tximport"),
                "medusa:deseq2Version": sw_info.get("DESeq2"),
            },
        )
        de_act_iri = _iri("gse-activity", f"GSE134986/deseq2/{mode_name}")
        runner_env = _read_json_if_exists(mode_dir / "runner_environment.json") or {}
        builder.add_activity(
            de_act_iri,
            **{
                "schema:name": f"GSE134986 differential expression ({mode_name})",
                "medusa:workflowMode": mode_name,
                "medusa:commandLogSha256": runner_env.get("command_log_sha256"),
                "medusa:strictReproduction": mode_name == "historical-strict",
            },
        )
        builder.link(de_act_iri, "prov:used", quant_entity_iri)
        builder.link(de_act_iri, "prov:wasAssociatedWith", mode_agent_iri)
        builder.link(de_act_iri, "prov:wasAssociatedWith", platform_agent)

        for csv_path in sorted(mode_dir.glob("*.csv")):
            sha, size = file_sha256_and_size(csv_path)
            rel = csv_path.relative_to(workdir).as_posix()
            ent_iri = _iri("gse-artifact", f"GSE134986/{rel}")
            builder.add_entity(
                ent_iri,
                **{
                    "dcterms:identifier": rel,
                    "medusa:analysisMode": mode_name,
                    "medusa:sha256": sha,
                    "medusa:sizeBytes": size,
                    "medusa:epistemologicalStatus": "estimated",
                    "medusa:clinicalUseAuthorized": False,
                },
            )
            builder.link(ent_iri, "prov:wasGeneratedBy", de_act_iri)
            builder.link(ent_iri, "prov:wasDerivedFrom", quant_entity_iri)

    pub_dir = workdir / "published_reference"
    for supp in sorted(pub_dir.glob("1556365_SuppTable*.csv")):
        sha, size = file_sha256_and_size(supp)
        rel = supp.relative_to(workdir).as_posix()
        blocked = is_html_challenge_file(supp)
        builder.add_entity(
            _iri("gse-artifact", f"GSE134986/{rel}"),
            **{
                "dcterms:identifier": rel,
                "medusa:sha256": sha,
                "medusa:sizeBytes": size,
                "medusa:epistemologicalStatus": "observed",
                "medusa:accessCondition": "blocked_by_remote_pow_html" if blocked else "verified_published_csv",
            },
        )

    for rep in sorted((workdir / "reports").glob("*.json")):
        sha, size = file_sha256_and_size(rep)
        rel = rep.relative_to(workdir).as_posix()
        rep_iri = _iri("gse-artifact", f"GSE134986/{rel}")
        builder.add_entity(
            rep_iri,
            **{
                "dcterms:identifier": rel,
                "medusa:sha256": sha,
                "medusa:sizeBytes": size,
                "medusa:epistemologicalStatus": "estimated",
                "medusa:clinicalUseAuthorized": False,
            },
        )
        builder.link(rep_iri, "prov:wasAttributedTo", platform_agent)
        builder.link(rep_iri, "prov:wasDerivedFrom", quant_entity_iri)

    jsonld = builder.to_jsonld()
    turtle = builder.to_turtle()
    return {
        "study": dossier.get("study", "GSE134986"),
        "modes_included": active_modes,
        "prov_vocabulary": PROV_NS,
        "prov_digest": sha256_text(canonical_json(jsonld)),
        "summary": builder.counts(),
        "jsonld": jsonld,
        "turtle": turtle,
        "clinical_use_authorized": False,
    }


def guess_media_type(path: Path) -> str:
    """Return deterministic MIME type for RO-Crate file entries."""
    suffix = path.suffix.lower()
    if suffix == ".json":
        return "application/json"
    if suffix == ".jsonld":
        return "application/ld+json"
    if suffix == ".ttl":
        return "text/turtle"
    if suffix == ".csv":
        return "text/csv"
    if suffix == ".tsv":
        return "text/tab-separated-values"
    if suffix == ".gmt":
        return "text/plain"
    if suffix == ".txt":
        return "text/plain"
    if suffix == ".zip":
        return "application/zip"
    guessed, _ = mimetypes.guess_type(path.name)
    return guessed or "application/octet-stream"
