from __future__ import annotations

from collections import defaultdict, deque

from medusa.intelligence.common import base_report, validate_points
from medusa.intelligence.types import IntelligencePoint


def _is_acyclic(nodes: list[str], edges: list[tuple[str, str]]) -> bool:
    children: dict[str, list[str]] = defaultdict(list)
    indegree = {node: 0 for node in nodes}
    for source, target in edges:
        children[source].append(target)
        indegree[target] += 1
    queue = deque([node for node, degree in indegree.items() if degree == 0])
    visited = 0
    while queue:
        node = queue.popleft()
        visited += 1
        for child in children[node]:
            indegree[child] -= 1
            if indegree[child] == 0:
                queue.append(child)
    return visited == len(nodes)


def _reachable(source: str, target: str, edges: list[tuple[str, str]]) -> bool:
    children: dict[str, list[str]] = defaultdict(list)
    for left, right in edges:
        children[left].append(right)
    seen = set()
    queue = deque([source])
    while queue:
        current = queue.popleft()
        if current == target:
            return True
        if current in seen:
            continue
        seen.add(current)
        queue.extend(children[current])
    return False


def assess_causal_readiness(points: list[IntelligencePoint], parameters: dict) -> dict:
    rows = validate_points(points)
    dag = parameters.get("dag") or {}
    nodes = dag.get("nodes") or []
    raw_edges = dag.get("edges") or []
    exposure = dag.get("exposure")
    outcome = dag.get("outcome")
    confounders = dag.get("prespecified_confounders") or []
    if not isinstance(nodes, list) or not nodes or not all(isinstance(x, str) and x for x in nodes) or len(nodes) != len(set(nodes)):
        raise ValueError("dag.nodes must contain unique, non-empty node identifiers")
    if not isinstance(raw_edges, list):
        raise ValueError("dag.edges must be a list")
    if not isinstance(confounders, list) or not all(isinstance(x, str) for x in confounders):
        raise ValueError("prespecified_confounders must be a list of node identifiers")
    edges = []
    for edge in raw_edges:
        if not isinstance(edge, dict):
            raise ValueError("Each DAG edge must be an object with source and target")
        source, target = edge.get("source"), edge.get("target")
        if source not in nodes or target not in nodes or source == target:
            raise ValueError("DAG edges must connect distinct registered nodes")
        edges.append((source, target))
    if len(edges) != len(set(edges)):
        raise ValueError("DAG contains duplicate edges")
    if exposure not in nodes or outcome not in nodes or exposure == outcome:
        raise ValueError("DAG exposure and outcome must be distinct registered nodes")
    if len(set(confounders)) != len(confounders) or any(x in {exposure, outcome} for x in confounders):
        raise ValueError("prespecified_confounders must be unique nodes distinct from exposure and outcome")
    assumptions = dag.get("identification_assumptions")
    if assumptions is not None and (not isinstance(assumptions, list) or any(not isinstance(x, str) or not x.strip() for x in assumptions)):
        raise ValueError("identification_assumptions must be a list of non-empty strings")
    if not _is_acyclic(nodes, edges):
        raise ValueError("The proposed causal graph contains a directed cycle")

    checks = {
        "exposure_has_path_to_outcome": _reachable(exposure, outcome, edges),
        "temporal_order_documented": bool(dag.get("temporal_order_documented", False)),
        "confounders_prespecified": bool(confounders) and all(x in nodes for x in confounders),
        "adjustment_strategy_documented": bool(dag.get("adjustment_strategy")),
        "identification_assumptions_documented": isinstance(dag.get("identification_assumptions"), list) and bool(dag.get("identification_assumptions")),
        "study_design_documented": bool(dag.get("study_design")),
        "selection_and_missingness_plan_documented": bool(dag.get("selection_and_missingness_plan")),
        "measurement_validity_documented": bool(dag.get("measurement_validity")),
    }
    missing = [key for key, passed in checks.items() if not passed]
    report = base_report("causal", rows)
    report.update({
        "proposed_dag": {"nodes": nodes, "edges": [{"source": a, "target": b} for a, b in edges]},
        "exposure": exposure,
        "outcome": outcome,
        "prespecified_confounders": confounders,
        "readiness_checks": checks,
        "missing_requirements": missing,
        "readiness_status": "requires_human_causal_review" if not missing else "incomplete_causal_hypothesis",
        "causal_effect_estimated": False,
        "causal_claim_generated": False,
        "interpretation": "This engine checks structure and documentation of a proposed causal question. It does not estimate causal effects, identify adjustment sets, or prove causal identification.",
    })
    return report
