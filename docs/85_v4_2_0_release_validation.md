# MEDUSA V4.2.0 — Release Validation

## Release scope

Curator Review Workspace & Batch Quality Reports.

## Added

- Curator-only paginated queue with review and mapping filters.
- Side-by-side source/mapping/canonical snapshot comparison.
- SHA-256 comparison digest required for the new workspace review endpoint.
- Append-only curator review snapshots with source-record and canonical comparison digests.
- Legacy reviews are visible but unbound; they require a new review before promotion.
- Immutable batch quality reports with JSON and CSV export.
- Coverage, mapping state, review state, conflicts, duplicates, stale digests and promotion metrics.
- Alembic migration 0015.

## Scientific interpretation

Reports describe ingestion coverage and governance workflow only. They are not measures of biological validity, source accuracy, causal strength, or clinical utility.

## Validation checklist

- Run automated tests: `pytest -o addopts='' -q --disable-warnings`.
- Run compile check: `python -m compileall -q src tests`.
- Run fresh migration and upgrade from revision 0014 to head using SQLite.
- Verify `alembic check` has no pending operations.
- Verify append-only triggers on quality reports.
- Verify source snapshot and canonical records are unchanged by queue, comparison, and report operations.
- Verify stale comparison digests cannot be approved.
- Verify promotion requires current digest-bound review and independent terms approval.

PostgreSQL is not declared validated by the SQLite release checks.
