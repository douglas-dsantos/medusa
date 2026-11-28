from __future__ import annotations
from dataclasses import dataclass
from .common import BiologicalContext, EvidenceRecord

@dataclass(frozen=True)
class InterOrganSignal:
    sender_organ: str
    receiver_organ: str
    mediator: str
    source_context: BiologicalContext
    receiver_context: BiologicalContext
    evidence: EvidenceRecord
    relation: str = "candidate_communication"
    causal_claim: bool = False

    def __post_init__(self):
        if not all(x.strip() for x in (self.sender_organ,self.receiver_organ,self.mediator)):
            raise ValueError("sender, receiver and mediator are required")
        if self.evidence.context != self.source_context and self.evidence.context != self.receiver_context:
            raise ValueError("evidence must match one declared side of the communication context")
        if self.causal_claim and not self.evidence.supports_perturbation_inference:
            raise ValueError("causal inter-organ edge requires perturbation/rescue evidence")

class InterOrganGraph:
    def __init__(self, signals): self.signals=tuple(signals)
    def candidate_routes(self, origin: str, destination: str):
        # Returns topology only. A multi-edge path is never promoted to a causal chain.
        adjacency={}
        for s in self.signals: adjacency.setdefault(s.sender_organ,[]).append(s)
        found=[]
        def walk(node,path,seen):
            if node==destination and path: found.append(tuple(path)); return
            if len(path)>=5: return
            for e in adjacency.get(node,[]):
                if e.receiver_organ not in seen: walk(e.receiver_organ,path+[e],seen|{e.receiver_organ})
        walk(origin,[],{origin})
        return [{"edges":[{"sender":e.sender_organ,"receiver":e.receiver_organ,"mediator":e.mediator,"evidence_source_id":e.evidence.source_id,"evidence_kind":e.evidence.evidence_kind.value,"causal_claim":e.causal_claim} for e in p],"interpretation":"candidate_route_only_not_causal_chain"} for p in found]
