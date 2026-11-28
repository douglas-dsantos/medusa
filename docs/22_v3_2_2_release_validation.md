# V3.2.2 Release Validation Record

## Automated tests

- Pytest suite: 28 tests passed in the packaged development environment.
- Authentication: JWT login, authenticated identity, viewer read/write authorization boundaries, invalid credentials.
- Research registry: seeded mechanisms/sources, curator-only source creation, draft and curated claim workflows.
- Ethics metadata: active human study with pending ethics status rejected by schema contract; synthetic in-silico plan accepted.
- Model reproducibility: run input checks, queued/running/succeeded lifecycle, output registration, output/run linkage.
- Core data: domains, datasets, variables, observed/derived/estimated provenance, lineage and audit checks.

## Migration tests

- Fresh SQLite database: migrated to head; 19 tables; 12 mechanisms and 7 sources present; `measurements.model_run_id` present.
- Simulated V3.2.1 database created with the shipped V3.2.1 package: upgraded to head without dropping legacy tables/data structures; 19 tables, new ontology columns, 12 mechanisms and 7 sources verified.
- Local administrative account bootstrap and synthetic demo seeding completed against an isolated SQLite database.

## Not tested / release blockers for institutional use

- PostgreSQL live-server migration/trigger test.
- TLS, production reverse proxy, load/rate limiting, MFA, pen test, backup restore drill.
- Multi-tenant data isolation and institution-specific access controls.
- Clinical validity, model performance, biological age estimator, or any treatment/therapeutic hypothesis.

## Release interpretation

This is a functioning software prototype for synthetic research data and provenance. Passing software tests does not validate biological hypotheses, biomarkers, algorithms, or clinical applications.
