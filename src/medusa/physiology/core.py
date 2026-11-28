"""Marco 5 shared 4-layer execution, DomainState projection, and Data Core bridge for physiology modules."""

from __future__ import annotations

from hashlib import sha256
import json
import math
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from medusa.biology.common import BiologicalContext, EvidenceRecord
from medusa.biology.persistence import (
    append_run,
    get_run,
    list_runs,
    run_to_dict,
    semantic_link_manifest_digest,
    verify_run,
)
from medusa.cellular.core import (
    FourLayerModuleSpec,
    compute_local_sensitivity,
    evaluate_common_evidence_checks,
    integrate_rk4,
)
from medusa.domain.catalog import DOMAIN_BY_ID
from medusa.domain.models import (
    BiologicalModuleRun,
    BiologicalRunLink,
    Dataset,
    EvidenceClaim,
    Measurement,
    ModelVersion,
    VariableDefinition,
)
from medusa.domain.services import add_audit, new_id
from medusa.physiology.atlas import DOMAIN_STATE_AXES, ORGAN_BY_MODULE
from medusa.physiology.modules import PHYSIOLOGY_SCALE_BY_CODE

PHYSIOLOGY_DIR = Path(__file__).resolve().parent
INTEGRATION_RELEASE = "4.104.0-RI15"


