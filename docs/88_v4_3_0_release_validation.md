# V4.3.0 Release Validation

## Verified results

- Automated tests: **186 passed, 0 failed** (`pytest -o addopts='' -q --disable-warnings`).
- `python -m compileall -q src/medusa`: passed.
- Fresh SQLite migration through revision `0016_promotion_readiness_gate`: passed.
- Upgrade from revision `0015_curator_review_workspace`: passed; a pre-existing canonical node was preserved.
- SQLite downgrade to `0015` followed by re-upgrade to `0016`: passed on a disposable database.
- `alembic check`: no pending operations.
- SQLite raw SQL `UPDATE` and `DELETE` against the readiness table were rejected by database triggers; the row remained intact.
- Dry-run evaluation does not mutate the canonical registry.
- Real promotion calls the same readiness evaluator; unresolved edge dependencies return structured blockers and do not mutate canonical nodes or edges.
- Dependency checks cover selected node → edge → evidence plans, including selected dependencies that have their own blockers.
- Generic batch digests and external bridge digests use their respective documented payload shapes.
- External bridge validation checks stored source-response digest, source metadata, and bridge-to-batch digest consistency.
- Blocked promotion attempts emit an audit event.
- ZIP integrity (`testzip`) verified after packaging.

## Not tested / limitations

- PostgreSQL was not exercised against a live server. The migration references the immutable-trigger function installed by earlier PostgreSQL migrations.
- Live HTTP connectivity to HGNC, UniProtKB and Reactome was not tested during this release build.
- External adapter tests use synthetic fixtures and mocked responses.
- Readiness is an ingestion-control decision at evaluation time, not proof of biological truth, causal validity, legal compliance, or clinical utility.
- A readiness evaluation covers only its selected mapping IDs; unselected batch records are explicitly out of scope.
