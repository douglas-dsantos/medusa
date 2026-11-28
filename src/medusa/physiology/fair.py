"""Marco 5 FAIR W3C PROV-O and RO-Crate 1.1 exporters for the 8-Organ Atlas and physiology runs."""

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
from medusa.physiology.atlas import ORGAN_ATLAS, ORGAN_BY_MODULE, verify_organ_visual_integrity
from medusa.physiology.modules import PHYSIOLOGY_MODULE_BY_CODE, PHYSIOLOGY_SCALE_BY_CODE


def build_organ_atlas_ro_crate() -> dict[str, Any]:
    """Build a deterministic RO-Crate 1.1 package describing the 8-Organ Atlas and verified visuals."""
    integrity = verify_organ_visual_integrity()
    parts: list[dict[str, str]] = [
        {"@id": "atlas/domains_and_8_organs.json"},
        {"@id": "atlas/domain_state_contract.json"},
    ]
    organ_nodes: list[dict[str, Any]] = []
    visual_nodes: list[dict[str, Any]] = []

    for entry in ORGAN_ATLAS:
        asset = entry.visual_asset
        visual_id = asset.repo_relative_path
        organ_entity_id = f"#organ:{entry.organ_id}"
        parts.append({"@id": visual_id})
        parts.append({"@id": organ_entity_id})

        visual_nodes.append({
            "@id": visual_id,
            "@type": "File",
            "name": f"{entry.name} Anatomical Visual",
            "encodingFormat": asset.media_type,
            "contentSize": asset.byte_size,
            "sha256": asset.expected_sha256,
            "medusaDesktopSourceFilename": asset.desktop_source_filename,
            "medusaDimensionsPx": f"{asset.width_px}x{asset.height_px}",
        })
        organ_nodes.append({
            "@id": organ_entity_id,
            "@type": "DefinedTerm",
            "identifier": entry.organ_id,
            "name": entry.name,
            "medusaOrganCode": entry.organ_code,
            "medusaModuleCode": entry.module_code,
            "medusaPrimaryDomainIds": list(entry.primary_domain_ids),
            "medusaCompanionDomainIds": list(entry.companion_domain_ids),
            "medusaHallmarkCodes": list(entry.hallmark_codes),
            "medusaAnnotatedStructuresCount": len(entry.annotated_structures),
            "image": {"@id": visual_id},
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
                "name": "MEDUSA 8-Organ Anatomical & Physiological Atlas (Marco 5)",
                "description": (
                    "Canonical 8-Organ Atlas mapping DOM-001..DOM-016, DomainState(t)={F,S,M,C,ECM,H,R,Q}, "
                    "and SHA-256 verified anatomical visual references for non-clinical research."
                ),
                "license": DEFAULT_LICENSE_URL,
                "version": INTEGRATION_RELEASE,
                "medusaCoreVersion": CORE_VERSION,
                "medusaAlembicHead": ALEMBIC_HEAD,
                "medusaClinicalUseAuthorized": False,
                "medusaProhibitsOrganAgeScore": True,
                "medusaVisualIntegrityVerified": integrity["all_verified"],
                "hasPart": parts,
            },
            {
                "@id": "atlas/domains_and_8_organs.json",
                "@type": "File",
                "name": "8-Organ to 16-Domain Mapping",
                "encodingFormat": "application/json",
            },
            {
                "@id": "atlas/domain_state_contract.json",
                "@type": "File",
                "name": "DomainState(t) Epistemic Contract",
                "encodingFormat": "application/json",
            },
            *visual_nodes,
            *organ_nodes,
        ],
    }
    return {
        "crate_id": "MEDUSA-ATLAS-8-ORGANS-M5",
        "ro_crate_profile": RO_CRATE_PROFILE,
        "visual_integrity": integrity,
        "clinical_use_authorized": False,
        "crate_digest": sha256_text(canonical_json(metadata_doc)),
        "ro_crate_metadata": metadata_doc,
    }


def _load_verified_physiology_run(db: Session, run_id: str):
    row = get_run(db, run_id)
    if row is None or row.module_code not in PHYSIOLOGY_MODULE_BY_CODE:
        raise HTTPException(404, "Physiology module run not found")
    return row


