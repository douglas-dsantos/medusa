from __future__ import annotations
from dataclasses import dataclass
from .common import BiologicalContext, EvidenceRecord

@dataclass(frozen=True)
class EVTransferEvidence:
    source_context: BiologicalContext
    recipient_context: BiologicalContext
    isolation_method: str
    characterization_methods: tuple[str,...]
    cargo_detected: bool
    uptake_evidence: bool
    functional_readout: bool
    perturbation_or_depletion_control: bool
    contaminant_controls: bool
    evidence: tuple[EvidenceRecord,...]

    def __post_init__(self):
        if not self.isolation_method.strip() or not self.characterization_methods: raise ValueError("EV isolation and characterization methods are required")
        if not self.evidence: raise ValueError("at least one evidence record is required")


def interpret(ev: EVTransferEvidence) -> dict:
    if not ev.cargo_detected: level="vesicle_or_cargo_detection_not_established"
    elif not ev.uptake_evidence: level="cargo_detected_uptake_not_established"
    elif not ev.functional_readout: level="uptake_supported_functional_effect_not_established"
    elif not (ev.perturbation_or_depletion_control and ev.contaminant_controls and any(e.supports_perturbation_inference for e in ev.evidence)): level="functional_association_requires_specificity_controls"
    else: level="functional_transfer_supported_within_declared_context"
    return {"evidence_level":level,"source_context":ev.source_context.__dict__,"recipient_context":ev.recipient_context.__dict__,
            "characterization_methods":list(ev.characterization_methods),
            "warning":"EV presence, uptake and functional cargo transfer are distinct claims; this review does not establish systemic causality"}
