from __future__ import annotations

from dataclasses import asdict
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.orm import Session

from medusa.database import get_session
from medusa.security import Actor, require_roles
from medusa.biology.common import BiologicalContext, EvidenceKind, EvidenceRecord, Observation, Provenance
from medusa.biology.pathway import PathwayGraph, PathwayNode, PathwayEdge
from medusa.biology.nutrient_sensing import NutrientSensingInputs, Signal, interpret as interpret_nutrients
from medusa.biology.bioenergetics import correct_ocr, RedoxMeasurement, interpret_redox
from medusa.biology.mitochondrial_balance import MitochondrialState, MitochondrialRates, simulate as simulate_mitochondria
from medusa.biology.proteostasis import ProteostasisState, FluxEvidence, summarize as summarize_proteostasis
from medusa.biology.senescence import SenescencePanel, MarkerState, evaluate as evaluate_senescence
from medusa.biology.sasp import SASPFactor, SASPClass, SASPProfile
from medusa.biology.extracellular_vesicles import EVTransferEvidence, interpret as interpret_ev
from medusa.biology.interorgan import InterOrganSignal, InterOrganGraph
from medusa.biology.review_gate import BiologicalReviewBundle, assess as assess_review_bundle
from medusa.biology.persistence import append_run, get_run, list_runs, run_to_dict

router = APIRouter(prefix="/biology", tags=["biological-research-integration"])


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ContextIn(StrictModel):
    species: str = Field(min_length=1, max_length=100)
    tissue: str = Field(min_length=1, max_length=120)
    cell_type: str = Field(default="unspecified", min_length=1, max_length=120)
    model_system: str = Field(default="unspecified", min_length=1, max_length=120)
    condition: str = Field(default="unspecified", min_length=1, max_length=200)

    def to_domain(self) -> BiologicalContext:
        return BiologicalContext(**self.model_dump())


class EvidenceIn(StrictModel):
    source_id: str = Field(min_length=1, max_length=300)
    evidence_kind: Literal["review", "observational", "perturbation", "genetic_perturbation", "pharmacological_perturbation", "rescue", "independent_validation"]
    context: ContextIn
    assay_or_design: str = Field(min_length=1, max_length=300)
    result_summary: str = Field(min_length=1, max_length=2000)
    limitations: str = Field(min_length=1, max_length=2000)
    independent: bool = False

    def to_domain(self) -> EvidenceRecord:
        return EvidenceRecord(self.source_id, EvidenceKind(self.evidence_kind), self.context.to_domain(),
                              self.assay_or_design, self.result_summary, self.limitations, self.independent)


class ObservationIn(StrictModel):
    code: str = Field(min_length=1, max_length=120)
    value: float
    unit: str = Field(min_length=1, max_length=60)
    provenance: Literal["observed", "derived", "estimated", "simulated"]
    context: ContextIn
    assay_id: str | None = Field(default=None, max_length=120)
    source_id: str | None = Field(default=None, max_length=300)
    model_version: str | None = Field(default=None, max_length=80)
    uncertainty: float | None = Field(default=None, ge=0)

    def to_domain(self) -> Observation:
        return Observation(self.code, self.value, self.unit, Provenance(self.provenance),
                           self.context.to_domain(), self.assay_id, self.source_id,
                           self.model_version, self.uncertainty)


class RunBase(StrictModel):
    run_id: str | None = Field(default=None, min_length=3, max_length=120)
    data_scope: Literal["synthetic_only"] = "synthetic_only"


class PathwayNodeIn(StrictModel):
    node_id: str = Field(min_length=1, max_length=120)
    label: str = Field(min_length=1, max_length=200)
    level: Literal["gene", "transcript", "protein", "complex", "process", "phenotype"]
    context: ContextIn
    compartment: str = Field(default="unspecified", max_length=120)


class PathwayEdgeIn(StrictModel):
    source: str
    target: str
    relation: Literal["activates", "inhibits", "modifies", "translocates", "binds", "associates", "co_occurs"]
    evidence: EvidenceIn
    direction: Literal["directed", "undirected"] = "directed"
    causal_claim: bool = False


class PathwayRunIn(RunBase):
    nodes: list[PathwayNodeIn] = Field(min_length=1, max_length=500)
    edges: list[PathwayEdgeIn] = Field(default_factory=list, max_length=2000)