def build_physiology_run_prov_graph(db: Session, run_id: str) -> dict[str, Any]:
    """Construct a deterministic W3C PROV-O graph for a Marco 5 tissue, organ, or inter-organ run."""
    row = _load_verified_physiology_run(db, run_id)
    spec = PHYSIOLOGY_MODULE_BY_CODE[row.module_code]
    scale_level = PHYSIOLOGY_SCALE_BY_CODE[row.module_code]
    result = row.result_json or {}
    layers = result.get("layers", {})
    l4 = layers.get("layer_4_governance_and_fair", {})
    l3 = layers.get("layer_3_evidence_and_assay_qc", {})

    links = db.scalars(
        select(BiologicalRunLink).where(BiologicalRunLink.run_id == run_id).order_by(BiologicalRunLink.link_id)
    ).all()

    g = ProvGraphBuilder()
    sw_agent = g.add_agent(
        "urn:medusa:agent:physiology-engine",
        "prov:SoftwareAgent",
        label="MEDUSA Marco 5 Physiology 4-Layer Engine",
        version=row.module_version,
        integrationRelease=INTEGRATION_RELEASE,
    )
    actor_agent = g.add_agent(
        f"urn:medusa:actor:{row.created_by}",
        "prov:Person",
        label=row.created_by,
    )
    act_id = g.add_activity(
        f"urn:medusa:activity:physiology:{run_id}",
        label=f"Execute {row.module_code} ({scale_level}) simulation and assay QC",
        endedAtTime=row.created_at.isoformat(),
        medusaScaleLevel=scale_level,
        medusaCalibrationGate="blocked",
    )
    run_ent = g.add_entity(
        f"urn:medusa:physiology-run:{run_id}",
        label=f"Physiology Run {run_id}",
        medusaModuleCode=row.module_code,
        medusaScaleLevel=scale_level,
        medusaRunDigest=row.run_digest,
        medusaDigestValid=verify_run(row),
        medusaLayer3Status=l3.get("status"),
        medusaCalibrationGate="blocked",
        medusaClinicalUseAuthorized=False,
    )
    g.link(run_ent, "prov:wasGeneratedBy", act_id)
    g.link(act_id, "prov:wasAssociatedWith", sw_agent)
    g.link(act_id, "prov:wasAssociatedWith", actor_agent)

    mv_id = l4.get("model_version_id") or spec.model_version_id
    mv_row = db.get(ModelVersion, mv_id)
    mv_ent = g.add_entity(
        f"urn:medusa:model-version:{mv_id}",
        label=mv_row.model_name if mv_row else spec.model_name,
        version=mv_row.version if mv_row else spec.module_version,
        validationStatus=mv_row.validation_status if mv_row else "experimental",
        sha256=(mv_row.code_digest if mv_row else l4.get("code_digest", "")),
    )
    g.link(act_id, "prov:used", mv_ent)

    dataset_id = l4.get("dataset_id")
    if dataset_id:
        ds_ent = g.add_entity(
            f"urn:medusa:dataset:{dataset_id}",
            label=f"Synthetic Dataset {dataset_id}",
            dataScope="synthetic_only",
        )
        g.link(act_id, "prov:used", ds_ent)

    organ_entry = ORGAN_BY_MODULE.get(row.module_code)
    if organ_entry is not None:
        vis_ent = g.add_entity(
            f"urn:medusa:organ-visual:{organ_entry.organ_id}",
            label=organ_entry.name,
            filePath=organ_entry.visual_asset.repo_relative_path,
            sha256=organ_entry.visual_asset.expected_sha256,
        )
        g.link(act_id, "prov:used", vis_ent)

    for link in links:
        if link.link_kind == "input_measurement" and link.measurement_id:
            m_ent = g.add_entity(
                f"urn:medusa:measurement:{link.measurement_id}",
                label=f"Measurement {link.measurement_id}",
            )
            g.link(act_id, "prov:used", m_ent)
        elif link.link_kind == "evidence_context" and link.claim_id:
            c_ent = g.add_entity(
                f"urn:medusa:evidence-claim:{link.claim_id}",
                label=f"EvidenceClaim {link.claim_id}",
            )
            g.link(act_id, "prov:used", c_ent)

    jsonld = g.to_jsonld()
    turtle = g.to_turtle()
    return {
        "run_id": run_id,
        "module_code": row.module_code,
        "scale_level": scale_level,
        "prov_digest": sha256_text(canonical_json(jsonld)),
        "counts": g.counts(),
        "clinical_use_authorized": False,
        "jsonld": jsonld,
        "turtle": turtle,
    }


