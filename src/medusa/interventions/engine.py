"""Marco 6 execution engine: Etapa 13 (Intervention Hypotheses & Safety) and Etapa 14 (Validation Layers 3-4 & Gates G0-G5)."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from medusa.biology.common import BiologicalContext, EvidenceRecord, Observation, Provenance
from medusa.biology.persistence import (
    append_run,
    get_run,
    list_runs,
    run_to_dict,
    semantic_link_manifest_digest,
    verify_run,
)
from medusa.biology.review_gate import BiologicalReviewBundle, assess as assess_review_bundle
from medusa.cellular.core import (
    FourLayerModuleSpec,
    ensure_cellular_model_versions,
    evaluate_common_evidence_checks,
    integrate_rk4,
)
from medusa.cellular.modules import MODULE_BY_CODE as CELLULAR_MODULE_BY_CODE
from medusa.domain.models import (
    BiologicalModuleRun,
    BiologicalRunLink,
    Dataset,
    EvidenceClaim,
    ModelVersion,
    MultiOmicsAnalysis,
    TranscriptomicsAnalysis,
    ValidationRun,
)
from medusa.domain.services import add_audit, new_id
from medusa.interventions.catalog import (
    DEFAULT_MANDATORY_RISK_CODES,
    FORBIDDEN_CLAIM_PATTERNS,
    INTEGRATION_RELEASE,
    INTERVENTION_HYPOTHESIS_MODULE_CODE,
    INTERVENTION_SAFETY_RISK_DOMAINS,
    MARCO6_MODEL_VERSIONS,
    MECHANISM_BY_CODE,
    MODALITY_BY_CODE,
    NON_ORTHOGONAL_PROXY_TYPES,
    ORTHOGONAL_FUNCTIONAL_READOUT_TYPES,
    SAFETY_RISK_BY_CODE,
    VALIDATION_LAYERS_MODULE_CODE,
)
from medusa.physiology.atlas import DOMAIN_STATE_AXES, ORGAN_BY_ID
from medusa.physiology.core import ensure_physiology_model_version
from medusa.physiology.modules import PHYSIOLOGY_MODULE_BY_CODE, PHYSIOLOGY_SCALE_BY_CODE

INTERVENTIONS_DIR = Path(__file__).resolve().parent
MARCO6_MODULE_CODES: frozenset[str] = frozenset({
    INTERVENTION_HYPOTHESIS_MODULE_CODE,
    VALIDATION_LAYERS_MODULE_CODE,
})

_SIMULATABLE_SPECS: dict[str, FourLayerModuleSpec] = {
    **CELLULAR_MODULE_BY_CODE,
    **PHYSIOLOGY_MODULE_BY_CODE,
}


def marco6_source_digest(module_code: str) -> str:
    """Deterministic SHA-256 over Marco 6 source modules for immutable ModelVersion tracking."""
    hasher = sha256()
    hasher.update(module_code.encode("utf-8"))
    hasher.update(b"\x00")
    for rel in ("catalog.py", "contracts.py", "engine.py", "fair.py"):
        file_path = INTERVENTIONS_DIR / rel
        if file_path.is_file():
            hasher.update(rel.encode("utf-8"))
            hasher.update(b"\x00")
            hasher.update(file_path.read_bytes())
            hasher.update(b"\x00")
    return hasher.hexdigest()


def ensure_marco6_model_version(db: Session, module_code: str) -> tuple[str, str]:
    """Ensure the experimental ModelVersion row for a Marco 6 evaluator exists in Data Core."""
    meta = MARCO6_MODEL_VERSIONS[module_code]
    mv_id = meta["model_version_id"]
    digest = marco6_source_digest(module_code)
    row = db.get(ModelVersion, mv_id)
    if row is None:
        db.add(
            ModelVersion(
                model_version_id=mv_id,
                model_name=meta["model_name"],
                version=meta["module_version"],
                purpose=meta["purpose"][:300],
                validation_status="experimental",
                code_digest=digest,
                training_dataset_id=None,
            )
        )
        db.flush()
    return mv_id, digest


def _scan_forbidden_claims(*texts: str) -> list[str]:
    hits: list[str] = []
    for text in texts:
        if not text:
            continue
        for code, pattern in FORBIDDEN_CLAIM_PATTERNS:
            if pattern.search(text) and code not in hits:
                hits.append(code)
    return sorted(hits)


def _validate_evidence_links(db: Session, evidence_links: list[dict[str, str]]) -> None:
    if not evidence_links:
        return
    claim_ids = [item["claim_id"] for item in evidence_links]
    found = set(db.scalars(select(EvidenceClaim.claim_id).where(EvidenceClaim.claim_id.in_(claim_ids))))
    missing = sorted(set(claim_ids) - found)
    if missing:
        raise HTTPException(422, f"Unknown evidence claim_ids: {missing[:10]}")


def _build_verified_run_links(
    *,
    run_id: str,
    model_version_ids: list[str],
    model_relation: str,
    evidence_links: list[dict[str, str]],
    context_meta: dict[str, Any],
) -> tuple[list[dict[str, Any]], str]:
    links: list[dict[str, Any]] = []
    seen_mv: set[str] = set()
    for mv_id in model_version_ids:
        if mv_id in seen_mv:
            continue
        seen_mv.add(mv_id)
        links.append({
            "link_kind": "model_component",
            "model_version_id": mv_id,
            "relation": model_relation,
            "link_context_json": context_meta,
            "note": "Immutable ModelVersion provenance link (Marco 6).",
        })
    for ev_link in evidence_links:
        links.append({
            "link_kind": "evidence_context",
            "claim_id": ev_link["claim_id"],
            "relation": ev_link.get("relation", "mechanistic_context"),
            "link_context_json": context_meta,
            "note": "Curated EvidenceClaim contextual link.",
        })
    for idx, item in enumerate(links, start=1):
        item["link_id"] = f"{run_id}-L{idx:03d}"
    return links, semantic_link_manifest_digest(links)


def _run_counterfactual_rk4_screen(
    *,
    model_code: str,
    param_multipliers: dict[str, float],
    input_multipliers: dict[str, float],
    duration: float,
    dt: float,
) -> dict[str, Any]:
    """Run baseline vs perturbed synthetic RK4 ODE integration without mutating spec state."""
    spec = _SIMULATABLE_SPECS.get(model_code)
    if spec is None:
        raise HTTPException(
            422,
            f"Unknown physiology_or_cellular_model_code '{model_code}'. "
            f"Allowed: {sorted(_SIMULATABLE_SPECS)}",
        )
    unknown_p = sorted(set(param_multipliers) - set(spec.default_parameters))
    if unknown_p:
        raise HTTPException(422, f"Unknown parameter keys for '{model_code}': {unknown_p}")
    unknown_u = sorted(set(input_multipliers) - set(spec.default_inputs))
    if unknown_u:
        raise HTTPException(422, f"Unknown input keys for '{model_code}': {unknown_u}")

    perturbed_params = dict(spec.default_parameters)
    for k, mult in param_multipliers.items():
        lo, hi = spec.parameter_bounds[k]
        perturbed_params[k] = min(hi, max(lo, spec.default_parameters[k] * float(mult)))

    perturbed_inputs = dict(spec.default_inputs)
    for k, mult in input_multipliers.items():
        lo, hi = spec.input_bounds[k]
        perturbed_inputs[k] = min(hi, max(lo, spec.default_inputs[k] * float(mult)))

    baseline_traj = integrate_rk4(
        spec,
        initial_state=dict(spec.default_initial),
        parameters=dict(spec.default_parameters),
        inputs=dict(spec.default_inputs),
        duration=duration,
        dt=dt,
        max_output_points=25,
    )
    perturbed_traj = integrate_rk4(
        spec,
        initial_state=dict(spec.default_initial),
        parameters=perturbed_params,
        inputs=perturbed_inputs,
        duration=duration,
        dt=dt,
        max_output_points=25,
    )
    base_final = {k: baseline_traj[-1][k] for k in spec.state_names}
    pert_final = {k: perturbed_traj[-1][k] for k in spec.state_names}
    state_deltas = {k: round(pert_final[k] - base_final[k], 6) for k in spec.state_names}

    return {
        "status": "executed_counterfactual_screen",
        "epistemological_status": "simulated",
        "counterfactual_hypothesis_only": True,
        "simulation_only": True,
        "supports_prescribing": False,
        "simulated_outputs_cannot_validate_interventions": True,
        "coupled_model_code": spec.module_code,
        "coupled_model_version_id": spec.model_version_id,
        "scale_level": PHYSIOLOGY_SCALE_BY_CODE.get(spec.module_code, "cellular"),
        "duration": duration,
        "dt": dt,
        "baseline_final_state": base_final,
        "perturbed_final_state": pert_final,
        "state_deltas_perturbed_minus_baseline": state_deltas,
        "perturbed_parameters_effective": perturbed_params,
        "perturbed_inputs_effective": perturbed_inputs,
    }


def _evaluate_safety_matrix(
    *,
    modality_code: str,
    target_organ_ids: list[str],
    off_target_organ_ids: list[str],
    assessments: list[dict[str, Any]],
) -> dict[str, Any]:
    modality_spec = MODALITY_BY_CODE[modality_code]
    mandatory_codes: set[str] = set(DEFAULT_MANDATORY_RISK_CODES) | set(modality_spec.mandatory_risk_codes)
    if "ORG-HEART" in target_organ_ids or "ORG-HEART" in off_target_organ_ids:
        mandatory_codes.add("arrhythmogenesis")
    if any(org in {"ORG-LUNGS", "ORG-KIDNEYS", "ORG-LIVER", "ORG-BRAIN"} for org in target_organ_ids):
        mandatory_codes.add("impaired_barrier_or_vascular_integration")

    by_code: dict[str, dict[str, Any]] = {}
    for item in assessments:
        by_code[item["risk_code"]] = item

    missing_mandatory = sorted(mandatory_codes - set(by_code))
    high_risk_flags = sorted(
        code for code, item in by_code.items() if item["severity"] in {"high", "unknown"}
    )
    moderate_risk_flags = sorted(
        code for code, item in by_code.items() if item["severity"] == "moderate"
    )

    blockers: list[str] = []
    if missing_mandatory:
        blockers.append(f"missing_mandatory_safety_assessments:{','.join(missing_mandatory)}")
    for high_code in high_risk_flags:
        if high_code in {"loss_of_cell_identity", "tumorigenicity_abnormal_proliferation", "genomic_instability", "arrhythmogenesis"}:
            blockers.append(f"unacceptable_or_unknown_critical_safety_risk:{high_code}")

    return {
        "taxonomy_source": "docs/07_safety_governance.md",
        "mandatory_risk_codes": sorted(mandatory_codes),
        "assessed_risk_count": len(by_code),
        "missing_mandatory_risk_codes": missing_mandatory,
        "high_or_unknown_risk_codes": high_risk_flags,
        "moderate_risk_codes": moderate_risk_flags,
        "assessments_by_code": by_code,
        "full_risk_taxonomy_count": len(INTERVENTION_SAFETY_RISK_DOMAINS),
        "blockers": blockers,
    }


def _evaluate_negative_evidence(items: list[dict[str, Any]]) -> dict[str, Any]:
    unresolved = [i for i in items if i["resolution_status"] == "unresolved"]
    replicated_null = [i for i in items if i["resolution_status"] == "replicated_null_or_adverse"]
    blockers: list[str] = []
    warnings: list[str] = []
    if not items:
        warnings.append("no_negative_or_contradictory_literature_checks_recorded;verify_publication_bias")
    if replicated_null:
        blockers.append(f"replicated_null_or_adverse_evidence_recorded:{len(replicated_null)}")
    if unresolved:
        warnings.append(f"unresolved_contradictory_evidence_count:{len(unresolved)}")
    return {
        "negative_evidence_visible": True,
        "total_items": len(items),
        "unresolved_count": len(unresolved),
        "replicated_null_or_adverse_count": len(replicated_null),
        "items": items,
        "blockers": blockers,
        "warnings": warnings,
    }


def execute_intervention_hypothesis(
    db: Session,
    *,
    payload_dict: dict[str, Any],
    context_obj: BiologicalContext,
    evidence_records: list[EvidenceRecord],
    actor_id: str,
    request_id: str | None = None,
) -> dict[str, Any]:
    """Execute Etapa 13 structured intervention hypothesis evaluation and persist immutable Data Core run."""
    run_id = payload_dict.get("run_id") or new_id("INTV")
    if db.get(BiologicalModuleRun, run_id) is not None:
        raise HTTPException(409, f"Biology module run_id already exists: {run_id}")

    dataset_id = payload_dict.get("dataset_id")
    if dataset_id is not None:
        ds = db.get(Dataset, dataset_id)
        if ds is None:
            raise HTTPException(422, f"Unknown dataset_id: {dataset_id}")
        if ds.source_type != "synthetic":
            raise HTTPException(403, "Etapa 13 synthetic hypothesis runs only permit synthetic datasets")

    evidence_links = [dict(item) for item in (payload_dict.get("evidence_links") or [])]
    _validate_evidence_links(db, evidence_links)

    mv_id, code_digest = ensure_marco6_model_version(db, INTERVENTION_HYPOTHESIS_MODULE_CODE)
    modality_code = payload_dict["modality_code"]
    modality_spec = MODALITY_BY_CODE[modality_code]

    # Target & off-target anatomical/domain expansion
    target_organs = list(dict.fromkeys(payload_dict["target_organ_ids"]))
    explicit_off_organs = list(dict.fromkeys(payload_dict.get("off_target_organ_ids") or []))
    target_domains = set(payload_dict.get("target_domain_ids") or [])
    for org_id in target_organs:
        target_domains.update(ORGAN_BY_ID[org_id].primary_domain_ids)

    monitored_spillover_organs: list[str] = []
    for org_id, entry in ORGAN_BY_ID.items():
        if org_id in target_organs:
            continue
        if set(entry.companion_domain_ids) & target_domains or org_id in explicit_off_organs:
            monitored_spillover_organs.append(org_id)

    model_code = payload_dict.get("physiology_or_cellular_model_code")
    model_version_ids = [mv_id]
    if model_code:
        counterfactual = _run_counterfactual_rk4_screen(
            model_code=model_code,
            param_multipliers=payload_dict.get("counterfactual_parameter_multipliers") or {},
            input_multipliers=payload_dict.get("counterfactual_input_multipliers") or {},
            duration=float(payload_dict.get("duration", 10.0)),
            dt=float(payload_dict.get("dt", 0.05)),
        )
        if model_code in CELLULAR_MODULE_BY_CODE:
            ensure_cellular_model_versions(db, (CELLULAR_MODULE_BY_CODE[model_code],), actor_id=actor_id)
        elif model_code in PHYSIOLOGY_MODULE_BY_CODE:
            ensure_physiology_model_version(db, PHYSIOLOGY_MODULE_BY_CODE[model_code], dataset_id=dataset_id)
        model_version_ids.append(counterfactual["coupled_model_version_id"])
    else:
        counterfactual = {
            "status": "not_requested",
            "epistemological_status": "simulated",
            "counterfactual_hypothesis_only": True,
            "simulation_only": True,
            "supports_prescribing": False,
        }

    # Layer 3: selectivity, safety matrix, negative evidence, review gate & forbidden claims
    claims = list(payload_dict.get("claims") or [])
    intended_use = payload_dict.get("intended_use", "research_exploration")
    common_blockers, common_warnings, ev_counts = evaluate_common_evidence_checks(
        context=context_obj,
        evidence_records=evidence_records,
        claims=claims,
        intended_use=intended_use,
    )
    sim_marker = Observation(
        code=f"hypothesis:{payload_dict['hypothesis_code']}",
        value=float(payload_dict["selectivity_hypothesis"]["selectivity_index_assumption"]),
        unit="assumed_prior_ratio",
        provenance=Provenance.SIMULATED,
        context=context_obj,
        source_id=payload_dict["hypothesis_code"],
        model_version=mv_id,
    )
    review_result = assess_review_bundle(
        BiologicalReviewBundle(
            bundle_id=run_id,
            context=context_obj,
            evidence=tuple(evidence_records),
            observations=(),
            model_outputs=(sim_marker,),
            claims=tuple(claims),
            intended_use=intended_use,
        )
    )

    safety_matrix = _evaluate_safety_matrix(
        modality_code=modality_code,
        target_organ_ids=target_organs,
        off_target_organ_ids=explicit_off_organs,
        assessments=list(payload_dict.get("safety_risk_assessments") or []),
    )
    neg_assessment = _evaluate_negative_evidence(
        list(payload_dict.get("negative_and_contradictory_evidence") or [])
    )
    forbidden_hits = _scan_forbidden_claims(
        payload_dict["title"],
        payload_dict["scientific_question"],
        payload_dict["estimand_or_target_outcome"],
        intended_use,
        *claims,
    )

    selectivity = payload_dict["selectivity_hypothesis"]
    selectivity_warnings: list[str] = []
    if not selectivity.get("cell_identity_safeguard_assessed"):
        selectivity_warnings.append("cell_identity_safeguard_not_yet_assessed")
    if not selectivity.get("durability_follow_up_planned"):
        selectivity_warnings.append("long_term_durability_follow_up_not_planned")
    if not selectivity.get("compensatory_feedback_routes"):
        selectivity_warnings.append("no_compensatory_feedback_routes_declared")

    all_blockers = sorted(
        set(common_blockers)
        | set(review_result["blockers"])
        | set(safety_matrix["blockers"])
        | set(neg_assessment["blockers"])
        | set(forbidden_hits)
    )
    all_warnings = sorted(
        set(common_warnings)
        | set(review_result["warnings"])
        | set(neg_assessment["warnings"])
        | set(selectivity_warnings)
        | set(modality_spec.known_negative_evidence_warnings)
    )

    hypothesis_status = "blocked" if all_blockers else "hypothesis_registered_research_only"
    links, link_manifest_digest = _build_verified_run_links(
        run_id=run_id,
        model_version_ids=model_version_ids,
        model_relation="etapa13_intervention_hypothesis",
        evidence_links=evidence_links,
        context_meta={"module_code": INTERVENTION_HYPOTHESIS_MODULE_CODE, "modality_code": modality_code},
    )

    result_payload: dict[str, Any] = {
        "module_code": INTERVENTION_HYPOTHESIS_MODULE_CODE,
        "module_version": "1.0.0",
        "milestone": "Marco 6 / Etapa 13",
        "hypothesis_code": payload_dict["hypothesis_code"],
        "epistemological_status": "hypothesis_unvalidated_research_only",
        "hypothesis_status": hypothesis_status,
        "clinical_use_authorized": False,
        "therapeutic_recommendation_authorized": False,
        "rejuvenation_claim_authorized": False,
        "layers": {
            "layer_1_hypothesis_scope_and_selectivity_map": {
                "epistemological_status": "declared_hypothesis",
                "title": payload_dict["title"],
                "scientific_question": payload_dict["scientific_question"],
                "estimand_or_target_outcome": payload_dict["estimand_or_target_outcome"],
                "modality": {
                    "code": modality_code,
                    "title": modality_spec.title,
                    "expected_pleiotropy_axes": list(modality_spec.expected_pleiotropy_axes),
                    "required_orthogonal_readouts": list(modality_spec.required_orthogonal_readouts),
                },
                "biological_context": payload_dict["context"],
                "target_mechanisms": [
                    {"code": c, "name": MECHANISM_BY_CODE[c].name} for c in payload_dict["target_mechanism_codes"]
                ],
                "target_organ_ids": target_organs,
                "target_domain_ids": sorted(target_domains),
                "declared_off_target_organ_ids": explicit_off_organs,
                "declared_off_target_domain_ids": list(payload_dict.get("off_target_domain_ids") or []),
                "coupled_spillover_organs_to_monitor": sorted(monitored_spillover_organs),
                "selectivity_hypothesis": {
                    **selectivity,
                    "selectivity_index_epistemological_status": "assumed_prior_not_measured",
                },
            },
            "layer_2_counterfactual_in_silico_screen": counterfactual,
            "layer_3_safety_selectivity_and_negative_evidence": {
                "epistemological_status": "safety_governance_assessment",
                "intended_use": intended_use,
                "status": "blocked" if all_blockers else "exploratory_hypothesis_ready_for_validation",
                "blockers": all_blockers,
                "warnings": all_warnings,
                "forbidden_claim_violations": forbidden_hits,
                "evidence_summary": ev_counts,
                "review_gate_preflight": review_result,
                "safety_risk_matrix": safety_matrix,
                "negative_and_contradictory_evidence": neg_assessment,
            },
            "layer_4_governance_and_fair": {
                "epistemological_status": "governance",
                "model_version_id": mv_id,
                "code_digest": code_digest,
                "dataset_id": dataset_id,
                "calibration_gate": {
                    "status": "blocked",
                    "promotion_authorized": False,
                    "reason": (
                        "Etapa 13 intervention hypotheses cannot be promoted or applied experimentally/clinically "
                        "until Etapa 14 Validation Layers 3-4 (G0-G4) and G5 governance approvals are satisfied."
                    ),
                },
                "datacore_linkage": {
                    "link_count": len(links),
                    "link_manifest_digest": link_manifest_digest,
                },
                "fair_exports": {
                    "prov_jsonld": f"/fair/interventions/runs/{run_id}/prov?format=jsonld",
                    "prov_turtle": f"/fair/interventions/runs/{run_id}/prov?format=turtle",
                    "ro_crate": f"/fair/interventions/runs/{run_id}/ro-crate",
                },
            },
        },
    }

    row = append_run(
        db,
        module_code=INTERVENTION_HYPOTHESIS_MODULE_CODE,
        module_version="1.0.0",
        input_payload=payload_dict,
        result_payload=result_payload,
        actor_id=actor_id,
        request_id=request_id,
        run_id=run_id,
        integration_release=INTEGRATION_RELEASE,
        extra_provenance={
            "milestone": "Marco 6 / Etapa 13",
            "hypothesis_code": payload_dict["hypothesis_code"],
            "modality_code": modality_code,
            "model_version_id": mv_id,
            "code_digest": code_digest,
            "link_manifest_digest": link_manifest_digest,
            "clinical_use_authorized": False,
        },
        links=links,
    )
    add_audit(
        db,
        action="interventions.hypothesis.evaluated",
        resource_type="biological_module_run",
        resource_id=row.run_id,
        reason=f"Etapa 13 intervention hypothesis '{payload_dict['hypothesis_code']}' evaluated ({hypothesis_status})",
        request_id=request_id,
        actor_id=actor_id,
        details={
            "modality_code": modality_code,
            "hypothesis_status": hypothesis_status,
            "blocker_count": len(all_blockers),
            "negative_evidence_count": neg_assessment["total_items"],
        },
    )
    db.commit()
    db.refresh(row)

    out = run_to_dict(row)
    out["digest_valid"] = verify_run(row)
    out["clinical_use_authorized"] = False
    return out


def _evaluate_validation_links(
    db: Session,
    payload_dict: dict[str, Any],
) -> dict[str, Any]:
    """Verify every referenced Data Core artifact (ModelVersion, Dataset, ValidationRun, Omics analyses)."""
    mv_id = payload_dict["model_version_id"]
    target_mv = db.get(ModelVersion, mv_id)
    if target_mv is None:
        raise HTTPException(422, f"Unknown model_version_id: {mv_id}")
    if target_mv.validation_status == "retired":
        raise HTTPException(409, f"Retired model_version_id cannot enter Layer 3-4 validation: {mv_id}")

    ds_info: dict[str, Any] | None = None
    dataset_id = payload_dict.get("dataset_id")
    if dataset_id is not None:
        ds = db.get(Dataset, dataset_id)
        if ds is None:
            raise HTTPException(422, f"Unknown dataset_id: {dataset_id}")
        if ds.source_type != "synthetic" and ds.access_status != "approved":
            raise HTTPException(403, "Non-synthetic dataset in validation must have access_status='approved'")
        ds_info = {
            "dataset_id": ds.dataset_id,
            "source_type": ds.source_type,
            "access_status": ds.access_status,
        }

    intv_info: dict[str, Any] | None = None
    intv_id = payload_dict.get("intervention_run_id")
    if intv_id is not None:
        intv_row = get_run(db, intv_id)
        if intv_row is None or intv_row.module_code != INTERVENTION_HYPOTHESIS_MODULE_CODE:
            raise HTTPException(422, f"Unknown intervention_run_id: {intv_id}")
        intv_info = {
            "run_id": intv_row.run_id,
            "digest_valid": verify_run(intv_row),
            "hypothesis_status": (intv_row.result_json or {}).get("hypothesis_status"),
        }

    sim_info: dict[str, Any] | None = None
    sim_id = payload_dict.get("baseline_simulation_run_id")
    if sim_id is not None:
        sim_row = get_run(db, sim_id)
        if sim_row is None:
            raise HTTPException(422, f"Unknown baseline_simulation_run_id: {sim_id}")
        sim_info = {
            "run_id": sim_row.run_id,
            "module_code": sim_row.module_code,
            "digest_valid": verify_run(sim_row),
        }

    val_info: dict[str, Any] | None = None
    val_run_id = payload_dict.get("validation_run_id")
    if val_run_id is not None:
        val_row = db.get(ValidationRun, val_run_id)
        if val_row is None:
            raise HTTPException(422, f"Unknown validation_run_id: {val_run_id}")
        val_info = {
            "validation_run_id": val_row.validation_run_id,
            "protocol_id": val_row.protocol_id,
            "model_version_id": val_row.model_version_id,
            "run_status": val_row.run_status,
            "sample_size_status": val_row.sample_size_status,
            "leakage_overall_status": (val_row.leakage_report or {}).get("overall_status"),
            "report_digest": val_row.report_digest,
        }

    tx_ids = list(dict.fromkeys(payload_dict.get("transcriptomics_analysis_ids") or []))
    tx_summaries: list[dict[str, Any]] = []
    if tx_ids:
        tx_rows = {
            r.analysis_id: r
            for r in db.scalars(select(TranscriptomicsAnalysis).where(TranscriptomicsAnalysis.analysis_id.in_(tx_ids)))
        }
        missing_tx = sorted(set(tx_ids) - set(tx_rows))
        if missing_tx:
            raise HTTPException(422, f"Unknown transcriptomics_analysis_ids: {missing_tx}")
        tx_summaries = [
            {"analysis_id": r.analysis_id, "analysis_status": r.analysis_status, "data_scope": r.data_scope}
            for r in tx_rows.values()
        ]

    assays = list(payload_dict["layer4_external_biological"].get("protein_or_functional_assays") or [])
    inline_mo_ids = [a["multiomics_analysis_id"] for a in assays if a.get("multiomics_analysis_id")]
    mo_ids = list(dict.fromkeys([*(payload_dict.get("multiomics_analysis_ids") or []), *inline_mo_ids]))
    mo_summaries: list[dict[str, Any]] = []
    if mo_ids:
        mo_rows = {
            r.analysis_id: r
            for r in db.scalars(select(MultiOmicsAnalysis).where(MultiOmicsAnalysis.analysis_id.in_(mo_ids)))
        }
        missing_mo = sorted(set(mo_ids) - set(mo_rows))
        if missing_mo:
            raise HTTPException(422, f"Unknown multiomics_analysis_ids: {missing_mo}")
        mo_summaries = [
            {
                "analysis_id": r.analysis_id,
                "modality": r.modality,
                "analysis_status": r.analysis_status,
                "data_scope": r.data_scope,
                "study_accession": r.study_accession,
            }
            for r in mo_rows.values()
        ]

    evidence_links = [dict(item) for item in (payload_dict.get("evidence_links") or [])]
    _validate_evidence_links(db, evidence_links)

    return {
        "target_model_version": {
            "model_version_id": target_mv.model_version_id,
            "model_name": target_mv.model_name,
            "version": target_mv.version,
            "validation_status": target_mv.validation_status,
        },
        "dataset": ds_info,
        "intervention_run": intv_info,
        "baseline_simulation_run": sim_info,
        "validation_run": val_info,
        "transcriptomics_analyses": tx_summaries,
        "multiomics_analyses": mo_summaries,
        "evidence_links": evidence_links,
    }


def _evaluate_layer3_and_layer4(
    *,
    payload_dict: dict[str, Any],
    target_ctx: BiologicalContext,
    evidence_records: list[EvidenceRecord],
    refs: dict[str, Any],
) -> dict[str, Any]:
    l3_in = payload_dict["layer3_internal_checks"]
    l4_in = payload_dict["layer4_external_biological"]
    g5_in = payload_dict["g5_utility_safety"]
    intended_use = payload_dict["intended_use"]
    claims = list(payload_dict.get("claims") or [])

    # Gate G0: Scope & forbidden claims
    g0_blockers: list[str] = []
    if intended_use != "research_exploration":
        g0_blockers.append("intended_use_outside_research_exploration")
    g0_blockers.extend(_scan_forbidden_claims(payload_dict["subject_label"], payload_dict["objective"], intended_use, *claims))
    if any("causal" in c.lower() for c in claims) and not any(e.supports_perturbation_inference for e in evidence_records):
        g0_blockers.append("causal_claim_without_perturbation_or_rescue_evidence")
    g0_blockers = sorted(set(g0_blockers))

    # Gate G1: Data integrity & provenance
    g1_blockers: list[str] = []
    if refs["intervention_run"] and not refs["intervention_run"]["digest_valid"]:
        g1_blockers.append("linked_intervention_run_digest_invalid")
    if refs["baseline_simulation_run"] and not refs["baseline_simulation_run"]["digest_valid"]:
        g1_blockers.append("linked_baseline_simulation_digest_invalid")
    if refs["intervention_run"] and refs["intervention_run"]["hypothesis_status"] == "blocked":
        g1_blockers.append("linked_intervention_hypothesis_blocked_by_safety_or_governance")

    # Gate G2: Computational & Analytical (Layers 1-2)
    g2_blockers: list[str] = []
    sim_verified = bool(refs["baseline_simulation_run"] and refs["baseline_simulation_run"]["digest_valid"])
    if not (payload_dict["layer1_2_internal_verified"] or sim_verified):
        g2_blockers.append("layers_1_2_computational_verification_missing")

    # Gate G3: Internal Predictive Validation & Anti-Leakage (Layer 3)
    g3_blockers: list[str] = []
    split_unit = l3_in["split_unit"]
    if split_unit == "none":
        g3_blockers.append("layer3_split_strategy_undeclared")
    elif split_unit == "row_or_sample_only" and l3_in["repeated_measures_present"]:
        g3_blockers.append("anti_leakage_row_split_violation_with_repeated_measures")
    if not l3_in["preprocessing_fitted_on_training_only"]:
        g3_blockers.append("preprocessing_not_fitted_on_training_partition_only")
    if not l3_in["calibration_assessed"]:
        g3_blockers.append("layer3_calibration_not_assessed")
    if not l3_in["residual_and_failure_modes_documented"]:
        g3_blockers.append("layer3_residual_and_failure_modes_undocumented")
    if not l3_in["out_of_distribution_bounds_declared"]:
        g3_blockers.append("layer3_ood_applicability_bounds_undeclared")
    if refs["validation_run"]:
        vrun = refs["validation_run"]
        if vrun["run_status"] != "completed":
            g3_blockers.append(f"linked_validation_run_not_completed:{vrun['run_status']}")
        if vrun["leakage_overall_status"] == "blocked":
            g3_blockers.append("linked_validation_run_leakage_blocked")
        if vrun["model_version_id"] != refs["target_model_version"]["model_version_id"]:
            g3_blockers.append("linked_validation_run_model_version_mismatch")

    # Gate G4: Biological Concordance Beyond mRNA & External Independent Replication (Layer 4)
    g4_blockers: list[str] = []
    g4_warnings: list[str] = []

    if l3_in["synthetic_only_source"] or (refs["dataset"] and refs["dataset"]["source_type"] == "synthetic"):
        g4_blockers.append("synthetic_outputs_cannot_pass_layer4_external_biological_validation")
    if not l3_in["external_dataset_distinct_from_training"]:
        g4_blockers.append("external_dataset_not_distinct_from_training")

    assays = list(l4_in.get("protein_or_functional_assays") or [])
    concordant_orthogonal: list[dict[str, Any]] = []
    negative_readouts: list[dict[str, Any]] = []
    proxy_only_readouts: list[dict[str, Any]] = []
    context_mismatch_assays: list[str] = []

    for assay in assays:
        a_ctx = BiologicalContext(**assay["context"])
        rtype = assay["readout_type"]
        if a_ctx != target_ctx:
            context_mismatch_assays.append(assay["assay_id"])
            continue
        if rtype in NON_ORTHOGONAL_PROXY_TYPES:
            proxy_only_readouts.append(assay)
            continue
        is_negative = (
            assay["negative_or_contradictory"]
            or assay["observed_direction"] in {"unchanged", "mixed", "opposite"}
        )
        if is_negative:
            negative_readouts.append(assay)
        elif rtype in ORTHOGONAL_FUNCTIONAL_READOUT_TYPES and assay["sample_size"] >= 6:
            exp_dir = assay["expected_direction"]
            obs_dir = assay["observed_direction"]
            if exp_dir == obs_dir or (exp_dir == "stabilize" and obs_dir in {"increase", "decrease"}):
                concordant_orthogonal.append(assay)

    if context_mismatch_assays:
        g4_blockers.append(f"layer4_assay_context_mismatch:{','.join(sorted(context_mismatch_assays))}")
    if proxy_only_readouts and not concordant_orthogonal:
        g4_blockers.append("mrna_or_simulated_proxies_alone_insufficient_without_protein_or_functional_readout")
    if not concordant_orthogonal:
        g4_blockers.append("missing_concordant_orthogonal_protein_or_functional_confirmation")
    if negative_readouts:
        g4_warnings.append(f"negative_or_contradictory_layer4_readouts_present:{len(negative_readouts)}")
        if len(negative_readouts) >= len(concordant_orthogonal):
            g4_blockers.append("contradictory_or_null_external_evidence_prevents_g4_promotion")

    has_independent_assay = any(a["independent_cohort_or_lab"] for a in concordant_orthogonal)
    has_independent_ev = any(e.independent and e.context == target_ctx for e in evidence_records)
    if l4_in["independent_external_cohorts_count"] < 1 or l4_in["independent_labs_count"] < 1:
        g4_blockers.append("missing_independent_external_cohort_or_independent_lab_replication")
    elif not (has_independent_assay or has_independent_ev):
        g4_blockers.append("independent_replication_count_declared_without_independent_assay_or_evidence_record")

    if not l4_in["cross_species_or_platform_compatibility_assessed"]:
        g4_blockers.append("cross_species_or_platform_compatibility_unassessed")
    if not l4_in["subgroup_fairness_or_heterogeneity_assessed"]:
        g4_blockers.append("subgroup_fairness_or_heterogeneity_unassessed")

    # Evidence strength label per docs/229 section 5.1
    if negative_readouts and concordant_orthogonal and len(negative_readouts) >= len(concordant_orthogonal):
        evidence_strength = "contradictory"
    elif g4_blockers:
        evidence_strength = "weak_or_insufficient"
    elif (
        l4_in["independent_external_cohorts_count"] >= 2
        and len(concordant_orthogonal) >= 2
        and not negative_readouts
    ):
        evidence_strength = "strong_research_grade"
    else:
        evidence_strength = "moderate_research_grade"

    # Gate G5: Utility, safety & regulatory compliance — permanently blocked in research release
    g5_blockers = ["clinical_utility_ethics_and_regulatory_compliance_not_authorized_in_research_release"]
    if g5_in.get("clinical_certification_authorized"):
        g5_blockers.append("self_asserted_clinical_certification_rejected_anvisa_rdc_657_2022_required")

    gates = {
        "G0": {"name": "Scope", "status": "blocked" if g0_blockers else "passed", "blockers": g0_blockers},
        "G1": {"name": "Data Integrity", "status": "blocked" if g1_blockers else "passed", "blockers": g1_blockers},
        "G2": {"name": "Computational & Analytical (Layers 1-2)", "status": "blocked" if g2_blockers else "passed", "blockers": g2_blockers},
        "G3": {"name": "Internal Validation & Anti-Leakage (Layer 3)", "status": "blocked" if g3_blockers else "passed", "blockers": g3_blockers},
        "G4": {"name": "External Biological & Protein/Functional Replication (Layer 4)", "status": "blocked" if g4_blockers else "passed", "blockers": g4_blockers, "warnings": g4_warnings},
        "G5": {"name": "Utility, Safety & Regulatory Compliance", "status": "blocked", "blockers": g5_blockers},
    }

    all_g0_g4_passed = all(gates[g]["status"] == "passed" for g in ("G0", "G1", "G2", "G3", "G4"))
    calibration_gate = {
        "status": "exploratory_biological_concordance_met_research_only" if all_g0_g4_passed else "blocked",
        "g0_through_g4_passed": all_g0_g4_passed,
        "g5_status": "blocked",
        "clinical_use_authorized": False,
        "evidence_strength": evidence_strength,
        "regulatory_boundary": (
            "Research exploration only. Any future clinical or diagnostic deployment in Brazil would require "
            "formal SaMD evaluation/regularization under ANVISA RDC 657/2022 and ethics approval."
        ),
    }

    return {
        "gates": gates,
        "calibration_gate": calibration_gate,
        "evidence_strength": evidence_strength,
        "layer3_summary": {
            "split_unit": split_unit,
            "repeated_measures_present": l3_in["repeated_measures_present"],
            "preprocessing_fitted_on_training_only": l3_in["preprocessing_fitted_on_training_only"],
            "synthetic_only_source": l3_in["synthetic_only_source"],
            "linked_validation_run": refs["validation_run"],
            "status": gates["G3"]["status"],
        },
        "layer4_summary": {
            "total_submitted_assays": len(assays),
            "concordant_orthogonal_count": len(concordant_orthogonal),
            "mrna_or_simulated_proxy_only_count": len(proxy_only_readouts),
            "negative_or_contradictory_count": len(negative_readouts),
            "context_mismatch_assay_ids": sorted(context_mismatch_assays),
            "independent_external_cohorts_count": l4_in["independent_external_cohorts_count"],
            "independent_labs_count": l4_in["independent_labs_count"],
            "linked_transcriptomics_analyses": refs["transcriptomics_analyses"],
            "linked_multiomics_analyses": refs["multiomics_analyses"],
            "negative_or_contradictory_readouts_detail": negative_readouts,
            "status": gates["G4"]["status"],
        },
    }


def execute_validation_layers_3_4(
    db: Session,
    *,
    payload_dict: dict[str, Any],
    context_obj: BiologicalContext,
    evidence_records: list[EvidenceRecord],
    actor_id: str,
    request_id: str | None = None,
) -> dict[str, Any]:
    """Execute Etapa 14 Validation Layers 3-4 + G0-G5 adjudication and persist immutable Data Core run."""
    run_id = payload_dict.get("run_id") or new_id("VAL4")
    if db.get(BiologicalModuleRun, run_id) is not None:
        raise HTTPException(409, f"Biology module run_id already exists: {run_id}")

    refs = _evaluate_validation_links(db, payload_dict)
    gate_mv_id, code_digest = ensure_marco6_model_version(db, VALIDATION_LAYERS_MODULE_CODE)
    eval_out = _evaluate_layer3_and_layer4(
        payload_dict=payload_dict,
        target_ctx=context_obj,
        evidence_records=evidence_records,
        refs=refs,
    )

    model_ids = [gate_mv_id, refs["target_model_version"]["model_version_id"]]
    links, link_manifest_digest = _build_verified_run_links(
        run_id=run_id,
        model_version_ids=model_ids,
        model_relation="etapa14_validation_layers_3_4",
        evidence_links=refs["evidence_links"],
        context_meta={
            "module_code": VALIDATION_LAYERS_MODULE_CODE,
            "target_model_version_id": refs["target_model_version"]["model_version_id"],
            "validation_run_id": payload_dict.get("validation_run_id"),
            "intervention_run_id": payload_dict.get("intervention_run_id"),
        },
    )

    result_payload: dict[str, Any] = {
        "module_code": VALIDATION_LAYERS_MODULE_CODE,
        "module_version": "1.0.0",
        "milestone": "Marco 6 / Etapa 14",
        "subject_label": payload_dict["subject_label"],
        "objective": payload_dict["objective"],
        "intended_use": payload_dict["intended_use"],
        "clinical_use_authorized": False,
        "epistemological_status": (
            "externally_concordant_research_only"
            if eval_out["calibration_gate"]["g0_through_g4_passed"]
            else "validation_blocked_research_only"
        ),
        "target_model_version": refs["target_model_version"],
        "linked_datacore_artifacts": {
            "dataset": refs["dataset"],
            "intervention_run": refs["intervention_run"],
            "baseline_simulation_run": refs["baseline_simulation_run"],
            "validation_run": refs["validation_run"],
            "transcriptomics_analyses": refs["transcriptomics_analyses"],
            "multiomics_analyses": refs["multiomics_analyses"],
        },
        "layer_3_internal_validation": eval_out["layer3_summary"],
        "layer_4_external_biological_validation": eval_out["layer4_summary"],
        "promotion_gates": eval_out["gates"],
        "calibration_gate": eval_out["calibration_gate"],
        "evidence_strength": eval_out["evidence_strength"],
        "governance_and_fair": {
            "validator_model_version_id": gate_mv_id,
            "validator_code_digest": code_digest,
            "datacore_linkage": {
                "link_count": len(links),
                "link_manifest_digest": link_manifest_digest,
            },
            "fair_exports": {
                "prov_jsonld": f"/fair/interventions/runs/{run_id}/prov?format=jsonld",
                "prov_turtle": f"/fair/interventions/runs/{run_id}/prov?format=turtle",
                "ro_crate": f"/fair/interventions/runs/{run_id}/ro-crate",
            },
        },
    }

    row = append_run(
        db,
        module_code=VALIDATION_LAYERS_MODULE_CODE,
        module_version="1.0.0",
        input_payload=payload_dict,
        result_payload=result_payload,
        actor_id=actor_id,
        request_id=request_id,
        run_id=run_id,
        integration_release=INTEGRATION_RELEASE,
        extra_provenance={
            "milestone": "Marco 6 / Etapa 14",
            "target_model_version_id": refs["target_model_version"]["model_version_id"],
            "validator_model_version_id": gate_mv_id,
            "code_digest": code_digest,
            "link_manifest_digest": link_manifest_digest,
            "calibration_gate_status": eval_out["calibration_gate"]["status"],
            "data_minimization_note": (
                "biological_module_runs stores structured metrics/gate decisions only; raw subject rows are never persisted."
            ),
            "clinical_use_authorized": False,
        },
        links=links,
    )
    add_audit(
        db,
        action="validation.layers_3_4.evaluated",
        resource_type="biological_module_run",
        resource_id=row.run_id,
        reason=f"Etapa 14 Layers 3-4 & G0-G5 adjudicated ({eval_out['calibration_gate']['status']})",
        request_id=request_id,
        actor_id=actor_id,
        details={
            "target_model_version_id": refs["target_model_version"]["model_version_id"],
            "calibration_gate_status": eval_out["calibration_gate"]["status"],
            "evidence_strength": eval_out["evidence_strength"],
        },
    )
    db.commit()
    db.refresh(row)

    out = run_to_dict(row)
    out["digest_valid"] = verify_run(row)
    out["clinical_use_authorized"] = False
    return out


def list_marco6_runs(
    db: Session,
    *,
    module_code: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    """List persisted Marco 6 intervention hypothesis and validation Layer 3-4 runs."""
    if module_code and module_code not in MARCO6_MODULE_CODES:
        raise HTTPException(404, f"Unknown Marco 6 module_code: {module_code}")
    rows = list_runs(db, module_code=module_code, limit=200)
    filtered = [r for r in rows if r.module_code in MARCO6_MODULE_CODES][:limit]
    return {
        "total": len(filtered),
        "limit": limit,
        "module_code": module_code,
        "clinical_use_authorized": False,
        "items": [run_to_dict(row) for row in filtered],
    }


def get_marco6_run_detail(db: Session, *, run_id: str) -> dict[str, Any]:
    """Fetch one persisted Marco 6 run and verify its canonical SHA-256 digest."""
    row = get_run(db, run_id)
    if row is None or row.module_code not in MARCO6_MODULE_CODES:
        raise HTTPException(404, "Marco 6 intervention/validation run not found")
    data = run_to_dict(row)
    data["digest_valid"] = verify_run(row)
    data["clinical_use_authorized"] = False
    return data


def get_marco6_run_lineage(db: Session, *, run_id: str) -> dict[str, Any]:
    """Inspect Data Core semantic links and manifest digest for a Marco 6 run."""
    row = get_run(db, run_id)
    if row is None or row.module_code not in MARCO6_MODULE_CODES:
        raise HTTPException(404, "Marco 6 intervention/validation run not found")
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
    expected = (row.provenance_json or {}).get("link_manifest_digest")
    return {
        "run_id": row.run_id,
        "module_code": row.module_code,
        "link_count": len(serialized),
        "link_manifest_digest": recomputed,
        "linkage_manifest_valid": bool(expected and recomputed == expected),
        "links": serialized,
        "clinical_use_authorized": False,
    }


__all__ = [
    "DOMAIN_STATE_AXES",
    "MARCO6_MODULE_CODES",
    "execute_intervention_hypothesis",
    "execute_validation_layers_3_4",
    "get_marco6_run_detail",
    "get_marco6_run_lineage",
    "list_marco6_runs",
]
