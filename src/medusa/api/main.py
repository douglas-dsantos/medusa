from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import os
import math
import shutil
import time
import threading
import platform
import sys
from importlib.metadata import PackageNotFoundError, version as package_version
from collections import defaultdict, deque
from pathlib import Path
from typing import Any
from datetime import datetime, timedelta, timezone
from fastapi import Body, Depends, FastAPI, Header, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import select, func, text, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from medusa.database import get_session
from medusa.config import settings
from medusa.auth_schemas import LoginRequest
from medusa.security import Actor, create_access_token, require_roles, verify_password
from medusa.domain.r_reference_status import collect_r_reference_checks
from medusa.domain.models import (
    BiologicalCapacityAssessment, BiologicalRetentionSimulation,
    BiologicalDataContract, BiologicalDataClassification, BiologicalGovernanceAssessment, BiologicalKnowledgeGraphAssessment,
    BiologicalMechanismMapSnapshot, BiologicalMechanisticHypothesisCandidate,
    BiologicalEvidenceContext, BiologicalContextStratificationAssessment,
    BiologicalContextOntologyMapping, BiologicalContextOntologyMappingReview,
    BiologicalCohortFlowRecord, BiologicalCohortComparabilityAssessment,
    BiologicalOntologyReleaseRecord, BiologicalContextOntologyReleaseUse,
    BiologicalCohortStageDetail, BiologicalCohortVisitMissingness,
    BiologicalStudyQualityAssessment,
    BiologicalStudyAppraisal, BiologicalStudyAppraisalComparison, BiologicalStudyAppraisalSensitivity,
    BiologicalEvidenceResult, BiologicalEvidenceResultAppraisalLink, BiologicalEvidenceSynthesisReadiness,
    BiologicalEvidenceSynthesisProtocolVersion, BiologicalEvidenceSynthesisProtocolAmendment,
    BiologicalEvidenceSynthesisAnalysisPlan, BiologicalEvidenceSynthesisProtocolSelection,
    BiologicalEvidenceSynthesisProtocolSelectionSnapshot, BiologicalEvidenceSynthesisPreflightPackage, BiologicalEvidenceSynthesisExecution, BiologicalEvidenceSynthesisEligibilityReview, BiologicalEvidenceSynthesisSimulationBenchmark, BiologicalEvidenceSynthesisRobustnessBenchmark, BiologicalEvidenceSynthesisDependenceInferenceBenchmark, BiologicalEvidenceSynthesisMultilevelInferenceBenchmark, BiologicalEvidenceSynthesisVarianceComponentBenchmark, BiologicalEvidenceSynthesisProfileLikelihoodBenchmark,
    AuditEvent, BiologicalDomainModel, Dataset, Measurement, MeasurementMethod,
    ModelVersion, ResearchSubject, VariableDefinition, MechanismModel, ResearchStudy, EvidenceSource, EvidenceClaim, ModelRun, UserAccount, ValidationProtocol, ValidationRun, IntelligenceReport, StudyVisit, MissingnessRecord, MechanisticModelRecord, MechanisticRunRecord, BiologicalNetworkNode, BiologicalNetworkEdge,
    BiologicalNetwork, BiologicalNetworkVersion, BiologicalNetworkEvidence,
    BiologicalNetworkEvidenceReview, BiologicalNetworkImportBatch,
    BiologicalNetworkImportLicenseReview, BiologicalNetworkImportMapping, BiologicalNetworkImportMappingReview,
    BiologicalNetworkImportPromotion, BiologicalNetworkProvenanceLineage,
    BiologicalNetworkImportQualityReport, BiologicalNetworkPromotionReadinessEvaluation,
    BiologicalNetworkPromotionExecutionPlan, BiologicalNetworkPromotionExecutionEvent,
    BiologicalNetworkPromotionExecutionIdempotency, BiologicalNetworkPromotionExecutionLease,
    BiologicalOperationalCheck, BiologicalOperationalSLOPolicy, BiologicalBackupPolicy,
    BiologicalBackupRun, BiologicalAlertOutbox,
    BiologicalIdentifierNamespace, BiologicalEntityIdentifier, BiologicalTaxon,
    BiologicalEntitySynonym, BiologicalEntitySynonymReview, BiologicalIdentifierValidation,
    BiologicalExternalReferenceFetch, BiologicalExternalStagingBridge, BiologicalExternalStagingWorkflow,
)
from medusa.domain.schemas import (
    DatasetCreate, MeasurementCreate, MethodCreate, ModelVersionCreate,
    SubjectCreate, VariableCreate, StudyCreate, EvidenceSourceCreate,
    EvidenceClaimCreate, ModelRunCreate, ModelRunStart, ModelRunComplete, ModelRunFail, ValidationProtocolCreate, ValidationEvaluate, IntelligenceRunCreate,
    StudyVisitCreate, StudyVisitStatusUpdate, MissingnessRecordCreate, BiologicalNetworkNodeCreate, BiologicalNetworkEdgeCreate, BiologicalNetworkCreate,
    BiologicalNetworkVersionCreate, BiologicalNetworkEvidenceCreate,
    BiologicalNetworkEvidenceReviewCreate, BiologicalNetworkImportBatchCreate,
    BiologicalNetworkImportLicenseReviewCreate, BiologicalNetworkImportMappingCreate, BiologicalNetworkImportMappingReviewCreate,
    BiologicalNetworkImportPromotionCreate,
    BiologicalIdentifierNamespaceCreate, BiologicalEntityIdentifierCreate,
    BiologicalTaxonCreate, BiologicalEntitySynonymCreate,
    BiologicalEntitySynonymReviewCreate, BiologicalIdentifierValidationCreate,
    ExternalReferenceLookupCreate, ExternalSnapshotStagingBridgeCreate, ExternalSnapshotWorkflowCreate,
    CuratorWorkspaceReviewCreate, BatchQualityReportCreate, PromotionReadinessCreate,
    PromotionExecutionPlanCreate, PromotionExecutionCreate, PromotionExecutionReconcileCreate,
    BiologicalDataContractCreate, BiologicalDataClassificationCreate,
    BiologicalMechanismMapSnapshotCreate, BiologicalMechanisticHypothesisCandidateCreate,
    BiologicalEvidenceContextCreate, BiologicalContextStratificationCreate,
    BiologicalContextOntologyMappingCreate, BiologicalContextOntologyMappingReviewCreate,
    BiologicalCohortFlowCreate, BiologicalCohortComparabilityCreate,
    BiologicalOntologyReleaseCreate, BiologicalOntologyMappingReleaseUseCreate,
    BiologicalCohortStageDetailCreate, BiologicalCohortVisitMissingnessCreate,
    BiologicalStudyQualityAssessmentCreate,
    BiologicalStudyAppraisalCreate, BiologicalStudyAppraisalComparisonCreate, BiologicalStudyAppraisalSensitivityCreate,
    BiologicalEvidenceResultCreate, BiologicalEvidenceResultAppraisalLinkCreate, BiologicalEvidenceSynthesisReadinessCreate,
    BiologicalEvidenceSynthesisProtocolVersionCreate, BiologicalEvidenceSynthesisAnalysisPlanCreate,
    BiologicalEvidenceSynthesisProtocolSelectionCreate,
)
from medusa.domain.services import add_audit, new_id
from medusa.domain.evidence_synthesis import result_content, synthesis_readiness_payload
from medusa.domain.synthesis_preflight import build_preflight
from medusa.domain.synthesis_robustness import (
    ROBUSTNESS_METHOD_VERSION, run_robustness_benchmark, run_gls_reference_crosscheck,
)
from medusa.domain.synthesis_dependence_inference import (
    DEPENDENCE_INFERENCE_METHOD_VERSION, run_dependence_inference_benchmark,
    run_cr0_reference_crosscheck,
)
from medusa.domain.synthesis_multilevel_inference import (
    MULTILEVEL_METHOD_VERSION, run_multilevel_inference_benchmark,
    run_multilevel_cr2_matrix_reference, software_versions as multilevel_software_versions,
)
from medusa.domain.synthesis_variance_components import (
    METHOD_VERSION as VARIANCE_COMPONENT_METHOD_VERSION,
    run_benchmark as run_variance_component_benchmark,
    run_reml_dense_reference_fixture,
    software_versions as variance_component_software_versions,
    validate_config as validate_variance_component_config,
    run_reml_estimation_reference_fixture,
)
from medusa.domain.synthesis_profile_likelihood import (
    METHOD_VERSION as PROFILE_LIKELIHOOD_METHOD_VERSION,
    run_profile_likelihood_fixture,
    software_versions as profile_likelihood_software_versions,
    validate_config as validate_profile_likelihood_config,
)
from medusa.domain.synthesis_execution import execute_descriptive, EXECUTION_METHOD, EXECUTION_METHOD_VERSION
from medusa.domain.synthesis_eligibility import validate_and_assess
from medusa.domain.synthesis_simulation import (
    run_monte_carlo_benchmark, run_reference_cross_validation, SIMULATION_METHOD_VERSION,
)
from medusa.domain.synthesis_meta_analysis import (
    execute_inverse_variance, METHOD_COMMON, METHOD_RANDOM_DL, METHOD_RANDOM_REML, METHOD_RANDOM_PM,
    METHOD_VERSION as META_ANALYSIS_METHOD_VERSION,
)
from medusa.domain.appraisal import (
    list_profiles as list_study_appraisal_profiles, get_profile as get_study_appraisal_profile,
    validate_profile_domains, compare_appraisals_payloads, sensitivity_payload as build_appraisal_sensitivity_payload,
)
from medusa.external.adapters import fetch_external_record, validate_query, canonical_json, sha256_hex
from medusa.domain.services import (
    create_dataset, create_measurement, create_method, create_model_version,
    create_subject, create_variable, measurement_to_dict, create_study_visit, update_study_visit,
    visit_to_dict, create_missingness_record, missingness_to_dict,
)
from medusa.domain.research_services import (
    create_study, create_evidence_source, create_evidence_claim, create_model_run,
    start_model_run, complete_model_run, fail_model_run, model_run_to_dict,
)
from medusa.validation.services import (
    create_validation_protocol, evaluate_validation_run, validation_protocol_to_dict, validation_run_to_dict,
)
from medusa.intelligence.services import create_intelligence_report, intelligence_report_to_dict
from medusa.intelligence.registry import get_engine_registry
from medusa.mechanistic.schemas import MechanisticModelCreate, MechanisticRunCreate
from medusa.mechanistic.sbml import export_sbml, import_sbml
from medusa.mechanistic.cellml import export_cellml, import_cellml
from medusa.mechanistic.services import (
    create_mechanistic_model, create_mechanistic_run,
    mechanistic_model_to_dict, mechanistic_run_to_dict,
)

app = FastAPI(
    title="MEDUSA Research Data Core and Biological Intelligence",
    version="4.63.0",
    description=(
        "Research-only biological data and network governance foundation. Synthetic-first; "
        "public reference records require source-terms review and controlled ingestion. "
        "Not validated for clinical decision-making."
    ),
)

_default_cors_origins = [
    "http://127.0.0.1:5173",
    "http://localhost:5173",
    "http://127.0.0.1:4173",
    "http://localhost:4173",
]
_cors_env = os.getenv("MEDUSA_CORS_ORIGINS")
_cors_origins = [origin.strip() for origin in _cors_env.split(",") if origin.strip()] if _cors_env else _default_cors_origins
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
)

# Process-local HTTP telemetry. For multi-worker deployments, scrape each worker
# directly or aggregate at the Prometheus layer; these observations are not durable.
_HTTP_METRICS_LOCK = threading.Lock()
_HTTP_REQUEST_COUNTS: dict[tuple[str, str, int], int] = defaultdict(int)
_HTTP_DURATIONS: dict[tuple[str, str], deque[float]] = defaultdict(lambda: deque(maxlen=2048))
_HTTP_DURATION_TOTAL: dict[tuple[str, str], float] = defaultdict(float)
_HTTP_DURATION_COUNT: dict[tuple[str, str], int] = defaultdict(int)


@app.middleware("http")
async def _collect_http_performance(request, call_next):
    started = time.perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        return response
    finally:
        path = request.url.path
        if path != "/operations/metrics/prometheus":
            route = request.scope.get("route")
            route_template = getattr(route, "path", None) or "unmatched"
            method = request.method if request.method in {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"} else "OTHER"
            duration = max(0.0, time.perf_counter() - started)
            key = (method, route_template)
            with _HTTP_METRICS_LOCK:
                _HTTP_REQUEST_COUNTS[(method, route_template, int(status_code))] += 1
                _HTTP_DURATIONS[key].append(duration)
                _HTTP_DURATION_TOTAL[key] += duration
                _HTTP_DURATION_COUNT[key] += 1


def _request_metric_snapshot() -> dict[str, Any]:
    with _HTTP_METRICS_LOCK:
        counts = dict(_HTTP_REQUEST_COUNTS)
        durations = {key: list(values) for key, values in _HTTP_DURATIONS.items()}
        totals = dict(_HTTP_DURATION_TOTAL)
        samples = dict(_HTTP_DURATION_COUNT)
    routes: list[dict[str, Any]] = []
    for (method, route), values in sorted(durations.items()):
        ordered = sorted(values)
        def percentile(q: float) -> float | None:
            if not ordered:
                return None
            return ordered[min(len(ordered) - 1, max(0, int(math.ceil(q * len(ordered))) - 1))]
        routes.append({
            "method": method, "route": route,
            "request_count_process_lifetime": samples.get((method, route), 0),
            "recent_sample_count": len(values),
            "recent_p50_seconds": percentile(0.50),
            "recent_p95_seconds": percentile(0.95),
            "process_lifetime_average_seconds": (totals.get((method, route), 0.0) / samples[(method, route)]) if samples.get((method, route), 0) else None,
        })
    return {"scope": "process_local", "requests_by_method_route_status": [
        {"method": k[0], "route": k[1], "status_code": k[2], "count": v}
        for k, v in sorted(counts.items())
    ], "routes": routes,
      "note": "In-memory process-local HTTP telemetry. It resets on restart and is not shared across workers; scrape each worker or aggregate upstream."}


def _request_id(x_request_id: str | None) -> str | None:
    return x_request_id[:160] if x_request_id else None


@app.post("/auth/token", tags=["security"])
def login(payload: LoginRequest, db: Session = Depends(get_session)):
    account = db.get(UserAccount, payload.username)
    if account is None or not account.is_active or not verify_password(payload.password, account.password_hash):
        raise HTTPException(401, "Invalid username or password", headers={"WWW-Authenticate": "Bearer"})
    from datetime import datetime, timezone
    account.last_login_at = datetime.now(timezone.utc)
    add_audit(
        db, action="auth.login_succeeded", resource_type="user_account",
        resource_id=account.username, reason="User authenticated",
        actor_id=account.username, details={"role": account.role},
    )
    db.commit()
    return {
        "access_token": create_access_token(account.username, account.role),
        "token_type": "bearer",
        "expires_in": settings.access_token_minutes * 60,
        "role": account.role,
    }


@app.get("/auth/me", tags=["security"])
def who_am_i(actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    return {"username": actor.username, "role": actor.role}


@app.get("/", tags=["system"])
def healthcheck():
    return {
        "project": "MEDUSA",
        "version": "4.63.0",
        "integration_release": "4.104.0-RI15",
        "alembic_head": "0044_multiomics_bioinformatics_registry",
        "component": "synthesis-eligibility-adjudication",
        "status": "research-prototype",
        "clinical_use": False,
    }


@app.get("/domains", tags=["atlas"])
def list_domains(db: Session = Depends(get_session), actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    records = db.scalars(select(BiologicalDomainModel).order_by(BiologicalDomainModel.domain_id)).all()
    return [
        {
            "id": x.domain_id,
            "name": x.name,
            "category": x.category,
            "description": x.description,
        }
        for x in records
    ]


@app.get("/domains/{domain_id}", tags=["atlas"])
def read_domain(domain_id: str, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    record = db.get(BiologicalDomainModel, domain_id)
    if record is None:
        raise HTTPException(404, "Biological domain not found")
    return {
        "id": record.domain_id,
        "name": record.name,
        "category": record.category,
        "description": record.description,
    }


@app.post("/datasets", status_code=201, tags=["registry"])
def register_dataset(
    payload: DatasetCreate,
    x_request_id: str | None = Header(default=None),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    record = create_dataset(db, payload, actor_id=actor.username, request_id=_request_id(x_request_id))
    return {"dataset_id": record.dataset_id, "status": record.access_status}


@app.get("/datasets", tags=["registry"])
def list_datasets(
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    records = db.scalars(select(Dataset).order_by(Dataset.created_at.desc()).limit(limit)).all()
    return {
        "total_returned": len(records),
        "items": [
            {
                "dataset_id": x.dataset_id,
                "name": x.name,
                "version": x.version,
                "source_type": x.source_type,
                "access_status": x.access_status,
                "created_at": x.created_at.isoformat(),
            }
            for x in records
        ],
    }


@app.post("/subjects", status_code=201, tags=["registry"])
def register_subject(
    payload: SubjectCreate,
    x_request_id: str | None = Header(default=None),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    record = create_subject(db, payload, actor_id=actor.username, request_id=_request_id(x_request_id))
    return {"subject_id": record.subject_id, "dataset_id": record.dataset_id}


@app.post("/methods", status_code=201, tags=["registry"])
def register_method(
    payload: MethodCreate,
    x_request_id: str | None = Header(default=None),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    record = create_method(db, payload, actor_id=actor.username, request_id=_request_id(x_request_id))
    return {"method_id": record.method_id, "method_version": record.method_version}


@app.post("/variables", status_code=201, tags=["registry"])
def register_variable(
    payload: VariableCreate,
    x_request_id: str | None = Header(default=None),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    record = create_variable(db, payload, actor_id=actor.username, request_id=_request_id(x_request_id))
    return {
        "variable_code": record.variable_code,
        "domain_id": record.domain_id,
        "canonical_unit": record.canonical_unit,
    }


@app.get("/variables", tags=["registry"])
def list_variables(
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    records = db.scalars(
        select(VariableDefinition).order_by(VariableDefinition.variable_code).limit(limit)
    ).all()
    return {
        "total_returned": len(records),
        "items": [
            {
                "variable_code": x.variable_code,
                "domain_id": x.domain_id,
                "display_name": x.display_name,
                "canonical_unit": x.canonical_unit,
                "allowed_units": x.allowed_units,
                "context_of_use": x.context_of_use,
                "ontology_system": x.ontology_system,
                "ontology_code": x.ontology_code,
                "biological_scale": x.biological_scale,
                "value_type": x.value_type,
                "measurement_kind": x.measurement_kind,
                "temporal_context": x.temporal_context,
                "unit_dimension": x.unit_dimension,
                "is_demo_only": x.is_demo_only,
            }
            for x in records
        ],
    }


@app.post("/model-versions", status_code=201, tags=["models"])
def register_model_version(
    payload: ModelVersionCreate,
    x_request_id: str | None = Header(default=None),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    record = create_model_version(db, payload, actor_id=actor.username, request_id=_request_id(x_request_id))
    return {
        "model_version_id": record.model_version_id,
        "validation_status": record.validation_status,
    }


@app.post("/measurements", status_code=201, tags=["data"])
def register_measurement(
    payload: MeasurementCreate,
    x_request_id: str | None = Header(default=None),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    record = create_measurement(db, payload, actor_id=actor.username, request_id=_request_id(x_request_id))
    return {"status": "registered", "record": measurement_to_dict(db, record)}


@app.post("/visits", status_code=201, tags=["longitudinal-registry"])
def register_study_visit(
    payload: StudyVisitCreate,
    x_request_id: str | None = Header(default=None),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    record = create_study_visit(db, payload, actor_id=actor.username, request_id=_request_id(x_request_id))
    return {"status": "registered", "visit": visit_to_dict(record)}


@app.get("/visits", tags=["longitudinal-registry"])
def list_study_visits(
    subject_id: str | None = None,
    dataset_id: str | None = None,
    visit_status: str | None = Query(default=None, pattern="^(planned|completed|missed|cancelled|unknown)$"),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    stmt = select(StudyVisit).order_by(StudyVisit.planned_at).limit(limit)
    if subject_id:
        stmt = stmt.where(StudyVisit.subject_id == subject_id)
    if dataset_id:
        stmt = stmt.where(StudyVisit.dataset_id == dataset_id)
    if visit_status:
        stmt = stmt.where(StudyVisit.visit_status == visit_status)
    records = db.scalars(stmt).all()
    return {"total_returned": len(records), "items": [visit_to_dict(x) for x in records]}


@app.get("/visits/{visit_id}", tags=["longitudinal-registry"])
def read_study_visit(
    visit_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    record = db.get(StudyVisit, visit_id)
    if record is None:
        raise HTTPException(404, "Study visit not found")
    return visit_to_dict(record)


@app.patch("/visits/{visit_id}/status", tags=["longitudinal-registry"])
def change_study_visit_status(
    visit_id: str,
    payload: StudyVisitStatusUpdate,
    x_request_id: str | None = Header(default=None),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    record = update_study_visit(db, visit_id, payload, actor_id=actor.username, request_id=_request_id(x_request_id))
    return {"status": "updated", "visit": visit_to_dict(record)}


@app.post("/missingness-records", status_code=201, tags=["longitudinal-registry"])
def register_missingness_record(
    payload: MissingnessRecordCreate,
    x_request_id: str | None = Header(default=None),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    record = create_missingness_record(db, payload, actor_id=actor.username, request_id=_request_id(x_request_id))
    return {"status": "registered", "missingness": missingness_to_dict(record)}


@app.get("/missingness-records", tags=["longitudinal-registry"])
def list_missingness_records(
    visit_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    stmt = select(MissingnessRecord).order_by(MissingnessRecord.recorded_at.desc()).limit(limit)
    if visit_id:
        stmt = stmt.where(MissingnessRecord.visit_id == visit_id)
    records = db.scalars(stmt).all()
    return {"total_returned": len(records), "items": [missingness_to_dict(x) for x in records]}


@app.get("/measurements", tags=["data"])
def list_measurements(
    subject_id: str | None = None,
    domain_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    stmt = select(Measurement).order_by(Measurement.observed_at.desc()).limit(limit)
    if subject_id:
        stmt = stmt.where(Measurement.subject_id == subject_id)
    if domain_id:
        stmt = stmt.where(Measurement.domain_id == domain_id)
    records = db.scalars(stmt).all()
    return {
        "total_returned": len(records),
        "items": [measurement_to_dict(db, x) for x in records],
    }


@app.get("/measurements/{measurement_id}", tags=["data"])
def read_measurement(measurement_id: str, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    record = db.get(Measurement, measurement_id)
    if record is None:
        raise HTTPException(404, "Measurement not found")
    return measurement_to_dict(db, record)


@app.get("/mechanisms", tags=["scientific-registry"])
def list_mechanisms(
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    rows = db.scalars(select(MechanismModel).order_by(MechanismModel.mechanism_code)).all()
    return [{"mechanism_code": x.mechanism_code, "name": x.name, "description": x.description,
             "taxonomy_reference": x.taxonomy_reference, "taxonomy_version": x.taxonomy_version} for x in rows]


@app.post("/studies", status_code=201, tags=["research-registry"])
def register_study(
    payload: StudyCreate,
    x_request_id: str | None = Header(default=None),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    record = create_study(db, payload, actor_id=actor.username, request_id=_request_id(x_request_id))
    return {"study_id": record.study_id, "study_status": record.study_status}


@app.get("/studies", tags=["research-registry"])
def list_studies(
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    rows = db.scalars(select(ResearchStudy).order_by(ResearchStudy.created_at.desc()).limit(limit)).all()
    return {"total_returned": len(rows), "items": [{
        "study_id": x.study_id, "title": x.title, "study_type": x.study_type,
        "study_status": x.study_status, "species": x.species, "protocol_version": x.protocol_version,
        "ethics_status": x.ethics_status, "dataset_id": x.dataset_id,
    } for x in rows]}


@app.post("/evidence-sources", status_code=201, tags=["evidence-registry"])
def register_evidence_source(
    payload: EvidenceSourceCreate,
    x_request_id: str | None = Header(default=None),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("curator", "admin")),
):
    record = create_evidence_source(db, payload, actor_id=actor.username, request_id=_request_id(x_request_id))
    return {"source_id": record.source_id}


@app.get("/evidence-sources", tags=["evidence-registry"])
def list_evidence_sources(
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    rows = db.scalars(select(EvidenceSource).order_by(EvidenceSource.created_at.desc()).limit(limit)).all()
    return {"total_returned": len(rows), "items": [{
        "source_id": x.source_id, "source_type": x.source_type, "title": x.title,
        "authors": x.authors, "publication_year": x.publication_year,
        "doi": x.doi, "pmid": x.pmid, "isbn": x.isbn, "url": x.url,
    } for x in rows]}


@app.post("/evidence-claims", status_code=201, tags=["evidence-registry"])
def register_evidence_claim(
    payload: EvidenceClaimCreate,
    x_request_id: str | None = Header(default=None),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    record = create_evidence_claim(db, payload, actor_id=actor.username, actor_role=actor.role,
                                   request_id=_request_id(x_request_id))
    return {"claim_id": record.claim_id, "claim_status": record.claim_status,
            "evidence_level": record.evidence_level}


@app.get("/evidence-claims", tags=["evidence-registry"])
def list_evidence_claims(
    mechanism_code: str | None = None,
    domain_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    stmt = select(EvidenceClaim).order_by(EvidenceClaim.created_at.desc()).limit(limit)
    if mechanism_code:
        stmt = stmt.where(EvidenceClaim.mechanism_code == mechanism_code)
    if domain_id:
        stmt = stmt.where(EvidenceClaim.domain_id == domain_id)
    rows = db.scalars(stmt).all()
    return {"total_returned": len(rows), "items": [{
        "claim_id": x.claim_id, "statement": x.statement, "claim_type": x.claim_type,
        "evidence_level": x.evidence_level, "claim_status": x.claim_status,
        "source_id": x.source_id, "supersedes_claim_id": x.supersedes_claim_id,
        "study_id": x.study_id, "mechanism_code": x.mechanism_code, "domain_id": x.domain_id,
        "species": x.species, "tissue_or_context": x.tissue_or_context,
        "outcome": x.outcome, "limitations": x.limitations,
    } for x in rows]}


@app.post("/model-runs", status_code=201, tags=["model-reproducibility"])
def register_model_run(
    payload: ModelRunCreate,
    x_request_id: str | None = Header(default=None),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    record = create_model_run(db, payload, actor_id=actor.username, request_id=_request_id(x_request_id))
    return model_run_to_dict(db, record)


@app.post("/model-runs/{run_id}/start", tags=["model-reproducibility"])
def start_run(
    run_id: str,
    payload: ModelRunStart,
    x_request_id: str | None = Header(default=None),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "admin")),
):
    record = start_model_run(db, run_id, actor_id=actor.username, request_id=_request_id(x_request_id))
    return model_run_to_dict(db, record)


@app.post("/model-runs/{run_id}/complete", tags=["model-reproducibility"])
def complete_run(
    run_id: str,
    payload: ModelRunComplete,
    x_request_id: str | None = Header(default=None),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "admin")),
):
    record = complete_model_run(db, run_id, payload, actor_id=actor.username, request_id=_request_id(x_request_id))
    return model_run_to_dict(db, record)


@app.post("/model-runs/{run_id}/fail", tags=["model-reproducibility"])
def fail_run(
    run_id: str,
    payload: ModelRunFail,
    x_request_id: str | None = Header(default=None),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "admin")),
):
    record = fail_model_run(db, run_id, payload, actor_id=actor.username, request_id=_request_id(x_request_id))
    return model_run_to_dict(db, record)


@app.get("/model-runs", tags=["model-reproducibility"])
def list_model_runs(
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    rows = db.scalars(select(ModelRun).order_by(ModelRun.created_at.desc()).limit(limit)).all()
    return {"total_returned": len(rows), "items": [model_run_to_dict(db, x) for x in rows]}


@app.get("/model-runs/{run_id}", tags=["model-reproducibility"])
def read_model_run(
    run_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    record = db.get(ModelRun, run_id)
    if record is None:
        raise HTTPException(404, "Model run not found")
    return model_run_to_dict(db, record)


@app.post("/validation-protocols", status_code=201, tags=["validation-lab"])
def register_validation_protocol(
    payload: ValidationProtocolCreate,
    x_request_id: str | None = Header(default=None),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    record = create_validation_protocol(
        db, payload, actor_id=actor.username, request_id=_request_id(x_request_id)
    )
    return validation_protocol_to_dict(record)


@app.get("/validation-protocols", tags=["validation-lab"])
def list_validation_protocols(
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    rows = db.scalars(
        select(ValidationProtocol).order_by(ValidationProtocol.created_at.desc()).limit(limit)
    ).all()
    return {"total_returned": len(rows), "items": [validation_protocol_to_dict(x) for x in rows]}


@app.post("/validation-protocols/{protocol_id}/evaluate", status_code=201, tags=["validation-lab"])
def evaluate_protocol(
    protocol_id: str,
    payload: ValidationEvaluate,
    x_request_id: str | None = Header(default=None),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "admin")),
):
    record = evaluate_validation_run(
        db, protocol_id, payload, actor_id=actor.username, request_id=_request_id(x_request_id)
    )
    return validation_run_to_dict(record)


@app.get("/validation-runs", tags=["validation-lab"])
def list_validation_runs(
    protocol_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    stmt = select(ValidationRun).order_by(ValidationRun.created_at.desc()).limit(limit)
    if protocol_id:
        stmt = stmt.where(ValidationRun.protocol_id == protocol_id)
    rows = db.scalars(stmt).all()
    return {"total_returned": len(rows), "items": [validation_run_to_dict(x) for x in rows]}


@app.get("/validation-runs/{validation_run_id}", tags=["validation-lab"])
def read_validation_run(
    validation_run_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    record = db.get(ValidationRun, validation_run_id)
    if record is None:
        raise HTTPException(404, "Validation run not found")
    return validation_run_to_dict(record)


@app.get("/audit-events", tags=["audit"])
def list_audit_events(
    resource_type: str | None = None,
    resource_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("admin")),
):
    stmt = select(AuditEvent).order_by(AuditEvent.created_at.desc()).limit(limit)
    if resource_type:
        stmt = stmt.where(AuditEvent.resource_type == resource_type)
    if resource_id:
        stmt = stmt.where(AuditEvent.resource_id == resource_id)
    records = db.scalars(stmt).all()
    return {
        "total_returned": len(records),
        "items": [
            {
                "event_id": x.event_id,
                "actor_id": x.actor_id,
                "action": x.action,
                "resource_type": x.resource_type,
                "resource_id": x.resource_id,
                "request_id": x.request_id,
                "reason": x.reason,
                "details": x.details,
                "created_at": x.created_at.isoformat(),
            }
            for x in records
        ],
    }


@app.post("/intelligence-runs", status_code=201, tags=["biological-intelligence"])
def run_biological_intelligence(
    payload: IntelligenceRunCreate,
    x_request_id: str | None = Header(default=None),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    record = create_intelligence_report(
        db, payload, actor_id=actor.username, request_id=_request_id(x_request_id)
    )
    return intelligence_report_to_dict(record)


@app.get("/intelligence-runs", tags=["biological-intelligence"])
def list_biological_intelligence_runs(
    engine_name: str | None = None,
    dataset_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    stmt = select(IntelligenceReport).order_by(IntelligenceReport.created_at.desc()).limit(limit)
    if engine_name:
        stmt = stmt.where(IntelligenceReport.engine_name == engine_name)
    if dataset_id:
        stmt = stmt.where(IntelligenceReport.dataset_id == dataset_id)
    records = db.scalars(stmt).all()
    return {"total_returned": len(records), "items": [intelligence_report_to_dict(x) for x in records]}


@app.get("/intelligence-runs/{run_id}", tags=["biological-intelligence"])
def read_biological_intelligence_run(
    run_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    record = db.get(IntelligenceReport, run_id)
    if record is None:
        raise HTTPException(404, "Intelligence run not found")
    return intelligence_report_to_dict(record)


@app.get("/intelligence-engines", tags=["biological-intelligence"])
def list_biological_intelligence_engines(
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    return {"release": "3.4.0", "engines": get_engine_registry()}


@app.post("/mechanistic-models", status_code=201, tags=["mechanistic-modeling"])
def register_mechanistic_model(
    payload: MechanisticModelCreate,
    x_request_id: str | None = Header(default=None),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    record = create_mechanistic_model(
        db, payload, actor_id=actor.username, request_id=_request_id(x_request_id)
    )
    return mechanistic_model_to_dict(record)


@app.post("/mechanistic-models/import-sbml", status_code=201, tags=["sbml-interoperability"])
def import_sbml_model(
    xml_text: str = Body(media_type="application/xml"),
    x_request_id: str | None = Header(default=None),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    try:
        imported = import_sbml(xml_text)
        imported["model_id"] = f"{imported['model_id'][:108]}-SBML-IMPORT"
        imported["name"] = f"{imported['name'][:180]} (SBML import)"
        payload = MechanisticModelCreate.model_validate(imported)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    record = create_mechanistic_model(db, payload, actor_id=actor.username, request_id=_request_id(x_request_id))
    return mechanistic_model_to_dict(record)


@app.get("/mechanistic-models/{model_id}/sbml", tags=["sbml-interoperability"])
def export_sbml_model(
    model_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    record = db.get(MechanisticModelRecord, model_id)
    if record is None:
        raise HTTPException(404, "Mechanistic model not found")
    try:
        xml_text = export_sbml(record.model_id, record.name, record.definition_json)
    except (KeyError, ValueError) as exc:
        raise HTTPException(422, f"Model cannot be exported to the supported SBML subset: {exc}") from exc
    return Response(content=xml_text, media_type="application/sbml+xml")


@app.post("/mechanistic-models/import-cellml", status_code=201, tags=["cellml-interoperability"])
def import_cellml_model(
    xml_text: str = Body(media_type="application/xml"),
    x_request_id: str | None = Header(default=None),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    try:
        imported = import_cellml(xml_text)
        imported["model_id"] = f"{imported['model_id'][:106]}-CELLML-IMPORT"
        imported["name"] = f"{imported['name'][:178]} (CellML import)"
        payload = MechanisticModelCreate.model_validate(imported)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    record = create_mechanistic_model(db, payload, actor_id=actor.username, request_id=_request_id(x_request_id))
    return mechanistic_model_to_dict(record)


@app.get("/mechanistic-models/{model_id}/cellml", tags=["cellml-interoperability"])
def export_cellml_model(
    model_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    record = db.get(MechanisticModelRecord, model_id)
    if record is None:
        raise HTTPException(404, "Mechanistic model not found")
    try:
        xml_text = export_cellml(record.model_id, record.name, record.definition_json)
    except (KeyError, ValueError) as exc:
        raise HTTPException(422, f"Model cannot be exported to the supported CellML subset: {exc}") from exc
    return Response(content=xml_text, media_type="application/cellml+xml")


@app.get("/mechanistic-models", tags=["mechanistic-modeling"])
def list_mechanistic_models(
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    rows = db.scalars(
        select(MechanisticModelRecord).order_by(MechanisticModelRecord.created_at.desc()).limit(limit)
    ).all()
    return {"total_returned": len(rows), "items": [mechanistic_model_to_dict(x) for x in rows]}


@app.get("/mechanistic-models/{model_id}", tags=["mechanistic-modeling"])
def read_mechanistic_model(
    model_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    record = db.get(MechanisticModelRecord, model_id)
    if record is None:
        raise HTTPException(404, "Mechanistic model not found")
    return mechanistic_model_to_dict(record)


@app.post("/mechanistic-runs", status_code=201, tags=["mechanistic-modeling"])
def run_mechanistic_simulation(
    payload: MechanisticRunCreate,
    x_request_id: str | None = Header(default=None),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    record = create_mechanistic_run(
        db, payload, actor_id=actor.username, request_id=_request_id(x_request_id)
    )
    return mechanistic_run_to_dict(record)


@app.get("/mechanistic-runs", tags=["mechanistic-modeling"])
def list_mechanistic_runs(
    model_id: str | None = None,
    dataset_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    stmt = select(MechanisticRunRecord).order_by(MechanisticRunRecord.created_at.desc()).limit(limit)
    if model_id:
        stmt = stmt.where(MechanisticRunRecord.model_id == model_id)
    if dataset_id:
        stmt = stmt.where(MechanisticRunRecord.dataset_id == dataset_id)
    rows = db.scalars(stmt).all()
    return {"total_returned": len(rows), "items": [mechanistic_run_to_dict(x) for x in rows]}


@app.get("/mechanistic-runs/{run_id}", tags=["mechanistic-modeling"])
def read_mechanistic_run(
    run_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    record = db.get(MechanisticRunRecord, run_id)
    if record is None:
        raise HTTPException(404, "Mechanistic run not found")
    return mechanistic_run_to_dict(record)


# Biological Network Integration Foundation (append-only registry)
def _node_payload(x):
    return {"node_id": x.node_id, "label": x.label, "node_type": x.node_type, "organism_code": x.organism_code, "taxon_id": x.taxon_id, "identifiers": x.identifiers, "domain_codes": x.domain_codes, "description": x.description, "synthetic": x.synthetic, "created_by": x.created_by, "created_at": x.created_at}

def _edge_payload(x):
    return {"edge_id": x.edge_id, "source_node_id": x.source_node_id, "target_node_id": x.target_node_id, "relation_type": x.relation_type, "directed": x.directed, "effect_polarity": x.effect_polarity, "evidence_class": x.evidence_class, "causal_status": x.causal_status, "confidence": x.confidence, "source_type": x.source_type, "source_reference": x.source_reference, "evidence_note": x.evidence_note, "context": x.context, "created_by": x.created_by, "created_at": x.created_at}

@app.post("/biological-network/nodes", status_code=201, tags=["biological-network"])
def create_biological_node(payload: BiologicalNetworkNodeCreate, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("researcher", "curator", "admin"))):
    if db.get(BiologicalNetworkNode, payload.node_id):
        raise HTTPException(409, "Node ID already exists")
    item = BiologicalNetworkNode(**payload.model_dump(), created_by=actor.username)
    db.add(item); add_audit(db, action="biological_network_node.created", resource_type="biological_network_node", resource_id=item.node_id, reason="Registry creation", actor_id=actor.username)
    db.commit(); db.refresh(item)
    return _node_payload(item)

@app.get("/biological-network/nodes", tags=["biological-network"])
def list_biological_nodes(node_type: str | None = None, domain_code: str | None = None, limit: int = Query(100, ge=1, le=500), db: Session = Depends(get_session), actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    stmt = select(BiologicalNetworkNode).order_by(BiologicalNetworkNode.node_id).limit(limit)
    if node_type: stmt = stmt.where(BiologicalNetworkNode.node_type == node_type)
    records = db.scalars(stmt).all()
    if domain_code: records = [x for x in records if domain_code in (x.domain_codes or [])]
    return [_node_payload(x) for x in records]

@app.get("/biological-network/nodes/{node_id}", tags=["biological-network"])
def read_biological_node(node_id: str, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    item = db.get(BiologicalNetworkNode, node_id)
    if item is None: raise HTTPException(404, "Biological network node not found")
    return _node_payload(item)

@app.post("/biological-network/edges", status_code=201, tags=["biological-network"])
def create_biological_edge(payload: BiologicalNetworkEdgeCreate, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("researcher", "curator", "admin"))):
    if db.get(BiologicalNetworkEdge, payload.edge_id): raise HTTPException(409, "Edge ID already exists")
    if payload.source_node_id == payload.target_node_id: raise HTTPException(422, "Self-loop is not allowed in this foundation")
    for node_id in (payload.source_node_id, payload.target_node_id):
        if db.get(BiologicalNetworkNode, node_id) is None: raise HTTPException(422, f"Unknown node: {node_id}")
    item = BiologicalNetworkEdge(**payload.model_dump(), created_by=actor.username)
    db.add(item); add_audit(db, action="biological_network_edge.created", resource_type="biological_network_edge", resource_id=item.edge_id, reason="Registry creation", details={"causal_status": item.causal_status}, actor_id=actor.username)
    db.commit(); db.refresh(item)
    return _edge_payload(item)

@app.get("/biological-network/edges", tags=["biological-network"])
def list_biological_edges(relation_type: str | None = None, domain_code: str | None = None, limit: int = Query(200, ge=1, le=1000), db: Session = Depends(get_session), actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    stmt = select(BiologicalNetworkEdge).order_by(BiologicalNetworkEdge.edge_id).limit(limit)
    if relation_type: stmt = stmt.where(BiologicalNetworkEdge.relation_type == relation_type)
    records = db.scalars(stmt).all()
    if domain_code:
        node_ids = {x.node_id for x in db.scalars(select(BiologicalNetworkNode)).all() if domain_code in (x.domain_codes or [])}
        records = [x for x in records if x.source_node_id in node_ids or x.target_node_id in node_ids]
    return [_edge_payload(x) for x in records]

@app.get("/biological-network/edges/{edge_id}", tags=["biological-network"])
def read_biological_edge(edge_id: str, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    item = db.get(BiologicalNetworkEdge, edge_id)
    if item is None: raise HTTPException(404, "Biological network edge not found")
    return _edge_payload(item)

@app.get("/biological-network/graph", tags=["biological-network"])
def biological_network_graph(domain_code: str | None = None, relation_type: str | None = None, limit: int = Query(500, ge=1, le=2000), db: Session = Depends(get_session), actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    nodes = db.scalars(select(BiologicalNetworkNode).order_by(BiologicalNetworkNode.node_id)).all()
    if domain_code: nodes = [n for n in nodes if domain_code in (n.domain_codes or [])]
    node_ids = {n.node_id for n in nodes}
    stmt = select(BiologicalNetworkEdge).order_by(BiologicalNetworkEdge.edge_id).limit(limit)
    if relation_type: stmt = stmt.where(BiologicalNetworkEdge.relation_type == relation_type)
    edges = [e for e in db.scalars(stmt).all() if e.source_node_id in node_ids and e.target_node_id in node_ids]
    return {"nodes": [_node_payload(n) for n in nodes], "edges": [_edge_payload(e) for e in edges], "interpretation": "Registry graph only; edges retain their evidence class and causal status. No causal inference is performed."}

@app.post("/biological-network/build-candidate", tags=["biological-network"])
def build_mechanistic_candidate(edge_ids: list[str] = Body(..., min_length=1, max_length=500), db: Session = Depends(get_session), actor: Actor = Depends(require_roles("researcher", "curator", "admin"))):
    edges = db.scalars(select(BiologicalNetworkEdge).where(BiologicalNetworkEdge.edge_id.in_(edge_ids))).all()
    if len(edges) != len(set(edge_ids)): raise HTTPException(404, "One or more edge IDs were not found")
    eligible = [e for e in edges if e.relation_type in {"catalysis", "transport", "regulation"} and e.causal_status in {"causal_hypothesis", "causal_supported"}]
    missing = ["explicit stoichiometry", "kinetic law and rate parameters", "initial conditions", "quantity/time units", "independent model validation"]
    return {"status": "not_executable", "candidate_edges": [e.edge_id for e in eligible], "excluded_edges": [{"edge_id": e.edge_id, "reason": "Association/interaction or causal status insufficient for mechanistic conversion"} for e in edges if e not in eligible], "missing_requirements": missing, "warning": "This is a hypothesis-structuring aid, not an executable ODE model or evidence of biological causality."}


# Evidence review, immutable network snapshots, and controlled import staging (V3.6.0)
def _iso(value):
    if value is None:
        return None
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


def _evidence_payload(x):
    return {
        "evidence_id": x.evidence_id, "edge_id": x.edge_id,
        "source_type": x.source_type, "source_reference": x.source_reference,
        "evidence_class": x.evidence_class, "evidence_direction": x.evidence_direction,
        "evidence_level": x.evidence_level, "study_design": x.study_design,
        "claim_scope": x.claim_scope, "causal_inference_basis": x.causal_inference_basis,
        "domain_codes": x.domain_codes, "mechanism_codes": x.mechanism_codes,
        "study_context": x.study_context, "limitations": x.limitations,
        "source_release": x.source_release,
        "created_by": x.created_by, "created_at": _iso(x.created_at),
    }


def _review_payload(x):
    return {
        "review_id": x.review_id, "evidence_id": x.evidence_id,
        "review_decision": x.review_decision, "quality_assessment": x.quality_assessment,
        "review_status": x.review_status, "notes": x.notes,
        "limitations": x.limitations, "reviewer_id": x.reviewer_id,
        "created_at": _iso(x.created_at),
    }


def _network_version_payload(x):
    return {
        "network_version_id": x.network_version_id, "network_id": x.network_id,
        "version_number": x.version_number, "snapshot_digest": x.snapshot_digest,
        "change_summary": x.change_summary, "created_by": x.created_by,
        "created_at": _iso(x.created_at), "snapshot": x.snapshot_json,
    }


def _build_network_snapshot(db: Session, node_ids: list[str], edge_ids: list[str]):
    nodes = db.scalars(
        select(BiologicalNetworkNode).where(BiologicalNetworkNode.node_id.in_(node_ids))
    ).all()
    edges = db.scalars(
        select(BiologicalNetworkEdge).where(BiologicalNetworkEdge.edge_id.in_(edge_ids))
    ).all() if edge_ids else []
    if len(nodes) != len(node_ids):
        found = {x.node_id for x in nodes}
        raise HTTPException(422, f"Unknown node IDs: {sorted(set(node_ids) - found)}")
    if len(edges) != len(edge_ids):
        found = {x.edge_id for x in edges}
        raise HTTPException(422, f"Unknown edge IDs: {sorted(set(edge_ids) - found)}")
    node_set = set(node_ids)
    invalid_edges = [e.edge_id for e in edges if e.source_node_id not in node_set or e.target_node_id not in node_set]
    if invalid_edges:
        raise HTTPException(422, f"Every edge endpoint must be included in the network snapshot: {invalid_edges}")
    node_payloads = [_node_payload(x) for x in sorted(nodes, key=lambda x: x.node_id)]
    edge_payloads = [_edge_payload(x) for x in sorted(edges, key=lambda x: x.edge_id)]
    evidence_rows = db.scalars(select(BiologicalNetworkEvidence).where(BiologicalNetworkEvidence.edge_id.in_(edge_ids)).order_by(BiologicalNetworkEvidence.evidence_id)).all() if edge_ids else []
    evidence_ids = [x.evidence_id for x in evidence_rows]
    contexts = db.scalars(select(BiologicalEvidenceContext).where(
        BiologicalEvidenceContext.evidence_id.in_(evidence_ids)).order_by(
        BiologicalEvidenceContext.evidence_id, BiologicalEvidenceContext.timepoint_order,
        BiologicalEvidenceContext.context_id)).all() if evidence_ids else []
    contexts_by_evidence: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for context in contexts:
        contexts_by_evidence[context.evidence_id].append(_evidence_context_content(context) | {
            "context_id": context.context_id, "context_digest": context.context_digest,
            "context_digest_valid": sha256_hex(canonical_json(_evidence_context_content(context))) == context.context_digest,
        })
    evidence_payloads = []
    for evidence in evidence_rows:
        item = _evidence_payload(evidence)
        item["study_contexts"] = contexts_by_evidence.get(evidence.evidence_id, [])
        item["study_context_count"] = len(item["study_contexts"])
        evidence_payloads.append(item)
    review_rows = db.scalars(select(BiologicalNetworkEvidenceReview).where(BiologicalNetworkEvidenceReview.evidence_id.in_(evidence_ids)).order_by(BiologicalNetworkEvidenceReview.review_id)).all() if evidence_ids else []
    review_payloads = [_review_payload(x) for x in review_rows]
    for item in node_payloads + edge_payloads + evidence_payloads + review_payloads:
        if item.get("created_at") is not None:
            item["created_at"] = _iso(item["created_at"])
    snapshot = {"nodes": node_payloads, "edges": edge_payloads, "evidence": evidence_payloads, "reviews": review_payloads, "scope": "registry_snapshot"}
    canonical = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return snapshot, hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _create_network_version(db: Session, network_id: str, payload, actor: Actor):
    # Lock the stable network row on databases that support SELECT FOR UPDATE.
    locked_network = db.scalar(select(BiologicalNetwork).where(BiologicalNetwork.network_id == network_id).with_for_update())
    if locked_network is None:
        raise HTTPException(404, "Biological network not found")
    snapshot, digest = _build_network_snapshot(db, payload.node_ids, payload.edge_ids)
    latest = db.scalar(
        select(BiologicalNetworkVersion.version_number)
        .where(BiologicalNetworkVersion.network_id == network_id)
        .order_by(BiologicalNetworkVersion.version_number.desc()).limit(1)
    ) or 0
    number = latest + 1
    record = BiologicalNetworkVersion(
        network_version_id=f"{network_id}-V{number:04d}", network_id=network_id,
        version_number=number, snapshot_json=snapshot, snapshot_digest=digest,
        change_summary=payload.change_summary, created_by=actor.username,
    )
    db.add(record)
    return record


@app.post("/biological-network/networks", status_code=201, tags=["biological-network", "versioning"])
def create_biological_network(payload: BiologicalNetworkCreate, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("researcher", "curator", "admin"))):
    if db.get(BiologicalNetwork, payload.network_id):
        raise HTTPException(409, "Network ID already exists")
    network = BiologicalNetwork(
        network_id=payload.network_id, name=payload.name, description=payload.description,
        created_by=actor.username,
    )
    db.add(network)
    db.flush()
    version = _create_network_version(db, payload.network_id, payload, actor)
    add_audit(db, action="biological_network.created", resource_type="biological_network", resource_id=network.network_id, reason="Initial immutable network snapshot created", actor_id=actor.username, details={"version": 1, "snapshot_digest": version.snapshot_digest})
    db.commit(); db.refresh(network); db.refresh(version)
    return {"network": {"network_id": network.network_id, "name": network.name, "description": network.description, "created_by": network.created_by, "created_at": _iso(network.created_at)}, "initial_version": _network_version_payload(version)}


@app.get("/biological-network/networks", tags=["biological-network", "versioning"])
def list_biological_networks(limit: int = Query(100, ge=1, le=500), db: Session = Depends(get_session), actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    networks = db.scalars(select(BiologicalNetwork).order_by(BiologicalNetwork.network_id).limit(limit)).all()
    result = []
    for network in networks:
        latest = db.scalar(select(BiologicalNetworkVersion).where(BiologicalNetworkVersion.network_id == network.network_id).order_by(BiologicalNetworkVersion.version_number.desc()).limit(1))
        result.append({"network_id": network.network_id, "name": network.name, "description": network.description, "latest_version": latest.version_number if latest else None, "latest_digest": latest.snapshot_digest if latest else None})
    return result


@app.get("/biological-network/networks/{network_id}", tags=["biological-network", "versioning"])
def read_biological_network(network_id: str, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    network = db.get(BiologicalNetwork, network_id)
    if network is None:
        raise HTTPException(404, "Biological network not found")
    versions = db.scalars(select(BiologicalNetworkVersion).where(BiologicalNetworkVersion.network_id == network_id).order_by(BiologicalNetworkVersion.version_number)).all()
    return {"network_id": network.network_id, "name": network.name, "description": network.description, "created_by": network.created_by, "created_at": _iso(network.created_at), "versions": [{"network_version_id": v.network_version_id, "version_number": v.version_number, "snapshot_digest": v.snapshot_digest, "change_summary": v.change_summary, "created_at": _iso(v.created_at)} for v in versions]}


@app.post("/biological-network/networks/{network_id}/versions", status_code=201, tags=["biological-network", "versioning"])
def create_biological_network_version(network_id: str, payload: BiologicalNetworkVersionCreate, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("researcher", "curator", "admin"))):
    network = db.get(BiologicalNetwork, network_id)
    if network is None:
        raise HTTPException(404, "Biological network not found")
    version = _create_network_version(db, network_id, payload, actor)
    add_audit(db, action="biological_network.version_created", resource_type="biological_network", resource_id=network_id, reason="New immutable network snapshot created", actor_id=actor.username, details={"version": version.version_number, "snapshot_digest": version.snapshot_digest})
    db.commit(); db.refresh(version)
    return _network_version_payload(version)


@app.get("/biological-network/networks/{network_id}/versions/{version_number}", tags=["biological-network", "versioning"])
def read_biological_network_version(network_id: str, version_number: int, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    version = db.scalar(select(BiologicalNetworkVersion).where(BiologicalNetworkVersion.network_id == network_id, BiologicalNetworkVersion.version_number == version_number))
    if version is None:
        raise HTTPException(404, "Network version not found")
    return _network_version_payload(version)


@app.get("/biological-network/versions/compare", tags=["biological-network", "versioning"])
def compare_biological_network_versions(base_version_id: str, target_version_id: str, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    base = db.get(BiologicalNetworkVersion, base_version_id)
    target = db.get(BiologicalNetworkVersion, target_version_id)
    if base is None or target is None:
        raise HTTPException(404, "One or both network versions were not found")
    if base.network_id != target.network_id:
        raise HTTPException(422, "Versions must belong to the same network")
    base_nodes = {x["node_id"] for x in base.snapshot_json["nodes"]}
    target_nodes = {x["node_id"] for x in target.snapshot_json["nodes"]}
    base_edges = {x["edge_id"] for x in base.snapshot_json["edges"]}
    target_edges = {x["edge_id"] for x in target.snapshot_json["edges"]}
    base_evidence = {x["evidence_id"] for x in base.snapshot_json.get("evidence", [])}
    target_evidence = {x["evidence_id"] for x in target.snapshot_json.get("evidence", [])}
    base_reviews = {x["review_id"] for x in base.snapshot_json.get("reviews", [])}
    target_reviews = {x["review_id"] for x in target.snapshot_json.get("reviews", [])}
    return {"network_id": base.network_id, "base_version": base.version_number, "target_version": target.version_number, "added_nodes": sorted(target_nodes - base_nodes), "removed_nodes": sorted(base_nodes - target_nodes), "added_edges": sorted(target_edges - base_edges), "removed_edges": sorted(base_edges - target_edges), "added_evidence": sorted(target_evidence - base_evidence), "removed_evidence": sorted(base_evidence - target_evidence), "added_reviews": sorted(target_reviews - base_reviews), "removed_reviews": sorted(base_reviews - target_reviews), "same_snapshot": base.snapshot_digest == target.snapshot_digest, "interpretation": "Structural/provenance diff only; it does not assess biological validity or evidence quality."}


@app.post("/biological-network/edges/{edge_id}/evidence", status_code=201, tags=["biological-network", "evidence"])
def create_network_evidence(edge_id: str, payload: BiologicalNetworkEvidenceCreate, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("researcher", "curator", "admin"))):
    if db.get(BiologicalNetworkEdge, edge_id) is None:
        raise HTTPException(404, "Biological network edge not found")
    if db.get(BiologicalNetworkEvidence, payload.evidence_id):
        raise HTTPException(409, "Evidence ID already exists")
    known_domains = set(db.scalars(select(BiologicalDomainModel.domain_id)).all())
    unknown_domains = sorted(set(payload.domain_codes) - known_domains)
    if unknown_domains:
        raise HTTPException(422, f"Unknown biological domain codes: {unknown_domains}")
    known_mechanisms = set(db.scalars(select(MechanismModel.mechanism_code)).all())
    unknown_mechanisms = sorted(set(payload.mechanism_codes) - known_mechanisms)
    if unknown_mechanisms:
        raise HTTPException(422, f"Unknown aging mechanism codes: {unknown_mechanisms}")
    item = BiologicalNetworkEvidence(edge_id=edge_id, **payload.model_dump(), created_by=actor.username)
    db.add(item)
    add_audit(db, action="biological_network_evidence.created", resource_type="biological_network_evidence", resource_id=item.evidence_id, reason="Evidence item attached to network edge", actor_id=actor.username, details={"edge_id": edge_id, "evidence_class": item.evidence_class, "evidence_direction": item.evidence_direction})
    db.commit(); db.refresh(item)
    return _evidence_payload(item)


@app.get("/biological-network/edges/{edge_id}/evidence", tags=["biological-network", "evidence"])
def list_network_edge_evidence(edge_id: str, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    if db.get(BiologicalNetworkEdge, edge_id) is None:
        raise HTTPException(404, "Biological network edge not found")
    items = db.scalars(select(BiologicalNetworkEvidence).where(BiologicalNetworkEvidence.edge_id == edge_id).order_by(BiologicalNetworkEvidence.created_at)).all()
    item_ids = [x.evidence_id for x in items]
    reviews = db.scalars(select(BiologicalNetworkEvidenceReview).where(BiologicalNetworkEvidenceReview.evidence_id.in_(item_ids))).all() if item_ids else []
    accepted = [r for r in reviews if r.review_status == "accepted"]
    supporting = {r.evidence_id for r in accepted if r.review_decision == "supports"}
    contradicting = {r.evidence_id for r in accepted if r.review_decision == "contradicts"}
    return {"edge_id": edge_id, "evidence": [_evidence_payload(x) for x in items], "review_summary": {"review_count": len(reviews), "accepted_supporting_evidence_count": len(supporting), "accepted_contradictory_evidence_count": len(contradicting), "conflict_detected": bool(supporting and contradicting), "interpretation": "Conflict means at least one accepted evidence item supports and another accepted evidence item contradicts the relation; it is a curation signal, not a vote or proof."}, "reviews": [_review_payload(r) for r in reviews]}


@app.post("/biological-network/evidence/{evidence_id}/reviews", status_code=201, tags=["biological-network", "evidence"])
def review_network_evidence(evidence_id: str, payload: BiologicalNetworkEvidenceReviewCreate, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("curator", "admin"))):
    evidence = db.get(BiologicalNetworkEvidence, evidence_id)
    if evidence is None:
        raise HTTPException(404, "Evidence item not found")
    if evidence.created_by == actor.username:
        raise HTTPException(403, "Independent review required: submitter cannot review their own evidence item")
    if db.get(BiologicalNetworkEvidenceReview, payload.review_id):
        raise HTTPException(409, "Review ID already exists")
    item = BiologicalNetworkEvidenceReview(evidence_id=evidence_id, **payload.model_dump(), reviewer_id=actor.username)
    db.add(item)
    add_audit(db, action="biological_network_evidence.reviewed", resource_type="biological_network_evidence", resource_id=evidence_id, reason="Independent curator review recorded", actor_id=actor.username, details={"review_id": item.review_id, "decision": item.review_decision, "status": item.review_status})
    db.commit(); db.refresh(item)
    return _review_payload(item)


@app.get("/biological-network/evidence/{evidence_id}/reviews", tags=["biological-network", "evidence"])
def list_network_evidence_reviews(evidence_id: str, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    if db.get(BiologicalNetworkEvidence, evidence_id) is None:
        raise HTTPException(404, "Evidence item not found")
    rows = db.scalars(select(BiologicalNetworkEvidenceReview).where(BiologicalNetworkEvidenceReview.evidence_id == evidence_id).order_by(BiologicalNetworkEvidenceReview.created_at)).all()
    return [_review_payload(x) for x in rows]


def _import_batch_state(db: Session, batch: BiologicalNetworkImportBatch):
    mapping_count = len(db.scalars(select(BiologicalNetworkImportMapping).where(BiologicalNetworkImportMapping.import_id == batch.import_id)).all())
    lineage_count = len(db.scalars(select(BiologicalNetworkProvenanceLineage).where(BiologicalNetworkProvenanceLineage.import_id == batch.import_id)).all())
    latest_license = db.scalar(select(BiologicalNetworkImportLicenseReview).where(BiologicalNetworkImportLicenseReview.import_id == batch.import_id).order_by(BiologicalNetworkImportLicenseReview.created_at.desc(), BiologicalNetworkImportLicenseReview.review_id.desc()).limit(1))
    if lineage_count >= batch.record_count:
        status = "promoted"
    elif lineage_count:
        status = "partially_promoted"
    elif mapping_count:
        status = "mapping_in_review"
    else:
        status = "staged_for_review"
    return {"status": status, "mapping_count": mapping_count, "promoted_count": lineage_count, "license_review_status": latest_license.decision if latest_license else "pending", "registry_mutated": lineage_count > 0}


@app.post("/biological-network/imports", status_code=201, tags=["biological-network", "imports"])
def stage_network_import(payload: BiologicalNetworkImportBatchCreate, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("researcher", "curator", "admin"))):
    if db.get(BiologicalNetworkImportBatch, payload.import_id):
        raise HTTPException(409, "Import ID already exists")
    canonical = json.dumps(payload.staged_records, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    item = BiologicalNetworkImportBatch(
        import_id=payload.import_id, source_catalog=payload.source_catalog,
        source_release=payload.source_release, source_uri=payload.source_uri,
        data_format=payload.data_format, payload_digest=digest,
        mapping_profile=payload.mapping_profile, record_count=len(payload.staged_records),
        staged_records=payload.staged_records, notes=payload.notes, created_by=actor.username,
    )
    db.add(item)
    add_audit(db, action="biological_network_import.staged", resource_type="biological_network_import", resource_id=item.import_id, reason="External biological records staged for manual mapping and review", actor_id=actor.username, details={"source_catalog": item.source_catalog, "source_release": item.source_release, "record_count": item.record_count, "payload_digest": digest})
    db.commit(); db.refresh(item)
    return {"import_id": item.import_id, "source_catalog": item.source_catalog, "source_release": item.source_release, "data_format": item.data_format, "payload_digest": item.payload_digest, "record_count": item.record_count, "status": "staged_for_review", "registry_mutated": False, "next_step": "Record an independent source-terms review, propose mappings, obtain independent curator approvals, then promote with provenance lineage."}


@app.get("/biological-network/imports", tags=["biological-network", "imports"])
def list_network_imports(limit: int = Query(100, ge=1, le=500), db: Session = Depends(get_session), actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    rows = db.scalars(select(BiologicalNetworkImportBatch).order_by(BiologicalNetworkImportBatch.created_at.desc()).limit(limit)).all()
    return [{"import_id": x.import_id, "source_catalog": x.source_catalog, "source_release": x.source_release, "source_uri": x.source_uri, "data_format": x.data_format, "payload_digest": x.payload_digest, "record_count": x.record_count, **_import_batch_state(db, x), "created_by": x.created_by, "created_at": _iso(x.created_at)} for x in rows]


@app.get("/biological-network/imports/promotion-policies", tags=["biological-network", "governance"])
def get_promotion_policies(actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    return PROMOTION_POLICIES


@app.get("/biological-network/imports/{import_id}", tags=["biological-network", "imports"])
def read_network_import(import_id: str, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("researcher", "curator", "admin"))):
    item = db.get(BiologicalNetworkImportBatch, import_id)
    if item is None:
        raise HTTPException(404, "Import batch not found")
    return {"import_id": item.import_id, "source_catalog": item.source_catalog, "source_release": item.source_release, "source_uri": item.source_uri, "data_format": item.data_format, "payload_digest": item.payload_digest, "mapping_profile": item.mapping_profile, "record_count": item.record_count, "staged_records": item.staged_records, "notes": item.notes, **_import_batch_state(db, item), "created_by": item.created_by, "created_at": _iso(item.created_at)}


# Curated import mapping and source-to-canonical provenance (V3.7.0)
def _mapping_status_payload(mapping, latest_review=None):
    return {
        "mapping_id": mapping.mapping_id,
        "import_id": mapping.import_id,
        "record_index": mapping.record_index,
        "source_identifier": mapping.source_identifier,
        "canonical_entity_type": mapping.canonical_entity_type,
        "canonical_entity_id": mapping.canonical_entity_id,
        "mapping_status": mapping.mapping_status,
        "mapping_strategy": mapping.mapping_strategy,
        "proposed_payload": mapping.proposed_payload,
        "source_record_digest": mapping.source_record_digest,
        "review_status": latest_review.decision if latest_review else "pending",
        "reviewed_by": latest_review.reviewed_by if latest_review else None,
        "created_by": mapping.created_by,
        "created_at": _iso(mapping.created_at),
    }


def _mapping_record_digest(record):
    canonical = json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _canonical_entity_review_snapshot(db: Session, mapping):
    """Return a compact immutable comparison view of the currently referenced canonical entity."""
    entity_id = mapping.canonical_entity_id
    if not entity_id:
        return None
    if mapping.canonical_entity_type == "node":
        item = db.get(BiologicalNetworkNode, entity_id)
        if item is None:
            return None
        return {
            "entity_type": "node", "node_id": item.node_id, "label": item.label,
            "node_type": item.node_type, "organism_code": item.organism_code,
            "taxon_id": item.taxon_id, "identifiers": item.identifiers or [],
            "domain_codes": item.domain_codes or [], "description": item.description,
            "synthetic": item.synthetic,
        }
    if mapping.canonical_entity_type == "edge":
        item = db.get(BiologicalNetworkEdge, entity_id)
        if item is None:
            return None
        return {
            "entity_type": "edge", "edge_id": item.edge_id,
            "source_node_id": item.source_node_id, "target_node_id": item.target_node_id,
            "relation_type": item.relation_type, "directed": item.directed,
            "effect_polarity": item.effect_polarity, "evidence_class": item.evidence_class,
            "causal_status": item.causal_status, "confidence": item.confidence,
            "source_type": item.source_type, "source_reference": item.source_reference,
            "evidence_note": item.evidence_note, "context": item.context or {},
        }
    if mapping.canonical_entity_type == "evidence":
        item = db.get(BiologicalNetworkEvidence, entity_id)
        if item is None:
            return None
        return {
            "entity_type": "evidence", "evidence_id": item.evidence_id,
            "edge_id": item.edge_id, "source_type": item.source_type,
            "source_reference": item.source_reference, "evidence_class": item.evidence_class,
            "evidence_direction": item.evidence_direction, "evidence_level": item.evidence_level,
            "study_context": item.study_context or {}, "limitations": item.limitations or [],
            "source_release": item.source_release,
        }
    return None


def _mapping_review_comparison(db: Session, mapping):
    batch = db.get(BiologicalNetworkImportBatch, mapping.import_id)
    if batch is None:
        raise HTTPException(404, "Import batch not found")
    if mapping.record_index < 0 or mapping.record_index >= len(batch.staged_records):
        raise HTTPException(409, "Mapping points outside the immutable source batch")
    source_record = batch.staged_records[mapping.record_index]
    current_digest = _mapping_record_digest(source_record)
    if current_digest != mapping.source_record_digest:
        raise HTTPException(409, "Source-record digest no longer matches the immutable import batch")
    canonical_snapshot = _canonical_entity_review_snapshot(db, mapping)
    bridge = db.scalar(select(BiologicalExternalStagingBridge).where(
        BiologicalExternalStagingBridge.import_id == batch.import_id
    ).limit(1))
    comparison = {
        "source": {
            "catalog": batch.source_catalog, "release": batch.source_release,
            "source_uri": batch.source_uri, "payload_digest": batch.payload_digest,
        },
        "external_snapshot": ({
            "bridge_id": bridge.bridge_id, "fetch_id": bridge.fetch_id,
            "source_response_digest": bridge.source_response_digest,
            "staged_payload_digest": bridge.staged_payload_digest,
            "transform_version": bridge.transform_version,
        } if bridge else None),
        "mapping": {
            "mapping_id": mapping.mapping_id, "import_id": mapping.import_id,
            "record_index": mapping.record_index, "source_identifier": mapping.source_identifier,
            "canonical_entity_type": mapping.canonical_entity_type,
            "canonical_entity_id": mapping.canonical_entity_id,
            "mapping_status": mapping.mapping_status, "mapping_strategy": mapping.mapping_strategy,
            "proposed_payload": mapping.proposed_payload or {},
        },
        "source_record": source_record,
        "source_record_digest": current_digest,
        "canonical_entity": canonical_snapshot,
        "canonical_entity_digest": sha256_hex(canonical_json(canonical_snapshot)) if canonical_snapshot is not None else None,
    }
    digest = sha256_hex(canonical_json(comparison))
    return {**comparison, "comparison_digest": digest, "source_release": batch.source_release,
            "source_catalog": batch.source_catalog, "source_payload_digest": batch.payload_digest,
            "snapshot_is_current": True}


def _latest_mapping_review(db: Session, mapping_id: str):
    return db.scalar(
        select(BiologicalNetworkImportMappingReview)
        .where(BiologicalNetworkImportMappingReview.mapping_id == mapping_id)
        .order_by(BiologicalNetworkImportMappingReview.created_at.desc(), BiologicalNetworkImportMappingReview.review_id.desc())
        .limit(1)
    )

def _mapping_review_state(db: Session, mapping):
    latest = _latest_mapping_review(db, mapping.mapping_id)
    try:
        comparison = _mapping_review_comparison(db, mapping)
    except HTTPException:
        return "stale", latest
    if latest is None:
        return "pending", None
    if (not latest.source_record_digest or not latest.comparison_digest
            or latest.source_record_digest != comparison["source_record_digest"]
            or latest.comparison_digest != comparison["comparison_digest"]):
        return "stale", latest
    return latest.decision, latest

def _validate_mapping_for_approval(mapping, db: Session):
    if mapping.mapping_status not in {"new", "matched"}:
        raise HTTPException(422, "Only new or matched mapping proposals can be approved")
    if mapping.mapping_status == "matched":
        target_exists = {
            "node": db.get(BiologicalNetworkNode, mapping.canonical_entity_id),
            "edge": db.get(BiologicalNetworkEdge, mapping.canonical_entity_id),
            "evidence": db.get(BiologicalNetworkEvidence, mapping.canonical_entity_id),
        }[mapping.canonical_entity_type]
        if target_exists is None:
            raise HTTPException(422, "Matched canonical entity does not exist")
    else:
        validated, proposed_id = _validate_import_mapping_payload(mapping)
        if mapping.canonical_entity_type == "edge" and validated.source_node_id == validated.target_node_id:
            raise HTTPException(422, "Self-loop is not allowed")
        existing = {
            "node": db.get(BiologicalNetworkNode, proposed_id),
            "edge": db.get(BiologicalNetworkEdge, proposed_id),
            "evidence": db.get(BiologicalNetworkEvidence, proposed_id),
        }[mapping.canonical_entity_type]
        if existing is not None:
            raise HTTPException(409, "Proposed canonical ID already exists; use a matched mapping instead")

def _mapping_quality_item(db: Session, mapping):
    state, latest = _mapping_review_state(db, mapping)
    batch = db.get(BiologicalNetworkImportBatch, mapping.import_id)
    return {
        "mapping_id": mapping.mapping_id, "import_id": mapping.import_id,
        "source_catalog": batch.source_catalog if batch else None,
        "source_release": batch.source_release if batch else None,
        "record_index": mapping.record_index, "source_identifier": mapping.source_identifier,
        "canonical_entity_type": mapping.canonical_entity_type,
        "canonical_entity_id": mapping.canonical_entity_id,
        "mapping_status": mapping.mapping_status, "mapping_strategy": mapping.mapping_strategy,
        "source_record_digest": mapping.source_record_digest,
        "review_status": state, "review_decision": latest.decision if latest else None,
        "reviewed_by": latest.reviewed_by if latest else None,
        "review_comparison_digest": latest.comparison_digest if latest else None,
        "created_by": mapping.created_by, "created_at": _iso(mapping.created_at),
    }


def _build_batch_quality_report(db: Session, batch: BiologicalNetworkImportBatch):
    mappings = db.scalars(
        select(BiologicalNetworkImportMapping).where(BiologicalNetworkImportMapping.import_id == batch.import_id)
        .order_by(BiologicalNetworkImportMapping.record_index, BiologicalNetworkImportMapping.created_at, BiologicalNetworkImportMapping.mapping_id)
    ).all()
    by_index = {}
    for mapping in mappings:
        by_index.setdefault(mapping.record_index, []).append(mapping)
    mapped_indices = {
        index for index, rows in by_index.items()
        if len(rows) == 1 and rows[0].mapping_status in {"new", "matched"}
    }
    proposal_coverage = len(by_index)
    summary = {
        "source_records": batch.record_count, "mappings": len(mappings),
        "records_with_proposals": proposal_coverage,
        "mapped_source_records": len(mapped_indices),
        "unmapped_source_records": max(0, batch.record_count - len(mapped_indices)),
        "proposal_coverage_percent": round(100.0 * proposal_coverage / batch.record_count, 2) if batch.record_count else 0.0,
        "coverage_percent": round(100.0 * len(mapped_indices) / batch.record_count, 2) if batch.record_count else 0.0,
        "mapping_status_counts": {key: 0 for key in ("new", "matched", "ambiguous", "unmapped", "conflict")},
        "review_status_counts": {key: 0 for key in ("pending", "approve", "reject", "request_changes", "stale")},
        "stale_source_digests": 0, "duplicate_source_identifiers": 0,
        "duplicate_mappings_for_record": 0, "promoted_mappings": 0,
    }
    record_items = []
    normalized_ids = {}
    for mapping in mappings:
        summary["mapping_status_counts"][mapping.mapping_status] = summary["mapping_status_counts"].get(mapping.mapping_status, 0) + 1
        state, latest = _mapping_review_state(db, mapping)
        summary["review_status_counts"][state] = summary["review_status_counts"].get(state, 0) + 1
        batch_record = batch.staged_records[mapping.record_index] if 0 <= mapping.record_index < len(batch.staged_records) else None
        if batch_record is None or _mapping_record_digest(batch_record) != mapping.source_record_digest:
            summary["stale_source_digests"] += 1
        normalized_id = mapping.source_identifier.strip().casefold()
        if normalized_id:
            normalized_ids.setdefault(normalized_id, set()).add(mapping.mapping_id)
        promoted = db.scalar(select(BiologicalNetworkProvenanceLineage.lineage_id).where(BiologicalNetworkProvenanceLineage.mapping_id == mapping.mapping_id).limit(1)) is not None
        if promoted:
            summary["promoted_mappings"] += 1
        issue_codes = []
        if mapping.mapping_status in {"ambiguous", "conflict", "unmapped"}:
            issue_codes.append(f"mapping_{mapping.mapping_status}")
        if state == "pending":
            issue_codes.append("review_pending")
        if state == "stale":
            issue_codes.append("review_digest_stale_or_unbound")
        if batch_record is None or _mapping_record_digest(batch_record) != mapping.source_record_digest:
            issue_codes.append("source_record_digest_stale")
        if promoted:
            issue_codes.append("already_promoted")
        record_items.append({
            "mapping_id": mapping.mapping_id, "record_index": mapping.record_index,
            "source_identifier": mapping.source_identifier, "mapping_status": mapping.mapping_status,
            "review_status": state, "reviewed_by": latest.reviewed_by if latest else None,
            "source_record_digest": mapping.source_record_digest, "promoted": promoted,
            "issue_codes": issue_codes,
        })
    duplicate_id_values = {key for key, ids in normalized_ids.items() if len(ids) > 1}
    summary["duplicate_source_identifiers"] = sum(1 for item in mappings if item.source_identifier.strip().casefold() in duplicate_id_values)
    summary["duplicate_mappings_for_record"] = sum(max(0, len(items) - 1) for items in by_index.values())
    for item in record_items:
        if item.get("source_identifier", "").strip().casefold() in duplicate_id_values:
            item["issue_codes"].append("duplicate_source_identifier")
        if item.get("record_index") in by_index and len(by_index[item["record_index"]]) > 1:
            item["issue_codes"].append("duplicate_mapping_for_source_record")
    for index in range(batch.record_count):
        if index not in by_index:
            record_items.append({"mapping_id": None, "record_index": index, "source_identifier": None,
                                 "mapping_status": "unmapped", "review_status": "not_applicable",
                                 "reviewed_by": None, "source_record_digest": None, "promoted": False,
                                 "issue_codes": ["mapping_missing"]})
    latest_license = db.scalar(
        select(BiologicalNetworkImportLicenseReview).where(BiologicalNetworkImportLicenseReview.import_id == batch.import_id)
        .order_by(BiologicalNetworkImportLicenseReview.created_at.desc(), BiologicalNetworkImportLicenseReview.review_id.desc()).limit(1)
    )
    latest_workflow = db.scalar(
        select(BiologicalExternalStagingWorkflow).where(BiologicalExternalStagingWorkflow.import_id == batch.import_id)
        .order_by(BiologicalExternalStagingWorkflow.created_at.desc(), BiologicalExternalStagingWorkflow.workflow_id.desc()).limit(1)
    )
    workflow_report = latest_workflow.workflow_report if latest_workflow else {}
    workflow_records = {
        row.get("record_index"): row
        for row in (workflow_report.get("records", []) if isinstance(workflow_report, dict) else [])
        if isinstance(row, dict) and isinstance(row.get("record_index"), int)
    }
    for item in record_items:
        workflow_record = workflow_records.get(item["record_index"], {})
        item["workflow_reason"] = workflow_record.get("reason")
        item["candidate_entity_ids"] = workflow_record.get("candidate_entity_ids", [])
        mapping_row = next((row for row in mappings if row.mapping_id == item.get("mapping_id")), None)
        latest_review = _latest_mapping_review(db, mapping_row.mapping_id) if mapping_row else None
        item["review_rationale"] = latest_review.rationale if latest_review else None
    conflict_reasons = {}
    for item in record_items:
        if item.get("mapping_status") == "conflict":
            reason = item.get("workflow_reason") or "unspecified_conflict"
            conflict_reasons[reason] = conflict_reasons.get(reason, 0) + 1
    summary["conflict_reason_counts"] = conflict_reasons
    current_reviews = summary["review_status_counts"].get("approve", 0) + summary["review_status_counts"].get("reject", 0) + summary["review_status_counts"].get("request_changes", 0)
    summary["review_completion_percent"] = round(100.0 * current_reviews / len(mappings), 2) if mappings else 0.0
    summary["unresolved_mapping_count"] = sum(summary["mapping_status_counts"].get(key, 0) for key in ("ambiguous", "unmapped", "conflict"))
    report = {
        "report_version": "4.2.0", "import_id": batch.import_id,
        "source": {"catalog": batch.source_catalog, "release": batch.source_release,
                   "source_uri": batch.source_uri, "data_format": batch.data_format,
                   "payload_digest": batch.payload_digest, "record_count": batch.record_count},
        "summary": summary, "records": sorted(record_items, key=lambda x: x["record_index"]),
        "snapshot_comparison": (workflow_report.get("snapshot_comparison") if isinstance(workflow_report, dict) else None),
        "source_terms_review": {"status": latest_license.decision if latest_license else "pending",
                                "review_id": latest_license.review_id if latest_license else None,
                                "license_name": latest_license.license_name if latest_license else None,
                                "license_reference": latest_license.license_reference if latest_license else None,
                                "terms_checked": latest_license.terms_checked if latest_license else False,
                                "ingestion_permitted": latest_license.ingestion_permitted if latest_license else False,
                                "redistribution_allowed": latest_license.redistribution_allowed if latest_license else False,
                                "derivative_allowed": latest_license.derivative_allowed if latest_license else False,
                                "attribution_required": latest_license.attribution_required if latest_license else False,
                                "reviewed_by": latest_license.reviewed_by if latest_license else None},
        "latest_external_workflow": ({"workflow_id": latest_workflow.workflow_id,
                                       "report_digest": latest_workflow.report_digest,
                                       "source_response_digest": latest_workflow.source_response_digest,
                                       "staged_payload_digest": latest_workflow.staged_payload_digest}
                                      if latest_workflow else None),
        "interpretation": (
            "Metrics describe import coverage, review workflow state, digest linkage and unresolved process issues. "
            "They are not a biological quality score, proof of source correctness, semantic identity validation, "
            "causal evidence assessment, or legal opinion."
        ),
        "governance": {"automatic_review": False, "automatic_promotion": False,
                       "canonical_registry_mutated_by_report": False},
    }
    return report, len(mappings)


def _validate_import_mapping_payload(mapping):
    """Validate proposed new-entity payloads before a curator can approve them."""
    try:
        if mapping.canonical_entity_type == "node":
            payload = BiologicalNetworkNodeCreate.model_validate(mapping.proposed_payload)
            expected_id = payload.node_id
        elif mapping.canonical_entity_type == "edge":
            payload = BiologicalNetworkEdgeCreate.model_validate(mapping.proposed_payload)
            expected_id = payload.edge_id
        elif mapping.canonical_entity_type == "evidence":
            values = dict(mapping.proposed_payload)
            if "edge_id" not in values:
                raise ValueError("Evidence mapping requires edge_id in proposed_payload")
            edge_id = values.pop("edge_id")
            payload = BiologicalNetworkEvidenceCreate.model_validate(values)
            expected_id = payload.evidence_id
        else:
            raise ValueError("Unsupported canonical entity type")
    except Exception as exc:
        raise HTTPException(422, f"Invalid proposed canonical payload: {exc}") from exc
    if mapping.mapping_status == "new" and mapping.canonical_entity_id:
        raise HTTPException(422, "New mapping must derive its canonical ID from the validated payload")
    return payload, expected_id


PROMOTION_POLICIES = {
    "policy_version": "4.4.0",
    "scope": "Selected mappings only; a ready result does not certify biological truth or legal compliance.",
    "entity_types": {
        "node": {
            "required_fields": ["node_id", "label", "node_type", "organism_code"],
            "recommended_fields": ["taxon_id", "identifiers", "domain_codes", "description"],
            "dependencies": [],
            "checks": ["Pydantic entity contract", "unique canonical ID", "taxon/organism values retained as supplied"],
        },
        "edge": {
            "required_fields": ["edge_id", "source_node_id", "target_node_id", "relation_type", "evidence_class", "source_type", "source_reference"],
            "recommended_fields": ["directed", "effect_polarity", "causal_status", "confidence", "context"],
            "dependencies": ["source_node_id", "target_node_id"],
            "checks": ["both endpoint nodes must exist or be selected new-node mappings", "self-loops blocked", "association/coexpression cannot be promoted as causal"],
        },
        "evidence": {
            "required_fields": ["evidence_id", "edge_id", "source_type", "source_reference", "evidence_class"],
            "recommended_fields": ["evidence_direction", "evidence_level", "study_context", "limitations", "source_release"],
            "dependencies": ["edge_id"],
            "checks": ["referenced edge must exist or be selected in this scope", "source-reference contract", "evidence provenance retained"],
        },
    },
    "global_requirements": [
        "all selected mappings belong to the requested batch",
        "source record digest is current",
        "latest review is an independent approval bound to current source and comparison digests",
        "latest source-terms review independently approves ingestion and confirms terms were checked",
        "no selected mapping or source record has already been promoted",
        "dependencies are resolvable in the current registry or within selected new mappings",
    ],
    "warnings_not_blockers": [
        "partial-batch selections are allowed but explicitly scoped",
        "redistribution/derivative restrictions are reported but do not imply permission to redistribute",
        "missing recommended metadata can lower interpretability without claiming biological invalidity",
    ],
}


def _promotion_readiness_evaluate(db: Session, batch: BiologicalNetworkImportBatch, mapping_ids: list[str]):
    """Read-only preflight shared by dry-run endpoint and actual promotion route."""
    blockers: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    record_results: list[dict[str, Any]] = []
    mappings: list[BiologicalNetworkImportMapping] = []

    def block(code: str, message: str, mapping_id: str | None = None, entity_type: str | None = None):
        blockers.append({"code": code, "message": message, "mapping_id": mapping_id, "entity_type": entity_type})

    source_bridge = db.scalar(select(BiologicalExternalStagingBridge).where(
        BiologicalExternalStagingBridge.import_id == batch.import_id).limit(1))
    digest_basis = ({"records": batch.staged_records, "mapping_profile": batch.mapping_profile or {}}
                    if source_bridge is not None else batch.staged_records)
    computed_batch_digest = sha256_hex(canonical_json(digest_basis))
    if computed_batch_digest != batch.payload_digest:
        block("batch_payload_digest_mismatch", "The staged batch payload no longer matches its recorded immutable payload digest.")
    external_snapshot_summary = None
    if source_bridge is not None:
        fetch = db.get(BiologicalExternalReferenceFetch, source_bridge.fetch_id)
        external_snapshot_summary = {
            "bridge_id": source_bridge.bridge_id, "fetch_id": source_bridge.fetch_id,
            "source_catalog": source_bridge.source_catalog, "source_release": source_bridge.source_release,
            "source_response_digest": source_bridge.source_response_digest,
            "staged_payload_digest": source_bridge.staged_payload_digest,
            "transform_version": source_bridge.transform_version,
        }
        if source_bridge.staged_payload_digest != batch.payload_digest:
            block("bridge_batch_digest_mismatch", "The external staging bridge digest differs from the import batch payload digest.")
        if fetch is None or fetch.fetch_status != "success" or fetch.response_digest != source_bridge.source_response_digest:
            block("external_snapshot_digest_mismatch", "The referenced external fetch snapshot is missing, unsuccessful, or no longer matches the bridge response digest.")
        elif fetch.response_json is None or sha256_hex(canonical_json(fetch.response_json)) != fetch.response_digest:
            block("external_snapshot_payload_digest_mismatch", "The stored external response JSON no longer matches its recorded response digest.")
        elif fetch.source_catalog != source_bridge.source_catalog or fetch.source_release != source_bridge.source_release:
            block("external_snapshot_metadata_mismatch", "External snapshot source catalog or release differs from the immutable bridge metadata.")
        profile = batch.mapping_profile or {}
        if profile.get("source_fetch_id") != source_bridge.fetch_id:
            block("external_snapshot_profile_mismatch", "The import mapping profile does not identify the bridge's original external fetch snapshot.")
        if profile.get("source_catalog") != source_bridge.source_catalog:
            block("external_snapshot_catalog_profile_mismatch", "The import mapping profile catalog differs from the source bridge catalog.")

    if not mapping_ids:
        block("empty_selection", "At least one mapping must be selected.")
    if len(mapping_ids) != len(set(mapping_ids)):
        block("duplicate_mapping_ids", "The selection contains duplicate mapping IDs.")

    seen_records: dict[int, str] = {}
    planned_ids: dict[str, dict[str, str]] = {"node": {}, "edge": {}, "evidence": {}}
    new_entity_dependencies: dict[str, dict[str, str]] = {"node": {}, "edge": {}, "evidence": {}}

    for mapping_id in mapping_ids:
        mapping = db.get(BiologicalNetworkImportMapping, mapping_id)
        if mapping is None:
            block("mapping_not_found", f"Mapping {mapping_id} does not exist.", mapping_id)
            continue
        if mapping.import_id != batch.import_id:
            block("wrong_import_batch", f"Mapping {mapping_id} belongs to another import batch.", mapping_id, mapping.canonical_entity_type)
            continue
        mappings.append(mapping)
        entity_type = mapping.canonical_entity_type
        row_result = {"mapping_id": mapping.mapping_id, "record_index": mapping.record_index,
                      "entity_type": entity_type, "mapping_status": mapping.mapping_status,
                      "checks": [], "dependencies": [], "ready": True}

        if mapping.record_index in seen_records:
            block("duplicate_source_record_selection", f"Source record index {mapping.record_index} is selected by more than one mapping.", mapping.mapping_id, entity_type)
        else:
            seen_records[mapping.record_index] = mapping.mapping_id

        if mapping.mapping_status not in {"new", "matched"}:
            block("mapping_status_not_promotable", f"Mapping status '{mapping.mapping_status}' is not promotable.", mapping.mapping_id, entity_type)
        else:
            row_result["checks"].append("mapping_status_promotable")

        if mapping.record_index < 0 or mapping.record_index >= len(batch.staged_records):
            block("source_record_missing", "Mapping points outside the staged source batch.", mapping.mapping_id, entity_type)
            current_digest = None
        else:
            current_digest = _mapping_record_digest(batch.staged_records[mapping.record_index])
            if current_digest != mapping.source_record_digest:
                block("source_digest_stale", "The staged source record no longer matches the mapping digest.", mapping.mapping_id, entity_type)
            else:
                row_result["checks"].append("source_digest_current")

        latest = _latest_mapping_review(db, mapping.mapping_id)
        if latest is None:
            block("independent_mapping_approval_missing", "No curator review exists for this mapping.", mapping.mapping_id, entity_type)
        elif latest.decision != "approve":
            block("mapping_not_approved", f"Latest mapping decision is '{latest.decision}', not 'approve'.", mapping.mapping_id, entity_type)
        elif latest.reviewed_by == mapping.created_by:
            block("mapping_review_not_independent", "Mapping author cannot approve their own mapping.", mapping.mapping_id, entity_type)
        else:
            try:
                comparison = _mapping_review_comparison(db, mapping)
                if (latest.source_record_digest != current_digest
                        or latest.source_record_digest != comparison["source_record_digest"]
                        or latest.comparison_digest != comparison["comparison_digest"]):
                    block("mapping_review_digest_stale", "The latest approval is not bound to the current source and comparison digests.", mapping.mapping_id, entity_type)
                else:
                    row_result["checks"].append("independent_approval_digest_bound")
            except HTTPException as exc:
                block("mapping_comparison_unavailable", str(exc.detail), mapping.mapping_id, entity_type)

        existing_lineage = db.scalar(select(BiologicalNetworkProvenanceLineage.lineage_id).where(
            BiologicalNetworkProvenanceLineage.mapping_id == mapping.mapping_id).limit(1))
        if existing_lineage:
            block("mapping_already_promoted", "This mapping already has provenance lineage and cannot be promoted again.", mapping.mapping_id, entity_type)

        prior_record_lineage = db.scalar(
            select(BiologicalNetworkProvenanceLineage.lineage_id)
            .join(BiologicalNetworkImportMapping, BiologicalNetworkImportMapping.mapping_id == BiologicalNetworkProvenanceLineage.mapping_id)
            .where(BiologicalNetworkImportMapping.import_id == batch.import_id,
                   BiologicalNetworkImportMapping.record_index == mapping.record_index).limit(1)
        )
        if prior_record_lineage:
            block("source_record_already_promoted", "Another mapping for this source record already has canonical lineage.", mapping.mapping_id, entity_type)

        canonical_id = mapping.canonical_entity_id
        validated = None
        if mapping.mapping_status == "matched":
            if not canonical_id:
                block("matched_entity_id_missing", "Matched mapping has no canonical entity ID.", mapping.mapping_id, entity_type)
            else:
                target = {"node": db.get(BiologicalNetworkNode, canonical_id),
                          "edge": db.get(BiologicalNetworkEdge, canonical_id),
                          "evidence": db.get(BiologicalNetworkEvidence, canonical_id)}.get(entity_type)
                if target is None:
                    block("matched_entity_missing", f"Matched canonical {entity_type} '{canonical_id}' no longer exists.", mapping.mapping_id, entity_type)
                else:
                    row_result["checks"].append("matched_entity_exists")
        elif mapping.mapping_status == "new":
            try:
                validated, canonical_id = _validate_import_mapping_payload(mapping)
                if canonical_id in planned_ids.get(entity_type, {}):
                    block("duplicate_proposed_canonical_id", f"Canonical ID '{canonical_id}' is proposed more than once in this selection.", mapping.mapping_id, entity_type)
                else:
                    planned_ids[entity_type][canonical_id] = mapping.mapping_id
                existing = {"node": db.get(BiologicalNetworkNode, canonical_id),
                            "edge": db.get(BiologicalNetworkEdge, canonical_id),
                            "evidence": db.get(BiologicalNetworkEvidence, canonical_id)}[entity_type]
                if existing is not None:
                    block("canonical_id_already_exists", f"Proposed canonical ID '{canonical_id}' already exists; use a reviewed matched mapping.", mapping.mapping_id, entity_type)
                else:
                    row_result["checks"].append("proposed_payload_valid_and_id_available")
                new_entity_dependencies[entity_type][canonical_id] = mapping.mapping_id
                if entity_type == "node":
                    node_type = getattr(validated, "node_type", None)
                    if node_type in {"gene", "protein", "metabolite", "cell_type"} and not getattr(validated, "taxon_id", None):
                        warnings.append({"code": "taxon_id_not_supplied", "message": "A taxon_id is recommended for this biological node type.", "mapping_id": mapping.mapping_id})
                    if not getattr(validated, "identifiers", []):
                        warnings.append({"code": "external_identifiers_not_supplied", "message": "No external cross-reference identifier was supplied for this new node.", "mapping_id": mapping.mapping_id})
            except HTTPException as exc:
                block("proposed_payload_invalid", str(exc.detail), mapping.mapping_id, entity_type)

        row_result["canonical_entity_id"] = canonical_id
        row_result["ready"] = not any(item.get("mapping_id") == mapping.mapping_id for item in blockers)
        record_results.append(row_result)

    # Source-terms decision applies to the import batch and must be independent.
    license_review = db.scalar(select(BiologicalNetworkImportLicenseReview).where(
        BiologicalNetworkImportLicenseReview.import_id == batch.import_id
    ).order_by(BiologicalNetworkImportLicenseReview.created_at.desc(), BiologicalNetworkImportLicenseReview.review_id.desc()).limit(1))
    license_summary = None
    if license_review is None:
        block("source_terms_review_missing", "An independent source-terms review is required.")
    else:
        license_summary = {"review_id": license_review.review_id, "decision": license_review.decision,
                           "reviewed_by": license_review.reviewed_by, "terms_checked": license_review.terms_checked,
                           "ingestion_permitted": license_review.ingestion_permitted,
                           "redistribution_allowed": license_review.redistribution_allowed,
                           "derivative_allowed": license_review.derivative_allowed,
                           "attribution_required": license_review.attribution_required}
        if license_review.reviewed_by == batch.created_by:
            block("source_terms_review_not_independent", "Import author cannot approve the source terms for the same batch.")
        if license_review.decision != "approved_for_ingestion" or not license_review.terms_checked or not license_review.ingestion_permitted:
            block("source_ingestion_permission_not_approved", "Latest source-terms assessment does not approve checked ingestion permission.")
        else:
            if not license_review.redistribution_allowed:
                warnings.append({"code": "redistribution_not_permitted", "message": "This approval does not grant redistribution rights."})
            if not license_review.derivative_allowed:
                warnings.append({"code": "derivative_rights_not_confirmed", "message": "This approval does not grant derivative-work rights."})
            if license_review.attribution_required and not license_review.attribution_text.strip():
                block("required_attribution_missing", "The source terms require attribution, but no attribution text is recorded.")

    # Resolve edges and evidence against existing records or new mappings in this selection.
    dependency_order = {"node": 0, "edge": 1, "evidence": 2}
    for mapping in sorted(mappings, key=lambda item: (dependency_order.get(item.canonical_entity_type, 9), item.record_index, item.mapping_id)):
        if mapping.mapping_status != "new":
            continue
        try:
            validated, canonical_id = _validate_import_mapping_payload(mapping)
        except HTTPException:
            continue
        deps = []
        if mapping.canonical_entity_type == "edge":
            for field_name in ("source_node_id", "target_node_id"):
                dep_id = getattr(validated, field_name)
                exists = db.get(BiologicalNetworkNode, dep_id) is not None
                selected_mapping_id = new_entity_dependencies["node"].get(dep_id)
                selected = selected_mapping_id is not None
                selected_blocked = selected and any(x.get("mapping_id") == selected_mapping_id for x in blockers)
                resolved = exists or (selected and not selected_blocked)
                resolution = "canonical_registry" if exists else ("selected_new_mapping" if selected and not selected_blocked else ("selected_mapping_blocked" if selected else "missing"))
                deps.append({"field": field_name, "entity_id": dep_id, "resolved": resolved, "resolution": resolution,
                             "dependency_mapping_id": selected_mapping_id})
                if not exists and not selected:
                    block("edge_endpoint_unresolved", f"Edge dependency '{field_name}' references node '{dep_id}' that is neither canonical nor selected as a new node.", mapping.mapping_id, "edge")
                elif selected_blocked:
                    block("dependency_mapping_not_ready", f"Edge dependency node '{dep_id}' has its own readiness blockers.", mapping.mapping_id, "edge")
            if validated.source_node_id == validated.target_node_id:
                block("edge_self_loop", "Self-loop edges are not permitted.", mapping.mapping_id, "edge")
        elif mapping.canonical_entity_type == "evidence":
            edge_id = mapping.proposed_payload.get("edge_id")
            exists = bool(edge_id and db.get(BiologicalNetworkEdge, edge_id) is not None)
            selected_mapping_id = new_entity_dependencies["edge"].get(edge_id)
            selected = selected_mapping_id is not None
            selected_blocked = selected and any(x.get("mapping_id") == selected_mapping_id for x in blockers)
            resolved = exists or (selected and not selected_blocked)
            resolution = "canonical_registry" if exists else ("selected_new_mapping" if selected and not selected_blocked else ("selected_mapping_blocked" if selected else "missing"))
            deps.append({"field": "edge_id", "entity_id": edge_id, "resolved": resolved,
                         "resolution": resolution, "dependency_mapping_id": selected_mapping_id})
            if not exists and not selected:
                block("evidence_edge_unresolved", f"Evidence references edge '{edge_id}' that is neither canonical nor selected as a new edge.", mapping.mapping_id, "evidence")
            elif selected_blocked:
                block("dependency_mapping_not_ready", f"Evidence dependency edge '{edge_id}' has its own readiness blockers.", mapping.mapping_id, "evidence")
        row = next((r for r in record_results if r["mapping_id"] == mapping.mapping_id), None)
        if row is not None:
            row["dependencies"] = deps
            row["ready"] = not any(item.get("mapping_id") == mapping.mapping_id for item in blockers)

    selected_unique = len(set(mapping_ids))
    full_batch_selected = all(index in seen_records for index in range(batch.record_count)) and len(seen_records) == batch.record_count
    if not full_batch_selected:
        warnings.append({"code": "partial_batch_scope", "message": "The dry-run covers a selected subset or does not cover every source-record index; records outside the selected scope are not being assessed.", "selected_mappings": selected_unique, "selected_source_records": len(seen_records), "source_records": batch.record_count})
    if len(mappings) != selected_unique:
        pass

    # Any blocker added after dependency evaluation must also mark its mapping row not ready.
    for row in record_results:
        row["ready"] = not any(item.get("mapping_id") == row["mapping_id"] for item in blockers)

    report = {
        "report_version": "4.4.0", "import_id": batch.import_id,
        "source": {"catalog": batch.source_catalog, "release": batch.source_release,
                   "payload_digest": batch.payload_digest, "record_count": batch.record_count},
        "scope": {"mapping_ids": list(mapping_ids), "mapping_count": selected_unique,
                  "unique_source_record_count": len(seen_records),
                  "full_batch_selected": full_batch_selected},
        "source_terms": license_summary,
        "external_snapshot": external_snapshot_summary,
        "policy_version": PROMOTION_POLICIES["policy_version"],
        "policy_digest": sha256_hex(canonical_json(PROMOTION_POLICIES)),
        "policy_snapshot": PROMOTION_POLICIES,
        "records": record_results,
        "blockers": blockers,
        "warnings": warnings,
        "readiness_status": "ready" if not blockers and len(mappings) == selected_unique else "blocked",
        "canonical_registry_mutated": False,
        "dry_run_only": True,
        "interpretation": "Readiness means the selected records satisfy MEDUSA ingestion controls at evaluation time. It does not validate biological truth, causal claims, legal compliance, or clinical utility.",
    }
    if len(mappings) != selected_unique:
        report["readiness_status"] = "blocked"
    return report


@app.post("/biological-network/imports/{import_id}/license-reviews", status_code=201, tags=["biological-network", "imports"])
def review_import_license(import_id: str, payload: BiologicalNetworkImportLicenseReviewCreate, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("curator", "admin"))):
    batch = db.get(BiologicalNetworkImportBatch, import_id)
    if batch is None:
        raise HTTPException(404, "Import batch not found")
    if batch.created_by == actor.username:
        raise HTTPException(403, "Independent source-terms review required")
    if db.get(BiologicalNetworkImportLicenseReview, payload.review_id):
        raise HTTPException(409, "License review ID already exists")
    item = BiologicalNetworkImportLicenseReview(import_id=import_id, **payload.model_dump(), reviewed_by=actor.username)
    db.add(item)
    add_audit(db, action="biological_network_import.license_reviewed", resource_type="biological_network_import", resource_id=import_id, reason="Independent curator recorded source terms and ingestion-permission assessment", actor_id=actor.username, details={"review_id": item.review_id, "decision": item.decision, "license_name": item.license_name, "ingestion_permitted": item.ingestion_permitted})
    db.commit(); db.refresh(item)
    return {"review_id": item.review_id, "import_id": item.import_id, "decision": item.decision, "license_name": item.license_name, "terms_checked": item.terms_checked, "ingestion_permitted": item.ingestion_permitted, "redistribution_allowed": item.redistribution_allowed, "derivative_allowed": item.derivative_allowed, "attribution_required": item.attribution_required, "reviewed_by": item.reviewed_by, "created_at": _iso(item.created_at), "warning": "This is an internal curator assessment, not legal advice or a guarantee of licensing compliance."}


@app.get("/biological-network/imports/{import_id}/license-reviews", tags=["biological-network", "imports"])
def list_import_license_reviews(import_id: str, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    if db.get(BiologicalNetworkImportBatch, import_id) is None:
        raise HTTPException(404, "Import batch not found")
    rows = db.scalars(select(BiologicalNetworkImportLicenseReview).where(BiologicalNetworkImportLicenseReview.import_id == import_id).order_by(BiologicalNetworkImportLicenseReview.created_at, BiologicalNetworkImportLicenseReview.review_id)).all()
    return [{"review_id": x.review_id, "decision": x.decision, "license_name": x.license_name, "license_reference": x.license_reference, "terms_checked": x.terms_checked, "ingestion_permitted": x.ingestion_permitted, "redistribution_allowed": x.redistribution_allowed, "derivative_allowed": x.derivative_allowed, "attribution_required": x.attribution_required, "attribution_text": x.attribution_text, "reviewed_by": x.reviewed_by, "created_at": _iso(x.created_at)} for x in rows]


@app.get("/biological-network/imports/{import_id}/mapping-suggestions", tags=["biological-network", "imports"])
def suggest_import_mappings(import_id: str, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("researcher", "curator", "admin"))):
    """Produce local identifier/label candidates only; never changes the registry."""
    batch = db.get(BiologicalNetworkImportBatch, import_id)
    if batch is None:
        raise HTTPException(404, "Import batch not found")
    profile = batch.mapping_profile or {}
    identifier_path = str(profile.get("source_identifier_path", "id"))
    label_path = str(profile.get("label_path", "name"))
    namespace = str(profile.get("identifier_namespace", batch.source_catalog))

    def value_at(record, path):
        value = record
        for part in path.split("."):
            if not isinstance(value, dict) or part not in value:
                return None
            value = value[part]
        return value

    nodes = db.scalars(select(BiologicalNetworkNode)).all()
    suggestions = []
    for index, record in enumerate(batch.staged_records):
        source_identifier = value_at(record, identifier_path)
        label = value_at(record, label_path)
        if source_identifier is None:
            suggestions.append({"record_index": index, "source_identifier": None, "status": "unmapped", "candidates": []})
            continue
        source_identifier = str(source_identifier)
        exact = []
        label_candidates = []
        for node in nodes:
            for identifier in node.identifiers or []:
                if str(identifier.get("namespace", "")).casefold() == namespace.casefold() and str(identifier.get("value", "")).casefold() == source_identifier.casefold():
                    exact.append(node.node_id)
            if label and node.label.casefold() == str(label).casefold():
                label_candidates.append(node.node_id)
        exact = sorted(set(exact)); label_candidates = sorted(set(label_candidates))
        if len(exact) == 1:
            status, candidates = "exact_identifier", exact
        elif len(exact) > 1:
            status, candidates = "ambiguous", exact
        elif label_candidates:
            status, candidates = "label_candidate", label_candidates
        else:
            status, candidates = "unmatched", []
        suggestions.append({"record_index": index, "source_identifier": source_identifier, "label": label, "status": status, "candidates": candidates})
    return {"import_id": import_id, "source_catalog": batch.source_catalog, "source_release": batch.source_release, "mapping_profile_used": {"source_identifier_path": identifier_path, "label_path": label_path, "identifier_namespace": namespace}, "suggestions": suggestions, "registry_mutated": False, "warning": "Candidates are string-based hints, not semantic identity proof. Review taxon, identifier namespace, release, and biological context before mapping."}


@app.post("/biological-network/imports/{import_id}/mappings", status_code=201, tags=["biological-network", "imports"])
def create_import_mapping(import_id: str, payload: BiologicalNetworkImportMappingCreate, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("researcher", "curator", "admin"))):
    batch = db.get(BiologicalNetworkImportBatch, import_id)
    if batch is None:
        raise HTTPException(404, "Import batch not found")
    if payload.record_index >= len(batch.staged_records):
        raise HTTPException(422, "record_index is outside this import batch")
    if db.get(BiologicalNetworkImportMapping, payload.mapping_id):
        raise HTTPException(409, "Mapping ID already exists")
    record_digest = _mapping_record_digest(batch.staged_records[payload.record_index])
    item = BiologicalNetworkImportMapping(
        import_id=import_id, **payload.model_dump(), source_record_digest=record_digest,
        created_by=actor.username,
    )
    db.add(item)
    add_audit(db, action="biological_network_import.mapping_proposed", resource_type="biological_network_import", resource_id=import_id, reason="Canonical mapping proposal recorded; source batch remains immutable", actor_id=actor.username, details={"mapping_id": item.mapping_id, "record_index": item.record_index, "entity_type": item.canonical_entity_type, "mapping_status": item.mapping_status})
    db.commit(); db.refresh(item)
    return _mapping_status_payload(item)


@app.get("/biological-network/imports/{import_id}/mappings", tags=["biological-network", "imports"])
def list_import_mappings(import_id: str, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    if db.get(BiologicalNetworkImportBatch, import_id) is None:
        raise HTTPException(404, "Import batch not found")
    rows = db.scalars(select(BiologicalNetworkImportMapping).where(BiologicalNetworkImportMapping.import_id == import_id).order_by(BiologicalNetworkImportMapping.record_index, BiologicalNetworkImportMapping.created_at)).all()
    result = []
    for row in rows:
        latest = db.scalar(select(BiologicalNetworkImportMappingReview).where(BiologicalNetworkImportMappingReview.mapping_id == row.mapping_id).order_by(BiologicalNetworkImportMappingReview.created_at.desc(), BiologicalNetworkImportMappingReview.review_id.desc()).limit(1))
        result.append(_mapping_status_payload(row, latest))
    return result


@app.post("/biological-network/import-mappings/{mapping_id}/reviews", status_code=201, tags=["biological-network", "imports"])
def review_import_mapping(mapping_id: str, payload: BiologicalNetworkImportMappingReviewCreate, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("curator", "admin"))):
    mapping = db.get(BiologicalNetworkImportMapping, mapping_id)
    if mapping is None:
        raise HTTPException(404, "Import mapping not found")
    if mapping.created_by == actor.username:
        raise HTTPException(403, "Independent mapping review required")
    if db.get(BiologicalNetworkImportMappingReview, payload.review_id):
        raise HTTPException(409, "Mapping review ID already exists")
    comparison = _mapping_review_comparison(db, mapping)
    if payload.decision == "approve":
        _validate_mapping_for_approval(mapping, db)
    review = BiologicalNetworkImportMappingReview(
        **payload.model_dump(), mapping_id=mapping_id, reviewed_by=actor.username,
        source_record_digest=comparison["source_record_digest"],
        comparison_digest=comparison["comparison_digest"],
        reviewed_source_record=comparison["source_record"],
        reviewed_canonical_snapshot=comparison["canonical_entity"],
    )
    db.add(review)
    add_audit(db, action="biological_network_import.mapping_reviewed", resource_type="biological_network_import_mapping", resource_id=mapping_id, reason="Independent curator decision bound to exact source and canonical comparison digests", actor_id=actor.username, details={"review_id": review.review_id, "decision": review.decision, "source_record_digest": review.source_record_digest, "comparison_digest": review.comparison_digest})
    db.commit(); db.refresh(review)
    return {"review_id": review.review_id, "mapping_id": review.mapping_id, "decision": review.decision, "reviewed_by": review.reviewed_by, "source_record_digest": review.source_record_digest, "comparison_digest": review.comparison_digest, "created_at": _iso(review.created_at)}


@app.get("/biological-network/curation/queue", tags=["biological-network", "curation"])
def curator_review_queue(
    import_id: str | None = None,
    review_status: str = Query("pending", pattern="^(pending|approve|reject|request_changes|stale|all)$"),
    mapping_status: str | None = Query(None, pattern="^(new|matched|ambiguous|unmapped|conflict)$"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0, le=10000),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("curator", "admin")),
):
    query = select(BiologicalNetworkImportMapping)
    if import_id:
        if db.get(BiologicalNetworkImportBatch, import_id) is None:
            raise HTTPException(404, "Import batch not found")
        query = query.where(BiologicalNetworkImportMapping.import_id == import_id)
    if mapping_status:
        query = query.where(BiologicalNetworkImportMapping.mapping_status == mapping_status)
    rows = db.scalars(query.order_by(BiologicalNetworkImportMapping.created_at, BiologicalNetworkImportMapping.mapping_id)).all()
    items = [_mapping_quality_item(db, row) for row in rows]
    if review_status != "all":
        items = [item for item in items if item["review_status"] == review_status]
    total = len(items)
    page = items[offset:offset + limit]
    return {
        "items": page, "total": total, "limit": limit, "offset": offset,
        "review_status_filter": review_status, "mapping_status_filter": mapping_status,
        "summary": {
            "pending": sum(1 for item in items if item["review_status"] == "pending"),
            "stale": sum(1 for item in items if item["review_status"] == "stale"),
            "unresolved_mapping": sum(1 for item in items if item["mapping_status"] in {"ambiguous", "unmapped", "conflict"}),
        },
        "automatic_review": False, "automatic_promotion": False,
    }


@app.get("/biological-network/curation/mappings/{mapping_id}/comparison", tags=["biological-network", "curation"])
def curator_mapping_comparison(
    mapping_id: str, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("curator", "admin")),
):
    mapping = db.get(BiologicalNetworkImportMapping, mapping_id)
    if mapping is None:
        raise HTTPException(404, "Import mapping not found")
    comparison = _mapping_review_comparison(db, mapping)
    latest = _latest_mapping_review(db, mapping_id)
    state, _ = _mapping_review_state(db, mapping)
    return {**comparison, "review_status": state,
            "latest_review": ({"review_id": latest.review_id, "decision": latest.decision,
                               "reviewed_by": latest.reviewed_by, "source_record_digest": latest.source_record_digest,
                               "comparison_digest": latest.comparison_digest, "created_at": _iso(latest.created_at)}
                              if latest else None),
            "curator_instruction": "Compare the exact source snapshot and canonical candidate. The digest is required for the review decision."}


@app.post("/biological-network/curation/mappings/{mapping_id}/reviews", status_code=201, tags=["biological-network", "curation"])
def curator_workspace_review(
    mapping_id: str, payload: CuratorWorkspaceReviewCreate, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("curator", "admin")),
):
    mapping = db.get(BiologicalNetworkImportMapping, mapping_id)
    if mapping is None:
        raise HTTPException(404, "Import mapping not found")
    if mapping.created_by == actor.username:
        raise HTTPException(403, "Independent mapping review required")
    if db.get(BiologicalNetworkImportMappingReview, payload.review_id):
        raise HTTPException(409, "Mapping review ID already exists")
    comparison = _mapping_review_comparison(db, mapping)
    if payload.comparison_digest != comparison["comparison_digest"]:
        raise HTTPException(409, "Comparison digest is stale; reload the curator comparison before reviewing")
    if payload.decision == "approve":
        _validate_mapping_for_approval(mapping, db)
    review = BiologicalNetworkImportMappingReview(
        review_id=payload.review_id, mapping_id=mapping_id, decision=payload.decision,
        rationale=payload.rationale, reviewed_by=actor.username,
        source_record_digest=comparison["source_record_digest"],
        comparison_digest=comparison["comparison_digest"],
        reviewed_source_record=comparison["source_record"],
        reviewed_canonical_snapshot=comparison["canonical_entity"],
    )
    db.add(review)
    add_audit(db, action="biological_network_import.mapping_reviewed", resource_type="biological_network_import_mapping", resource_id=mapping_id, reason="Curator workspace decision bound to exact source and canonical comparison digests", actor_id=actor.username, details={"review_id": review.review_id, "decision": review.decision, "source_record_digest": review.source_record_digest, "comparison_digest": review.comparison_digest})
    db.commit(); db.refresh(review)
    return {"review_id": review.review_id, "mapping_id": mapping_id, "decision": review.decision,
            "reviewed_by": review.reviewed_by, "source_record_digest": review.source_record_digest,
            "comparison_digest": review.comparison_digest, "created_at": _iso(review.created_at)}


@app.post("/biological-network/imports/{import_id}/quality-reports", status_code=201, tags=["biological-network", "curation"])
def create_import_quality_report(
    import_id: str, payload: BatchQualityReportCreate, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("curator", "admin")),
):
    batch = db.get(BiologicalNetworkImportBatch, import_id)
    if batch is None:
        raise HTTPException(404, "Import batch not found")
    if db.get(BiologicalNetworkImportQualityReport, payload.report_id):
        raise HTTPException(409, "Quality report ID already exists")
    report, mapping_count = _build_batch_quality_report(db, batch)
    report_digest = sha256_hex(canonical_json(report))
    item = BiologicalNetworkImportQualityReport(
        report_id=payload.report_id, import_id=import_id, source_payload_digest=batch.payload_digest,
        report_digest=report_digest, mapping_count=mapping_count, quality_report=report,
        generated_by=actor.username,
    )
    db.add(item)
    add_audit(db, action="biological_network_import.quality_report_generated", resource_type="biological_network_import", resource_id=import_id, reason="Append-only batch process-quality report generated", actor_id=actor.username, details={"report_id": item.report_id, "report_digest": report_digest, "mapping_count": mapping_count})
    db.commit(); db.refresh(item)
    return _quality_report_payload(item)


def _quality_report_payload(item):
    return {"report_id": item.report_id, "import_id": item.import_id,
            "source_payload_digest": item.source_payload_digest, "report_digest": item.report_digest,
            "mapping_count": item.mapping_count, "quality_report": item.quality_report,
            "generated_by": item.generated_by, "created_at": _iso(item.created_at),
            "interpretation": "Import workflow metrics are not a biological quality score."}


@app.get("/biological-network/imports/{import_id}/quality-reports", tags=["biological-network", "curation"])
def list_import_quality_reports(
    import_id: str, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("curator", "admin")),
):
    if db.get(BiologicalNetworkImportBatch, import_id) is None:
        raise HTTPException(404, "Import batch not found")
    rows = db.scalars(select(BiologicalNetworkImportQualityReport).where(
        BiologicalNetworkImportQualityReport.import_id == import_id
    ).order_by(BiologicalNetworkImportQualityReport.created_at.desc(), BiologicalNetworkImportQualityReport.report_id)).all()
    return [_quality_report_payload(row) for row in rows]


@app.get("/biological-network/quality-reports/{report_id}", tags=["biological-network", "curation"])
def read_import_quality_report(
    report_id: str, format: str = Query("json", pattern="^(json|csv)$"),
    db: Session = Depends(get_session), actor: Actor = Depends(require_roles("curator", "admin")),
):
    item = db.get(BiologicalNetworkImportQualityReport, report_id)
    if item is None:
        raise HTTPException(404, "Quality report not found")
    if format == "json":
        return _quality_report_payload(item)
    output = io.StringIO(newline="")
    source_meta = item.quality_report.get("source", {})
    writer = csv.DictWriter(output, fieldnames=["source_catalog", "source_release", "source_payload_digest", "record_index", "mapping_id", "source_identifier", "mapping_status", "review_status", "reviewed_by", "review_rationale", "source_record_digest", "workflow_reason", "promoted", "issue_codes"])
    writer.writeheader()
    def csv_safe(value):
        text_value = "" if value is None else str(value)
        if text_value.startswith(("=", "+", "-", "@", "\t", "\r")):
            return "'" + text_value
        return text_value
    for record in item.quality_report.get("records", []):
        writer.writerow({
            "source_catalog": csv_safe(source_meta.get("catalog")),
            "source_release": csv_safe(source_meta.get("release")),
            "source_payload_digest": csv_safe(source_meta.get("payload_digest")),
            "record_index": record.get("record_index"),
            "mapping_id": csv_safe(record.get("mapping_id")),
            "source_identifier": csv_safe(record.get("source_identifier")),
            "mapping_status": csv_safe(record.get("mapping_status")),
            "review_status": csv_safe(record.get("review_status")),
            "reviewed_by": csv_safe(record.get("reviewed_by")),
            "review_rationale": csv_safe(record.get("review_rationale")),
            "source_record_digest": csv_safe(record.get("source_record_digest")),
            "workflow_reason": csv_safe(record.get("workflow_reason")),
            "promoted": csv_safe(record.get("promoted")),
            "issue_codes": csv_safe(";".join(record.get("issue_codes", []))),
        })
    safe_filename = re.sub(r"[^A-Za-z0-9._-]+", "_", report_id).strip("._") or "quality-report"
    return Response(content=output.getvalue(), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{safe_filename}.csv"'})


def _promotion_readiness_payload(item: BiologicalNetworkPromotionReadinessEvaluation):
    return {"evaluation_id": item.evaluation_id, "import_id": item.import_id,
            "source_payload_digest": item.source_payload_digest, "evaluation_digest": item.evaluation_digest,
            "readiness_status": item.readiness_status, "mapping_count": item.mapping_count,
            "mapping_ids": item.mapping_ids, "evaluation_report": item.evaluation_report,
            "created_by": item.created_by, "created_at": _iso(item.created_at),
            "canonical_registry_mutated": False, "dry_run_only": True}



def _promotion_plan_basis(plan: BiologicalNetworkPromotionExecutionPlan) -> dict[str, Any]:
    return {
        "plan_id": plan.plan_id, "import_id": plan.import_id,
        "evaluation_id": plan.evaluation_id, "evaluation_digest": plan.evaluation_digest,
        "source_payload_digest": plan.source_payload_digest,
        "mapping_ids": plan.mapping_ids, "mapping_count": plan.mapping_count,
        "contract_version": "4.4.0",
    }


def _promotion_plan_payload(plan: BiologicalNetworkPromotionExecutionPlan) -> dict[str, Any]:
    valid = sha256_hex(canonical_json(_promotion_plan_basis(plan))) == plan.plan_digest
    return {
        "plan_id": plan.plan_id, "import_id": plan.import_id,
        "evaluation_id": plan.evaluation_id, "evaluation_digest": plan.evaluation_digest,
        "source_payload_digest": plan.source_payload_digest,
        "mapping_ids": plan.mapping_ids, "mapping_count": plan.mapping_count,
        "plan_digest": plan.plan_digest, "plan_digest_valid": valid,
        "created_by": plan.created_by, "created_at": _iso(plan.created_at),
        "immutable": True,
    }


def _promotion_event_basis(*, event_id: str, execution_id: str, plan_id: str, import_id: str,
                           sequence_no: int, event_type: str, event_payload: dict[str, Any],
                           previous_event_digest: str | None, created_by: str) -> dict[str, Any]:
    return {
        "event_id": event_id, "execution_id": execution_id, "plan_id": plan_id,
        "import_id": import_id, "sequence_no": sequence_no, "event_type": event_type,
        "event_payload": event_payload, "previous_event_digest": previous_event_digest,
        "created_by": created_by,
    }


def _append_promotion_event(db: Session, *, execution_id: str, plan: BiologicalNetworkPromotionExecutionPlan,
                            event_type: str, event_payload: dict[str, Any], actor_id: str):
    rows = db.scalars(select(BiologicalNetworkPromotionExecutionEvent).where(
        BiologicalNetworkPromotionExecutionEvent.execution_id == execution_id
    ).order_by(BiologicalNetworkPromotionExecutionEvent.sequence_no)).all()
    sequence_no = len(rows) + 1
    previous = rows[-1].event_digest if rows else None
    event_id = f"PEE-{hashlib.sha256(execution_id.encode('utf-8')).hexdigest()[:20]}-{sequence_no:06d}"
    basis = _promotion_event_basis(
        event_id=event_id, execution_id=execution_id, plan_id=plan.plan_id,
        import_id=plan.import_id, sequence_no=sequence_no, event_type=event_type,
        event_payload=event_payload, previous_event_digest=previous, created_by=actor_id,
    )
    item = BiologicalNetworkPromotionExecutionEvent(
        **basis, event_digest=sha256_hex(canonical_json(basis)),
    )
    db.add(item)
    db.flush()
    return item


def _utc_aware(value: datetime) -> datetime:
    """Normalize SQLite's naive datetimes and database-aware values to UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _release_promotion_lease(db: Session, plan_id: str, execution_id: str) -> bool:
    lease = db.get(BiologicalNetworkPromotionExecutionLease, plan_id)
    if lease is None or lease.execution_id != execution_id:
        return False
    db.delete(lease)
    db.flush()
    return True


def _promotion_execution_request_digest(*, plan_id: str, promotion_id: str, mapping_ids: list[str]) -> str:
    return sha256_hex(canonical_json({
        "plan_id": plan_id, "promotion_id": promotion_id,
        "mapping_ids": mapping_ids, "contract_version": "4.5.0",
    }))


def _promotion_ledger_backup_payload(db: Session) -> dict[str, Any]:
    plans = db.scalars(select(BiologicalNetworkPromotionExecutionPlan).order_by(
        BiologicalNetworkPromotionExecutionPlan.created_at, BiologicalNetworkPromotionExecutionPlan.plan_id
    )).all()
    plan_ids = [x.plan_id for x in plans]
    events = db.scalars(select(BiologicalNetworkPromotionExecutionEvent).where(
        BiologicalNetworkPromotionExecutionEvent.plan_id.in_(plan_ids)
    ).order_by(BiologicalNetworkPromotionExecutionEvent.execution_id,
               BiologicalNetworkPromotionExecutionEvent.sequence_no)).all() if plan_ids else []
    idempotency = db.scalars(select(BiologicalNetworkPromotionExecutionIdempotency).where(
        BiologicalNetworkPromotionExecutionIdempotency.plan_id.in_(plan_ids)
    ).order_by(BiologicalNetworkPromotionExecutionIdempotency.created_at,
               BiologicalNetworkPromotionExecutionIdempotency.idempotency_key)).all() if plan_ids else []
    snapshot = {
        "backup_schema_version": 1, "source_application_version": "4.63.0",
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "plans": [{
            "plan_id": x.plan_id, "import_id": x.import_id, "evaluation_id": x.evaluation_id,
            "evaluation_digest": x.evaluation_digest, "source_payload_digest": x.source_payload_digest,
            "mapping_ids": x.mapping_ids, "mapping_count": x.mapping_count,
            "plan_digest": x.plan_digest, "created_by": x.created_by, "created_at": _iso(x.created_at),
        } for x in plans],
        "events": [{
            "event_id": x.event_id, "execution_id": x.execution_id, "plan_id": x.plan_id,
            "import_id": x.import_id, "sequence_no": x.sequence_no, "event_type": x.event_type,
            "event_payload": x.event_payload, "previous_event_digest": x.previous_event_digest,
            "event_digest": x.event_digest, "created_by": x.created_by, "created_at": _iso(x.created_at),
        } for x in events],
        "idempotency_keys": [{
            "idempotency_key": x.idempotency_key, "plan_id": x.plan_id,
            "execution_id": x.execution_id, "request_digest": x.request_digest,
            "created_by": x.created_by, "created_at": _iso(x.created_at),
        } for x in idempotency],
        "operational_leases_included": False,
        "restore_prerequisites": [
            "The referenced import batches, readiness evaluations, and canonical registry data must already exist in the target database.",
            "This archive restores only the promotion execution ledger and idempotency records, not the full MEDUSA database.",
            "Interrupted executions must be reconciled after restoration; ephemeral execution leases are intentionally not restored.",
        ],
    }
    return {**snapshot, "backup_digest": sha256_hex(canonical_json(snapshot))}


def _parse_backup_datetime(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return _utc_aware(parsed)


def _verify_backup_payload(payload: dict[str, Any]) -> tuple[bool, list[str]]:
    errors: list[str] = []
    if payload.get("backup_schema_version") != 1:
        errors.append("unsupported_backup_schema_version")
    supplied_digest = payload.get("backup_digest")
    snapshot = {k: v for k, v in payload.items() if k != "backup_digest"}
    if not isinstance(supplied_digest, str) or sha256_hex(canonical_json(snapshot)) != supplied_digest:
        errors.append("backup_digest_mismatch")
    for key in ("plans", "events", "idempotency_keys"):
        if not isinstance(payload.get(key), list):
            errors.append(f"invalid_{key}_collection")
    if errors:
        return False, errors
    plans: dict[str, BiologicalNetworkPromotionExecutionPlan] = {}
    for item in payload["plans"]:
        try:
            plan = BiologicalNetworkPromotionExecutionPlan(
                plan_id=item["plan_id"], import_id=item["import_id"], evaluation_id=item["evaluation_id"],
                evaluation_digest=item["evaluation_digest"], source_payload_digest=item["source_payload_digest"],
                mapping_ids=item["mapping_ids"], mapping_count=item["mapping_count"],
                plan_digest=item["plan_digest"], created_by=item["created_by"],
                created_at=_parse_backup_datetime(item["created_at"])
            )
            if sha256_hex(canonical_json(_promotion_plan_basis(plan))) != plan.plan_digest:
                errors.append(f"invalid_plan_digest:{plan.plan_id}")
            if plan.plan_id in plans:
                errors.append(f"duplicate_plan_id:{plan.plan_id}")
            plans[plan.plan_id] = plan
        except (KeyError, TypeError, ValueError) as exc:
            errors.append(f"invalid_plan_record:{type(exc).__name__}")
    grouped: dict[str, list[dict[str, Any]]] = {}
    for item in payload["events"]:
        try:
            plan = plans.get(item["plan_id"])
            if plan is None:
                errors.append(f"event_missing_plan:{item.get('event_id', 'unknown')}")
                continue
            if item.get("import_id") != plan.import_id:
                errors.append(f"event_import_plan_mismatch:{item.get('event_id', 'unknown')}")
            basis = _promotion_event_basis(
                event_id=item["event_id"], execution_id=item["execution_id"],
                plan_id=item["plan_id"], import_id=item["import_id"],
                sequence_no=item["sequence_no"], event_type=item["event_type"],
                event_payload=item["event_payload"],
                previous_event_digest=item.get("previous_event_digest"), created_by=item["created_by"],
            )
            if sha256_hex(canonical_json(basis)) != item["event_digest"]:
                errors.append(f"invalid_event_digest:{item['event_id']}")
            grouped.setdefault(item["execution_id"], []).append(item)
        except (KeyError, TypeError, ValueError) as exc:
            errors.append(f"invalid_event_record:{type(exc).__name__}")
    for execution_id, rows in grouped.items():
        rows.sort(key=lambda x: x["sequence_no"])
        previous = None
        terminal_types = {"completed", "blocked", "failed", "reconciled_completed",
                          "reconciled_no_mutation", "reconciled_partial"}
        for expected, item in enumerate(rows, start=1):
            if item["sequence_no"] != expected or item.get("previous_event_digest") != previous:
                errors.append(f"invalid_event_chain:{execution_id}")
                break
            if expected == 1 and item.get("event_type") != "started":
                errors.append(f"missing_execution_start:{execution_id}")
            if expected > 1 and item.get("event_type") == "started":
                errors.append(f"duplicate_execution_start:{execution_id}")
            if expected < len(rows) and item.get("event_type") in terminal_types:
                errors.append(f"event_after_terminal:{execution_id}")
            if item.get("plan_id") != rows[0].get("plan_id") or item.get("import_id") != rows[0].get("import_id"):
                errors.append(f"execution_scope_changed:{execution_id}")
            previous = item["event_digest"]
    seen_idempotency_keys: set[str] = set()
    seen_idempotency_execution_ids: set[str] = set()
    for item in payload["idempotency_keys"]:
        key = item.get("idempotency_key", "unknown")
        if key in seen_idempotency_keys:
            errors.append(f"duplicate_idempotency_key:{key}")
        seen_idempotency_keys.add(key)
        execution_id = item.get("execution_id")
        if execution_id in seen_idempotency_execution_ids:
            errors.append(f"duplicate_idempotency_execution_id:{execution_id}")
        seen_idempotency_execution_ids.add(execution_id)
        if item.get("plan_id") not in plans:
            errors.append(f"idempotency_missing_plan:{key}")
        if not isinstance(item.get("request_digest"), str) or len(item["request_digest"]) != 64:
            errors.append(f"invalid_idempotency_digest:{key}")
        start_rows = [row for row in grouped.get(item.get("execution_id"), [])
                      if row.get("sequence_no") == 1 and row.get("event_type") == "started"]
        if len(start_rows) != 1:
            errors.append(f"idempotency_missing_execution_start:{key}")
        elif (start_rows[0].get("plan_id") != item.get("plan_id")
              or start_rows[0].get("event_payload", {}).get("idempotency_key") != key
              or start_rows[0].get("event_payload", {}).get("request_digest") != item.get("request_digest")):
            errors.append(f"idempotency_start_mismatch:{key}")
    return not errors, errors


def _promotion_execution_state(db: Session, execution_id: str) -> dict[str, Any]:
    rows = db.scalars(select(BiologicalNetworkPromotionExecutionEvent).where(
        BiologicalNetworkPromotionExecutionEvent.execution_id == execution_id
    ).order_by(BiologicalNetworkPromotionExecutionEvent.sequence_no)).all()
    if not rows:
        raise HTTPException(404, "Promotion execution not found")
    valid = True
    previous = None
    for expected, row in enumerate(rows, start=1):
        basis = _promotion_event_basis(
            event_id=row.event_id, execution_id=row.execution_id, plan_id=row.plan_id,
            import_id=row.import_id, sequence_no=row.sequence_no, event_type=row.event_type,
            event_payload=row.event_payload, previous_event_digest=row.previous_event_digest,
            created_by=row.created_by,
        )
        if row.sequence_no != expected or row.previous_event_digest != previous or sha256_hex(canonical_json(basis)) != row.event_digest:
            valid = False
        previous = row.event_digest
    terminal = {"completed", "blocked", "failed", "reconciled_completed", "reconciled_no_mutation", "reconciled_partial"}
    last = rows[-1]
    status = last.event_type if last.event_type in terminal else "interrupted"
    if not valid:
        status = "integrity_error"
    promoted_items = [row.event_payload for row in rows if row.event_type == "item_promoted"]
    start = rows[0]
    if start.event_type != "started" or any(row.plan_id != start.plan_id or row.import_id != start.import_id for row in rows):
        valid = False
    if any(row.event_type in terminal for row in rows[:-1]):
        valid = False
    last_mutation_flag = bool(last.event_payload.get("registry_mutated", False))
    plan = db.get(BiologicalNetworkPromotionExecutionPlan, start.plan_id)
    plan_digest_valid = bool(plan and _promotion_plan_payload(plan)["plan_digest_valid"])
    return {
        "execution_id": execution_id, "plan_id": start.plan_id, "import_id": start.import_id,
        "status": status, "event_count": len(rows), "event_chain_valid": valid,
        "plan_digest_valid": plan_digest_valid,
        "promotion_id": start.event_payload.get("promotion_id"),
        "mapping_ids": start.event_payload.get("mapping_ids", []),
        "promoted_items": promoted_items,
        "registry_mutated": any(bool(item.get("registry_entity_created")) for item in promoted_items) or last_mutation_flag,
        "last_event_type": last.event_type,
        "last_event_at": _iso(last.created_at),
        "lease": (lambda lease: {"present": True, "execution_id": lease.execution_id,
                                 "matches_execution": lease.execution_id == execution_id,
                                 "lease_expires_at": _iso(lease.lease_expires_at),
                                 "expired": _utc_aware(lease.lease_expires_at) <= datetime.now(timezone.utc)}
                  if lease is not None else {"present": False, "expired": False})(
                      db.get(BiologicalNetworkPromotionExecutionLease, start.plan_id)),
        "events": [{
            "event_id": row.event_id, "sequence_no": row.sequence_no,
            "event_type": row.event_type, "event_payload": row.event_payload,
            "previous_event_digest": row.previous_event_digest,
            "event_digest": row.event_digest, "created_by": row.created_by,
            "created_at": _iso(row.created_at),
        } for row in rows],
        "interpretation": "Execution status is derived from immutable hash-chained events. An interrupted execution is not automatically retried; reconcile before starting another attempt.",
    }


@app.post("/biological-network/imports/{import_id}/promotion-plans", status_code=201, tags=["biological-network", "promotion-ledger"])
def create_promotion_execution_plan(
    import_id: str, payload: PromotionExecutionPlanCreate, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("curator", "admin")),
):
    batch = db.get(BiologicalNetworkImportBatch, import_id)
    if batch is None:
        raise HTTPException(404, "Import batch not found")
    if db.get(BiologicalNetworkPromotionExecutionPlan, payload.plan_id):
        raise HTTPException(409, "Promotion execution plan ID already exists")
    evaluation = db.get(BiologicalNetworkPromotionReadinessEvaluation, payload.evaluation_id)
    if evaluation is None or evaluation.import_id != import_id:
        raise HTTPException(404, "Readiness evaluation for this import was not found")
    if evaluation.evaluation_digest != payload.evaluation_digest or sha256_hex(canonical_json(evaluation.evaluation_report)) != evaluation.evaluation_digest:
        raise HTTPException(409, "Readiness evaluation digest is invalid or does not match the supplied digest")
    if evaluation.readiness_status != "ready":
        raise HTTPException(409, "Only a ready evaluation can be converted into an execution plan")
    if evaluation.source_payload_digest != batch.payload_digest:
        raise HTTPException(409, "Readiness evaluation belongs to an outdated source payload")
    current_report = _promotion_readiness_evaluate(db, batch, evaluation.mapping_ids)
    current_digest = sha256_hex(canonical_json(current_report))
    if current_report["readiness_status"] != "ready" or current_digest != evaluation.evaluation_digest:
        raise HTTPException(409, "Readiness conditions changed after evaluation; run a new dry-run")
    plan = BiologicalNetworkPromotionExecutionPlan(
        plan_id=payload.plan_id, import_id=import_id, evaluation_id=evaluation.evaluation_id,
        evaluation_digest=evaluation.evaluation_digest, source_payload_digest=batch.payload_digest,
        mapping_ids=list(evaluation.mapping_ids), mapping_count=len(evaluation.mapping_ids),
        plan_digest="0" * 64, created_by=actor.username,
    )
    plan.plan_digest = sha256_hex(canonical_json(_promotion_plan_basis(plan)))
    db.add(plan)
    add_audit(db, action="biological_network_import.promotion_plan_created",
              resource_type="biological_network_import", resource_id=import_id,
              reason="Immutable execution plan bound to a current ready evaluation",
              actor_id=actor.username,
              details={"plan_id": plan.plan_id, "evaluation_id": evaluation.evaluation_id,
                       "evaluation_digest": evaluation.evaluation_digest, "mapping_count": plan.mapping_count,
                       "plan_digest": plan.plan_digest})
    db.commit(); db.refresh(plan)
    return _promotion_plan_payload(plan)


@app.get("/biological-network/imports/{import_id}/promotion-plans", tags=["biological-network", "promotion-ledger"])
def list_promotion_execution_plans(
    import_id: str, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    if db.get(BiologicalNetworkImportBatch, import_id) is None:
        raise HTTPException(404, "Import batch not found")
    rows = db.scalars(select(BiologicalNetworkPromotionExecutionPlan).where(
        BiologicalNetworkPromotionExecutionPlan.import_id == import_id
    ).order_by(BiologicalNetworkPromotionExecutionPlan.created_at, BiologicalNetworkPromotionExecutionPlan.plan_id)).all()
    return [_promotion_plan_payload(row) for row in rows]


@app.get("/biological-network/promotion-plans/{plan_id}", tags=["biological-network", "promotion-ledger"])
def read_promotion_execution_plan(
    plan_id: str, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    plan = db.get(BiologicalNetworkPromotionExecutionPlan, plan_id)
    if plan is None:
        raise HTTPException(404, "Promotion execution plan not found")
    return _promotion_plan_payload(plan)


@app.post("/biological-network/promotion-plans/{plan_id}/execute", status_code=201, tags=["biological-network", "promotion-ledger"])
def execute_promotion_plan(
    plan_id: str, payload: PromotionExecutionCreate, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("curator", "admin")),
    idempotency_header: str | None = Header(default=None, alias="Idempotency-Key"),
):
    # Row-level lock serializes plan claims on PostgreSQL. The unique lease PK
    # remains the cross-dialect guard (including concurrent SQLite writers).
    plan = db.scalar(select(BiologicalNetworkPromotionExecutionPlan).where(
        BiologicalNetworkPromotionExecutionPlan.plan_id == plan_id
    ).with_for_update())
    if plan is None:
        raise HTTPException(404, "Promotion execution plan not found")
    if not _promotion_plan_payload(plan)["plan_digest_valid"]:
        raise HTTPException(409, "Execution plan digest is invalid")

    idempotency_key = idempotency_header or payload.idempotency_key or f"execution:{payload.execution_id}"
    if len(idempotency_key) > 200:
        raise HTTPException(422, "Idempotency-Key must be at most 200 characters")
    request_digest = _promotion_execution_request_digest(
        plan_id=plan_id, promotion_id=payload.promotion_id, mapping_ids=list(plan.mapping_ids)
    )
    prior_key = db.get(BiologicalNetworkPromotionExecutionIdempotency, idempotency_key)
    if prior_key is not None:
        if prior_key.request_digest != request_digest or prior_key.plan_id != plan_id:
            raise HTTPException(409, "Idempotency-Key was already used for a different promotion request")
        replay = _promotion_execution_state(db, prior_key.execution_id)
        return {**replay, "idempotent_replay": True}

    existing_execution = db.scalar(select(BiologicalNetworkPromotionExecutionEvent.execution_id).where(
        BiologicalNetworkPromotionExecutionEvent.execution_id == payload.execution_id
    ).limit(1))
    if existing_execution is not None:
        raise HTTPException(409, "Execution ID already exists; use its original Idempotency-Key to retrieve the result")

    lease = db.get(BiologicalNetworkPromotionExecutionLease, plan_id)
    if lease is not None:
        # A hard process exit can occur after the canonical transaction committed
        # but before the HTTP handler removed its lease. A terminal, valid ledger
        # proves the promotion transaction committed atomically; clear only the
        # ephemeral lease, never rerun the promotion.
        try:
            lease_state = _promotion_execution_state(db, lease.execution_id)
        except HTTPException:
            lease_state = {"status": "missing", "event_chain_valid": False}
        terminal_states = {"completed", "blocked", "failed", "reconciled_completed",
                           "reconciled_no_mutation", "reconciled_partial"}
        if lease_state["status"] in terminal_states and lease_state.get("event_chain_valid") is True:
            _release_promotion_lease(db, plan_id, lease.execution_id)
            db.commit()
            lease = None
        if lease is not None:
            expired = _utc_aware(lease.lease_expires_at) <= datetime.now(timezone.utc)
            detail = "Execution lease expired; reconcile the interrupted ledger before retrying" if expired else "This promotion plan is currently leased by another execution"
            raise HTTPException(409, detail)

    prior_execution_ids = db.scalars(select(BiologicalNetworkPromotionExecutionEvent.execution_id).where(
        BiologicalNetworkPromotionExecutionEvent.plan_id == plan_id
    ).distinct()).all()
    for prior_execution_id in prior_execution_ids:
        prior_state = _promotion_execution_state(db, prior_execution_id)
        if prior_state["status"] in {"completed", "reconciled_completed"}:
            raise HTTPException(409, "This plan already has a completed execution")
        if prior_state["status"] in {"interrupted", "reconciled_partial", "integrity_error"}:
            raise HTTPException(409, "This plan has an interrupted, partial or integrity-invalid execution; reconcile and review it before retrying")
    batch = db.get(BiologicalNetworkImportBatch, plan.import_id)
    evaluation = db.get(BiologicalNetworkPromotionReadinessEvaluation, plan.evaluation_id)
    if batch is None or evaluation is None:
        raise HTTPException(409, "Plan dependencies are no longer available")
    if evaluation.evaluation_digest != plan.evaluation_digest or sha256_hex(canonical_json(evaluation.evaluation_report)) != plan.evaluation_digest:
        raise HTTPException(409, "Plan readiness evaluation digest no longer verifies")
    if batch.payload_digest != plan.source_payload_digest:
        raise HTTPException(409, "Source batch digest changed after the plan was created")

    now = datetime.now(timezone.utc)
    db.add(BiologicalNetworkPromotionExecutionIdempotency(
        idempotency_key=idempotency_key, plan_id=plan_id, execution_id=payload.execution_id,
        request_digest=request_digest, created_by=actor.username, created_at=now,
    ))
    db.add(BiologicalNetworkPromotionExecutionLease(
        plan_id=plan_id, execution_id=payload.execution_id, idempotency_key=idempotency_key,
        acquired_at=now, lease_expires_at=now + timedelta(minutes=15),
    ))
    start_payload = {"promotion_id": payload.promotion_id, "mapping_ids": plan.mapping_ids,
                     "evaluation_id": plan.evaluation_id, "evaluation_digest": plan.evaluation_digest,
                     "plan_digest": plan.plan_digest, "idempotency_key": idempotency_key,
                     "request_digest": request_digest}
    _append_promotion_event(db, execution_id=payload.execution_id, plan=plan,
                            event_type="started", event_payload=start_payload, actor_id=actor.username)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        prior_key = db.get(BiologicalNetworkPromotionExecutionIdempotency, idempotency_key)
        if prior_key is not None and prior_key.request_digest == request_digest and prior_key.plan_id == plan_id:
            return {**_promotion_execution_state(db, prior_key.execution_id), "idempotent_replay": True}
        raise HTTPException(409, "Another request acquired the promotion execution lease concurrently")
    except OperationalError as exc:
        db.rollback()
        if "locked" in str(exc).lower() or "deadlock" in str(exc).lower():
            raise HTTPException(409, "Database contention prevented lease acquisition; retry with the same Idempotency-Key") from exc
        raise

    promotion_payload = BiologicalNetworkImportPromotionCreate(
        promotion_id=payload.promotion_id, mapping_ids=list(plan.mapping_ids),
        execution_plan_id=plan.plan_id, execution_id=payload.execution_id,
    )
    try:
        result = promote_import_mappings(plan.import_id, promotion_payload, db, actor)
        if isinstance(result, JSONResponse):
            _release_promotion_lease(db, plan_id, payload.execution_id)
            db.commit()
            return result
        _release_promotion_lease(db, plan_id, payload.execution_id)
        db.commit()
        result["execution_id"] = payload.execution_id
        result["execution_status"] = "completed"
        result["execution_event_count"] = _promotion_execution_state(db, payload.execution_id)["event_count"]
        result["idempotency_key"] = idempotency_key
        return result
    except HTTPException as exc:
        state_rows = db.scalars(select(BiologicalNetworkPromotionExecutionEvent).where(
            BiologicalNetworkPromotionExecutionEvent.execution_id == payload.execution_id
        ).order_by(BiologicalNetworkPromotionExecutionEvent.sequence_no)).all()
        terminal = bool(state_rows and state_rows[-1].event_type in {"completed", "blocked", "failed", "reconciled_completed", "reconciled_no_mutation", "reconciled_partial"})
        if not terminal:
            plan = db.get(BiologicalNetworkPromotionExecutionPlan, plan_id)
            _append_promotion_event(db, execution_id=payload.execution_id, plan=plan,
                                    event_type="failed", event_payload={"promotion_id": payload.promotion_id,
                                    "http_status": exc.status_code, "detail": str(exc.detail)[:1000]},
                                    actor_id=actor.username)
            add_audit(db, action="biological_network_import.promotion_execution_failed",
                      resource_type="biological_network_import", resource_id=plan.import_id,
                      reason="Promotion execution stopped before its completion event",
                      actor_id=actor.username, details={"execution_id": payload.execution_id,
                                                        "plan_id": plan_id, "http_status": exc.status_code})
        _release_promotion_lease(db, plan_id, payload.execution_id)
        db.commit()
        raise
    except Exception as exc:
        # Ordinary application failures are recorded and release the lease. A hard
        # process termination cannot run this branch; its lease then expires and
        # the immutable started event is reconciled explicitly by a curator.
        db.rollback()
        plan = db.get(BiologicalNetworkPromotionExecutionPlan, plan_id)
        current_rows = db.scalars(select(BiologicalNetworkPromotionExecutionEvent).where(
            BiologicalNetworkPromotionExecutionEvent.execution_id == payload.execution_id
        ).order_by(BiologicalNetworkPromotionExecutionEvent.sequence_no)).all()
        if current_rows and current_rows[-1].event_type == "started":
            _append_promotion_event(db, execution_id=payload.execution_id, plan=plan,
                                    event_type="failed", event_payload={"promotion_id": payload.promotion_id,
                                    "error_type": type(exc).__name__, "detail": str(exc)[:1000]},
                                    actor_id=actor.username)
            add_audit(db, action="biological_network_import.promotion_execution_failed",
                      resource_type="biological_network_import", resource_id=plan.import_id,
                      reason="Unexpected application failure during promotion execution",
                      actor_id=actor.username, details={"execution_id": payload.execution_id,
                                                        "plan_id": plan_id, "error_type": type(exc).__name__})
        _release_promotion_lease(db, plan_id, payload.execution_id)
        db.commit()
        raise


@app.get("/biological-network/promotion-executions/{execution_id}", tags=["biological-network", "promotion-ledger"])
def read_promotion_execution(
    execution_id: str, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    return _promotion_execution_state(db, execution_id)


@app.get("/biological-network/imports/{import_id}/promotion-executions", tags=["biological-network", "promotion-ledger"])
def list_import_promotion_executions(
    import_id: str, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    if db.get(BiologicalNetworkImportBatch, import_id) is None:
        raise HTTPException(404, "Import batch not found")
    plan_ids = db.scalars(select(BiologicalNetworkPromotionExecutionPlan.plan_id).where(
        BiologicalNetworkPromotionExecutionPlan.import_id == import_id
    )).all()
    executions = db.scalars(select(BiologicalNetworkPromotionExecutionEvent.execution_id).where(
        BiologicalNetworkPromotionExecutionEvent.plan_id.in_(plan_ids)
    ).distinct()).all() if plan_ids else []
    return [_promotion_execution_state(db, execution_id) for execution_id in executions]


@app.post("/biological-network/promotion-executions/{execution_id}/reconcile", tags=["biological-network", "promotion-ledger"])
def reconcile_promotion_execution(
    execution_id: str, payload: PromotionExecutionReconcileCreate, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("curator", "admin")),
):
    state = _promotion_execution_state(db, execution_id)
    if state["status"] != "interrupted":
        raise HTTPException(409, "Only interrupted executions can be reconciled")
    state_lease = db.get(BiologicalNetworkPromotionExecutionLease, state["plan_id"])
    if state_lease is not None and _utc_aware(state_lease.lease_expires_at) > datetime.now(timezone.utc):
        raise HTTPException(409, "Execution lease is still active; reconciliation is permitted only after lease expiry")
    if any(row["event_payload"].get("reconciliation_id") == payload.reconciliation_id for row in state["events"]):
        raise HTTPException(409, "Reconciliation ID already exists for this execution")
    plan = db.get(BiologicalNetworkPromotionExecutionPlan, state["plan_id"])
    promotion_id = state["promotion_id"]
    lineages = db.scalars(select(BiologicalNetworkProvenanceLineage).where(
        BiologicalNetworkProvenanceLineage.mapping_id.in_(plan.mapping_ids)
    )).all()
    lineage_by_mapping = {row.mapping_id: row for row in lineages}
    present = sorted(lineage_by_mapping)
    missing = sorted(set(plan.mapping_ids) - set(present))
    promotion = db.get(BiologicalNetworkImportPromotion, promotion_id) if promotion_id else None
    if len(present) == len(plan.mapping_ids) and promotion is not None and set(promotion.mapping_ids) == set(plan.mapping_ids):
        event_type = "reconciled_completed"
    elif not present and promotion is None:
        event_type = "reconciled_no_mutation"
    else:
        event_type = "reconciled_partial"
    details = {
        "reconciliation_id": payload.reconciliation_id, "rationale": payload.rationale,
        "expected_mapping_ids": plan.mapping_ids, "lineage_mapping_ids_found": present,
        "mapping_ids_missing": missing, "promotion_record_found": promotion is not None,
        "registry_mutated": any(
            db.get(BiologicalNetworkImportMapping, mapping_id).mapping_status == "new"
            for mapping_id in present if db.get(BiologicalNetworkImportMapping, mapping_id) is not None
        ), "automatic_resume": False,
        "next_step": "No canonical changes were made by reconciliation. Partial states require manual curator review; a new promotion must not be attempted until reconciled.",
    }
    _append_promotion_event(db, execution_id=execution_id, plan=plan,
                            event_type=event_type, event_payload=details, actor_id=actor.username)
    add_audit(db, action="biological_network_import.promotion_execution_reconciled",
              resource_type="biological_network_import", resource_id=plan.import_id,
              reason="Read-only reconciliation classified an interrupted promotion execution",
              actor_id=actor.username, details={"execution_id": execution_id, **details,
                                                "classification": event_type})
    _release_promotion_lease(db, plan.plan_id, execution_id)
    db.commit()
    return _promotion_execution_state(db, execution_id)


@app.get("/biological-network/promotion-ledger/backup", tags=["biological-network", "promotion-ledger", "operations"])
def backup_promotion_ledger(
    db: Session = Depends(get_session), actor: Actor = Depends(require_roles("curator", "admin")),
):
    """Export an integrity-checkable ledger archive; this is not a full DB backup."""
    return _promotion_ledger_backup_payload(db)


@app.post("/biological-network/promotion-ledger/restore", tags=["biological-network", "promotion-ledger", "operations"])
def restore_promotion_ledger(
    payload: dict[str, Any] = Body(...), db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("admin")),
):
    """Restore ledger rows into a database where their import/readiness dependencies exist."""
    valid, errors = _verify_backup_payload(payload)
    if not valid:
        raise HTTPException(422, {"code": "invalid_promotion_ledger_backup", "errors": errors})

    plans = payload["plans"]
    events = payload["events"]
    keys = payload["idempotency_keys"]
    added = {"plans": 0, "events": 0, "idempotency_keys": 0}
    # Validate all collisions and dependencies before the first INSERT.
    plans_by_id = {item["plan_id"]: item for item in plans}
    events_by_execution: dict[str, list[dict[str, Any]]] = {}
    for event_item in events:
        events_by_execution.setdefault(event_item["execution_id"], []).append(event_item)
    for item in plans:
        if db.get(BiologicalNetworkImportBatch, item["import_id"]) is None:
            raise HTTPException(409, f"Restore prerequisite import batch is missing: {item['import_id']}")
        evaluation = db.get(BiologicalNetworkPromotionReadinessEvaluation, item["evaluation_id"])
        if evaluation is None or evaluation.evaluation_digest != item["evaluation_digest"]:
            raise HTTPException(409, f"Restore prerequisite readiness evaluation is missing or differs: {item['evaluation_id']}")
        existing = db.get(BiologicalNetworkPromotionExecutionPlan, item["plan_id"])
        if existing is not None and existing.plan_digest != item["plan_digest"]:
            raise HTTPException(409, f"Restore plan ID collision: {item['plan_id']}")

    # Ledger restore is additive, but it must not create a false audit trail over
    # missing canonical state. Require the already-restored promotion/lineage and
    # entity records for every item_promoted event.
    for execution_id, rows in events_by_execution.items():
        rows.sort(key=lambda x: x["sequence_no"])
        start_event = rows[0]
        plan_record = plans_by_id[start_event["plan_id"]]
        promotion_id = start_event.get("event_payload", {}).get("promotion_id")
        for event_item in rows:
            if event_item["event_type"] == "item_promoted":
                detail = event_item["event_payload"]
                entity_type, entity_id = detail.get("entity_type"), detail.get("entity_id")
                entity_model = {"node": BiologicalNetworkNode, "edge": BiologicalNetworkEdge,
                                "evidence": BiologicalNetworkEvidence}.get(entity_type)
                if entity_model is None or db.get(entity_model, entity_id) is None:
                    raise HTTPException(409, f"Restore canonical entity prerequisite is missing: {entity_type}/{entity_id}")
                lineage = db.scalar(select(BiologicalNetworkProvenanceLineage).where(
                    BiologicalNetworkProvenanceLineage.mapping_id == detail.get("mapping_id")
                ))
                if (lineage is None or lineage.canonical_entity_type != entity_type
                        or lineage.canonical_entity_id != entity_id or lineage.import_id != plan_record["import_id"]):
                    raise HTTPException(409, f"Restore provenance lineage prerequisite is missing or differs: {detail.get('mapping_id')}")
                if promotion_id and lineage.promotion_id != promotion_id:
                    raise HTTPException(409, f"Restore lineage promotion ID differs for mapping: {detail.get('mapping_id')}")
        item_events = [x for x in rows if x["event_type"] == "item_promoted"]
        terminal_completed = [x for x in rows if x["event_type"] == "completed"]
        if item_events:
            promotion = db.get(BiologicalNetworkImportPromotion, promotion_id) if promotion_id else None
            event_mapping_ids = {x["event_payload"].get("mapping_id") for x in item_events}
            if (promotion is None or promotion.import_id != plan_record["import_id"]
                    or not event_mapping_ids.issubset(set(promotion.mapping_ids))):
                raise HTTPException(409, f"Restore promotion/lineage prerequisite is missing or differs: {promotion_id}")
        if terminal_completed:
            completion_payload = terminal_completed[-1].get("event_payload", {})
            promotion = db.get(BiologicalNetworkImportPromotion, promotion_id) if promotion_id else None
            lineage_keys = {"mapping_id", "entity_type", "entity_id", "source_record_digest",
                            "source_identifier", "mapping_strategy"}
            promoted_items = [
                {key: value for key, value in x["event_payload"].items() if key in lineage_keys}
                for x in item_events
            ]
            computed_lineage_digest = sha256_hex(canonical_json(promoted_items))
            if (promotion is None or promotion.import_id != plan_record["import_id"]
                    or set(promotion.mapping_ids) != set(plan_record["mapping_ids"])
                    or promotion.lineage_digest != completion_payload.get("lineage_digest")
                    or promotion.lineage_digest != computed_lineage_digest
                    or promotion.promoted_count != len(promoted_items)
                    or set(promotion.mapping_ids) != {x.get("mapping_id") for x in promoted_items}):
                raise HTTPException(409, f"Restore completed promotion prerequisite is missing or differs: {promotion_id}")

    for item in events:
        existing = db.get(BiologicalNetworkPromotionExecutionEvent, item["event_id"])
        if existing is not None and existing.event_digest != item["event_digest"]:
            raise HTTPException(409, f"Restore event ID collision: {item['event_id']}")
    for item in keys:
        existing = db.get(BiologicalNetworkPromotionExecutionIdempotency, item["idempotency_key"])
        if existing is not None and (existing.request_digest != item["request_digest"] or existing.execution_id != item["execution_id"]):
            raise HTTPException(409, f"Restore idempotency-key collision: {item['idempotency_key']}")
        execution_existing = db.scalar(select(BiologicalNetworkPromotionExecutionIdempotency).where(
            BiologicalNetworkPromotionExecutionIdempotency.execution_id == item["execution_id"]
        ))
        if execution_existing is not None and execution_existing.idempotency_key != item["idempotency_key"]:
            raise HTTPException(409, f"Restore execution ID collision: {item['execution_id']}")

    try:
        for item in plans:
            if db.get(BiologicalNetworkPromotionExecutionPlan, item["plan_id"]) is None:
                db.add(BiologicalNetworkPromotionExecutionPlan(
                    plan_id=item["plan_id"], import_id=item["import_id"], evaluation_id=item["evaluation_id"],
                    evaluation_digest=item["evaluation_digest"], source_payload_digest=item["source_payload_digest"],
                    mapping_ids=item["mapping_ids"], mapping_count=item["mapping_count"],
                    plan_digest=item["plan_digest"], created_by=item["created_by"],
                    created_at=_parse_backup_datetime(item["created_at"]),
                )); added["plans"] += 1
        db.flush()
        for item in events:
            if db.get(BiologicalNetworkPromotionExecutionEvent, item["event_id"]) is None:
                db.add(BiologicalNetworkPromotionExecutionEvent(
                    event_id=item["event_id"], execution_id=item["execution_id"], plan_id=item["plan_id"],
                    import_id=item["import_id"], sequence_no=item["sequence_no"], event_type=item["event_type"],
                    event_payload=item["event_payload"], previous_event_digest=item.get("previous_event_digest"),
                    event_digest=item["event_digest"], created_by=item["created_by"],
                    created_at=_parse_backup_datetime(item["created_at"]),
                )); added["events"] += 1
        db.flush()
        for item in keys:
            if db.get(BiologicalNetworkPromotionExecutionIdempotency, item["idempotency_key"]) is None:
                db.add(BiologicalNetworkPromotionExecutionIdempotency(
                    idempotency_key=item["idempotency_key"], plan_id=item["plan_id"],
                    execution_id=item["execution_id"], request_digest=item["request_digest"],
                    created_by=item["created_by"], created_at=_parse_backup_datetime(item["created_at"]),
                )); added["idempotency_keys"] += 1
        add_audit(db, action="biological_network_import.promotion_ledger_restored",
                  resource_type="promotion_ledger_backup", resource_id=payload["backup_digest"],
                  reason="Integrity-verified promotion ledger archive restored", actor_id=actor.username,
                  details={**added, "backup_digest": payload["backup_digest"],
                           "restore_mode": "ledger_only_dependencies_required"})
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"status": "restored", "backup_digest": payload["backup_digest"],
            "records_added": added, "idempotent": all(v == 0 for v in added.values()),
            "operational_leases_restored": False,
            "note": "Interrupted executions must be reconciled. This endpoint restores ledger records only, not canonical data or import dependencies."}


@app.get("/biological-network/promotion-resilience/summary", tags=["biological-network", "operations"])
def promotion_resilience_summary(
    db: Session = Depends(get_session), actor: Actor = Depends(require_roles("curator", "admin")),
):
    lease_rows = db.scalars(select(BiologicalNetworkPromotionExecutionLease)).all()
    expired = [x for x in lease_rows if _utc_aware(x.lease_expires_at) <= datetime.now(timezone.utc)]
    active = len(lease_rows) - len(expired)
    event_execution_ids = db.scalars(select(BiologicalNetworkPromotionExecutionEvent.execution_id).distinct()).all()
    statuses = {"completed": 0, "blocked": 0, "failed": 0, "interrupted": 0,
                "reconciled_completed": 0, "reconciled_no_mutation": 0,
                "reconciled_partial": 0, "integrity_error": 0}
    for execution_id in event_execution_ids:
        state = _promotion_execution_state(db, execution_id)
        statuses[state["status"]] = statuses.get(state["status"], 0) + 1
    return {"application_version": "4.63.0", "execution_counts_by_status": statuses,
            "leases": {"active": active, "expired_requiring_reconciliation": len(expired)},
            "idempotency_key_count": db.scalar(select(func.count()).select_from(BiologicalNetworkPromotionExecutionIdempotency)) or 0,
            "operational_guidance": "Expired leases are not stolen automatically. Reconcile interrupted executions before retrying; integrity errors require manual investigation."}


@app.post("/biological-network/imports/{import_id}/promotion-readiness", status_code=201, tags=["biological-network", "governance"])
def evaluate_import_promotion_readiness(
    import_id: str, payload: PromotionReadinessCreate, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("curator", "admin")),
):
    batch = db.get(BiologicalNetworkImportBatch, import_id)
    if batch is None:
        raise HTTPException(404, "Import batch not found")
    if db.get(BiologicalNetworkPromotionReadinessEvaluation, payload.evaluation_id):
        raise HTTPException(409, "Readiness evaluation ID already exists")
    report = _promotion_readiness_evaluate(db, batch, payload.mapping_ids)
    evaluation_digest = sha256_hex(canonical_json(report))
    item = BiologicalNetworkPromotionReadinessEvaluation(
        evaluation_id=payload.evaluation_id, import_id=import_id,
        source_payload_digest=batch.payload_digest, evaluation_digest=evaluation_digest,
        readiness_status=report["readiness_status"], mapping_count=len(payload.mapping_ids),
        mapping_ids=payload.mapping_ids, evaluation_report=report, created_by=actor.username,
    )
    db.add(item)
    add_audit(db, action="biological_network_import.promotion_readiness_evaluated",
              resource_type="biological_network_import", resource_id=import_id,
              reason="Dry-run promotion readiness evaluation; canonical registry remains unchanged",
              actor_id=actor.username,
              details={"evaluation_id": item.evaluation_id, "readiness_status": item.readiness_status,
                       "evaluation_digest": evaluation_digest, "mapping_count": item.mapping_count,
                       "blocker_count": len(report["blockers"])})
    db.commit(); db.refresh(item)
    return _promotion_readiness_payload(item)


@app.get("/biological-network/imports/{import_id}/promotion-readiness", tags=["biological-network", "governance"])
def list_import_promotion_readiness(
    import_id: str, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("curator", "admin")),
):
    if db.get(BiologicalNetworkImportBatch, import_id) is None:
        raise HTTPException(404, "Import batch not found")
    rows = db.scalars(select(BiologicalNetworkPromotionReadinessEvaluation).where(
        BiologicalNetworkPromotionReadinessEvaluation.import_id == import_id
    ).order_by(BiologicalNetworkPromotionReadinessEvaluation.created_at.desc(),
               BiologicalNetworkPromotionReadinessEvaluation.evaluation_id)).all()
    return [_promotion_readiness_payload(row) for row in rows]


@app.get("/biological-network/promotion-readiness/{evaluation_id}", tags=["biological-network", "governance"])
def read_promotion_readiness_evaluation(
    evaluation_id: str, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("curator", "admin")),
):
    item = db.get(BiologicalNetworkPromotionReadinessEvaluation, evaluation_id)
    if item is None:
        raise HTTPException(404, "Promotion readiness evaluation not found")
    digest_valid = sha256_hex(canonical_json(item.evaluation_report)) == item.evaluation_digest
    return {**_promotion_readiness_payload(item), "evaluation_digest_valid": digest_valid}


@app.post("/biological-network/imports/{import_id}/promote", status_code=201, tags=["biological-network", "imports"])
def promote_import_mappings(import_id: str, payload: BiologicalNetworkImportPromotionCreate, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("curator", "admin"))):
    batch = db.get(BiologicalNetworkImportBatch, import_id)
    if batch is None:
        raise HTTPException(404, "Import batch not found")
    if db.get(BiologicalNetworkImportPromotion, payload.promotion_id):
        raise HTTPException(409, "Promotion ID already exists")
    execution_plan = None
    if payload.execution_plan_id is not None:
        execution_plan = db.get(BiologicalNetworkPromotionExecutionPlan, payload.execution_plan_id)
        if execution_plan is None or execution_plan.import_id != import_id:
            raise HTTPException(409, "Execution plan is missing or belongs to another import")
        if payload.mapping_ids != execution_plan.mapping_ids:
            raise HTTPException(409, "Promotion mapping selection does not match the immutable execution plan")
        if not _promotion_plan_payload(execution_plan)["plan_digest_valid"]:
            raise HTTPException(409, "Execution plan digest is invalid")
        execution_events = db.scalars(select(BiologicalNetworkPromotionExecutionEvent).where(
            BiologicalNetworkPromotionExecutionEvent.execution_id == payload.execution_id
        ).order_by(BiologicalNetworkPromotionExecutionEvent.sequence_no)).all()
        if not execution_events or execution_events[0].event_type != "started" or execution_events[0].plan_id != execution_plan.plan_id:
            raise HTTPException(409, "A matching started execution event is required")
        if execution_events[-1].event_type in {"completed", "blocked", "failed", "reconciled_completed", "reconciled_no_mutation", "reconciled_partial"}:
            raise HTTPException(409, "Execution is already terminal")
        if execution_events[0].event_payload.get("promotion_id") != payload.promotion_id:
            raise HTTPException(409, "Promotion ID differs from the execution start event")
        evaluation = db.get(BiologicalNetworkPromotionReadinessEvaluation, execution_plan.evaluation_id)
        if evaluation is None or evaluation.evaluation_digest != execution_plan.evaluation_digest:
            raise HTTPException(409, "Execution plan readiness evaluation is no longer available")
    readiness = _promotion_readiness_evaluate(db, batch, payload.mapping_ids)
    if execution_plan is not None:
        bound_evaluation = db.get(BiologicalNetworkPromotionReadinessEvaluation, execution_plan.evaluation_id)
        current_readiness_digest = sha256_hex(canonical_json(readiness))
        if bound_evaluation is None or current_readiness_digest != execution_plan.evaluation_digest:
            readiness["blockers"].append({
                "code": "readiness_evaluation_changed",
                "message": "Current readiness no longer matches the exact evaluation digest used to create this execution plan.",
                "mapping_id": None, "entity_type": None,
            })
            readiness["readiness_status"] = "blocked"
    if readiness["readiness_status"] != "ready":
        add_audit(db, action="biological_network_import.promotion_blocked",
                  resource_type="biological_network_import", resource_id=import_id,
                  reason="Canonical promotion blocked by the shared readiness gate",
                  actor_id=actor.username,
                  details={"promotion_id": payload.promotion_id, "mapping_ids": payload.mapping_ids,
                           "blockers": readiness["blockers"], "warnings": readiness["warnings"]})
        if execution_plan is not None:
            _append_promotion_event(db, execution_id=payload.execution_id, plan=execution_plan,
                                    event_type="blocked", event_payload={"promotion_id": payload.promotion_id,
                                    "blockers": readiness["blockers"], "warnings": readiness["warnings"],
                                    "registry_mutated": False}, actor_id=actor.username)
        db.commit()
        return JSONResponse(status_code=409, content={
            "detail": "Promotion readiness gate blocked the operation; inspect source-record digest, approval, terms, and dependency blockers.",
            "code": "promotion_readiness_blocked", "blockers": readiness["blockers"],
            "warnings": readiness["warnings"], "registry_mutated": False,
            "execution_id": payload.execution_id,
        })
    license_review = db.scalar(select(BiologicalNetworkImportLicenseReview).where(BiologicalNetworkImportLicenseReview.import_id == import_id).order_by(BiologicalNetworkImportLicenseReview.created_at.desc(), BiologicalNetworkImportLicenseReview.review_id.desc()).limit(1))
    if license_review is None or license_review.decision != "approved_for_ingestion" or not license_review.terms_checked or not license_review.ingestion_permitted or license_review.reviewed_by == batch.created_by:
        raise HTTPException(409, "A valid independent source-terms approval is required before promotion")
    mappings = [db.get(BiologicalNetworkImportMapping, mapping_id) for mapping_id in payload.mapping_ids]
    if any(x is None for x in mappings):
        raise HTTPException(404, "One or more mapping IDs were not found")
    if any(x.import_id != import_id for x in mappings):
        raise HTTPException(422, "All mappings must belong to the selected import batch")
    if len({x.record_index for x in mappings}) != len(mappings):
        raise HTTPException(422, "Promotion cannot select multiple mappings for the same source record")
    for mapping in mappings:
        if mapping.record_index < 0 or mapping.record_index >= len(batch.staged_records):
            raise HTTPException(409, f"Mapping {mapping.mapping_id} points outside the immutable source batch")
        current_record_digest = _mapping_record_digest(batch.staged_records[mapping.record_index])
        if mapping.source_record_digest != current_record_digest:
            raise HTTPException(409, f"Mapping {mapping.mapping_id} is not bound to the current source-record digest")
        latest = _latest_mapping_review(db, mapping.mapping_id)
        current_comparison = _mapping_review_comparison(db, mapping)
        if (latest is None or latest.decision != "approve" or latest.reviewed_by == mapping.created_by
                or latest.source_record_digest != current_record_digest
                or latest.comparison_digest != current_comparison["comparison_digest"]):
            raise HTTPException(409, f"Mapping {mapping.mapping_id} does not have a current digest-bound independent approval")
        if db.scalar(select(BiologicalNetworkProvenanceLineage).where(BiologicalNetworkProvenanceLineage.mapping_id == mapping.mapping_id)):
            raise HTTPException(409, f"Mapping {mapping.mapping_id} was already promoted")
        prior_record_promotion = db.scalar(
            select(BiologicalNetworkProvenanceLineage.lineage_id)
            .join(BiologicalNetworkImportMapping, BiologicalNetworkImportMapping.mapping_id == BiologicalNetworkProvenanceLineage.mapping_id)
            .where(BiologicalNetworkImportMapping.import_id == import_id, BiologicalNetworkImportMapping.record_index == mapping.record_index)
            .limit(1)
        )
        if prior_record_promotion:
            raise HTTPException(409, f"Source record index {mapping.record_index} already has a promoted canonical mapping")

    # Node -> edge -> evidence ordering permits a batch to create dependencies in one transaction.
    order = {"node": 0, "edge": 1, "evidence": 2}
    mappings.sort(key=lambda x: (order[x.canonical_entity_type], x.record_index, x.mapping_id))
    promoted = []
    created_records = []
    try:
        for mapping in mappings:
            entity_type = mapping.canonical_entity_type
            if mapping.mapping_status == "matched":
                canonical_id = mapping.canonical_entity_id
                exists = {"node": db.get(BiologicalNetworkNode, canonical_id), "edge": db.get(BiologicalNetworkEdge, canonical_id), "evidence": db.get(BiologicalNetworkEvidence, canonical_id)}[entity_type]
                if exists is None:
                    raise HTTPException(409, f"Matched entity {canonical_id} no longer exists")
            else:
                validated, canonical_id = _validate_import_mapping_payload(mapping)
                if entity_type == "node":
                    if db.get(BiologicalNetworkNode, canonical_id):
                        raise HTTPException(409, f"Canonical node ID already exists: {canonical_id}")
                    db.add(BiologicalNetworkNode(**validated.model_dump(), created_by=actor.username))
                    db.flush()
                elif entity_type == "edge":
                    if db.get(BiologicalNetworkEdge, canonical_id):
                        raise HTTPException(409, f"Canonical edge ID already exists: {canonical_id}")
                    for node_id in (validated.source_node_id, validated.target_node_id):
                        if db.get(BiologicalNetworkNode, node_id) is None:
                            raise HTTPException(422, f"Unknown endpoint node: {node_id}")
                    db.add(BiologicalNetworkEdge(**validated.model_dump(), created_by=actor.username))
                    db.flush()
                else:
                    if db.get(BiologicalNetworkEvidence, canonical_id):
                        raise HTTPException(409, f"Canonical evidence ID already exists: {canonical_id}")
                    edge_id = mapping.proposed_payload["edge_id"]
                    if db.get(BiologicalNetworkEdge, edge_id) is None:
                        raise HTTPException(422, f"Evidence references unknown edge: {edge_id}")
                    db.add(BiologicalNetworkEvidence(edge_id=edge_id, **validated.model_dump(), created_by=actor.username))
                    db.flush()
                created_records.append({"entity_type": entity_type, "entity_id": canonical_id})
            promoted.append({"mapping_id": mapping.mapping_id, "entity_type": entity_type, "entity_id": canonical_id, "source_record_digest": mapping.source_record_digest, "source_identifier": mapping.source_identifier, "mapping_strategy": mapping.mapping_strategy})
        db.flush()
        lineage_canonical = json.dumps(promoted, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        lineage_digest = hashlib.sha256(lineage_canonical.encode("utf-8")).hexdigest()
        promotion = BiologicalNetworkImportPromotion(promotion_id=payload.promotion_id, import_id=import_id, mapping_ids=payload.mapping_ids, lineage_digest=lineage_digest, license_review_id=license_review.review_id, promoted_count=len(promoted), created_by=actor.username)
        db.add(promotion); db.flush()
        for item in promoted:
            mapping = next(x for x in mappings if x.mapping_id == item["mapping_id"])
            db.add(BiologicalNetworkProvenanceLineage(
                lineage_id=f"LIN-{payload.promotion_id}-{mapping.mapping_id}", promotion_id=payload.promotion_id,
                license_review_id=license_review.review_id, import_id=import_id, mapping_id=mapping.mapping_id, canonical_entity_type=item["entity_type"],
                canonical_entity_id=item["entity_id"], source_catalog=(batch.mapping_profile or {}).get("source_catalog", batch.source_catalog),
                source_release=batch.source_release, source_record_digest=mapping.source_record_digest,
                source_identifier=mapping.source_identifier, mapping_strategy=mapping.mapping_strategy,
                created_by=actor.username,
            ))
        if execution_plan is not None:
            created_entity_keys = {(item["entity_type"], item["entity_id"]) for item in created_records}
            for item in promoted:
                event_payload = {**item, "registry_entity_created": (item["entity_type"], item["entity_id"]) in created_entity_keys}
                _append_promotion_event(db, execution_id=payload.execution_id, plan=execution_plan,
                                        event_type="item_promoted", event_payload=event_payload, actor_id=actor.username)
            _append_promotion_event(db, execution_id=payload.execution_id, plan=execution_plan,
                                    event_type="completed", event_payload={
                                        "promotion_id": payload.promotion_id, "promoted_count": len(promoted),
                                        "lineage_digest": lineage_digest, "registry_mutated": bool(created_records),
                                    }, actor_id=actor.username)
        add_audit(db, action="biological_network_import.promoted", resource_type="biological_network_import", resource_id=import_id, reason="Approved mappings promoted with immutable source lineage", actor_id=actor.username, details={"promotion_id": payload.promotion_id, "promoted_count": len(promoted), "lineage_digest": lineage_digest, "execution_id": payload.execution_id})
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"promotion_id": payload.promotion_id, "import_id": import_id, "promoted_count": len(promoted), "promoted": promoted, "lineage_digest": lineage_digest, "registry_mutated": bool(created_records), "created_entities": created_records, "status": "promoted_with_lineage", "warning": "Promotion indicates controlled registry ingestion, not scientific validation of the source claim."}


@app.get("/biological-network/provenance/{entity_type}/{entity_id}", tags=["biological-network", "provenance"])
def read_entity_provenance(entity_type: str, entity_id: str, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    if entity_type not in {"node", "edge", "evidence"}:
        raise HTTPException(422, "entity_type must be node, edge, or evidence")
    rows = db.scalars(select(BiologicalNetworkProvenanceLineage).where(BiologicalNetworkProvenanceLineage.canonical_entity_type == entity_type, BiologicalNetworkProvenanceLineage.canonical_entity_id == entity_id).order_by(BiologicalNetworkProvenanceLineage.created_at)).all()
    return {"canonical_entity_type": entity_type, "canonical_entity_id": entity_id, "lineage": [{"lineage_id": x.lineage_id, "promotion_id": x.promotion_id, "import_id": x.import_id, "mapping_id": x.mapping_id, "license_review_id": x.license_review_id, "source_catalog": x.source_catalog, "source_release": x.source_release, "source_record_digest": x.source_record_digest, "source_identifier": x.source_identifier, "mapping_strategy": x.mapping_strategy, "created_by": x.created_by, "created_at": _iso(x.created_at)} for x in rows], "lineage_count": len(rows), "interpretation": "Lineage documents source and ingestion path. It does not certify source accuracy, license compatibility, semantic identity, or causal validity."}


@app.get("/biological-network/imports/{import_id}/promotions", tags=["biological-network", "imports"])
def list_import_promotions(import_id: str, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    if db.get(BiologicalNetworkImportBatch, import_id) is None:
        raise HTTPException(404, "Import batch not found")
    rows = db.scalars(select(BiologicalNetworkImportPromotion).where(BiologicalNetworkImportPromotion.import_id == import_id).order_by(BiologicalNetworkImportPromotion.created_at)).all()
    return [{"promotion_id": x.promotion_id, "mapping_ids": x.mapping_ids, "promoted_count": x.promoted_count, "lineage_digest": x.lineage_digest, "license_review_id": x.license_review_id, "created_by": x.created_by, "created_at": _iso(x.created_at)} for x in rows]


# Ontology-aware identity, taxonomic context, synonyms and cross-reference validation (V3.8.0)
def _namespace_payload(x):
    return {
        "prefix": x.prefix, "namespace_name": x.namespace_name,
        "description": x.description, "accession_pattern": x.accession_pattern,
        "allowed_node_types": x.allowed_node_types, "case_sensitive": x.case_sensitive,
        "taxon_scope_id": x.taxon_scope_id, "uri_pattern": x.uri_pattern,
        "registry_status": x.registry_status,
        "source_reference": x.source_reference, "created_by": x.created_by,
        "created_at": _iso(x.created_at),
        "warning": "Namespace profiles are local validation rules; they do not verify an accession against the external source.",
    }


def _identifier_payload(x):
    return {
        "identifier_id": x.identifier_id, "node_id": x.node_id,
        "namespace_prefix": x.namespace_prefix, "accession": x.accession,
        "canonical_curie": x.canonical_curie, "source_reference": x.source_reference,
        "source_release": x.source_release, "assertion_basis": x.assertion_basis,
        "created_by": x.created_by, "created_at": _iso(x.created_at),
    }


def _synonym_payload(x, db):
    reviews = db.scalars(
        select(BiologicalEntitySynonymReview)
        .where(BiologicalEntitySynonymReview.synonym_id == x.synonym_id)
        .order_by(BiologicalEntitySynonymReview.created_at.desc())
    ).all()
    latest = reviews[0] if reviews else None
    return {
        "synonym_id": x.synonym_id, "node_id": x.node_id, "synonym": x.synonym,
        "synonym_type": x.synonym_type, "language_code": x.language_code,
        "taxon_id": x.taxon_id, "source_reference": x.source_reference,
        "created_by": x.created_by, "created_at": _iso(x.created_at),
        "review_status": latest.decision if latest else "pending",
        "latest_review": ({"review_id": latest.review_id, "decision": latest.decision,
                           "rationale": latest.rationale, "reviewed_by": latest.reviewed_by,
                           "created_at": _iso(latest.created_at)} if latest else None),
        "identity_effect": "none; a synonym never merges nodes or proves entity identity",
    }


@app.get("/biological-identifiers/namespaces", tags=["biological-identity"])
def list_identifier_namespaces(
    registry_status: str | None = None,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    stmt = select(BiologicalIdentifierNamespace).order_by(BiologicalIdentifierNamespace.prefix)
    if registry_status:
        if registry_status not in {"provisional", "active", "deprecated"}:
            raise HTTPException(422, "Invalid registry_status")
        stmt = stmt.where(BiologicalIdentifierNamespace.registry_status == registry_status)
    return [_namespace_payload(x) for x in db.scalars(stmt).all()]


@app.post("/biological-identifiers/namespaces", status_code=201, tags=["biological-identity"])
def create_identifier_namespace(
    payload: BiologicalIdentifierNamespaceCreate,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("curator", "admin")),
):
    if payload.registry_status != "provisional":
        raise HTTPException(422, "New namespaces must begin as provisional; activation requires a separately governed release")
    if db.scalar(select(BiologicalIdentifierNamespace).where(func.lower(BiologicalIdentifierNamespace.prefix) == payload.prefix.lower())):
        raise HTTPException(409, "Namespace prefix already exists (case-insensitive)")
    item = BiologicalIdentifierNamespace(**payload.model_dump(), created_by=actor.username)
    db.add(item)
    add_audit(db, action="biological_identifier_namespace.created", resource_type="identifier_namespace",
              resource_id=item.prefix, reason="Provisional namespace profile created", actor_id=actor.username,
              details={"registry_status": "provisional"})
    db.commit(); db.refresh(item)
    return _namespace_payload(item)


@app.post("/biological-identifiers/taxa", status_code=201, tags=["biological-identity", "taxonomy"])
def create_biological_taxon(
    payload: BiologicalTaxonCreate,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("curator", "admin")),
):
    if db.get(BiologicalTaxon, payload.taxon_id):
        raise HTTPException(409, "Taxon ID already exists")
    if payload.parent_taxon_id and db.get(BiologicalTaxon, payload.parent_taxon_id) is None:
        raise HTTPException(422, "parent_taxon_id is not registered locally")
    item = BiologicalTaxon(**payload.model_dump(), created_by=actor.username)
    db.add(item)
    add_audit(db, action="biological_taxon.created", resource_type="biological_taxon",
              resource_id=item.taxon_id, reason="Locally curated taxonomy record", actor_id=actor.username)
    db.commit(); db.refresh(item)
    return {"taxon_id": item.taxon_id, "scientific_name": item.scientific_name, "rank": item.rank,
            "parent_taxon_id": item.parent_taxon_id, "source_release": item.source_release,
            "source_reference": item.source_reference, "created_by": item.created_by,
            "created_at": _iso(item.created_at),
            "warning": "This is a locally curated taxon record, not a live or complete NCBI Taxonomy mirror."}


@app.get("/biological-identifiers/taxa/{taxon_id}", tags=["biological-identity", "taxonomy"])
def read_biological_taxon(
    taxon_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    item = db.get(BiologicalTaxon, taxon_id)
    if item is None:
        raise HTTPException(404, "Taxon is not present in the local taxonomy registry")
    return {"taxon_id": item.taxon_id, "scientific_name": item.scientific_name, "rank": item.rank,
            "parent_taxon_id": item.parent_taxon_id, "source_release": item.source_release,
            "source_reference": item.source_reference, "created_by": item.created_by,
            "created_at": _iso(item.created_at)}


@app.post("/biological-identifiers/nodes/{node_id}/identifiers", status_code=201, tags=["biological-identity"])
def add_node_identifier(
    node_id: str,
    payload: BiologicalEntityIdentifierCreate,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("curator", "admin")),
):
    node = db.get(BiologicalNetworkNode, node_id)
    if node is None:
        raise HTTPException(404, "Biological node not found")
    if db.get(BiologicalEntityIdentifier, payload.identifier_id):
        raise HTTPException(409, "Identifier assertion ID already exists")
    namespace = db.scalar(select(BiologicalIdentifierNamespace).where(
        func.lower(BiologicalIdentifierNamespace.prefix) == payload.namespace_prefix.lower()))
    if namespace is None:
        raise HTTPException(422, "Unknown identifier namespace")
    if namespace.registry_status == "deprecated":
        raise HTTPException(409, "Deprecated namespace cannot receive new identifier assertions")
    if node.node_type not in (namespace.allowed_node_types or []):
        raise HTTPException(422, "Namespace is not compatible with this node type")
    if namespace.taxon_scope_id and node.taxon_id != namespace.taxon_scope_id:
        raise HTTPException(422, "Node taxon is missing or incompatible with the namespace taxon scope")
    accession = payload.accession if namespace.case_sensitive else payload.accession.casefold()
    import re
    if re.fullmatch(namespace.accession_pattern, accession) is None:
        raise HTTPException(422, "Accession does not match the namespace profile")
    canonical_curie = f"{namespace.prefix}:{accession}"
    if db.scalar(select(BiologicalEntityIdentifier).where(
        (BiologicalEntityIdentifier.namespace_prefix == namespace.prefix) &
        (BiologicalEntityIdentifier.accession == accession))):
        raise HTTPException(409, "Identifier is already asserted for a canonical node")
    # Detect legacy identifiers embedded in V3.5/V3.6/V3.7 node JSON before adding a new cross-reference.
    legacy_matches = []
    for candidate in db.scalars(select(BiologicalNetworkNode)).all():
        for raw in candidate.identifiers or []:
            raw_ns = str(raw.get("namespace", ""))
            raw_value = str(raw.get("value", ""))
            if raw_ns.casefold() == namespace.prefix.casefold() and raw_value.casefold() in {accession.casefold(), canonical_curie.casefold()}:
                legacy_matches.append(candidate.node_id)
    if legacy_matches and set(legacy_matches) != {node_id}:
        raise HTTPException(409, "Identifier conflicts with a legacy node identifier; manual reconciliation is required")
    item = BiologicalEntityIdentifier(
        **payload.model_dump(exclude={"namespace_prefix", "accession"}),
        node_id=node_id, namespace_prefix=namespace.prefix, accession=accession,
        canonical_curie=canonical_curie, created_by=actor.username,
    )
    db.add(item)
    add_audit(db, action="biological_entity_identifier.asserted", resource_type="biological_entity_identifier",
              resource_id=item.identifier_id, reason="Curator-reviewed cross-reference assertion", actor_id=actor.username,
              details={"node_id": node_id, "canonical_curie": canonical_curie, "namespace_status": namespace.registry_status})
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(item)
    return _identifier_payload(item)


@app.get("/biological-identifiers/nodes/{node_id}/identifiers", tags=["biological-identity"])
def list_node_identifiers(
    node_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    if db.get(BiologicalNetworkNode, node_id) is None:
        raise HTTPException(404, "Biological node not found")
    rows = db.scalars(select(BiologicalEntityIdentifier).where(
        BiologicalEntityIdentifier.node_id == node_id).order_by(BiologicalEntityIdentifier.canonical_curie)).all()
    return [_identifier_payload(x) for x in rows]


@app.post("/biological-identifiers/validate", status_code=201, tags=["biological-identity", "validation"])
def validate_biological_identifier(
    payload: BiologicalIdentifierValidationCreate,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    if db.get(BiologicalIdentifierValidation, payload.validation_id):
        raise HTTPException(409, "Validation ID already exists")

    raw = payload.identifier.strip()
    namespace = None
    accession = None
    canonical_curie = None
    candidates: list[str] = []
    status = "invalid_curie"
    details: dict = {"external_lookup_performed": False, "source_validation": "not_performed"}

    if ":" in raw:
        prefix, accession_raw = raw.split(":", 1)
        namespace = db.scalar(select(BiologicalIdentifierNamespace).where(
            func.lower(BiologicalIdentifierNamespace.prefix) == prefix.lower()))
        if namespace is None or namespace.registry_status == "deprecated":
            status = "unknown_namespace"
            details["reason"] = "Namespace is not registered locally or is deprecated"
        else:
            accession = accession_raw if namespace.case_sensitive else accession_raw.casefold()
            canonical_curie = f"{namespace.prefix}:{accession}"
            details["namespace_status"] = namespace.registry_status
            details["namespace_profile_only"] = True
            details["namespace_taxon_scope_id"] = namespace.taxon_scope_id
            import re
            if re.fullmatch(namespace.accession_pattern, accession) is None:
                status = "invalid_accession"
                details["reason"] = "Accession does not match the local namespace profile"
            elif not namespace.allowed_node_types:
                status = "incompatible_node_type"
                details["reason"] = "Namespace profile has no enabled MEDUSA node type; ontology branch mapping is not configured"
            elif payload.requested_node_type and payload.requested_node_type not in namespace.allowed_node_types:
                status = "incompatible_node_type"
                details["reason"] = "Requested node type is not allowed by the namespace profile"
            elif namespace.taxon_scope_id and payload.requested_taxon_id and payload.requested_taxon_id != namespace.taxon_scope_id:
                status = "incompatible_taxon"
                details["reason"] = "Requested taxon conflicts with the namespace taxon scope"
            else:
                xrefs = db.scalars(select(BiologicalEntityIdentifier).where(
                    BiologicalEntityIdentifier.namespace_prefix == namespace.prefix,
                    BiologicalEntityIdentifier.accession == accession)).all()
                candidates.extend(x.node_id for x in xrefs)
                for node in db.scalars(select(BiologicalNetworkNode)).all():
                    for legacy in node.identifiers or []:
                        if str(legacy.get("namespace", "")).casefold() == namespace.prefix.casefold():
                            legacy_value = str(legacy.get("value", ""))
                            if legacy_value.casefold() in {accession.casefold(), canonical_curie.casefold()}:
                                candidates.append(node.node_id)
                candidates = sorted(set(candidates))
                if len(candidates) > 1:
                    status = "duplicate_conflict"
                    details["reason"] = "More than one canonical node claims the same namespace/accession"
                elif not candidates:
                    status = "not_found"
                    details["reason"] = "No local canonical node claims this cross-reference"
                else:
                    node = db.get(BiologicalNetworkNode, candidates[0])
                    if node.node_type not in namespace.allowed_node_types or (payload.requested_node_type and node.node_type != payload.requested_node_type):
                        status = "incompatible_node_type"
                        details["reason"] = "Matched node has a different or unsupported biological node type"
                    elif namespace.taxon_scope_id and not node.taxon_id:
                        status = "taxon_unverified"
                        details["reason"] = "Canonical node has no taxon annotation required by the namespace scope"
                    elif namespace.taxon_scope_id and node.taxon_id != namespace.taxon_scope_id:
                        status = "incompatible_taxon"
                        details["reason"] = "Canonical node taxon conflicts with the namespace taxon scope"
                    elif payload.requested_taxon_id and not node.taxon_id:
                        status = "taxon_unverified"
                        details["reason"] = "Canonical node has no taxon annotation to compare"
                    elif payload.requested_taxon_id and node.taxon_id != payload.requested_taxon_id:
                        status = "incompatible_taxon"
                        details["reason"] = "Requested taxon differs from the node taxon annotation"
                    else:
                        status = "matched"
                        details["reason"] = "A unique local canonical-node cross-reference matched"
                details["taxon_checked"] = bool(payload.requested_taxon_id or namespace.taxon_scope_id)
                details["taxon_match_is_string_equality_only"] = bool((payload.requested_taxon_id or namespace.taxon_scope_id) and status == "matched")
    else:
        details["reason"] = "Compact identifier must contain a namespace prefix and colon"

    item = BiologicalIdentifierValidation(
        validation_id=payload.validation_id, raw_identifier=raw,
        canonical_curie=canonical_curie, namespace_prefix=namespace.prefix if namespace else None,
        accession=accession, requested_node_type=payload.requested_node_type,
        requested_taxon_id=payload.requested_taxon_id, validation_status=status,
        candidate_node_ids=candidates, details=details, requested_by=actor.username,
    )
    db.add(item)
    add_audit(db, action="biological_identifier.validated", resource_type="biological_identifier_validation",
              resource_id=item.validation_id, reason="Local deterministic cross-reference validation",
              actor_id=actor.username, details={"validation_status": status, "canonical_curie": canonical_curie})
    db.commit(); db.refresh(item)
    return {
        "validation_id": item.validation_id, "raw_identifier": item.raw_identifier,
        "canonical_curie": item.canonical_curie, "namespace_prefix": item.namespace_prefix,
        "accession": item.accession, "validation_status": item.validation_status,
        "candidate_node_ids": item.candidate_node_ids, "details": item.details,
        "requested_by": item.requested_by, "created_at": _iso(item.created_at),
        "interpretation": "Local registry check only. No external database was queried; match is not proof of biological identity or correctness.",
    }


@app.get("/biological-identifiers/validations/{validation_id}", tags=["biological-identity", "validation"])
def read_identifier_validation(
    validation_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    item = db.get(BiologicalIdentifierValidation, validation_id)
    if item is None:
        raise HTTPException(404, "Identifier validation not found")
    return {"validation_id": item.validation_id, "raw_identifier": item.raw_identifier,
            "canonical_curie": item.canonical_curie, "namespace_prefix": item.namespace_prefix,
            "accession": item.accession, "validation_status": item.validation_status,
            "candidate_node_ids": item.candidate_node_ids, "details": item.details,
            "requested_by": item.requested_by, "created_at": _iso(item.created_at)}


@app.post("/biological-identifiers/nodes/{node_id}/synonyms", status_code=201, tags=["biological-identity", "synonyms"])
def create_biological_synonym(
    node_id: str,
    payload: BiologicalEntitySynonymCreate,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    if db.get(BiologicalNetworkNode, node_id) is None:
        raise HTTPException(404, "Biological node not found")
    if db.get(BiologicalEntitySynonym, payload.synonym_id):
        raise HTTPException(409, "Synonym ID already exists")
    if payload.taxon_id and db.get(BiologicalTaxon, payload.taxon_id) is None:
        raise HTTPException(422, "taxon_id is not registered in the local taxonomy registry")
    item = BiologicalEntitySynonym(**payload.model_dump(), node_id=node_id, created_by=actor.username)
    db.add(item)
    add_audit(db, action="biological_entity_synonym.proposed", resource_type="biological_entity_synonym",
              resource_id=item.synonym_id, reason="Synonym proposal created; identity is unchanged", actor_id=actor.username)
    db.commit(); db.refresh(item)
    return _synonym_payload(item, db)


@app.get("/biological-identifiers/nodes/{node_id}/synonyms", tags=["biological-identity", "synonyms"])
def list_biological_synonyms(
    node_id: str,
    include_rejected: bool = False,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    if db.get(BiologicalNetworkNode, node_id) is None:
        raise HTTPException(404, "Biological node not found")
    rows = db.scalars(select(BiologicalEntitySynonym).where(
        BiologicalEntitySynonym.node_id == node_id).order_by(BiologicalEntitySynonym.created_at)).all()
    payloads = [_synonym_payload(x, db) for x in rows]
    if not include_rejected:
        payloads = [x for x in payloads if x["review_status"] != "reject"]
    return payloads


@app.post("/biological-identifiers/synonyms/{synonym_id}/reviews", status_code=201, tags=["biological-identity", "synonyms"])
def review_biological_synonym(
    synonym_id: str,
    payload: BiologicalEntitySynonymReviewCreate,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("curator", "admin")),
):
    synonym = db.get(BiologicalEntitySynonym, synonym_id)
    if synonym is None:
        raise HTTPException(404, "Synonym proposal not found")
    if synonym.created_by == actor.username:
        raise HTTPException(403, "Synonym author cannot review their own proposal")
    if db.get(BiologicalEntitySynonymReview, payload.review_id):
        raise HTTPException(409, "Review ID already exists")
    item = BiologicalEntitySynonymReview(
        **payload.model_dump(), synonym_id=synonym_id, reviewed_by=actor.username,
    )
    db.add(item)
    add_audit(db, action="biological_entity_synonym.reviewed", resource_type="biological_entity_synonym",
              resource_id=synonym_id, reason="Independent synonym review recorded", actor_id=actor.username,
              details={"decision": payload.decision})
    db.commit(); db.refresh(item)
    return {"review_id": item.review_id, "synonym_id": item.synonym_id, "decision": item.decision,
            "rationale": item.rationale, "reviewed_by": item.reviewed_by, "created_at": _iso(item.created_at),
            "identity_effect": "none; review does not merge nodes or establish equivalence of biological entities"}


# Controlled external reference adapters and version-aware public source snapshots (V3.9.0)
_EXTERNAL_SOURCE_CATALOG = {
    "hgnc": {
        "name": "HUGO Gene Nomenclature Committee",
        "database": "HGNC",
        "base_url": "https://rest.genenames.org/",
        "query_types": ["symbol", "hgnc_id"],
        "reference": "https://www.genenames.org/help/rest/",
        "notes": "Uses fetch endpoints and the /info lastModified metadata. HGNC documents a maximum of 10 requests/second.",
    },
    "uniprot": {
        "name": "UniProt Knowledgebase",
        "database": "UniProtKB",
        "base_url": "https://rest.uniprot.org/uniprotkb/",
        "query_types": ["accession"],
        "reference": "https://www.uniprot.org/api-documentation",
        "notes": "Retrieves one UniProtKB entry by accession and captures release headers when supplied.",
    },
    "reactome": {
        "name": "Reactome Content Service",
        "database": "Reactome",
        "base_url": "https://reactome.org/ContentService/",
        "query_types": ["stable_id"],
        "reference": "https://reactome.org/dev/content-service/",
        "notes": "Retrieves one stable-ID object and queries the database version endpoint.",
    },
}


def _external_fetch_payload(item: BiologicalExternalReferenceFetch, cache_hit: bool = False):
    return {
        "fetch_id": item.fetch_id,
        "source_catalog": item.source_catalog,
        "query_type": item.query_type,
        "query_value": item.query_value,
        "requested_uri": item.requested_uri,
        "request_digest": item.request_digest,
        "fetch_status": item.fetch_status,
        "http_status": item.http_status,
        "source_release": item.source_release,
        "source_release_date": item.source_release_date,
        "response_count": item.response_count,
        "response_digest": item.response_digest,
        "response": item.response_json,
        "error_code": item.error_code,
        "error_summary": item.error_summary,
        "retry_after": item.retry_after,
        "fetched_at": _iso(item.fetched_at),
        "requested_by": item.requested_by,
        "cache_hit": cache_hit,
        "curation_effect": "none; external source snapshots are isolated and do not modify canonical nodes, edges, identifiers or evidence",
    }


@app.get("/external-references/sources", tags=["external-references"])
def list_external_reference_sources(
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    return [
        {"source_catalog": key, **value, "automatic_promotion": False}
        for key, value in _EXTERNAL_SOURCE_CATALOG.items()
    ]


@app.post("/external-references/lookups", status_code=201, tags=["external-references"])
def lookup_external_reference(
    payload: ExternalReferenceLookupCreate,
    response: Response,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    try:
        normalized_value = validate_query(payload.source_catalog, payload.query_type, payload.query_value)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    now = datetime.now(timezone.utc)
    if not payload.force_refresh:
        cached = db.scalar(
            select(BiologicalExternalReferenceFetch)
            .where(
                BiologicalExternalReferenceFetch.source_catalog == payload.source_catalog,
                BiologicalExternalReferenceFetch.query_type == payload.query_type,
                BiologicalExternalReferenceFetch.query_value == normalized_value,
                BiologicalExternalReferenceFetch.fetch_status == "success",
                BiologicalExternalReferenceFetch.fetched_at >= now - timedelta(hours=1),
            )
            .order_by(BiologicalExternalReferenceFetch.fetched_at.desc())
        )
        if cached is not None:
            response.status_code = 200
            return _external_fetch_payload(cached, cache_hit=True)

    result = fetch_external_record(payload.source_catalog, payload.query_type, normalized_value)
    request_digest = sha256_hex(result.requested_uri.encode("utf-8"))
    response_digest = sha256_hex(canonical_json(result.response_json)) if result.response_json is not None else None
    item = BiologicalExternalReferenceFetch(
        fetch_id=new_id("EXTREF"),
        source_catalog=result.source_catalog,
        query_type=result.query_type,
        query_value=result.query_value,
        requested_uri=result.requested_uri,
        request_digest=request_digest,
        fetch_status=result.fetch_status,
        http_status=result.http_status,
        source_release=result.source_release,
        source_release_date=result.source_release_date,
        response_count=result.response_count,
        response_digest=response_digest,
        response_json=result.response_json,
        error_code=result.error_code,
        error_summary=result.error_summary,
        retry_after=result.retry_after,
        requested_by=actor.username,
    )
    db.add(item)
    add_audit(
        db,
        action="external_reference.lookup_recorded",
        resource_type="external_reference_fetch",
        resource_id=item.fetch_id,
        reason="Bounded public external-reference lookup; response stored as an immutable snapshot",
        actor_id=actor.username,
        details={
            "source_catalog": item.source_catalog,
            "query_type": item.query_type,
            "query_value": item.query_value,
            "fetch_status": item.fetch_status,
            "http_status": item.http_status,
            "source_release": item.source_release,
            "response_digest": item.response_digest,
        },
    )
    db.commit()
    db.refresh(item)
    return _external_fetch_payload(item)


@app.get("/external-references/lookups", tags=["external-references"])
def list_external_reference_lookups(
    source_catalog: str | None = None,
    query_value: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    stmt = select(BiologicalExternalReferenceFetch).order_by(BiologicalExternalReferenceFetch.fetched_at.desc())
    if source_catalog:
        if source_catalog not in _EXTERNAL_SOURCE_CATALOG:
            raise HTTPException(422, "Unsupported source_catalog")
        stmt = stmt.where(BiologicalExternalReferenceFetch.source_catalog == source_catalog)
    if query_value:
        stmt = stmt.where(BiologicalExternalReferenceFetch.query_value == query_value)
    return [_external_fetch_payload(x) for x in db.scalars(stmt.limit(limit)).all()]


@app.get("/external-references/lookups/{fetch_id}", tags=["external-references"])
def read_external_reference_lookup(
    fetch_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    item = db.get(BiologicalExternalReferenceFetch, fetch_id)
    if item is None:
        raise HTTPException(404, "External reference snapshot not found")
    return _external_fetch_payload(item)


def _changed_json_paths(old, new, prefix="", max_paths=100):
    """Return deterministic JSON paths, descending into objects and same-index arrays."""
    paths = []
    if isinstance(old, dict) and isinstance(new, dict):
        for key in sorted(set(old) | set(new)):
            child = f"{prefix}.{key}" if prefix else str(key)
            if key not in old or key not in new:
                paths.append(child)
            else:
                paths.extend(_changed_json_paths(old[key], new[key], child, max_paths - len(paths)))
            if len(paths) >= max_paths:
                return paths[:max_paths]
        return paths
    if isinstance(old, list) and isinstance(new, list):
        common = min(len(old), len(new))
        for index in range(common):
            child = f"{prefix}[{index}]" if prefix else f"[{index}]"
            paths.extend(_changed_json_paths(old[index], new[index], child, max_paths - len(paths)))
            if len(paths) >= max_paths:
                return paths[:max_paths]
        if len(old) != len(new):
            paths.append(f"{prefix}.__length__" if prefix else "$root.__length__")
            longer = new if len(new) > len(old) else old
            for index in range(common, len(longer)):
                paths.append(f"{prefix}[{index}]" if prefix else f"[{index}]")
                if len(paths) >= max_paths:
                    return paths[:max_paths]
        return paths[:max_paths]
    if old != new:
        return [prefix or "$root"]
    return []


@app.get("/external-references/changes/{source_catalog}/{query_type}/{query_value}", tags=["external-references"])
def compare_external_reference_snapshots(
    source_catalog: str,
    query_type: str,
    query_value: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    if source_catalog not in _EXTERNAL_SOURCE_CATALOG:
        raise HTTPException(422, "Unsupported source_catalog")
    try:
        normalized = validate_query(source_catalog, query_type, query_value)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    rows = db.scalars(
        select(BiologicalExternalReferenceFetch)
        .where(
            BiologicalExternalReferenceFetch.source_catalog == source_catalog,
            BiologicalExternalReferenceFetch.query_type == query_type,
            BiologicalExternalReferenceFetch.query_value == normalized,
            BiologicalExternalReferenceFetch.fetch_status == "success",
        )
        .order_by(BiologicalExternalReferenceFetch.fetched_at.desc())
        .limit(2)
    ).all()
    if not rows:
        return {"status": "no_successful_snapshot", "source_catalog": source_catalog,
                "query_type": query_type, "query_value": normalized, "comparisons": []}
    if len(rows) == 1:
        return {"status": "first_observation", "latest_fetch_id": rows[0].fetch_id,
                "source_release": rows[0].source_release, "response_digest": rows[0].response_digest,
                "comparisons": []}
    latest, previous = rows[0], rows[1]
    if previous.response_json is None or latest.response_json is None:
        changed = None
        status = "not_comparable"
        fields = []
    else:
        fields = _changed_json_paths(previous.response_json, latest.response_json)
        changed = previous.response_digest != latest.response_digest
        status = "changed" if changed else "unchanged"
    return {
        "status": status,
        "source_catalog": source_catalog,
        "query_type": query_type,
        "query_value": normalized,
        "previous": {"fetch_id": previous.fetch_id, "fetched_at": _iso(previous.fetched_at),
                     "source_release": previous.source_release, "response_digest": previous.response_digest},
        "latest": {"fetch_id": latest.fetch_id, "fetched_at": _iso(latest.fetched_at),
                   "source_release": latest.source_release, "response_digest": latest.response_digest},
        "changed": changed,
        "changed_fields": fields,
        "change_detection": "deterministic JSON snapshot comparison; not a biological significance assessment",
    }


# External snapshot -> normalized quarantined staging bridge (V4.0.0)
_EXTERNAL_BRIDGE_TRANSFORM_VERSION = "1.0.0"

def _nested_value(data, *path, default=None):
    value = data
    for key in path:
        if not isinstance(value, dict):
            return default
        value = value.get(key)
    return default if value is None else value

def _string_list(value, limit=30):
    if value is None:
        return []
    values = value if isinstance(value, list) else [value]
    out = []
    for item in values:
        if isinstance(item, dict):
            item = item.get("value") or item.get("symbol") or item.get("name")
        if item is not None:
            cleaned = str(item).strip()
            if cleaned and cleaned not in out:
                out.append(cleaned[:300])
        if len(out) >= limit:
            break
    return out

def _normalize_external_snapshot(fetch: BiologicalExternalReferenceFetch):
    """Convert an immutable, already-fetched response into bounded node-like staging records.

    This function deliberately emits candidates, not canonical assertions or interactions.
    """
    source = fetch.source_catalog
    response = fetch.response_json
    if source == "hgnc":
        docs = _nested_value(response, "response", "docs", default=[])
        if not isinstance(docs, list):
            raise HTTPException(422, "HGNC snapshot has no valid response.docs array")
        raw_records = docs
    elif source in {"uniprot", "reactome"}:
        raw_records = [response]
    else:
        raise HTTPException(422, "Unsupported external snapshot source")

    normalized = []
    skipped = []
    for index, raw in enumerate(raw_records):
        if not isinstance(raw, dict):
            skipped.append({"index": index, "reason": "record_not_object"})
            continue
        if source == "hgnc":
            accession = str(raw.get("hgnc_id") or "").removeprefix("HGNC:").strip()
            label = str(raw.get("symbol") or "").strip()
            description = str(raw.get("name") or "").strip()
            if not accession or not accession.isdigit() or not label:
                skipped.append({"index": index, "reason": "missing_hgnc_id_or_symbol"})
                continue
            aliases = _string_list(raw.get("alias_symbol")) + _string_list(raw.get("prev_symbol"))
            node_type, taxon_id, organism_code = "gene", "9606", "human"
            identifier_namespace, curie_prefix = "hgnc", "hgnc"
        elif source == "uniprot":
            accession = str(raw.get("primaryAccession") or "").strip()
            recommended = _nested_value(raw, "proteinDescription", "recommendedName", "fullName", "value")
            if not recommended:
                submitted = raw.get("proteinDescription", {}).get("submittedName", []) if isinstance(raw.get("proteinDescription"), dict) else []
                recommended = _nested_value(submitted[0], "fullName", "value") if submitted else None
            label = str(recommended or raw.get("uniProtkbId") or accession).strip()
            genes = raw.get("genes") if isinstance(raw.get("genes"), list) else []
            gene_label = _nested_value(genes[0], "geneName", "value") if genes else None
            description = str(label)
            taxon_value = _nested_value(raw, "organism", "taxonId")
            taxon_id = str(taxon_value) if taxon_value else None
            organism_code = "human" if taxon_id == "9606" else (f"taxon:{taxon_id}" if taxon_id else "unknown")
            aliases = _string_list([gene_label] if gene_label else [])
            node_type, identifier_namespace, curie_prefix = "protein", "uniprot", "uniprot"
            if not accession:
                skipped.append({"index": index, "reason": "missing_primary_accession"})
                continue
        else:  # reactome
            accession = str(raw.get("stId") or "").strip()
            label = str(raw.get("displayName") or "").strip()
            schema_class = str(raw.get("schemaClass") or "")
            if not accession or not label:
                skipped.append({"index": index, "reason": "missing_stable_id_or_display_name"})
                continue
            if schema_class not in {"Pathway", "Reaction", "ReactionlikeEvent"}:
                skipped.append({"index": index, "reason": "unsupported_reactome_schema_class", "schema_class": schema_class[:80]})
                continue
            description = f"Reactome {schema_class}: {label}"
            taxon_value = _nested_value(raw, "species", "taxId") or raw.get("taxId")
            taxon_id = str(taxon_value) if taxon_value else None
            species_name = raw.get("speciesName") or _nested_value(raw, "species", "displayName")
            organism_code = "human" if taxon_id == "9606" or str(species_name).casefold() == "homo sapiens" else (f"taxon:{taxon_id}" if taxon_id else "unknown")
            aliases = []
            node_type, identifier_namespace, curie_prefix = "process", "reactome", "reactome"
        source_record_digest = _mapping_record_digest(raw)
        normalized.append({
            "source_identifier": accession,
            "curie": f"{curie_prefix}:{accession}",
            "identifier_namespace": identifier_namespace,
            "label": label[:200],
            "node_type": node_type,
            "organism_code": organism_code[:40],
            "taxon_id": taxon_id,
            "description": description[:3000],
            "synonyms": aliases[:30],
            "source_record_digest": source_record_digest,
            "source_fetch_id": fetch.fetch_id,
            "source_response_digest": fetch.response_digest,
            "source_release": fetch.source_release,
            "source_uri": fetch.requested_uri,
            "candidate_only": True,
        })
    if not normalized:
        raise HTTPException(422, "No records could be normalized from this external snapshot")
    if len(normalized) > 500:
        raise HTTPException(413, "Snapshot contains more than 500 normalized records; split the import before staging")
    if len(canonical_json(normalized)) > 500_000:
        raise HTTPException(413, "Normalized staging payload exceeds the 500 KB quarantine limit")
    report = {
        "transform_version": _EXTERNAL_BRIDGE_TRANSFORM_VERSION,
        "source_catalog": source,
        "snapshot_fetch_id": fetch.fetch_id,
        "snapshot_digest": fetch.response_digest,
        "normalized_records": len(normalized),
        "skipped_records": skipped,
        "created_as": "quarantined_node_candidates",
        "canonical_registry_mutated": False,
        "relationships_created": 0,
        "automatic_identity_assertions": 0,
    }
    return normalized, report

def _external_bridge_payload(item: BiologicalExternalStagingBridge, db: Session):
    batch = db.get(BiologicalNetworkImportBatch, item.import_id)
    return {
        "bridge_id": item.bridge_id, "fetch_id": item.fetch_id, "import_id": item.import_id,
        "source_catalog": item.source_catalog, "source_release": item.source_release,
        "source_response_digest": item.source_response_digest,
        "staged_payload_digest": item.staged_payload_digest,
        "transform_version": item.transform_version, "record_count": item.record_count,
        "transformation_report": item.transformation_report,
        "created_by": item.created_by, "created_at": _iso(item.created_at),
        "import_status": _import_batch_state(db, batch)["status"] if batch else "missing_import_batch",
        "mapping_suggestions_endpoint": f"/biological-network/imports/{item.import_id}/mapping-suggestions",
        "license_review_endpoint": f"/biological-network/imports/{item.import_id}/license-reviews",
        "workflow_runs_endpoint": f"/external-references/staging-bridges/{item.bridge_id}/workflow-runs",
        "orchestrate_endpoint": f"/external-references/staging-bridges/{item.bridge_id}/workflow-runs",
        "automatic_promotion": False,
    }

@app.post("/external-references/staging-bridges", status_code=201, tags=["external-references", "imports"])
def create_external_snapshot_staging_bridge(
    payload: ExternalSnapshotStagingBridgeCreate,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    fetch = db.get(BiologicalExternalReferenceFetch, payload.fetch_id)
    if fetch is None:
        raise HTTPException(404, "External reference snapshot not found")
    if fetch.fetch_status != "success" or fetch.response_json is None or not fetch.response_digest:
        raise HTTPException(422, "Only successful snapshots with a stored response and digest can be bridged")
    if db.get(BiologicalExternalStagingBridge, payload.bridge_id):
        raise HTTPException(409, "Bridge ID already exists")
    if db.get(BiologicalNetworkImportBatch, payload.import_id):
        raise HTTPException(409, "Import batch ID already exists")
    prior = db.scalar(select(BiologicalExternalStagingBridge).where(BiologicalExternalStagingBridge.fetch_id == fetch.fetch_id))
    if prior:
        raise HTTPException(409, f"Snapshot already bridged as {prior.bridge_id}")

    records, report = _normalize_external_snapshot(fetch)
    profile = {
        "source_identifier_path": "source_identifier",
        "label_path": "label",
        "identifier_namespace": fetch.source_catalog,
        "source_catalog": fetch.source_catalog,
        "taxon_path": "taxon_id",
        "node_type_path": "node_type",
        "transform_version": _EXTERNAL_BRIDGE_TRANSFORM_VERSION,
        "source_fetch_id": fetch.fetch_id,
        "source_response_digest": fetch.response_digest,
        "source_release_date": fetch.source_release_date,
    }
    staged_bytes = canonical_json({"records": records, "mapping_profile": profile})
    staged_digest = sha256_hex(staged_bytes)
    batch = BiologicalNetworkImportBatch(
        import_id=payload.import_id, source_catalog="generic", source_release=fetch.source_release or "unreported",
        source_uri=fetch.requested_uri, data_format="json", payload_digest=staged_digest,
        mapping_profile=profile, record_count=len(records), staged_records=records,
        notes=(payload.notes + "\n" if payload.notes else "") + f"Bridged from immutable {fetch.source_catalog} snapshot {fetch.fetch_id}; original response retained separately.",
        created_by=actor.username,
    )
    bridge = BiologicalExternalStagingBridge(
        bridge_id=payload.bridge_id, fetch_id=fetch.fetch_id, import_id=payload.import_id,
        source_catalog=fetch.source_catalog, source_release=fetch.source_release or "unreported",
        source_response_digest=fetch.response_digest, staged_payload_digest=staged_digest,
        transform_version=_EXTERNAL_BRIDGE_TRANSFORM_VERSION, record_count=len(records),
        transformation_report=report, created_by=actor.username,
    )
    try:
        db.add(batch); db.flush()
        db.add(bridge)
        add_audit(db, action="external_reference.snapshot_bridged", resource_type="external_staging_bridge", resource_id=payload.bridge_id, reason="Immutable external snapshot transformed into quarantined node candidates", actor_id=actor.username, details={"fetch_id": fetch.fetch_id, "import_id": payload.import_id, "source_catalog": fetch.source_catalog, "source_response_digest": fetch.response_digest, "staged_payload_digest": staged_digest, "record_count": len(records)})
        db.commit(); db.refresh(bridge)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Snapshot or import batch was bridged concurrently or already exists") from exc
    return _external_bridge_payload(bridge, db)

@app.get("/external-references/staging-bridges", tags=["external-references", "imports"])
def list_external_snapshot_staging_bridges(
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    rows = db.scalars(select(BiologicalExternalStagingBridge).order_by(BiologicalExternalStagingBridge.created_at.desc()).limit(limit)).all()
    return [_external_bridge_payload(item, db) for item in rows]

@app.get("/external-references/staging-bridges/{bridge_id}", tags=["external-references", "imports"])
def read_external_snapshot_staging_bridge(
    bridge_id: str, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    item = db.get(BiologicalExternalStagingBridge, bridge_id)
    if item is None:
        raise HTTPException(404, "External staging bridge not found")
    return _external_bridge_payload(item, db)

@app.get("/external-references/staging-bridges/{bridge_id}/records", tags=["external-references", "imports"])
def read_external_snapshot_staging_records(
    bridge_id: str, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    item = db.get(BiologicalExternalStagingBridge, bridge_id)
    if item is None:
        raise HTTPException(404, "External staging bridge not found")
    batch = db.get(BiologicalNetworkImportBatch, item.import_id)
    return {"bridge_id": bridge_id, "import_id": item.import_id, "source_response_digest": item.source_response_digest, "staged_payload_digest": item.staged_payload_digest, "records": batch.staged_records if batch else [], "record_count": batch.record_count if batch else 0, "canonical_registry_mutated": False}


# Snapshot-to-mapping workflow orchestration (V4.1.0)
_EXTERNAL_WORKFLOW_VERSION = "1.0.0"


def _external_workflow_payload(item: BiologicalExternalStagingWorkflow):
    return {
        "workflow_id": item.workflow_id,
        "bridge_id": item.bridge_id,
        "import_id": item.import_id,
        "fetch_id": item.fetch_id,
        "source_catalog": item.source_catalog,
        "source_release": item.source_release,
        "source_response_digest": item.source_response_digest,
        "staged_payload_digest": item.staged_payload_digest,
        "workflow_version": item.workflow_version,
        "report_digest": item.report_digest,
        "record_count": item.record_count,
        "mapping_ids": item.mapping_ids,
        "workflow_report": item.workflow_report,
        "created_by": item.created_by,
        "created_at": _iso(item.created_at),
        "automatic_review": False,
        "automatic_promotion": False,
        "canonical_registry_mutated": False,
    }


def _taxon_match_state(source_taxon, canonical_taxon):
    if source_taxon and canonical_taxon:
        return "match" if str(source_taxon) == str(canonical_taxon) else "mismatch"
    if not source_taxon and not canonical_taxon:
        return "both_unspecified"
    return "incomplete"


def _compare_snapshot_for_workflow(db: Session, fetch: BiologicalExternalReferenceFetch):
    previous_rows = db.scalars(
        select(BiologicalExternalReferenceFetch)
        .where(
            BiologicalExternalReferenceFetch.source_catalog == fetch.source_catalog,
            BiologicalExternalReferenceFetch.query_type == fetch.query_type,
            BiologicalExternalReferenceFetch.query_value == fetch.query_value,
            BiologicalExternalReferenceFetch.fetch_status == "success",
            BiologicalExternalReferenceFetch.fetch_id != fetch.fetch_id,
            BiologicalExternalReferenceFetch.fetched_at < fetch.fetched_at,
        )
        .order_by(BiologicalExternalReferenceFetch.fetched_at.desc(), BiologicalExternalReferenceFetch.fetch_id.desc())
        .limit(1)
    ).all()
    if not previous_rows:
        return {
            "status": "first_observation",
            "previous_fetch_id": None,
            "latest_fetch_id": fetch.fetch_id,
            "changed": None,
            "changed_fields": [],
            "interpretation": "No earlier successful snapshot was available for this exact source query.",
        }
    previous = previous_rows[0]
    if previous.response_json is None or fetch.response_json is None:
        status, changed, fields = "not_comparable", None, []
    else:
        fields = _changed_json_paths(previous.response_json, fetch.response_json)
        changed = previous.response_digest != fetch.response_digest
        status = "changed" if changed else "unchanged"
    return {
        "status": status,
        "previous_fetch_id": previous.fetch_id,
        "latest_fetch_id": fetch.fetch_id,
        "previous_release": previous.source_release,
        "latest_release": fetch.source_release,
        "previous_digest": previous.response_digest,
        "latest_digest": fetch.response_digest,
        "changed": changed,
        "changed_fields": fields,
        "interpretation": "Deterministic JSON structure comparison only; not a biological significance assessment.",
    }


def _candidate_node_payload(record: dict, digest: str, import_id: str) -> dict:
    namespace = str(record.get("identifier_namespace") or "external")[:60]
    accession = str(record.get("source_identifier") or "")[:300]
    identifiers = [{"namespace": namespace, "value": accession}] if accession else []
    payload = {
        "node_id": f"CAND-{hashlib.sha256(f'{import_id}|{digest}'.encode('utf-8')).hexdigest()[:24]}",
        "label": str(record.get("label") or accession or "Unlabelled candidate")[:200],
        "node_type": str(record.get("node_type") or "process"),
        "organism_code": str(record.get("organism_code") or "unknown")[:40],
        "taxon_id": str(record.get("taxon_id")) if record.get("taxon_id") else None,
        "identifiers": identifiers,
        "domain_codes": [],
        "description": str(record.get("description") or "")[:3000],
        "synthetic": False,
    }
    try:
        return BiologicalNetworkNodeCreate.model_validate(payload).model_dump()
    except Exception as exc:
        raise HTTPException(422, f"Normalized source record cannot form a valid node draft: {exc}") from exc


@app.post("/external-references/staging-bridges/{bridge_id}/workflow-runs", status_code=201, tags=["external-references", "imports"])
def orchestrate_external_staging_workflow(
    bridge_id: str,
    payload: ExternalSnapshotWorkflowCreate,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    bridge = db.get(BiologicalExternalStagingBridge, bridge_id)
    if bridge is None:
        raise HTTPException(404, "External staging bridge not found")
    if db.get(BiologicalExternalStagingWorkflow, payload.workflow_id):
        raise HTTPException(409, "Workflow ID already exists")
    batch = db.get(BiologicalNetworkImportBatch, bridge.import_id)
    fetch = db.get(BiologicalExternalReferenceFetch, bridge.fetch_id)
    if batch is None or fetch is None:
        raise HTTPException(409, "Bridge dependencies are incomplete")
    if (fetch.fetch_status != "success" or fetch.response_json is None
            or fetch.response_digest != bridge.source_response_digest
            or fetch.source_catalog != bridge.source_catalog
            or sha256_hex(canonical_json(fetch.response_json)) != fetch.response_digest):
        raise HTTPException(409, "Bridge no longer matches the verified immutable external snapshot")
    staged_bytes = canonical_json({"records": batch.staged_records, "mapping_profile": batch.mapping_profile})
    if sha256_hex(staged_bytes) != bridge.staged_payload_digest or batch.payload_digest != bridge.staged_payload_digest:
        raise HTTPException(409, "Staging payload digest verification failed; workflow was not run")
    if len(batch.staged_records) != bridge.record_count or not batch.staged_records:
        raise HTTPException(409, "Staging record count does not match the bridge contract")

    nodes = db.scalars(select(BiologicalNetworkNode)).all()
    existing_mappings = db.scalars(
        select(BiologicalNetworkImportMapping)
        .where(BiologicalNetworkImportMapping.import_id == batch.import_id)
        .order_by(BiologicalNetworkImportMapping.created_at, BiologicalNetworkImportMapping.mapping_id)
    ).all()
    by_record_index: dict[int, list[BiologicalNetworkImportMapping]] = {}
    for mapping in existing_mappings:
        by_record_index.setdefault(mapping.record_index, []).append(mapping)

    # Index canonical cross-references while preserving type and taxonomic context.
    identifier_index: dict[tuple[str, str], list[BiologicalNetworkNode]] = {}
    label_index: dict[tuple[str, str], list[BiologicalNetworkNode]] = {}
    for node in nodes:
        for identifier in node.identifiers or []:
            namespace = str(identifier.get("namespace", "")).casefold()
            value = str(identifier.get("value", "")).casefold()
            if namespace and value:
                identifier_index.setdefault((namespace, value), []).append(node)
        label_index.setdefault((node.node_type, node.label.casefold()), []).append(node)
    # Cross-reference assertions created by the ontology-aware identity module are
    # also first-class lookup candidates; do not rely only on node JSON metadata.
    for reference in db.scalars(select(BiologicalEntityIdentifier)).all():
        node = db.get(BiologicalNetworkNode, reference.node_id)
        if node is not None and reference.namespace_prefix and reference.accession:
            identifier_index.setdefault(
                (reference.namespace_prefix.casefold(), reference.accession.casefold()), []
            ).append(node)
    for key, candidates_for_key in list(identifier_index.items()):
        unique_by_id = {candidate.node_id: candidate for candidate in candidates_for_key}
        identifier_index[key] = list(unique_by_id.values())

    duplicate_keys: dict[tuple[str, str], int] = {}
    draft_rows = []
    records_report = []
    summary = {
        "record_count": len(batch.staged_records),
        "drafts_created": 0,
        "matched_exact_identifier": 0,
        "new_node_candidates": 0,
        "ambiguous": 0,
        "conflicts": 0,
        "unmapped": 0,
        "duplicate_source_records": 0,
        "already_proposed": 0,
        "stale_existing_mappings": 0,
    }

    for index, record in enumerate(batch.staged_records):
        if not isinstance(record, dict):
            summary["unmapped"] += 1
            records_report.append({"record_index": index, "status": "unmapped", "reason": "record_not_object"})
            continue
        record_digest = _mapping_record_digest(record)
        prior_for_index = by_record_index.get(index, [])
        if prior_for_index:
            if all(row.source_record_digest == record_digest for row in prior_for_index):
                summary["already_proposed"] += 1
                records_report.append({
                    "record_index": index, "status": "already_proposed",
                    "mapping_ids": [row.mapping_id for row in prior_for_index],
                    "source_record_digest": record_digest,
                })
            else:
                summary["stale_existing_mappings"] += 1
                records_report.append({
                    "record_index": index, "status": "stale_existing_mapping",
                    "mapping_ids": [row.mapping_id for row in prior_for_index],
                    "current_source_record_digest": record_digest,
                    "stored_source_record_digests": sorted({row.source_record_digest for row in prior_for_index}),
                })
            continue

        source_identifier = str(record.get("source_identifier") or "").strip()
        namespace = str(record.get("identifier_namespace") or "").strip()
        node_type = str(record.get("node_type") or "process").strip()
        taxon_id = str(record.get("taxon_id")) if record.get("taxon_id") else None
        duplicate_key = (namespace.casefold(), source_identifier.casefold())
        if source_identifier and duplicate_key in duplicate_keys:
            summary["duplicate_source_records"] += 1
            status, strategy = "conflict", "cross_reference"
            reason = f"Duplicate source identifier also occurs at record index {duplicate_keys[duplicate_key]}"
            proposed_payload = {"reason": reason, "duplicate_of_record_index": duplicate_keys[duplicate_key]}
            canonical_id = None
            candidates = []
        else:
            if source_identifier:
                duplicate_keys[duplicate_key] = index
            exact = identifier_index.get((namespace.casefold(), source_identifier.casefold()), []) if source_identifier and namespace else []
            candidates = []
            if exact:
                compatible = []
                incompatibilities = []
                incomplete_context = []
                for node in exact:
                    if node.node_type != node_type:
                        incompatibilities.append({"node_id": node.node_id, "reason": "node_type_mismatch"})
                        continue
                    taxon_state = _taxon_match_state(taxon_id, node.taxon_id)
                    if taxon_state == "mismatch":
                        incompatibilities.append({"node_id": node.node_id, "reason": "taxon_mismatch"})
                    elif taxon_state == "incomplete":
                        incomplete_context.append(node.node_id)
                    else:
                        compatible.append(node)
                if incompatibilities:
                    status, strategy = "conflict", "exact_identifier"
                    reason = "Exact identifier exists locally but node type or taxon context conflicts"
                    candidates = [x["node_id"] for x in incompatibilities]
                    proposed_payload = {"reason": reason, "incompatibilities": incompatibilities}
                    canonical_id = None
                elif len(compatible) == 1 and not incomplete_context:
                    status, strategy = "matched", "exact_identifier"
                    reason = "Unique exact namespace/accession match with compatible node type and taxon context"
                    canonical_id = compatible[0].node_id
                    candidates = [canonical_id]
                    proposed_payload = {}
                else:
                    status, strategy = "ambiguous", "exact_identifier"
                    reason = "Multiple exact matches or incomplete taxonomic context require curator resolution"
                    candidates = sorted({x.node_id for x in compatible} | set(incomplete_context))
                    proposed_payload = {"reason": reason, "candidate_entity_ids": candidates}
                    canonical_id = None
            else:
                label_candidates = label_index.get((node_type, str(record.get("label") or "").casefold()), [])
                if label_candidates:
                    status, strategy = "ambiguous", "label_candidate"
                    candidates = sorted({x.node_id for x in label_candidates})
                    reason = "Label match only; label similarity is not identity proof"
                    proposed_payload = {"reason": reason, "candidate_entity_ids": candidates}
                    canonical_id = None
                elif not source_identifier or not namespace:
                    status, strategy = "unmapped", "manual"
                    reason = "Source identifier or namespace is missing"
                    proposed_payload = {"reason": reason}
                    canonical_id = None
                else:
                    status, strategy = "new", "cross_reference"
                    reason = "No local exact identifier or label candidate; new canonical-node draft prepared"
                    proposed_payload = _candidate_node_payload(record, record_digest, batch.import_id)
                    canonical_id = None
                    summary["new_node_candidates"] += 1

        mapping_id = "MAP-" + hashlib.sha256(f"{payload.workflow_id}|{index}|{record_digest}".encode("utf-8")).hexdigest()[:36]
        mapping = BiologicalNetworkImportMapping(
            mapping_id=mapping_id,
            import_id=batch.import_id,
            record_index=index,
            source_identifier=source_identifier or f"missing-index-{index}",
            canonical_entity_type="node",
            canonical_entity_id=canonical_id,
            mapping_status=status,
            mapping_strategy=strategy,
            proposed_payload=proposed_payload,
            source_record_digest=record_digest,
            created_by=actor.username,
        )
        draft_rows.append(mapping)
        summary["drafts_created"] += 1
        if status == "matched":
            summary["matched_exact_identifier"] += 1
        elif status == "ambiguous":
            summary["ambiguous"] += 1
        elif status == "conflict":
            summary["conflicts"] += 1
        elif status == "unmapped":
            summary["unmapped"] += 1
        records_report.append({
            "record_index": index,
            "mapping_id": mapping_id,
            "source_identifier": source_identifier or None,
            "source_record_digest": record_digest,
            "mapping_status": status,
            "mapping_strategy": strategy,
            "canonical_entity_id": canonical_id,
            "candidate_entity_ids": candidates,
            "reason": reason,
            "draft_requires_independent_review": True,
        })

    snapshot_comparison = _compare_snapshot_for_workflow(db, fetch)
    report = {
        "workflow_version": _EXTERNAL_WORKFLOW_VERSION,
        "workflow_id": payload.workflow_id,
        "bridge_id": bridge.bridge_id,
        "import_id": batch.import_id,
        "snapshot": {
            "fetch_id": fetch.fetch_id,
            "source_catalog": fetch.source_catalog,
            "source_release": fetch.source_release,
            "response_digest": fetch.response_digest,
            "staged_payload_digest": bridge.staged_payload_digest,
        },
        "snapshot_comparison": snapshot_comparison,
        "summary": summary,
        "records": records_report,
        "governance": {
            "mapping_drafts_are_not_approvals": True,
            "label_similarity_is_not_identity_proof": True,
            "association_is_not_causality": True,
            "canonical_registry_mutated": False,
            "automatic_review": False,
            "automatic_promotion": False,
        },
        "limitations": [
            "Local identifier and label matching is deterministic candidate generation, not semantic identity validation.",
            "Snapshot comparison reports JSON field differences, not biological significance.",
            "No edge or causal relationship is generated by this workflow.",
            "Source terms still require an independent curator assessment before promotion.",
        ],
    }
    report_bytes = canonical_json(report)
    report_digest = sha256_hex(report_bytes)
    workflow = BiologicalExternalStagingWorkflow(
        workflow_id=payload.workflow_id,
        bridge_id=bridge.bridge_id,
        import_id=batch.import_id,
        fetch_id=fetch.fetch_id,
        source_catalog=fetch.source_catalog,
        source_release=fetch.source_release or "unreported",
        source_response_digest=fetch.response_digest,
        staged_payload_digest=bridge.staged_payload_digest,
        workflow_version=_EXTERNAL_WORKFLOW_VERSION,
        report_digest=report_digest,
        record_count=len(batch.staged_records),
        mapping_ids=[row.mapping_id for row in draft_rows],
        workflow_report=report,
        created_by=actor.username,
    )
    try:
        for row in draft_rows:
            db.add(row)
        db.add(workflow)
        add_audit(
            db, action="external_reference.staging_workflow_orchestrated",
            resource_type="external_staging_bridge", resource_id=bridge.bridge_id,
            reason="Digest-bound mapping drafts and deterministic snapshot comparison generated",
            actor_id=actor.username,
            details={"workflow_id": payload.workflow_id, "import_id": batch.import_id,
                     "report_digest": report_digest, "summary": summary},
        )
        db.commit()
        db.refresh(workflow)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Workflow or mapping draft was created concurrently") from exc
    return _external_workflow_payload(workflow)


@app.get("/external-references/staging-bridges/{bridge_id}/workflow-runs", tags=["external-references", "imports"])
def list_external_staging_workflows(
    bridge_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    if db.get(BiologicalExternalStagingBridge, bridge_id) is None:
        raise HTTPException(404, "External staging bridge not found")
    rows = db.scalars(
        select(BiologicalExternalStagingWorkflow)
        .where(BiologicalExternalStagingWorkflow.bridge_id == bridge_id)
        .order_by(BiologicalExternalStagingWorkflow.created_at, BiologicalExternalStagingWorkflow.workflow_id)
    ).all()
    return [_external_workflow_payload(row) for row in rows]


@app.get("/external-references/workflow-runs/{workflow_id}", tags=["external-references", "imports"])
def read_external_staging_workflow(
    workflow_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    item = db.get(BiologicalExternalStagingWorkflow, workflow_id)
    if item is None:
        raise HTTPException(404, "Staging workflow not found")
    return _external_workflow_payload(item)


# Operational SLOs, metrics, scheduled backups and alerts (V4.7.0)
def _operations_integrity_report(db: Session, *, execution_limit: int = 10000) -> dict[str, Any]:
    execution_ids = db.scalars(
        select(BiologicalNetworkPromotionExecutionEvent.execution_id).distinct()
        .order_by(BiologicalNetworkPromotionExecutionEvent.execution_id).limit(execution_limit + 1)
    ).all()
    truncated = len(execution_ids) > execution_limit
    execution_ids = execution_ids[:execution_limit]
    invalid_chains: list[dict[str, Any]] = []
    interrupted: list[str] = []
    failed: list[str] = []
    for execution_id in execution_ids:
        state = _promotion_execution_state(db, execution_id)
        if not state["event_chain_valid"]:
            invalid_chains.append({"execution_id": execution_id, "status": state["status"]})
        if state["status"] == "interrupted":
            interrupted.append(execution_id)
        if state["status"] == "failed":
            failed.append(execution_id)

    plans = db.scalars(select(BiologicalNetworkPromotionExecutionPlan)
                       .order_by(BiologicalNetworkPromotionExecutionPlan.plan_id)
                       .limit(10001)).all()
    plans_truncated = len(plans) > 10000
    plans = plans[:10000]
    invalid_plans = [x.plan_id for x in plans if not _promotion_plan_payload(x)["plan_digest_valid"]]

    event_ids = set(execution_ids)
    idempotency_rows = db.scalars(select(BiologicalNetworkPromotionExecutionIdempotency)
                                  .order_by(BiologicalNetworkPromotionExecutionIdempotency.idempotency_key)
                                  .limit(10001)).all()
    idempotency_truncated = len(idempotency_rows) > 10000
    idempotency_rows = idempotency_rows[:10000]
    orphan_idempotency = ([] if truncated else
        [x.idempotency_key for x in idempotency_rows if x.execution_id not in event_ids])

    leases = db.scalars(select(BiologicalNetworkPromotionExecutionLease)
                        .order_by(BiologicalNetworkPromotionExecutionLease.plan_id).limit(10001)).all()
    leases_truncated = len(leases) > 10000
    leases = leases[:10000]
    now = datetime.now(timezone.utc)
    expired_leases = [x.plan_id for x in leases if _utc_aware(x.lease_expires_at) <= now]
    orphan_leases = ([] if truncated else
        [x.plan_id for x in leases if x.execution_id not in event_ids])
    incomplete_scan = truncated or plans_truncated or idempotency_truncated or leases_truncated
    status = "fail" if (invalid_chains or invalid_plans or orphan_idempotency or orphan_leases) else (
        "warning" if (interrupted or failed or expired_leases or incomplete_scan) else "pass"
    )
    return {
        "check_type": "ledger_integrity", "status": status,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "scope": {"execution_limit": execution_limit, "execution_scan_truncated": truncated,
                  "plan_scan_truncated": plans_truncated, "idempotency_scan_truncated": idempotency_truncated,
                  "lease_scan_truncated": leases_truncated},
        "counts": {"executions_checked": len(execution_ids), "plans_checked": len(plans),
                   "idempotency_keys_checked": len(idempotency_rows), "leases_checked": len(leases)},
        "invalid_event_chains": invalid_chains, "invalid_plan_digests": invalid_plans,
        "orphan_idempotency_keys": orphan_idempotency, "orphan_leases": orphan_leases,
        "interrupted_executions": interrupted, "failed_executions": failed,
        "expired_leases_requiring_reconciliation": expired_leases,
        "interpretation": "Operational integrity and consistency checks only. A passing report does not establish scientific validity or prove that a full database backup is restorable.",
    }


def _operational_check_payload(row: BiologicalOperationalCheck) -> dict[str, Any]:
    valid = sha256_hex(canonical_json(row.report_json)) == row.report_digest
    return {"check_id": row.check_id, "check_type": row.check_type, "status": row.status,
            "report_digest": row.report_digest, "report_digest_valid": valid,
            "report": row.report_json, "executed_by": row.executed_by,
            "created_at": _iso(row.created_at), "immutable": True}


@app.get("/operations/database/readiness", tags=["operations", "observability"])
def operations_database_readiness(
    db: Session = Depends(get_session), actor: Actor = Depends(require_roles("curator", "admin")),
):
    dialect = db.get_bind().dialect.name
    db.execute(text("SELECT 1")).scalar_one()
    revision = None
    try:
        revision = db.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none()
    except Exception:
        revision = None
    expected = "0021_operational_capacity_assessments"
    return {"status": "ready" if revision == expected else "warning",
            "database_dialect": dialect, "database_ping": "ok",
            "alembic_revision": revision, "expected_alembic_revision": expected,
            "schema_current": revision == expected,
            "note": "Readiness verifies database connectivity and Alembic revision only; it is not a performance, backup or biological validation."}


@app.get("/operations/observability/summary", tags=["operations", "observability"])
def operations_observability_summary(
    db: Session = Depends(get_session), actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    execution_ids = db.scalars(select(BiologicalNetworkPromotionExecutionEvent.execution_id).distinct()
                               .order_by(BiologicalNetworkPromotionExecutionEvent.execution_id).limit(10001)).all()
    execution_scan_truncated = len(execution_ids) > 10000
    execution_ids = execution_ids[:10000]
    status_counts: dict[str, int] = {}
    durations: list[float] = []
    terminal_types = {"completed", "blocked", "failed", "reconciled_completed", "reconciled_no_mutation", "reconciled_partial"}
    event_count = 0
    for execution_id in execution_ids:
        state = _promotion_execution_state(db, execution_id)
        status_counts[state["status"]] = status_counts.get(state["status"], 0) + 1
        event_count += state["event_count"]
        if state["event_chain_valid"] and state["last_event_type"] in terminal_types and state["events"]:
            try:
                started = datetime.fromisoformat(state["events"][0]["created_at"])
                finished = datetime.fromisoformat(state["events"][-1]["created_at"])
                durations.append(max(0.0, (_utc_aware(finished) - _utc_aware(started)).total_seconds()))
            except (TypeError, ValueError):
                pass
    lease_rows = db.scalars(select(BiologicalNetworkPromotionExecutionLease)).all()
    now = datetime.now(timezone.utc)
    expired = sum(1 for row in lease_rows if _utc_aware(row.lease_expires_at) <= now)
    counts = {
        "import_batches": db.scalar(select(func.count()).select_from(BiologicalNetworkImportBatch)) or 0,
        "staging_mappings": db.scalar(select(func.count()).select_from(BiologicalNetworkImportMapping)) or 0,
        "external_fetch_snapshots": db.scalar(select(func.count()).select_from(BiologicalExternalReferenceFetch)) or 0,
        "promotion_plans": db.scalar(select(func.count()).select_from(BiologicalNetworkPromotionExecutionPlan)) or 0,
        "promotion_executions": len(execution_ids), "promotion_events": event_count,
        "operational_checks": db.scalar(select(func.count()).select_from(BiologicalOperationalCheck)) or 0,
        "backup_policies": db.scalar(select(func.count()).select_from(BiologicalBackupPolicy)) or 0,
        "backup_runs": db.scalar(select(func.count()).select_from(BiologicalBackupRun)) or 0,
        "alert_outbox_pending": db.scalar(select(func.count()).select_from(BiologicalAlertOutbox).where(BiologicalAlertOutbox.status == "pending")) or 0,
    }
    return {"application_version": "4.63.0", "database_dialect": db.get_bind().dialect.name,
            "generated_at": datetime.now(timezone.utc).isoformat(), "counts": counts,
            "promotion_execution_counts_by_status": status_counts,
            "promotion_scan_truncated": execution_scan_truncated,
            "promotion_duration_seconds": {"sample_count": len(durations),
                "average": (sum(durations) / len(durations)) if durations else None,
                "maximum": max(durations) if durations else None},
            "leases": {"active": len(lease_rows) - expired, "expired_requiring_reconciliation": expired},
            "slo_objectives": _operations_slo_report(db)["objectives"],
            "interpretation": "Descriptive operational telemetry derived from stored MEDUSA records. No biological or clinical meaning is inferred."}


@app.get("/operations/alerts", tags=["operations", "observability"])
def operations_alerts(
    db: Session = Depends(get_session), actor: Actor = Depends(require_roles("curator", "admin")),
):
    report = _operations_integrity_report(db)
    alerts: list[dict[str, Any]] = []
    for plan_id in report["expired_leases_requiring_reconciliation"]:
        alerts.append({"code": "expired_promotion_lease", "severity": "warning", "resource_id": plan_id,
                       "message": "Lease expirada; reconciliar execução antes de nova tentativa."})
    for execution_id in report["interrupted_executions"]:
        alerts.append({"code": "interrupted_promotion", "severity": "warning", "resource_id": execution_id,
                       "message": "Execução sem evento terminal; requer reconciliação."})
    for item in report["invalid_event_chains"]:
        alerts.append({"code": "ledger_chain_integrity_error", "severity": "critical", "resource_id": item["execution_id"],
                       "message": "Cadeia de eventos inválida; requer investigação manual."})
    for plan_id in report["invalid_plan_digests"]:
        alerts.append({"code": "promotion_plan_digest_error", "severity": "critical", "resource_id": plan_id,
                       "message": "Digest do plano inválido."})
    for key in report["orphan_idempotency_keys"]:
        alerts.append({"code": "orphan_idempotency_key", "severity": "critical", "resource_id": key,
                       "message": "Chave de idempotência sem execução correspondente."})
    for plan_id in report["orphan_leases"]:
        alerts.append({"code": "orphan_promotion_lease", "severity": "critical", "resource_id": plan_id,
                       "message": "Lease sem execução correspondente no ledger."})
    for execution_id in report["failed_executions"]:
        alerts.append({"code": "failed_promotion_execution", "severity": "warning", "resource_id": execution_id,
                       "message": "Execução de promoção terminou em estado failed."})
    slo_report = _operations_slo_report(db)
    now_utc = datetime.now(timezone.utc)
    due_policies = db.scalars(select(BiologicalBackupPolicy).where(
        BiologicalBackupPolicy.enabled.is_(True), BiologicalBackupPolicy.next_run_at <= now_utc
    ).limit(100)).all()
    for policy in due_policies:
        alerts.append({"code": "scheduled_backup_overdue", "severity": "warning",
                       "resource_id": policy.policy_id, "message": "Backup policy is due and has not yet been claimed by the scheduled runner."})
    stale_runs = db.scalars(select(BiologicalBackupRun).where(
        BiologicalBackupRun.status == "started",
        BiologicalBackupRun.started_at <= now_utc - timedelta(hours=2)
    ).limit(100)).all()
    for run in stale_runs:
        alerts.append({"code": "backup_run_stale", "severity": "critical",
                       "resource_id": run.run_id, "message": "Backup run has remained in started state for more than two hours."})
    failed_backup_runs = db.scalars(select(BiologicalBackupRun).where(
        BiologicalBackupRun.status == "failed"
    ).order_by(BiologicalBackupRun.completed_at.desc()).limit(100)).all()
    for run in failed_backup_runs:
        alerts.append({"code": "scheduled_backup_failed", "severity": "warning",
                       "resource_id": run.run_id, "message": "Scheduled database backup failed; inspect the run error and retry policy."})
    for objective_name, objective in slo_report["objectives"].items():
        if objective["status"] == "breached":
            alerts.append({"code": "slo_objective_breached", "severity": "warning",
                           "resource_id": objective_name,
                           "message": f"Operational objective {objective_name} is outside its configured target."})
    if any(value for key, value in report["scope"].items() if key.endswith("_truncated")):
        alerts.append({"code": "integrity_scan_truncated", "severity": "warning", "resource_id": "promotion-ledger",
                       "message": "A varredura atingiu o limite de registros; verifique o escopo antes de interpretar ausência de alertas."})
    return {"status": "critical" if any(x["severity"] == "critical" for x in alerts) else ("warning" if alerts else "clear"),
            "alert_count": len(alerts), "alerts": alerts,
            "scan_scope": report["scope"], "generated_at": datetime.now(timezone.utc).isoformat()}


@app.get("/operations/integrity/ledger", tags=["operations", "observability"])
def operations_ledger_integrity(
    db: Session = Depends(get_session), actor: Actor = Depends(require_roles("curator", "admin")),
):
    return _operations_integrity_report(db)


@app.post("/operations/integrity/ledger/checks", status_code=201, tags=["operations", "observability"])
def create_operations_ledger_check(
    db: Session = Depends(get_session), actor: Actor = Depends(require_roles("curator", "admin")),
):
    report = _operations_integrity_report(db)
    report_digest = sha256_hex(canonical_json(report))
    item = BiologicalOperationalCheck(
        check_id=new_id("OPCHECK"), check_type="ledger_integrity", status=report["status"],
        report_digest=report_digest, report_json=report, executed_by=actor.username,
    )
    db.add(item)
    add_audit(db, action="operations.ledger_integrity_checked", resource_type="operational_check",
              resource_id=item.check_id, reason="Read-only integrity scan of promotion plans and event ledgers",
              actor_id=actor.username, details={"status": item.status, "report_digest": report_digest})
    db.commit(); db.refresh(item)
    return _operational_check_payload(item)


@app.post("/operations/checks", status_code=201, tags=["operations", "observability"])
def record_external_operations_check(
    payload: dict[str, Any] = Body(...), db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("admin")),
):
    check_type = payload.get("check_type")
    status_value = payload.get("status")
    report = payload.get("report")
    allowed_types = {"database_readiness", "backup_verification", "restore_drill"}
    if check_type not in allowed_types or status_value not in {"pass", "warning", "fail"} or not isinstance(report, dict):
        raise HTTPException(422, "check_type, status and report are invalid")
    if len(canonical_json(report)) > 200_000:
        raise HTTPException(413, "Operational report exceeds 200 KB")
    digest = sha256_hex(canonical_json(report))
    item = BiologicalOperationalCheck(check_id=new_id("OPCHECK"), check_type=check_type,
        status=status_value, report_digest=digest, report_json=report, executed_by=actor.username)
    db.add(item)
    add_audit(db, action="operations.external_check_recorded", resource_type="operational_check",
              resource_id=item.check_id, reason="Verified external backup or recovery check report recorded",
              actor_id=actor.username, details={"check_type": check_type, "status": status_value, "report_digest": digest})
    db.commit(); db.refresh(item)
    return _operational_check_payload(item)


@app.get("/operations/checks", tags=["operations", "observability"])
def list_operations_checks(
    check_type: str | None = None, limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_session), actor: Actor = Depends(require_roles("curator", "admin")),
):
    stmt = select(BiologicalOperationalCheck).order_by(BiologicalOperationalCheck.created_at.desc()).limit(limit)
    if check_type:
        if check_type not in {"ledger_integrity", "database_readiness", "backup_verification", "restore_drill"}:
            raise HTTPException(422, "Unsupported operational check type")
        stmt = stmt.where(BiologicalOperationalCheck.check_type == check_type)
    return [_operational_check_payload(x) for x in db.scalars(stmt).all()]


# ---------------------------------------------------------------------------
# V4.7.0 operational SLOs, Prometheus metrics, scheduled backup policies and
# alert outbox. Scheduling/delivery are intentionally executed by one-shot
# external runners (cron/systemd/Kubernetes), not hidden API background tasks.
# ---------------------------------------------------------------------------

_OPERATIONAL_SLO_DEFAULTS = {
    "policy_id": "default", "window_hours": 24,
    "promotion_success_target": 0.95,
    "p95_duration_target_seconds": 300.0,
    "backup_max_age_hours": 24, "enabled": True,
}


def _operations_slo_policy_payload(db: Session) -> dict[str, Any]:
    row = db.get(BiologicalOperationalSLOPolicy, "default")
    if row is None:
        return {**_OPERATIONAL_SLO_DEFAULTS, "configured": False, "updated_by": None, "updated_at": None}
    return {"policy_id": row.policy_id, "window_hours": row.window_hours,
            "promotion_success_target": row.promotion_success_target,
            "p95_duration_target_seconds": row.p95_duration_target_seconds,
            "backup_max_age_hours": row.backup_max_age_hours,
            "enabled": row.enabled, "configured": True,
            "updated_by": row.updated_by, "updated_at": _iso(row.updated_at)}


def _operations_slo_report(db: Session) -> dict[str, Any]:
    policy = _operations_slo_policy_payload(db)
    now = datetime.now(timezone.utc)
    window_start = now - timedelta(hours=int(policy["window_hours"]))
    started_ids = db.scalars(
        select(BiologicalNetworkPromotionExecutionEvent.execution_id)
        .where(BiologicalNetworkPromotionExecutionEvent.event_type == "started",
               BiologicalNetworkPromotionExecutionEvent.created_at >= window_start)
        .distinct().limit(10001)
    ).all()
    truncated = len(started_ids) > 10000
    started_ids = started_ids[:10000]
    completed = 0
    durations: list[float] = []
    statuses: dict[str, int] = {}
    for execution_id in started_ids:
        state = _promotion_execution_state(db, execution_id)
        status = state["status"]
        statuses[status] = statuses.get(status, 0) + 1
        if state.get("event_chain_valid") and state.get("last_event_type") == "completed":
            completed += 1
            events = state.get("events") or []
            if len(events) >= 2:
                try:
                    first = datetime.fromisoformat(events[0]["created_at"])
                    last = datetime.fromisoformat(events[-1]["created_at"])
                    durations.append(max(0.0, (_utc_aware(last) - _utc_aware(first)).total_seconds()))
                except (TypeError, ValueError, KeyError):
                    pass
    promotion_ratio = (completed / len(started_ids)) if started_ids else None
    p95 = None
    if durations:
        ordered = sorted(durations)
        p95 = ordered[max(0, min(len(ordered) - 1, int(0.95 * len(ordered) + 0.999999) - 1))]
    latest_backup = db.scalar(
        select(BiologicalBackupRun).where(BiologicalBackupRun.status == "succeeded")
        .order_by(BiologicalBackupRun.completed_at.desc()).limit(1)
    )
    backup_age_hours = None
    if latest_backup and latest_backup.completed_at:
        backup_age_hours = max(0.0, (now - _utc_aware(latest_backup.completed_at)).total_seconds() / 3600.0)

    def _objective(actual: float | None, target: float, comparison: str) -> str:
        if not policy["enabled"]:
            return "disabled"
        if actual is None:
            return "insufficient_data"
        return "met" if (actual >= target if comparison == "min" else actual <= target) else "breached"

    objectives = {
        "promotion_success_ratio": {"actual": promotion_ratio, "target": policy["promotion_success_target"],
                                     "status": _objective(promotion_ratio, policy["promotion_success_target"], "min"),
                                     "sample_count": len(started_ids), "direction": "minimum"},
        "promotion_duration_p95_seconds": {"actual": p95, "target": policy["p95_duration_target_seconds"],
                                             "status": _objective(p95, policy["p95_duration_target_seconds"], "max"),
                                             "sample_count": len(durations), "direction": "maximum"},
        "backup_freshness_hours": {"actual": backup_age_hours, "target": policy["backup_max_age_hours"],
                                   "status": _objective(backup_age_hours, float(policy["backup_max_age_hours"]), "max"),
                                   "sample_count": 1 if backup_age_hours is not None else 0, "direction": "maximum"},
    }
    return {"policy": policy, "window_start": window_start.isoformat(), "generated_at": now.isoformat(),
            "promotion_executions_started": len(started_ids), "promotion_status_counts": statuses,
            "promotion_scan_truncated": truncated, "objectives": objectives,
            "latest_successful_backup": ({"run_id": latest_backup.run_id, "completed_at": _iso(latest_backup.completed_at),
                                           "sha256": latest_backup.sha256} if latest_backup else None),
            "interpretation": "Operational objectives based on recorded software events only. They do not represent biological evidence or externally measured API availability."}


def _safe_backup_directory(value: str) -> str:
    root = Path(os.getenv("MEDUSA_BACKUP_ROOT", os.getenv("MEDUSA_BACKUP_DIR", "./backups"))).expanduser().resolve()
    target = Path(value).expanduser().resolve()
    if target != root and root not in target.parents:
        raise HTTPException(422, "backup_dir must be inside MEDUSA_BACKUP_ROOT")
    return str(target)


@app.get("/operations/slo/policy", tags=["operations", "slo"])
def get_operations_slo_policy(
    db: Session = Depends(get_session), actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    return _operations_slo_policy_payload(db)


@app.put("/operations/slo/policy", tags=["operations", "slo"])
def put_operations_slo_policy(
    payload: dict[str, Any] = Body(...), db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("admin")),
):
    current = _operations_slo_policy_payload(db)
    merged = {key: payload.get(key, current[key]) for key in (
        "window_hours", "promotion_success_target", "p95_duration_target_seconds", "backup_max_age_hours", "enabled")}
    try:
        window = int(merged["window_hours"])
        success_target = float(merged["promotion_success_target"])
        p95_target = float(merged["p95_duration_target_seconds"])
        backup_age = int(merged["backup_max_age_hours"])
    except (TypeError, ValueError):
        raise HTTPException(422, "SLO targets must be numeric")
    if (not 1 <= window <= 720 or not math.isfinite(success_target) or not 0 <= success_target <= 1
            or not math.isfinite(p95_target) or p95_target <= 0 or not 1 <= backup_age <= 8760):
        raise HTTPException(422, "SLO targets are outside supported bounds")
    if not isinstance(merged["enabled"], bool):
        raise HTTPException(422, "enabled must be boolean")
    row = db.get(BiologicalOperationalSLOPolicy, "default")
    values = dict(window_hours=window, promotion_success_target=success_target,
                  p95_duration_target_seconds=p95_target, backup_max_age_hours=backup_age,
                  enabled=merged["enabled"], updated_by=actor.username,
                  updated_at=datetime.now(timezone.utc))
    if row is None:
        row = BiologicalOperationalSLOPolicy(policy_id="default", **values)
        db.add(row)
    else:
        for key, value in values.items():
            setattr(row, key, value)
    add_audit(db, action="operations.slo_policy_updated", resource_type="slo_policy", resource_id="default",
              reason="Operational SLO targets updated by administrator", actor_id=actor.username, details={k: v for k, v in values.items() if k != "updated_at"})
    db.commit(); db.refresh(row)
    return _operations_slo_policy_payload(db)


@app.get("/operations/slo/report", tags=["operations", "slo"])
def get_operations_slo_report(
    db: Session = Depends(get_session), actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    return _operations_slo_report(db)


@app.get("/operations/metrics/prometheus", tags=["operations", "metrics"])
def operations_prometheus_metrics(
    db: Session = Depends(get_session), actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    counts = {
        "import_batches": db.scalar(select(func.count()).select_from(BiologicalNetworkImportBatch)) or 0,
        "external_snapshots": db.scalar(select(func.count()).select_from(BiologicalExternalReferenceFetch)) or 0,
        "promotion_plans": db.scalar(select(func.count()).select_from(BiologicalNetworkPromotionExecutionPlan)) or 0,
        "promotion_events": db.scalar(select(func.count()).select_from(BiologicalNetworkPromotionExecutionEvent)) or 0,
        "backup_policies": db.scalar(select(func.count()).select_from(BiologicalBackupPolicy)) or 0,
        "operational_checks": db.scalar(select(func.count()).select_from(BiologicalOperationalCheck)) or 0,
    }
    lines = [
        "# HELP medusa_build_info MEDUSA software build information.",
        "# TYPE medusa_build_info gauge", 'medusa_build_info{version="4.63.0"} 1',
        "# HELP medusa_operational_objects_total Number of recorded operational objects.",
        "# TYPE medusa_operational_objects_total gauge",
    ]
    for key, value in counts.items():
        lines.append(f'medusa_operational_objects_total{{object_type="{key}"}} {int(value)}')
    for status in ("started", "succeeded", "failed"):
        value = db.scalar(select(func.count()).select_from(BiologicalBackupRun).where(BiologicalBackupRun.status == status)) or 0
        lines.append(f'medusa_backup_runs_total{{status="{status}"}} {int(value)}')
    for status in ("pending", "sent", "failed", "suppressed"):
        value = db.scalar(select(func.count()).select_from(BiologicalAlertOutbox).where(BiologicalAlertOutbox.status == status)) or 0
        lines.append(f'medusa_alert_outbox_total{{status="{status}"}} {int(value)}')
    slo = _operations_slo_report(db)
    for metric, key in (("medusa_promotion_success_ratio", "promotion_success_ratio"),
                        ("medusa_promotion_duration_p95_seconds", "promotion_duration_p95_seconds"),
                        ("medusa_backup_age_hours", "backup_freshness_hours")):
        actual = slo["objectives"][key]["actual"]
        if actual is not None:
            lines.extend([f"# TYPE {metric} gauge", f"{metric} {float(actual):.8f}"])
    request_snapshot = _request_metric_snapshot()
    lines.extend([
        "# HELP medusa_http_requests_total HTTP requests observed by this process.",
        "# TYPE medusa_http_requests_total counter",
    ])
    for row in request_snapshot["requests_by_method_route_status"]:
        labels = f'method={json.dumps(row["method"])},route={json.dumps(row["route"])},status_code={json.dumps(str(row["status_code"]))}'
        lines.append(f'medusa_http_requests_total{{{labels}}} {int(row["count"])}')
    lines.extend([
        "# HELP medusa_http_request_duration_seconds_recent_p95 Recent rolling-window p95 by route; process local.",
        "# TYPE medusa_http_request_duration_seconds_recent_p95 gauge",
    ])
    for row in request_snapshot["routes"]:
        if row["recent_p95_seconds"] is not None:
            labels = f'method={json.dumps(row["method"])},route={json.dumps(row["route"])}'
            lines.append(f'medusa_http_request_duration_seconds_recent_p95{{{labels}}} {float(row["recent_p95_seconds"]):.8f}')
    return Response(content="\n".join(lines) + "\n", media_type="text/plain; version=0.0.4; charset=utf-8")


@app.post("/operations/backup-policies", status_code=201, tags=["operations", "backup"])
def create_operations_backup_policy(
    payload: dict[str, Any] = Body(...), db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("admin")),
):
    policy_id = str(payload.get("policy_id", "")).strip()
    if not policy_id or len(policy_id) > 120:
        raise HTTPException(422, "policy_id is required and must be at most 120 characters")
    if db.get(BiologicalBackupPolicy, policy_id):
        raise HTTPException(409, "Backup policy already exists")
    try:
        interval = int(payload.get("interval_hours", 24))
        retention = int(payload.get("retention_count", 14))
    except (TypeError, ValueError):
        raise HTTPException(422, "interval_hours and retention_count must be integers")
    if not 1 <= interval <= 8760 or not 1 <= retention <= 1000:
        raise HTTPException(422, "Backup interval or retention is outside supported bounds")
    backup_dir = _safe_backup_directory(str(payload.get("backup_dir", "")))
    enabled = payload.get("enabled", True)
    run_immediately = payload.get("run_immediately", True)
    if not isinstance(enabled, bool) or not isinstance(run_immediately, bool):
        raise HTTPException(422, "enabled and run_immediately must be boolean")
    now = datetime.now(timezone.utc)
    row = BiologicalBackupPolicy(policy_id=policy_id, enabled=enabled, interval_hours=interval,
        retention_count=retention, backup_dir=backup_dir,
        next_run_at=now if run_immediately else now + timedelta(hours=interval),
        created_by=actor.username, updated_by=actor.username)
    db.add(row)
    add_audit(db, action="operations.backup_policy_created", resource_type="backup_policy", resource_id=policy_id,
              reason="Backup schedule configured", actor_id=actor.username,
              details={"interval_hours": interval, "retention_count": retention, "enabled": enabled})
    db.commit(); db.refresh(row)
    return _backup_policy_payload(row)


def _backup_policy_payload(row: BiologicalBackupPolicy) -> dict[str, Any]:
    return {"policy_id": row.policy_id, "enabled": row.enabled, "interval_hours": row.interval_hours,
            "retention_count": row.retention_count, "backup_dir": row.backup_dir,
            "next_run_at": _iso(row.next_run_at), "last_run_at": _iso(row.last_run_at),
            "created_by": row.created_by, "updated_by": row.updated_by,
            "created_at": _iso(row.created_at), "updated_at": _iso(row.updated_at)}


@app.get("/operations/backup-policies", tags=["operations", "backup"])
def list_operations_backup_policies(
    db: Session = Depends(get_session), actor: Actor = Depends(require_roles("curator", "admin")),
):
    rows = db.scalars(select(BiologicalBackupPolicy).order_by(BiologicalBackupPolicy.policy_id)).all()
    return [_backup_policy_payload(row) for row in rows]


@app.put("/operations/backup-policies/{policy_id}", tags=["operations", "backup"])
def update_operations_backup_policy(
    policy_id: str, payload: dict[str, Any] = Body(...), db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("admin")),
):
    row = db.get(BiologicalBackupPolicy, policy_id)
    if row is None:
        raise HTTPException(404, "Backup policy not found")
    if "interval_hours" in payload:
        try: interval = int(payload["interval_hours"])
        except (TypeError, ValueError): raise HTTPException(422, "interval_hours must be an integer")
        if not 1 <= interval <= 8760: raise HTTPException(422, "interval_hours outside supported bounds")
        row.interval_hours = interval
    if "retention_count" in payload:
        try: retention = int(payload["retention_count"])
        except (TypeError, ValueError): raise HTTPException(422, "retention_count must be an integer")
        if not 1 <= retention <= 1000: raise HTTPException(422, "retention_count outside supported bounds")
        row.retention_count = retention
    if "backup_dir" in payload:
        row.backup_dir = _safe_backup_directory(str(payload["backup_dir"]))
    if "enabled" in payload:
        if not isinstance(payload["enabled"], bool): raise HTTPException(422, "enabled must be boolean")
        row.enabled = payload["enabled"]
    if payload.get("run_immediately") is True:
        row.next_run_at = datetime.now(timezone.utc)
    elif payload.get("run_immediately") is False:
        row.next_run_at = datetime.now(timezone.utc) + timedelta(hours=row.interval_hours)
    row.updated_by = actor.username; row.updated_at = datetime.now(timezone.utc)
    add_audit(db, action="operations.backup_policy_updated", resource_type="backup_policy", resource_id=policy_id,
              reason="Backup schedule updated", actor_id=actor.username, details={k: v for k, v in payload.items() if k != "backup_dir"})
    db.commit(); db.refresh(row)
    return _backup_policy_payload(row)


@app.get("/operations/backup-runs", tags=["operations", "backup"])
def list_operations_backup_runs(
    policy_id: str | None = None, limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_session), actor: Actor = Depends(require_roles("curator", "admin")),
):
    stmt = select(BiologicalBackupRun).order_by(BiologicalBackupRun.started_at.desc()).limit(limit)
    if policy_id:
        stmt = stmt.where(BiologicalBackupRun.policy_id == policy_id)
    return [{"run_id": r.run_id, "policy_id": r.policy_id, "status": r.status,
             "scheduled_for": _iso(r.scheduled_for), "started_at": _iso(r.started_at),
             "completed_at": _iso(r.completed_at), "backup_file": r.backup_file,
             "manifest_file": r.manifest_file, "sha256": r.sha256,
             "size_bytes": r.size_bytes, "report": r.report_json, "error_message": r.error_message}
            for r in db.scalars(stmt).all()]


@app.post("/operations/alerts/enqueue", status_code=201, tags=["operations", "alerts"])
def enqueue_operations_alerts(
    db: Session = Depends(get_session), actor: Actor = Depends(require_roles("curator", "admin")),
):
    snapshot = operations_alerts(db=db, actor=actor)
    now = datetime.now(timezone.utc)
    bucket = int(now.timestamp() // (4 * 3600))
    created = 0; duplicates = 0
    for alert in snapshot["alerts"]:
        dedupe = sha256_hex(canonical_json({"code": alert["code"], "resource_id": alert["resource_id"], "bucket": bucket}))
        if db.scalar(select(BiologicalAlertOutbox.alert_id).where(BiologicalAlertOutbox.dedupe_key == dedupe)):
            duplicates += 1; continue
        item = BiologicalAlertOutbox(alert_id=new_id("ALERT"), alert_code=alert["code"],
            severity=alert["severity"], resource_id=str(alert["resource_id"]), dedupe_key=dedupe,
            status="pending", payload_json={"alert": alert, "generated_at": now.isoformat()},
            attempt_count=0, next_attempt_at=now)
        db.add(item)
        try:
            db.commit(); created += 1
        except IntegrityError:
            db.rollback(); duplicates += 1
    add_audit(db, action="operations.alerts_enqueued", resource_type="alert_outbox", resource_id="batch",
              reason="Operational alerts copied to the notification outbox", actor_id=actor.username,
              details={"created": created, "duplicates": duplicates})
    db.commit()
    return {"created": created, "duplicates_suppressed": duplicates,
            "outbox_pending": db.scalar(select(func.count()).select_from(BiologicalAlertOutbox).where(BiologicalAlertOutbox.status == "pending")) or 0,
            "note": "Enqueueing does not send notifications. Delivery requires the external dispatch script and an explicitly configured HTTPS webhook."}


@app.get("/operations/alerts/outbox", tags=["operations", "alerts"])
def list_operations_alert_outbox(
    status: str | None = None, limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_session), actor: Actor = Depends(require_roles("curator", "admin")),
):
    stmt = select(BiologicalAlertOutbox).order_by(BiologicalAlertOutbox.created_at.desc()).limit(limit)
    if status:
        if status not in {"pending", "sent", "failed", "suppressed"}: raise HTTPException(422, "Unsupported outbox status")
        stmt = stmt.where(BiologicalAlertOutbox.status == status)
    return [{"alert_id": x.alert_id, "alert_code": x.alert_code, "severity": x.severity,
             "resource_id": x.resource_id, "status": x.status, "attempt_count": x.attempt_count,
             "next_attempt_at": _iso(x.next_attempt_at), "delivered_at": _iso(x.delivered_at),
             "last_error": x.last_error, "payload": x.payload_json} for x in db.scalars(stmt).all()]


@app.post("/operations/alerts/outbox/{alert_id}/retry", tags=["operations", "alerts"])
def retry_operations_alert(
    alert_id: str, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("admin")),
):
    row = db.get(BiologicalAlertOutbox, alert_id)
    if row is None: raise HTTPException(404, "Alert outbox item not found")
    if row.status == "sent": raise HTTPException(409, "A delivered alert cannot be retried")
    if row.attempt_count >= 8: raise HTTPException(409, "Alert reached the maximum delivery attempts")
    row.status = "pending"; row.next_attempt_at = datetime.now(timezone.utc); row.last_error = None
    db.commit()
    return {"alert_id": row.alert_id, "status": row.status, "next_attempt_at": _iso(row.next_attempt_at)}


# ---------------------------------------------------------------------------
# V4.8.0 — operational capacity, API performance and non-destructive retention
# ---------------------------------------------------------------------------

_CAPACITY_TABLE_MODELS = {
    "biological_network_nodes": BiologicalNetworkNode,
    "biological_network_edges": BiologicalNetworkEdge,
    "biological_network_evidence": BiologicalNetworkEvidence,
    "biological_network_import_batches": BiologicalNetworkImportBatch,
    "biological_network_import_mappings": BiologicalNetworkImportMapping,
    "biological_external_reference_fetches": BiologicalExternalReferenceFetch,
    "biological_external_staging_bridges": BiologicalExternalStagingBridge,
    "biological_external_staging_workflows": BiologicalExternalStagingWorkflow,
    "biological_network_promotion_execution_plans": BiologicalNetworkPromotionExecutionPlan,
    "biological_network_promotion_execution_events": BiologicalNetworkPromotionExecutionEvent,
    "biological_backup_runs": BiologicalBackupRun,
    "biological_alert_outbox": BiologicalAlertOutbox,
    "biological_operational_checks": BiologicalOperationalCheck,
}


def _capacity_database_storage(db: Session) -> dict[str, Any]:
    bind = db.get_bind()
    dialect = bind.dialect.name
    if dialect == "sqlite":
        try:
            page_count = int(db.execute(text("PRAGMA page_count")).scalar_one())
            page_size = int(db.execute(text("PRAGMA page_size")).scalar_one())
            database_bytes = page_count * page_size
        except Exception:
            page_count = page_size = database_bytes = None
        database_path = bind.url.database
        file_bytes = None
        free_bytes = None
        if database_path and database_path not in {":memory:", ""} and not database_path.startswith("file:"):
            path = Path(database_path).expanduser()
            if not path.is_absolute():
                path = (Path.cwd() / path).resolve()
            try:
                file_bytes = path.stat().st_size if path.exists() else 0
                free_bytes = shutil.disk_usage(path.parent if path.parent.exists() else Path.cwd()).free
            except OSError:
                pass
        return {"database_bytes": database_bytes, "database_file_bytes": file_bytes,
                "free_bytes_on_database_filesystem": free_bytes, "page_count": page_count,
                "page_size_bytes": page_size, "accuracy": "sqlite_page_count_exact_for_open_database"}
    if dialect == "postgresql":
        try:
            database_bytes = int(db.execute(text("SELECT pg_database_size(current_database())")).scalar_one())
        except Exception:
            database_bytes = None
        return {"database_bytes": database_bytes, "database_file_bytes": None,
                "free_bytes_on_database_filesystem": None, "page_count": None, "page_size_bytes": None,
                "accuracy": "postgresql_database_size_server_reported"}
    return {"database_bytes": None, "database_file_bytes": None,
            "free_bytes_on_database_filesystem": None, "page_count": None, "page_size_bytes": None,
            "accuracy": "unsupported_dialect"}


def _capacity_table_profile(db: Session) -> dict[str, Any]:
    dialect = db.get_bind().dialect.name
    items: list[dict[str, Any]] = []
    for table_name, model in _CAPACITY_TABLE_MODELS.items():
        started = time.perf_counter()
        try:
            if dialect == "postgresql":
                estimate = db.execute(text(
                    "SELECT GREATEST(c.reltuples, 0)::bigint FROM pg_class c WHERE c.oid = to_regclass(:table_name)"
                ), {"table_name": table_name}).scalar_one_or_none()
                count = int(estimate or 0)
                accuracy = "planner_estimate"
            else:
                count = int(db.scalar(select(func.count()).select_from(model)) or 0)
                accuracy = "exact_count"
            status = "ok"
        except Exception as exc:
            db.rollback()
            count = None
            accuracy = "unavailable"
            status = "error"
            error = str(exc)[:240]
        elapsed_ms = max(0.0, (time.perf_counter() - started) * 1000.0)
        row = {"table": table_name, "row_count": count, "count_accuracy": accuracy,
               "query_elapsed_ms": round(elapsed_ms, 3), "status": status}
        if status == "error":
            row["error"] = error
        items.append(row)
    return {"database_dialect": dialect, "tables": items,
            "note": "SQLite counts are exact. PostgreSQL counts use pg_class.reltuples estimates and require ANALYZE for freshness; timings are observations from this request, not benchmarks."}


def _capacity_report(db: Session) -> dict[str, Any]:
    profile = _capacity_table_profile(db)
    storage = _capacity_database_storage(db)
    summary = {
        "application_version": "4.63.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "database_dialect": db.get_bind().dialect.name,
        "database_storage": storage,
        "table_profile": profile,
        "api_performance": _request_metric_snapshot(),
        "interpretation": "Operational capacity observations only. They do not predict production capacity or biological validity. PostgreSQL row counts are estimates; HTTP telemetry is process-local.",
    }
    return summary


def _capacity_report_digest(report: dict[str, Any]) -> str:
    return sha256_hex(canonical_json(report))


@app.get("/operations/capacity/summary", tags=["operations", "capacity"])
def operations_capacity_summary(
    db: Session = Depends(get_session), actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    return _capacity_report(db)


@app.get("/operations/capacity/profile", tags=["operations", "capacity"])
def operations_capacity_profile(
    db: Session = Depends(get_session), actor: Actor = Depends(require_roles("curator", "admin")),
):
    return _capacity_table_profile(db)


@app.get("/operations/capacity/api-performance", tags=["operations", "capacity"])
def operations_api_performance(
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    return _request_metric_snapshot()


@app.post("/operations/capacity/assessments", status_code=201, tags=["operations", "capacity"])
def create_capacity_assessment(
    db: Session = Depends(get_session), actor: Actor = Depends(require_roles("curator", "admin")),
):
    report = _capacity_report(db)
    has_errors = any(x["status"] == "error" for x in report["table_profile"]["tables"])
    status = "warning" if has_errors else ("pass" if report["database_storage"]["database_bytes"] is not None else "insufficient_data")
    assessment_id = new_id("CAPACITY")
    digest = _capacity_report_digest(report)
    row = BiologicalCapacityAssessment(assessment_id=assessment_id, status=status,
        report_digest=digest, report_json=report, created_by=actor.username)
    db.add(row)
    add_audit(db, action="operations.capacity_assessment_created", resource_type="capacity_assessment",
              resource_id=assessment_id, reason="Operational capacity assessment recorded",
              actor_id=actor.username, details={"status": status, "report_digest": digest})
    db.commit()
    return {"assessment_id": assessment_id, "status": status, "report_digest": digest,
            "report_digest_valid": True, "report": report, "immutable": True}


@app.get("/operations/capacity/assessments/{assessment_id}", tags=["operations", "capacity"])
def get_capacity_assessment(
    assessment_id: str, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    row = db.get(BiologicalCapacityAssessment, assessment_id)
    if row is None:
        raise HTTPException(404, "Capacity assessment not found")
    valid = _capacity_report_digest(row.report_json) == row.report_digest
    return {"assessment_id": row.assessment_id, "status": row.status,
            "report_digest": row.report_digest, "report_digest_valid": valid,
            "report": row.report_json, "created_by": row.created_by,
            "created_at": _iso(row.created_at), "immutable": True}


@app.post("/operations/retention/simulations", status_code=201, tags=["operations", "retention"])
def simulate_operational_retention(
    payload: dict[str, Any] = Body(...), db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("admin")),
):
    # Deliberately narrow allowlist: only terminal notification outbox rows may be previewed.
    # No delete endpoint exists in this release; scientific, provenance and backup records are excluded.
    table_name = payload.get("table_name", "biological_alert_outbox")
    if table_name != "biological_alert_outbox":
        raise HTTPException(422, "Retention simulation is limited to biological_alert_outbox; scientific and backup records are not eligible")
    days = payload.get("older_than_days", 90)
    sample_limit = payload.get("sample_limit", 100)
    if not isinstance(days, int) or isinstance(days, bool) or not 1 <= days <= 3650:
        raise HTTPException(422, "older_than_days must be an integer between 1 and 3650")
    if not isinstance(sample_limit, int) or isinstance(sample_limit, bool) or not 1 <= sample_limit <= 500:
        raise HTTPException(422, "sample_limit must be an integer between 1 and 500")
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    criteria = (BiologicalAlertOutbox.status.in_(["sent", "suppressed", "failed"]),
                BiologicalAlertOutbox.created_at <= cutoff)
    candidate_count = int(db.scalar(select(func.count()).select_from(BiologicalAlertOutbox).where(*criteria)) or 0)
    candidates = db.scalars(select(BiologicalAlertOutbox).where(*criteria)
        .order_by(BiologicalAlertOutbox.created_at.asc()).limit(sample_limit)).all()
    report = {
        "table_name": table_name, "older_than_days": days, "cutoff_at": cutoff.isoformat(),
        "eligible_statuses": ["sent", "suppressed", "failed"],
        "candidate_count": candidate_count,
        "sample_limit": sample_limit,
        "candidate_sample": [{"alert_id": x.alert_id, "status": x.status,
                              "created_at": _iso(x.created_at), "alert_code": x.alert_code}
                             for x in candidates],
        "sample_truncated": candidate_count > len(candidates),
        "deletion_performed": False,
        "excluded": ["biological_network_nodes", "biological_network_edges", "biological_network_evidence",
                     "biological_network_provenance_lineage", "biological_external_reference_fetches",
                     "biological_backup_runs", "biological_operational_checks",
                     "biological_capacity_assessments", "biological_retention_simulations"],
        "interpretation": "Preview only. No rows, files, backups, evidence, provenance or scientific records were deleted or modified.",
    }
    simulation_id = new_id("RETENTION")
    digest = sha256_hex(canonical_json(report))
    row = BiologicalRetentionSimulation(simulation_id=simulation_id, table_name=table_name,
        cutoff_at=cutoff, candidate_count=candidate_count, report_digest=digest,
        report_json=report, created_by=actor.username)
    db.add(row)
    add_audit(db, action="operations.retention_simulation_created", resource_type="retention_simulation",
              resource_id=simulation_id, reason="Non-destructive retention preview created",
              actor_id=actor.username, details={"candidate_count": candidate_count, "report_digest": digest})
    db.commit()
    return {"simulation_id": simulation_id, "candidate_count": candidate_count,
            "report_digest": digest, "report_digest_valid": True, "report": report,
            "deletion_performed": False, "immutable": True}


@app.get("/operations/retention/simulations/{simulation_id}", tags=["operations", "retention"])
def get_retention_simulation(
    simulation_id: str, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    row = db.get(BiologicalRetentionSimulation, simulation_id)
    if row is None:
        raise HTTPException(404, "Retention simulation not found")
    valid = sha256_hex(canonical_json(row.report_json)) == row.report_digest
    return {"simulation_id": row.simulation_id, "table_name": row.table_name,
            "candidate_count": row.candidate_count, "report_digest": row.report_digest,
            "report_digest_valid": valid, "report": row.report_json,
            "created_by": row.created_by, "created_at": _iso(row.created_at),
            "deletion_performed": False, "immutable": True}


# ---------------------------------------------------------------------------
# V4.9.0 — versioned data contracts, classification attestations and governance
# ---------------------------------------------------------------------------

_GOVERNED_RESOURCE_MODELS = {
    "dataset": Dataset,
    "measurement": Measurement,
    "network_node": BiologicalNetworkNode,
    "network_edge": BiologicalNetworkEdge,
    "evidence": BiologicalNetworkEvidence,
    "external_snapshot": BiologicalExternalReferenceFetch,
    "import_batch": BiologicalNetworkImportBatch,
    "import_mapping": BiologicalNetworkImportMapping,
    "promotion_plan": BiologicalNetworkPromotionExecutionPlan,
}

_GOVERNANCE_RESOURCE_TABLES = {
    "dataset": Dataset,
    "measurement": Measurement,
    "network_node": BiologicalNetworkNode,
    "network_edge": BiologicalNetworkEdge,
    "evidence": BiologicalNetworkEvidence,
    "external_snapshot": BiologicalExternalReferenceFetch,
    "import_batch": BiologicalNetworkImportBatch,
    "import_mapping": BiologicalNetworkImportMapping,
    "promotion_plan": BiologicalNetworkPromotionExecutionPlan,
}

_GOVERNANCE_RESOURCE_ID_FIELDS = {
    "dataset": "dataset_id", "measurement": "measurement_id",
    "network_node": "node_id", "network_edge": "edge_id", "evidence": "evidence_id",
    "external_snapshot": "fetch_id", "import_batch": "import_id",
    "import_mapping": "mapping_id", "promotion_plan": "plan_id",
}

_GOVERNANCE_DATASET_CLASSIFICATION = {
    "synthetic": "synthetic",
    "public_authorized": "public_authorized",
    "restricted_pseudonymized": "restricted_pseudonymized",
}


def _governance_contract_payload(row: BiologicalDataContract) -> dict[str, Any]:
    valid = sha256_hex(canonical_json(row.contract_json)) == row.contract_digest
    return {
        "contract_id": row.contract_id, "resource_type": row.resource_type,
        "contract_version": row.contract_version, "status": row.status,
        "contract_digest": row.contract_digest, "contract_digest_valid": valid,
        "contract": row.contract_json, "supersedes_contract_id": row.supersedes_contract_id,
        "created_by": row.created_by, "created_at": _iso(row.created_at), "immutable": True,
    }


def _governance_classification_payload(row: BiologicalDataClassification) -> dict[str, Any]:
    return {
        "classification_id": row.classification_id, "resource_type": row.resource_type,
        "resource_id": row.resource_id, "classification": row.classification,
        "access_status": row.access_status, "basis": row.basis, "rationale": row.rationale,
        "license_reference": row.license_reference,
        "authorization_reference": row.authorization_reference,
        "governance_reference": row.governance_reference, "terms_reviewed": row.terms_reviewed,
        "supersedes_classification_id": row.supersedes_classification_id,
        "declared_by": row.declared_by, "created_at": _iso(row.created_at), "immutable": True,
    }


@app.post("/governance/data-contracts", status_code=201, tags=["governance", "data-contracts"])
def create_governance_data_contract(
    payload: BiologicalDataContractCreate,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("curator", "admin")),
):
    if payload.status == "active" and actor.role != "admin":
        raise HTTPException(403, "Only an administrator may publish an active data contract")
    if payload.supersedes_contract_id:
        previous = db.get(BiologicalDataContract, payload.supersedes_contract_id)
        if previous is None or previous.resource_type != payload.resource_type:
            raise HTTPException(422, "supersedes_contract_id must reference an existing contract for the same resource_type")
    contract_json = {
        "contract_format": "medusa-data-contract/1",
        "resource_type": payload.resource_type,
        "contract_version": payload.contract_version,
        "required_fields": payload.required_fields,
        "field_types": payload.field_types,
        "classification_allowlist": payload.classification_allowlist,
        "provenance_required": payload.provenance_required,
        "description": payload.description,
    }
    digest = sha256_hex(canonical_json(contract_json))
    row = BiologicalDataContract(
        contract_id=payload.contract_id, resource_type=payload.resource_type,
        contract_version=payload.contract_version, status=payload.status,
        contract_digest=digest, contract_json=contract_json,
        supersedes_contract_id=payload.supersedes_contract_id, created_by=actor.username,
    )
    db.add(row)
    try:
        add_audit(db, action="governance.data_contract_created", resource_type="data_contract",
                  resource_id=row.contract_id, reason="Versioned data contract registered",
                  actor_id=actor.username, details={"resource_type": row.resource_type,
                  "contract_version": row.contract_version, "status": row.status, "digest": digest})
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "A contract with this ID or resource_type/version already exists")
    db.refresh(row)
    return _governance_contract_payload(row)


@app.get("/governance/data-contracts", tags=["governance", "data-contracts"])
def list_governance_data_contracts(
    resource_type: str | None = Query(default=None),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    query = select(BiologicalDataContract)
    if resource_type:
        if resource_type not in _GOVERNED_RESOURCE_MODELS:
            raise HTTPException(422, "Unsupported resource_type")
        query = query.where(BiologicalDataContract.resource_type == resource_type)
    rows = db.scalars(query.order_by(BiologicalDataContract.created_at.desc())).all()
    return {"items": [_governance_contract_payload(row) for row in rows], "count": len(rows)}


@app.get("/governance/data-contracts/{contract_id}", tags=["governance", "data-contracts"])
def get_governance_data_contract(
    contract_id: str, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    row = db.get(BiologicalDataContract, contract_id)
    if row is None:
        raise HTTPException(404, "Data contract not found")
    return _governance_contract_payload(row)


def _governance_resource_exists(db: Session, resource_type: str, resource_id: str) -> bool:
    model = _GOVERNED_RESOURCE_MODELS.get(resource_type)
    field = _GOVERNANCE_RESOURCE_ID_FIELDS.get(resource_type)
    if model is None or field is None:
        return False
    return db.scalar(select(model).where(getattr(model, field) == resource_id).limit(1)) is not None


@app.post("/governance/classifications", status_code=201, tags=["governance", "classification"])
def create_governance_classification(
    payload: BiologicalDataClassificationCreate,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("curator", "admin")),
):
    if not _governance_resource_exists(db, payload.resource_type, payload.resource_id):
        raise HTTPException(404, "The governed resource does not exist")
    previous = None
    if payload.supersedes_classification_id:
        previous = db.get(BiologicalDataClassification, payload.supersedes_classification_id)
        if previous is None or (previous.resource_type, previous.resource_id) != (payload.resource_type, payload.resource_id):
            raise HTTPException(422, "supersedes_classification_id must reference an attestation for the same resource")
    row = BiologicalDataClassification(
        classification_id=payload.classification_id, resource_type=payload.resource_type,
        resource_id=payload.resource_id, classification=payload.classification,
        access_status=payload.access_status, basis=payload.basis, rationale=payload.rationale,
        license_reference=payload.license_reference, authorization_reference=payload.authorization_reference,
        governance_reference=payload.governance_reference, terms_reviewed=payload.terms_reviewed,
        supersedes_classification_id=payload.supersedes_classification_id, declared_by=actor.username,
    )
    db.add(row)
    add_audit(db, action="governance.classification_attested", resource_type=payload.resource_type,
              resource_id=payload.resource_id, reason="Data classification attestation recorded",
              actor_id=actor.username, details={"classification_id": payload.classification_id,
              "classification": payload.classification, "access_status": payload.access_status,
              "supersedes_classification_id": payload.supersedes_classification_id})
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Classification ID already exists or supersedes reference is invalid")
    db.refresh(row)
    return _governance_classification_payload(row)


@app.get("/governance/classifications", tags=["governance", "classification"])
def list_governance_classifications(
    resource_type: str | None = Query(default=None), resource_id: str | None = Query(default=None),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    query = select(BiologicalDataClassification)
    if resource_type:
        query = query.where(BiologicalDataClassification.resource_type == resource_type)
    if resource_id:
        query = query.where(BiologicalDataClassification.resource_id == resource_id)
    rows = db.scalars(query.order_by(BiologicalDataClassification.created_at.desc())).all()
    return {"items": [_governance_classification_payload(row) for row in rows], "count": len(rows)}


def _latest_classification_rows(db: Session) -> dict[tuple[str, str], BiologicalDataClassification]:
    rows = db.scalars(select(BiologicalDataClassification).order_by(BiologicalDataClassification.created_at.desc())).all()
    latest: dict[tuple[str, str], BiologicalDataClassification] = {}
    for row in rows:
        latest.setdefault((row.resource_type, row.resource_id), row)
    return latest


def _governance_readiness_report(db: Session) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    latest_contracts: dict[str, BiologicalDataContract] = {}
    contract_rows = db.scalars(select(BiologicalDataContract).order_by(BiologicalDataContract.created_at.desc())).all()
    for row in contract_rows:
        latest_contracts.setdefault(row.resource_type, row)
    latest_classifications = _latest_classification_rows(db)

    resource_counts: dict[str, int] = {}
    for resource_type, model in _GOVERNED_RESOURCE_MODELS.items():
        try:
            resource_counts[resource_type] = int(db.scalar(select(func.count()).select_from(model)) or 0)
        except Exception:
            db.rollback()
            resource_counts[resource_type] = -1

    contract_checks = []
    for resource_type, count in resource_counts.items():
        contract = latest_contracts.get(resource_type)
        if count == 0:
            state = "not_applicable"
        elif count < 0:
            state = "fail"
        elif contract is None or contract.status != "active":
            state = "warning"
        elif sha256_hex(canonical_json(contract.contract_json)) != contract.contract_digest:
            state = "fail"
        else:
            state = "pass"
        contract_checks.append({"resource_type": resource_type, "resource_count": count,
            "latest_contract_id": contract.contract_id if contract else None,
            "latest_contract_status": contract.status if contract else None, "status": state})

    conformance_items = []
    python_types = {
        "string": lambda value: isinstance(value, str),
        "integer": lambda value: isinstance(value, int) and not isinstance(value, bool),
        "number": lambda value: isinstance(value, (int, float)) and not isinstance(value, bool),
        "boolean": lambda value: isinstance(value, bool),
        "object": lambda value: isinstance(value, dict),
        "array": lambda value: isinstance(value, list),
    }
    for resource_type, count in resource_counts.items():
        contract = latest_contracts.get(resource_type)
        if count == 0:
            conformance_items.append({"resource_type": resource_type, "status": "not_applicable", "record_count": 0})
            continue
        if count < 0 or contract is None or contract.status != "active":
            conformance_items.append({"resource_type": resource_type, "status": "insufficient_data",
                "record_count": max(0, count), "reason": "active_contract_unavailable"})
            continue
        actual_model = _GOVERNED_RESOURCE_MODELS[resource_type]
        rows = db.scalars(select(actual_model).limit(1001)).all()
        sampled = len(rows) > 1000
        rows = rows[:1000]
        required_fields = contract.contract_json.get("required_fields", [])
        field_types = contract.contract_json.get("field_types", {})
        violations = []
        for record in rows:
            for field_name in required_fields:
                if not hasattr(record, field_name) or getattr(record, field_name) is None:
                    violations.append({"record_id": str(getattr(record, _GOVERNANCE_RESOURCE_ID_FIELDS[resource_type])),
                        "field": field_name, "issue": "required_field_missing"})
                    continue
                value = getattr(record, field_name)
                validator = python_types.get(field_types.get(field_name, "string"))
                if validator is not None and not validator(value):
                    violations.append({"record_id": str(getattr(record, _GOVERNANCE_RESOURCE_ID_FIELDS[resource_type])),
                        "field": field_name, "issue": "field_type_mismatch"})
        classification_violations = []
        classification_missing = []
        allowed_classifications = contract.contract_json.get("classification_allowlist", [])
        for record in rows:
            record_id = str(getattr(record, _GOVERNANCE_RESOURCE_ID_FIELDS[resource_type]))
            attestation = latest_classifications.get((resource_type, record_id))
            if attestation is None and allowed_classifications:
                classification_missing.append(record_id)
            elif attestation is not None and attestation.classification not in allowed_classifications:
                classification_violations.append(record_id)
        lineage_violations = []
        if contract.contract_json.get("provenance_required") and resource_type in {"network_node", "network_edge", "evidence"}:
            lineage_entity_type = {"network_node": "node", "network_edge": "edge", "evidence": "evidence"}[resource_type]
            lineage_ids = set(db.scalars(select(BiologicalNetworkProvenanceLineage.canonical_entity_id).where(
                BiologicalNetworkProvenanceLineage.canonical_entity_type == lineage_entity_type)).all())
            lineage_violations = [str(getattr(record, _GOVERNANCE_RESOURCE_ID_FIELDS[resource_type]))
                                  for record in rows
                                  if str(getattr(record, _GOVERNANCE_RESOURCE_ID_FIELDS[resource_type])) not in lineage_ids]
        if violations or classification_violations or classification_missing or lineage_violations:
            state = "fail"
        elif sampled:
            state = "warning"
        else:
            state = "pass"
        conformance_items.append({"resource_type": resource_type, "status": state,
            "record_count": count, "sampled_record_count": len(rows),
            "coverage": "sampled_first_1000" if sampled else "all_records",
            "field_violations": violations[:100],
            "classification_allowlist_violations": classification_violations[:100],
            "classification_attestations_missing": classification_missing[:100],
            "missing_provenance_lineage_ids": lineage_violations[:100]})

    datasets = db.scalars(select(Dataset)).all()
    classification_items = []
    for dataset in datasets:
        attestation = latest_classifications.get(("dataset", dataset.dataset_id))
        expected = _GOVERNANCE_DATASET_CLASSIFICATION.get(dataset.source_type)
        if attestation is None:
            status = "warning"
            reason = "missing_classification_attestation"
        elif attestation.classification != expected:
            status = "fail"
            reason = "classification_mismatch_with_dataset_source_type"
        elif attestation.access_status == "denied":
            status = "fail"
            reason = "access_denied"
        elif attestation.access_status != "approved":
            status = "warning"
            reason = "classification_not_approved"
        elif expected == "public_authorized" and (not attestation.license_reference or not attestation.terms_reviewed):
            status = "fail"
            reason = "public_terms_not_documented"
        elif expected == "restricted_pseudonymized" and (not attestation.authorization_reference or not attestation.governance_reference):
            status = "fail"
            reason = "restricted_authorization_or_governance_reference_missing"
        else:
            status = "pass"
            reason = "classification_matches_dataset"
        classification_items.append({"dataset_id": dataset.dataset_id, "dataset_source_type": dataset.source_type,
            "classification_id": attestation.classification_id if attestation else None,
            "classification": attestation.classification if attestation else None,
            "access_status": attestation.access_status if attestation else None,
            "status": status, "reason": reason})

    fetch_rows = db.scalars(select(BiologicalExternalReferenceFetch).where(
        BiologicalExternalReferenceFetch.fetch_status == "success")).all()
    snapshot_mismatches = []
    for fetch in fetch_rows:
        actual = sha256_hex(canonical_json(fetch.response_json)) if fetch.response_json is not None else None
        if not actual or actual != fetch.response_digest:
            snapshot_mismatches.append(fetch.fetch_id)

    bridges = db.scalars(select(BiologicalExternalStagingBridge)).all()
    bridge_mismatches = []
    for bridge in bridges:
        fetch = db.get(BiologicalExternalReferenceFetch, bridge.fetch_id)
        if fetch is None or fetch.fetch_status != "success" or fetch.response_digest != bridge.source_response_digest:
            bridge_mismatches.append(bridge.bridge_id)

    lineage_rows = db.scalars(select(BiologicalNetworkProvenanceLineage)).all()
    canonical_missing = []
    canonical_models = {"node": BiologicalNetworkNode, "edge": BiologicalNetworkEdge, "evidence": BiologicalNetworkEvidence}
    canonical_fields = {"node": "node_id", "edge": "edge_id", "evidence": "evidence_id"}
    for lineage in lineage_rows:
        model = canonical_models[lineage.canonical_entity_type]
        field = getattr(model, canonical_fields[lineage.canonical_entity_type])
        if db.scalar(select(model).where(field == lineage.canonical_entity_id).limit(1)) is None:
            canonical_missing.append(lineage.lineage_id)

    database_integrity: dict[str, Any]
    dialect = db.get_bind().dialect.name
    try:
        if dialect == "sqlite":
            integrity = db.execute(text("PRAGMA integrity_check")).scalars().all()
            foreign_key_violations = db.execute(text("PRAGMA foreign_key_check")).mappings().all()
            database_integrity = {"dialect": dialect, "integrity_check": integrity,
                "foreign_key_violation_count": len(foreign_key_violations),
                "status": "pass" if integrity == ["ok"] and not foreign_key_violations else "fail"}
        elif dialect == "postgresql":
            invalid_constraints = int(db.execute(text(
                "SELECT count(*) FROM pg_constraint WHERE contype='f' AND NOT convalidated"
            )).scalar_one())
            db.execute(text("SELECT 1")).scalar_one()
            database_integrity = {"dialect": dialect, "unvalidated_foreign_key_constraints": invalid_constraints,
                "status": "pass" if invalid_constraints == 0 else "warning",
                "note": "PostgreSQL catalog connectivity and FK validation-state check; not a physical storage check."}
        else:
            database_integrity = {"dialect": dialect, "status": "insufficient_data"}
    except Exception as exc:
        db.rollback()
        database_integrity = {"dialect": dialect, "status": "fail", "error": str(exc)[:240]}

    checks = [
        {"check": "database_integrity", "status": database_integrity["status"], "details": database_integrity},
        {"check": "active_data_contract_coverage", "status": ("fail" if any(x["status"] == "fail" for x in contract_checks) else "warning" if any(x["status"] == "warning" for x in contract_checks) else "pass"), "details": contract_checks},
        {"check": "data_contract_conformance", "status": ("fail" if any(x["status"] == "fail" for x in conformance_items) else "warning" if any(x["status"] == "warning" for x in conformance_items) else "pass" if any(x["status"] == "pass" for x in conformance_items) else "insufficient_data"), "details": conformance_items},
        {"check": "dataset_classification_coverage", "status": ("fail" if any(x["status"] == "fail" for x in classification_items) else "warning" if any(x["status"] == "warning" for x in classification_items) else "pass" if classification_items else "insufficient_data"), "details": classification_items},
        {"check": "external_snapshot_digest_consistency", "status": "fail" if snapshot_mismatches else "pass" if fetch_rows else "insufficient_data", "details": {"successful_snapshots": len(fetch_rows), "mismatch_fetch_ids": snapshot_mismatches}},
        {"check": "staging_snapshot_linkage", "status": "fail" if bridge_mismatches else "pass" if bridges else "insufficient_data", "details": {"bridge_count": len(bridges), "mismatch_bridge_ids": bridge_mismatches}},
        {"check": "canonical_provenance_targets", "status": "fail" if canonical_missing else "pass" if lineage_rows else "insufficient_data", "details": {"lineage_count": len(lineage_rows), "missing_canonical_entity_lineage_ids": canonical_missing}},
    ]
    states = {item["status"] for item in checks}
    governed_resource_total = sum(max(0, count) for count in resource_counts.values())
    if "fail" in states:
        status = "fail"
    elif "warning" in states:
        status = "warning"
    elif governed_resource_total == 0:
        status = "insufficient_data"
    else:
        status = "pass"
    return {
        "application_version": "4.63.0", "generated_at": now.isoformat(),
        "database_dialect": dialect, "status": status, "checks": checks,
        "summary": {"contract_resource_types": len(contract_checks),
            "active_contracts": sum(1 for x in contract_checks if x["status"] == "pass"),
            "conforming_resource_types": sum(1 for x in conformance_items if x["status"] == "pass"),
            "datasets": len(datasets),
            "datasets_with_approved_matching_classification": sum(1 for x in classification_items if x["status"] == "pass"),
            "successful_external_snapshots": len(fetch_rows), "staging_bridges": len(bridges),
            "provenance_lineage_records": len(lineage_rows)},
        "interpretation": "Technical data-governance assessment only. It is not legal advice, ethics approval, source-license certification, biological validation, or clinical readiness.",
    }


def _governance_report_digest(report: dict[str, Any]) -> str:
    return sha256_hex(canonical_json(report))


@app.get("/governance/summary", tags=["governance"])
def governance_summary(
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    report = _governance_readiness_report(db)
    return {"status": report["status"], "summary": report["summary"],
            "checks": [{"check": item["check"], "status": item["status"]} for item in report["checks"]],
            "interpretation": report["interpretation"]}


@app.post("/governance/assessments", status_code=201, tags=["governance"])
def create_governance_assessment(
    db: Session = Depends(get_session), actor: Actor = Depends(require_roles("curator", "admin")),
):
    report = _governance_readiness_report(db)
    digest = _governance_report_digest(report)
    assessment_id = new_id("GOVERNANCE")
    row = BiologicalGovernanceAssessment(assessment_id=assessment_id, status=report["status"],
        report_digest=digest, report_json=report, created_by=actor.username)
    db.add(row)
    add_audit(db, action="governance.assessment_created", resource_type="governance_assessment",
              resource_id=assessment_id, reason="Data governance readiness assessment recorded",
              actor_id=actor.username, details={"status": report["status"], "report_digest": digest})
    db.commit()
    return {"assessment_id": assessment_id, "status": report["status"],
            "report_digest": digest, "report_digest_valid": True, "report": report, "immutable": True}


@app.get("/governance/assessments/{assessment_id}", tags=["governance"])
def get_governance_assessment(
    assessment_id: str, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    row = db.get(BiologicalGovernanceAssessment, assessment_id)
    if row is None:
        raise HTTPException(404, "Governance assessment not found")
    valid = _governance_report_digest(row.report_json) == row.report_digest
    return {"assessment_id": row.assessment_id, "status": row.status,
            "report_digest": row.report_digest, "report_digest_valid": valid,
            "report": row.report_json, "created_by": row.created_by,
            "created_at": _iso(row.created_at), "immutable": True}


# ---------------------------------------------------------------------------
# V4.14.0 — mechanism-centered evidence maps and cross-organ context
# ---------------------------------------------------------------------------

_CAUSAL_EVIDENCE_DESIGNS = {"interventional_experimental", "in_vitro", "systematic_review"}


def _latest_evidence_reviews(db: Session, evidence_ids: list[str]) -> dict[str, BiologicalNetworkEvidenceReview]:
    if not evidence_ids:
        return {}
    rows = db.scalars(select(BiologicalNetworkEvidenceReview).where(
        BiologicalNetworkEvidenceReview.evidence_id.in_(evidence_ids)
    ).order_by(BiologicalNetworkEvidenceReview.created_at, BiologicalNetworkEvidenceReview.review_id)).all()
    latest: dict[str, BiologicalNetworkEvidenceReview] = {}
    for row in rows:
        latest[row.evidence_id] = row
    return latest


def _knowledge_graph_field_matches(value: Any, expected_type: str) -> bool:
    if value is None:
        return False
    if expected_type == "string":
        return isinstance(value, str) and bool(value.strip())
    if expected_type == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected_type == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected_type == "boolean":
        return isinstance(value, bool)
    if expected_type == "object":
        return isinstance(value, dict)
    if expected_type == "array":
        return isinstance(value, list)
    return False


def _knowledge_graph_report(db: Session) -> dict[str, Any]:
    generated = datetime.now(timezone.utc).isoformat()
    edges = db.scalars(select(BiologicalNetworkEdge).order_by(BiologicalNetworkEdge.edge_id)).all()
    evidence_rows = db.scalars(select(BiologicalNetworkEvidence).order_by(BiologicalNetworkEvidence.evidence_id)).all()
    evidence_by_edge: dict[str, list[BiologicalNetworkEvidence]] = defaultdict(list)
    for evidence in evidence_rows:
        evidence_by_edge[evidence.edge_id].append(evidence)
    latest_reviews = _latest_evidence_reviews(db, [item.evidence_id for item in evidence_rows])

    edge_findings = []
    edges_without_evidence = []
    edges_without_accepted_review = []
    conflicts = []
    direction_review_mismatches = []
    causal_claim_gaps = []
    observational_causal_concerns = []
    causal_hypothesis_edges = []
    evidence_without_domain_context = []
    evidence_without_mechanism_context = []
    scope_counts: dict[str, int] = defaultdict(int)
    design_counts: dict[str, int] = defaultdict(int)
    domain_counts: dict[str, int] = defaultdict(int)
    mechanism_counts: dict[str, int] = defaultdict(int)

    for item in evidence_rows:
        scope_counts[item.claim_scope] += 1
        design_counts[item.study_design] += 1
        for code in item.domain_codes or []:
            domain_counts[code] += 1
        for code in item.mechanism_codes or []:
            mechanism_counts[code] += 1
        if not item.domain_codes:
            evidence_without_domain_context.append(item.evidence_id)
        if not item.mechanism_codes:
            evidence_without_mechanism_context.append(item.evidence_id)

    for edge in edges:
        linked = evidence_by_edge.get(edge.edge_id, [])
        if not linked:
            edges_without_evidence.append(edge.edge_id)
            edge_findings.append({"edge_id": edge.edge_id, "status": "warning", "finding": "no_evidence_linked"})
            continue
        accepted = []
        for item in linked:
            review = latest_reviews.get(item.evidence_id)
            if review and review.review_status == "accepted":
                accepted.append((item, review))
        if not accepted:
            edges_without_accepted_review.append(edge.edge_id)
        support_ids = sorted(item.evidence_id for item, review in accepted if review.review_decision == "supports")
        contradiction_ids = sorted(item.evidence_id for item, review in accepted if review.review_decision == "contradicts")
        conflict = bool(support_ids and contradiction_ids)
        for item, review in accepted:
            if item.evidence_direction in {"supports", "contradicts"} and review.review_decision in {"supports", "contradicts"} and item.evidence_direction != review.review_decision:
                direction_review_mismatches.append({"edge_id": edge.edge_id, "evidence_id": item.evidence_id,
                    "submitted_direction": item.evidence_direction, "latest_review_decision": review.review_decision,
                    "interpretation": "The curator decision differs from the submitted evidence direction; preserve both and review context."})
        if conflict:
            conflicts.append({"edge_id": edge.edge_id, "supporting_evidence_ids": support_ids,
                              "contradictory_evidence_ids": contradiction_ids,
                              "interpretation": "Conflicting accepted reviews are a curation signal, not a vote or proof."})

        if edge.causal_status == "causal_hypothesis":
            causal_hypothesis_edges.append(edge.edge_id)
        causal_support = [item for item, review in accepted
            if review.review_decision == "supports"
            and item.claim_scope == "causal_evidence"
            and item.causal_inference_basis
            and item.study_design in _CAUSAL_EVIDENCE_DESIGNS]
        observational_only = bool(accepted) and all(
            item.study_design == "observational" or item.claim_scope == "statistical_association"
            for item, _review in accepted
        )
        if edge.causal_status == "causal_supported" and not causal_support:
            causal_claim_gaps.append({"edge_id": edge.edge_id,
                "reason": "causal_supported_without_accepted_causal_evidence",
                "accepted_evidence_ids": [item.evidence_id for item, _review in accepted]})
        if edge.causal_status == "causal_supported" and observational_only:
            observational_causal_concerns.append({"edge_id": edge.edge_id,
                "reason": "only_observational_or_associational_evidence_is_accepted",
                "interpretation": "Observational association alone does not establish causality."})
        status = "fail" if edge.causal_status == "causal_supported" and not causal_support else "warning" if conflict or not accepted else "pass"
        edge_findings.append({"edge_id": edge.edge_id, "status": status,
            "causal_status_registered": edge.causal_status, "evidence_count": len(linked),
            "latest_accepted_review_count": len(accepted), "accepted_supporting_evidence_ids": support_ids,
            "accepted_contradictory_evidence_ids": contradiction_ids, "conflict_detected": conflict,
            "accepted_causal_evidence_count": len(causal_support)})

    active_contracts = db.scalars(select(BiologicalDataContract).where(
        BiologicalDataContract.status == "active",
        BiologicalDataContract.resource_type.in_(["evidence", "network_edge"])
    ).order_by(BiologicalDataContract.created_at.desc())).all()
    contract_latest = {}
    for contract in active_contracts:
        contract_latest.setdefault(contract.resource_type, contract)
    contract_checks = {}
    resource_rows = {"evidence": evidence_rows, "network_edge": edges}
    resource_id_fields = {"evidence": "evidence_id", "network_edge": "edge_id"}
    latest_classifications = _latest_classification_rows(db)
    lineage_ids = {
        "evidence": set(db.scalars(select(BiologicalNetworkProvenanceLineage.canonical_entity_id).where(
            BiologicalNetworkProvenanceLineage.canonical_entity_type == "evidence")).all()),
        "network_edge": set(db.scalars(select(BiologicalNetworkProvenanceLineage.canonical_entity_id).where(
            BiologicalNetworkProvenanceLineage.canonical_entity_type == "edge")).all()),
    }
    for resource_type in ("evidence", "network_edge"):
        contract = contract_latest.get(resource_type)
        if contract is None:
            contract_checks[resource_type] = {"status": "warning", "reason": "no_active_contract"}
            continue
        valid = sha256_hex(canonical_json(contract.contract_json)) == contract.contract_digest
        spec = contract.contract_json
        required = spec.get("required_fields", [])
        field_types = spec.get("field_types", {})
        allowed_classifications = set(spec.get("classification_allowlist", []))
        field_violations = []
        classification_missing = []
        classification_violations = []
        missing_lineage = []
        rows = resource_rows[resource_type]
        for record in rows:
            rid = str(getattr(record, resource_id_fields[resource_type]))
            for field_name in required:
                if not hasattr(record, field_name) or getattr(record, field_name) is None or getattr(record, field_name) == "":
                    field_violations.append({"resource_id": rid, "field": field_name, "reason": "required_field_missing"})
            for field_name, expected_type in field_types.items():
                if hasattr(record, field_name) and not _knowledge_graph_field_matches(getattr(record, field_name), expected_type):
                    field_violations.append({"resource_id": rid, "field": field_name, "reason": f"expected_{expected_type}"})
            attestation = latest_classifications.get((resource_type, rid))
            if allowed_classifications and attestation is None:
                classification_missing.append(rid)
            elif attestation is not None and attestation.classification not in allowed_classifications:
                classification_violations.append(rid)
            if spec.get("provenance_required") and rid not in lineage_ids[resource_type]:
                missing_lineage.append(rid)
        state = "fail" if not valid or field_violations or classification_violations or missing_lineage else "warning" if classification_missing else "pass"
        contract_checks[resource_type] = {"status": state,
            "contract_id": contract.contract_id, "contract_version": contract.contract_version,
            "contract_digest_valid": valid, "record_count": len(rows),
            "field_violation_count": len(field_violations), "field_violations": field_violations[:100],
            "classification_missing_count": len(classification_missing), "classification_missing_ids": classification_missing[:100],
            "classification_violation_count": len(classification_violations), "classification_violation_ids": classification_violations[:100],
            "provenance_required": bool(spec.get("provenance_required")),
            "missing_provenance_lineage_count": len(missing_lineage), "missing_provenance_lineage_ids": missing_lineage[:100]}

    if not edges and not evidence_rows:
        status = "insufficient_data"
    elif causal_claim_gaps or any(x["status"] == "fail" for x in contract_checks.values()):
        status = "fail"
    elif edges_without_evidence or edges_without_accepted_review or conflicts or direction_review_mismatches or evidence_without_domain_context or evidence_without_mechanism_context or any(x["status"] != "pass" for x in contract_checks.values()):
        status = "warning"
    else:
        status = "pass"

    report = {
        "assessment_format": "medusa-knowledge-graph-evidence-assessment/1",
        "application_version": "4.63.0", "generated_at": generated, "status": status,
        "scope": "Current biological network registry; assessment is descriptive and does not validate biological truth.",
        "summary": {"edge_count": len(edges), "evidence_count": len(evidence_rows),
            "edges_without_evidence_count": len(edges_without_evidence),
            "edges_without_accepted_review_count": len(edges_without_accepted_review),
            "accepted_evidence_conflict_count": len(conflicts),
            "evidence_direction_review_mismatch_count": len(direction_review_mismatches),
            "causal_claim_gap_count": len(causal_claim_gaps),
            "observational_causal_concern_count": len(observational_causal_concerns),
            "causal_hypothesis_edge_count": len(causal_hypothesis_edges),
            "evidence_missing_domain_context_count": len(evidence_without_domain_context),
            "evidence_missing_mechanism_context_count": len(evidence_without_mechanism_context)},
        "contracts": contract_checks,
        "evidence_by_claim_scope": dict(sorted(scope_counts.items())),
        "evidence_by_study_design": dict(sorted(design_counts.items())),
        "evidence_by_domain_code": dict(sorted(domain_counts.items())),
        "evidence_by_mechanism_code": dict(sorted(mechanism_counts.items())),
        "edges_without_evidence": edges_without_evidence[:200],
        "edges_without_accepted_review": edges_without_accepted_review[:200],
        "conflicting_evidence": conflicts[:200],
        "evidence_direction_review_mismatches": direction_review_mismatches[:200],
        "causal_claim_gaps": causal_claim_gaps[:200],
        "observational_causal_concerns": observational_causal_concerns[:200],
        "causal_hypothesis_edges": causal_hypothesis_edges[:200],
        "evidence_missing_domain_context": evidence_without_domain_context[:200],
        "evidence_missing_mechanism_context": evidence_without_mechanism_context[:200],
        "edge_findings": edge_findings[:500],
        "sampling": {"mode": "all_current_edges_and_evidence", "truncated_detail_arrays": True,
                     "detail_limit_per_array": 200, "edge_findings_limit": 500},
        "interpretation": "This report audits structure, provenance, review state, domain/mechanism annotation and causal-language consistency. It does not prove biological validity, causality, clinical utility, legal compliance or ethics approval. Conflicts remain visible and are not resolved by majority vote.",
    }
    return report


def _knowledge_graph_report_digest(report: dict[str, Any]) -> str:
    return sha256_hex(canonical_json(report))


@app.get("/biological-network/knowledge-graph/evidence", tags=["biological-network", "evidence"])
def list_knowledge_graph_evidence(
    domain_code: str | None = Query(default=None, max_length=20),
    mechanism_code: str | None = Query(default=None, max_length=20),
    claim_scope: str | None = Query(default=None, pattern="^(direct_observation|statistical_association|mechanistic_hypothesis|causal_evidence|unknown)$"),
    study_design: str | None = Query(default=None, pattern="^(interventional_experimental|observational|in_vitro|in_silico|systematic_review|database_curated|case_report|unknown)$"),
    edge_id: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=200, ge=1, le=1000),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    stmt = select(BiologicalNetworkEvidence).order_by(BiologicalNetworkEvidence.evidence_id).limit(limit)
    if edge_id:
        stmt = stmt.where(BiologicalNetworkEvidence.edge_id == edge_id)
    if claim_scope:
        stmt = stmt.where(BiologicalNetworkEvidence.claim_scope == claim_scope)
    if study_design:
        stmt = stmt.where(BiologicalNetworkEvidence.study_design == study_design)
    rows = db.scalars(stmt).all()
    if domain_code:
        rows = [row for row in rows if domain_code in (row.domain_codes or [])]
    if mechanism_code:
        rows = [row for row in rows if mechanism_code in (row.mechanism_codes or [])]
    return {"items": [_evidence_payload(row) for row in rows], "count": len(rows),
            "filters": {"domain_code": domain_code, "mechanism_code": mechanism_code,
                        "claim_scope": claim_scope, "study_design": study_design, "edge_id": edge_id},
            "interpretation": "Filters organize evidence records; they do not imply causal or biological validity."}


@app.get("/biological-network/knowledge-graph/contracts", tags=["biological-network", "governance", "evidence"])
def list_knowledge_graph_contracts(
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    rows = db.scalars(select(BiologicalDataContract).where(
        BiologicalDataContract.resource_type.in_(["network_edge", "evidence"])
    ).order_by(BiologicalDataContract.resource_type, BiologicalDataContract.created_at.desc())).all()
    return {"items": [_governance_contract_payload(row) for row in rows], "count": len(rows),
            "required_resource_types": ["network_edge", "evidence"]}


@app.get("/biological-network/edges/{edge_id}/scientific-evidence-summary", tags=["biological-network", "evidence"])
def scientific_evidence_summary(
    edge_id: str, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    edge = db.get(BiologicalNetworkEdge, edge_id)
    if edge is None:
        raise HTTPException(404, "Biological network edge not found")
    items = db.scalars(select(BiologicalNetworkEvidence).where(
        BiologicalNetworkEvidence.edge_id == edge_id).order_by(BiologicalNetworkEvidence.created_at)).all()
    latest = _latest_evidence_reviews(db, [item.evidence_id for item in items])
    groups = {key: 0 for key in ("direct_observation", "statistical_association", "mechanistic_hypothesis", "causal_evidence", "unknown")}
    accepted_support = []; accepted_contradict = []; accepted_causal = []
    review_summaries = []
    for item in items:
        groups[item.claim_scope] = groups.get(item.claim_scope, 0) + 1
        review = latest.get(item.evidence_id)
        if review and review.review_status == "accepted":
            if review.review_decision == "supports": accepted_support.append(item.evidence_id)
            elif review.review_decision == "contradicts": accepted_contradict.append(item.evidence_id)
            if review.review_decision == "supports" and item.claim_scope == "causal_evidence" and item.causal_inference_basis and item.study_design in _CAUSAL_EVIDENCE_DESIGNS:
                accepted_causal.append(item.evidence_id)
        review_summaries.append({"evidence_id": item.evidence_id, "claim_scope": item.claim_scope,
            "study_design": item.study_design, "latest_review_status": review.review_status if review else "unreviewed",
            "latest_review_decision": review.review_decision if review else None})
    return {"edge_id": edge_id, "registered_causal_status": edge.causal_status,
        "evidence_count": len(items), "evidence_by_claim_scope": groups,
        "latest_accepted_supporting_evidence_ids": sorted(accepted_support),
        "latest_accepted_contradictory_evidence_ids": sorted(accepted_contradict),
        "accepted_causal_evidence_ids": sorted(accepted_causal),
        "conflict_detected": bool(accepted_support and accepted_contradict),
        "causal_status_consistency": "supported_by_reviewed_causal_evidence" if accepted_causal else "not_established_by_current_reviewed_evidence",
        "items": review_summaries,
        "interpretation": "Evidence counts and review decisions describe curation state; they do not independently establish biological causality."}


@app.post("/biological-network/knowledge-graph/assessments", status_code=201, tags=["biological-network", "governance", "evidence"])
def create_knowledge_graph_assessment(
    db: Session = Depends(get_session), actor: Actor = Depends(require_roles("curator", "admin")),
):
    report = _knowledge_graph_report(db)
    digest = _knowledge_graph_report_digest(report)
    assessment_id = new_id("KG-ASSESSMENT")
    row = BiologicalKnowledgeGraphAssessment(assessment_id=assessment_id, status=report["status"],
        report_digest=digest, report_json=report, created_by=actor.username)
    db.add(row)
    add_audit(db, action="biological_knowledge_graph.assessment_created",
        resource_type="biological_knowledge_graph_assessment", resource_id=assessment_id,
        reason="Scientific knowledge graph evidence integration assessment recorded",
        actor_id=actor.username, details={"status": report["status"], "report_digest": digest})
    db.commit(); db.refresh(row)
    return {"assessment_id": assessment_id, "status": row.status, "report_digest": digest,
        "report_digest_valid": True, "report": report, "created_by": row.created_by,
        "created_at": _iso(row.created_at), "immutable": True}


@app.get("/biological-network/knowledge-graph/assessments/{assessment_id}", tags=["biological-network", "governance", "evidence"])
def get_knowledge_graph_assessment(
    assessment_id: str, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    row = db.get(BiologicalKnowledgeGraphAssessment, assessment_id)
    if row is None:
        raise HTTPException(404, "Knowledge graph assessment not found")
    valid = _knowledge_graph_report_digest(row.report_json) == row.report_digest
    return {"assessment_id": row.assessment_id, "status": row.status,
        "report_digest": row.report_digest, "report_digest_valid": valid,
        "report": row.report_json, "created_by": row.created_by,
        "created_at": _iso(row.created_at), "immutable": True}


# V4.14.0 — mechanism-centered evidence maps and cross-organ context

def _mechanism_map_report(
    db: Session, *, scope_type: str, mechanism_codes: list[str],
    domain_codes: list[str], limit: int,
) -> dict[str, Any]:
    nodes = db.scalars(select(BiologicalNetworkNode)).all()
    node_by_id = {row.node_id: row for row in nodes}
    edges = db.scalars(select(BiologicalNetworkEdge).order_by(BiologicalNetworkEdge.edge_id).limit(limit)).all()
    evidence_rows = db.scalars(select(BiologicalNetworkEvidence).order_by(
        BiologicalNetworkEvidence.evidence_id)).all()
    evidence_ids_for_context = [row.evidence_id for row in evidence_rows]
    contextual_rows = db.scalars(select(BiologicalEvidenceContext).where(
        BiologicalEvidenceContext.evidence_id.in_(evidence_ids_for_context)).order_by(
        BiologicalEvidenceContext.evidence_id, BiologicalEvidenceContext.timepoint_order,
        BiologicalEvidenceContext.context_id)).all() if evidence_ids_for_context else []
    contexts_by_evidence: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for context_row in contextual_rows:
        context_content = _evidence_context_content(context_row)
        contexts_by_evidence[context_row.evidence_id].append({
            "context_id": context_row.context_id, **context_content,
            "context_digest": context_row.context_digest,
            "context_digest_valid": sha256_hex(canonical_json(context_content)) == context_row.context_digest,
        })
    evidence_by_edge: dict[str, list[BiologicalNetworkEvidence]] = defaultdict(list)
    for evidence in evidence_rows:
        evidence_by_edge[evidence.edge_id].append(evidence)
    latest_reviews = _latest_evidence_reviews(db, [row.evidence_id for row in evidence_rows])
    mechanism_names = {row.mechanism_code: row.name for row in db.scalars(select(MechanismModel)).all()}
    domain_names = {row.domain_id: row.name for row in db.scalars(select(BiologicalDomainModel)).all()}

    requested_mechanisms = set(mechanism_codes)
    requested_domains = set(domain_codes)
    edge_items: list[dict[str, Any]] = []
    mechanism_counts: dict[str, int] = defaultdict(int)
    domain_counts: dict[str, int] = defaultdict(int)
    cross_pairs: dict[tuple[str, str], dict[str, Any]] = {}
    evidence_scope_counts: dict[str, int] = defaultdict(int)
    conflicts = 0

    for edge in edges:
        source = node_by_id.get(edge.source_node_id)
        target = node_by_id.get(edge.target_node_id)
        if source is None or target is None:
            continue
        source_domains = sorted(set(source.domain_codes or []))
        target_domains = sorted(set(target.domain_codes or []))
        pairs = [
            (src, tgt) for src in source_domains for tgt in target_domains
            if src != tgt
        ]
        if requested_domains:
            if len(requested_domains) == 1:
                pairs = [(src, tgt) for src, tgt in pairs if src in requested_domains or tgt in requested_domains]
            else:
                pairs = [(src, tgt) for src, tgt in pairs if src in requested_domains and tgt in requested_domains]
        is_cross_domain = bool(pairs)
        if scope_type == "cross_domain" and not is_cross_domain:
            continue

        linked = evidence_by_edge.get(edge.edge_id, [])
        selected_evidence = [
            item for item in linked
            if not requested_mechanisms or requested_mechanisms.intersection(item.mechanism_codes or [])
        ]
        if requested_mechanisms and not selected_evidence:
            continue
        if scope_type == "mechanism" and not selected_evidence:
            continue
        if scope_type == "combined" and not (selected_evidence or is_cross_domain):
            continue

        evidence_payloads = []
        edge_conflict = False
        edge_mechanisms: set[str] = set()
        edge_domains: set[str] = set()
        for item in selected_evidence:
            review = latest_reviews.get(item.evidence_id)
            accepted_support = bool(review and review.review_status == "accepted" and review.review_decision == "supports")
            accepted_contradiction = bool(review and review.review_status == "accepted" and review.review_decision == "contradicts")
            if accepted_support and accepted_contradiction:
                edge_conflict = True
            if accepted_support:
                # Cross-evidence conflict is assessed below at the edge level.
                pass
            edge_mechanisms.update(item.mechanism_codes or [])
            edge_domains.update(item.domain_codes or [])
            evidence_scope_counts[item.claim_scope] += 1
            evidence_payloads.append({
                "evidence_id": item.evidence_id,
                "source_type": item.source_type,
                "source_reference": item.source_reference,
                "evidence_direction": item.evidence_direction,
                "study_design": item.study_design,
                "claim_scope": item.claim_scope,
                "evidence_class": item.evidence_class,
                "mechanism_codes": item.mechanism_codes or [],
                "domain_codes": item.domain_codes or [],
                "study_contexts": contexts_by_evidence.get(item.evidence_id, []),
                "study_context_count": len(contexts_by_evidence.get(item.evidence_id, [])),
                "latest_review_status": review.review_status if review else "unreviewed",
                "latest_review_decision": review.review_decision if review else None,
                "accepted_supporting_review": accepted_support,
                "accepted_contradictory_review": accepted_contradiction,
            })
        supports = any(x["accepted_supporting_review"] for x in evidence_payloads)
        contradicts = any(x["accepted_contradictory_review"] for x in evidence_payloads)
        edge_conflict = supports and contradicts
        conflicts += int(edge_conflict)
        for code in edge_mechanisms:
            mechanism_counts[code] += 1
        for code in edge_domains:
            domain_counts[code] += 1
        for src, tgt in pairs:
            key = (src, tgt)
            row = cross_pairs.setdefault(key, {
                "source_domain_code": src, "source_domain_name": domain_names.get(src, src),
                "target_domain_code": tgt, "target_domain_name": domain_names.get(tgt, tgt),
                "edge_ids": [], "registered_organ_cross_talk_edge_ids": [],
            })
            row["edge_ids"].append(edge.edge_id)
            if edge.relation_type == "organ_cross_talk":
                row["registered_organ_cross_talk_edge_ids"].append(edge.edge_id)

        edge_items.append({
            "edge_id": edge.edge_id,
            "source_node": {"node_id": source.node_id, "label": source.label, "node_type": source.node_type,
                            "domain_codes": source_domains},
            "target_node": {"node_id": target.node_id, "label": target.label, "node_type": target.node_type,
                            "domain_codes": target_domains},
            "relation_type": edge.relation_type,
            "registered_causal_status": edge.causal_status,
            "context_classification": "registered_cross_organ_edge" if edge.relation_type == "organ_cross_talk" and is_cross_domain else "cross_domain_edge" if is_cross_domain else "within_domain_edge",
            "cross_domain_pairs": [{"source_domain_code": a, "target_domain_code": b} for a, b in pairs],
            "mechanism_codes": sorted(edge_mechanisms),
            "domain_codes": sorted(edge_domains),
            "evidence_count": len(selected_evidence),
            "conflict_detected": edge_conflict,
            "evidence": evidence_payloads,
        })

    status = "insufficient_data" if not edge_items else "warning" if conflicts or any(x["evidence_count"] == 0 for x in edge_items) else "descriptive"
    return {
        "map_format": "medusa-mechanism-cross-domain-map/1",
        "application_version": "4.63.0",
        "scope_type": scope_type,
        "filters": {"mechanism_codes": mechanism_codes, "domain_codes": domain_codes, "limit": limit},
        "status": status,
        "summary": {
            "edge_count": len(edge_items),
            "cross_domain_edge_count": sum(bool(x["cross_domain_pairs"]) for x in edge_items),
            "registered_cross_organ_edge_count": sum(x["context_classification"] == "registered_cross_organ_edge" for x in edge_items),
            "evidence_count": sum(x["evidence_count"] for x in edge_items),
            "edge_conflict_count": conflicts,
            "distinct_mechanism_count": len(mechanism_counts),
            "distinct_domain_count": len(domain_counts),
        },
        "mechanisms": [{"mechanism_code": code, "name": mechanism_names.get(code, code), "edge_count": count}
                        for code, count in sorted(mechanism_counts.items())],
        "domains": [{"domain_code": code, "name": domain_names.get(code, code), "edge_count": count}
                    for code, count in sorted(domain_counts.items())],
        "cross_domain_contexts": [cross_pairs[key] for key in sorted(cross_pairs)],
        "evidence_by_claim_scope": dict(sorted(evidence_scope_counts.items())),
        "edges": edge_items,
        "interpretation": (
            "This is a descriptive map of registered entities, edge annotations and reviewed evidence. "
            "Different domain codes do not by themselves prove organ-to-organ physiological communication. "
            "Only edges explicitly registered as organ_cross_talk are labelled registered_cross_organ_edge. "
            "No causal, temporal or mechanistic effect is inferred from map membership."
        ),
    }


def _mechanism_snapshot_digest(report: dict[str, Any]) -> str:
    return sha256_hex(canonical_json(report))


def _hypothesis_candidate_payload(row: BiologicalMechanisticHypothesisCandidate) -> dict[str, Any]:
    return {
        "candidate_id": row.candidate_id, "edge_id": row.edge_id,
        "mechanism_code": row.mechanism_code,
        "source_domain_code": row.source_domain_code,
        "target_domain_code": row.target_domain_code,
        "context_classification": row.context_classification,
        "relation_type": row.relation_type,
        "registered_causal_status": row.registered_causal_status,
        "candidate_status": row.candidate_status,
        "hypothesis_statement": row.hypothesis_statement,
        "evidence_ids": row.evidence_ids,
        "review_context": row.review_context_json,
        "supporting_evidence_ids": row.supporting_evidence_ids,
        "contradictory_evidence_ids": row.contradictory_evidence_ids,
        "missing_requirements": row.missing_requirements,
        "limitations": row.limitations,
        "created_by": row.created_by,
        "created_at": _iso(row.created_at),
    }


def _hypothesis_candidate_digest_payload(row: BiologicalMechanisticHypothesisCandidate) -> dict[str, Any]:
    return {
        "candidate_id": row.candidate_id, "edge_id": row.edge_id,
        "mechanism_code": row.mechanism_code,
        "source_domain_code": row.source_domain_code,
        "target_domain_code": row.target_domain_code,
        "context_classification": row.context_classification,
        "relation_type": row.relation_type,
        "registered_causal_status": row.registered_causal_status,
        "candidate_status": row.candidate_status,
        "hypothesis_statement": row.hypothesis_statement,
        "evidence_ids": row.evidence_ids,
        "review_context_json": row.review_context_json,
        "supporting_evidence_ids": row.supporting_evidence_ids,
        "contradictory_evidence_ids": row.contradictory_evidence_ids,
        "missing_requirements": row.missing_requirements,
        "limitations": row.limitations,
    }


def _hypothesis_candidate_digest(row: BiologicalMechanisticHypothesisCandidate) -> str:
    return sha256_hex(canonical_json(_hypothesis_candidate_digest_payload(row)))


@app.get("/biological-network/mechanism-maps", tags=["biological-network", "mechanism-maps"])
def get_mechanism_maps(
    scope_type: str = Query(default="combined", pattern="^(mechanism|cross_domain|combined)$"),
    mechanism_codes: list[str] = Query(default=[]),
    domain_codes: list[str] = Query(default=[]),
    limit: int = Query(default=1000, ge=1, le=2000),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    known_mechanisms = set(db.scalars(select(MechanismModel.mechanism_code)).all())
    known_domains = set(db.scalars(select(BiologicalDomainModel.domain_id)).all())
    if not set(mechanism_codes).issubset(known_mechanisms):
        raise HTTPException(422, "Unknown mechanism_code in filter")
    if not set(domain_codes).issubset(known_domains):
        raise HTTPException(422, "Unknown domain_code in filter")
    if scope_type == "mechanism" and not mechanism_codes:
        raise HTTPException(422, "mechanism scope requires mechanism_codes")
    if scope_type == "cross_domain" and len(set(domain_codes)) < 2:
        raise HTTPException(422, "cross_domain scope requires at least two distinct domain_codes")
    return _mechanism_map_report(db, scope_type=scope_type, mechanism_codes=mechanism_codes,
                                 domain_codes=domain_codes, limit=limit)


@app.get("/biological-network/cross-organ-context", tags=["biological-network", "mechanism-maps"])
def get_cross_organ_context(
    source_domain_code: str | None = Query(default=None, max_length=20),
    target_domain_code: str | None = Query(default=None, max_length=20),
    limit: int = Query(default=1000, ge=1, le=2000),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    if source_domain_code and db.get(BiologicalDomainModel, source_domain_code) is None:
        raise HTTPException(404, "source_domain_code not found")
    if target_domain_code and db.get(BiologicalDomainModel, target_domain_code) is None:
        raise HTTPException(404, "target_domain_code not found")
    if source_domain_code and target_domain_code and source_domain_code == target_domain_code:
        raise HTTPException(422, "Cross-domain context requires distinct domains")
    domains = [x for x in (source_domain_code, target_domain_code) if x]
    if len(domains) == 2:
        report = _mechanism_map_report(db, scope_type="cross_domain", mechanism_codes=[],
                                       domain_codes=domains, limit=limit)
    else:
        report = _mechanism_map_report(db, scope_type="combined", mechanism_codes=[],
                                       domain_codes=domains, limit=limit)
    return {
        "status": report["status"],
        "summary": report["summary"],
        "cross_domain_contexts": report["cross_domain_contexts"],
        "edges": [row for row in report["edges"] if row["cross_domain_pairs"]],
        "interpretation": report["interpretation"],
    }


@app.post("/biological-network/mechanism-maps/snapshots", status_code=201, tags=["biological-network", "mechanism-maps"])
def create_mechanism_map_snapshot(
    payload: BiologicalMechanismMapSnapshotCreate,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("curator", "admin")),
):
    known_mechanisms = set(db.scalars(select(MechanismModel.mechanism_code)).all())
    known_domains = set(db.scalars(select(BiologicalDomainModel.domain_id)).all())
    if not set(payload.mechanism_codes).issubset(known_mechanisms):
        raise HTTPException(422, "Unknown mechanism_code")
    if not set(payload.domain_codes).issubset(known_domains):
        raise HTTPException(422, "Unknown domain_code")
    report = _mechanism_map_report(db, scope_type=payload.scope_type,
        mechanism_codes=payload.mechanism_codes, domain_codes=payload.domain_codes, limit=payload.limit)
    snapshot_id = new_id("MECH-MAP")
    filters = {"scope_type": payload.scope_type, "mechanism_codes": payload.mechanism_codes,
               "domain_codes": payload.domain_codes, "limit": payload.limit}
    digest = _mechanism_snapshot_digest(report)
    row = BiologicalMechanismMapSnapshot(snapshot_id=snapshot_id, scope_type=payload.scope_type,
        filters_json=filters, snapshot_json=report, snapshot_digest=digest, created_by=actor.username)
    db.add(row)
    add_audit(db, action="biological_network.mechanism_map_snapshot_created",
        resource_type="biological_mechanism_map_snapshot", resource_id=snapshot_id,
        reason="Immutable mechanism-centered evidence map snapshot created",
        actor_id=actor.username, details={"scope_type": payload.scope_type, "snapshot_digest": digest})
    db.commit(); db.refresh(row)
    return {"snapshot_id": snapshot_id, "scope_type": row.scope_type, "snapshot_digest": digest,
            "snapshot_digest_valid": True, "snapshot": report, "immutable": True,
            "created_by": row.created_by, "created_at": _iso(row.created_at)}


@app.get("/biological-network/mechanism-maps/snapshots/{snapshot_id}", tags=["biological-network", "mechanism-maps"])
def get_mechanism_map_snapshot(
    snapshot_id: str, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    row = db.get(BiologicalMechanismMapSnapshot, snapshot_id)
    if row is None:
        raise HTTPException(404, "Mechanism map snapshot not found")
    valid = _mechanism_snapshot_digest(row.snapshot_json) == row.snapshot_digest
    return {"snapshot_id": row.snapshot_id, "scope_type": row.scope_type,
            "snapshot_digest": row.snapshot_digest, "snapshot_digest_valid": valid,
            "filters": row.filters_json, "snapshot": row.snapshot_json,
            "created_by": row.created_by, "created_at": _iso(row.created_at), "immutable": True}


@app.post("/biological-network/mechanistic-hypothesis-candidates", status_code=201, tags=["biological-network", "mechanism-maps"])
def create_mechanistic_hypothesis_candidate(
    payload: BiologicalMechanisticHypothesisCandidateCreate,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    if db.get(BiologicalMechanisticHypothesisCandidate, payload.candidate_id):
        raise HTTPException(409, "candidate_id already exists")
    edge = db.get(BiologicalNetworkEdge, payload.edge_id)
    if edge is None:
        raise HTTPException(404, "Biological network edge not found")
    if db.get(MechanismModel, payload.mechanism_code) is None:
        raise HTTPException(404, "Mechanism code not found")
    if db.get(BiologicalDomainModel, payload.source_domain_code) is None or db.get(BiologicalDomainModel, payload.target_domain_code) is None:
        raise HTTPException(404, "One or more domain codes not found")
    source_node = db.get(BiologicalNetworkNode, edge.source_node_id)
    target_node = db.get(BiologicalNetworkNode, edge.target_node_id)
    if payload.source_domain_code not in (source_node.domain_codes or []):
        raise HTTPException(422, "source_domain_code is not registered on the source node")
    if payload.target_domain_code not in (target_node.domain_codes or []):
        raise HTTPException(422, "target_domain_code is not registered on the target node")

    evidence_rows = db.scalars(select(BiologicalNetworkEvidence).where(
        BiologicalNetworkEvidence.edge_id == edge.edge_id).order_by(BiologicalNetworkEvidence.evidence_id)).all()
    evidence_rows = [item for item in evidence_rows
        if payload.mechanism_code in (item.mechanism_codes or [])
        and payload.source_domain_code in (item.domain_codes or [])
        and payload.target_domain_code in (item.domain_codes or [])]
    latest_reviews = _latest_evidence_reviews(db, [item.evidence_id for item in evidence_rows])
    supporting: list[str] = []
    contradictory: list[str] = []
    for item in evidence_rows:
        review = latest_reviews.get(item.evidence_id)
        if review and review.review_status == "accepted":
            if review.review_decision == "supports":
                supporting.append(item.evidence_id)
            elif review.review_decision == "contradicts":
                contradictory.append(item.evidence_id)
    conflict = bool(supporting and contradictory)
    status = "blocked_conflicting_evidence" if conflict else "eligible_for_model_design_review" if supporting else "requires_more_evidence"
    missing_requirements = [
        "Define model state variables and their biological meaning",
        "Specify directional semantics and signed interactions without assuming causality",
        "Provide stoichiometry or an explicitly justified non-reaction state equation",
        "Specify kinetic laws or transition functions",
        "Estimate or justify parameter values and uncertainty ranges",
        "Define units and dimensional consistency",
        "Specify initial and boundary conditions",
        "Identify calibration and independent validation datasets",
        "Predefine sensitivity and uncertainty analyses",
        "Document organism, tissue, cell and experimental context",
    ]
    context_classification = "registered_cross_organ_edge" if edge.relation_type == "organ_cross_talk" else "cross_domain_edge"
    evidence_ids = [item.evidence_id for item in evidence_rows]
    context_rows = db.scalars(select(BiologicalEvidenceContext).where(
        BiologicalEvidenceContext.evidence_id.in_([x.evidence_id for x in evidence_rows])).order_by(
        BiologicalEvidenceContext.evidence_id, BiologicalEvidenceContext.timepoint_order,
        BiologicalEvidenceContext.context_id)).all() if evidence_rows else []
    contexts_for_candidate: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for context_row in context_rows:
        content = _evidence_context_content(context_row)
        contexts_for_candidate[context_row.evidence_id].append({
            "context_id": context_row.context_id, **content,
            "context_digest": context_row.context_digest,
            "context_digest_valid": sha256_hex(canonical_json(content)) == context_row.context_digest,
        })
    review_context = [
        {"evidence_id": item.evidence_id,
         "study_contexts": contexts_for_candidate.get(item.evidence_id, []),
         "review_id": latest_reviews[item.evidence_id].review_id if item.evidence_id in latest_reviews else None,
         "review_decision": latest_reviews[item.evidence_id].review_decision if item.evidence_id in latest_reviews else None,
         "review_status": latest_reviews[item.evidence_id].review_status if item.evidence_id in latest_reviews else "unreviewed",
         "quality_assessment": latest_reviews[item.evidence_id].quality_assessment if item.evidence_id in latest_reviews else "not_assessed",
         "claim_scope": item.claim_scope, "study_design": item.study_design}
        for item in evidence_rows
    ]
    digest_payload = {
        "candidate_id": payload.candidate_id, "edge_id": edge.edge_id,
        "mechanism_code": payload.mechanism_code,
        "source_domain_code": payload.source_domain_code, "target_domain_code": payload.target_domain_code,
        "context_classification": context_classification, "relation_type": edge.relation_type,
        "registered_causal_status": edge.causal_status, "candidate_status": status,
        "hypothesis_statement": payload.hypothesis_statement,
        "evidence_ids": evidence_ids, "review_context_json": review_context,
        "supporting_evidence_ids": sorted(supporting),
        "contradictory_evidence_ids": sorted(contradictory),
        "missing_requirements": missing_requirements, "limitations": payload.limitations,
    }
    input_digest = sha256_hex(canonical_json(digest_payload))
    row = BiologicalMechanisticHypothesisCandidate(
        candidate_id=payload.candidate_id, edge_id=edge.edge_id,
        mechanism_code=payload.mechanism_code, source_domain_code=payload.source_domain_code,
        target_domain_code=payload.target_domain_code, context_classification=context_classification,
        relation_type=edge.relation_type, registered_causal_status=edge.causal_status,
        candidate_status=status, hypothesis_statement=payload.hypothesis_statement,
        evidence_ids=evidence_ids, review_context_json=review_context,
        supporting_evidence_ids=sorted(supporting),
        contradictory_evidence_ids=sorted(contradictory), missing_requirements=missing_requirements,
        limitations=payload.limitations, input_digest=input_digest, created_by=actor.username,
    )
    db.add(row)
    add_audit(db, action="biological_network.mechanistic_hypothesis_candidate_created",
        resource_type="biological_mechanistic_hypothesis_candidate", resource_id=row.candidate_id,
        reason="Non-executable cross-domain mechanistic hypothesis candidate recorded",
        actor_id=actor.username, details={"candidate_status": status, "input_digest": input_digest})
    db.commit(); db.refresh(row)
    return {**_hypothesis_candidate_payload(row), "input_digest": input_digest,
            "input_digest_valid": True, "model_execution_status": "not_executable",
            "interpretation": "Eligibility means only that a candidate may enter expert model-design review. It is not a causal finding, validated mechanism, parameterized model or executable simulation."}


@app.get("/biological-network/mechanistic-hypothesis-candidates", tags=["biological-network", "mechanism-maps"])
def list_mechanistic_hypothesis_candidates(
    edge_id: str | None = Query(default=None, max_length=120),
    mechanism_code: str | None = Query(default=None, max_length=20),
    candidate_status: str | None = Query(default=None, pattern="^(blocked_conflicting_evidence|requires_more_evidence|eligible_for_model_design_review)$"),
    limit: int = Query(default=200, ge=1, le=1000),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    stmt = select(BiologicalMechanisticHypothesisCandidate).order_by(
        BiologicalMechanisticHypothesisCandidate.created_at.desc()).limit(limit)
    if edge_id:
        stmt = stmt.where(BiologicalMechanisticHypothesisCandidate.edge_id == edge_id)
    if mechanism_code:
        stmt = stmt.where(BiologicalMechanisticHypothesisCandidate.mechanism_code == mechanism_code)
    if candidate_status:
        stmt = stmt.where(BiologicalMechanisticHypothesisCandidate.candidate_status == candidate_status)
    rows = db.scalars(stmt).all()
    items = []
    for row in rows:
        items.append({**_hypothesis_candidate_payload(row),
            "input_digest": row.input_digest,
            "input_digest_valid": _hypothesis_candidate_digest(row) == row.input_digest,
            "model_execution_status": "not_executable"})
    return {"items": items, "count": len(items),
        "interpretation": "Candidate status is a curation/readiness aid only; none of these candidates is an executable model."}


@app.get("/biological-network/mechanistic-hypothesis-candidates/{candidate_id}", tags=["biological-network", "mechanism-maps"])
def get_mechanistic_hypothesis_candidate(
    candidate_id: str, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    row = db.get(BiologicalMechanisticHypothesisCandidate, candidate_id)
    if row is None:
        raise HTTPException(404, "Mechanistic hypothesis candidate not found")
    payload = _hypothesis_candidate_payload(row)
    valid = _hypothesis_candidate_digest(row) == row.input_digest
    return {**payload, "input_digest": row.input_digest, "input_digest_valid": valid,
            "model_execution_status": "not_executable",
            "interpretation": "This candidate is a research hypothesis for expert review, not a causal conclusion or validated model."}


# V4.14.0 — structured, aggregate temporal and biological context for evidence.
def _evidence_context_content(row: BiologicalEvidenceContext) -> dict[str, Any]:
    fields = (
        "evidence_id", "taxon_id", "domain_code", "tissue_label", "tissue_ontology_id",
        "cell_type_label", "cell_type_ontology_id", "life_stage", "age_min", "age_max",
        "age_unit", "study_population", "temporal_design", "intervention_category", "intervention_label",
        "timepoint_label", "timepoint_order", "time_from_baseline", "follow_up_duration",
        "time_unit", "study_period_start_year", "study_period_end_year", "sample_size",
    )
    return {name: getattr(row, name) for name in fields}


def _evidence_context_payload(row: BiologicalEvidenceContext, db: Session) -> dict[str, Any]:
    taxon = db.get(BiologicalTaxon, row.taxon_id) if row.taxon_id else None
    domain = db.get(BiologicalDomainModel, row.domain_code) if row.domain_code else None
    content = _evidence_context_content(row)
    valid = sha256_hex(canonical_json(content)) == row.context_digest
    return {
        "context_id": row.context_id, **content,
        "taxon_scientific_name": taxon.scientific_name if taxon else None,
        "domain_name": domain.name if domain else None,
        "context_digest": row.context_digest, "context_digest_valid": valid,
        "created_by": row.created_by, "created_at": _iso(row.created_at),
        "record_scope": "aggregate_study_context_only",
    }


def _context_stratification_report(db: Session, payload: BiologicalContextStratificationCreate) -> dict[str, Any]:
    stmt = (
        select(BiologicalEvidenceContext, BiologicalNetworkEvidence)
        .join(BiologicalNetworkEvidence, BiologicalEvidenceContext.evidence_id == BiologicalNetworkEvidence.evidence_id)
    )
    if payload.evidence_ids:
        stmt = stmt.where(BiologicalNetworkEvidence.evidence_id.in_(payload.evidence_ids))
    if payload.taxon_ids:
        stmt = stmt.where(BiologicalEvidenceContext.taxon_id.in_(payload.taxon_ids))
    if payload.domain_codes:
        stmt = stmt.where(BiologicalEvidenceContext.domain_code.in_(payload.domain_codes))
    if payload.life_stages:
        stmt = stmt.where(BiologicalEvidenceContext.life_stage.in_(payload.life_stages))
    if payload.study_designs:
        stmt = stmt.where(BiologicalNetworkEvidence.study_design.in_(payload.study_designs))
    if payload.intervention_categories:
        stmt = stmt.where(BiologicalEvidenceContext.intervention_category.in_(payload.intervention_categories))
    if payload.tissue_query:
        stmt = stmt.where(BiologicalEvidenceContext.tissue_label.contains(payload.tissue_query, autoescape=True))
    if payload.cell_type_query:
        stmt = stmt.where(BiologicalEvidenceContext.cell_type_label.contains(payload.cell_type_query, autoescape=True))
    stmt = stmt.order_by(
        BiologicalEvidenceContext.evidence_id, BiologicalEvidenceContext.timepoint_order,
        BiologicalEvidenceContext.context_id).limit(payload.limit)
    rows = db.execute(stmt).all()
    query_limit_reached = len(rows) >= payload.limit
    evidence_by_id = {e.evidence_id: e for _, e in rows}
    latest_reviews = _latest_evidence_reviews(db, list(evidence_by_id))
    taxon_names = {x.taxon_id: x.scientific_name for x in db.scalars(select(BiologicalTaxon)).all()}
    domain_names = {x.domain_id: x.name for x in db.scalars(select(BiologicalDomainModel)).all()}
    filtered: list[tuple[BiologicalEvidenceContext, BiologicalNetworkEvidence]] = []
    for context, evidence in rows:
        if payload.evidence_ids and evidence.evidence_id not in payload.evidence_ids:
            continue
        if payload.taxon_ids and context.taxon_id not in payload.taxon_ids:
            continue
        if payload.domain_codes and context.domain_code not in payload.domain_codes:
            continue
        if payload.mechanism_codes and not set(payload.mechanism_codes).intersection(evidence.mechanism_codes or []):
            continue
        if payload.life_stages and context.life_stage not in payload.life_stages:
            continue
        if payload.study_designs and evidence.study_design not in payload.study_designs:
            continue
        if payload.intervention_categories and context.intervention_category not in payload.intervention_categories:
            continue
        if payload.tissue_query and payload.tissue_query.casefold() not in (context.tissue_label or "").casefold():
            continue
        if payload.cell_type_query and payload.cell_type_query.casefold() not in (context.cell_type_label or "").casefold():
            continue
        filtered.append((context, evidence))

    groups: dict[tuple[str, ...], dict[str, Any]] = {}
    evidence_contexts: dict[str, list[BiologicalEvidenceContext]] = defaultdict(list)
    global_dimensions: dict[str, set[str]] = defaultdict(set)
    for context, evidence in filtered:
        evidence_contexts[evidence.evidence_id].append(context)
        values = {
            "taxon_id": context.taxon_id or "unknown",
            "domain_code": context.domain_code or "unknown",
            "tissue_label": context.tissue_label or "unknown",
            "cell_type_label": context.cell_type_label or "unknown",
            "life_stage": context.life_stage or "unknown",
            "age_unit": context.age_unit or "unknown",
            "study_population": context.study_population or "unknown",
            "temporal_design": context.temporal_design or "unknown",
            "intervention_category": context.intervention_category or "unknown",
            "time_unit": context.time_unit or "unknown",
            "study_design": evidence.study_design or "unknown",
            "claim_scope": evidence.claim_scope or "unknown",
        }
        for dim in ("taxon_id", "domain_code", "tissue_label", "cell_type_label", "life_stage", "study_population", "intervention_category", "study_design"):
            if values[dim] != "unknown":
                global_dimensions[dim].add(values[dim])
        mechanism_values = sorted(set(evidence.mechanism_codes or [])) or ["unknown"]
        if "mechanism_code" in payload.group_by:
            group_mechanisms = mechanism_values
        else:
            group_mechanisms = ["not_grouped"]
        for mech in group_mechanisms:
            expanded = dict(values)
            expanded["mechanism_code"] = mech
            key = tuple(expanded.get(d, "unknown") for d in payload.group_by)
            group = groups.setdefault(key, {
                "dimensions": {d: expanded.get(d, "unknown") for d in payload.group_by},
                "context_record_count": 0, "evidence_ids": set(),
                "review_support_evidence_ids": set(), "review_contradiction_evidence_ids": set(),
                "review_uncertain_evidence_ids": set(), "unreviewed_evidence_ids": set(),
                "sample_sizes_reported": [], "age_ranges_by_unit": defaultdict(list),
                "time_ranges_by_unit": defaultdict(list), "study_period_start_years": [],
                "study_period_end_years": [],
            })
            group["context_record_count"] += 1
            group["evidence_ids"].add(evidence.evidence_id)
            review = latest_reviews.get(evidence.evidence_id)
            if not review or review.review_status != "accepted":
                group["unreviewed_evidence_ids"].add(evidence.evidence_id)
            elif review.review_decision == "supports":
                group["review_support_evidence_ids"].add(evidence.evidence_id)
            elif review.review_decision == "contradicts":
                group["review_contradiction_evidence_ids"].add(evidence.evidence_id)
            else:
                group["review_uncertain_evidence_ids"].add(evidence.evidence_id)
            if context.sample_size is not None:
                group["sample_sizes_reported"].append(context.sample_size)
            if context.age_min is not None or context.age_max is not None:
                group["age_ranges_by_unit"][context.age_unit].append([context.age_min, context.age_max])
            if context.time_from_baseline is not None:
                group["time_ranges_by_unit"][context.time_unit].append(context.time_from_baseline)
            if context.study_period_start_year is not None:
                group["study_period_start_years"].append(context.study_period_start_year)
            if context.study_period_end_year is not None:
                group["study_period_end_years"].append(context.study_period_end_year)

    serialized_groups = []
    for key in sorted(groups):
        group = groups[key]
        sample_sizes = group.pop("sample_sizes_reported")
        group["latest_review_support_count"] = len(group.pop("review_support_evidence_ids"))
        group["latest_review_contradiction_count"] = len(group.pop("review_contradiction_evidence_ids"))
        group["latest_review_uncertain_count"] = len(group.pop("review_uncertain_evidence_ids"))
        group["unreviewed_evidence_count"] = len(group.pop("unreviewed_evidence_ids"))
        age_ranges = group.pop("age_ranges_by_unit")
        time_ranges = group.pop("time_ranges_by_unit")
        starts = group.pop("study_period_start_years")
        ends = group.pop("study_period_end_years")
        group["evidence_ids"] = sorted(group["evidence_ids"])
        group["distinct_evidence_count"] = len(group["evidence_ids"])
        group["sample_size_range_not_summed"] = {
            "minimum": min(sample_sizes) if sample_sizes else None,
            "maximum": max(sample_sizes) if sample_sizes else None,
            "reported_context_count": len(sample_sizes),
            "interpretation": "Sample sizes are not summed because contexts may overlap or reuse participants/samples.",
        }
        group["age_ranges_by_unit"] = {k: {"minimum": min((x[0] for x in v if x[0] is not None), default=None),
            "maximum": max((x[1] for x in v if x[1] is not None), default=None)} for k, v in sorted(age_ranges.items())}
        group["time_from_baseline_ranges_by_unit"] = {k: {"minimum": min(v), "maximum": max(v)} for k, v in sorted(time_ranges.items())}
        group["study_period_year_range"] = {"start_year": min(starts) if starts else None, "end_year": max(ends) if ends else None}
        taxon_value = group["dimensions"].get("taxon_id")
        group["taxon_scientific_names"] = [taxon_names[taxon_value]] if taxon_value in taxon_names else []
        if "domain_code" in group["dimensions"]:
            group["domain_name"] = domain_names.get(group["dimensions"]["domain_code"])
        serialized_groups.append(group)

    temporal_series = []
    ordered_timepoint_sequences = []
    for evidence_id, contexts in sorted(evidence_contexts.items()):
        # A sequence is grouped by stable biological identity/context dimensions;
        # life stage and age may change as the study progresses.
        stable_groups: dict[tuple[Any, ...], list[BiologicalEvidenceContext]] = defaultdict(list)
        for context in contexts:
            signature = (context.taxon_id, context.domain_code, context.tissue_label,
                         context.cell_type_label, context.study_population,
                         context.temporal_design, context.intervention_category, context.time_unit)
            stable_groups[signature].append(context)
        for signature, group_contexts in stable_groups.items():
            ordered = sorted((x for x in group_contexts if x.timepoint_order is not None),
                             key=lambda x: (x.timepoint_order, x.context_id))
            distinct_orders = {x.timepoint_order for x in ordered}
            if len(distinct_orders) >= 2:
                sequence = {
                    "evidence_id": evidence_id,
                    "temporal_design": group_contexts[0].temporal_design,
                    "stable_context": {"taxon_id": signature[0], "domain_code": signature[1],
                        "tissue_label": signature[2], "cell_type_label": signature[3],
                        "study_population": signature[4], "temporal_design": signature[5],
                        "intervention_category": signature[6], "time_unit": signature[7]},
                    "timepoints": [{"timepoint_order": x.timepoint_order, "timepoint_label": x.timepoint_label,
                        "time_from_baseline": x.time_from_baseline, "time_unit": x.time_unit,
                        "life_stage": x.life_stage, "age_min": x.age_min, "age_max": x.age_max,
                        "age_unit": x.age_unit, "context_digest": x.context_digest} for x in ordered],
                    "interpretation": "Ordered aggregate context records only; no trajectory, direction of change or causal effect is inferred.",
                }
                ordered_timepoint_sequences.append(sequence)
                if group_contexts[0].temporal_design == "longitudinal":
                    temporal_series.append(sequence)

    all_context_evidence_ids = set(db.scalars(select(BiologicalEvidenceContext.evidence_id)).all())
    total_evidence_count = db.scalar(select(func.count()).select_from(BiologicalNetworkEvidence)) or 0
    variation = {k: len(v) for k, v in sorted(global_dimensions.items()) if len(v) > 1}
    return {
        "report_format": "medusa-temporal-context-stratification/1",
        "status": "insufficient_data" if not filtered else "warning" if query_limit_reached or variation or any(
            g["unreviewed_evidence_count"] or g["latest_review_contradiction_count"] or g["latest_review_uncertain_count"]
            for g in serialized_groups
        ) else "descriptive",
        "filters": payload.model_dump(),
        "summary": {
            "context_record_count": len(filtered),
            "query_record_limit": payload.limit,
            "query_limit_reached": query_limit_reached,
            "scope_may_be_truncated": query_limit_reached,
            "distinct_evidence_count": len(evidence_contexts),
            "distinct_strata_count": len(serialized_groups),
            "longitudinal_evidence_series_count": len(temporal_series),
            "ordered_timepoint_sequence_count": len(ordered_timepoint_sequences),
            "total_registered_evidence_count": total_evidence_count,
            "registered_evidence_without_any_context_count": max(0, total_evidence_count - len(all_context_evidence_ids)),
            "context_dimension_variation": variation,
        },
        "strata": serialized_groups,
        "longitudinal_series": temporal_series,
        "ordered_timepoint_sequences": ordered_timepoint_sequences,
        "interpretation_limits": [
            "This is descriptive stratification, not a meta-analysis or statistical heterogeneity estimate.",
            "Evidence from different taxa, tissues, cell types, life stages or study designs must not be pooled automatically.",
            "Sample sizes are not summed because context records may overlap or reuse study participants or samples.",
            "Only contexts explicitly labelled longitudinal and sharing stable taxon/tissue/cell/system/intervention dimensions are counted as a longitudinal series.",
            "Repeated cross-sectional and unknown temporal designs may show ordered timepoint sequences but are not counted as longitudinal follow-up.",
            "Temporal ordering does not infer a trajectory, biological ageing rate, causal effect or intervention response.",
            "Only aggregate study context is accepted; this registry is not designed for participant-level or identifiable data.",
            "No clinical, diagnostic, prognostic or treatment use is supported.",
        ],
        "pooling_performed": False,
        "statistical_heterogeneity_estimated": False,
        "causality_inferred": False,
    }


@app.post("/biological-network/evidence/{evidence_id}/contexts", status_code=201, tags=["biological-network", "temporal-context"])
def create_biological_evidence_context(
    evidence_id: str, payload: BiologicalEvidenceContextCreate,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    evidence = db.get(BiologicalNetworkEvidence, evidence_id)
    if evidence is None:
        raise HTTPException(404, "Evidence item not found")
    if db.get(BiologicalEvidenceContext, payload.context_id):
        raise HTTPException(409, "Context ID already exists")
    if payload.taxon_id and db.get(BiologicalTaxon, payload.taxon_id) is None:
        raise HTTPException(422, "taxon_id is not registered in the local taxonomy")
    if payload.domain_code and db.get(BiologicalDomainModel, payload.domain_code) is None:
        raise HTTPException(422, "domain_code is not registered in the Organ Atlas")
    if payload.domain_code and evidence.domain_codes and payload.domain_code not in evidence.domain_codes:
        raise HTTPException(422, "domain_code conflicts with the evidence domain annotation")
    if payload.taxon_id and evidence.study_context and evidence.study_context.get("taxon_id") and evidence.study_context["taxon_id"] != payload.taxon_id:
        raise HTTPException(422, "taxon_id conflicts with the evidence study_context")
    data = payload.model_dump()
    data.pop("context_id")
    digest_payload = {"evidence_id": evidence_id, **data}
    digest = sha256_hex(canonical_json(digest_payload))
    row = BiologicalEvidenceContext(
        context_id=payload.context_id, evidence_id=evidence_id, **data,
        context_digest=digest, created_by=actor.username,
    )
    db.add(row)
    try:
        add_audit(db, action="biological_network.evidence_context_created",
            resource_type="biological_evidence_context", resource_id=row.context_id,
            reason="Aggregate temporal and biological context attached to evidence",
            actor_id=actor.username, details={"evidence_id": evidence_id, "context_digest": digest})
        db.commit(); db.refresh(row)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Duplicate context content or invalid context reference")
    return _evidence_context_payload(row, db)


@app.get("/biological-network/evidence/{evidence_id}/contexts", tags=["biological-network", "temporal-context"])
def list_biological_evidence_contexts(
    evidence_id: str, limit: int = Query(default=500, ge=1, le=2000),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    if db.get(BiologicalNetworkEvidence, evidence_id) is None:
        raise HTTPException(404, "Evidence item not found")
    rows = db.scalars(select(BiologicalEvidenceContext).where(
        BiologicalEvidenceContext.evidence_id == evidence_id).order_by(
        BiologicalEvidenceContext.timepoint_order, BiologicalEvidenceContext.context_id).limit(limit)).all()
    return {"evidence_id": evidence_id, "contexts": [_evidence_context_payload(x, db) for x in rows], "count": len(rows), "limit": limit, "limit_reached": len(rows) >= limit,
            "interpretation": "Contexts describe aggregate study strata and do not represent individual participants."}


@app.post("/biological-network/contextual-evidence/stratify", tags=["biological-network", "temporal-context"])
def stratify_contextual_evidence(
    payload: BiologicalContextStratificationCreate, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    return _context_stratification_report(db, payload)


@app.post("/biological-network/contextual-evidence/assessments", status_code=201, tags=["biological-network", "temporal-context"])
def create_context_stratification_assessment(
    payload: BiologicalContextStratificationCreate, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("curator", "admin")),
):
    report = _context_stratification_report(db, payload)
    assessment_id = new_id("CTX-STRAT")
    digest = sha256_hex(canonical_json(report))
    row = BiologicalContextStratificationAssessment(
        assessment_id=assessment_id, status=report["status"], filters_json=payload.model_dump(),
        report_json=report, report_digest=digest, created_by=actor.username,
    )
    db.add(row)
    add_audit(db, action="biological_network.context_stratification_assessed",
        resource_type="biological_context_stratification_assessment", resource_id=assessment_id,
        reason="Immutable temporal/contextual evidence stratification assessment created",
        actor_id=actor.username, details={"status": report["status"], "report_digest": digest})
    db.commit(); db.refresh(row)
    return {"assessment_id": row.assessment_id, "status": row.status,
        "report_digest": row.report_digest, "report_digest_valid": True,
        "report": row.report_json, "created_by": row.created_by, "created_at": _iso(row.created_at),
        "immutable": True}


@app.get("/biological-network/contextual-evidence/assessments/{assessment_id}", tags=["biological-network", "temporal-context"])
def get_context_stratification_assessment(
    assessment_id: str, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    row = db.get(BiologicalContextStratificationAssessment, assessment_id)
    if row is None:
        raise HTTPException(404, "Context stratification assessment not found")
    valid = sha256_hex(canonical_json(row.report_json)) == row.report_digest
    return {"assessment_id": row.assessment_id, "status": row.status,
        "report_digest": row.report_digest, "report_digest_valid": valid,
        "filters": row.filters_json, "report": row.report_json,
        "created_by": row.created_by, "created_at": _iso(row.created_at), "immutable": True}


# ---- V4.14.0: ontology cross-references, cohort flow and comparability ----

def _latest_context_mapping_reviews(db: Session) -> dict[str, BiologicalContextOntologyMappingReview]:
    rows = db.scalars(select(BiologicalContextOntologyMappingReview).order_by(
        BiologicalContextOntologyMappingReview.created_at,
        BiologicalContextOntologyMappingReview.review_id)).all()
    latest: dict[str, BiologicalContextOntologyMappingReview] = {}
    for row in rows:
        latest[row.mapping_id] = row
    return latest


def _context_mapping_payload(row: BiologicalContextOntologyMapping, latest_review=None) -> dict[str, Any]:
    mapping_content = {
        "mapping_id": row.mapping_id, "mapping_kind": row.mapping_kind, "source_namespace": row.source_namespace,
        "source_identifier": row.source_identifier, "source_label": row.source_label,
        "target_namespace": row.target_namespace, "target_identifier": row.target_identifier,
        "target_label": row.target_label, "mapping_relation": row.mapping_relation,
        "taxon_id": row.taxon_id, "source_reference": row.source_reference,
    }
    digest_valid = sha256_hex(canonical_json(mapping_content)) == row.mapping_digest
    return {
        "mapping_id": row.mapping_id, "mapping_kind": row.mapping_kind,
        "source": {"namespace": row.source_namespace, "identifier": row.source_identifier, "label": row.source_label},
        "target": {"namespace": row.target_namespace, "identifier": row.target_identifier, "label": row.target_label},
        "mapping_relation": row.mapping_relation, "taxon_id": row.taxon_id,
        "source_reference": row.source_reference, "mapping_digest": row.mapping_digest,
        "mapping_digest_valid": digest_valid,
        "review_status": latest_review.decision if latest_review else "pending",
        "latest_review_id": latest_review.review_id if latest_review else None,
        "created_by": row.created_by, "created_at": _iso(row.created_at),
        "note": "Mapping is a curated cross-reference assertion, not proof of ontology equivalence or biological identity.",
    }


def _accepted_context_mapping_index(db: Session) -> dict[tuple[str, str, str, str | None], tuple[str, str, str]]:
    mappings = db.scalars(select(BiologicalContextOntologyMapping)).all()
    reviews = _latest_context_mapping_reviews(db)
    result = {}
    for mapping in mappings:
        review = reviews.get(mapping.mapping_id)
        content = {
            "mapping_id": mapping.mapping_id, "mapping_kind": mapping.mapping_kind, "source_namespace": mapping.source_namespace,
            "source_identifier": mapping.source_identifier, "source_label": mapping.source_label,
            "target_namespace": mapping.target_namespace, "target_identifier": mapping.target_identifier,
            "target_label": mapping.target_label, "mapping_relation": mapping.mapping_relation,
            "taxon_id": mapping.taxon_id, "source_reference": mapping.source_reference,
        }
        digest_valid = sha256_hex(canonical_json(content)) == mapping.mapping_digest
        if review and review.decision == "accepted" and digest_valid:
            result[(mapping.mapping_kind, mapping.source_namespace, mapping.source_identifier, mapping.taxon_id)] = (
                mapping.target_namespace, mapping.target_identifier, mapping.mapping_relation
            )
    return result


def _ontology_value(kind: str, identifier: str | None, label: str | None,
                    taxon_id: str | None, index) -> dict[str, Any]:
    if identifier:
        if kind == "life_stage" and ":" not in identifier:
            namespace, local_id = "MEDUSA_LIFE_STAGE", identifier
        elif ":" in identifier:
            namespace, local_id = identifier.split(":", 1)
        else:
            namespace, local_id = "UNSPECIFIED", identifier
        mapped = index.get((kind, namespace, local_id, taxon_id)) or index.get((kind, namespace, local_id, None))
        if mapped:
            return {"namespace": mapped[0], "identifier": mapped[1], "relation": mapped[2], "mapping_applied": True}
        return {"namespace": namespace, "identifier": local_id, "relation": "source_identifier", "mapping_applied": False}
    if label:
        return {"label_normalized": " ".join(label.casefold().split()), "relation": "lexical_only", "mapping_applied": False}
    return {"missing": True}


def _age_range_years(ctx: BiologicalEvidenceContext) -> tuple[float, float] | None:
    if ctx.age_min is None and ctx.age_max is None:
        return None
    factors = {"day": 1 / 365.2425, "week": 7 / 365.2425,
               "month": 30.436875 / 365.2425, "year": 1.0}
    factor = factors.get(ctx.age_unit)
    if factor is None:
        return None
    low = (ctx.age_min if ctx.age_min is not None else ctx.age_max) * factor
    high = (ctx.age_max if ctx.age_max is not None else ctx.age_min) * factor
    return float(low), float(high)


def _compare_context_pair(a: BiologicalEvidenceContext, b: BiologicalEvidenceContext, index) -> dict[str, Any]:
    dimensions: dict[str, Any] = {}
    warnings: list[str] = []
    hard_conflicts: list[str] = []
    partial_reasons: list[str] = []

    # Taxon differences are explicitly cross-species comparisons, not a direct equivalence.
    if a.taxon_id and b.taxon_id:
        if a.taxon_id == b.taxon_id:
            dimensions["taxon"] = "same_taxon"
        else:
            dimensions["taxon"] = "different_taxa"
            partial_reasons.append("cross_species_requires_species_specific_validation")
            warnings.append("Different taxa are not treated as biologically equivalent; orthology or physiological comparability was not inferred.")
    else:
        dimensions["taxon"] = "unknown"
        partial_reasons.append("taxon_missing")

    for kind, id_field, label_field in (
        ("tissue", "tissue_ontology_id", "tissue_label"),
        ("cell_type", "cell_type_ontology_id", "cell_type_label"),
    ):
        va = _ontology_value(kind, getattr(a, id_field), getattr(a, label_field), a.taxon_id, index)
        vb = _ontology_value(kind, getattr(b, id_field), getattr(b, label_field), b.taxon_id, index)
        if va.get("missing") or vb.get("missing"):
            dimensions[kind] = "unknown"
            partial_reasons.append(f"{kind}_missing")
        elif va.get("namespace") and vb.get("namespace") and (va["namespace"], va["identifier"]) == (vb["namespace"], vb["identifier"]):
            dimensions[kind] = "mapped_or_identifier_match"
            if (va.get("mapping_applied") and va.get("relation") != "exact") or (vb.get("mapping_applied") and vb.get("relation") != "exact"):
                partial_reasons.append(f"{kind}_mapping_not_exact")
        elif va.get("label_normalized") and va.get("label_normalized") == vb.get("label_normalized"):
            dimensions[kind] = "lexical_match_only"
            partial_reasons.append(f"{kind}_only_lexically_matched")
            warnings.append(f"{kind} matched by label only; no ontology equivalence was established.")
        else:
            dimensions[kind] = "different_terms"
            hard_conflicts.append(f"{kind}_terms_differ_without_accepted_cross_reference")

    if a.life_stage == "unknown" or b.life_stage == "unknown":
        dimensions["life_stage"] = "unknown"
        partial_reasons.append("life_stage_missing")
    elif a.life_stage == b.life_stage and a.taxon_id == b.taxon_id:
        dimensions["life_stage"] = "same_declared_stage"
    else:
        # Life-stage labels are species-dependent. An accepted taxon-specific mapping may align them.
        la = _ontology_value("life_stage", a.life_stage, a.life_stage, a.taxon_id, index)
        lb = _ontology_value("life_stage", b.life_stage, b.life_stage, b.taxon_id, index)
        if la.get("namespace") and lb.get("namespace") and (la["namespace"], la["identifier"]) == (lb["namespace"], lb["identifier"]) and a.taxon_id == b.taxon_id:
            dimensions["life_stage"] = "accepted_taxon_specific_mapping"
        else:
            dimensions["life_stage"] = "different_or_species_specific_stages"
            partial_reasons.append("life_stage_differs_or_requires_species_specific_interpretation")

    age_a, age_b = _age_range_years(a), _age_range_years(b)
    if age_a and age_b:
        overlap_end = min(age_a[1], age_b[1])
        overlap_start = max(age_a[0], age_b[0])
        if overlap_end >= overlap_start:
            dimensions["age_range"] = "overlapping_approximate_year_ranges"
        else:
            dimensions["age_range"] = "non_overlapping_approximate_year_ranges"
            partial_reasons.append("age_ranges_do_not_overlap")
    else:
        dimensions["age_range"] = "unknown_or_incomparable_units"
        partial_reasons.append("age_range_missing_or_unit_unknown")

    for field, label in (("study_population", "study_population"),
                         ("temporal_design", "temporal_design"),
                         ("intervention_category", "intervention_category")):
        x, y = getattr(a, field), getattr(b, field)
        if x == "unknown" or y == "unknown":
            dimensions[label] = "unknown"
            partial_reasons.append(f"{label}_unknown")
        elif x == y:
            dimensions[label] = "same"
        else:
            dimensions[label] = "different"
            partial_reasons.append(f"{label}_differs")

    if hard_conflicts:
        status = "contextually_not_comparable"
    elif partial_reasons:
        status = "partially_contextually_comparable"
    else:
        status = "contextually_comparable"
    return {"status": status, "dimensions": dimensions,
            "hard_conflicts": hard_conflicts, "partial_reasons": sorted(set(partial_reasons)),
            "warnings": warnings,
            "context_ids": [a.context_id, b.context_id],
            "interpretation": "Context comparison only; no equivalence, pooling, meta-analysis or causal inference is established."}


def _cohort_flow_payload(row: BiologicalCohortFlowRecord) -> dict[str, Any]:
    digest_content = {
        "evidence_id": row.evidence_id, "cohort_code": row.cohort_code,
        "temporal_design": row.temporal_design, "screened_n": row.screened_n,
        "eligible_n": row.eligible_n, "enrolled_n": row.enrolled_n, "baseline_n": row.baseline_n,
        "followed_up_n": row.followed_up_n, "completed_n": row.completed_n,
        "analyzed_n": row.analyzed_n, "missingness_by_variable": row.missingness_by_variable,
        "missingness_mechanism": row.missingness_mechanism,
        "missingness_basis": row.missingness_basis, "denominator_notes": row.denominator_notes,
    }
    digest_valid = sha256_hex(canonical_json(digest_content)) == row.flow_digest
    attrition = None
    if row.baseline_n is not None and row.baseline_n > 0 and row.completed_n is not None:
        attrition = round((row.baseline_n - row.completed_n) / row.baseline_n * 100, 4)
    stage_names = ["screened_n", "eligible_n", "enrolled_n", "baseline_n", "followed_up_n", "completed_n", "analyzed_n"]
    stage_labels = ["screened_to_eligible", "eligible_to_enrolled", "enrolled_to_baseline",
                    "baseline_to_followed_up", "followed_up_to_completed", "completed_to_analyzed"]
    stage_counts = [getattr(row, name) for name in stage_names]
    stage_attrition = []
    for index, label in enumerate(stage_labels):
        previous, current = stage_counts[index], stage_counts[index + 1]
        stage_attrition.append({"transition": label, "from_n": previous, "to_n": current,
            "attrition_percent": round((previous - current) / previous * 100, 4)
                if previous is not None and previous > 0 and current is not None else None,
            "reported": previous is not None and current is not None})
    missingness = {}
    for variable, details in (row.missingness_by_variable or {}).items():
        denominator = details.get("denominator")
        missing = details.get("missing_count")
        missingness[variable] = {**details, "missing_percent": round(missing / denominator * 100, 4) if denominator else None}
    return {"flow_id": row.flow_id, "evidence_id": row.evidence_id, "cohort_code": row.cohort_code,
            "temporal_design": row.temporal_design, "screened_n": row.screened_n,
            "eligible_n": row.eligible_n, "enrolled_n": row.enrolled_n, "baseline_n": row.baseline_n,
            "followed_up_n": row.followed_up_n, "completed_n": row.completed_n, "analyzed_n": row.analyzed_n,
            "baseline_to_completed_attrition_percent": attrition,
            "stage_counts": dict(zip(stage_names, stage_counts)),
            "stage_attrition": stage_attrition,
            "missingness_by_variable": missingness,
            "missingness_mechanism": row.missingness_mechanism,
            "missingness_mechanism_is_reported_or_suspected_not_inferred": True,
            "missingness_basis": row.missingness_basis, "denominator_notes": row.denominator_notes,
            "flow_digest": row.flow_digest, "flow_digest_valid": digest_valid,
            "created_by": row.created_by, "created_at": _iso(row.created_at)}


@app.post("/biological-network/context-ontology-mappings", status_code=201, tags=["biological-network", "ontology-mapping"])
def create_context_ontology_mapping(
    payload: BiologicalContextOntologyMappingCreate, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    if db.get(BiologicalContextOntologyMapping, payload.mapping_id):
        raise HTTPException(409, "Mapping ID already exists")
    if payload.taxon_id and db.get(BiologicalTaxon, payload.taxon_id) is None:
        raise HTTPException(422, "taxon_id is not registered in the local taxonomy")
    data = payload.model_dump()
    digest = sha256_hex(canonical_json(data))
    row = BiologicalContextOntologyMapping(**data, mapping_digest=digest, created_by=actor.username)
    db.add(row)
    try:
        add_audit(db, action="biological_network.context_ontology_mapping_created",
                  resource_type="biological_context_ontology_mapping", resource_id=row.mapping_id,
                  reason="Curated context ontology cross-reference candidate created",
                  actor_id=actor.username, details={"mapping_digest": digest, "mapping_kind": row.mapping_kind})
        db.commit(); db.refresh(row)
    except IntegrityError:
        db.rollback(); raise HTTPException(409, "Duplicate mapping or invalid taxonomy reference")
    return _context_mapping_payload(row)


@app.get("/biological-network/context-ontology-mappings", tags=["biological-network", "ontology-mapping"])
def list_context_ontology_mappings(
    mapping_kind: str | None = Query(default=None, pattern="^(tissue|cell_type|life_stage)$"),
    limit: int = Query(default=500, ge=1, le=2000),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    stmt = select(BiologicalContextOntologyMapping)
    if mapping_kind:
        stmt = stmt.where(BiologicalContextOntologyMapping.mapping_kind == mapping_kind)
    rows = db.scalars(stmt.order_by(BiologicalContextOntologyMapping.created_at.desc()).limit(limit)).all()
    reviews = _latest_context_mapping_reviews(db)
    return {"mappings": [_context_mapping_payload(row, reviews.get(row.mapping_id)) for row in rows],
            "count": len(rows), "limit": limit}


@app.post("/biological-network/context-ontology-mappings/{mapping_id}/reviews", status_code=201, tags=["biological-network", "ontology-mapping"])
def review_context_ontology_mapping(
    mapping_id: str, payload: BiologicalContextOntologyMappingReviewCreate,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("curator", "admin")),
):
    mapping = db.get(BiologicalContextOntologyMapping, mapping_id)
    if mapping is None:
        raise HTTPException(404, "Ontology mapping not found")
    if mapping.created_by == actor.username:
        raise HTTPException(409, "Mapping authors cannot review their own mapping")
    row = BiologicalContextOntologyMappingReview(
        review_id=new_id("CTX-MAP-REV"), mapping_id=mapping_id,
        decision=payload.decision, notes=payload.notes, reviewer_id=actor.username,
    )
    db.add(row)
    add_audit(db, action="biological_network.context_ontology_mapping_reviewed",
              resource_type="biological_context_ontology_mapping", resource_id=mapping_id,
              reason="Independent ontology mapping review recorded", actor_id=actor.username,
              details={"review_id": row.review_id, "decision": row.decision})
    db.commit(); db.refresh(row)
    return {"review_id": row.review_id, "mapping_id": mapping_id, "decision": row.decision,
            "reviewer_id": row.reviewer_id, "created_at": _iso(row.created_at), "immutable": True}


@app.post("/biological-network/evidence/{evidence_id}/cohort-flow", status_code=201, tags=["biological-network", "cohort-quality"])
def create_cohort_flow_record(
    evidence_id: str, payload: BiologicalCohortFlowCreate,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    if db.get(BiologicalNetworkEvidence, evidence_id) is None:
        raise HTTPException(404, "Evidence item not found")
    if db.get(BiologicalCohortFlowRecord, payload.flow_id):
        raise HTTPException(409, "Flow ID already exists")
    data = payload.model_dump()
    flow_id = data.pop("flow_id")
    for variable, item in list(data["missingness_by_variable"].items()):
        data["missingness_by_variable"][variable] = item.model_dump() if hasattr(item, "model_dump") else item
    digest_data = {"evidence_id": evidence_id, **data}
    digest = sha256_hex(canonical_json(digest_data))
    row = BiologicalCohortFlowRecord(flow_id=flow_id, evidence_id=evidence_id,
        **data, flow_digest=digest, created_by=actor.username)
    db.add(row)
    try:
        add_audit(db, action="biological_network.cohort_flow_created", resource_type="biological_cohort_flow",
                  resource_id=flow_id, reason="Aggregate cohort flow and missingness recorded",
                  actor_id=actor.username, details={"evidence_id": evidence_id, "flow_digest": digest})
        db.commit(); db.refresh(row)
    except IntegrityError:
        db.rollback(); raise HTTPException(409, "Duplicate cohort flow or invalid evidence reference")
    return _cohort_flow_payload(row)


@app.get("/biological-network/evidence/{evidence_id}/cohort-flow", tags=["biological-network", "cohort-quality"])
def list_cohort_flow_records(
    evidence_id: str, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    if db.get(BiologicalNetworkEvidence, evidence_id) is None:
        raise HTTPException(404, "Evidence item not found")
    rows = db.scalars(select(BiologicalCohortFlowRecord).where(
        BiologicalCohortFlowRecord.evidence_id == evidence_id).order_by(BiologicalCohortFlowRecord.created_at)).all()
    return {"evidence_id": evidence_id, "flows": [_cohort_flow_payload(row) for row in rows],
            "count": len(rows), "aggregate_only": True}


def _build_cohort_comparability_report(db: Session, payload: BiologicalCohortComparabilityCreate) -> dict[str, Any]:
    evidence_rows = {row.evidence_id: row for row in db.scalars(select(BiologicalNetworkEvidence).where(
        BiologicalNetworkEvidence.evidence_id.in_(payload.evidence_ids))).all()}
    missing_evidence = sorted(set(payload.evidence_ids) - set(evidence_rows))
    if missing_evidence:
        raise HTTPException(404, {"message": "Evidence not found", "evidence_ids": missing_evidence})
    total_context_count = db.scalar(select(func.count()).select_from(BiologicalEvidenceContext).where(
        BiologicalEvidenceContext.evidence_id.in_(payload.evidence_ids))) or 0
    contexts = db.scalars(select(BiologicalEvidenceContext).where(
        BiologicalEvidenceContext.evidence_id.in_(payload.evidence_ids)).order_by(
        BiologicalEvidenceContext.evidence_id, BiologicalEvidenceContext.context_id).limit(500)).all()
    context_query_truncated = total_context_count > len(contexts)
    by_evidence: dict[str, list[BiologicalEvidenceContext]] = defaultdict(list)
    for ctx in contexts:
        by_evidence[ctx.evidence_id].append(ctx)
    index = _accepted_context_mapping_index(db)
    comparisons = []
    overall_statuses = []
    for i, left_id in enumerate(payload.evidence_ids):
        for right_id in payload.evidence_ids[i + 1:]:
            left_contexts, right_contexts = by_evidence.get(left_id, []), by_evidence.get(right_id, [])
            context_pair_limit_reached = len(left_contexts) > 10 or len(right_contexts) > 10
            flow_limit_reached = False
            left_flows, right_flows = [], []
            if not left_contexts or not right_contexts:
                pair_status = "insufficient_context"
                pairings = []
            else:
                pairings = [_compare_context_pair(a, b, index)
                            for a in left_contexts[:10] for b in right_contexts[:10]]
                statuses = {x["status"] for x in pairings}
                if statuses == {"contextually_comparable"}:
                    pair_status = "contextually_comparable"
                elif statuses == {"contextually_not_comparable"}:
                    pair_status = "contextually_not_comparable"
                elif "contextually_not_comparable" in statuses:
                    pair_status = "partially_contextually_comparable"
                elif "partially_contextually_comparable" in statuses:
                    pair_status = "partially_contextually_comparable"
                else:
                    pair_status = "insufficient_context"
                if context_pair_limit_reached and pair_status != "insufficient_context":
                    pair_status = "partially_contextually_comparable"
            flow_payloads = []
            flow_comparisons = []
            if payload.include_cohort_flow:
                left_flows = db.scalars(select(BiologicalCohortFlowRecord).where(
                    BiologicalCohortFlowRecord.evidence_id == left_id).order_by(
                    BiologicalCohortFlowRecord.cohort_code).limit(10)).all()
                right_flows = db.scalars(select(BiologicalCohortFlowRecord).where(
                    BiologicalCohortFlowRecord.evidence_id == right_id).order_by(
                    BiologicalCohortFlowRecord.cohort_code).limit(10)).all()
                flow_limit_reached = len(left_flows) >= 10 or len(right_flows) >= 10
                flow_payloads = [_cohort_flow_payload(flow) for flow in [*left_flows, *right_flows]]
                for left_flow in left_flows:
                    for right_flow in right_flows:
                        left_summary, right_summary = _cohort_flow_payload(left_flow), _cohort_flow_payload(right_flow)
                        left_attrition = left_summary["baseline_to_completed_attrition_percent"]
                        right_attrition = right_summary["baseline_to_completed_attrition_percent"]
                        shared_variables = sorted(set(left_summary["missingness_by_variable"]) & set(right_summary["missingness_by_variable"]))
                        missingness_diffs = {}
                        for variable in shared_variables:
                            left_rate = left_summary["missingness_by_variable"][variable]["missing_percent"]
                            right_rate = right_summary["missingness_by_variable"][variable]["missing_percent"]
                            missingness_diffs[variable] = {
                                "left_missing_percent": left_rate, "right_missing_percent": right_rate,
                                "difference_percentage_points": round(left_rate - right_rate, 4)
                                    if left_rate is not None and right_rate is not None else None,
                            }
                        flow_comparisons.append({
                            "flow_ids": [left_flow.flow_id, right_flow.flow_id],
                            "baseline_to_completed_attrition_difference_percentage_points":
                                round(left_attrition - right_attrition, 4)
                                if left_attrition is not None and right_attrition is not None else None,
                            "missingness_variable_comparisons": missingness_diffs,
                            "missingness_mechanisms": [left_flow.missingness_mechanism, right_flow.missingness_mechanism],
                            "interpretation": "Descriptive differences only; no missingness mechanism is inferred and no cohort weights are applied.",
                        })
            left_evidence, right_evidence = evidence_rows[left_id], evidence_rows[right_id]
            study_design_same = left_evidence.study_design == right_evidence.study_design
            claim_scope_same = left_evidence.claim_scope == right_evidence.claim_scope
            evidence_class_same = left_evidence.evidence_class == right_evidence.evidence_class
            study_dimensions = {
                "study_design": "same" if study_design_same else "different",
                "claim_scope": "same" if claim_scope_same else "different",
                "evidence_class": "same" if evidence_class_same else "different",
            }
            if pair_status == "contextually_comparable" and not (study_design_same and claim_scope_same and evidence_class_same):
                pair_status = "partially_contextually_comparable"
            comparisons.append({"evidence_ids": [left_id, right_id], "status": pair_status,
                                "study_level_dimensions": study_dimensions,
                                "context_pair_count": len(pairings), "context_comparisons": pairings,
                                "context_pair_limit_reached": context_pair_limit_reached,
                                "cohort_flow_summaries": flow_payloads,
                                "cohort_flow_comparisons": flow_comparisons,
                                "cohort_flow_comparison_limit_reached": flow_limit_reached,
                                "pooling_allowed": False})
            overall_statuses.append(pair_status)
    if not any(by_evidence.values()):
        overall = "insufficient_context"
    elif "contextually_not_comparable" in overall_statuses and len(set(overall_statuses)) == 1:
        overall = "contextually_not_comparable"
    elif "insufficient_context" in overall_statuses:
        overall = "insufficient_context"
    elif any(x in overall_statuses for x in ("contextually_not_comparable", "partially_contextually_comparable")):
        overall = "partially_contextually_comparable"
    else:
        overall = "contextually_comparable"
    scope_may_be_truncated = context_query_truncated or any(
        item.get("context_pair_limit_reached") or item.get("cohort_flow_comparison_limit_reached") for item in comparisons
    )
    if scope_may_be_truncated and overall != "insufficient_context":
        overall = "partially_contextually_comparable"
    return {
        "report_format": "medusa-cohort-context-comparability/1", "status": overall,
        "evidence_profiles": [{"evidence_id": evidence_id,
            "evidence_class": evidence_rows[evidence_id].evidence_class,
            "study_design": evidence_rows[evidence_id].study_design,
            "claim_scope": evidence_rows[evidence_id].claim_scope,
            "context_count": len(by_evidence.get(evidence_id, [])),
            "cohort_flow_count": (db.scalar(select(func.count()).select_from(BiologicalCohortFlowRecord).where(
                BiologicalCohortFlowRecord.evidence_id == evidence_id)) or 0),
            "latest_study_quality_signals": _latest_study_quality_summary(db, evidence_id)} for evidence_id in payload.evidence_ids],
        "pairwise_comparisons": comparisons,
        "method": {"ontology_mappings_used": len(index), "context_pairs_capped_at": "10x10 per evidence pair",
                   "contexts_examined": len(contexts), "contexts_observed_for_selected_evidence": total_context_count,
                   "context_query_cap": 500, "cohort_flow_cap_per_evidence": 10,
                   "context_query_limit_reached": context_query_truncated,
                   "cohort_flow_included": payload.include_cohort_flow},
        "interpretation_limits": [
            "This is descriptive context comparability, not statistical comparability, meta-analysis or evidence grading.",
            "No study sample sizes are pooled, summed or reweighted.",
            "Cross-species comparisons require species-specific validation; accepted ontology cross-references do not establish physiological equivalence.",
            "Ontology mappings are considered only after the latest independent review is accepted.",
            "Label-only matches are lexical hints, not ontology equivalence.",
            "Life-stage terminology is taxon-dependent; unmatched stages remain partially comparable or unresolved.",
            "Attrition and missingness summaries are aggregate author/curator-reported counts; missingness mechanisms are never inferred by this report.",
            "No participant-level or identifiable data are accepted by these endpoints.",
            "The report does not support diagnosis, prognosis, treatment or clinical decisions.",
        ],
        "scope_may_be_truncated": scope_may_be_truncated,
        "pooling_performed": False, "meta_analysis_performed": False,
        "missingness_mechanism_inferred": False, "causality_inferred": False,
    }


@app.post("/biological-network/cohort-comparability/assessments", status_code=201, tags=["biological-network", "cohort-comparability"])
def create_cohort_comparability_assessment(
    payload: BiologicalCohortComparabilityCreate, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("curator", "admin")),
):
    report = _build_cohort_comparability_report(db, payload)
    assessment_id = new_id("COHORT-COMP")
    digest = sha256_hex(canonical_json(report))
    row = BiologicalCohortComparabilityAssessment(assessment_id=assessment_id, status=report["status"],
        evidence_ids_json=payload.evidence_ids, report_json=report, report_digest=digest,
        created_by=actor.username)
    db.add(row)
    add_audit(db, action="biological_network.cohort_comparability_assessed",
        resource_type="biological_cohort_comparability_assessment", resource_id=assessment_id,
        reason="Descriptive cohort context comparability report created",
        actor_id=actor.username, details={"status": report["status"], "report_digest": digest})
    db.commit(); db.refresh(row)
    return {"assessment_id": row.assessment_id, "status": row.status,
            "report_digest": row.report_digest, "report_digest_valid": True,
            "report": row.report_json, "immutable": True}


@app.get("/biological-network/cohort-comparability/assessments/{assessment_id}", tags=["biological-network", "cohort-comparability"])
def get_cohort_comparability_assessment(
    assessment_id: str, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    row = db.get(BiologicalCohortComparabilityAssessment, assessment_id)
    if row is None:
        raise HTTPException(404, "Cohort comparability assessment not found")
    valid = sha256_hex(canonical_json(row.report_json)) == row.report_digest
    return {"assessment_id": row.assessment_id, "status": row.status,
            "report_digest": row.report_digest, "report_digest_valid": valid,
            "report": row.report_json, "created_by": row.created_by,
            "created_at": _iso(row.created_at), "immutable": True}


# ---- V4.14.0: ontology release provenance, denominators and study quality signals ----


def _ontology_release_payload(row: BiologicalOntologyReleaseRecord) -> dict[str, Any]:
    release_content = {
        "release_id": row.release_id, "ontology_code": row.ontology_code,
        "ontology_name": row.ontology_name, "release_version": row.release_version,
        "release_date": row.release_date, "source_uri": row.source_uri,
        "license_reference": row.license_reference,
        "source_content_digest": row.source_content_digest,
    }
    valid = sha256_hex(canonical_json(release_content)) == row.release_digest
    return {**release_content, "release_digest": row.release_digest,
            "release_digest_valid": valid, "retrieved_at": _iso(row.retrieved_at),
            "created_by": row.created_by, "created_at": _iso(row.created_at),
            "immutable": True}


@app.post("/biological-network/ontology-releases", status_code=201, tags=["biological-network", "ontology-provenance"])
def create_ontology_release_record(
    payload: BiologicalOntologyReleaseCreate, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("curator", "admin")),
):
    if db.get(BiologicalOntologyReleaseRecord, payload.release_id):
        raise HTTPException(409, "Ontology release ID already exists")
    data = payload.model_dump()
    digest = sha256_hex(canonical_json(data))
    row = BiologicalOntologyReleaseRecord(**data, release_digest=digest, created_by=actor.username)
    db.add(row)
    try:
        add_audit(db, action="biological_network.ontology_release_registered",
                  resource_type="biological_ontology_release", resource_id=row.release_id,
                  reason="Versioned ontology release provenance recorded", actor_id=actor.username,
                  details={"ontology_code": row.ontology_code, "release_version": row.release_version,
                           "release_digest": digest})
        db.commit(); db.refresh(row)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Ontology release version already registered")
    return _ontology_release_payload(row)


@app.get("/biological-network/ontology-releases", tags=["biological-network", "ontology-provenance"])
def list_ontology_release_records(
    ontology_code: str | None = Query(default=None, max_length=80),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    stmt = select(BiologicalOntologyReleaseRecord)
    if ontology_code:
        stmt = stmt.where(BiologicalOntologyReleaseRecord.ontology_code == ontology_code)
    rows = db.scalars(stmt.order_by(BiologicalOntologyReleaseRecord.ontology_code,
                                    BiologicalOntologyReleaseRecord.created_at)).all()
    return {"releases": [_ontology_release_payload(row) for row in rows], "count": len(rows),
            "interpretation": "Release records document provenance; registration does not independently validate ontology content or license terms."}


@app.post("/biological-network/context-ontology-mappings/{mapping_id}/release-uses", status_code=201, tags=["biological-network", "ontology-provenance"])
def create_context_mapping_release_use(
    mapping_id: str, payload: BiologicalOntologyMappingReleaseUseCreate,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("curator", "admin")),
):
    mapping = db.get(BiologicalContextOntologyMapping, mapping_id)
    release = db.get(BiologicalOntologyReleaseRecord, payload.release_id)
    if mapping is None:
        raise HTTPException(404, "Ontology mapping not found")
    if release is None:
        raise HTTPException(404, "Ontology release not found")
    if not _ontology_release_payload(release)["release_digest_valid"]:
        raise HTTPException(409, "Ontology release digest is invalid")
    latest_review = _latest_context_mapping_reviews(db).get(mapping_id)
    mapping_payload = _context_mapping_payload(mapping, latest_review)
    if not mapping_payload["mapping_digest_valid"]:
        raise HTTPException(409, "Ontology mapping digest is invalid")
    if mapping_payload["review_status"] != "accepted":
        raise HTTPException(409, "Only independently accepted ontology mappings can be bound to a release")
    if mapping.target_namespace.casefold() != release.ontology_code.casefold():
        raise HTTPException(422, "Ontology release code must match the mapping target namespace")
    use_id = new_id("ONTO-USE")
    row = BiologicalContextOntologyReleaseUse(
        use_id=use_id, mapping_id=mapping_id, release_id=release.release_id,
        mapping_digest=mapping.mapping_digest, use_notes=payload.use_notes,
        created_by=actor.username,
    )
    db.add(row)
    try:
        add_audit(db, action="biological_network.context_mapping_release_bound",
                  resource_type="biological_context_ontology_release_use", resource_id=use_id,
                  reason="Accepted context mapping bound to an explicit ontology release",
                  actor_id=actor.username,
                  details={"mapping_id": mapping_id, "release_id": release.release_id,
                           "mapping_digest": mapping.mapping_digest, "release_digest": release.release_digest})
        db.commit(); db.refresh(row)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "This mapping is already bound to the selected ontology release")
    return {"use_id": row.use_id, "mapping_id": mapping_id, "release": _ontology_release_payload(release),
            "mapping_digest": row.mapping_digest, "use_notes": row.use_notes,
            "created_by": row.created_by, "created_at": _iso(row.created_at), "immutable": True}


@app.post("/biological-network/cohort-flow/{flow_id}/stage-details", status_code=201, tags=["biological-network", "cohort-harmonization"])
def create_cohort_stage_detail(
    flow_id: str, payload: BiologicalCohortStageDetailCreate,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    flow = db.get(BiologicalCohortFlowRecord, flow_id)
    if flow is None:
        raise HTTPException(404, "Cohort flow not found")
    flow_payload = _cohort_flow_payload(flow)
    if not flow_payload["flow_digest_valid"]:
        raise HTTPException(409, "Cohort flow digest is invalid")
    if db.get(BiologicalCohortStageDetail, payload.stage_record_id):
        raise HTTPException(409, "Stage record ID already exists")
    standard_counts = {
        "screened": flow.screened_n, "eligible": flow.eligible_n, "enrolled": flow.enrolled_n,
        "baseline": flow.baseline_n, "followed_up": flow.followed_up_n,
        "completed": flow.completed_n, "analyzed": flow.analyzed_n,
    }
    reported = standard_counts.get(payload.stage_code)
    if reported is not None and reported != payload.stage_count:
        raise HTTPException(422, f"stage_count conflicts with the cohort flow's reported {payload.stage_code}_n")
    data = payload.model_dump()
    stage_record_id = data.pop("stage_record_id")
    digest_data = {"flow_id": flow_id, "flow_digest": flow.flow_digest, **data}
    digest = sha256_hex(canonical_json(digest_data))
    row = BiologicalCohortStageDetail(stage_record_id=stage_record_id, flow_id=flow_id,
                                      **data, stage_digest=digest, created_by=actor.username)
    db.add(row)
    try:
        add_audit(db, action="biological_network.cohort_stage_detail_created",
                  resource_type="biological_cohort_stage_detail", resource_id=stage_record_id,
                  reason="Aggregate cohort stage denominator recorded", actor_id=actor.username,
                  details={"flow_id": flow_id, "stage_digest": digest})
        db.commit(); db.refresh(row)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Duplicate cohort stage record or invalid flow reference")
    return _cohort_stage_detail_payload(row, flow)


def _cohort_stage_detail_payload(row: BiologicalCohortStageDetail, flow: BiologicalCohortFlowRecord) -> dict[str, Any]:
    content = {"flow_id": row.flow_id, "flow_digest": flow.flow_digest,
        "stage_code": row.stage_code, "stage_label": row.stage_label, "stage_order": row.stage_order,
        "stage_count": row.stage_count, "denominator": row.denominator,
        "unit_of_analysis": row.unit_of_analysis, "visit_code": row.visit_code,
        "denominator_basis": row.denominator_basis, "source_locator": row.source_locator}
    valid = sha256_hex(canonical_json(content)) == row.stage_digest
    return {"stage_record_id": row.stage_record_id, "flow_id": row.flow_id,
            **{key: content[key] for key in ("stage_code", "stage_label", "stage_order", "stage_count",
                                             "denominator", "unit_of_analysis", "visit_code",
                                             "denominator_basis", "source_locator")},
            "proportion_percent": round(row.stage_count / row.denominator * 100, 4),
            "stage_digest": row.stage_digest, "stage_digest_valid": valid,
            "created_by": row.created_by, "created_at": _iso(row.created_at), "immutable": True}


@app.post("/biological-network/cohort-flow/{flow_id}/visit-missingness", status_code=201, tags=["biological-network", "cohort-harmonization"])
def create_cohort_visit_missingness(
    flow_id: str, payload: BiologicalCohortVisitMissingnessCreate,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    flow = db.get(BiologicalCohortFlowRecord, flow_id)
    if flow is None:
        raise HTTPException(404, "Cohort flow not found")
    if not _cohort_flow_payload(flow)["flow_digest_valid"]:
        raise HTTPException(409, "Cohort flow digest is invalid")
    if db.get(BiologicalCohortVisitMissingness, payload.missingness_id):
        raise HTTPException(409, "Visit missingness ID already exists")
    data = payload.model_dump()
    missingness_id = data.pop("missingness_id")
    digest_data = {"flow_id": flow_id, "flow_digest": flow.flow_digest, **data}
    digest = sha256_hex(canonical_json(digest_data))
    row = BiologicalCohortVisitMissingness(missingness_id=missingness_id, flow_id=flow_id,
                                            **data, record_digest=digest, created_by=actor.username)
    db.add(row)
    try:
        add_audit(db, action="biological_network.cohort_visit_missingness_created",
                  resource_type="biological_cohort_visit_missingness", resource_id=missingness_id,
                  reason="Aggregate visit-level variable missingness recorded", actor_id=actor.username,
                  details={"flow_id": flow_id, "record_digest": digest})
        db.commit(); db.refresh(row)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Duplicate visit/variable missingness or invalid flow reference")
    return _cohort_visit_missingness_payload(row, flow)


def _cohort_visit_missingness_payload(row: BiologicalCohortVisitMissingness, flow: BiologicalCohortFlowRecord) -> dict[str, Any]:
    content = {"flow_id": row.flow_id, "flow_digest": flow.flow_digest,
        "visit_code": row.visit_code, "visit_label": row.visit_label, "visit_order": row.visit_order,
        "time_from_baseline": row.time_from_baseline, "time_unit": row.time_unit,
        "variable_code": row.variable_code, "expected_n": row.expected_n,
        "observed_n": row.observed_n, "missing_n": row.missing_n,
        "not_assessed_n": row.not_assessed_n, "missing_reason": row.missing_reason, "denominator_basis": row.denominator_basis,
        "source_locator": row.source_locator}
    valid = sha256_hex(canonical_json(content)) == row.record_digest
    return {"missingness_id": row.missingness_id, **content,
            "missing_percent": round(row.missing_n / row.expected_n * 100, 4),
            "not_assessed_percent": round(row.not_assessed_n / row.expected_n * 100, 4),
            "record_digest": row.record_digest, "record_digest_valid": valid,
            "created_by": row.created_by, "created_at": _iso(row.created_at), "immutable": True}


@app.get("/biological-network/cohort-flow/{flow_id}/harmonized-report", tags=["biological-network", "cohort-harmonization"])
def get_harmonized_cohort_flow_report(
    flow_id: str, limit: int = Query(default=500, ge=1, le=2000),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    flow = db.get(BiologicalCohortFlowRecord, flow_id)
    if flow is None:
        raise HTTPException(404, "Cohort flow not found")
    stage_rows = db.scalars(select(BiologicalCohortStageDetail).where(
        BiologicalCohortStageDetail.flow_id == flow_id).order_by(
        BiologicalCohortStageDetail.stage_order, BiologicalCohortStageDetail.stage_record_id).limit(limit)).all()
    missing_rows = db.scalars(select(BiologicalCohortVisitMissingness).where(
        BiologicalCohortVisitMissingness.flow_id == flow_id).order_by(
        BiologicalCohortVisitMissingness.visit_order, BiologicalCohortVisitMissingness.variable_code).limit(limit)).all()
    stages = [_cohort_stage_detail_payload(row, flow) for row in stage_rows]
    visits = [_cohort_visit_missingness_payload(row, flow) for row in missing_rows]
    units = sorted({row.unit_of_analysis for row in stage_rows})
    stage_denominator_warnings = []
    for i, left in enumerate(stage_rows):
        for right in stage_rows[i + 1:]:
            if left.unit_of_analysis != right.unit_of_analysis:
                stage_denominator_warnings.append({"stage_records": [left.stage_record_id, right.stage_record_id],
                    "warning": "Different units of analysis; stage counts must not be directly compared."})
            elif left.denominator != right.denominator:
                stage_denominator_warnings.append({"stage_records": [left.stage_record_id, right.stage_record_id],
                    "warning": "Different denominators; proportions describe their stated denominators and are not directly interchangeable."})
    all_count = db.scalar(select(func.count()).select_from(BiologicalCohortStageDetail).where(
        BiologicalCohortStageDetail.flow_id == flow_id)) or 0
    missing_count = db.scalar(select(func.count()).select_from(BiologicalCohortVisitMissingness).where(
        BiologicalCohortVisitMissingness.flow_id == flow_id)) or 0
    truncated = all_count > len(stages) or missing_count > len(visits)
    return {"report_format": "medusa-cohort-harmonized-flow/1", "flow": _cohort_flow_payload(flow),
        "stage_details": stages, "visit_level_missingness": visits,
        "summary": {"stage_detail_count": all_count, "stage_details_returned": len(stages),
                    "visit_missingness_count": missing_count, "visit_missingness_returned": len(visits),
                    "units_of_analysis_observed": units, "scope_may_be_truncated": truncated,
                    "stage_denominator_warning_count": len(stage_denominator_warnings)},
        "stage_denominator_warnings": stage_denominator_warnings,
        "interpretation_limits": [
            "All records are aggregate study-reported counts; no participant-level data are stored.",
            "Stage denominators are retained as reported and are not normalized to a common cohort without explicit basis.",
            "Variable missingness is visit-specific; expected_n must equal observed_n plus missing_n.",
            "Different units of analysis or denominators are not directly interchangeable.",
            "No missingness mechanism is inferred; no imputation, weighting or pooled estimate is performed.",
            "This report is a data-harmonization aid, not a validated risk-of-bias or evidence-certainty instrument.",
        ], "pooling_performed": False, "missingness_inferred": False}


STUDY_QUALITY_SIGNAL_DOMAINS = {
    "protocol_registration", "sampling_frame", "selection_process", "randomization", "blinding",
    "measurement_validity", "confounding_control", "outcome_definition", "missing_data_handling",
    "attrition_reporting", "analysis_transparency", "selective_reporting", "replication",
    "sample_size_justification", "model_validation", "batch_effects",
}


def _study_quality_payload(row: BiologicalStudyQualityAssessment) -> dict[str, Any]:
    report_content = {"evidence_id": row.evidence_id, "framework_code": row.framework_code,
        "framework_version": row.framework_version, "assessment_status": row.assessment_status,
        "signals": row.signals_json, "applicability": row.applicability_json,
        "limitations": row.limitations_json}
    valid = sha256_hex(canonical_json(report_content)) == row.report_digest
    counts: dict[str, int] = {}
    for item in row.signals_json.values():
        judgement = item.get("judgement", "unclear")
        counts[judgement] = counts.get(judgement, 0) + 1
    return {"assessment_id": row.assessment_id, **report_content,
        "signal_counts": counts, "report_digest": row.report_digest, "report_digest_valid": valid,
        "created_by": row.created_by, "created_at": _iso(row.created_at),
        "composite_quality_score": None,
        "interpretation": "Domain-specific descriptive signals only; no composite score, study ranking, risk-of-bias certification or evidence certainty is generated.",
        "immutable": True}


@app.post("/biological-network/evidence/{evidence_id}/study-quality-assessments", status_code=201, tags=["biological-network", "study-quality"])
def create_study_quality_assessment(
    evidence_id: str, payload: BiologicalStudyQualityAssessmentCreate,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("curator", "admin")),
):
    evidence = db.get(BiologicalNetworkEvidence, evidence_id)
    if evidence is None:
        raise HTTPException(404, "Evidence item not found")
    if db.get(BiologicalStudyQualityAssessment, payload.assessment_id):
        raise HTTPException(409, "Study quality assessment ID already exists")
    signals = {key: value.model_dump() for key, value in payload.signals.items()}
    content = {"evidence_id": evidence_id, "framework_code": payload.framework_code,
        "framework_version": payload.framework_version, "assessment_status": "warning" if any(
            item["judgement"] in {"some_concerns", "high_concern", "not_reported", "unclear"}
            for item in signals.values()) else "descriptive",
        "signals": signals, "applicability": payload.applicability,
        "limitations": payload.limitations}
    digest = sha256_hex(canonical_json(content))
    row = BiologicalStudyQualityAssessment(
        assessment_id=payload.assessment_id, evidence_id=evidence_id,
        framework_code=payload.framework_code, framework_version=payload.framework_version,
        assessment_status=content["assessment_status"], signals_json=signals,
        applicability_json=payload.applicability, limitations_json=payload.limitations,
        report_digest=digest, created_by=actor.username)
    db.add(row)
    try:
        add_audit(db, action="biological_network.study_quality_assessed",
                  resource_type="biological_study_quality_assessment", resource_id=row.assessment_id,
                  reason="Study-level domain quality signals recorded; no composite score produced",
                  actor_id=actor.username,
                  details={"evidence_id": evidence_id, "assessment_status": row.assessment_status,
                           "report_digest": digest, "signal_count": len(signals)})
        db.commit(); db.refresh(row)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Could not store study quality assessment")
    return _study_quality_payload(row)


@app.get("/biological-network/evidence/{evidence_id}/study-quality-assessments", tags=["biological-network", "study-quality"])
def list_study_quality_assessments(
    evidence_id: str, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    if db.get(BiologicalNetworkEvidence, evidence_id) is None:
        raise HTTPException(404, "Evidence item not found")
    rows = db.scalars(select(BiologicalStudyQualityAssessment).where(
        BiologicalStudyQualityAssessment.evidence_id == evidence_id).order_by(
        BiologicalStudyQualityAssessment.created_at, BiologicalStudyQualityAssessment.assessment_id)).all()
    return {"evidence_id": evidence_id, "assessments": [_study_quality_payload(row) for row in rows],
            "count": len(rows), "latest_assessment_id": rows[-1].assessment_id if rows else None,
            "no_composite_score": True}


@app.get("/biological-network/study-quality-assessments/{assessment_id}", tags=["biological-network", "study-quality"])
def get_study_quality_assessment(
    assessment_id: str, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    row = db.get(BiologicalStudyQualityAssessment, assessment_id)
    if row is None:
        raise HTTPException(404, "Study quality assessment not found")
    return _study_quality_payload(row)


@app.get("/biological-network/context-ontology-mappings/{mapping_id}/release-uses", tags=["biological-network", "ontology-provenance"])
def list_context_mapping_release_uses(
    mapping_id: str, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    if db.get(BiologicalContextOntologyMapping, mapping_id) is None:
        raise HTTPException(404, "Ontology mapping not found")
    uses = db.scalars(select(BiologicalContextOntologyReleaseUse).where(
        BiologicalContextOntologyReleaseUse.mapping_id == mapping_id).order_by(
        BiologicalContextOntologyReleaseUse.created_at)).all()
    results = []
    for use in uses:
        release = db.get(BiologicalOntologyReleaseRecord, use.release_id)
        mapping = db.get(BiologicalContextOntologyMapping, use.mapping_id)
        results.append({"use_id": use.use_id, "mapping_id": use.mapping_id,
            "release": _ontology_release_payload(release) if release else None,
            "mapping_digest": use.mapping_digest,
            "mapping_digest_valid": bool(mapping and mapping.mapping_digest == use.mapping_digest
                and _context_mapping_payload(mapping)["mapping_digest_valid"]),
            "use_notes": use.use_notes, "created_by": use.created_by,
            "created_at": _iso(use.created_at), "immutable": True})
    return {"mapping_id": mapping_id, "release_uses": results, "count": len(results)}


def _latest_study_quality_summary(db: Session, evidence_id: str) -> dict[str, Any] | None:
    row = db.scalar(select(BiologicalStudyQualityAssessment).where(
        BiologicalStudyQualityAssessment.evidence_id == evidence_id).order_by(
        BiologicalStudyQualityAssessment.created_at.desc(),
        BiologicalStudyQualityAssessment.assessment_id.desc()).limit(1))
    if row is None:
        return None
    payload = _study_quality_payload(row)
    return {"assessment_id": row.assessment_id, "assessment_status": row.assessment_status,
            "framework_code": row.framework_code, "framework_version": row.framework_version,
            "signal_counts": payload["signal_counts"], "report_digest_valid": payload["report_digest_valid"],
            "composite_quality_score": None}


# ---- V4.15.0: study-design-specific appraisal, reviewer divergence and sensitivity ----
# ---- V4.16.0: result-level evidence extraction and synthesis readiness ----

def _study_appraisal_context_digests(db: Session, evidence_id: str) -> list[str]:
    rows = db.scalars(select(BiologicalEvidenceContext).where(
        BiologicalEvidenceContext.evidence_id == evidence_id).order_by(
        BiologicalEvidenceContext.context_id)).all()
    return [row.context_digest for row in rows]


def _study_appraisal_content_digest(
    evidence: BiologicalNetworkEvidence, profile: dict[str, Any], framework_version: str,
    target_result: str, external_tool_variant: str | None, domains: list[dict[str, Any]],
    limitations: list[str], context_digests: list[str],
) -> str:
    content = {
        "evidence_id": evidence.evidence_id,
        "study_design": evidence.study_design,
        "claim_scope": evidence.claim_scope,
        "study_context": evidence.study_context,
        "context_digests": context_digests,
        "profile_code": profile["profile_code"],
        "profile_version": "1.0.0",
        "assessment_kind": profile["assessment_kind"],
        "framework_code": profile["framework_code"],
        "framework_name": profile["framework_name"],
        "framework_version": framework_version,
        "framework_status": profile["framework_status"],
        "target_result": target_result,
        "external_tool_variant": external_tool_variant,
        "domains": domains,
        "limitations": limitations,
    }
    return sha256_hex(canonical_json(content))


def _study_appraisal_payload(row: BiologicalStudyAppraisal, db: Session | None = None) -> dict[str, Any]:
    evidence = db.get(BiologicalNetworkEvidence, row.evidence_id) if db is not None else None
    profile = get_study_appraisal_profile(row.profile_code)
    if evidence is not None and profile is not None:
        current_context_digests = _study_appraisal_context_digests(db, row.evidence_id)
        recomputed = _study_appraisal_content_digest(
            evidence, profile, row.framework_version, row.target_result, row.external_tool_variant,
            row.domains_json, row.limitations_json, current_context_digests,
        )
        input_digest_valid = recomputed == row.input_digest
    else:
        input_digest_valid = None
    return {
        "assessment_id": row.assessment_id, "evidence_id": row.evidence_id,
        "profile_code": row.profile_code, "profile_version": row.profile_version,
        "assessment_kind": row.assessment_kind, "assessment_status": row.assessment_status,
        "framework_code": row.framework_code,
        "framework_name": row.framework_name, "framework_version": row.framework_version,
        "framework_status": row.framework_status, "framework_reference_url": row.framework_reference_url,
        "study_design": row.study_design, "claim_scope_at_assessment": row.claim_scope_at_assessment,
        "target_result": row.target_result, "external_tool_variant": row.external_tool_variant,
        "domains": row.domains_json, "limitations": row.limitations_json,
        "input_digest": row.input_digest, "input_digest_valid": input_digest_valid,
        "assessor_id": row.assessor_id, "created_at": _iso(row.created_at),
        "composite_score": None, "automatic_consensus": False,
        "interpretation": "Reviewer-entered, study-design-specific appraisal. MEDUSA does not reproduce external tool questions or algorithms and does not generate a universal quality score or evidence certainty grade.",
        "immutable": True,
    }


@app.get("/biological-network/appraisal/profiles", tags=["biological-network", "study-appraisal"])
def get_study_appraisal_profiles(
    study_design: str | None = Query(default=None, max_length=40),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    return {
        "profile_version": "1.0.0",
        "profiles": list_study_appraisal_profiles(study_design),
        "interpretation_limits": [
            "STROBE, ARRIVE and PRISMA are reporting guidelines, not risk-of-bias scoring tools.",
            "RoB 2 and ROBINS-I are external tools; MEDUSA stores reviewer-entered results only and does not reproduce their questionnaires or algorithms.",
            "ROBINS-I V2 dated 2025-11-20 is a draft subject to change.",
            "Internal MEDUSA profiles are descriptive foundations and are not validated methodological instruments.",
        ],
    }


@app.post("/biological-network/evidence/{evidence_id}/appraisals", status_code=201, tags=["biological-network", "study-appraisal"])
def create_study_appraisal(
    evidence_id: str, payload: BiologicalStudyAppraisalCreate,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("curator", "admin")),
):
    evidence = db.get(BiologicalNetworkEvidence, evidence_id)
    if evidence is None:
        raise HTTPException(404, "Evidence item not found")
    if evidence.created_by == actor.username:
        raise HTTPException(403, "Evidence authors cannot appraise their own evidence")
    if db.get(BiologicalStudyAppraisal, payload.assessment_id):
        raise HTTPException(409, "Study appraisal ID already exists")
    profile = get_study_appraisal_profile(payload.profile_code)
    if profile is None:
        raise HTTPException(422, "Unknown study appraisal profile")
    if evidence.study_design != profile["study_design"]:
        raise HTTPException(422, {
            "message": "Study appraisal profile is incompatible with the registered study design",
            "registered_study_design": evidence.study_design,
            "required_study_design": profile["study_design"],
        })
    contexts = db.scalars(select(BiologicalEvidenceContext).where(
        BiologicalEvidenceContext.evidence_id == evidence_id)).all()
    if payload.profile_code == "observational_cohort_reporting":
        is_longitudinal = evidence.study_context.get("temporal_design") == "longitudinal" or any(
            item.temporal_design == "longitudinal" for item in contexts)
        if not is_longitudinal:
            raise HTTPException(422, "The cohort reporting profile requires an explicitly documented longitudinal design")
    if payload.profile_code == "randomized_parallel_trial_rob2_capture":
        if not (evidence.study_context.get("randomized") is True or
                evidence.study_context.get("design_subtype") in {"randomized_parallel_trial", "cluster_randomized_trial", "crossover_trial"}):
            raise HTTPException(422, "RoB 2 capture requires the evidence context to explicitly identify a randomized trial")
    if payload.profile_code == "nonrandomized_intervention_cohort_robins_i_v2_capture":
        eligible_context = any(item.temporal_design == "longitudinal" and item.intervention_category not in {"none", "unknown"}
                               for item in contexts)
        eligible_declared = evidence.study_context.get("design_subtype") == "nonrandomized_intervention_cohort"
        if not (eligible_context or eligible_declared):
            raise HTTPException(422, "ROBINS-I V2 capture requires an explicitly identified non-randomized intervention follow-up cohort")
    if payload.profile_code == "animal_in_vivo_reporting_arrive":
        animal_context = any(item.study_population == "in_vivo" and item.taxon_id not in {None, "9606"}
                             for item in contexts)
        if not animal_context:
            raise HTTPException(422, "ARRIVE 2.0 profile requires an in-vivo context with a declared non-human taxon")
    domain_dicts = [item.model_dump() for item in payload.domains]
    errors = validate_profile_domains(profile, domain_dicts)
    if errors:
        raise HTTPException(422, {"message": "Appraisal domains do not match the selected profile", "errors": errors})
    if profile["external_tool_capture"]:
        if not payload.framework_version:
            raise HTTPException(422, "External tool capture requires the exact external tool version used")
        if payload.profile_code == "randomized_parallel_trial_rob2_capture" and payload.external_tool_variant not in {
            "individually_randomized_parallel", "cluster_randomized", "crossover"
        }:
            raise HTTPException(422, "RoB 2 capture requires the appropriate trial variant")
        if payload.profile_code == "nonrandomized_intervention_cohort_robins_i_v2_capture" and payload.framework_version != "2025-11-20-draft":
            raise HTTPException(422, "This profile references the 2025-11-20 ROBINS-I V2 draft; select another documented profile when using a different release")
        framework_version = payload.framework_version
    else:
        if payload.framework_version and payload.framework_version != profile["framework_version"]:
            raise HTTPException(422, "Framework version differs from the version pinned by this profile")
        framework_version = profile["framework_version"]
        if payload.external_tool_variant:
            raise HTTPException(422, "external_tool_variant is only valid for external-tool capture profiles")
    context_digests = _study_appraisal_context_digests(db, evidence_id)
    input_digest = _study_appraisal_content_digest(
        evidence, profile, framework_version, payload.target_result, payload.external_tool_variant,
        domain_dicts, payload.limitations, context_digests,
    )
    judgments = {item["judgement"] for item in domain_dicts}
    if judgments.issubset({"unclear", "not_assessed"}):
        status_value = "insufficient_information"
    elif judgments.intersection({"high_concern", "some_concerns", "not_reported", "partially_reported", "unclear", "not_assessed"}):
        status_value = "warning"
    else:
        status_value = "descriptive"
    row = BiologicalStudyAppraisal(
        assessment_id=payload.assessment_id, evidence_id=evidence_id,
        profile_code=profile["profile_code"], profile_version="1.0.0",
        assessment_kind=profile["assessment_kind"], assessment_status=status_value,
        framework_code=profile["framework_code"],
        framework_name=profile["framework_name"], framework_version=framework_version,
        framework_status=profile["framework_status"], framework_reference_url=profile.get("reference_url"),
        study_design=evidence.study_design, claim_scope_at_assessment=evidence.claim_scope,
        target_result=payload.target_result, external_tool_variant=payload.external_tool_variant,
        domains_json=domain_dicts, limitations_json=payload.limitations,
        input_digest=input_digest, assessor_id=actor.username,
    )
    db.add(row)
    try:
        add_audit(db, action="biological_network.study_appraisal_created",
            resource_type="biological_study_appraisal", resource_id=row.assessment_id,
            reason="Study-design-specific reviewer appraisal recorded; no automatic score or consensus produced",
            actor_id=actor.username,
            details={"evidence_id": evidence_id, "profile_code": profile["profile_code"],
                     "framework_code": profile["framework_code"], "assessment_status": status_value,
                     "input_digest": input_digest, "domain_count": len(domain_dicts)})
        db.commit(); db.refresh(row)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Could not store study appraisal")
    result = _study_appraisal_payload(row, db)
    result["assessment_status"] = status_value
    result["profile_limitations"] = profile.get("limitations", [])
    return result


@app.get("/biological-network/evidence/{evidence_id}/appraisals", tags=["biological-network", "study-appraisal"])
def list_study_appraisals(
    evidence_id: str, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    if db.get(BiologicalNetworkEvidence, evidence_id) is None:
        raise HTTPException(404, "Evidence item not found")
    rows = db.scalars(select(BiologicalStudyAppraisal).where(
        BiologicalStudyAppraisal.evidence_id == evidence_id).order_by(
        BiologicalStudyAppraisal.created_at, BiologicalStudyAppraisal.assessment_id)).all()
    return {"evidence_id": evidence_id, "appraisals": [_study_appraisal_payload(row, db) for row in rows],
            "count": len(rows), "composite_score": None}


@app.get("/biological-network/study-appraisals/{assessment_id}", tags=["biological-network", "study-appraisal"])
def get_study_appraisal(
    assessment_id: str, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    row = db.get(BiologicalStudyAppraisal, assessment_id)
    if row is None:
        raise HTTPException(404, "Study appraisal not found")
    return _study_appraisal_payload(row, db)


@app.post("/biological-network/appraisal-comparisons", status_code=201, tags=["biological-network", "study-appraisal"])
def compare_study_appraisals(
    payload: BiologicalStudyAppraisalComparisonCreate,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("curator", "admin")),
):
    if db.get(BiologicalStudyAppraisalComparison, payload.comparison_id):
        raise HTTPException(409, "Appraisal comparison ID already exists")
    rows = db.scalars(select(BiologicalStudyAppraisal).where(
        BiologicalStudyAppraisal.assessment_id.in_(payload.assessment_ids))).all()
    by_id = {row.assessment_id: row for row in rows}
    missing = sorted(set(payload.assessment_ids) - set(by_id))
    if missing:
        raise HTTPException(404, {"message": "Appraisals not found", "assessment_ids": missing})
    selected = [by_id[item] for item in payload.assessment_ids]
    evidence_ids = {item.evidence_id for item in selected}
    profile_codes = {item.profile_code for item in selected}
    target_results = {item.target_result for item in selected}
    if len(evidence_ids) != 1 or len(profile_codes) != 1 or len(target_results) != 1:
        raise HTTPException(422, "Appraisals must refer to the same evidence, profile and target result")
    if len({item.assessor_id for item in selected}) < 2:
        raise HTTPException(422, "At least two distinct assessors are required to compare appraisals")
    evidence_id = next(iter(evidence_ids))
    report = compare_appraisals_payloads([{
        "assessment_id": item.assessment_id, "assessor_id": item.assessor_id,
        "profile_code": item.profile_code, "target_result": item.target_result,
        "domains": item.domains_json,
    } for item in selected])
    report_content = {"comparison_id": payload.comparison_id, "evidence_id": evidence_id,
                      "assessment_ids": payload.assessment_ids, "report": report}
    digest = sha256_hex(canonical_json(report_content))
    row = BiologicalStudyAppraisalComparison(
        comparison_id=payload.comparison_id, evidence_id=evidence_id,
        profile_code=next(iter(profile_codes)), target_result=next(iter(target_results)),
        assessment_count=len(selected), assessment_ids_json=payload.assessment_ids,
        report_json=report, report_digest=digest, created_by=actor.username,
    )
    db.add(row)
    try:
        add_audit(db, action="biological_network.study_appraisal_compared",
            resource_type="biological_study_appraisal_comparison", resource_id=row.comparison_id,
            reason="Independent appraisals compared; differences are not automatically resolved",
            actor_id=actor.username,
            details={"evidence_id": evidence_id, "assessment_ids": payload.assessment_ids,
                     "report_digest": digest})
        db.commit(); db.refresh(row)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Could not store appraisal comparison")
    return {"comparison_id": row.comparison_id, "evidence_id": evidence_id,
            "report": row.report_json, "report_digest": digest, "immutable": True}


@app.get("/biological-network/appraisal-comparisons/{comparison_id}", tags=["biological-network", "study-appraisal"])
def get_study_appraisal_comparison(
    comparison_id: str, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    row = db.get(BiologicalStudyAppraisalComparison, comparison_id)
    if row is None:
        raise HTTPException(404, "Appraisal comparison not found")
    content = {"comparison_id": row.comparison_id, "evidence_id": row.evidence_id,
               "assessment_ids": row.assessment_ids_json, "report": row.report_json}
    valid = sha256_hex(canonical_json(content)) == row.report_digest
    return {**content, "report_digest": row.report_digest, "report_digest_valid": valid,
            "created_by": row.created_by, "created_at": _iso(row.created_at), "immutable": True}


@app.post("/biological-network/appraisal-sensitivities", status_code=201, tags=["biological-network", "study-appraisal"])
def create_study_appraisal_sensitivity(
    payload: BiologicalStudyAppraisalSensitivityCreate,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("curator", "admin")),
):
    if db.get(BiologicalStudyAppraisalSensitivity, payload.sensitivity_id):
        raise HTTPException(409, "Appraisal sensitivity ID already exists")
    row = db.get(BiologicalStudyAppraisal, payload.assessment_id)
    if row is None:
        raise HTTPException(404, "Study appraisal not found")
    profile = get_study_appraisal_profile(row.profile_code)
    if profile is None or not profile.get("supports_sensitivity"):
        raise HTTPException(409, "Sensitivity scenarios are not supported for reporting-only profiles")
    result = build_appraisal_sensitivity_payload({
        "assessment_id": row.assessment_id, "profile_code": row.profile_code,
        "target_result": row.target_result, "input_digest": row.input_digest,
        "domains": row.domains_json,
    })
    result["scenarios"] = {key: value for key, value in result["scenarios"].items()
                           if key in payload.requested_scenarios}
    input_digest = row.input_digest
    result_digest = sha256_hex(canonical_json(result))
    dbrow = BiologicalStudyAppraisalSensitivity(
        sensitivity_id=payload.sensitivity_id, evidence_id=row.evidence_id,
        assessment_id=row.assessment_id, scenario_json=result,
        input_digest=input_digest, result_digest=result_digest, created_by=actor.username,
    )
    db.add(dbrow)
    try:
        add_audit(db, action="biological_network.study_appraisal_sensitivity_created",
            resource_type="biological_study_appraisal_sensitivity", resource_id=dbrow.sensitivity_id,
            reason="Unknown-domain scenario bounds generated; no composite score or overall judgement produced",
            actor_id=actor.username,
            details={"assessment_id": row.assessment_id, "result_digest": result_digest,
                     "scenarios": payload.requested_scenarios})
        db.commit(); db.refresh(dbrow)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Could not store appraisal sensitivity scenarios")
    return {"sensitivity_id": dbrow.sensitivity_id, "assessment_id": dbrow.assessment_id,
            "result": dbrow.scenario_json, "result_digest": dbrow.result_digest, "immutable": True}


@app.get("/biological-network/appraisal-sensitivities/{sensitivity_id}", tags=["biological-network", "study-appraisal"])
def get_study_appraisal_sensitivity(
    sensitivity_id: str, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    row = db.get(BiologicalStudyAppraisalSensitivity, sensitivity_id)
    if row is None:
        raise HTTPException(404, "Appraisal sensitivity not found")
    valid = sha256_hex(canonical_json(row.scenario_json)) == row.result_digest
    return {"sensitivity_id": row.sensitivity_id, "assessment_id": row.assessment_id,
            "result": row.scenario_json, "input_digest": row.input_digest,
            "result_digest": row.result_digest, "result_digest_valid": valid,
            "created_by": row.created_by, "created_at": _iso(row.created_at), "immutable": True}


# ---- V4.16.0: result-level evidence extraction and synthesis readiness ----

def _evidence_result_input_basis(payload: dict[str, Any], evidence: BiologicalNetworkEvidence, context_digests: list[str]) -> dict[str, Any]:
    result_snapshot = {**payload, "evidence_id": evidence.evidence_id}
    return {
        "result": result_snapshot,
        "parent_evidence_id": evidence.evidence_id,
        "parent_source_reference": evidence.source_reference,
        "parent_study_design": evidence.study_design,
        "parent_claim_scope": evidence.claim_scope,
        "context_digests": context_digests,
        "contract_version": "1.0.0",
    }


def _evidence_result_payload(row: BiologicalEvidenceResult, db: Session) -> dict[str, Any]:
    content = result_content(row)
    evidence = db.get(BiologicalNetworkEvidence, row.evidence_id)
    context_digests = _study_appraisal_context_digests(db, row.evidence_id)
    valid = bool(evidence and sha256_hex(canonical_json(
        _evidence_result_input_basis({k: v for k, v in content.items() if k != "evidence_id"}, evidence, context_digests)
    )) == row.input_digest)
    return {**content, "input_digest": row.input_digest, "input_digest_valid": valid,
            "created_by": row.created_by, "created_at": _iso(row.created_at), "immutable": True}


@app.post("/biological-network/evidence/{evidence_id}/results", status_code=201, tags=["biological-network", "evidence-synthesis"])
def create_evidence_result(
    evidence_id: str, payload: BiologicalEvidenceResultCreate,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
):
    evidence = db.get(BiologicalNetworkEvidence, evidence_id)
    if evidence is None:
        raise HTTPException(404, "Evidence item not found")
    if db.get(BiologicalEvidenceResult, payload.result_id):
        raise HTTPException(409, "Evidence result ID already exists")
    values = payload.model_dump()
    context_digests = _study_appraisal_context_digests(db, evidence_id)
    basis = _evidence_result_input_basis(values, evidence, context_digests)
    digest = sha256_hex(canonical_json(basis))
    row = BiologicalEvidenceResult(
        **values, evidence_id=evidence_id, input_digest=digest, created_by=actor.username,
    )
    db.add(row)
    try:
        add_audit(db, action="biological_network.evidence_result_created",
                  resource_type="biological_evidence_result", resource_id=row.result_id,
                  reason="Result-level estimand extracted from a traceable evidence source; no pooling performed",
                  actor_id=actor.username,
                  details={"evidence_id": evidence_id, "result_role": row.result_role,
                           "effect_measure": row.effect_measure, "input_digest": digest})
        db.commit(); db.refresh(row)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Could not store evidence result")
    return _evidence_result_payload(row, db)


@app.get("/biological-network/evidence/{evidence_id}/results", tags=["biological-network", "evidence-synthesis"])
def list_evidence_results(
    evidence_id: str, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    if db.get(BiologicalNetworkEvidence, evidence_id) is None:
        raise HTTPException(404, "Evidence item not found")
    rows = db.scalars(select(BiologicalEvidenceResult).where(
        BiologicalEvidenceResult.evidence_id == evidence_id).order_by(
        BiologicalEvidenceResult.created_at, BiologicalEvidenceResult.result_id)).all()
    return {"evidence_id": evidence_id, "results": [_evidence_result_payload(row, db) for row in rows],
            "count": len(rows), "pooled_estimate": None}


@app.get("/biological-network/evidence-results/{result_id}", tags=["biological-network", "evidence-synthesis"])
def get_evidence_result(
    result_id: str, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    row = db.get(BiologicalEvidenceResult, result_id)
    if row is None:
        raise HTTPException(404, "Evidence result not found")
    return _evidence_result_payload(row, db)


@app.post("/biological-network/evidence-results/{result_id}/appraisal-links", status_code=201, tags=["biological-network", "evidence-synthesis"])
def link_result_appraisal(
    result_id: str, payload: BiologicalEvidenceResultAppraisalLinkCreate,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("curator", "admin")),
):
    result = db.get(BiologicalEvidenceResult, result_id)
    appraisal = db.get(BiologicalStudyAppraisal, payload.assessment_id)
    if result is None or appraisal is None:
        raise HTTPException(404, "Evidence result or appraisal not found")
    if db.get(BiologicalEvidenceResultAppraisalLink, payload.link_id):
        raise HTTPException(409, "Result-appraisal link ID already exists")
    if result.evidence_id != appraisal.evidence_id:
        raise HTTPException(422, "Result and appraisal must refer to the same evidence item")
    if result.result_label.strip() != appraisal.target_result.strip():
        raise HTTPException(422, "Appraisal target_result must exactly match the extracted result_label")
    appraisal_payload = _study_appraisal_payload(appraisal, db)
    if not appraisal_payload.get("input_digest_valid"):
        raise HTTPException(409, "Appraisal input digest is stale; create a new appraisal before linking")
    if not _evidence_result_payload(result, db).get("input_digest_valid"):
        raise HTTPException(409, "Evidence result input digest is invalid")
    basis = {
        "link_id": payload.link_id, "result_id": result.result_id,
        "assessment_id": appraisal.assessment_id, "evidence_id": result.evidence_id,
        "appraisal_input_digest": appraisal.input_digest, "result_input_digest": result.input_digest,
    }
    link_digest = sha256_hex(canonical_json(basis))
    row = BiologicalEvidenceResultAppraisalLink(
        link_id=payload.link_id, result_id=result.result_id, assessment_id=appraisal.assessment_id,
        evidence_id=result.evidence_id, appraisal_input_digest=appraisal.input_digest,
        result_input_digest=result.input_digest, link_digest=link_digest, created_by=actor.username,
    )
    db.add(row)
    try:
        add_audit(db, action="biological_network.evidence_result_appraisal_linked",
                  resource_type="biological_evidence_result_appraisal_link", resource_id=row.link_id,
                  reason="Study appraisal linked to an exact result label and immutable input digests",
                  actor_id=actor.username,
                  details={"result_id": result.result_id, "assessment_id": appraisal.assessment_id,
                           "link_digest": link_digest})
        db.commit(); db.refresh(row)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Could not store result-appraisal link")
    return {**basis, "link_digest": row.link_digest, "created_by": row.created_by,
            "created_at": _iso(row.created_at), "immutable": True}


@app.get("/biological-network/evidence-results/{result_id}/appraisal-links", tags=["biological-network", "evidence-synthesis"])
def list_result_appraisal_links(
    result_id: str, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    result = db.get(BiologicalEvidenceResult, result_id)
    if result is None:
        raise HTTPException(404, "Evidence result not found")
    rows = db.scalars(select(BiologicalEvidenceResultAppraisalLink).where(
        BiologicalEvidenceResultAppraisalLink.result_id == result_id).order_by(
        BiologicalEvidenceResultAppraisalLink.created_at)).all()
    return {"result_id": result_id, "links": [{
        "link_id": row.link_id, "assessment_id": row.assessment_id,
        "evidence_id": row.evidence_id, "appraisal_input_digest": row.appraisal_input_digest,
        "result_input_digest": row.result_input_digest, "link_digest": row.link_digest,
        "created_by": row.created_by, "created_at": _iso(row.created_at),
    } for row in rows], "count": len(rows)}


@app.post("/biological-network/evidence-synthesis/readiness", status_code=201, tags=["biological-network", "evidence-synthesis"])
def create_evidence_synthesis_readiness(
    payload: BiologicalEvidenceSynthesisReadinessCreate,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("curator", "admin")),
):
    if db.get(BiologicalEvidenceSynthesisReadiness, payload.assessment_id):
        raise HTTPException(409, "Synthesis readiness assessment ID already exists")
    rows = db.scalars(select(BiologicalEvidenceResult).where(
        BiologicalEvidenceResult.result_id.in_(payload.result_ids))).all()
    by_id = {row.result_id: row for row in rows}
    missing = sorted(set(payload.result_ids) - set(by_id))
    if missing:
        raise HTTPException(404, {"message": "Evidence results not found", "result_ids": missing})
    selected = [by_id[result_id] for result_id in payload.result_ids]
    if any(not _evidence_result_payload(row, db).get("input_digest_valid") for row in selected):
        raise HTTPException(409, "One or more evidence result digests are invalid")
    evidence_ids = sorted({row.evidence_id for row in selected})
    evidence_rows = db.scalars(select(BiologicalNetworkEvidence).where(
        BiologicalNetworkEvidence.evidence_id.in_(evidence_ids))).all()
    evidence_by_id = {row.evidence_id: row for row in evidence_rows}
    study_design_by_result = {row.result_id: evidence_by_id[row.evidence_id].study_design for row in selected}
    appraisal_coverage: dict[str, list[dict[str, Any]]] = {}
    link_digest_records: list[dict[str, Any]] = []
    for result in selected:
        links = db.scalars(select(BiologicalEvidenceResultAppraisalLink).where(
            BiologicalEvidenceResultAppraisalLink.result_id == result.result_id)).all()
        checked: list[dict[str, Any]] = []
        for link in links:
            appraisal = db.get(BiologicalStudyAppraisal, link.assessment_id)
            link_basis = {
                "link_id": link.link_id, "result_id": link.result_id,
                "assessment_id": link.assessment_id, "evidence_id": link.evidence_id,
                "appraisal_input_digest": link.appraisal_input_digest,
                "result_input_digest": link.result_input_digest,
            }
            link_valid = sha256_hex(canonical_json(link_basis)) == link.link_digest
            appraisal_valid = bool(appraisal and _study_appraisal_payload(appraisal, db).get("input_digest_valid"))
            valid = bool(link_valid and appraisal_valid and link.result_input_digest == result.input_digest
                         and appraisal and appraisal.input_digest == link.appraisal_input_digest
                         and appraisal.evidence_id == result.evidence_id
                         and appraisal.target_result.strip() == result.result_label.strip())
            checked.append({"link_id": link.link_id, "assessment_id": link.assessment_id,
                            "valid": valid, "link_digest_valid": link_valid,
                            "appraisal_input_valid": appraisal_valid})
            link_digest_records.append({"link_id": link.link_id, "link_digest": link.link_digest,
                                        "valid": valid})
        appraisal_coverage[result.result_id] = checked
    report = synthesis_readiness_payload(selected, appraisal_coverage, study_design_by_result)
    input_basis = {
        "result_inputs": [{"result_id": row.result_id, "input_digest": row.input_digest} for row in selected],
        "parent_evidence": [{"evidence_id": eid, "study_design": evidence_by_id[eid].study_design,
                             "claim_scope": evidence_by_id[eid].claim_scope} for eid in evidence_ids],
        "appraisal_links": link_digest_records,
        "policy_version": "1.0.0",
    }
    input_digest = sha256_hex(canonical_json(input_basis))
    report_digest = sha256_hex(canonical_json(report))
    row = BiologicalEvidenceSynthesisReadiness(
        assessment_id=payload.assessment_id, result_count=len(selected),
        result_ids_json=payload.result_ids, readiness_status=report["readiness_status"],
        report_json=report, input_digest=input_digest, report_digest=report_digest,
        created_by=actor.username,
    )
    db.add(row)
    try:
        add_audit(db, action="biological_network.evidence_synthesis_readiness_created",
                  resource_type="biological_evidence_synthesis_readiness", resource_id=row.assessment_id,
                  reason="Result-level estimands screened for human synthesis planning; no pooling or meta-analysis performed",
                  actor_id=actor.username,
                  details={"result_ids": payload.result_ids, "readiness_status": row.readiness_status,
                           "input_digest": input_digest, "report_digest": report_digest})
        db.commit(); db.refresh(row)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Could not store evidence synthesis readiness assessment")
    return {"assessment_id": row.assessment_id, "readiness_status": row.readiness_status,
            "result_ids": row.result_ids_json, "report": row.report_json,
            "input_digest": row.input_digest, "report_digest": row.report_digest,
            "immutable": True}


@app.get("/biological-network/evidence-synthesis/readiness/{assessment_id}", tags=["biological-network", "evidence-synthesis"])
def get_evidence_synthesis_readiness(
    assessment_id: str, db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    row = db.get(BiologicalEvidenceSynthesisReadiness, assessment_id)
    if row is None:
        raise HTTPException(404, "Evidence synthesis readiness assessment not found")
    report_valid = sha256_hex(canonical_json(row.report_json)) == row.report_digest
    return {"assessment_id": row.assessment_id, "readiness_status": row.readiness_status,
            "result_ids": row.result_ids_json, "report": row.report_json,
            "input_digest": row.input_digest, "report_digest": row.report_digest,
            "report_digest_valid": report_valid, "created_by": row.created_by,
            "created_at": _iso(row.created_at), "immutable": True}


# ---- V4.18.0: synthesis protocol registry, analysis-plan governance and screening snapshots ----
# ---- V4.19.0: reproducible descriptive synthesis execution ----

def _protocol_version_basis(row_or_payload: Any) -> dict[str, Any]:
    def getv(name: str, fallback: str | None = None):
        value = getattr(row_or_payload, name, None)
        if value is None and isinstance(row_or_payload, dict):
            value = row_or_payload.get(name)
        return value if value is not None else fallback
    return {
        "protocol_version_id": getv("protocol_version_id"), "protocol_id": getv("protocol_id"),
        "protocol_version": getv("protocol_version"), "protocol_title": getv("protocol_title"),
        "review_type": getv("review_type"), "question_framework": getv("question_framework"),
        "question": getv("question_json", {}) if not isinstance(row_or_payload, dict) else getv("question", {}),
        "inclusion_criteria": getv("inclusion_criteria_json", []) if not isinstance(row_or_payload, dict) else getv("inclusion_criteria", []),
        "exclusion_criteria": getv("exclusion_criteria_json", []) if not isinstance(row_or_payload, dict) else getv("exclusion_criteria", []),
        "primary_outcomes": getv("primary_outcomes_json", []) if not isinstance(row_or_payload, dict) else getv("primary_outcomes", []),
        "secondary_outcomes": getv("secondary_outcomes_json", []) if not isinstance(row_or_payload, dict) else getv("secondary_outcomes", []),
        "eligible_study_designs": getv("eligible_study_designs_json", []) if not isinstance(row_or_payload, dict) else getv("eligible_study_designs", []),
        "target_domains": getv("target_domains_json", []) if not isinstance(row_or_payload, dict) else getv("target_domains", []),
        "protocol_status": getv("protocol_status", "draft"), "screening_policy": getv("screening_policy", "dual_independent_with_adjudication"), "registration_reference": getv("registration_reference"),
        "registration_date": _iso(getv("registration_date")) if getv("registration_date") else None,
        "supersedes_protocol_version_id": getv("supersedes_protocol_version_id"),
    }

def _protocol_digest_valid(row: BiologicalEvidenceSynthesisProtocolVersion) -> bool:
    return sha256_hex(canonical_json(_protocol_version_basis(row))) == row.protocol_digest


def _analysis_plan_basis(payload: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in payload.items() if k not in {"created_by", "created_at", "plan_digest"}}


@app.get("/biological-network/evidence-synthesis/protocol-frameworks", tags=["evidence-synthesis", "protocols"])
def list_synthesis_protocol_frameworks(actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    return {"frameworks": [
        {"code": "PICO", "fields": ["population", "intervention_or_exposure", "comparator", "outcome"], "typical_use": "intervention questions"},
        {"code": "PECO", "fields": ["population", "exposure", "comparator", "outcome"], "typical_use": "exposure questions"},
        {"code": "PCC", "fields": ["population", "concept", "context"], "typical_use": "scoping questions"},
        {"code": "SPIDER", "fields": ["sample", "phenomenon_of_interest", "design", "evaluation", "research_type"], "typical_use": "qualitative and mixed-method questions"},
        {"code": "PICo", "fields": ["population", "phenomenon_of_interest", "context"], "typical_use": "qualitative evidence questions"},
        {"code": "other", "fields": ["question_text"], "typical_use": "custom structured question"},
    ], "versioning": "immutable protocol versions; amendments create new versions"}


@app.post("/biological-network/evidence-synthesis/protocol-versions", status_code=201, tags=["evidence-synthesis", "protocols"])
def create_synthesis_protocol_version(payload: BiologicalEvidenceSynthesisProtocolVersionCreate, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("curator", "admin"))):
    if db.get(BiologicalEvidenceSynthesisProtocolVersion, payload.protocol_version_id):
        raise HTTPException(409, "Protocol version ID already exists")
    existing = db.scalars(select(BiologicalEvidenceSynthesisProtocolVersion).where(BiologicalEvidenceSynthesisProtocolVersion.protocol_id == payload.protocol_id)).all()
    if payload.supersedes_protocol_version_id:
        predecessor = db.get(BiologicalEvidenceSynthesisProtocolVersion, payload.supersedes_protocol_version_id)
        if predecessor is None or predecessor.protocol_id != payload.protocol_id:
            raise HTTPException(422, "Superseded version must belong to the same logical protocol")
        parsed_new = tuple(int(x) for x in payload.protocol_version.split("."))
        parsed_old = tuple(int(x) for x in predecessor.protocol_version.split("."))
        if parsed_new <= parsed_old:
            raise HTTPException(422, "New protocol version must be greater than the superseded version")
        newer = db.scalars(select(BiologicalEvidenceSynthesisProtocolVersion).where(BiologicalEvidenceSynthesisProtocolVersion.supersedes_protocol_version_id == predecessor.protocol_version_id)).first()
        if newer is not None:
            raise HTTPException(409, "Predecessor protocol version has already been superseded")
    elif existing:
        raise HTTPException(409, "Subsequent protocol versions must explicitly supersede the preceding version")
    basis = {
        "protocol_version_id": payload.protocol_version_id, "protocol_id": payload.protocol_id,
        "protocol_version": payload.protocol_version, "protocol_title": payload.protocol_title,
        "review_type": payload.review_type, "question_framework": payload.question_framework,
        "question": payload.question, "inclusion_criteria": payload.inclusion_criteria,
        "exclusion_criteria": payload.exclusion_criteria, "primary_outcomes": payload.primary_outcomes,
        "secondary_outcomes": payload.secondary_outcomes, "eligible_study_designs": payload.eligible_study_designs,
        "target_domains": payload.target_domains, "protocol_status": payload.protocol_status, "screening_policy": payload.screening_policy,
        "registration_reference": payload.registration_reference,
        "registration_date": _iso(payload.registration_date) if payload.registration_date else None,
        "supersedes_protocol_version_id": payload.supersedes_protocol_version_id,
    }
    digest = sha256_hex(canonical_json(basis))
    row = BiologicalEvidenceSynthesisProtocolVersion(
        protocol_version_id=payload.protocol_version_id, protocol_id=payload.protocol_id,
        protocol_version=payload.protocol_version, protocol_title=payload.protocol_title,
        review_type=payload.review_type, question_framework=payload.question_framework,
        question_json=payload.question, inclusion_criteria_json=payload.inclusion_criteria,
        exclusion_criteria_json=payload.exclusion_criteria, primary_outcomes_json=payload.primary_outcomes,
        secondary_outcomes_json=payload.secondary_outcomes, eligible_study_designs_json=payload.eligible_study_designs,
        target_domains_json=payload.target_domains, protocol_status=payload.protocol_status, screening_policy=payload.screening_policy,
        registration_reference=payload.registration_reference, registration_date=payload.registration_date,
        supersedes_protocol_version_id=payload.supersedes_protocol_version_id,
        protocol_digest=digest, created_by=actor.username,
    )
    db.add(row)
    db.flush()  # Persist the successor version before its amendment record references it.
    amendment = None
    if payload.supersedes_protocol_version_id:
        amendment_id = "AMEND-" + sha256_hex(payload.protocol_version_id.encode("utf-8"))[:40]
        amendment_basis = {"amendment_id": amendment_id, "protocol_id": payload.protocol_id,
            "predecessor_protocol_version_id": payload.supersedes_protocol_version_id,
            "successor_protocol_version_id": payload.protocol_version_id, "reason": payload.amendment_reason,
            "reason_category": payload.amendment_category, "timing_relative_to_results": payload.amendment_timing,
            "changed_fields": payload.changed_fields}
        amendment = BiologicalEvidenceSynthesisProtocolAmendment(
            amendment_id=amendment_id, protocol_id=payload.protocol_id,
            predecessor_protocol_version_id=payload.supersedes_protocol_version_id,
            successor_protocol_version_id=payload.protocol_version_id, reason=payload.amendment_reason,
            reason_category=payload.amendment_category, timing_relative_to_results=payload.amendment_timing,
            changed_fields_json=payload.changed_fields, amendment_digest=sha256_hex(canonical_json(amendment_basis)),
            created_by=actor.username)
        db.add(amendment)
    try:
        add_audit(db, action="evidence_synthesis.protocol_version_created", resource_type="evidence_synthesis_protocol_version", resource_id=row.protocol_version_id, reason="Immutable synthesis protocol version registered", actor_id=actor.username, details={"protocol_id": row.protocol_id, "protocol_version": row.protocol_version, "protocol_digest": digest, "amendment_id": amendment.amendment_id if amendment else None})
        db.commit(); db.refresh(row)
    except IntegrityError:
        db.rollback(); raise HTTPException(409, "Protocol version or amendment conflicts with an existing record")
    return {**_protocol_version_basis(row), "protocol_digest": row.protocol_digest, "protocol_digest_valid": True, "superseding_amendment_id": amendment.amendment_id if amendment else None, "created_by": row.created_by, "created_at": _iso(row.created_at), "immutable": True}


@app.get("/biological-network/evidence-synthesis/protocol-versions", tags=["evidence-synthesis", "protocols"])
def list_synthesis_protocol_versions(protocol_id: str | None = None, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    query = select(BiologicalEvidenceSynthesisProtocolVersion).order_by(BiologicalEvidenceSynthesisProtocolVersion.protocol_id, BiologicalEvidenceSynthesisProtocolVersion.created_at)
    if protocol_id:
        query = query.where(BiologicalEvidenceSynthesisProtocolVersion.protocol_id == protocol_id)
    rows = db.scalars(query).all()
    return {"protocol_versions": [{**_protocol_version_basis(row), "protocol_digest": row.protocol_digest, "protocol_digest_valid": _protocol_digest_valid(row), "created_by": row.created_by, "created_at": _iso(row.created_at)} for row in rows], "count": len(rows)}


@app.get("/biological-network/evidence-synthesis/protocol-versions/{protocol_version_id}", tags=["evidence-synthesis", "protocols"])
def get_synthesis_protocol_version(protocol_version_id: str, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    row = db.get(BiologicalEvidenceSynthesisProtocolVersion, protocol_version_id)
    if row is None: raise HTTPException(404, "Protocol version not found")
    amendment = db.scalars(select(BiologicalEvidenceSynthesisProtocolAmendment).where(BiologicalEvidenceSynthesisProtocolAmendment.successor_protocol_version_id == protocol_version_id)).first()
    return {**_protocol_version_basis(row), "protocol_digest": row.protocol_digest, "protocol_digest_valid": _protocol_digest_valid(row), "amendment": ({"amendment_id": amendment.amendment_id, "reason": amendment.reason, "reason_category": amendment.reason_category, "timing_relative_to_results": amendment.timing_relative_to_results, "changed_fields": amendment.changed_fields_json, "amendment_digest": amendment.amendment_digest} if amendment else None), "created_by": row.created_by, "created_at": _iso(row.created_at), "immutable": True}


@app.post("/biological-network/evidence-synthesis/protocol-versions/{protocol_version_id}/analysis-plan", status_code=201, tags=["evidence-synthesis", "protocols"])
def create_synthesis_analysis_plan(protocol_version_id: str, payload: BiologicalEvidenceSynthesisAnalysisPlanCreate, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("curator", "admin"))):
    protocol = db.get(BiologicalEvidenceSynthesisProtocolVersion, protocol_version_id)
    if protocol is None: raise HTTPException(404, "Protocol version not found")
    if not _protocol_digest_valid(protocol): raise HTTPException(409, "Protocol digest is invalid")
    if db.scalars(select(BiologicalEvidenceSynthesisAnalysisPlan).where(BiologicalEvidenceSynthesisAnalysisPlan.protocol_version_id == protocol_version_id)).first():
        raise HTTPException(409, "An immutable analysis plan already exists for this protocol version; create a new protocol version to amend it")
    basis = {"plan_id": payload.plan_id, "protocol_version_id": protocol_version_id, "protocol_digest": protocol.protocol_digest, **payload.model_dump()}
    plan_digest = sha256_hex(canonical_json(basis))
    row = BiologicalEvidenceSynthesisAnalysisPlan(
        plan_id=payload.plan_id, protocol_version_id=protocol_version_id, protocol_digest=protocol.protocol_digest,
        synthesis_approach=payload.synthesis_approach, planned_effect_measures_json=payload.planned_effect_measures,
        statistical_model=payload.statistical_model, heterogeneity_methods_json=payload.heterogeneity_methods,
        missing_data_strategy=payload.missing_data_strategy, missing_data_assumptions=payload.missing_data_assumptions,
        dependence_handling=payload.dependence_handling, unit_harmonization=payload.unit_harmonization,
        subgroup_plan_json=payload.subgroup_plan, sensitivity_plan_json=payload.sensitivity_plan,
        small_study_effects_plan=payload.small_study_effects_plan, multiplicity_plan=payload.multiplicity_plan,
        planned_software=payload.planned_software, analysis_code_digest=payload.analysis_code_digest,
        plan_status=payload.plan_status, plan_digest=plan_digest, created_by=actor.username)
    db.add(row)
    try:
        add_audit(db, action="evidence_synthesis.analysis_plan_created", resource_type="evidence_synthesis_analysis_plan", resource_id=row.plan_id, reason="Immutable, protocol-bound analysis plan created; no analysis executed", actor_id=actor.username, details={"protocol_version_id": protocol_version_id, "plan_digest": plan_digest, "plan_status": row.plan_status})
        db.commit(); db.refresh(row)
    except IntegrityError:
        db.rollback(); raise HTTPException(409, "Analysis plan ID conflicts with an existing record")
    return {"plan_id": row.plan_id, "protocol_version_id": protocol_version_id, "protocol_digest": row.protocol_digest, **payload.model_dump(), "plan_digest": row.plan_digest, "created_by": row.created_by, "created_at": _iso(row.created_at), "immutable": True}


@app.get("/biological-network/evidence-synthesis/protocol-versions/{protocol_version_id}/analysis-plan", tags=["evidence-synthesis", "protocols"])
def get_synthesis_analysis_plan(protocol_version_id: str, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    row = db.scalars(select(BiologicalEvidenceSynthesisAnalysisPlan).where(BiologicalEvidenceSynthesisAnalysisPlan.protocol_version_id == protocol_version_id)).first()
    if row is None: raise HTTPException(404, "Analysis plan not found")
    protocol = db.get(BiologicalEvidenceSynthesisProtocolVersion, protocol_version_id)
    return {"plan_id": row.plan_id, "protocol_version_id": row.protocol_version_id, "protocol_digest": row.protocol_digest, "protocol_digest_valid": bool(protocol and _protocol_digest_valid(protocol)), "synthesis_approach": row.synthesis_approach, "planned_effect_measures": row.planned_effect_measures_json, "statistical_model": row.statistical_model, "heterogeneity_methods": row.heterogeneity_methods_json, "missing_data_strategy": row.missing_data_strategy, "missing_data_assumptions": row.missing_data_assumptions, "dependence_handling": row.dependence_handling, "unit_harmonization": row.unit_harmonization, "subgroup_plan": row.subgroup_plan_json, "sensitivity_plan": row.sensitivity_plan_json, "small_study_effects_plan": row.small_study_effects_plan, "multiplicity_plan": row.multiplicity_plan, "planned_software": row.planned_software, "analysis_code_digest": row.analysis_code_digest, "plan_status": row.plan_status, "plan_digest": row.plan_digest, "plan_digest_valid": row.plan_digest == sha256_hex(canonical_json({"plan_id": row.plan_id, "protocol_version_id": row.protocol_version_id, "protocol_digest": row.protocol_digest, "synthesis_approach": row.synthesis_approach, "planned_effect_measures": row.planned_effect_measures_json, "statistical_model": row.statistical_model, "heterogeneity_methods": row.heterogeneity_methods_json, "missing_data_strategy": row.missing_data_strategy, "missing_data_assumptions": row.missing_data_assumptions, "dependence_handling": row.dependence_handling, "unit_harmonization": row.unit_harmonization, "subgroup_plan": row.subgroup_plan_json, "sensitivity_plan": row.sensitivity_plan_json, "small_study_effects_plan": row.small_study_effects_plan, "multiplicity_plan": row.multiplicity_plan, "planned_software": row.planned_software, "analysis_code_digest": row.analysis_code_digest, "plan_status": row.plan_status})), "created_by": row.created_by, "created_at": _iso(row.created_at), "immutable": True}


@app.post("/biological-network/evidence-synthesis/protocol-versions/{protocol_version_id}/selections", status_code=201, tags=["evidence-synthesis", "protocols"])
def create_synthesis_protocol_selection(protocol_version_id: str, payload: BiologicalEvidenceSynthesisProtocolSelectionCreate, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("researcher", "curator", "admin"))):
    protocol = db.get(BiologicalEvidenceSynthesisProtocolVersion, protocol_version_id)
    if protocol is None: raise HTTPException(404, "Protocol version not found")
    if not _protocol_digest_valid(protocol): raise HTTPException(409, "Protocol digest is invalid")
    if protocol.protocol_status == "draft": raise HTTPException(409, "Screening requires a registered or finalized protocol version")
    if payload.screening_stage == "adjudication" and actor.role not in {"curator", "admin"}: raise HTTPException(403, "Adjudication requires curator or admin role")
    if payload.screening_stage == "adjudication" and payload.decision not in {"include", "exclude"}: raise HTTPException(422, "Adjudication decisions must be include or exclude")
    result = db.get(BiologicalEvidenceResult, payload.result_id)
    if result is None: raise HTTPException(404, "Evidence result not found")
    result_data = _evidence_result_payload(result, db)
    if not result_data.get("input_digest_valid"): raise HTTPException(409, "Evidence result digest is invalid")
    if db.get(BiologicalEvidenceSynthesisProtocolSelection, payload.selection_id): raise HTTPException(409, "Selection ID already exists")
    basis = {"selection_id": payload.selection_id, "protocol_version_id": protocol_version_id, "protocol_digest": protocol.protocol_digest, "result_id": result.result_id, "result_digest": result.input_digest, "screening_stage": payload.screening_stage, "screening_round": payload.screening_round, "decision": payload.decision, "rationale": payload.rationale, "exclusion_reason": payload.exclusion_reason, "reviewer_id": actor.username}
    digest = sha256_hex(canonical_json(basis))
    row = BiologicalEvidenceSynthesisProtocolSelection(selection_id=payload.selection_id, protocol_version_id=protocol_version_id, protocol_digest=protocol.protocol_digest, result_id=result.result_id, result_digest=result.input_digest, screening_stage=payload.screening_stage, screening_round=payload.screening_round, decision=payload.decision, rationale=payload.rationale, exclusion_reason=payload.exclusion_reason, reviewer_id=actor.username, selection_digest=digest)
    db.add(row)
    try:
        add_audit(db, action="evidence_synthesis.protocol_selection_created", resource_type="evidence_synthesis_protocol_selection", resource_id=row.selection_id, reason="Reviewer decision stored against exact protocol and result digests", actor_id=actor.username, details={"protocol_version_id": protocol_version_id, "result_id": result.result_id, "decision": row.decision, "screening_stage": row.screening_stage, "selection_digest": digest})
        db.commit(); db.refresh(row)
    except IntegrityError:
        db.rollback(); raise HTTPException(409, "Selection conflicts with an existing reviewer decision for this screening round")
    return {"selection_id": row.selection_id, **basis, "selection_digest": row.selection_digest, "created_at": _iso(row.created_at), "immutable": True}


def _protocol_selection_state(rows: list[BiologicalEvidenceSynthesisProtocolSelection], screening_policy: str = "single_reviewer") -> dict[str, Any]:
    grouped: dict[str, list[BiologicalEvidenceSynthesisProtocolSelection]] = defaultdict(list)
    for row in rows: grouped[row.result_id].append(row)
    final: dict[str, Any] = {}; disagreements = []; unresolved = []; selected = []; excluded = []
    minimum_reviewers = 2 if screening_policy in {"dual_independent", "dual_independent_with_adjudication"} else 1
    for result_id, items in sorted(grouped.items()):
        full_text = [x for x in items if x.screening_stage == "full_text"]
        adjudications = [x for x in items if x.screening_stage == "adjudication"]
        full_text_latest: dict[str, BiologicalEvidenceSynthesisProtocolSelection] = {}
        for item in sorted(full_text, key=lambda x: (x.screening_round, x.created_at, x.selection_id)):
            full_text_latest[item.reviewer_id] = item
        if len(full_text_latest) < minimum_reviewers:
            unresolved.append({"result_id": result_id, "status": "insufficient_independent_full_text_reviews", "reviewers_observed": len(full_text_latest), "reviewers_required": minimum_reviewers})
            final[result_id] = {"status": "pending_independent_review", "selection_ids": sorted(x.selection_id for x in full_text_latest.values()), "reviewers": sorted(full_text_latest)}
            continue
        full_text_decisions = sorted({x.decision for x in full_text_latest.values()})
        adjudication_latest: dict[str, BiologicalEvidenceSynthesisProtocolSelection] = {}
        for item in sorted(adjudications, key=lambda x: (x.screening_round, x.created_at, x.selection_id)):
            adjudication_latest[item.reviewer_id] = item
        if len(full_text_decisions) > 1:
            disagreements.append({"result_id": result_id, "stage": "full_text", "decisions": full_text_decisions, "reviewers": sorted(full_text_latest)})
            if screening_policy == "dual_independent_with_adjudication" and adjudication_latest:
                adjudication_decisions = sorted({x.decision for x in adjudication_latest.values()})
                if len(adjudication_decisions) == 1:
                    stage_rows = list(adjudication_latest.values())
                    decisions = adjudication_decisions
                else:
                    unresolved.append({"result_id": result_id, "status": "adjudicator_disagreement"})
                    final[result_id] = {"status": "needs_adjudication", "selection_ids": sorted(x.selection_id for x in adjudication_latest.values()), "reviewers": sorted(adjudication_latest)}
                    continue
            else:
                unresolved.append({"result_id": result_id, "status": "needs_adjudication"})
                final[result_id] = {"status": "needs_adjudication", "selection_ids": sorted(x.selection_id for x in full_text_latest.values()), "reviewers": sorted(full_text_latest)}
                continue
        else:
            if adjudication_latest:
                adjudication_decisions = sorted({x.decision for x in adjudication_latest.values()})
                if len(adjudication_decisions) > 1:
                    unresolved.append({"result_id": result_id, "status": "adjudicator_disagreement"})
                    final[result_id] = {"status": "needs_adjudication", "selection_ids": sorted(x.selection_id for x in adjudication_latest.values()), "reviewers": sorted(adjudication_latest)}
                    continue
                stage_rows = list(adjudication_latest.values())
                decisions = adjudication_decisions
                if decisions[0] != full_text_decisions[0]:
                    disagreements.append({"result_id": result_id, "stage": "adjudication_override", "screening_decisions": full_text_decisions, "adjudicated_decision": decisions[0], "adjudicators": sorted(adjudication_latest)})
            else:
                stage_rows = list(full_text_latest.values())
                decisions = full_text_decisions
        if len(decisions) > 1:
            disagreements.append({"result_id": result_id, "decisions": decisions, "reviewers": sorted(x.reviewer_id for x in stage_rows)})
            unresolved.append({"result_id": result_id, "status": "needs_adjudication"})
            status = "needs_adjudication"
        else:
            decision = decisions[0]
            status = decision
            if decision == "include": selected.append(result_id)
            elif decision in {"exclude", "duplicate_record"}: excluded.append(result_id)
            else: unresolved.append({"result_id": result_id, "status": decision})
        final[result_id] = {"status": status, "selection_ids": sorted(x.selection_id for x in stage_rows), "reviewers": sorted(x.reviewer_id for x in stage_rows)}
    return {"results": final, "selected_result_ids": selected, "excluded_result_ids": excluded, "disagreements": disagreements, "unresolved": unresolved, "selection_ready": bool(final) and not unresolved, "screening_policy": screening_policy, "automatic_consensus": False}


@app.get("/biological-network/evidence-synthesis/protocol-versions/{protocol_version_id}/selections", tags=["evidence-synthesis", "protocols"])
def list_synthesis_protocol_selections(protocol_version_id: str, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    if db.get(BiologicalEvidenceSynthesisProtocolVersion, protocol_version_id) is None: raise HTTPException(404, "Protocol version not found")
    rows = db.scalars(select(BiologicalEvidenceSynthesisProtocolSelection).where(BiologicalEvidenceSynthesisProtocolSelection.protocol_version_id == protocol_version_id).order_by(BiologicalEvidenceSynthesisProtocolSelection.created_at, BiologicalEvidenceSynthesisProtocolSelection.selection_id)).all()
    return {"protocol_version_id": protocol_version_id, "selections": [{"selection_id": r.selection_id, "result_id": r.result_id, "result_digest": r.result_digest, "screening_stage": r.screening_stage, "screening_round": r.screening_round, "decision": r.decision, "rationale": r.rationale, "exclusion_reason": r.exclusion_reason, "reviewer_id": r.reviewer_id, "selection_digest": r.selection_digest, "selection_digest_valid": r.selection_digest == sha256_hex(canonical_json({"selection_id": r.selection_id, "protocol_version_id": r.protocol_version_id, "protocol_digest": r.protocol_digest, "result_id": r.result_id, "result_digest": r.result_digest, "screening_stage": r.screening_stage, "screening_round": r.screening_round, "decision": r.decision, "rationale": r.rationale, "exclusion_reason": r.exclusion_reason, "reviewer_id": r.reviewer_id})), "created_at": _iso(r.created_at)} for r in rows], "selection_state": _protocol_selection_state(rows, db.get(BiologicalEvidenceSynthesisProtocolVersion, protocol_version_id).screening_policy), "count": len(rows)}


@app.get("/biological-network/evidence-synthesis/protocol-versions/{protocol_version_id}/selection-disagreements", tags=["evidence-synthesis", "protocols"])
def get_synthesis_protocol_selection_disagreements(protocol_version_id: str, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    if db.get(BiologicalEvidenceSynthesisProtocolVersion, protocol_version_id) is None: raise HTTPException(404, "Protocol version not found")
    rows = db.scalars(select(BiologicalEvidenceSynthesisProtocolSelection).where(BiologicalEvidenceSynthesisProtocolSelection.protocol_version_id == protocol_version_id)).all()
    protocol = db.get(BiologicalEvidenceSynthesisProtocolVersion, protocol_version_id)
    state = _protocol_selection_state(rows, protocol.screening_policy)
    return {"protocol_version_id": protocol_version_id, "disagreements": state["disagreements"], "unresolved": state["unresolved"], "automatic_consensus": False}


@app.post("/biological-network/evidence-synthesis/protocol-versions/{protocol_version_id}/selection-snapshots", status_code=201, tags=["evidence-synthesis", "protocols"])
def create_synthesis_protocol_selection_snapshot(protocol_version_id: str, snapshot_id: str = Body(embed=True, min_length=3, max_length=120), db: Session = Depends(get_session), actor: Actor = Depends(require_roles("curator", "admin"))):
    protocol = db.get(BiologicalEvidenceSynthesisProtocolVersion, protocol_version_id)
    if protocol is None: raise HTTPException(404, "Protocol version not found")
    if protocol.protocol_status == "draft": raise HTTPException(409, "A selection snapshot requires a registered or finalized protocol")
    if not _protocol_digest_valid(protocol): raise HTTPException(409, "Protocol digest is invalid")
    plan = db.scalars(select(BiologicalEvidenceSynthesisAnalysisPlan).where(BiologicalEvidenceSynthesisAnalysisPlan.protocol_version_id == protocol_version_id)).first()
    if plan is None or plan.plan_status != "finalized": raise HTTPException(409, "A finalized analysis plan is required before freezing selections")
    if db.get(BiologicalEvidenceSynthesisProtocolSelectionSnapshot, snapshot_id): raise HTTPException(409, "Selection snapshot ID already exists")
    plan_basis = {"plan_id": plan.plan_id, "protocol_version_id": plan.protocol_version_id, "protocol_digest": plan.protocol_digest, "synthesis_approach": plan.synthesis_approach, "planned_effect_measures": plan.planned_effect_measures_json, "statistical_model": plan.statistical_model, "heterogeneity_methods": plan.heterogeneity_methods_json, "missing_data_strategy": plan.missing_data_strategy, "missing_data_assumptions": plan.missing_data_assumptions, "dependence_handling": plan.dependence_handling, "unit_harmonization": plan.unit_harmonization, "subgroup_plan": plan.subgroup_plan_json, "sensitivity_plan": plan.sensitivity_plan_json, "small_study_effects_plan": plan.small_study_effects_plan, "multiplicity_plan": plan.multiplicity_plan, "planned_software": plan.planned_software, "analysis_code_digest": plan.analysis_code_digest, "plan_status": plan.plan_status}
    plan_digest_valid = plan.plan_digest == sha256_hex(canonical_json(plan_basis)) and plan.protocol_digest == protocol.protocol_digest
    if not plan_digest_valid: raise HTTPException(409, "Analysis plan digest is invalid or tied to another protocol digest")
    rows = db.scalars(select(BiologicalEvidenceSynthesisProtocolSelection).where(BiologicalEvidenceSynthesisProtocolSelection.protocol_version_id == protocol_version_id)).all()
    state = _protocol_selection_state(rows, protocol.screening_policy)
    if not state["selection_ready"]: raise HTTPException(409, {"message": "Selections are not ready for a frozen snapshot", "disagreements": state["disagreements"], "unresolved": state["unresolved"]})
    result_ids = state["selected_result_ids"]
    used_selection_ids = {selection_id for entry in state["results"].values() if entry["status"] in {"include", "exclude", "duplicate_record"} for selection_id in entry["selection_ids"]}
    decision_records = [{"selection_id": r.selection_id, "result_id": r.result_id, "result_digest": r.result_digest, "stage": r.screening_stage, "decision": r.decision, "reviewer_id": r.reviewer_id, "selection_digest": r.selection_digest} for r in rows if r.selection_id in used_selection_ids]
    decision_result_ids = sorted({record["result_id"] for record in decision_records})
    result_rows = db.scalars(select(BiologicalEvidenceResult).where(BiologicalEvidenceResult.result_id.in_(decision_result_ids))).all()
    results_by_id = {x.result_id: x for x in result_rows}
    if set(results_by_id) != set(decision_result_ids): raise HTTPException(409, "One or more screened results no longer exist")
    # Every included/excluded result digest and every decision digest must still be valid at freeze time.
    for record in decision_records:
        source = next(x for x in rows if x.selection_id == record["selection_id"])
        current_result = results_by_id.get(source.result_id)
        if source.selection_digest != sha256_hex(canonical_json({"selection_id": source.selection_id, "protocol_version_id": source.protocol_version_id, "protocol_digest": source.protocol_digest, "result_id": source.result_id, "result_digest": source.result_digest, "screening_stage": source.screening_stage, "screening_round": source.screening_round, "decision": source.decision, "rationale": source.rationale, "exclusion_reason": source.exclusion_reason, "reviewer_id": source.reviewer_id})):
            raise HTTPException(409, "Selection digest is invalid")
        if current_result and (source.result_digest != current_result.input_digest or not _evidence_result_payload(current_result, db).get("input_digest_valid")):
            raise HTTPException(409, "Selected result digest is stale")
    selected_digest_basis = {"protocol_version_id": protocol_version_id, "protocol_digest": protocol.protocol_digest, "plan_id": plan.plan_id, "plan_digest": plan.plan_digest, "selected_results": [{"result_id": rid, "result_digest": results_by_id[rid].input_digest} for rid in sorted(result_ids)], "decision_records": decision_records}
    selection_digest = sha256_hex(canonical_json(selected_digest_basis))
    snapshot_basis = {"snapshot_id": snapshot_id, **selected_digest_basis, "selection_digest": selection_digest}
    snapshot_digest = sha256_hex(canonical_json(snapshot_basis))
    row = BiologicalEvidenceSynthesisProtocolSelectionSnapshot(snapshot_id=snapshot_id, protocol_version_id=protocol_version_id, protocol_digest=protocol.protocol_digest, plan_id=plan.plan_id, plan_digest=plan.plan_digest, selected_result_ids_json=sorted(result_ids), decision_records_json=decision_records, selection_digest=selection_digest, snapshot_digest=snapshot_digest, created_by=actor.username)
    db.add(row)
    try:
        add_audit(db, action="evidence_synthesis.protocol_selection_snapshot_created", resource_type="evidence_synthesis_protocol_selection_snapshot", resource_id=snapshot_id, reason="Frozen result selection tied to immutable protocol, plan and result digests", actor_id=actor.username, details={"protocol_version_id": protocol_version_id, "plan_id": plan.plan_id, "selected_count": len(result_ids), "snapshot_digest": snapshot_digest})
        db.commit(); db.refresh(row)
    except IntegrityError:
        db.rollback(); raise HTTPException(409, "Could not store selection snapshot")
    return {"snapshot_id": row.snapshot_id, "protocol_version_id": row.protocol_version_id, "protocol_digest": row.protocol_digest, "plan_id": row.plan_id, "plan_digest": row.plan_digest, "selected_result_ids": row.selected_result_ids_json, "decision_records": row.decision_records_json, "selection_digest": row.selection_digest, "snapshot_digest": row.snapshot_digest, "created_by": row.created_by, "created_at": _iso(row.created_at), "immutable": True, "analysis_executed": False, "meta_analysis_performed": False}


@app.get("/biological-network/evidence-synthesis/selection-snapshots/{snapshot_id}", tags=["evidence-synthesis", "protocols"])
def get_synthesis_protocol_selection_snapshot(snapshot_id: str, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    row = db.get(BiologicalEvidenceSynthesisProtocolSelectionSnapshot, snapshot_id)
    if row is None: raise HTTPException(404, "Selection snapshot not found")
    current_results = db.scalars(select(BiologicalEvidenceResult).where(BiologicalEvidenceResult.result_id.in_(row.selected_result_ids_json))).all() if row.selected_result_ids_json else []
    current_by_id = {x.result_id: x for x in current_results}
    all_decision_result_ids = sorted({x.get("result_id") for x in row.decision_records_json})
    all_decision_results = db.scalars(select(BiologicalEvidenceResult).where(BiologicalEvidenceResult.result_id.in_(all_decision_result_ids))).all() if all_decision_result_ids else []
    all_by_id = {x.result_id: x for x in all_decision_results}
    digest_by_id = {x.get("result_id"): x.get("result_digest") for x in row.decision_records_json}
    result_digest_valid = all(rid in all_by_id and all_by_id[rid].input_digest == digest_by_id.get(rid) and _evidence_result_payload(all_by_id[rid], db).get("input_digest_valid") for rid in all_decision_result_ids)
    protocol = db.get(BiologicalEvidenceSynthesisProtocolVersion, row.protocol_version_id)
    plan = db.get(BiologicalEvidenceSynthesisAnalysisPlan, row.plan_id)
    plan_payload_basis = ({"plan_id": plan.plan_id, "protocol_version_id": plan.protocol_version_id, "protocol_digest": plan.protocol_digest, "synthesis_approach": plan.synthesis_approach, "planned_effect_measures": plan.planned_effect_measures_json, "statistical_model": plan.statistical_model, "heterogeneity_methods": plan.heterogeneity_methods_json, "missing_data_strategy": plan.missing_data_strategy, "missing_data_assumptions": plan.missing_data_assumptions, "dependence_handling": plan.dependence_handling, "unit_harmonization": plan.unit_harmonization, "subgroup_plan": plan.subgroup_plan_json, "sensitivity_plan": plan.sensitivity_plan_json, "small_study_effects_plan": plan.small_study_effects_plan, "multiplicity_plan": plan.multiplicity_plan, "planned_software": plan.planned_software, "analysis_code_digest": plan.analysis_code_digest, "plan_status": plan.plan_status} if plan else {})
    plan_digest_valid = bool(plan and plan.plan_digest == row.plan_digest and plan.plan_digest == sha256_hex(canonical_json(plan_payload_basis)) and plan.protocol_digest == row.protocol_digest)
    selection_basis = {"protocol_version_id": row.protocol_version_id, "protocol_digest": row.protocol_digest, "plan_id": row.plan_id, "plan_digest": row.plan_digest, "selected_results": [{"result_id": rid, "result_digest": digest_by_id.get(rid)} for rid in sorted(row.selected_result_ids_json)], "decision_records": row.decision_records_json}
    selection_digest_valid = sha256_hex(canonical_json(selection_basis)) == row.selection_digest
    snapshot_basis = {"snapshot_id": row.snapshot_id, **selection_basis, "selection_digest": row.selection_digest}
    snapshot_digest_valid = sha256_hex(canonical_json(snapshot_basis)) == row.snapshot_digest
    return {"snapshot_id": row.snapshot_id, "protocol_version_id": row.protocol_version_id, "protocol_digest": row.protocol_digest, "protocol_digest_valid": bool(protocol and _protocol_digest_valid(protocol)), "plan_id": row.plan_id, "plan_digest": row.plan_digest, "plan_digest_valid": plan_digest_valid, "selected_result_ids": row.selected_result_ids_json, "decision_records": row.decision_records_json, "selection_digest": row.selection_digest, "selection_digest_valid": selection_digest_valid, "snapshot_digest": row.snapshot_digest, "snapshot_digest_valid": snapshot_digest_valid, "result_digests_current": result_digest_valid, "created_by": row.created_by, "created_at": _iso(row.created_at), "immutable": True, "analysis_executed": False, "meta_analysis_performed": False}


@app.post("/biological-network/evidence-synthesis/selection-snapshots/{snapshot_id}/preflight", status_code=201, tags=["evidence-synthesis", "preflight"])
def create_synthesis_preflight_package(snapshot_id: str, package_id: str = Body(embed=True, min_length=3, max_length=120), db: Session = Depends(get_session), actor: Actor = Depends(require_roles("curator", "admin"))):
    snapshot = db.get(BiologicalEvidenceSynthesisProtocolSelectionSnapshot, snapshot_id)
    if snapshot is None:
        raise HTTPException(404, "Selection snapshot not found")
    if db.get(BiologicalEvidenceSynthesisPreflightPackage, package_id):
        raise HTTPException(409, "Preflight package ID already exists")
    results = db.scalars(select(BiologicalEvidenceResult).where(BiologicalEvidenceResult.result_id.in_(snapshot.selected_result_ids_json))).all() if snapshot.selected_result_ids_json else []
    by_id = {r.result_id:r for r in results}
    if set(by_id) != set(snapshot.selected_result_ids_json):
        raise HTTPException(409, "Snapshot references missing results")
    decision_digests = {x.get("result_id"):x.get("result_digest") for x in snapshot.decision_records_json}
    for rid in snapshot.selected_result_ids_json:
        if by_id[rid].input_digest != decision_digests.get(rid) or not _evidence_result_payload(by_id[rid], db).get("input_digest_valid"):
            raise HTTPException(409, "Snapshot contains stale or invalid result digest")
    report = build_preflight(results, snapshot.snapshot_id, snapshot.snapshot_digest)
    package_digest = sha256_hex(canonical_json(report["input_package"]))
    row = BiologicalEvidenceSynthesisPreflightPackage(package_id=package_id, snapshot_id=snapshot_id, snapshot_digest=snapshot.snapshot_digest, preflight_status=report["preflight_status"], report_json=report, package_digest=package_digest, created_by=actor.username)
    db.add(row)
    try:
        add_audit(db, action="evidence_synthesis.preflight_package_created", resource_type="evidence_synthesis_preflight_package", resource_id=package_id, reason="Snapshot-bound synthesis input package created; no statistical analysis executed", actor_id=actor.username, details={"snapshot_id":snapshot_id,"preflight_status":report["preflight_status"],"package_digest":package_digest})
        db.commit(); db.refresh(row)
    except IntegrityError:
        db.rollback(); raise HTTPException(409, "Could not store preflight package")
    return {"package_id":row.package_id,"snapshot_id":row.snapshot_id,"preflight_status":row.preflight_status,"package_digest":row.package_digest,"report":row.report_json,"immutable":True,"analysis_executed":False,"meta_analysis_performed":False}


@app.get("/biological-network/evidence-synthesis/preflight-packages/{package_id}", tags=["evidence-synthesis", "preflight"])
def get_synthesis_preflight_package(package_id: str, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    row = db.get(BiologicalEvidenceSynthesisPreflightPackage, package_id)
    if row is None: raise HTTPException(404, "Preflight package not found")
    digest_valid = row.package_digest == sha256_hex(canonical_json(row.report_json["input_package"]))
    return {"package_id":row.package_id,"snapshot_id":row.snapshot_id,"snapshot_digest":row.snapshot_digest,"preflight_status":row.preflight_status,"package_digest":row.package_digest,"package_digest_valid":digest_valid,"report":row.report_json,"immutable":True,"analysis_executed":False,"meta_analysis_performed":False}


@app.post("/biological-network/evidence-synthesis/preflight-packages/{package_id}/execute-descriptive", status_code=201, tags=["evidence-synthesis", "execution"])
def execute_synthesis_descriptive(package_id: str, execution_id: str = Body(embed=True, min_length=3, max_length=120), db: Session = Depends(get_session), actor: Actor = Depends(require_roles("curator", "admin"))):
    if db.get(BiologicalEvidenceSynthesisExecution, execution_id):
        raise HTTPException(409, "Execution ID already exists")
    package = db.get(BiologicalEvidenceSynthesisPreflightPackage, package_id)
    if package is None: raise HTTPException(404, "Preflight package not found")
    report = package.report_json
    input_package = report.get("input_package") or {}
    if package.package_digest != sha256_hex(canonical_json(input_package)):
        raise HTTPException(409, "Preflight package digest is invalid")
    snapshot = db.get(BiologicalEvidenceSynthesisProtocolSelectionSnapshot, package.snapshot_id)
    if snapshot is None or snapshot.snapshot_digest != package.snapshot_digest:
        raise HTTPException(409, "Snapshot binding is missing or stale")
    selection_basis = {"protocol_version_id": snapshot.protocol_version_id, "protocol_digest": snapshot.protocol_digest, "plan_id": snapshot.plan_id, "plan_digest": snapshot.plan_digest, "selected_results": [{"result_id": rid, "result_digest": next((x.get("result_digest") for x in snapshot.decision_records_json if x.get("result_id") == rid), None)} for rid in sorted(snapshot.selected_result_ids_json)], "decision_records": snapshot.decision_records_json}
    selection_digest = sha256_hex(canonical_json(selection_basis))
    snapshot_basis = {"snapshot_id": snapshot.snapshot_id, **selection_basis, "selection_digest": selection_digest}
    if selection_digest != snapshot.selection_digest or sha256_hex(canonical_json(snapshot_basis)) != snapshot.snapshot_digest:
        raise HTTPException(409, "Snapshot or selection digest is invalid")
    plan = db.get(BiologicalEvidenceSynthesisAnalysisPlan, snapshot.plan_id)
    protocol = db.get(BiologicalEvidenceSynthesisProtocolVersion, snapshot.protocol_version_id)
    if plan is None or protocol is None or not _protocol_digest_valid(protocol):
        raise HTTPException(409, "Protocol or finalized analysis plan is missing or invalid")
    plan_basis = {"plan_id": plan.plan_id, "protocol_version_id": plan.protocol_version_id, "protocol_digest": plan.protocol_digest, "synthesis_approach": plan.synthesis_approach, "planned_effect_measures": plan.planned_effect_measures_json, "statistical_model": plan.statistical_model, "heterogeneity_methods": plan.heterogeneity_methods_json, "missing_data_strategy": plan.missing_data_strategy, "missing_data_assumptions": plan.missing_data_assumptions, "dependence_handling": plan.dependence_handling, "unit_harmonization": plan.unit_harmonization, "subgroup_plan": plan.subgroup_plan_json, "sensitivity_plan": plan.sensitivity_plan_json, "small_study_effects_plan": plan.small_study_effects_plan, "multiplicity_plan": plan.multiplicity_plan, "planned_software": plan.planned_software, "analysis_code_digest": plan.analysis_code_digest, "plan_status": plan.plan_status}
    if plan.plan_digest != snapshot.plan_digest or plan.plan_digest != sha256_hex(canonical_json(plan_basis)) or plan.protocol_digest != snapshot.protocol_digest or plan.protocol_version_id != protocol.protocol_version_id:
        raise HTTPException(409, "Analysis plan digest or protocol binding is invalid")
    if input_package.get("snapshot_digest") != snapshot.snapshot_digest:
        raise HTTPException(409, "Input package is not bound to the current snapshot digest")
    current_results = db.scalars(select(BiologicalEvidenceResult).where(BiologicalEvidenceResult.result_id.in_(snapshot.selected_result_ids_json))).all() if snapshot.selected_result_ids_json else []
    current_by_id = {r.result_id: r for r in current_results}
    if set(current_by_id) != set(snapshot.selected_result_ids_json):
        raise HTTPException(409, "Snapshot references missing evidence results")
    result_digest_map = {x.get("result_id"): x.get("result_digest") for x in snapshot.decision_records_json}
    for rid in snapshot.selected_result_ids_json:
        if current_by_id[rid].input_digest != result_digest_map.get(rid) or not _evidence_result_payload(current_by_id[rid], db).get("input_digest_valid"):
            raise HTTPException(409, "A selected evidence result has a stale or invalid digest")
    try:
        plan_data = {"plan_status": plan.plan_status, "synthesis_approach": plan.synthesis_approach, "planned_effect_measures": plan.planned_effect_measures_json}
        output = execute_descriptive(report, plan_data)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    output_digest = sha256_hex(canonical_json(output))
    def _version(name: str) -> str:
        try: return package_version(name)
        except PackageNotFoundError: return "not-installed"
    software = {"application_version": "4.63.0", "python": sys.version.split()[0], "platform": platform.platform(), "sqlalchemy": _version("SQLAlchemy"), "numpy": _version("numpy"), "scipy": _version("scipy")}
    parameters = {"method": EXECUTION_METHOD, "method_version": EXECUTION_METHOD_VERSION, "aggregation_unit": "extracted_result_record", "variance_rule": "no_variance_derivation", "unit_conversion": False, "imputation": False, "inferential_analysis": False, "random_seed": None}
    row = BiologicalEvidenceSynthesisExecution(execution_id=execution_id, package_id=package.package_id, package_digest=package.package_digest, snapshot_id=snapshot.snapshot_id, snapshot_digest=snapshot.snapshot_digest, protocol_version_id=protocol.protocol_version_id, protocol_digest=protocol.protocol_digest, plan_id=plan.plan_id, plan_digest=plan.plan_digest, method=EXECUTION_METHOD, method_version=EXECUTION_METHOD_VERSION, software_versions_json=software, parameters_json=parameters, output_json=output, output_digest=output_digest, execution_status=output["execution_status"], created_by=actor.username)
    db.add(row)
    try:
        add_audit(db, action="evidence_synthesis.descriptive_execution_created", resource_type="evidence_synthesis_execution", resource_id=execution_id, reason="Restricted descriptive execution bound to immutable input, protocol and plan digests", actor_id=actor.username, details={"package_id":package_id,"package_digest":package.package_digest,"snapshot_id":snapshot.snapshot_id,"plan_id":plan.plan_id,"output_digest":output_digest,"method":EXECUTION_METHOD})
        db.commit(); db.refresh(row)
    except IntegrityError:
        db.rollback(); raise HTTPException(409, "Could not store immutable synthesis execution")
    return {"execution_id":row.execution_id,"execution_status":row.execution_status,"package_id":row.package_id,"package_digest":row.package_digest,"snapshot_id":row.snapshot_id,"protocol_version_id":row.protocol_version_id,"plan_id":row.plan_id,"plan_digest":row.plan_digest,"method":row.method,"method_version":row.method_version,"software_versions":row.software_versions_json,"parameters":row.parameters_json,"output":row.output_json,"output_digest":row.output_digest,"immutable":True,"meta_analysis_performed":False}


@app.get("/biological-network/evidence-synthesis/executions/{execution_id}", tags=["evidence-synthesis", "execution"])
def get_synthesis_execution(execution_id: str, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    row = db.get(BiologicalEvidenceSynthesisExecution, execution_id)
    if row is None: raise HTTPException(404, "Synthesis execution not found")
    valid = row.output_digest == sha256_hex(canonical_json(row.output_json))
    return {"execution_id":row.execution_id,"execution_status":row.execution_status,"package_id":row.package_id,"package_digest":row.package_digest,"snapshot_id":row.snapshot_id,"snapshot_digest":row.snapshot_digest,"protocol_version_id":row.protocol_version_id,"protocol_digest":row.protocol_digest,"plan_id":row.plan_id,"plan_digest":row.plan_digest,"method":row.method,"method_version":row.method_version,"software_versions":row.software_versions_json,"parameters":row.parameters_json,"output":row.output_json,"output_digest":row.output_digest,"output_digest_valid":valid,"created_by":row.created_by,"created_at":_iso(row.created_at),"immutable":True,"meta_analysis_performed":row.method != EXECUTION_METHOD}


# ---- V4.21.0: human-adjudicated synthesis eligibility screening ----
# ---- V4.22.0: small-sample inference and alternative tau-squared estimators ----
@app.post("/biological-network/evidence-synthesis/preflight-packages/{package_id}/eligibility-reviews", status_code=201, tags=["evidence-synthesis", "eligibility"])
def create_synthesis_eligibility_review(package_id: str, payload: dict[str, Any] = Body(...), db: Session = Depends(get_session), actor: Actor = Depends(require_roles("curator", "admin"))):
    review_id = payload.get("review_id")
    adjudications = payload.get("adjudications")
    if not isinstance(review_id, str) or not 3 <= len(review_id) <= 120:
        raise HTTPException(422, "review_id must contain 3 to 120 characters")
    if db.get(BiologicalEvidenceSynthesisEligibilityReview, review_id):
        raise HTTPException(409, "Eligibility review ID already exists")
    if not isinstance(adjudications, list):
        raise HTTPException(422, "adjudications must be an array")
    package = db.get(BiologicalEvidenceSynthesisPreflightPackage, package_id)
    if package is None:
        raise HTTPException(404, "Preflight package not found")
    input_package = (package.report_json or {}).get("input_package") or {}
    if package.package_digest != sha256_hex(canonical_json(input_package)):
        raise HTTPException(409, "Preflight package digest is invalid")
    snapshot = db.get(BiologicalEvidenceSynthesisProtocolSelectionSnapshot, package.snapshot_id)
    if snapshot is None or snapshot.snapshot_digest != package.snapshot_digest:
        raise HTTPException(409, "Snapshot binding is missing or stale")
    selection_basis = {"protocol_version_id": snapshot.protocol_version_id, "protocol_digest": snapshot.protocol_digest, "plan_id": snapshot.plan_id, "plan_digest": snapshot.plan_digest, "selected_results": [{"result_id": rid, "result_digest": next((x.get("result_digest") for x in snapshot.decision_records_json if x.get("result_id") == rid), None)} for rid in sorted(snapshot.selected_result_ids_json)], "decision_records": snapshot.decision_records_json}
    selection_digest = sha256_hex(canonical_json(selection_basis))
    snapshot_basis = {"snapshot_id": snapshot.snapshot_id, **selection_basis, "selection_digest": selection_digest}
    if selection_digest != snapshot.selection_digest or sha256_hex(canonical_json(snapshot_basis)) != snapshot.snapshot_digest:
        raise HTTPException(409, "Snapshot or selection digest is invalid")
    if input_package.get("snapshot_digest") != snapshot.snapshot_digest:
        raise HTTPException(409, "Input package is not bound to the current snapshot digest")
    package_result_ids = {x.get("result_id") for x in input_package.get("results", [])}
    if package_result_ids != set(snapshot.selected_result_ids_json):
        raise HTTPException(409, "Input package result selection does not match the frozen snapshot")
    current_results = db.scalars(select(BiologicalEvidenceResult).where(BiologicalEvidenceResult.result_id.in_(snapshot.selected_result_ids_json))).all() if snapshot.selected_result_ids_json else []
    current_by_id = {r.result_id: r for r in current_results}
    if set(current_by_id) != set(snapshot.selected_result_ids_json):
        raise HTTPException(409, "Snapshot references missing evidence results")
    result_digest_map = {x.get("result_id"): x.get("result_digest") for x in snapshot.decision_records_json}
    for rid in snapshot.selected_result_ids_json:
        if current_by_id[rid].input_digest != result_digest_map.get(rid) or not _evidence_result_payload(current_by_id[rid], db).get("input_digest_valid"):
            raise HTTPException(409, "A selected evidence result has a stale or invalid digest")
    try:
        review = validate_and_assess(package.report_json, adjudications)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    review["review_id"] = review_id
    review["package_id"] = package.package_id
    review["package_digest"] = package.package_digest
    review_digest = sha256_hex(canonical_json(review))
    row = BiologicalEvidenceSynthesisEligibilityReview(review_id=review_id, package_id=package.package_id, package_digest=package.package_digest, review_json=review, review_digest=review_digest, created_by=actor.username)
    db.add(row)
    try:
        add_audit(db, action="evidence_synthesis.eligibility_review_created", resource_type="evidence_synthesis_eligibility_review", resource_id=review_id, reason="Human adjudication of study unit, arm structure, variance reporting and conservative method eligibility", actor_id=actor.username, details={"package_id":package_id,"package_digest":package.package_digest,"review_digest":review_digest,"candidate_group_count":review["candidate_group_count"],"meta_analysis_authorized":False})
        db.commit(); db.refresh(row)
    except IntegrityError:
        db.rollback(); raise HTTPException(409, "Could not store immutable eligibility review")
    return {"review_id":row.review_id,"package_id":row.package_id,"package_digest":row.package_digest,"review":row.review_json,"review_digest":row.review_digest,"immutable":True,"meta_analysis_authorized":False}


@app.get("/biological-network/evidence-synthesis/eligibility-reviews/{review_id}", tags=["evidence-synthesis", "eligibility"])
def get_synthesis_eligibility_review(review_id: str, db: Session = Depends(get_session), actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    row = db.get(BiologicalEvidenceSynthesisEligibilityReview, review_id)
    if row is None:
        raise HTTPException(404, "Eligibility review not found")
    valid = row.review_digest == sha256_hex(canonical_json(row.review_json))
    return {"review_id":row.review_id,"package_id":row.package_id,"package_digest":row.package_digest,"review":row.review_json,"review_digest":row.review_digest,"review_digest_valid":valid,"created_by":row.created_by,"created_at":_iso(row.created_at),"immutable":True,"meta_analysis_authorized":False}


@app.post("/biological-network/evidence-synthesis/eligibility-reviews/{review_id}/execute-meta-analysis", status_code=201, tags=["evidence-synthesis", "meta-analysis"])
def execute_synthesis_meta_analysis(review_id: str, payload: dict[str, Any] = Body(...), db: Session = Depends(get_session), actor: Actor = Depends(require_roles("curator", "admin"))):
    execution_id = payload.get("execution_id")
    group_id = payload.get("group_id")
    method = payload.get("method")
    inference_method = payload.get("inference_method")
    prediction_interval = payload.get("prediction_interval", False)
    if not isinstance(execution_id, str) or not 3 <= len(execution_id) <= 120:
        raise HTTPException(422, "execution_id must contain 3 to 120 characters")
    if not isinstance(group_id, str) or not 1 <= len(group_id) <= 120:
        raise HTTPException(422, "group_id must be a non-empty string")
    if not isinstance(method, str) or method not in {METHOD_COMMON, METHOD_RANDOM_DL, METHOD_RANDOM_REML, METHOD_RANDOM_PM}:
        raise HTTPException(422, "method must be common_effect_inverse_variance, random_effects_dersimonian_laird, random_effects_reml or random_effects_paule_mandel")
    if inference_method is not None and (not isinstance(inference_method, str) or inference_method not in {"normal_wald", "hartung_knapp", "modified_hartung_knapp"}):
        raise HTTPException(422, "inference_method must be normal_wald, hartung_knapp or modified_hartung_knapp")
    if not isinstance(prediction_interval, bool):
        raise HTTPException(422, "prediction_interval must be a boolean")
    if db.get(BiologicalEvidenceSynthesisExecution, execution_id):
        raise HTTPException(409, "Execution ID already exists")
    review_row = db.get(BiologicalEvidenceSynthesisEligibilityReview, review_id)
    if review_row is None:
        raise HTTPException(404, "Eligibility review not found")
    if review_row.review_digest != sha256_hex(canonical_json(review_row.review_json)):
        raise HTTPException(409, "Eligibility review digest is invalid")
    package = db.get(BiologicalEvidenceSynthesisPreflightPackage, review_row.package_id)
    if package is None:
        raise HTTPException(409, "Eligibility review input package is missing")
    report = package.report_json
    input_package = report.get("input_package") or {}
    if package.package_digest != sha256_hex(canonical_json(input_package)) or review_row.package_digest != package.package_digest:
        raise HTTPException(409, "Preflight package or eligibility-review package binding is invalid")
    snapshot = db.get(BiologicalEvidenceSynthesisProtocolSelectionSnapshot, package.snapshot_id)
    if snapshot is None or snapshot.snapshot_digest != package.snapshot_digest:
        raise HTTPException(409, "Snapshot binding is missing or stale")
    selection_basis = {"protocol_version_id": snapshot.protocol_version_id, "protocol_digest": snapshot.protocol_digest, "plan_id": snapshot.plan_id, "plan_digest": snapshot.plan_digest, "selected_results": [{"result_id": rid, "result_digest": next((x.get("result_digest") for x in snapshot.decision_records_json if x.get("result_id") == rid), None)} for rid in sorted(snapshot.selected_result_ids_json)], "decision_records": snapshot.decision_records_json}
    selection_digest = sha256_hex(canonical_json(selection_basis))
    snapshot_basis = {"snapshot_id": snapshot.snapshot_id, **selection_basis, "selection_digest": selection_digest}
    if selection_digest != snapshot.selection_digest or sha256_hex(canonical_json(snapshot_basis)) != snapshot.snapshot_digest:
        raise HTTPException(409, "Snapshot or selection digest is invalid")
    plan = db.get(BiologicalEvidenceSynthesisAnalysisPlan, snapshot.plan_id)
    protocol = db.get(BiologicalEvidenceSynthesisProtocolVersion, snapshot.protocol_version_id)
    if plan is None or protocol is None or not _protocol_digest_valid(protocol):
        raise HTTPException(409, "Protocol or finalized analysis plan is missing or invalid")
    plan_basis = {"plan_id": plan.plan_id, "protocol_version_id": plan.protocol_version_id, "protocol_digest": plan.protocol_digest, "synthesis_approach": plan.synthesis_approach, "planned_effect_measures": plan.planned_effect_measures_json, "statistical_model": plan.statistical_model, "heterogeneity_methods": plan.heterogeneity_methods_json, "missing_data_strategy": plan.missing_data_strategy, "missing_data_assumptions": plan.missing_data_assumptions, "dependence_handling": plan.dependence_handling, "unit_harmonization": plan.unit_harmonization, "subgroup_plan": plan.subgroup_plan_json, "sensitivity_plan": plan.sensitivity_plan_json, "small_study_effects_plan": plan.small_study_effects_plan, "multiplicity_plan": plan.multiplicity_plan, "planned_software": plan.planned_software, "analysis_code_digest": plan.analysis_code_digest, "plan_status": plan.plan_status}
    if plan.plan_digest != snapshot.plan_digest or plan.plan_digest != sha256_hex(canonical_json(plan_basis)) or plan.protocol_digest != snapshot.protocol_digest or plan.protocol_version_id != protocol.protocol_version_id:
        raise HTTPException(409, "Analysis plan digest or protocol binding is invalid")
    if input_package.get("snapshot_digest") != snapshot.snapshot_digest:
        raise HTTPException(409, "Input package is not bound to the current snapshot digest")
    package_result_ids = {x.get("result_id") for x in input_package.get("results", [])}
    if package_result_ids != set(snapshot.selected_result_ids_json):
        raise HTTPException(409, "Input package result selection does not match the frozen snapshot")
    current_results = db.scalars(select(BiologicalEvidenceResult).where(BiologicalEvidenceResult.result_id.in_(snapshot.selected_result_ids_json))).all() if snapshot.selected_result_ids_json else []
    current_by_id = {r.result_id: r for r in current_results}
    if set(current_by_id) != set(snapshot.selected_result_ids_json):
        raise HTTPException(409, "Snapshot references missing evidence results")
    result_digest_map = {x.get("result_id"): x.get("result_digest") for x in snapshot.decision_records_json}
    for rid in snapshot.selected_result_ids_json:
        if current_by_id[rid].input_digest != result_digest_map.get(rid) or not _evidence_result_payload(current_by_id[rid], db).get("input_digest_valid"):
            raise HTTPException(409, "A selected evidence result has a stale or invalid digest")
    package_report = {**report, "package_digest": package.package_digest}
    eligibility_review = {"package_digest": review_row.package_digest, "review": review_row.review_json}
    plan_data = {"plan_status": plan.plan_status, "synthesis_approach": plan.synthesis_approach, "statistical_model": plan.statistical_model, "planned_effect_measures": plan.planned_effect_measures_json, "dependence_handling": plan.dependence_handling, "unit_harmonization": plan.unit_harmonization, "heterogeneity_methods": plan.heterogeneity_methods_json, "sensitivity_plan": plan.sensitivity_plan_json}
    try:
        output = execute_inverse_variance(package_report, eligibility_review, plan_data, group_id, method, inference_method, prediction_interval)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    output_digest = sha256_hex(canonical_json(output))
    def _version(name: str) -> str:
        try: return package_version(name)
        except PackageNotFoundError: return "not-installed"
    software = {"application_version": "4.63.0", "python": sys.version.split()[0], "platform": platform.platform(), "sqlalchemy": _version("SQLAlchemy"), "numpy": _version("numpy"), "scipy": _version("scipy")}
    parameters = {"method": method, "method_version": META_ANALYSIS_METHOD_VERSION, "group_id": group_id, "eligibility_review_id": review_id, "eligibility_review_digest": review_row.review_digest, "variance_source": "reported_ci_width_normal_approximation", "inference_method": output["confidence_interval_method"], "confidence_interval_distribution": output["confidence_interval"]["distribution"], "heterogeneity_estimator": output["heterogeneity"]["tau_squared_estimator"] or "not_applicable", "prediction_interval_requested": prediction_interval, "prediction_interval_method": output["prediction_interval_95"]["method"] if prediction_interval else None, "unit_conversion": False, "imputation": False, "shared_control_adjustment": False, "random_seed": None}
    row = BiologicalEvidenceSynthesisExecution(execution_id=execution_id, package_id=package.package_id, package_digest=package.package_digest, snapshot_id=snapshot.snapshot_id, snapshot_digest=snapshot.snapshot_digest, protocol_version_id=protocol.protocol_version_id, protocol_digest=protocol.protocol_digest, plan_id=plan.plan_id, plan_digest=plan.plan_digest, method=method, method_version=META_ANALYSIS_METHOD_VERSION, software_versions_json=software, parameters_json=parameters, output_json=output, output_digest=output_digest, execution_status="completed_with_restrictions", created_by=actor.username)
    db.add(row)
    try:
        add_audit(db, action="evidence_synthesis.meta_analysis_execution_created", resource_type="evidence_synthesis_execution", resource_id=execution_id, reason="Restricted inverse-variance meta-analysis bound to immutable package, review, snapshot, protocol and plan digests", actor_id=actor.username, details={"review_id":review_id,"package_id":package.package_id,"package_digest":package.package_digest,"snapshot_id":snapshot.snapshot_id,"plan_id":plan.plan_id,"group_id":group_id,"method":method,"output_digest":output_digest})
        db.commit(); db.refresh(row)
    except IntegrityError:
        db.rollback(); raise HTTPException(409, "Could not store immutable meta-analysis execution")
    return {"execution_id":row.execution_id,"execution_status":row.execution_status,"review_id":review_id,"package_id":row.package_id,"package_digest":row.package_digest,"snapshot_id":row.snapshot_id,"protocol_version_id":row.protocol_version_id,"plan_id":row.plan_id,"plan_digest":row.plan_digest,"method":row.method,"method_version":row.method_version,"software_versions":row.software_versions_json,"parameters":row.parameters_json,"output":row.output_json,"output_digest":row.output_digest,"immutable":True,"meta_analysis_performed":True,"clinical_use_authorized":False}


# ---- V4.31.0: synthetic Monte Carlo verification and independent reference checks ----
@app.post("/biological-network/evidence-synthesis/simulation-benchmarks", status_code=201, tags=["evidence-synthesis", "simulation-validation"])
def create_synthesis_simulation_benchmark(
    payload: dict[str, Any] = Body(...),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("curator", "admin")),
):
    unexpected_fields = sorted(set(payload) - {"benchmark_id", "configuration"})
    if unexpected_fields:
        raise HTTPException(422, f"Unsupported request fields: {', '.join(unexpected_fields)}")
    benchmark_id = payload.get("benchmark_id")
    if benchmark_id is None:
        benchmark_id = new_id("synthsim")
    if not isinstance(benchmark_id, str) or not 3 <= len(benchmark_id) <= 120:
        raise HTTPException(422, "benchmark_id must contain 3 to 120 characters")
    if db.get(BiologicalEvidenceSynthesisSimulationBenchmark, benchmark_id):
        raise HTTPException(409, "Simulation benchmark ID already exists")
    configuration = payload.get("configuration", {})
    if not isinstance(configuration, dict):
        raise HTTPException(422, "configuration must be an object")
    try:
        simulation = run_monte_carlo_benchmark(configuration)
        reference = run_reference_cross_validation()
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    report = {
        "monte_carlo": simulation,
        "independent_reference_cross_validation": reference,
        "overall_interpretation": (
            "Synthetic method-validation only. Monte Carlo operating characteristics are conditional "
            "on the declared normal-normal data-generating process. Cross-implementation checks use "
            "one fixed fixture and do not prove universal equivalence."
        ),
        "synthetic_only": True,
        "clinical_use_authorized": False,
    }
    parameters = {
        "data_generating_process": simulation["data_generating_process"],
        "execution": simulation["execution"],
        "simulation_method_version": SIMULATION_METHOD_VERSION,
        "reference_fixture_id": reference["fixture_id"],
        "reference_cross_validation_status": reference["status"],
    }

    def _software_version(name: str) -> str:
        try:
            return package_version(name)
        except PackageNotFoundError:
            return "not-installed"

    software = {
        "application_version": "4.63.0",
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "numpy": _software_version("numpy"),
        "scipy": _software_version("scipy"),
        "statsmodels": _software_version("statsmodels"),
    }
    digest_basis = {
        "benchmark_id": benchmark_id,
        "simulation_method_version": SIMULATION_METHOD_VERSION,
        "parameters": parameters,
        "software_versions": software,
        "result": report,
    }
    benchmark_digest = sha256_hex(canonical_json(digest_basis))
    row = BiologicalEvidenceSynthesisSimulationBenchmark(
        benchmark_id=benchmark_id,
        simulation_method_version=SIMULATION_METHOD_VERSION,
        parameters_json=parameters,
        software_versions_json=software,
        result_json=report,
        benchmark_digest=benchmark_digest,
        benchmark_status="completed",
        created_by=actor.username,
    )
    db.add(row)
    try:
        add_audit(
            db,
            action="evidence_synthesis.synthetic_simulation_benchmark_created",
            resource_type="evidence_synthesis_simulation_benchmark",
            resource_id=benchmark_id,
            reason="Bounded synthetic Monte Carlo operating-characteristic benchmark with independent reference checks",
            actor_id=actor.username,
            details={
                "benchmark_digest": benchmark_digest,
                "simulation_method_version": SIMULATION_METHOD_VERSION,
                "replications": simulation["execution"]["replications"],
                "seed": simulation["execution"]["seed"],
                "reference_cross_validation_status": reference["status"],
            },
        )
        db.commit()
        db.refresh(row)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Could not store immutable simulation benchmark")
    return {
        "benchmark_id": row.benchmark_id,
        "benchmark_status": row.benchmark_status,
        "simulation_method_version": row.simulation_method_version,
        "parameters": row.parameters_json,
        "software_versions": row.software_versions_json,
        "result": row.result_json,
        "benchmark_digest": row.benchmark_digest,
        "immutable": True,
        "synthetic_only": True,
        "clinical_use_authorized": False,
    }


@app.get("/biological-network/evidence-synthesis/simulation-benchmarks/{benchmark_id}", tags=["evidence-synthesis", "simulation-validation"])
def get_synthesis_simulation_benchmark(
    benchmark_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    row = db.get(BiologicalEvidenceSynthesisSimulationBenchmark, benchmark_id)
    if row is None:
        raise HTTPException(404, "Simulation benchmark not found")
    digest_basis = {
        "benchmark_id": row.benchmark_id,
        "simulation_method_version": row.simulation_method_version,
        "parameters": row.parameters_json,
        "software_versions": row.software_versions_json,
        "result": row.result_json,
    }
    digest_valid = row.benchmark_digest == sha256_hex(canonical_json(digest_basis))
    return {
        "benchmark_id": row.benchmark_id,
        "benchmark_status": row.benchmark_status,
        "simulation_method_version": row.simulation_method_version,
        "parameters": row.parameters_json,
        "software_versions": row.software_versions_json,
        "result": row.result_json,
        "benchmark_digest": row.benchmark_digest,
        "benchmark_digest_valid": digest_valid,
        "created_by": row.created_by,
        "created_at": _iso(row.created_at),
        "immutable": True,
        "synthetic_only": True,
        "clinical_use_authorized": False,
    }


# ---- V4.31.0: non-normal and dependence-aware synthetic robustness benchmarks ----
@app.post("/biological-network/evidence-synthesis/robustness-benchmarks", status_code=201, tags=["evidence-synthesis", "simulation-validation"])
def create_synthesis_robustness_benchmark(
    payload: dict[str, Any] = Body(...),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("curator", "admin")),
):
    unexpected_fields = sorted(set(payload) - {"benchmark_id", "configuration"})
    if unexpected_fields:
        raise HTTPException(422, f"Unsupported request fields: {', '.join(unexpected_fields)}")
    benchmark_id = payload.get("benchmark_id") or new_id("synthrob")
    if not isinstance(benchmark_id, str) or not 3 <= len(benchmark_id) <= 120:
        raise HTTPException(422, "benchmark_id must contain 3 to 120 characters")
    if db.get(BiologicalEvidenceSynthesisRobustnessBenchmark, benchmark_id):
        raise HTTPException(409, "Robustness benchmark ID already exists")
    configuration = payload.get("configuration", {})
    if not isinstance(configuration, dict):
        raise HTTPException(422, "configuration must be an object")
    try:
        simulation = run_robustness_benchmark(configuration)
        reference = run_gls_reference_crosscheck()
    except ValueError as exc:
        raise HTTPException(422, str(exc))

    report = {
        "robustness_simulation": simulation,
        "gls_independent_reference_cross_validation": reference,
        "overall_interpretation": (
            "Synthetic robustness benchmark only. Results are conditional on the declared marginal "
            "distributions, covariance structure, and oracle-known heterogeneity. They do not authorize "
            "production pooling or establish biological or clinical validity."
        ),
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }
    parameters = {
        "data_generating_process": simulation["data_generating_process"],
        "execution": simulation["execution"],
        "robustness_method_version": ROBUSTNESS_METHOD_VERSION,
        "gls_reference_status": reference["status"],
    }

    def _software_version(name: str) -> str:
        try:
            return package_version(name)
        except PackageNotFoundError:
            return "not-installed"

    software = {
        "application_version": "4.63.0",
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "numpy": _software_version("numpy"),
        "scipy": _software_version("scipy"),
        "statsmodels": _software_version("statsmodels"),
    }
    digest_basis = {
        "benchmark_id": benchmark_id,
        "robustness_method_version": ROBUSTNESS_METHOD_VERSION,
        "parameters": parameters,
        "software_versions": software,
        "result": report,
    }
    benchmark_digest = sha256_hex(canonical_json(digest_basis))
    row = BiologicalEvidenceSynthesisRobustnessBenchmark(
        benchmark_id=benchmark_id,
        robustness_method_version=ROBUSTNESS_METHOD_VERSION,
        parameters_json=parameters,
        software_versions_json=software,
        result_json=report,
        benchmark_digest=benchmark_digest,
        benchmark_status="completed",
        created_by=actor.username,
    )
    db.add(row)
    try:
        add_audit(
            db,
            action="evidence_synthesis.synthetic_robustness_benchmark_created",
            resource_type="evidence_synthesis_robustness_benchmark",
            resource_id=benchmark_id,
            reason="Bounded synthetic robustness benchmark with declared non-normal marginals and known shared-control covariance",
            actor_id=actor.username,
            details={
                "benchmark_digest": benchmark_digest,
                "robustness_method_version": ROBUSTNESS_METHOD_VERSION,
                "replications": simulation["execution"]["replications"],
                "seed": simulation["execution"]["seed"],
                "gls_reference_status": reference["status"],
                "within_study_dependence": simulation["data_generating_process"]["within_study_dependence"],
            },
        )
        db.commit()
        db.refresh(row)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Could not store immutable robustness benchmark")
    return {
        "benchmark_id": row.benchmark_id,
        "benchmark_status": row.benchmark_status,
        "robustness_method_version": row.robustness_method_version,
        "parameters": row.parameters_json,
        "software_versions": row.software_versions_json,
        "result": row.result_json,
        "benchmark_digest": row.benchmark_digest,
        "immutable": True,
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }


@app.get("/biological-network/evidence-synthesis/robustness-benchmarks/{benchmark_id}", tags=["evidence-synthesis", "simulation-validation"])
def get_synthesis_robustness_benchmark(
    benchmark_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    row = db.get(BiologicalEvidenceSynthesisRobustnessBenchmark, benchmark_id)
    if row is None:
        raise HTTPException(404, "Robustness benchmark not found")
    digest_basis = {
        "benchmark_id": row.benchmark_id,
        "robustness_method_version": row.robustness_method_version,
        "parameters": row.parameters_json,
        "software_versions": row.software_versions_json,
        "result": row.result_json,
    }
    digest_valid = row.benchmark_digest == sha256_hex(canonical_json(digest_basis))
    return {
        "benchmark_id": row.benchmark_id,
        "benchmark_status": row.benchmark_status,
        "robustness_method_version": row.robustness_method_version,
        "parameters": row.parameters_json,
        "software_versions": row.software_versions_json,
        "result": row.result_json,
        "benchmark_digest": row.benchmark_digest,
        "benchmark_digest_valid": digest_valid,
        "created_by": row.created_by,
        "created_at": _iso(row.created_at),
        "immutable": True,
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }


# ---- V4.31.0: small-sample dependence-aware inference and covariance sensitivity ----
@app.post("/biological-network/evidence-synthesis/dependence-inference-benchmarks", status_code=201, tags=["evidence-synthesis", "simulation-validation"])
def create_synthesis_dependence_inference_benchmark(
    payload: dict[str, Any] = Body(...),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("curator", "admin")),
):
    unexpected_fields = sorted(set(payload) - {"benchmark_id", "configuration"})
    if unexpected_fields:
        raise HTTPException(422, f"Unsupported request fields: {', '.join(unexpected_fields)}")
    benchmark_id = payload.get("benchmark_id") or new_id("synthdepinf")
    if not isinstance(benchmark_id, str) or not 3 <= len(benchmark_id) <= 120:
        raise HTTPException(422, "benchmark_id must contain 3 to 120 characters")
    if db.get(BiologicalEvidenceSynthesisDependenceInferenceBenchmark, benchmark_id):
        raise HTTPException(409, "Dependence-inference benchmark ID already exists")
    configuration = payload.get("configuration", {})
    if not isinstance(configuration, dict):
        raise HTTPException(422, "configuration must be an object")
    try:
        simulation = run_dependence_inference_benchmark(configuration)
        reference = run_cr0_reference_crosscheck()
    except ValueError as exc:
        raise HTTPException(422, str(exc))

    report = {
        "dependence_inference_simulation": simulation,
        "cr0_independent_reference_cross_validation": reference,
        "cr2_external_package_validation": {
            "status": "not_executed",
            "reference_package": "R clubSandwich",
            "reason": "Rscript/clubSandwich was not available in the release environment; the CR2 implementation remains experimental and has only fixed-fixture algebraic tests.",
        },
        "overall_interpretation": (
            "Synthetic dependence-aware inference benchmark only. CR2 is restricted to an "
            "intercept-only whitened GLS model with a scalar Satterthwaite approximation. "
            "No production pooling or clinical interpretation is authorized."
        ),
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }
    parameters = {
        "data_generating_process": simulation["data_generating_process"],
        "execution": simulation["execution"],
        "dependence_inference_method_version": DEPENDENCE_INFERENCE_METHOD_VERSION,
        "cr0_reference_status": reference["status"],
        "cr2_external_validation_status": "not_executed",
    }

    def _software_version(name: str) -> str:
        try:
            return package_version(name)
        except PackageNotFoundError:
            return "not-installed"

    software = {
        "application_version": "4.63.0",
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "numpy": _software_version("numpy"),
        "scipy": _software_version("scipy"),
        "statsmodels": _software_version("statsmodels"),
        "Rscript": "not-available-in-release-environment",
    }
    digest_basis = {
        "benchmark_id": benchmark_id,
        "method_version": DEPENDENCE_INFERENCE_METHOD_VERSION,
        "parameters": parameters,
        "software_versions": software,
        "result": report,
    }
    benchmark_digest = sha256_hex(canonical_json(digest_basis))
    row = BiologicalEvidenceSynthesisDependenceInferenceBenchmark(
        benchmark_id=benchmark_id,
        method_version=DEPENDENCE_INFERENCE_METHOD_VERSION,
        parameters_json=parameters,
        software_versions_json=software,
        result_json=report,
        benchmark_digest=benchmark_digest,
        benchmark_status="completed",
        created_by=actor.username,
    )
    db.add(row)
    try:
        add_audit(
            db,
            action="evidence_synthesis.synthetic_dependence_inference_benchmark_created",
            resource_type="evidence_synthesis_dependence_inference_benchmark",
            resource_id=benchmark_id,
            reason="Bounded synthetic cluster-robust inference benchmark with declared true and working covariance structures",
            actor_id=actor.username,
            details={
                "benchmark_digest": benchmark_digest,
                "method_version": DEPENDENCE_INFERENCE_METHOD_VERSION,
                "replications": simulation["execution"]["replications"],
                "seed": simulation["execution"]["seed"],
                "cr0_reference_status": reference["status"],
            },
        )
        db.commit()
        db.refresh(row)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Could not store immutable dependence-inference benchmark")
    return {
        "benchmark_id": row.benchmark_id,
        "benchmark_status": row.benchmark_status,
        "method_version": row.method_version,
        "parameters": row.parameters_json,
        "software_versions": row.software_versions_json,
        "result": row.result_json,
        "benchmark_digest": row.benchmark_digest,
        "immutable": True,
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }


@app.get("/biological-network/evidence-synthesis/dependence-inference-benchmarks/{benchmark_id}", tags=["evidence-synthesis", "simulation-validation"])
def get_synthesis_dependence_inference_benchmark(
    benchmark_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    row = db.get(BiologicalEvidenceSynthesisDependenceInferenceBenchmark, benchmark_id)
    if row is None:
        raise HTTPException(404, "Dependence-inference benchmark not found")
    digest_basis = {
        "benchmark_id": row.benchmark_id,
        "method_version": row.method_version,
        "parameters": row.parameters_json,
        "software_versions": row.software_versions_json,
        "result": row.result_json,
    }
    digest_valid = row.benchmark_digest == sha256_hex(canonical_json(digest_basis))
    return {
        "benchmark_id": row.benchmark_id,
        "benchmark_status": row.benchmark_status,
        "method_version": row.method_version,
        "parameters": row.parameters_json,
        "software_versions": row.software_versions_json,
        "result": row.result_json,
        "benchmark_digest": row.benchmark_digest,
        "benchmark_digest_valid": digest_valid,
        "created_by": row.created_by,
        "created_at": _iso(row.created_at),
        "immutable": True,
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }


# ---- V4.31.0: multilevel dependence models and bounded CR2 validation ----
@app.post("/biological-network/evidence-synthesis/multilevel-inference-benchmarks", status_code=201, tags=["evidence-synthesis", "simulation-validation"])
def create_synthesis_multilevel_inference_benchmark(
    payload: dict[str, Any] = Body(...),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("curator", "admin")),
):
    unexpected_fields = sorted(set(payload) - {"benchmark_id", "configuration"})
    if unexpected_fields:
        raise HTTPException(422, f"Unsupported request fields: {', '.join(unexpected_fields)}")
    benchmark_id = payload.get("benchmark_id") or new_id("synthmultilevel")
    if not isinstance(benchmark_id, str) or not 3 <= len(benchmark_id) <= 120:
        raise HTTPException(422, "benchmark_id must contain 3 to 120 characters")
    if db.get(BiologicalEvidenceSynthesisMultilevelInferenceBenchmark, benchmark_id):
        raise HTTPException(409, "Multilevel-inference benchmark ID already exists")
    configuration = payload.get("configuration", {})
    if not isinstance(configuration, dict):
        raise HTTPException(422, "configuration must be an object")
    try:
        simulation = run_multilevel_inference_benchmark(configuration)
        cr2_reference = run_multilevel_cr2_matrix_reference()
    except ValueError as exc:
        raise HTTPException(422, str(exc))

    report = {
        "multilevel_inference_simulation": simulation,
        "cr2_matrix_reference_crosscheck": cr2_reference,
        "clubSandwich_external_validation": {
            "status": "not_executed",
            "reference_package": "clubSandwich",
            "reference_version": "0.7.0",
            "script": "scripts/validate_cr2_clubsandwich_v426.R",
            "reason": "R/Rscript and a configured clubSandwich installation were not available to execute the external cross-check in this release environment. The independent dense-matrix formula fixture passed; package-level CR2 equivalence remains unverified.",
        },
        "overall_interpretation": (
            "Synthetic-only one-moderator GLS meta-regression benchmark. The data-generating process "
            "contains a study random intercept and correlated within-study sampling errors. Variance "
            "components are not estimated; the working covariance is supplied. CR2 is restricted to "
            "a whitened identity target and coefficient-specific scalar Satterthwaite degrees of freedom. "
            "No dependent-effect pooling or clinical use is authorized."
        ),
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }
    parameters = {
        "data_generating_process": simulation["data_generating_process"],
        "execution": simulation["execution"],
        "multilevel_method_version": MULTILEVEL_METHOD_VERSION,
        "cr2_matrix_reference_status": cr2_reference["status"],
        "clubSandwich_external_validation_status": "not_executed",
    }
    software = {"application_version": "4.63.0", **multilevel_software_versions()}
    digest_basis = {
        "benchmark_id": benchmark_id,
        "method_version": MULTILEVEL_METHOD_VERSION,
        "parameters": parameters,
        "software_versions": software,
        "result": report,
    }
    benchmark_digest = sha256_hex(canonical_json(digest_basis))
    row = BiologicalEvidenceSynthesisMultilevelInferenceBenchmark(
        benchmark_id=benchmark_id,
        method_version=MULTILEVEL_METHOD_VERSION,
        parameters_json=parameters,
        software_versions_json=software,
        result_json=report,
        benchmark_digest=benchmark_digest,
        benchmark_status="completed",
        created_by=actor.username,
    )
    db.add(row)
    try:
        add_audit(
            db,
            action="evidence_synthesis.synthetic_multilevel_inference_benchmark_created",
            resource_type="evidence_synthesis_multilevel_inference_benchmark",
            resource_id=benchmark_id,
            reason="Bounded synthetic one-moderator GLS/RVE benchmark with declared random-intercept and within-study covariance structures",
            actor_id=actor.username,
            details={
                "benchmark_digest": benchmark_digest,
                "method_version": MULTILEVEL_METHOD_VERSION,
                "replications": simulation["execution"]["replications"],
                "seed": simulation["execution"]["seed"],
                "cr2_matrix_reference_status": cr2_reference["status"],
                "clubSandwich_external_validation_status": "not_executed",
            },
        )
        db.commit()
        db.refresh(row)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Could not store immutable multilevel-inference benchmark")
    return {
        "benchmark_id": row.benchmark_id,
        "benchmark_status": row.benchmark_status,
        "method_version": row.method_version,
        "parameters": row.parameters_json,
        "software_versions": row.software_versions_json,
        "result": row.result_json,
        "benchmark_digest": row.benchmark_digest,
        "immutable": True,
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }


@app.get("/biological-network/evidence-synthesis/multilevel-inference-benchmarks/{benchmark_id}", tags=["evidence-synthesis", "simulation-validation"])
def get_synthesis_multilevel_inference_benchmark(
    benchmark_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    row = db.get(BiologicalEvidenceSynthesisMultilevelInferenceBenchmark, benchmark_id)
    if row is None:
        raise HTTPException(404, "Multilevel-inference benchmark not found")
    digest_basis = {
        "benchmark_id": row.benchmark_id,
        "method_version": row.method_version,
        "parameters": row.parameters_json,
        "software_versions": row.software_versions_json,
        "result": row.result_json,
    }
    digest_valid = row.benchmark_digest == sha256_hex(canonical_json(digest_basis))
    return {
        "benchmark_id": row.benchmark_id,
        "benchmark_status": row.benchmark_status,
        "method_version": row.method_version,
        "parameters": row.parameters_json,
        "software_versions": row.software_versions_json,
        "result": row.result_json,
        "benchmark_digest": row.benchmark_digest,
        "benchmark_digest_valid": digest_valid,
        "created_by": row.created_by,
        "created_at": _iso(row.created_at),
        "immutable": True,
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }


# ---- V4.31.0: synthetic REML variance-component and covariance structure benchmarks ----
@app.post("/biological-network/evidence-synthesis/variance-component-benchmarks", status_code=201, tags=["evidence-synthesis", "simulation-validation"])
def create_synthesis_variance_component_benchmark(
    payload: dict[str, Any] = Body(...),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("curator", "admin")),
):
    unexpected_fields = sorted(set(payload) - {"benchmark_id", "configuration"})
    if unexpected_fields:
        raise HTTPException(422, f"Unsupported request fields: {', '.join(unexpected_fields)}")
    benchmark_id = payload.get("benchmark_id") or new_id("synthvariance")
    if not isinstance(benchmark_id, str) or not 3 <= len(benchmark_id) <= 120:
        raise HTTPException(422, "benchmark_id must contain 3 to 120 characters")
    if db.get(BiologicalEvidenceSynthesisVarianceComponentBenchmark, benchmark_id):
        raise HTTPException(409, "Variance-component benchmark ID already exists")
    configuration = payload.get("configuration", {})
    if not isinstance(configuration, dict):
        raise HTTPException(422, "configuration must be an object")
    try:
        simulation = run_variance_component_benchmark(configuration)
        reml_reference = run_reml_dense_reference_fixture()
        estimation_reference = run_reml_estimation_reference_fixture()
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    if reml_reference["status"] != "passed":
        raise HTTPException(500, "Independent dense REML formula cross-check failed")

    report = {
        "variance_component_simulation": simulation,
        "dense_reml_reference_crosscheck": reml_reference,
        "metafor_estimation_fixture": estimation_reference,
        "metafor_external_validation": {
            "status": "not_executed",
            "reference_package": "metafor",
            "reference_version": "5.2-1",
            "script": "scripts/validate_reml_metafor_v427.R",
            "reason": "R/Rscript and the pinned metafor installation were not available to execute an external package cross-check. The independent dense-matrix REML formula fixture and deterministic interior-parameter fixture passed; package-level equivalence remains unverified.",
        },
        "overall_interpretation": (
            "Synthetic-only profile-REML benchmark for a study random intercept and within-study "
            "compound-symmetric sampling-error correlation. The candidate covariance structures "
            "are independence and compound symmetry under the same fixed-effect design. AICc "
            "comparison is exploratory. No confidence intervals for variance components, real "
            "evidence analysis, dependent-effect production pooling, or clinical use are authorized."
        ),
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }
    parameters = {
        "configuration": validate_variance_component_config(configuration),
        "method_version": VARIANCE_COMPONENT_METHOD_VERSION,
        "simulation_schema": simulation["schema"],
        "dense_reml_reference_status": reml_reference["status"],
        "metafor_estimation_fixture_status": estimation_reference["status"],
        "metafor_external_validation_status": "not_executed",
    }
    software = {"application_version": "4.63.0", **variance_component_software_versions()}
    digest_basis = {
        "benchmark_id": benchmark_id,
        "method_version": VARIANCE_COMPONENT_METHOD_VERSION,
        "parameters": parameters,
        "software_versions": software,
        "result": report,
    }
    benchmark_digest = sha256_hex(canonical_json(digest_basis))
    row = BiologicalEvidenceSynthesisVarianceComponentBenchmark(
        benchmark_id=benchmark_id,
        method_version=VARIANCE_COMPONENT_METHOD_VERSION,
        parameters_json=parameters,
        software_versions_json=software,
        result_json=report,
        benchmark_digest=benchmark_digest,
        benchmark_status="completed",
        created_by=actor.username,
    )
    db.add(row)
    try:
        add_audit(
            db,
            action="evidence_synthesis.synthetic_variance_component_benchmark_created",
            resource_type="evidence_synthesis_variance_component_benchmark",
            resource_id=benchmark_id,
            reason="Synthetic profile-REML estimation of study random-intercept variance and compound-symmetric within-study sampling-error correlation",
            actor_id=actor.username,
            details={
                "benchmark_digest": benchmark_digest,
                "method_version": VARIANCE_COMPONENT_METHOD_VERSION,
                "replications": simulation["execution"]["replications"],
                "seed": simulation["execution"]["seed"],
                "dense_reml_reference_status": reml_reference["status"],
                "metafor_external_validation_status": "not_executed",
            },
        )
        db.commit()
        db.refresh(row)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Could not store immutable variance-component benchmark")
    return {
        "benchmark_id": row.benchmark_id,
        "benchmark_status": row.benchmark_status,
        "method_version": row.method_version,
        "parameters": row.parameters_json,
        "software_versions": row.software_versions_json,
        "result": row.result_json,
        "benchmark_digest": row.benchmark_digest,
        "immutable": True,
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }


@app.get("/biological-network/evidence-synthesis/variance-component-benchmarks/{benchmark_id}", tags=["evidence-synthesis", "simulation-validation"])
def get_synthesis_variance_component_benchmark(
    benchmark_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    row = db.get(BiologicalEvidenceSynthesisVarianceComponentBenchmark, benchmark_id)
    if row is None:
        raise HTTPException(404, "Variance-component benchmark not found")
    digest_basis = {
        "benchmark_id": row.benchmark_id,
        "method_version": row.method_version,
        "parameters": row.parameters_json,
        "software_versions": row.software_versions_json,
        "result": row.result_json,
    }
    digest_valid = row.benchmark_digest == sha256_hex(canonical_json(digest_basis))
    return {
        "benchmark_id": row.benchmark_id,
        "benchmark_status": row.benchmark_status,
        "method_version": row.method_version,
        "parameters": row.parameters_json,
        "software_versions": row.software_versions_json,
        "result": row.result_json,
        "benchmark_digest": row.benchmark_digest,
        "benchmark_digest_valid": digest_valid,
        "created_by": row.created_by,
        "created_at": _iso(row.created_at),
        "immutable": True,
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }


# ---- V4.31.0: profile-likelihood uncertainty and covariance identifiability ----
@app.post("/biological-network/evidence-synthesis/profile-likelihood-benchmarks", status_code=201, tags=["evidence-synthesis", "simulation-validation"])
def create_synthesis_profile_likelihood_benchmark(
    payload: dict[str, Any] = Body(...),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("curator", "admin")),
):
    unexpected_fields = sorted(set(payload) - {"benchmark_id", "configuration"})
    if unexpected_fields:
        raise HTTPException(422, f"Unsupported request fields: {', '.join(unexpected_fields)}")
    benchmark_id = payload.get("benchmark_id") or new_id("synthprofile")
    if not isinstance(benchmark_id, str) or not 3 <= len(benchmark_id) <= 120:
        raise HTTPException(422, "benchmark_id must contain 3 to 120 characters")
    if db.get(BiologicalEvidenceSynthesisProfileLikelihoodBenchmark, benchmark_id):
        raise HTTPException(409, "Profile-likelihood benchmark ID already exists")
    configuration = payload.get("configuration", {})
    if not isinstance(configuration, dict):
        raise HTTPException(422, "configuration must be an object")
    try:
        normalized = validate_profile_likelihood_config(configuration)
        report = run_profile_likelihood_fixture(normalized)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    if report.get("schema") != "medusa.synthetic-profile-likelihood.v1":
        raise HTTPException(500, "Profile-likelihood result schema check failed")

    parameters = {
        "configuration": normalized,
        "method_version": PROFILE_LIKELIHOOD_METHOD_VERSION,
        "result_schema": report["schema"],
        "fixture_id": report["fixture_id"],
        "synthetic_only": True,
    }
    software = {"application_version": "4.63.0", **profile_likelihood_software_versions()}
    digest_basis = {
        "benchmark_id": benchmark_id,
        "method_version": PROFILE_LIKELIHOOD_METHOD_VERSION,
        "parameters": parameters,
        "software_versions": software,
        "result": report,
    }
    benchmark_digest = sha256_hex(canonical_json(digest_basis))
    row = BiologicalEvidenceSynthesisProfileLikelihoodBenchmark(
        benchmark_id=benchmark_id,
        method_version=PROFILE_LIKELIHOOD_METHOD_VERSION,
        parameters_json=parameters,
        software_versions_json=software,
        result_json=report,
        benchmark_digest=benchmark_digest,
        benchmark_status="completed",
        created_by=actor.username,
    )
    db.add(row)
    try:
        add_audit(
            db,
            action="evidence_synthesis.synthetic_profile_likelihood_benchmark_created",
            resource_type="evidence_synthesis_profile_likelihood_benchmark",
            resource_id=benchmark_id,
            reason="Synthetic profile-likelihood intervals and covariance-parameter identifiability diagnostics",
            actor_id=actor.username,
            details={
                "benchmark_digest": benchmark_digest,
                "method_version": PROFILE_LIKELIHOOD_METHOD_VERSION,
                "fixture_id": report["fixture_id"],
                "confidence_level_percent": normalized["confidence_level"],
                "external_validation_status": report["external_validation"]["status"],
                "weak_identification_flag": report["profile_diagnostics"]["weak_identification_flag"],
            },
        )
        db.commit()
        db.refresh(row)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Could not store immutable profile-likelihood benchmark")
    return {
        "benchmark_id": row.benchmark_id,
        "benchmark_status": row.benchmark_status,
        "method_version": row.method_version,
        "parameters": row.parameters_json,
        "software_versions": row.software_versions_json,
        "result": row.result_json,
        "benchmark_digest": row.benchmark_digest,
        "immutable": True,
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }


@app.get("/biological-network/evidence-synthesis/profile-likelihood-benchmarks/{benchmark_id}", tags=["evidence-synthesis", "simulation-validation"])
def get_synthesis_profile_likelihood_benchmark(
    benchmark_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    row = db.get(BiologicalEvidenceSynthesisProfileLikelihoodBenchmark, benchmark_id)
    if row is None:
        raise HTTPException(404, "Profile-likelihood benchmark not found")
    digest_basis = {
        "benchmark_id": row.benchmark_id,
        "method_version": row.method_version,
        "parameters": row.parameters_json,
        "software_versions": row.software_versions_json,
        "result": row.result_json,
    }
    digest_valid = row.benchmark_digest == sha256_hex(canonical_json(digest_basis))
    return {
        "benchmark_id": row.benchmark_id,
        "benchmark_status": row.benchmark_status,
        "method_version": row.method_version,
        "parameters": row.parameters_json,
        "software_versions": row.software_versions_json,
        "result": row.result_json,
        "benchmark_digest": row.benchmark_digest,
        "benchmark_digest_valid": digest_valid,
        "created_by": row.created_by,
        "created_at": _iso(row.created_at),
        "immutable": True,
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }


# Reconstructed V4.84-R–V4.93-R biological research modules are exposed as a
# separately versioned, research-only API namespace. Core V4.63 routes remain unchanged.
from medusa.biology.api import router as biology_router
app.include_router(biology_router)
from medusa.biology.integrated_api import router as integrated_biology_router
app.include_router(integrated_biology_router)
from medusa.transcriptomics.api import router as transcriptomics_router
app.include_router(transcriptomics_router)
def _serialize_synthetic_benchmark_row(row: Any, *, include_result: bool = True) -> dict[str, Any]:
    """Serialize an immutable REML or profile-likelihood synthetic benchmark row."""
    digest_basis = {
        "benchmark_id": row.benchmark_id,
        "method_version": row.method_version,
        "parameters": row.parameters_json,
        "software_versions": row.software_versions_json,
        "result": row.result_json,
    }
    payload: dict[str, Any] = {
        "benchmark_id": row.benchmark_id,
        "benchmark_status": row.benchmark_status,
        "method_version": row.method_version,
        "parameters": row.parameters_json,
        "software_versions": row.software_versions_json,
        "benchmark_digest": row.benchmark_digest,
        "benchmark_digest_valid": row.benchmark_digest == sha256_hex(canonical_json(digest_basis)),
        "created_by": row.created_by,
        "created_at": _iso(row.created_at),
        "immutable": True,
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }
    if include_result:
        payload["result"] = row.result_json
    return payload


@app.get("/biological-network/evidence-synthesis/variance-component-benchmarks", tags=["evidence-synthesis", "simulation-validation"])
def list_synthesis_variance_component_benchmarks(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    rows = db.scalars(
        select(BiologicalEvidenceSynthesisVarianceComponentBenchmark)
        .order_by(BiologicalEvidenceSynthesisVarianceComponentBenchmark.created_at.desc())
        .limit(limit)
    ).all()
    items = [_serialize_synthetic_benchmark_row(row, include_result=True) for row in rows]
    return {"total_returned": len(items), "items": items}


@app.get("/biological-network/evidence-synthesis/profile-likelihood-benchmarks", tags=["evidence-synthesis", "simulation-validation"])
def list_synthesis_profile_likelihood_benchmarks(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    rows = db.scalars(
        select(BiologicalEvidenceSynthesisProfileLikelihoodBenchmark)
        .order_by(BiologicalEvidenceSynthesisProfileLikelihoodBenchmark.created_at.desc())
        .limit(limit)
    ).all()
    items = [_serialize_synthetic_benchmark_row(row, include_result=True) for row in rows]
    return {"total_returned": len(items), "items": items}


@app.get("/biological-network/evidence-synthesis/r-reference-checks", tags=["evidence-synthesis", "simulation-validation"])
def get_synthesis_r_reference_checks(
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    return collect_r_reference_checks()


from medusa.fair.api import router as fair_router
app.include_router(fair_router)
from medusa.bioinformatics.api import router as bioinformatics_router
app.include_router(bioinformatics_router)
from medusa.cellular.api import router as cellular_router
app.include_router(cellular_router)
from medusa.physiology.api import fair_router as physiology_fair_router, router as physiology_router
app.include_router(physiology_router)
app.include_router(physiology_fair_router)
from medusa.interventions.api import fair_router as interventions_fair_router, router as interventions_router
app.include_router(interventions_router)
app.include_router(interventions_fair_router)