class NutrientSensingIn(RunBase):
    energy_status: Literal["low", "adequate", "high", "unknown"]
    nutrient_status: Literal["low", "adequate", "high", "unknown"]
    growth_factor_status: Literal["low", "adequate", "high", "unknown"]
    oxygen_status: Literal["low", "adequate", "high", "unknown"] = "unknown"
    stress_status: Literal["low", "adequate", "high", "unknown"] = "unknown"


class OCRIn(RunBase):
    total_ocr: float = Field(ge=0)
    non_mitochondrial_ocr: float = Field(ge=0)
    rate_unit: str = Field(min_length=1, max_length=80)
    normalization_denominator: float | None = Field(default=None, gt=0)
    normalization_basis: str | None = Field(default=None, max_length=120)


class RedoxMeasurementIn(StrictModel):
    code: str = Field(min_length=1, max_length=120)
    value: float
    unit: str = Field(min_length=1, max_length=60)
    assay: str = Field(min_length=1, max_length=200)
    biological_compartment: str = Field(min_length=1, max_length=120)
    context_note: str = Field(min_length=1, max_length=1000)


class RedoxIn(RunBase):
    measurements: list[RedoxMeasurementIn] = Field(default_factory=list, max_length=500)


class MitochondrialInitialIn(StrictModel):
    healthy_pool: float = Field(ge=0)
    damaged_pool: float = Field(ge=0)
    fragmentation_proxy: float = Field(default=0.5, ge=0, le=1)


class MitochondrialRatesIn(StrictModel):
    biogenesis: float = Field(ge=0)
    damage: float = Field(ge=0)
    repair: float = Field(ge=0)
    mitophagy: float = Field(ge=0)
    fission: float = Field(ge=0)
    fusion: float = Field(ge=0)


class MitochondrialSimIn(RunBase):
    initial: MitochondrialInitialIn
    rates: MitochondrialRatesIn
    duration: float = Field(gt=0, le=3650)
    dt: float = Field(default=0.01, gt=0, le=10)

    @model_validator(mode="after")
    def bound_point_count(self):
        if self.duration / self.dt > 100_000:
            raise ValueError("duration/dt would exceed 100,000 simulation steps")
        return self


class ProteostasisIn(RunBase):
    misfolded_protein_burden_proxy: float = Field(ge=0)
    chaperone_capacity_proxy: float = Field(ge=0)
    degradation_capacity_proxy: float = Field(ge=0)
    synthesis_load_proxy: float = Field(ge=0)
    flux_evidence: Literal["none", "static_marker", "time_course", "inhibitor_controlled", "orthogonal_assay"]


class SenescenceIn(RunBase):
    persistent_cell_cycle_arrest: Literal["positive", "negative", "unknown"]
    p53_response: Literal["positive", "negative", "unknown"]
    p21: Literal["positive", "negative", "unknown"]
    p16: Literal["positive", "negative", "unknown"]
    rb_pathway_suppression_of_e2f: Literal["positive", "negative", "unknown"]
    persistent_damage_response: Literal["positive", "negative", "unknown"]
    senescence_associated_beta_gal: Literal["positive", "negative", "unknown"]
    lamin_b1_loss: Literal["positive", "negative", "unknown"]
    sasps_detected: Literal["positive", "negative", "unknown"]


class SASPFactorIn(StrictModel):
    analyte: str = Field(min_length=1, max_length=120)
    value: float
    unit: str = Field(min_length=1, max_length=60)
    factor_class: Literal["cytokine", "chemokine", "protease", "extracellular_matrix_regulator", "growth_factor", "other"]
    assay: str = Field(min_length=1, max_length=200)
    evidence: EvidenceIn


class SASPIn(RunBase):
    context: ContextIn
    factors: list[SASPFactorIn] = Field(min_length=1, max_length=500)


class EVIn(RunBase):
    source_context: ContextIn
    recipient_context: ContextIn
    isolation_method: str = Field(min_length=1, max_length=300)
    characterization_methods: list[str] = Field(min_length=1, max_length=30)
    cargo_detected: bool
    uptake_evidence: bool
    functional_readout: bool
    perturbation_or_depletion_control: bool
    contaminant_controls: bool
    evidence: list[EvidenceIn] = Field(min_length=1, max_length=100)


class InterOrganSignalIn(StrictModel):
    sender_organ: str = Field(min_length=1, max_length=120)
    receiver_organ: str = Field(min_length=1, max_length=120)
    mediator: str = Field(min_length=1, max_length=160)
    source_context: ContextIn
    receiver_context: ContextIn
    evidence: EvidenceIn
    relation: str = Field(default="candidate_communication", max_length=100)
    causal_claim: bool = False


