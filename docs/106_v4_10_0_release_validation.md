# 106 — V4.10.0 Release Validation

## Code and tests

- Full automated suite: 263 passed, 15 optional PostgreSQL checks skipped because `MEDUSA_TEST_POSTGRES_URL` was not configured.
- Python `compileall`: passed.
- SQLite Alembic fresh install to `0023_scientific_knowledge_graph_evidence`: passed.
- V4.9.0 archive was used to create an actual pre-V4.10 SQLite database at revision `0022`; nodes, edge and evidence were inserted before upgrading to `0023`.
- V4.9 → V4.10 upgrade: passed. Historical evidence was preserved and assigned compatibility defaults (`study_design=unknown`, `claim_scope=unknown`, empty domain/mechanism arrays); original study context and limitations were preserved.
- SQLite `integrity_check`: `ok`; foreign-key violations: zero.
- `alembic check`: no pending schema operations on clean and upgraded SQLite databases.
- Downgrade/reupgrade to/from `0022`: passed in a disposable SQLite database.
- Direct SQLite insertion attempting observational `causal_evidence`: blocked by the database check constraint.
- Direct `UPDATE`/`DELETE` against old evidence records: blocked by append-only triggers after the SQLite table rebuild.
- Knowledge-graph assessment append-only triggers: installed and checked.

## Test coverage highlights

- Valid observational association records.
- Rejection of observational and hypothesis-class causal evidence.
- Requirement for an explicit causal-inference basis.
- Validation of local domain and mechanism codes.
- Edge evidence filters by `DOM-*`, `AGE-*` and claim scope.
- Edges without evidence and without accepted reviews.
- Conflicting accepted reviews and source-direction/reviewer-decision mismatches.
- Latest-review semantics when an earlier approval is superseded by `needs_revision`.
- `causal_supported` gap when only observational evidence exists or the latest review contradicts.
- Consistent causal support requires accepted, supporting, eligible causal evidence and active contracts.
- Assessment digest verification and role restrictions.

## PostgreSQL status

PostgreSQL was not available in the build environment. The optional tests are in `tests/test_postgres_v410_optional.py`; run `bash scripts/validate_postgres_v410.sh` only against a database explicitly provisioned for testing and with `MEDUSA_POSTGRES_DISPOSABLE=1`. PostgreSQL is not certified by this release.

## Scientific status

All API test records are synthetic. The validation verifies software behavior, not the truth of molecular relations, source citations, study conclusions, causal inference, ethics, legal rights or clinical applicability.
