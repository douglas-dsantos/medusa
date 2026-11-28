# V4.11.0 — Release Validation

## Implemented

- Mechanism- and domain-filtered descriptive evidence maps.
- Cross-domain context API distinguishing generic cross-domain edges from explicitly registered `organ_cross_talk` edges.
- Append-only map snapshots with canonical JSON SHA-256 digest verification.
- Immutable, non-executable mechanistic hypothesis candidates carrying source/target domains, mechanism, edge relation type, registered causal status, evidence IDs, latest review context, limitations and model-design requirements.
- Candidate eligibility only for expert model-design review; all candidates remain `not_executable`.
- Idempotent migration `0024_mechanism_centered_evidence_maps`, compatible with the project's initial `Base.metadata.create_all()` bootstrap behavior.

## Automated validation

Command:

```bash
PYTHONPATH=src pytest -o addopts='' --disable-warnings -ra
```

Result: **289 collected, 274 passed, 15 skipped, 0 failed**. The 15 skipped tests are optional live PostgreSQL integration tests requiring `MEDUSA_TEST_POSTGRES_URL`.

Python compilation passed with `python -m compileall -q src tests alembic`.

Tests cover mechanism filtering, cross-domain classification, one-domain filtering, immutable snapshots, digest verification, candidates without accepted reviews, model-design eligibility, conflicting supporting/contradictory evidence, endpoint-domain mismatch, unknown mechanism rejection, and role restrictions.

## SQLite database validation

- Fresh SQLite database upgraded to Alembic head `0024_mechanism_centered_evidence_maps`.
- Original V4.10.0 archive source was used to create a legacy database at revision `0023`; synthetic nodes, edge and evidence were inserted before upgrading with the V4.11.0 code.
- Legacy node/edge/evidence records remained present after upgrade.
- Legacy evidence received only neutral compatibility defaults (`unknown`, empty domain/mechanism lists); the migration did not invent retrospective scientific context.
- SQLite `integrity_check` returned `ok`; `foreign_key_check` returned zero violations.
- `alembic check` reported no pending operations.
- Downgrade to `0023` and re-upgrade to `0024` passed on a disposable copy.
- Direct SQL UPDATE and DELETE attempts were blocked by SQLite triggers for both new immutable tables.

## PostgreSQL status

Live PostgreSQL validation was not run because no server or Docker runtime was available. Fifteen optional PostgreSQL tests were skipped. The guarded `scripts/validate_postgres_v411.sh` is included for a dedicated disposable PostgreSQL 16 database; it applies migrations, runs `alembic check`, and verifies the new schema and immutable triggers. PostgreSQL is **not certified** by this release.

## Scientific and operational limitations

- All release test records are synthetic; automated tests do not establish biological truth or causal relationships.
- Different domain codes do not prove organ-to-organ physiology. Only a curator-registered `organ_cross_talk` edge is labelled as such.
- `eligible_for_model_design_review` is a curation threshold for further review, not model validity or causal proof.
- All hypothesis candidates remain non-executable. ODEs, kinetic laws, parameters, calibration and validation are not created by this release.
- Map snapshots are point-in-time descriptions of the registered graph and current review metadata; they are not independently validated biological maps.
- No clinical use is authorized or supported.
