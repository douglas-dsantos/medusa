"""Shared four-layer execution engine, fixed-step RK4 integrator, and Data Core persistence for Marco 4."""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from uuid import uuid4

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
)
from medusa.domain.catalog import DOMAINS
from medusa.domain.models import (
    BiologicalModuleRun,
    BiologicalRunLink,
    Dataset,
    EvidenceClaim,
    Measurement,
    ModelVersion,
    VariableDefinition,
)
from medusa.domain.services import add_audit
from medusa.mechanistic.units import validate_model_units

CELLULAR_INTEGRATION_RELEASE = "4.104.0-RI15-M4"
DOMAIN_IDS: frozenset[str] = frozenset(d.id for d in DOMAINS)


@dataclass(frozen=True)
class FourLayerModuleSpec:
    """Declarative specification for a complete four-layer MEDUSA cellular module."""

    module_code: str
    endpoint: str
    module_version: str
    model_version_id: str
    model_name: str
    mechanism_codes: tuple[str, ...]
    default_domain_ids: tuple[str, ...]
    title: str
    description: str
    literature_basis: str
    compartments: tuple[str, ...]
    structural_nodes: tuple[dict[str, str], ...]
    structural_edges: tuple[dict[str, str], ...]
    state_names: tuple[str, ...]
    state_units: dict[str, str]
    state_bounds: dict[str, tuple[float, float]]
    default_initial: dict[str, float]
    default_parameters: dict[str, float]
    parameter_bounds: dict[str, tuple[float, float]]
    default_inputs: dict[str, float]
    input_bounds: dict[str, tuple[float, float]]
    rhs_fn: Callable[[dict[str, float], dict[str, float], dict[str, float]], dict[str, float]]
    conservation_fn: Callable[[list[dict[str, float]], dict[str, float], dict[str, float]], dict[str, Any]]
    mechanistic_template: dict[str, Any]
    layer3_evaluator: Callable[[dict[str, Any], list[dict[str, float]], BiologicalContext, list[EvidenceRecord], list[str]], dict[str, Any]]
    required_calibration_data: tuple[str, ...]
    calibration_block_reason: str
    source_files: tuple[str, ...] = ("core.py", "modules.py")

    def code_digest(self) -> str:
        root = Path(__file__).resolve().parent
        h = hashlib.sha256()
        h.update(f"{self.module_code}:{self.module_version}\0".encode("utf-8"))
        for filename in sorted(self.source_files):
            h.update(filename.encode("utf-8"))
            h.update(b"\0")
            h.update((root / filename).read_bytes())
            h.update(b"\0")
        return h.hexdigest()

    def catalog_summary(self) -> dict[str, Any]:
        return {
            "module_code": self.module_code,
            "module_version": self.module_version,
            "model_version_id": self.model_version_id,
            "model_name": self.model_name,
            "mechanism_codes": list(self.mechanism_codes),
            "default_domain_ids": list(self.default_domain_ids),
            "endpoint": self.endpoint,
            "title": self.title,
            "description": self.description,
            "literature_basis": self.literature_basis,
            "layers": [
                "layer_1_structural_context",
                "layer_2_mechanistic_dynamics",
                "layer_3_evidence_and_assay_qc",
                "layer_4_governance_and_fair",
            ],
            "state_names": list(self.state_names),
            "parameter_bounds": {k: list(v) for k, v in self.parameter_bounds.items()},
            "input_bounds": {k: list(v) for k, v in self.input_bounds.items()},
            "default_initial": dict(self.default_initial),
            "default_parameters": dict(self.default_parameters),
            "default_inputs": dict(self.default_inputs),
            "validation_status": "experimental",
            "calibration_gate_status": "blocked",
            "clinical_use_authorized": False,
            "code_digest": self.code_digest(),
            "sbml_export_endpoint": f"/biology/cellular/modules/{self.module_code}/sbml",
            "cellml_export_endpoint": f"/biology/cellular/modules/{self.module_code}/cellml",
        }


def _merge_bounded(
    label: str,
    overrides: dict[str, float],
    defaults: dict[str, float],
    bounds: dict[str, tuple[float, float]],
) -> dict[str, float]:
    unknown = sorted(set(overrides) - set(defaults))
    if unknown:
        raise ValueError(f"unknown {label} key(s): {', '.join(unknown)}")
    merged: dict[str, float] = {}
    for key, default_val in defaults.items():
        value = float(overrides.get(key, default_val))
        lo, hi = bounds[key]
        if not math.isfinite(value) or not (lo <= value <= hi):
            raise ValueError(f"{label} '{key}'={value} must be finite and within [{lo}, {hi}]")
        merged[key] = value
    return merged


