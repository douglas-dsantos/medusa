# Next milestone — MEDUSA V4.0.0

## Proposed scope: External Snapshot to Curated Staging Bridge

The next milestone should create a controlled route from external snapshots into the existing quarantined import workflow:

1. Convert selected HGNC/UniProt/Reactome response shapes into source-specific staging records without losing original JSON or digest.
2. Map external source fields to MEDUSA node/edge/evidence candidates with explicit mapping versions.
3. Preserve source release, query URI, fetch ID and content digest as provenance lineage.
4. Detect changed upstream records against prior snapshots and queue review rather than overwrite staged or canonical content.
5. Require independent curator review and source-terms assessment before promotion.
6. Add fixture-backed contract tests per external API and optional live smoke tests disabled by default.

## Acceptance criteria

- No live response is promoted automatically.
- No canonical record is overwritten by an upstream source update.
- Every staged candidate links to exactly one immutable external fetch snapshot.
- Duplicate and ambiguous identity candidates remain unresolved until a curator decides.
- Adapter schema changes are versioned and tested with archived fixtures.
- PostgreSQL is tested against a real server before calling the release production-ready.

This is still research data infrastructure, not a clinical knowledge system or validated medical device.
