from __future__ import annotations
from dataclasses import dataclass
from enum import Enum

class MarkerState(str, Enum):
    POSITIVE="positive"; NEGATIVE="negative"; UNKNOWN="unknown"

@dataclass(frozen=True)
class SenescencePanel:
    persistent_cell_cycle_arrest: MarkerState
    p53_response: MarkerState
    p21: MarkerState
    p16: MarkerState
    rb_pathway_suppression_of_e2f: MarkerState
    persistent_damage_response: MarkerState
    senescence_associated_beta_gal: MarkerState
    lamin_b1_loss: MarkerState
    sasps_detected: MarkerState

@dataclass(frozen=True)
class SenescencePattern:
    interpretation: str
    supporting_features: tuple[str, ...]
    contradictory_features: tuple[str, ...]
    caveat: str = "pattern review only; not a cell-level diagnosis or a universal senescence classifier"


def evaluate(panel: SenescencePanel) -> SenescencePattern:
    support=[]; contrary=[]
    for key in ("persistent_cell_cycle_arrest","p53_response","p21","p16","rb_pathway_suppression_of_e2f","persistent_damage_response","senescence_associated_beta_gal","lamin_b1_loss","sasps_detected"):
        if getattr(panel,key)==MarkerState.POSITIVE: support.append(key)
        elif getattr(panel,key)==MarkerState.NEGATIVE: contrary.append(key)
    checkpoint = panel.p21==MarkerState.POSITIVE or panel.p16==MarkerState.POSITIVE or panel.rb_pathway_suppression_of_e2f==MarkerState.POSITIVE
    orthogonal = sum(getattr(panel,k)==MarkerState.POSITIVE for k in ("persistent_damage_response","senescence_associated_beta_gal","lamin_b1_loss","sasps_detected"))
    if panel.persistent_cell_cycle_arrest==MarkerState.POSITIVE and checkpoint and orthogonal>=2:
        label="senescence_compatible_multifeature_pattern_requires_context_review"
    elif checkpoint and panel.persistent_cell_cycle_arrest!=MarkerState.POSITIVE:
        label="checkpoint_signal_without_confirmed_persistent_arrest"
    elif len(support)<2:
        label="insufficient_multifeature_evidence"
    else:
        label="ambiguous_or_partial_senescence_related_pattern"
    return SenescencePattern(label,tuple(support),tuple(contrary))
