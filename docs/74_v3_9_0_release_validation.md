# MEDUSA V3.9.0 — Release Validation

## Automated checks

The release test suite covers:

- allow-listed source catalogue;
- source/query pairing and strict accession syntax;
- injection/path traversal rejection before network access;
- successful snapshot persistence and SHA-256 digest creation;
- one-hour success cache and forced refresh behavior;
- snapshot history filters;
- changed-field comparison between two response snapshots;
- not-found persistence without negative caching.

All network interactions in automated tests are mocked. A passing suite proves application contracts against mocked responses; it does not prove live remote availability or that a current external database accession resolves.

## Database migration

Alembic revision: `0012_external_reference_adapters`.

New table: `biological_external_reference_fetches`.

The table has source/status/count constraints, lookup/digest indexes and append-only triggers for SQLite/PostgreSQL. SQLite fresh-install and V3.8.0 upgrade must be validated for release. PostgreSQL trigger syntax exists in the migration but a live PostgreSQL service is required to verify it end-to-end.

## Explicit non-claims

- No external records are promoted into canonical nodes, edges, identifiers or evidence.
- No ontology reasoning, automatic entity merging, orthology inference, or causal inference is performed.
- A digest is not a digital signature.
- Source release metadata may be absent; `unreported` is a valid state.
- Structural JSON diffs are not biological interpretation.
- No clinical use or patient data use is supported by this milestone.
