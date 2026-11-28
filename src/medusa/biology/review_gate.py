from __future__ import annotations
from dataclasses import dataclass
from .common import BiologicalContext, EvidenceRecord, Observation

@dataclass(frozen=True)
class BiologicalReviewBundle:
    bundle_id: str
    context: BiologicalContext
    evidence: tuple[EvidenceRecord,...]
    observations: tuple[Observation,...]
    model_outputs: tuple[Observation,...]
    claims: tuple[str,...]
    intended_use: str = "research_exploration"


def assess(bundle: BiologicalReviewBundle) -> dict:
    blockers=[]; warnings=[]
    if not bundle.bundle_id.strip(): blockers.append("missing_bundle_id")
    if not bundle.evidence: blockers.append("no_evidence_records")
    if any(e.context != bundle.context for e in bundle.evidence): blockers.append("evidence_context_mismatch")
    if not bundle.observations and not bundle.model_outputs: blockers.append("no_observations_or_model_outputs")
    for obs in (*bundle.observations,*bundle.model_outputs):
        if obs.context != bundle.context: blockers.append(f"context_mismatch:{obs.code}")
        if obs.provenance.value in {"estimated","simulated"} and obs not in bundle.model_outputs:
            blockers.append(f"modeled_value_misclassified:{obs.code}")
    if any(o.provenance.value=="simulated" for o in bundle.observations):
        blockers.append("simulated_output_misplaced_as_observation")
    if any(o.provenance.value=="simulated" for o in bundle.model_outputs): warnings.append("synthetic_or_simulated_outputs_do_not_validate_biology")
    if any("causal" in c.lower() for c in bundle.claims) and not any(e.supports_perturbation_inference for e in bundle.evidence):
        blockers.append("causal_language_without_perturbation_evidence")
    if bundle.intended_use != "research_exploration":
        blockers.append("intended_use_outside_research_exploration")
        warnings.append("this_reconstructed_branch_authorizes_research_exploration_only")
    status="blocked" if blockers else "exploratory_review_ready"
    return {"bundle_id":bundle.bundle_id,"status":status,"blockers":sorted(set(blockers)),"warnings":warnings,
            "context":bundle.context.__dict__,"evidence_count":len(bundle.evidence),"observed_count":len(bundle.observations),
            "model_output_count":len(bundle.model_outputs),"clinical_use_authorized":False,
            "interpretation":"gate status is a software preflight, not peer review, biological validation, diagnosis or clinical readiness"}
