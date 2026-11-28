# Next milestone — MEDUSA V4.3.0

## Proposed release

**V4.3.0 — Curation Decision Policies & Promotion Readiness Gate**

## Goals

1. Formalize policy checks for each mapping status and canonical entity type.
2. Require all dependencies for edge/evidence batches before promotion.
3. Add a dry-run promotion readiness report with explicit blockers.
4. Bind readiness output to mapping, review, terms and lineage digests.
5. Prevent conflicting latest decisions from being silently overridden.
6. Add reconciliation reports for partially curated or already promoted batches.

## Non-goals

- No automatic approval or promotion.
- No biological causal inference or model execution.
- No clinical data or clinical decision support.
- No automatic merge of entities across namespaces or species.