def _downsample_indices(total_steps: int, max_points: int) -> list[int]:
    total_points = total_steps + 1
    if total_points <= max_points:
        return list(range(total_points))
    selected = {round(i * total_steps / (max_points - 1)) for i in range(max_points)}
    selected.add(0)
    selected.add(total_steps)
    return sorted(selected)


def integrate_rk4(
    spec: FourLayerModuleSpec,
    *,
    initial_state: dict[str, float],
    parameters: dict[str, float],
    inputs: dict[str, float],
    duration: float,
    dt: float,
    max_output_points: int,
) -> list[dict[str, float]]:
    """Deterministic fixed-step RK4 integrator for dimensionless normalized cellular states."""
    steps = max(1, int(round(duration / dt)))
    if steps > 100_000:
        raise ValueError("duration/dt exceeds 100,000 steps")
    actual_dt = duration / steps
    keep = set(_downsample_indices(steps, max_output_points))
    y = dict(initial_state)

    def add_scaled(base: dict[str, float], deriv: dict[str, float], scale: float) -> dict[str, float]:
        return {name: base[name] + scale * deriv[name] for name in spec.state_names}

    trajectory: list[dict[str, float]] = []
    if 0 in keep:
        trajectory.append({"time": 0.0, **{k: round(y[k], 8) for k in spec.state_names}})

    for step_idx in range(1, steps + 1):
        k1 = spec.rhs_fn(y, parameters, inputs)
        k2 = spec.rhs_fn(add_scaled(y, k1, 0.5 * actual_dt), parameters, inputs)
        k3 = spec.rhs_fn(add_scaled(y, k2, 0.5 * actual_dt), parameters, inputs)
        k4 = spec.rhs_fn(add_scaled(y, k3, actual_dt), parameters, inputs)
        next_y: dict[str, float] = {}
        for name in spec.state_names:
            val = y[name] + (actual_dt / 6.0) * (k1[name] + 2.0 * k2[name] + 2.0 * k3[name] + k4[name])
            lo, hi = spec.state_bounds[name]
            if not math.isfinite(val):
                raise ArithmeticError(f"non-finite RK4 value produced for state '{name}'")
            next_y[name] = min(hi, max(lo, val))
        y = next_y
        if step_idx in keep:
            trajectory.append(
                {
                    "time": round(step_idx * actual_dt, 8),
                    **{k: round(y[k], 8) for k in spec.state_names},
                }
            )
    return trajectory


def compute_local_sensitivity(
    spec: FourLayerModuleSpec,
    *,
    initial_state: dict[str, float],
    parameters: dict[str, float],
    inputs: dict[str, float],
    duration: float,
    dt: float,
    baseline_final: dict[str, float],
    rel_step: float = 0.05,
) -> dict[str, Any]:
    """One-at-a-time local finite-difference endpoint sensitivity ranking over declared parameters."""
    primary_state = spec.state_names[-1]
    ranking: list[dict[str, Any]] = []
    for pname, base_val in parameters.items():
        lo, hi = spec.parameter_bounds[pname]
        delta = max(abs(base_val) * rel_step, 1e-4)
        p_low = max(lo, base_val - delta)
        p_high = min(hi, base_val + delta)
        if p_high <= p_low:
            continue
        low_params = {**parameters, pname: p_low}
        high_params = {**parameters, pname: p_high}
        low_end = integrate_rk4(
            spec,
            initial_state=initial_state,
            parameters=low_params,
            inputs=inputs,
            duration=duration,
            dt=dt,
            max_output_points=3,
        )[-1]
        high_end = integrate_rk4(
            spec,
            initial_state=initial_state,
            parameters=high_params,
            inputs=inputs,
            duration=duration,
            dt=dt,
            max_output_points=3,
        )[-1]
        per_state_sensitivity = {}
        l2_norm = 0.0
        for sname in spec.state_names:
            d_s = (high_end[sname] - low_end[sname]) / (p_high - p_low)
            norm_s = d_s * (base_val if abs(base_val) > 1e-9 else 1.0)
            per_state_sensitivity[sname] = round(norm_s, 6)
            l2_norm += norm_s * norm_s
        ranking.append(
            {
                "parameter": pname,
                "baseline_value": base_val,
                "endpoint_sensitivity_l2": round(math.sqrt(l2_norm), 6),
                "primary_target_state": primary_state,
                "primary_state_sensitivity": per_state_sensitivity[primary_state],
                "per_state_normalized_sensitivities": per_state_sensitivity,
            }
        )
    ranking.sort(key=lambda item: item["endpoint_sensitivity_l2"], reverse=True)
    return {
        "method": "central_finite_difference_endpoint_screen",
        "relative_perturbation": rel_step,
        "parameter_ranking": ranking,
        "practical_identifiability_assessed": False,
        "note": (
            "Local sensitivity screening indicates numerical influence under synthetic parameter bounds only; "
            "it does not establish biological parameter identifiability."
        ),
    }