class InterOrganIn(RunBase):
    signals: list[InterOrganSignalIn] = Field(min_length=1, max_length=500)
    origin: str = Field(min_length=1, max_length=120)
    destination: str = Field(min_length=1, max_length=120)


class ReviewGateIn(RunBase):
    bundle_id: str = Field(min_length=1, max_length=120)
    context: ContextIn
    evidence: list[EvidenceIn] = Field(default_factory=list, max_length=500)
    observations: list[ObservationIn] = Field(default_factory=list, max_length=2000)
    model_outputs: list[ObservationIn] = Field(default_factory=list, max_length=2000)
    claims: list[str] = Field(default_factory=list, max_length=500)
    intended_use: str = "research_exploration"


def _execute(db: Session, actor: Actor, request_id: str | None, *, module_code: str,
             module_version: str, payload: RunBase, input_payload: dict, result: dict):
    row = append_run(db, module_code=module_code, module_version=module_version,
                     input_payload=input_payload, result_payload=result,
                     actor_id=actor.username, request_id=request_id[:160] if request_id else None,
                     run_id=payload.run_id)
    return run_to_dict(row)


def _convert_value_error(exc: Exception):
    raise HTTPException(status_code=422, detail=str(exc)) from exc


MODULES = [
    {"module_code":"pathway_topology","module_version":"4.84.0-R","endpoint":"POST /biology/pathways/validate","scope":"context-bound pathway graph validation"},
    {"module_code":"nutrient_sensing","module_version":"4.85.0-R","endpoint":"POST /biology/nutrient-sensing/interpret","scope":"qualitative AMPK/mTORC1 hypothesis"},
    {"module_code":"senescence_pattern","module_version":"4.86.0-R","endpoint":"POST /biology/senescence/evaluate","scope":"multifeature pattern review"},
    {"module_code":"bioenergetics_ocr","module_version":"4.87.0-R","endpoint":"POST /biology/bioenergetics/ocr","scope":"OCR correction and normalization"},
    {"module_code":"mitochondrial_balance","module_version":"4.88.0-R","endpoint":"POST /biology/mitochondria/simulate","scope":"synthetic mitochondrial pool trajectory"},
    {"module_code":"proteostasis","module_version":"4.89.0-R","endpoint":"POST /biology/proteostasis/summarize","scope":"descriptive proteostasis balance"},
    {"module_code":"sasp_profile","module_version":"4.90.0-R","endpoint":"POST /biology/sasp/describe","scope":"contextual SASP factor profile"},
    {"module_code":"extracellular_vesicle_transfer","module_version":"4.91.0-R","endpoint":"POST /biology/extracellular-vesicles/review","scope":"EV evidence ladder"},
    {"module_code":"interorgan_communication","module_version":"4.92.0-R","endpoint":"POST /biology/interorgan/routes","scope":"candidate topology, not causal chain"},
    {"module_code":"biological_review_gate","module_version":"4.93.0-R","endpoint":"POST /biology/review-gate/assess","scope":"research-only evidence preflight"},
]