def build_physiology_run_ro_crate(db: Session, run_id: str) -> dict[str, Any]:
    """Build a deterministic RO-Crate 1.1 package for a Marco 5 persisted physiology run."""
    row = _load_verified_physiology_run(db, run_id)
    spec = PHYSIOLOGY_MODULE_BY_CODE[row.module_code]
    scale_level = PHYSIOLOGY_SCALE_BY_CODE[row.module_code]
    result = row.result_json or {}
    layers = result.get("layers", {})
    l4 = layers.get("layer_4_governance_and_fair", {})
    l3 = layers.get("layer_3_evidence_and_assay_qc", {})

    layer_files = [
        ("layers/layer_1_structural_context.json", "Layer 1 Structural & Context"),
        ("layers/layer_2_mechanistic_dynamics.json", "Layer 2 RK4 Dynamics & DomainState(t)"),
        ("layers/layer_3_evidence_and_assay_qc.json", "Layer 3 Assay QC & Epistemic Gates"),
        ("layers/layer_4_governance_and_fair.json", "Layer 4 Governance, Digest & FAIR"),
        ("interchange/model.sbml", "SBML Level 3 Version 2 Backbone"),
        ("interchange/model.cellml", "CellML 2.0 Backbone"),
    ]
    parts: list[dict[str, str]] = [{"@id": fid} for fid, _ in layer_files]
    extra_entities: list[dict[str, Any]] = []

    organ_entry = ORGAN_BY_MODULE.get(row.module_code)
    if organ_entry is not None:
        vis_id = organ_entry.visual_asset.repo_relative_path
        parts.append({"@id": vis_id})
        extra_entities.append({
            "@id": vis_id,
            "@type": "File",
            "name": f"{organ_entry.name} Reference Illustration",
            "encodingFormat": organ_entry.visual_asset.media_type,
            "contentSize": organ_entry.visual_asset.byte_size,
            "sha256": organ_entry.visual_asset.expected_sha256,
        })

    if l4.get("dataset_id"):
        ds_id = f"#dataset:{l4['dataset_id']}"
        parts.append({"@id": ds_id})
        extra_entities.append({"@id": ds_id, "@type": "Dataset", "identifier": l4["dataset_id"]})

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
                "name": f"MEDUSA Marco 5 Physiology Run {run_id}",
                "description": spec.title,
                "license": DEFAULT_LICENSE_URL,
                "version": row.module_version,
                "datePublished": row.created_at.isoformat(),
                "medusaCoreVersion": CORE_VERSION,
                "medusaIntegrationRelease": INTEGRATION_RELEASE,
                "medusaAlembicHead": ALEMBIC_HEAD,
                "medusaModuleCode": row.module_code,
                "medusaScaleLevel": scale_level,
                "medusaLayerCount": len(layers),
                "medusaLayer3Status": l3.get("status"),
                "medusaCalibrationGateStatus": "blocked",
                "medusaClinicalUseAuthorized": False,
                "medusaRunDigest": row.run_digest,
                "hasPart": parts,
            },
            *[
                {
                    "@id": fid,
                    "@type": "File",
                    "name": label,
                    "encodingFormat": (
                        "application/sbml+xml"
                        if fid.endswith(".sbml")
                        else "application/cellml+xml"
                        if fid.endswith(".cellml")
                        else "application/json"
                    ),
                }
                for fid, label in layer_files
            ],
            *extra_entities,
        ],
    }
    return {
        "run_id": run_id,
        "module_code": row.module_code,
        "scale_level": scale_level,
        "ro_crate_profile": RO_CRATE_PROFILE,
        "clinical_use_authorized": False,
        "crate_digest": sha256_text(canonical_json(metadata_doc)),
        "ro_crate_metadata": metadata_doc,
    }