def ensure_cellular_model_versions(db: Session, specs: tuple[FourLayerModuleSpec, ...], *, actor_id: str) -> dict[str, str]:
    """Idempotently register immutable experimental ModelVersion records for Marco 4 modules."""
    registered: dict[str, str] = {}
    for spec in specs:
        digest = spec.code_digest()
        row = db.get(ModelVersion, spec.model_version_id)
        if row is None:
            row = ModelVersion(
                model_version_id=spec.model_version_id,
                model_name=spec.model_name,
                version=spec.module_version,
                purpose=spec.description,
                validation_status="experimental",
                code_digest=digest,
                training_dataset_id=None,
            )
            db.add(row)
            add_audit(
                db,
                action="cellular_module.model_version.registered",
                resource_type="model_version",
                resource_id=spec.model_version_id,
                reason="Marco 4 cellular model version registered as experimental",
                actor_id=actor_id,
                details={"module_code": spec.module_code, "code_digest": digest},
            )
        elif row.code_digest != digest:
            raise ValueError(f"registered model version {spec.model_version_id} has a different source digest")
        registered[spec.module_code] = spec.model_version_id
    db.flush()
    return registered


def evaluate_common_evidence_checks(
    *,
    context: BiologicalContext,
    evidence_records: list[EvidenceRecord],
    claims: list[str],
    intended_use: str,
) -> tuple[list[str], list[str], dict[str, int]]:
    """Shared Layer 3 context & epistemic claim checks without fabricating clinical validity."""
    blockers: list[str] = []
    warnings: list[str] = []
    by_kind: dict[str, int] = {}
    for rec in evidence_records:
        kind = rec.evidence_kind.value
        by_kind[kind] = by_kind.get(kind, 0) + 1
        if rec.context != context:
            blockers.append(f"evidence_context_mismatch:{rec.source_id}")
    if not evidence_records:
        warnings.append("no_inline_evidence_records_attached;exploratory_simulation_only")
    if any("causal" in claim.lower() for claim in claims) and not any(
        rec.supports_perturbation_inference for rec in evidence_records
    ):
        blockers.append("causal_claim_without_perturbation_or_rescue_evidence")
    if intended_use != "research_exploration":
        blockers.append("intended_use_outside_research_exploration")
        warnings.append("marco4_cellular_modules_authorize_research_exploration_only")
    return blockers, warnings, by_kind


