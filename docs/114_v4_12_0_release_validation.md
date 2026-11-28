# MEDUSA V4.12.0 — Release Validation

## Scope

Temporal and contextual stratification of aggregate scientific evidence. This is a software/data-governance release, not biological validation.

## New persistence

Alembic revision: `0025_temporal_contextual_evidence`

- `biological_evidence_contexts`: append-only aggregate context records.
- `biological_context_stratification_assessments`: append-only report snapshots.

## Validation performed

- Full automated test suite, including V4.11 regression tests.
- SQLite fresh migration to revision `0025`.
- SQLite downgrade/reupgrade on a disposable database.
- `alembic check` with no pending operations.
- Upgrade of a database created with the original V4.11.0 ZIP; legacy nodes, edges and evidence were preserved.
- SQLite `integrity_check=ok`, zero foreign-key violations.
- SQLite UPDATE/DELETE trigger tests for both new append-only tables.
- Context digest, timepoint ordering, explicit longitudinal vs repeated cross-sectional distinction, age-range/unit validation, local taxon/domain checks, aggregate-only payload validation, assessment digest, role restrictions, snapshot/hypothesis context propagation and query truncation flags.

## PostgreSQL

Four optional PostgreSQL tests and `scripts/validate_postgres_v412.sh` are included. Live PostgreSQL was not available during this build; those tests are skipped unless `MEDUSA_TEST_POSTGRES_URL` is configured. No PostgreSQL certification is claimed.

## Scientific limitations

All test records are synthetic. Context labels, tissue ontology identifiers, age/life-stage categories and study design remain curated annotations. Cross-species life-stage labels are not automatically equivalent. No statistical pooling, meta-analysis, causal inference, clinical interpretation or executable model generation is performed.
