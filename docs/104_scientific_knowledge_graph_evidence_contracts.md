# 104 — Scientific Knowledge Graph Evidence Contracts

## Purpose

V4.10.0 connects the V4.9.0 versioned data-contract registry to biological network edges and evidence. The two resource types remain separate contracts because a relation and the record supporting it have different semantics and required fields.

## Edge contract

`resource_type="network_edge"` describes a directed/undirected relation, source and target nodes, relation type, polarity, registered causal status and source reference. It does not assert the relation is scientifically correct.

Recommended required fields:

- `edge_id`, `source_node_id`, `target_node_id`
- `relation_type`, `directed`, `effect_polarity`
- `evidence_class`, `causal_status`
- `source_type`, `source_reference`

## Evidence contract

`resource_type="evidence"` describes a separately traceable item linked to one edge. V4.10 fields include:

| Field | Meaning |
|---|---|
| `study_design` | Design/context descriptor (observational, experimental, in vitro, etc.) |
| `claim_scope` | Observation, statistical association, mechanistic hypothesis, causal evidence or unknown |
| `causal_inference_basis` | Explicit basis and scope explanation when causal evidence is claimed |
| `domain_codes` | Local organ/system domain codes `DOM-001` through `DOM-016` |
| `mechanism_codes` | Local aging mechanism codes `AGE-01` through `AGE-12` |
| `evidence_level` | Curator-provided legacy label `E0`–`E6`; not interpreted as a universal scale |
| `limitations` | Important constraints, limitations and context |

Recommended required fields:

- `evidence_id`, `edge_id`, `source_type`, `source_reference`
- `evidence_class`, `evidence_direction`, `evidence_level`
- `study_design`, `claim_scope`, `domain_codes`, `mechanism_codes`

A contract can be created through `POST /governance/data-contracts`. Curators can create drafts. Only administrators can publish active contracts. The knowledge-graph contract endpoint lists the latest active contracts and digest validity.

## Governance behavior

The assessment checks required fields, declared JSON field types, allowed data classifications, provenance requirements, and contract digests. Missing classifications or missing active contracts create warnings; invalid digests, field/type violations, disallowed classifications or missing required provenance create failures.

These contract checks assess data structure and curation controls only. They do not verify whether a publication exists or whether its conclusions are correct.
