# V4.19.0 validation report

- Focused V4.19.0 runner tests: 6 passed.
- V4.18.0 preflight focused tests: 4 passed.
- Python compileall: passed.
- API import: passed; FastAPI reports version 4.19.0 and both execution routes are registered.
- Fresh SQLite migration: passed through `0032_reproducible_synthesis_execution`.
- `alembic check`: no pending operations.
- Downgrade from 0032 to 0031 and re-upgrade to 0032: passed.
- SQLite integrity check: `ok`.
- SQLite foreign-key check: no violations.
- Two append-only SQLite triggers present for the execution table.
- PostgreSQL live validation: not run; no configured live server.
- Full historical pytest suite: not run to completion in this release; prior V4.18.0 full-suite attempt timed out around 77% without a final summary. No full-suite pass is claimed.

All tests use synthetic fixtures and validate software behavior, not biological truth or clinical validity.
