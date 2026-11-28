# Next milestone — MEDUSA V4.8.0

## Suggested theme

**Operational Dashboards, Capacity Profiling & PostgreSQL Certification**

## Candidate scope

1. Consolidate Prometheus counters and SLO results into a dashboard contract with explicit `insufficient_data` states.
2. Add bounded retention policies for operational records and a retention dry-run before destructive cleanup.
3. Add query plans and performance baselines for high-volume network, staging, curation and ledger endpoints.
4. Run repeatable PostgreSQL multiworker tests, including schedule claims, outbox deduplication, idempotency and transaction rollback.
5. Add load tests with synthetic data only and publish dataset size, concurrency, latency percentiles and resource constraints.
6. Document production deployment requirements: TLS, secrets, database backups, off-host replication, monitoring and alert runbooks.

## Guardrails

- Do not claim availability SLOs without an external black-box probe.
- Do not promote operational performance results into biological evidence.
- Never run destructive retention during a dry-run.
- Distinguish SQLite test success from PostgreSQL certification.
- Keep all demonstrations synthetic-only.
