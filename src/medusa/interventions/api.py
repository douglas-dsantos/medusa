"""Marco 6 FastAPI routers for Intervention Hypotheses (Etapa 13), Validation Layers 3-4 (Etapa 14), and FAIR exports."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Header, Query, Response
from sqlalchemy.orm import Session

from medusa.database import get_session
from medusa.interventions.catalog import (
    FOUR_VALIDATION_LAYERS,
    INTEGRATION_RELEASE,
    INTERVENTION_MODALITY_SPECS,
    INTERVENTION_SAFETY_RISK_DOMAINS,
    PROMOTION_GATE_SPECS,
)
from medusa.interventions.contracts import InterventionHypothesisRunIn, ValidationLayers34RunIn
from medusa.interventions.engine import (
    execute_intervention_hypothesis,
    execute_validation_layers_3_4,
    get_marco6_run_detail,
    get_marco6_run_lineage,
    list_marco6_runs,
)
from medusa.interventions.fair import build_marco6_run_prov_graph, build_marco6_run_ro_crate
from medusa.security import Actor, require_roles

router = APIRouter(prefix="/biology", tags=["biology-interventions-validation"])
fair_router = APIRouter(prefix="/fair", tags=["fair"])


@router.get("/interventions/catalog")
def get_interventions_and_validation_catalog(
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    return {
        "milestone": "Marco 6",
        "integration_release": INTEGRATION_RELEASE,
        "clinical_use_authorized": False,
        "therapeutic_recommendation_authorized": False,
        "rejuvenation_claim_authorized": False,
        "modalities": [
            {
                "modality_code": spec.modality_code,
                "title": spec.title,
                "description": spec.description,
                "primary_mechanism_codes": list(spec.primary_mechanism_codes),
                "mandatory_risk_codes": list(spec.mandatory_risk_codes),
                "expected_pleiotropy_axes": list(spec.expected_pleiotropy_axes),
                "required_orthogonal_readouts": list(spec.required_orthogonal_readouts),
                "known_negative_evidence_warnings": list(spec.known_negative_evidence_warnings),
            }
            for spec in INTERVENTION_MODALITY_SPECS
        ],
        "safety_risk_domains": [
            {
                "risk_code": r.risk_code,
                "title": r.title,
                "description": r.description,
                "default_mandatory": r.default_mandatory,
            }
            for r in INTERVENTION_SAFETY_RISK_DOMAINS
        ],
        "validation_layers": list(FOUR_VALIDATION_LAYERS),
        "promotion_gates": list(PROMOTION_GATE_SPECS),
    }


@router.post("/interventions/hypotheses/run", status_code=201)
def run_intervention_hypothesis(
    payload: InterventionHypothesisRunIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    return execute_intervention_hypothesis(
        db,
        payload_dict=payload.model_dump(mode="json"),
        context_obj=payload.context.to_domain(),
        evidence_records=[item.to_domain() for item in payload.evidence_records],
        actor_id=actor.username,
        request_id=x_request_id,
    )


@router.post("/validation-layers/evaluate", status_code=201)
def evaluate_validation_layers_3_4_endpoint(
    payload: ValidationLayers34RunIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    return execute_validation_layers_3_4(
        db,
        payload_dict=payload.model_dump(mode="json"),
        context_obj=payload.layer4_external_biological.target_context.to_domain(),
        evidence_records=[item.to_domain() for item in payload.evidence_records],
        actor_id=actor.username,
        request_id=x_request_id,
    )


@router.get("/interventions/runs")
def read_marco6_runs(
    module_code: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    return list_marco6_runs(db, module_code=module_code, limit=limit)


@router.get("/interventions/runs/{run_id}")
def read_marco6_run(
    run_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    return get_marco6_run_detail(db, run_id=run_id)


@router.get("/interventions/runs/{run_id}/lineage")
def read_marco6_run_lineage(
    run_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    return get_marco6_run_lineage(db, run_id=run_id)


@fair_router.get("/interventions/runs/{run_id}/prov")
def read_marco6_run_prov(
    run_id: str,
    format: Literal["jsonld", "turtle"] = Query(default="jsonld"),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    bundle = build_marco6_run_prov_graph(db, run_id)
    if format == "turtle":
        return Response(content=bundle["prov_turtle"], media_type="text/turtle; charset=utf-8")
    return {
        "run_id": bundle["run_id"],
        "module_code": bundle["module_code"],
        "stage": bundle["stage"],
        "clinical_use_authorized": False,
        "counts": bundle["counts"],
        "prov_jsonld_sha256": bundle["prov_jsonld_sha256"],
        "prov_turtle_sha256": bundle["prov_turtle_sha256"],
        "prov_jsonld": bundle["prov_jsonld"],
    }


@fair_router.get("/interventions/runs/{run_id}/ro-crate")
def read_marco6_run_ro_crate(
    run_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    return build_marco6_run_ro_crate(db, run_id)

