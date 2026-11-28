# Next milestone — MEDUSA V4.2.0

## Proposed release

**V4.2.0 — Curator Review Workspace & Batch Quality Reports**

## Goals

1. Provide a consolidated review queue for new, matched, ambiguous, conflicting and unmapped drafts.
2. Display source and staged-record digests side by side before a curator decision.
3. Show type/taxon conflicts, duplicate source identifiers and snapshot differences with traceable explanations.
4. Add batch-level completion metrics without converting them into biological quality scores.
5. Add exportable review reports with source, release, digest, mapping, reviewer and terms-review provenance.
6. Prevent a curator from approving their own proposal, preserving independent review.
7. Keep promotion as a separately authorized operation.

## Non-goals

- No automatic approval or promotion.
- No automated merging of entities or synonyms.
- No inferred gene/protein equivalence, orthology, interaction or causal relationship.
- No patient data, clinical workflow or medical decision support.
- No broad expansion of data sources before the first three connectors have live connectivity and licensing workflows validated.

## Acceptance criteria

- Every queue entry is traceable to one source record digest and immutable snapshot.
- Review decisions are append-only and independent.
- Conflicts and missing metadata are visible and cannot be silently bypassed.
- The batch report clearly distinguishes import-process metrics from scientific validity.
