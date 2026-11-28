from __future__ import annotations
from dataclasses import dataclass
from enum import Enum
import math

class FluxEvidence(str, Enum):
    NONE="none"; STATIC_MARKER="static_marker"; TIME_COURSE="time_course"; INHIBITOR_CONTROLLED="inhibitor_controlled"; ORTHOGONAL="orthogonal_assay"

@dataclass(frozen=True)
class ProteostasisState:
    misfolded_protein_burden_proxy: float
    chaperone_capacity_proxy: float
    degradation_capacity_proxy: float
    synthesis_load_proxy: float
    flux_evidence: FluxEvidence

    def __post_init__(self):
        for k,v in self.__dict__.items():
            if k=="flux_evidence": continue
            if not math.isfinite(v) or v<0: raise ValueError(f"{k} must be finite and non-negative")


def summarize(state: ProteostasisState) -> dict:
    net_load=state.synthesis_load_proxy-state.degradation_capacity_proxy
    if state.flux_evidence==FluxEvidence.NONE or state.flux_evidence==FluxEvidence.STATIC_MARKER:
        flux_status="flux_not_established"
    elif state.flux_evidence==FluxEvidence.TIME_COURSE:
        flux_status="dynamic_evidence_available_review_controls"
    elif state.flux_evidence==FluxEvidence.INHIBITOR_CONTROLLED:
        flux_status="flux_supported_with_inhibitor_control_context"
    else:
        flux_status="flux_supported_by_orthogonal_assay_context"
    return {"net_load_proxy":net_load,"chaperone_capacity_proxy":state.chaperone_capacity_proxy,
            "degradation_capacity_proxy":state.degradation_capacity_proxy,"flux_status":flux_status,
            "interpretation":"descriptive balance only; static LC3/p62 abundance alone is not autophagic flux"}
