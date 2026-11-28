from __future__ import annotations
from dataclasses import dataclass
from typing import Iterable
from .common import BiologicalContext, EvidenceRecord

@dataclass(frozen=True)
class PathwayNode:
    node_id: str
    label: str
    level: str  # gene, transcript, protein, complex, process, phenotype
    context: BiologicalContext
    compartment: str = "unspecified"

@dataclass(frozen=True)
class PathwayEdge:
    source: str
    target: str
    relation: str  # activates, inhibits, modifies, translocates, binds, associates
    evidence: EvidenceRecord
    direction: str = "directed"  # directed or undirected
    causal_claim: bool = False

class PathwayGraph:
    """Context-bound graph; feedback cycles are biologically valid and are not rejected."""
    ALLOWED_LEVELS = {"gene", "transcript", "protein", "complex", "process", "phenotype"}
    ALLOWED_RELATIONS = {"activates", "inhibits", "modifies", "translocates", "binds", "associates", "co_occurs"}
    def __init__(self, nodes: Iterable[PathwayNode], edges: Iterable[PathwayEdge]):
        node_items = tuple(nodes)
        self.nodes = {n.node_id: n for n in node_items}
        self.edges = tuple(edges)
        if len(self.nodes) == 0:
            raise ValueError("graph must contain at least one node")
        if len(self.nodes) != len(node_items):
            raise ValueError("duplicate node IDs")
        for n in self.nodes.values():
            if not n.node_id.strip() or not n.label.strip() or n.level not in self.ALLOWED_LEVELS:
                raise ValueError("invalid pathway node")
        for e in self.edges:
            if e.source not in self.nodes or e.target not in self.nodes:
                raise ValueError("edge references unknown node")
            if e.relation not in self.ALLOWED_RELATIONS or e.direction not in {"directed", "undirected"}:
                raise ValueError("unsupported relation or direction")
            a, b = self.nodes[e.source], self.nodes[e.target]
            if a.context != b.context:
                raise ValueError("cross-species/tissue/cell/condition edge requires an explicit bridge model; direct edge rejected")
            if e.evidence.context != a.context:
                raise ValueError("edge evidence context does not exactly match node context")
            if e.causal_claim and not e.evidence.supports_perturbation_inference:
                raise ValueError("causal edge requires context-matched perturbation or rescue evidence")
    def outgoing(self, node_id: str):
        return tuple(e for e in self.edges if e.source == node_id)
    def incoming(self, node_id: str):
        return tuple(e for e in self.edges if e.target == node_id)
    def context_summary(self):
        return {"species": sorted({n.context.species for n in self.nodes.values()}),
                "tissues": sorted({n.context.tissue for n in self.nodes.values()}),
                "node_count": len(self.nodes), "edge_count": len(self.edges),
                "cycles_allowed": True}