def _prepare_cellular_links(
    db: Session,
    *,
    spec: FourLayerModuleSpec,
    domain_ids: list[str],
    dataset_id: str | None,
    input_measurement_ids: list[str],
    output_variable_codes: dict[str, str],
    evidence_links: list[dict[str, str]],
    context: dict[str, Any],
) -> list[dict[str, Any]]:
    if dataset_id is not None:
        ds = db.get(Dataset, dataset_id)
        if ds is None:
            raise HTTPException(422, f"Unknown dataset_id: {dataset_id}")
        if ds.source_type != "synthetic":
            raise HTTPException(422, "Cellular modules currently accept synthetic datasets only")

    unknown_domains = [d for d in domain_ids if d not in DOMAIN_IDS]
    if unknown_domains:
        raise HTTPException(422, f"Unknown MEDUSA domain_ids: {', '.join(unknown_domains)}")

    unknown_states = sorted(set(output_variable_codes) - set(spec.state_names))
    if unknown_states:
        raise HTTPException(422, f"Unknown cellular output state(s): {', '.join(unknown_states)}")

    links: list[dict[str, Any]] = [
        {
            "link_id": f"LINK-{uuid4().hex[:16]}",
            "link_kind": "model_component",
            "model_version_id": spec.model_version_id,
            "variable_code": None,
            "measurement_id": None,
            "claim_id": None,
            "relation": "four_layer_cellular_model",
            "link_context_json": {
                **context,
                "module_code": spec.module_code,
                "mechanism_codes": list(spec.mechanism_codes),
                "domain_ids": domain_ids,
                "dataset_id": dataset_id,
            },
            "note": f"Primary four-layer module version for {spec.module_code}",
        }
    ]

    for state_name, var_code in sorted(output_variable_codes.items()):
        var_row = db.get(VariableDefinition, var_code)
        if var_row is None:
            raise HTTPException(422, f"Unknown output variable_code: {var_code}")
        links.append(
            {
                "link_id": f"LINK-{uuid4().hex[:16]}",
                "link_kind": "output_variable",
                "model_version_id": None,
                "variable_code": var_code,
                "measurement_id": None,
                "claim_id": None,
                "relation": f"simulated_state:{state_name}",
                "link_context_json": {
                    **context,
                    "state_name": state_name,
                    "declared_unit": spec.state_units[state_name],
                    "epistemological_status": "simulated",
                },
                "note": f"Simulated cellular proxy state '{state_name}' bound to variable '{var_code}'",
            }
        )

    for measurement_id in input_measurement_ids:
        m = db.get(Measurement, measurement_id)
        if m is None:
            raise HTTPException(422, f"Unknown input_measurement_id: {measurement_id}")
        m_ds = db.get(Dataset, m.dataset_id)
        if m_ds is None or m_ds.source_type != "synthetic":
            raise HTTPException(422, f"Input measurement {measurement_id} must belong to a synthetic dataset")
        links.append(
            {
                "link_id": f"LINK-{uuid4().hex[:16]}",
                "link_kind": "input_measurement",
                "model_version_id": None,
                "variable_code": None,
                "measurement_id": measurement_id,
                "claim_id": None,
                "relation": "synthetic_contextual_input",
                "link_context_json": {
                    **context,
                    "variable_code": m.variable_code,
                    "domain_id": m.domain_id,
                    "dataset_id": m.dataset_id,
                },
                "note": f"Synthetic input reference measurement {measurement_id}",
            }
        )

    for ev_link in evidence_links:
        claim = db.get(EvidenceClaim, ev_link["claim_id"])
        if claim is None:
            raise HTTPException(422, f"Unknown evidence claim_id: {ev_link['claim_id']}")
        links.append(
            {
                "link_id": f"LINK-{uuid4().hex[:16]}",
                "link_kind": "evidence_context",
                "model_version_id": None,
                "variable_code": None,
                "measurement_id": None,
                "claim_id": ev_link["claim_id"],
                "relation": ev_link["relation"],
                "link_context_json": {
                    **context,
                    "claim_mechanism_code": claim.mechanism_code,
                    "claim_domain_id": claim.domain_id,
                    "claim_status": claim.claim_status,
                },
                "note": f"EvidenceClaim {ev_link['claim_id']} linked to cellular run",
            }
        )
    return links


