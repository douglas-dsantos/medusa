"""Marco 6 FAIR W3C PROV-O and RO-Crate 1.1 exporters for Intervention Hypotheses & Validation Layers 3-4."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from medusa.biology.persistence import get_run, verify_run
from medusa.domain.models import BiologicalRunLink, ModelVersion
from medusa.fair.prov import ProvGraphBuilder, canonical_json, sha256_text
from medusa.fair.ro_crate import (
    ALEMBIC_HEAD,
    CORE_VERSION,
    DEFAULT_LICENSE_URL,
    INTEGRATION_RELEASE,
    RO_CRATE_CONTEXT,
    RO_CRATE_PROFILE,
)
from medusa.interventions.catalog import INTERVENTION_HYPOTHESIS_MODULE_CODE
from medusa.interventions.engine import MARCO6_MODULE_CODES


def _load_marco6_run(db: Session, run_id: str):
    row = get_run(db, run_id)
    if row is None or row.module_code not in MARCO6_MODULE_CODES:
        raise HTTPException(404, "Marco 6 intervention/validation run not found")
    return row


def build_marco6_run_prov_graph(db: Session, run_id: str) -> dict[str, Any]:
    """Construct deterministic W3C PROV-O JSON-LD & Turtle for a Marco 6 run."""
    row = _load_marco6_run(db, run_id)
    result = row.result_json or {}
    links = db.scalars(
        select(BiologicalRunLink).where(BiologicalRunLink.run_id == run_id).order_by(BiologicalRunLink.link_id)
    ).all()

    is_hypothesis = row.module_code == INTERVENTION_HYPOTHESIS_MODULE_CODE
    stage = "etapa_13_intervention_hypothesis" if is_hypothesis else "etapa_14_validation_layers_3_4"
    cal_gate = (
        result.get("layers", {}).get("layer_4_governance_and_fair", {}).get("calibration_gate", {})
        if is_hypothesis
        else result.get("calibration_gate", {})
    )

    g = ProvGraphBuilder()
    sw_agent = g.add_agent(
        "urn:medusa:agent:marco6-intervention-validation-engine",
        "prov:SoftwareAgent",
        label="MEDUSA Marco 6 Intervention Safety & Validation Layers 3-4 Engine",
        version=row.module_version,
        integrationRelease=INTEGRATION_RELEASE,
    )
    actor_agent = g.add_agent(
        f"urn:medusa:actor:{row.created_by}",
        "prov:Person",
        label=row.created_by,
    )
    act_id = g.add_activity(
        f"urn:medusa:activity:marco6:{run_id}",
        label=f"Evaluate {row.module_code} ({stage})",
        endedAtTime=row.created_at.isoformat(),
        medusaStage=stage,
        medusaCalibrationGate=cal_gate.get("status", "blocked"),
    )
    run_ent = g.add_entity(
        f"urn:medusa:marco6-run:{run_id}",
        label=f"Marco 6 Run {run_id}",
        medusaModuleCode=row.module_code,
        medusaRunDigest=row.run_digest,
        medusaDigestValid=verify_run(row),
        medusaCalibrationGate=cal_gate.get("status", "blocked"),
        medusaClinicalUseAuthorized=False,
    )
    g.link(run_ent, "prov:wasGeneratedBy", act_id)
    g.link(act_id, "prov:wasAssociatedWith", sw_agent)
    g.link(act_id, "prov:wasAssociatedWith", actor_agent)

    for link in links:
        if link.link_kind == "model_component" and link.model_version_id:
            mv = db.get(ModelVersion, link.model_version_id)
            mv_ent = g.add_entity(
                f"urn:medusa:model-version:{link.model_version_id}",
                label=mv.model_name if mv else link.model_version_id,
                version=mv.version if mv else "1.0.0",
                validationStatus=mv.validation_status if mv else "experimental",
                sha256=(mv.code_digest or "") if mv else "",
            )
            g.link(act_id, "prov:used", mv_ent)
        elif link.link_kind == "evidence_context" and link.claim_id:
            c_ent = g.add_entity(
                f"urn:medusa:evidence-claim:{link.claim_id}",
                label=f"EvidenceClaim {link.claim_id}",
            )
            g.link(act_id, "prov:used", c_ent)

    if not is_hypothesis:
        linked = result.get("linked_datacore_artifacts", {})
        val_run = linked.get("validation_run")
        if val_run:
            v_ent = g.add_entity(
                f"urn:medusa:validation-run:{val_run['validation_run_id']}",
                label=f"ValidationRun {val_run['validation_run_id']}",
                runStatus=val_run.get("run_status"),
                sha256=val_run.get("report_digest", ""),
            )
            g.link(act_id, "prov:used", v_ent)
        for mo in linked.get("multiomics_analyses", []):
            m_ent = g.add_entity(
                f"urn:medusa:multiomics:{mo['analysis_id']}",
                label=f"MultiOmicsAnalysis {mo['analysis_id']} ({mo.get('modality')})",
                studyAccession=mo.get("study_accession", ""),
                analysisStatus=mo.get("analysis_status", ""),
            )
            g.link(act_id, "prov:used", m_ent)
        intv_run = linked.get("intervention_run")
        if intv_run:
            i_ent = g.add_entity(
                f"urn:medusa:marco6-run:{intv_run['run_id']}",
                label=f"Linked Hypothesis Run {intv_run['run_id']}",
            )
            g.link(act_id, "prov:used", i_ent)

    jsonld = g.to_jsonld()
    turtle = g.to_turtle()
    return {
        "run_id": run_id,
        "module_code": row.module_code,
        "stage": stage,
        "clinical_use_authorized": False,
        "counts": g.counts(),
        "prov_jsonld": jsonld,
        "prov_turtle": turtle,
        "prov_jsonld_sha256": sha256_text(canonical_json(jsonld)),
        "prov_turtle_sha256": sha256_text(turtle),
    }


def build_marco6_run_ro_crate(db: Session, run_id: str) -> dict[str, Any]:
    """Build deterministic RO-Crate 1.1 research object package for a Marco 6 run."""
    row = _load_marco6_run(db, run_id)
    prov_bundle = build_marco6_run_prov_graph(db, run_id)
    result = row.result_json or {}
    is_hypothesis = row.module_code == INTERVENTION_HYPOTHESIS_MODULE_CODE

    cal_gate = (
        result.get("layers", {}).get("layer_4_governance_and_fair", {}).get("calibration_gate", {})
        if is_hypothesis
        else result.get("calibration_gate", {})
    )
    extra_nodes: list[dict[str, Any]] = []
    if is_hypothesis:
        l3 = result.get("layers", {}).get("layer_3_safety_selectivity_and_negative_evidence", {})
        extra_nodes.append({
            "@id": "safety_matrix.json",
            "@type": "File",
            "name": "Etapa 13 Safety & Negative Evidence Assessment",
            "encodingFormat": "application/json",
            "medusaHypothesisStatus": result.get("hypothesis_status"),
            "medusaBlockerCount": len(l3.get("blockers", [])),
            "medusaNegativeEvidenceCount": l3.get("negative_and_contradictory_evidence", {}).get("total_items", 0),
        })
    else:
        extra_nodes.append({
            "@id": "promotion_gates_g0_g5.json",
            "@type": "File",
            "name": "Etapa 14 Validation Layers 3-4 & G0-G5 Adjudication",
            "encodingFormat": "application/json",
            "medusaCalibrationGateStatus": cal_gate.get("status", "blocked"),
            "medusaEvidenceStrength": result.get("evidence_strength"),
            "medusaPromotionGates": {k: v.get("status") for k, v in (result.get("promotion_gates") or {}).items()},
        })

    metadata_doc = {
        "@context": RO_CRATE_CONTEXT,
        "@graph": [
            {
                "@id": "ro-crate-metadata.json",
                "@type": "CreativeWork",
                "about": {"@id": "./"},
                "conformsTo": {"@id": RO_CRATE_PROFILE},
            },
            {
                "@id": "./",
                "@type": "Dataset",
                "name": f"MEDUSA Marco 6 Run {run_id}",
                "description": (
                    "Immutable non-clinical research intervention hypothesis / Validation Layers 3-4 package "
                    "(G0-G5 governance boundaries enforced)."
                ),
                "license": DEFAULT_LICENSE_URL,
                "version": INTEGRATION_RELEASE,
                "medusaCoreVersion": CORE_VERSION,
                "medusaAlembicHead": ALEMBIC_HEAD,
                "medusaModuleCode": row.module_code,
                "medusaRunDigest": row.run_digest,
                "medusaDigestValid": verify_run(row),
                "medusaCalibrationGate": cal_gate.get("status", "blocked"),
                "medusaClinicalUseAuthorized": False,
                "hasPart": [
                    {"@id": "run_result.json"},
                    {"@id": "prov_o.jsonld"},
                    {"@id": extra_nodes[0]["@id"]},
                ],
            },
            {
                "@id": "run_result.json",
                "@type": "File",
                "name": "Canonical Marco 6 Evaluation Result",
                "encodingFormat": "application/json",
                "sha256": row.run_digest,
            },
            {
                "@id": "prov_o.jsonld",
                "@type": "File",
                "name": "W3C PROV-O Lineage Graph",
                "encodingFormat": "application/ld+json",
                "sha256": prov_bundle["prov_jsonld_sha256"],
            },
            *extra_nodes,
        ],
    }

    return {
        "crate_id": f"RO-CRATE-MARCO6-{run_id}",
        "run_id": run_id,
        "clinical_use_authorized": False,
        "ro_crate_metadata": metadata_doc,
        "ro_crate_sha256": sha256_text(canonical_json(metadata_doc)),
    }

