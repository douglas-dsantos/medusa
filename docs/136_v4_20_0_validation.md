# MEDUSA V4.20.0 validation record

- Focused synthesis tests: **39 passed** across V4.20.0 eligibility, V4.19.0 execution, V4.18.0 preflight, V4.17.0 governance and V4.16.0 evidence synthesis.
- V4.20.0 eligibility tests: **10 passed**.
- `python -m compileall -q src tests alembic`: passed.
- API import, `app.version == 4.20.0`, and both eligibility routes: passed.
- Fresh SQLite migration through `0033_synthesis_eligibility_adjudication`: passed.
- Alembic schema check: no pending operations.
- Downgrade to `0032_reproducible_synthesis_execution` and re-upgrade to `0033`: passed.
- SQLite integrity check: `ok`; foreign-key check: no violations.
- Append-only triggers: UPDATE and DELETE were both rejected in a runtime SQLite test.
- Full historical pytest regression: not run to completion; no full-suite pass claim is made.
- PostgreSQL live validation: not run because no server was configured.

These checks validate software behavior and schema operations only. They do not establish statistical, biological or clinical validity.