@router.get("/modules")
def list_biology_modules(actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    return {"integration_release":"4.93.0-RI1", "core_version":"4.63.0", "modules":MODULES,
            "data_scope":"synthetic_only", "clinical_use_authorized":False,
            "note":"Reconstructed biology branch; module outputs are exploratory and are not biological or clinical validation."}


@router.post("/pathways/validate", status_code=201)
def validate_pathway(payload: PathwayRunIn, db: Session = Depends(get_session),
                     actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
                     x_request_id: str | None = Header(default=None)):
    try:
        nodes = [PathwayNode(n.node_id, n.label, n.level, n.context.to_domain(), n.compartment) for n in payload.nodes]
        edges = [PathwayEdge(e.source, e.target, e.relation, e.evidence.to_domain(), e.direction, e.causal_claim) for e in payload.edges]
        graph = PathwayGraph(nodes, edges)
        result = graph.context_summary()
        result["edge_review"] = [{"source":e.source,"target":e.target,"relation":e.relation,
                                  "causal_claim":e.causal_claim,
                                  "evidence_kind":e.evidence.evidence_kind.value,
                                  "supports_perturbation_inference":e.evidence.supports_perturbation_inference}
                                 for e in graph.edges]
    except ValueError as exc: _convert_value_error(exc)
    return _execute(db, actor, x_request_id, module_code="pathway_topology", module_version="4.84.0-R",
                    payload=payload, input_payload=payload.model_dump(mode="json"), result=result)


@router.post("/nutrient-sensing/interpret", status_code=201)
def nutrient_sensing(payload: NutrientSensingIn, db: Session = Depends(get_session),
                     actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
                     x_request_id: str | None = Header(default=None)):
    inputs = NutrientSensingInputs(Signal(payload.energy_status), Signal(payload.nutrient_status),
        Signal(payload.growth_factor_status), Signal(payload.oxygen_status), Signal(payload.stress_status))
    result = asdict(interpret_nutrients(inputs))
    return _execute(db, actor, x_request_id, module_code="nutrient_sensing", module_version="4.85.0-R",
                    payload=payload, input_payload=payload.model_dump(mode="json"), result=result)


@router.post("/senescence/evaluate", status_code=201)
def senescence(payload: SenescenceIn, db: Session = Depends(get_session),
               actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
               x_request_id: str | None = Header(default=None)):
    try:
        panel = SenescencePanel(**{k:MarkerState(v) for k,v in payload.model_dump(exclude={"run_id","data_scope"}).items()})
        pattern = evaluate_senescence(panel)
        result = asdict(pattern)
        result["supporting_features"] = list(pattern.supporting_features)
        result["contradictory_features"] = list(pattern.contradictory_features)
    except ValueError as exc: _convert_value_error(exc)
    return _execute(db, actor, x_request_id, module_code="senescence_pattern", module_version="4.86.0-R",
                    payload=payload, input_payload=payload.model_dump(mode="json"), result=result)


@router.post("/bioenergetics/ocr", status_code=201)
def bioenergetics_ocr(payload: OCRIn, db: Session = Depends(get_session),
                      actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
                      x_request_id: str | None = Header(default=None)):
    try:
        out = correct_ocr(payload.total_ocr, payload.non_mitochondrial_ocr, payload.rate_unit,
                          payload.normalization_denominator, payload.normalization_basis)
        result = asdict(out)
    except ValueError as exc: _convert_value_error(exc)
    return _execute(db, actor, x_request_id, module_code="bioenergetics_ocr", module_version="4.87.0-R",
                    payload=payload, input_payload=payload.model_dump(mode="json"), result=result)


@router.post("/bioenergetics/redox", status_code=201)
def redox_review(payload: RedoxIn, db: Session = Depends(get_session),
                 actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
                 x_request_id: str | None = Header(default=None)):
    try:
        measurements = [RedoxMeasurement(**m.model_dump()) for m in payload.measurements]
        result = interpret_redox(measurements)
    except ValueError as exc: _convert_value_error(exc)
    return _execute(db, actor, x_request_id, module_code="bioenergetics_ocr", module_version="4.87.0-R",
                    payload=payload, input_payload=payload.model_dump(mode="json"), result=result)


@router.post("/mitochondria/simulate", status_code=201)
def mitochondrial_simulation(payload: MitochondrialSimIn, db: Session = Depends(get_session),
                             actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
                             x_request_id: str | None = Header(default=None)):
    try:
        initial = MitochondrialState(**payload.initial.model_dump())
        rates = MitochondrialRates(**payload.rates.model_dump())
        trajectory = simulate_mitochondria(initial, rates, payload.duration, payload.dt)
        result = {"trajectory":trajectory, "point_count":len(trajectory),
                  "initial_state":trajectory[0], "final_state":trajectory[-1],
                  "pool_balance_note":"fission/fusion remodel topology and are not net mass sources",
                  "interpretation":"synthetic mechanistic proxy only; not calibrated to human biology"}
    except (ValueError, ArithmeticError) as exc: _convert_value_error(exc)
    return _execute(db, actor, x_request_id, module_code="mitochondrial_balance", module_version="4.88.0-R",
                    payload=payload, input_payload=payload.model_dump(mode="json"), result=result)


@router.post("/proteostasis/summarize", status_code=201)
def proteostasis(payload: ProteostasisIn, db: Session = Depends(get_session),
                 actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
                 x_request_id: str | None = Header(default=None)):
    try:
        state = ProteostasisState(payload.misfolded_protein_burden_proxy, payload.chaperone_capacity_proxy,
            payload.degradation_capacity_proxy, payload.synthesis_load_proxy, FluxEvidence(payload.flux_evidence))
        result = summarize_proteostasis(state)
    except ValueError as exc: _convert_value_error(exc)
    return _execute(db, actor, x_request_id, module_code="proteostasis", module_version="4.89.0-R",
                    payload=payload, input_payload=payload.model_dump(mode="json"), result=result)


@router.post("/sasp/describe", status_code=201)
def sasp_describe(payload: SASPIn, db: Session = Depends(get_session),
                  actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
                  x_request_id: str | None = Header(default=None)):
    try:
        context = payload.context.to_domain()
        factors = [SASPFactor(f.analyte,f.value,f.unit,SASPClass(f.factor_class),f.assay,f.evidence.to_domain()) for f in payload.factors]
        profile = SASPProfile(context, tuple(factors))
        result = profile.describe()
    except ValueError as exc: _convert_value_error(exc)
    return _execute(db, actor, x_request_id, module_code="sasp_profile", module_version="4.90.0-R",
                    payload=payload, input_payload=payload.model_dump(mode="json"), result=result)


@router.post("/extracellular-vesicles/review", status_code=201)
def extracellular_vesicles(payload: EVIn, db: Session = Depends(get_session),
                           actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
                           x_request_id: str | None = Header(default=None)):
    try:
        ev = EVTransferEvidence(payload.source_context.to_domain(), payload.recipient_context.to_domain(),
            payload.isolation_method, tuple(payload.characterization_methods), payload.cargo_detected,
            payload.uptake_evidence, payload.functional_readout, payload.perturbation_or_depletion_control,
            payload.contaminant_controls, tuple(e.to_domain() for e in payload.evidence))
        result = interpret_ev(ev)
    except ValueError as exc: _convert_value_error(exc)
    return _execute(db, actor, x_request_id, module_code="extracellular_vesicle_transfer", module_version="4.91.0-R",
                    payload=payload, input_payload=payload.model_dump(mode="json"), result=result)


@router.post("/interorgan/routes", status_code=201)
def interorgan_routes(payload: InterOrganIn, db: Session = Depends(get_session),
                      actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
                      x_request_id: str | None = Header(default=None)):
    try:
        signals = [InterOrganSignal(s.sender_organ,s.receiver_organ,s.mediator,s.source_context.to_domain(),
            s.receiver_context.to_domain(),s.evidence.to_domain(),s.relation,s.causal_claim) for s in payload.signals]
        graph = InterOrganGraph(signals)
        result = {"origin":payload.origin,"destination":payload.destination,
                  "candidate_routes":graph.candidate_routes(payload.origin,payload.destination),
                  "warning":"multi-edge routes are topology only and are never promoted to causal chains"}
    except ValueError as exc: _convert_value_error(exc)
    return _execute(db, actor, x_request_id, module_code="interorgan_communication", module_version="4.92.0-R",
                    payload=payload, input_payload=payload.model_dump(mode="json"), result=result)


@router.post("/review-gate/assess", status_code=201)
def review_gate(payload: ReviewGateIn, db: Session = Depends(get_session),
                actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
                x_request_id: str | None = Header(default=None)):
    try:
        bundle = BiologicalReviewBundle(payload.bundle_id, payload.context.to_domain(),
            tuple(e.to_domain() for e in payload.evidence),
            tuple(o.to_domain() for o in payload.observations),
            tuple(o.to_domain() for o in payload.model_outputs), tuple(payload.claims), payload.intended_use)
        result = assess_review_bundle(bundle)
    except ValueError as exc: _convert_value_error(exc)
    return _execute(db, actor, x_request_id, module_code="biological_review_gate", module_version="4.93.0-R",
                    payload=payload, input_payload=payload.model_dump(mode="json"), result=result)


@router.get("/runs/{run_id}")
def read_biology_run(run_id: str, db: Session = Depends(get_session),
                     actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    row = get_run(db, run_id)
    if row is None:
        raise HTTPException(404, "Biology module run not found")
    return run_to_dict(row)


@router.get("/runs")
def read_biology_runs(module_code: str | None = None, limit: int = Query(default=50, ge=1, le=200),
                      db: Session = Depends(get_session),
                      actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    return {"items":[run_to_dict(x) for x in list_runs(db,module_code=module_code,limit=limit)],
            "limit":limit,"module_code":module_code,"data_scope":"synthetic_only"}