def spec_code_digest(spec: FourLayerModuleSpec) -> str:
    """Compute a deterministic SHA-256 digest over module source files and formal spec definition."""
    hasher = sha256()
    for rel_name in spec.source_files:
        file_path = PHYSIOLOGY_DIR / rel_name
        hasher.update(rel_name.encode("utf-8"))
        hasher.update(b"\x00")
        hasher.update(file_path.read_bytes())
        hasher.update(b"\x00")
    canonical_spec = {
        "module_code": spec.module_code,
        "module_version": spec.module_version,
        "model_version_id": spec.model_version_id,
        "compartments": spec.compartments,
        "state_names": spec.state_names,
        "default_initial": spec.default_initial,
        "default_parameters": spec.default_parameters,
        "default_inputs": spec.default_inputs,
        "mechanistic_template": spec.mechanistic_template,
    }
    hasher.update(json.dumps(canonical_spec, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    return hasher.hexdigest()


def ensure_physiology_model_version(
    db: Session,
    spec: FourLayerModuleSpec,
    *,
    dataset_id: str | None = None,
) -> tuple[str, str]:
    """Ensure the module's immutable ModelVersion row exists in Data Core."""
    digest = spec_code_digest(spec)
    row = db.get(ModelVersion, spec.model_version_id)
    if row is None:
        db.add(
            ModelVersion(
                model_version_id=spec.model_version_id,
                model_name=spec.model_name,
                version=spec.module_version,
                purpose=spec.title[:300],
                validation_status="experimental",
                code_digest=digest,
                training_dataset_id=dataset_id,
            )
        )
        db.flush()
    return spec.model_version_id, digest


def _validate_bounded_dict(
    provided: dict[str, float],
    defaults: dict[str, float],
    bounds: dict[str, tuple[float, float]],
    *,
    label: str,
) -> dict[str, float]:
    unknown = sorted(set(provided) - set(defaults))
    if unknown:
        raise HTTPException(422, f"Unknown {label} keys: {unknown}")
    merged = dict(defaults)
    for key, val in provided.items():
        num = float(val)
        if not math.isfinite(num):
            raise HTTPException(422, f"Non-finite {label} value for {key}")
        lo, hi = bounds[key]
        if num < lo or num > hi:
            raise HTTPException(422, f"{label} '{key}'={num} out of allowed bounds [{lo}, {hi}]")
        merged[key] = num
    return merged


def _validate_datacore_links(
    db: Session,
    *,
    dataset_id: str | None,
    domain_ids: list[str],
    input_measurement_ids: list[str],
    output_variable_codes: dict[str, str],
    evidence_links: list[dict[str, str]],
    valid_state_names: tuple[str, ...],
) -> None:
    bad_domains = sorted(set(domain_ids) - set(DOMAIN_BY_ID))
    if bad_domains:
        raise HTTPException(422, f"Unknown domain_ids: {bad_domains}")

    if dataset_id is not None:
        ds = db.get(Dataset, dataset_id)
        if ds is None:
            raise HTTPException(422, f"Unknown dataset_id: {dataset_id}")
        if ds.source_type != "synthetic":
            raise HTTPException(403, "Physiology research execution accepts synthetic datasets only")

    if input_measurement_ids:
        found = set(
            db.scalars(select(Measurement.measurement_id).where(Measurement.measurement_id.in_(input_measurement_ids)))
        )
        missing = sorted(set(input_measurement_ids) - found)
        if missing:
            raise HTTPException(422, f"Unknown input_measurement_ids: {missing[:10]}")

    if output_variable_codes:
        bad_states = sorted(set(output_variable_codes) - set(valid_state_names))
        if bad_states:
            raise HTTPException(422, f"Unknown output_variable_codes state keys: {bad_states}")
        var_codes = list(set(output_variable_codes.values()))
        found_vars = set(
            db.scalars(select(VariableDefinition.variable_code).where(VariableDefinition.variable_code.in_(var_codes)))
        )
        missing_vars = sorted(set(var_codes) - found_vars)
        if missing_vars:
            raise HTTPException(422, f"Unknown variable_codes: {missing_vars[:10]}")

    if evidence_links:
        claim_ids = [item["claim_id"] for item in evidence_links]
        found_claims = set(db.scalars(select(EvidenceClaim.claim_id).where(EvidenceClaim.claim_id.in_(claim_ids))))
        missing_claims = sorted(set(claim_ids) - found_claims)
        if missing_claims:
            raise HTTPException(422, f"Unknown evidence claim_ids: {missing_claims[:10]}")


def _project_simulated_domain_state(
    spec: FourLayerModuleSpec,
    scale_level: str,
    final_state: dict[str, float],
    assay_qc: dict[str, Any],
) -> dict[str, Any]:
    """Map simulated final compartment states onto DomainState(t) = {F, S, M, C, ECM, H, R, Q} safely."""
    states = spec.state_names
    longitudinal = bool(assay_qc.get("longitudinal_perturbation_present", False))

    if scale_level == "tissue":
        sim_vector = {
            "F": final_state["functional_parenchyma"],
            "S": final_state["vascular_perfusion"],
            "M": None,
            "C": round(1.0 - final_state["paracrine_sasp_burden"], 6),
            "ECM": round(0.5 * final_state["ecm_stiffness_crosslink"] + 0.5 * final_state["fibrotic_scar"], 6),
            "H": None,
            "R": "not_assessable_without_longitudinal_perturbation" if not longitudinal else "protocol_flagged_uncalibrated",
            "Q": "simulated_uncalibrated_synthetic_proxy",
        }
    elif scale_level == "organ":
        f_name, s_name, m_name, d_name, h_name = states
        sim_vector = {
            "F": final_state[f_name],
            "S": final_state[s_name],
            "M": final_state[m_name],
            "C": None,
            "ECM": final_state[d_name],
            "H": final_state[h_name],
            "R": "not_assessable_without_longitudinal_perturbation" if not longitudinal else "protocol_flagged_uncalibrated",
            "Q": "simulated_uncalibrated_synthetic_proxy",
        }
    else:
        s_a, s_b, s_med, s_fb, s_cost = states
        sim_vector = {
            "F": round(0.5 * final_state[s_a] + 0.5 * final_state[s_b], 6),
            "S": None,
            "M": final_state[s_med],
            "C": None,
            "ECM": None,
            "H": final_state[s_fb],
            "R": "not_assessable_without_longitudinal_perturbation" if not bool(assay_qc.get("perturbation_or_rescue_present", False)) else "simulated_allostatic_cost_tracked",
            "Q": f"simulated_interorgan_allostatic_cost={round(final_state[s_cost], 6)}",
        }

    return {
        "axes": list(DOMAIN_STATE_AXES),
        "epistemological_status": "simulated",
        "observed_values_mixed": False,
        "vector": sim_vector,
        "prohibited_derived_scores": {
            "organ_age_estimate": None,
            "composite_organ_health_score": None,
        },
    }


def _default_run_prefix(scale_level: str) -> str:
    return {"tissue": "TISS", "organ": "ORG", "interorgan": "AXS"}.get(scale_level, "PHYS")


def execute_physiology_module(
    db: Session,
    *,
    spec: FourLayerModuleSpec,
    payload_dict: dict[str, Any],
    context_obj: BiologicalContext,
    evidence_records: list[EvidenceRecord],
    actor_id: str,
    request_id: str | None = None,
) -> dict[str, Any]:
    """Execute any Marco 5 tissue, organ, or inter-organ 4-layer physiological module."""
    scale_level = PHYSIOLOGY_SCALE_BY_CODE[spec.module_code]
    run_id = payload_dict.get("run_id") or new_id(_default_run_prefix(scale_level))
    if db.get(BiologicalModuleRun, run_id) is not None:
        raise HTTPException(409, f"Biology module run_id already exists: {run_id}")

    domain_ids = list(payload_dict.get("domain_ids") or spec.default_domain_ids)
    input_measurement_ids = list(payload_dict.get("input_measurement_ids") or [])
    output_variable_codes = dict(payload_dict.get("output_variable_codes") or {})
    evidence_links = [dict(item) for item in (payload_dict.get("evidence_links") or [])]

    _validate_datacore_links(
        db,
        dataset_id=payload_dict.get("dataset_id"),
        domain_ids=domain_ids,
        input_measurement_ids=input_measurement_ids,
        output_variable_codes=output_variable_codes,
        evidence_links=evidence_links,
        valid_state_names=spec.state_names,
    )

    initial_state = _validate_bounded_dict(
        payload_dict.get("initial_state") or {},
        spec.default_initial,
        spec.state_bounds,
        label="initial_state",
    )
    parameters = _validate_bounded_dict(
        payload_dict.get("parameters") or {},
        spec.default_parameters,
        spec.parameter_bounds,
        label="parameters",
    )
    inputs = _validate_bounded_dict(
        payload_dict.get("inputs") or {},
        spec.default_inputs,
        spec.input_bounds,
        label="inputs",
    )

    duration = float(payload_dict.get("duration", 10.0))
    dt = float(payload_dict.get("dt", 0.02))
    max_output_points = int(payload_dict.get("max_output_points", 201))

    # Layer 2: shared RK4 ODE solver + finite-difference local sensitivity
    trajectory = integrate_rk4(
        spec,
        initial_state=initial_state,
        parameters=parameters,
        inputs=inputs,
        duration=duration,
        dt=dt,
        max_output_points=max_output_points,
    )
    final_state = {name: trajectory[-1][name] for name in spec.state_names}
    conservation = spec.conservation_fn(trajectory, parameters, inputs)
    sensitivity = compute_local_sensitivity(
        spec,
        initial_state=initial_state,
        parameters=parameters,
        inputs=inputs,
        duration=duration,
        dt=dt,
        baseline_final=final_state,
    )

    # Layer 3: shared contextual evidence rules + mechanism/scale-specific guards
    claims = list(payload_dict.get("claims") or [])
    intended_use = str(payload_dict.get("intended_use") or "research_exploration")
    assay_qc = dict(payload_dict.get("assay_qc") or {})
    common_blockers, common_warnings, ev_counts = evaluate_common_evidence_checks(
        context=context_obj,
        evidence_records=evidence_records,
        claims=claims,
        intended_use=intended_use,
    )
    specific_l3 = spec.layer3_evaluator(assay_qc, trajectory, context_obj, evidence_records, claims)
    all_blockers = list(dict.fromkeys([*common_blockers, *specific_l3.get("blockers", [])]))
    all_warnings = list(dict.fromkeys([*common_warnings, *specific_l3.get("warnings", [])]))

    # Layer 4: immutable ModelVersion registration & FAIR provenance links
    model_version_id, code_digest = ensure_physiology_model_version(
        db, spec, dataset_id=payload_dict.get("dataset_id")
    )

    organ_entry = ORGAN_BY_MODULE.get(spec.module_code)
    links: list[dict[str, Any]] = [
        {
            "link_kind": "model_component",
            "model_version_id": model_version_id,
            "relation": f"physiology_{scale_level}_model",
            "link_context_json": {
                "module_code": spec.module_code,
                "scale_level": scale_level,
                "code_digest": code_digest,
                "organ_id": organ_entry.organ_id if organ_entry else None,
            },
            "note": spec.title,
        }
    ]
    for state_name, var_code in sorted(output_variable_codes.items()):
        links.append({
            "link_kind": "output_variable",
            "variable_code": var_code,
            "relation": "simulated_state_mapping",
            "link_context_json": {"state_name": state_name, "scale_level": scale_level, "model_version_id": model_version_id},
            "note": f"Simulated state {state_name} mapped to VariableDefinition {var_code}",
        })
    for meas_id in input_measurement_ids:
        links.append({
            "link_kind": "input_measurement",
            "measurement_id": meas_id,
            "relation": "contextual_input_reference",
            "link_context_json": {"module_code": spec.module_code, "scale_level": scale_level},
            "note": "Synthetic input reference measurement (not calibrated fit).",
        })
    for ev_link in evidence_links:
        links.append({
            "link_kind": "evidence_context",
            "claim_id": ev_link["claim_id"],
            "relation": ev_link.get("relation", "mechanistic_context"),
            "link_context_json": {"module_code": spec.module_code, "scale_level": scale_level},
            "note": "Curated EvidenceClaim contextual link.",
        })

    for idx, item in enumerate(links, start=1):
        item["link_id"] = f"{run_id}-L{idx:03d}"

    link_manifest_digest = semantic_link_manifest_digest(links)

    result_payload: dict[str, Any] = {
        "module_code": spec.module_code,
        "module_version": spec.module_version,
        "scale_level": scale_level,
        "organ_id": organ_entry.organ_id if organ_entry else None,
        "epistemological_status": "simulated_uncalibrated_research_only",
        "clinical_use_authorized": False,
        "layers": {
            "layer_1_structural_context": {
                "epistemological_status": "declared_context",
                "scale_level": scale_level,
                "biological_context": payload_dict["context"],
                "domain_ids": domain_ids,
                "mechanism_codes": list(spec.mechanism_codes),
                "compartments": list(spec.compartments),
                "structural_graph": {
                    "nodes": list(spec.structural_nodes),
                    "edges": list(spec.structural_edges),
                    "topology_note": "Candidate physiological structure only; never implies causal transitivity.",
                },
                "visual_asset_reference": (
                    {
                        "organ_id": organ_entry.organ_id,
                        "repo_relative_path": organ_entry.visual_asset.repo_relative_path,
                        "expected_sha256": organ_entry.visual_asset.expected_sha256,
                        "visual_endpoint": f"/biology/organs/atlas/{organ_entry.organ_id}/visual",
                    }
                    if organ_entry
                    else None
                ),
            },
            "layer_2_mechanistic_dynamics": {
                "epistemological_status": "simulated",
                "solver": "fixed_step_rk4",
                "simulation_only": True,
                "simulated_outputs_are_not_measurements": True,
                "duration": duration,
                "dt": dt,
                "initial_state": initial_state,
                "final_state": final_state,
                "parameters_used": parameters,
                "inputs_used": inputs,
                "trajectory": trajectory,
                "conservation_and_balance": conservation,
                "local_sensitivity_screen": sensitivity,
                "domain_state_projection": _project_simulated_domain_state(spec, scale_level, final_state, assay_qc),
                "interchange_formats": {
                    "sbml_l3v2": f"/biology/physiology/modules/{spec.module_code}/sbml",
                    "cellml_2_0": f"/biology/physiology/modules/{spec.module_code}/cellml",
                },
            },
            "layer_3_evidence_and_assay_qc": {
                "epistemological_status": "derived",
                "intended_use": intended_use,
                "status": "blocked" if all_blockers else "exploratory_review_ready",
                "blockers": all_blockers,
                "warnings": all_warnings,
                "evidence_summary": ev_counts,
                "assay_qc": assay_qc,
                "mechanism_specific_assessment": specific_l3.get("mechanism_specific_assessment", {}),
            },
            "layer_4_governance_and_fair": {
                "epistemological_status": "governance",
                "model_version_id": model_version_id,
                "code_digest": code_digest,
                "dataset_id": payload_dict.get("dataset_id"),
                "calibration_gate": {
                    "status": "blocked",
                    "model_calibration_authorized": False,
                    "reason": spec.calibration_block_reason,
                    "required_calibration_data": list(spec.required_calibration_data),
                },
                "datacore_linkage": {
                    "link_count": len(links),
                    "link_manifest_digest": link_manifest_digest,
                },
                "fair_exports": {
                    "prov_jsonld": f"/fair/physiology/runs/{run_id}/prov?format=jsonld",
                    "prov_turtle": f"/fair/physiology/runs/{run_id}/prov?format=turtle",
                    "ro_crate": f"/fair/physiology/runs/{run_id}/ro-crate",
                    "atlas_ro_crate": "/fair/organs/atlas/ro-crate",
                },
            },
        },
    }

    row = append_run(
        db,
        module_code=spec.module_code,
        module_version=spec.module_version,
        input_payload=payload_dict,
        result_payload=result_payload,
        actor_id=actor_id,
        request_id=request_id,
        run_id=run_id,
        integration_release=INTEGRATION_RELEASE,
        extra_provenance={
            "milestone": "Marco 5",
            "scale_level": scale_level,
            "model_version_id": model_version_id,
            "code_digest": code_digest,
            "link_manifest_digest": link_manifest_digest,
            "clinical_use_authorized": False,
        },
        links=links,
    )
    add_audit(
        db,
        action="physiology.module.executed",
        resource_type="biological_module_run",
        resource_id=row.run_id,
        reason=f"Marco 5 {scale_level} module {spec.module_code} executed in synthetic research mode",
        request_id=request_id,
        actor_id=actor_id,
        details={
            "module_code": spec.module_code,
            "scale_level": scale_level,
            "layer3_status": result_payload["layers"]["layer_3_evidence_and_assay_qc"]["status"],
            "calibration_gate_status": "blocked",
        },
    )
    db.commit()
    db.refresh(row)

    response = run_to_dict(row)
    response["digest_valid"] = verify_run(row)
    response["clinical_use_authorized"] = False
    return response


def list_physiology_runs(
    db: Session,
    *,
    allowed_module_codes: set[str],
    module_code: str | None = None,
    scale_level: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    """List Marco 5 persisted physiology runs filtered by allowed module_code or scale_level."""
    if module_code and module_code not in allowed_module_codes:
        raise HTTPException(404, f"Unknown physiology module_code: {module_code}")
    rows = list_runs(db, module_code=module_code, limit=200)
    filtered = [r for r in rows if r.module_code in allowed_module_codes]
    if scale_level is not None:
        if scale_level not in {"tissue", "organ", "interorgan"}:
            raise HTTPException(422, f"Invalid scale_level: {scale_level}")
        filtered = [r for r in filtered if PHYSIOLOGY_SCALE_BY_CODE.get(r.module_code) == scale_level]
    sliced = filtered[:limit]
    return {
        "total_returned": len(sliced),
        "limit": limit,
        "module_code": module_code,
        "scale_level": scale_level,
        "data_scope": "synthetic_only",
        "clinical_use_authorized": False,
        "items": [run_to_dict(row) for row in sliced],
    }


def get_physiology_run_detail(db: Session, *, run_id: str, allowed_module_codes: set[str]) -> dict[str, Any]:
    """Fetch one persisted Marco 5 physiology run and verify its SHA-256 digest."""
    row = get_run(db, run_id)
    if row is None or row.module_code not in allowed_module_codes:
        raise HTTPException(404, "Physiology module run not found")
    data = run_to_dict(row)
    data["digest_valid"] = verify_run(row)
    data["clinical_use_authorized"] = False
    return data


def get_physiology_run_lineage(db: Session, *, run_id: str, allowed_module_codes: set[str]) -> dict[str, Any]:
    """Inspect Data Core semantic links and manifest digest for a Marco 5 physiology run."""
    row = get_run(db, run_id)
    if row is None or row.module_code not in allowed_module_codes:
        raise HTTPException(404, "Physiology module run not found")
    link_rows = db.scalars(
        select(BiologicalRunLink).where(BiologicalRunLink.run_id == run_id).order_by(BiologicalRunLink.link_id)
    ).all()
    serialized = [
        {
            "link_id": lr.link_id,
            "link_kind": lr.link_kind,
            "model_version_id": lr.model_version_id,
            "variable_code": lr.variable_code,
            "measurement_id": lr.measurement_id,
            "claim_id": lr.claim_id,
            "relation": lr.relation,
            "link_context_json": lr.link_context_json,
            "note": lr.note,
            "created_at": lr.created_at.isoformat(),
        }
        for lr in link_rows
    ]
    recomputed = semantic_link_manifest_digest([
        {
            "link_id": lr.link_id,
            "link_kind": lr.link_kind,
            "model_version_id": lr.model_version_id,
            "variable_code": lr.variable_code,
            "measurement_id": lr.measurement_id,
            "claim_id": lr.claim_id,
            "relation": lr.relation,
            "link_context_json": lr.link_context_json,
            "note": lr.note,
        }
        for lr in link_rows
    ])
    expected_digest = (row.provenance_json or {}).get("link_manifest_digest")
    return {
        "run_id": row.run_id,
        "module_code": row.module_code,
        "scale_level": PHYSIOLOGY_SCALE_BY_CODE[row.module_code],
        "link_count": len(serialized),
        "link_manifest_digest": recomputed,
        "linkage_manifest_valid": bool(expected_digest and recomputed == expected_digest),
        "links": serialized,
        "clinical_use_authorized": False,
    }