def execute_cellular_module(
    db: Session,
    *,
    spec: FourLayerModuleSpec,
    payload_dict: dict[str, Any],
    context_obj: BiologicalContext,
    evidence_records: list[EvidenceRecord],
    actor_id: str,
    request_id: str | None = None,
) -> dict[str, Any]:
    """Execute all 4 layers of a cellular hallmark module and persist an append-only BiologicalModuleRun."""
    try:
        ensure_cellular_model_versions(db, (spec,), actor_id=actor_id)
        initial = _merge_bounded(
            "initial_state",
            payload_dict.get("initial_state", {}),
            spec.default_initial,
            spec.state_bounds,
        )
        parameters = _merge_bounded(
            "parameters",
            payload_dict.get("parameters", {}),
            spec.default_parameters,
            spec.parameter_bounds,
        )
        inputs = _merge_bounded(
            "inputs",
            payload_dict.get("inputs", {}),
            spec.default_inputs,
            spec.input_bounds,
        )
        duration = float(payload_dict["duration"])
        dt = float(payload_dict["dt"])
        max_points = int(payload_dict["max_output_points"])
        trajectory = integrate_rk4(
            spec,
            initial_state=initial,
            parameters=parameters,
            inputs=inputs,
            duration=duration,
            dt=dt,
            max_output_points=max_points,
        )
        conservation = spec.conservation_fn(trajectory, parameters, inputs)
        sensitivity = compute_local_sensitivity(
            spec,
            initial_state=initial,
            parameters=parameters,
            inputs=inputs,
            duration=duration,
            dt=dt,
            baseline_final=trajectory[-1],
        )
        unit_report = validate_model_units(spec.mechanistic_template)
    except (ValueError, ArithmeticError) as exc:
        raise HTTPException(422, str(exc)) from exc

    domain_ids = payload_dict.get("domain_ids") or list(spec.default_domain_ids)
    context_dict = {
        "species": context_obj.species,
        "tissue": context_obj.tissue,
        "cell_type": context_obj.cell_type,
        "model_system": context_obj.model_system,
        "condition": context_obj.condition,
    }

    claims = list(payload_dict.get("claims", []))
    common_blockers, common_warnings, kind_counts = evaluate_common_evidence_checks(
        context=context_obj,
        evidence_records=evidence_records,
        claims=claims,
        intended_use=payload_dict.get("intended_use", "research_exploration"),
    )
    mech_review = spec.layer3_evaluator(
        payload_dict["assay_qc"],
        trajectory,
        context_obj,
        evidence_records,
        claims,
    )
    all_blockers = sorted(set(common_blockers + mech_review.get("blockers", [])))
    all_warnings = sorted(set(common_warnings + mech_review.get("warnings", [])))
    layer3_status = "blocked" if all_blockers else "exploratory_review_ready"

    links = _prepare_cellular_links(
        db,
        spec=spec,
        domain_ids=domain_ids,
        dataset_id=payload_dict.get("dataset_id"),
        input_measurement_ids=list(payload_dict.get("input_measurement_ids", [])),
        output_variable_codes=dict(payload_dict.get("output_variable_codes", {})),
        evidence_links=list(payload_dict.get("evidence_links", [])),
        context=context_dict,
    )

    run_id = payload_dict.get("run_id") or f"CELL-{uuid4().hex[:16].upper()}"
    layer1 = {
        "layer": "layer_1_structural_context",
        "epistemological_status": "declared_context",
        "mechanism_codes": list(spec.mechanism_codes),
        "domain_ids": domain_ids,
        "context": context_dict,
        "compartments": list(spec.compartments),
        "structural_nodes": list(spec.structural_nodes),
        "structural_edges": list(spec.structural_edges),
        "structural_boundary_note": (
            "Pathway topology is declarative structural context; graph reachability alone never implies causal dynamics."
        ),
    }
    layer2 = {
        "layer": "layer_2_mechanistic_dynamics",
        "epistemological_status": "simulated",
        "simulated_outputs_are_not_measurements": True,
        "integration": {
            "method": "fixed_step_RK4",
            "duration": duration,
            "dt": dt,
            "point_count": len(trajectory),
        },
        "state_units": dict(spec.state_units),
        "initial_state": trajectory[0],
        "final_state": trajectory[-1],
        "trajectory": trajectory,
        "conservation_and_balance": conservation,
        "local_sensitivity_screen": sensitivity,
        "mechanistic_interoperability": {
            "model_version_id": spec.model_version_id,
            "sbml_export_endpoint": f"/biology/cellular/modules/{spec.module_code}/sbml",
            "cellml_export_endpoint": f"/biology/cellular/modules/{spec.module_code}/cellml",
            "template_unit_validation": unit_report["unit_validation"],
            "template_reaction_count": len(spec.mechanistic_template["reactions"]),
        },
    }
    layer3 = {
        "layer": "layer_3_evidence_and_assay_qc",
        "epistemological_status": "derived",
        "status": layer3_status,
        "intended_use": payload_dict.get("intended_use", "research_exploration"),
        "evidence_record_count": len(evidence_records),
        "evidence_counts_by_kind": kind_counts,
        "assay_qc_inputs": payload_dict["assay_qc"],
        "mechanism_specific_assessment": mech_review.get("assessment", {}),
        "blocked_claims": sorted(set(mech_review.get("blocked_claims", []))),
        "blockers": all_blockers,
        "warnings": all_warnings,
    }
    layer4 = {
        "layer": "layer_4_governance_and_fair",
        "epistemological_status": "governance",
        "data_scope": "synthetic_only",
        "model_version_id": spec.model_version_id,
        "code_digest": spec.code_digest(),
        "clinical_use_authorized": False,
        "calibration_gate": {
            "status": "blocked",
            "reason": spec.calibration_block_reason,
            "required_calibration_data": list(spec.required_calibration_data),
            "clinical_use_authorized": False,
        },
        "fair_endpoints": {
            "prov_jsonld": f"/fair/cellular/runs/{run_id}/prov?format=jsonld",
            "prov_turtle": f"/fair/cellular/runs/{run_id}/prov?format=turtle",
            "ro_crate": f"/fair/cellular/runs/{run_id}/ro-crate",
        },
        "lineage_endpoint": f"/biology/cellular/runs/{run_id}/lineage",
    }

    result_payload = {
        "module_code": spec.module_code,
        "module_version": spec.module_version,
        "mechanism_codes": list(spec.mechanism_codes),
        "etapa": "Etapa 9 — Cellular Modules (4-Layer Marco 4)",
        "layers": {
            "layer_1_structural_context": layer1,
            "layer_2_mechanistic_dynamics": layer2,
            "layer_3_evidence_and_assay_qc": layer3,
            "layer_4_governance_and_fair": layer4,
        },
        "calibration_gate": layer4["calibration_gate"],
        "clinical_use_authorized": False,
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
        integration_release=CELLULAR_INTEGRATION_RELEASE,
        extra_provenance={
            "implementation_origin": "marco4_four_layer_cellular_module",
            "model_version_id": spec.model_version_id,
            "model_code_digest": spec.code_digest(),
            "mechanism_codes": list(spec.mechanism_codes),
            "domain_ids": domain_ids,
            "dataset_id": payload_dict.get("dataset_id"),
            "layer_3_review_status": layer3_status,
            "calibration_gate_status": "blocked",
            "simulated_outputs_are_not_measurements": True,
        },
        links=links,
    )
    return {
        **run_to_dict(row),
        "lineage_summary": {
            "link_count": len(links),
            "linkage_manifest_sha256": row.provenance_json["linkage_manifest_sha256"],
        },
    }


