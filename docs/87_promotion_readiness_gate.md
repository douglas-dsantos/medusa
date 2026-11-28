# MEDUSA V4.3.0 — Promotion Readiness Gate

## Purpose

V4.3.0 adds an explicit preflight gate before canonical registry ingestion. It evaluates only the mapping IDs selected by the curator and returns actionable blockers and warnings. The evaluation is a **dry run**: it writes an immutable evaluation record and audit event, but does not create or modify canonical nodes, edges, evidence, network versions, or lineage. For external bridges, it verifies the batch staging digest against the bridge, the original response digest against the stored fetch payload, and source metadata against the transformation profile.

## API

- `GET /biological-network/imports/promotion-policies` — entity-specific policy contract.
- `POST /biological-network/imports/{import_id}/promotion-readiness` — persist a dry-run evaluation.
- `GET /biological-network/imports/{import_id}/promotion-readiness` — list evaluations for a batch.
- `GET /biological-network/promotion-readiness/{evaluation_id}` — read an evaluation and recompute its digest-integrity flag.
- `POST /biological-network/imports/{import_id}/promote` — actual promotion; now invokes the same in-memory readiness evaluator before attempting writes.

Example request:

```json
{
  "evaluation_id": "EVAL-IMPORT-001-01",
  "mapping_ids": ["MAP-NODE-001", "MAP-EDGE-001"],
  "dry_run": true
}
```

Only `dry_run=true` is accepted. Evaluation IDs are unique and evaluations are append-only.

## Global checks

1. Every selected mapping exists and belongs to the requested import.
2. No two selected mappings claim the same source-record index.
3. The full staged batch payload digest matches the recorded digest.
4. If an external snapshot bridge exists, its response payload, source catalog/release, fetch ID, transform metadata and staged payload digest remain consistent.
5. Each mapping is `new` or `matched`.
6. The staged source-record digest is current.
7. The latest decision is an independent approval bound to the current source-record and comparison digests.
8. A mapping or source record with existing provenance lineage cannot be promoted again.
9. The latest source-terms review is independent from the batch author, records that terms were checked, and authorizes ingestion.
10. Canonical IDs do not collide with existing or selected entities.
11. Entity dependencies resolve against the canonical registry or selected new mappings; selected dependencies must themselves be ready.

## Entity-specific policies

### Node

The payload must satisfy `BiologicalNetworkNodeCreate`, including node ID, label, node type, and organism code. `taxon_id` and external identifiers are recommended for molecular entities, but are warnings rather than universal hard requirements because sources and entity contexts differ.

### Edge

The payload must satisfy `BiologicalNetworkEdgeCreate`. Both endpoints must exist or be selected as new nodes in the same evaluation. Self-loops are blocked. The schema's causal-language restrictions remain active; association/coexpression cannot be promoted as a causal claim.

### Evidence

The payload must satisfy `BiologicalNetworkEvidenceCreate` and include an `edge_id`. The edge must exist or be selected as a new edge in the same evaluation.

## Dependency ordering

The evaluation recognizes node → edge → evidence dependencies. A selected edge may depend on a node already in the canonical registry or a selected new node. A selected evidence record may depend on an existing canonical edge or a selected new edge. The actual promotion route already writes in dependency order; V4.3.0 preflights those dependencies before the first write.

## Interpretation

`ready` means only that the selected records satisfy MEDUSA's current ingestion controls at the time of evaluation. It is not biological validation, causal proof, a legal opinion, source correctness, or clinical validation. Rights to redistribute or create derivative works are reported separately and are not implied by permission for internal ingestion.

A partial selection is allowed and clearly reported as such. Records outside the selected mapping IDs are not assessed by that evaluation.

## Persistence and integrity

`biological_network_promotion_readiness_evaluations` stores the selected IDs, source payload digest, report, readiness state, evaluator, timestamp, and report digest. The table is append-only at the ORM layer and via database triggers in the SQLite/PostgreSQL migration path.
