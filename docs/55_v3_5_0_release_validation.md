# 55 — V3.5.0 Release Validation

## Executed checks
- Automated suite: **123 tests passed**.
- `python -m compileall -q src`: passed.
- Alembic fresh SQLite database: upgraded through `0008_biological_networks`.
- Upgrade test: V3.4.1 SQLite database at `0007_mechanistic_modeling` upgraded to `0008_biological_networks`.
- SQLite append-only triggers: update attempt on inserted registry node rejected.
- ZIP archive: integrity check passed (`testzip() == None`).

## Not executed / limitations
- PostgreSQL live-server migration and trigger test not executed.
- Independent libSBML validation from V3.4.1 not part of this milestone.
- No external biological network source was ingested or independently curated in this release.
- No biological network is considered validated merely because it can be stored or rendered.