def list_cellular_runs(
    db: Session,
    *,
    allowed_module_codes: set[str],
    module_code: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    if module_code is not None:
        if module_code not in allowed_module_codes:
            raise HTTPException(404, f"Unknown cellular module_code: {module_code}")
        rows = list_runs(db, module_code=module_code, limit=limit)
    else:
        stmt = (
            select(BiologicalModuleRun)
            .where(BiologicalModuleRun.module_code.in_(sorted(allowed_module_codes)))
            .order_by(BiologicalModuleRun.created_at.desc())
            .limit(limit)
        )
        rows = list(db.scalars(stmt).all())
    return {
        "total_returned": len(rows),
        "items": [run_to_dict(row) for row in rows],
        "clinical_use_authorized": False,
    }


def get_cellular_run_detail(
    db: Session,
    *,
    run_id: str,
    allowed_module_codes: set[str],
) -> dict[str, Any]:
    row = get_run(db, run_id)
    if row is None or row.module_code not in allowed_module_codes:
        raise HTTPException(404, "Cellular module run not found")
    return run_to_dict(row)


def get_cellular_run_lineage(
    db: Session,
    *,
    run_id: str,
    allowed_module_codes: set[str],
) -> dict[str, Any]:
    row = get_run(db, run_id)
    if row is None or row.module_code not in allowed_module_codes:
        raise HTTPException(404, "Cellular module run not found")
    links = db.scalars(
        select(BiologicalRunLink)
        .where(BiologicalRunLink.run_id == run_id)
        .order_by(BiologicalRunLink.link_id)
    ).all()
    items = [
        {
            "link_id": link.link_id,
            "run_id": link.run_id,
            "link_kind": link.link_kind,
            "model_version_id": link.model_version_id,
            "variable_code": link.variable_code,
            "measurement_id": link.measurement_id,
            "claim_id": link.claim_id,
            "relation": link.relation,
            "link_context_json": link.link_context_json,
            "note": link.note,
            "created_by": link.created_by,
        }
        for link in links
    ]
    manifest_digest = semantic_link_manifest_digest(items)
    expected_digest = row.provenance_json.get("linkage_manifest_sha256")
    return {
        "run_id": row.run_id,
        "module_code": row.module_code,
        "module_version": row.module_version,
        "link_count": len(items),
        "linkage_manifest_sha256": manifest_digest,
        "linkage_manifest_valid": manifest_digest == expected_digest,
        "links": items,
        "clinical_use_authorized": False,
    }
