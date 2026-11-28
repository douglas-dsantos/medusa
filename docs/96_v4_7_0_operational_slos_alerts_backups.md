# MEDUSA V4.7.0 — Operational SLOs, Prometheus Metrics and Scheduled Backups

## Scope

V4.7.0 adds operator-configurable service objectives, Prometheus text exposition, scheduled backup policy records, a one-shot backup runner, and an alert delivery outbox. It is operational infrastructure only; no metric has biological or clinical meaning.

## SLOs

`GET /operations/slo/report` evaluates recorded promotion ledger outcomes within a configurable lookback window. The supported objectives are:

- Promotion success ratio: completed executions divided by executions started in the window. Interrupted, blocked, failed and still-running executions remain in the denominator.
- Promotion duration p95: nearest-rank percentile of valid completed ledger durations.
- Backup freshness: age of the most recent successful scheduled backup run.

An objective with no observations is `insufficient_data`, not `met`. API availability is deliberately not inferred from database events; it requires an external black-box monitor. Defaults are 24 hours, 95% promotion success, 300 seconds p95, and 24 hours maximum backup age. Admins can change the policy through `PUT /operations/slo/policy`.

## Prometheus

`GET /operations/metrics/prometheus` emits Prometheus text exposition version 0.0.4. It reports software version, aggregate object counts, backup-run and alert-outbox counts, and observed SLO gauges. The route requires an authenticated MEDUSA viewer or higher role; configure the Prometheus scraper with a dedicated low-privilege service account and bearer token. Do not expose this endpoint publicly without a gateway and transport security.

## Scheduled backup policies

Admins create or update policies through `/operations/backup-policies`. A policy stores its interval, retention count, destination and next due time. Backup destinations must be inside `MEDUSA_BACKUP_ROOT` (or `MEDUSA_BACKUP_DIR` when the former is not set).

The API does not run a hidden scheduler. Configure an external scheduler to invoke:

```bash
python scripts/run_scheduled_backups.py --once
```

The runner uses a compare-and-swap update of `next_run_at` to claim a scheduled occurrence. This makes competing workers contend on one database row; only one can advance the same due timestamp. PostgreSQL row-update serialization is covered by an optional live test. SQLite contention is tested with two workers.

## Alert outbox and delivery

`POST /operations/alerts/enqueue` copies current operational alerts to `biological_alert_outbox`, using a four-hour deduplication bucket. Enqueueing is not delivery. `scripts/enqueue_alerts.py` calls the authenticated API endpoint with `MEDUSA_API_URL` and `MEDUSA_API_TOKEN`. A separate one-shot runner delivers queued records:

```bash
python scripts/enqueue_alerts.py
python scripts/dispatch_alerts.py --limit 100
```

Delivery requires `MEDUSA_ALERT_WEBHOOK_URL`, `MEDUSA_ALERT_WEBHOOK_ALLOWED_HOSTS`, and optionally `MEDUSA_ALERT_WEBHOOK_TOKEN`. The destination must be HTTPS, use the default port, contain no embedded credentials, and have a hostname exactly listed in the allowlist. Redirects are not followed. Retry uses exponential backoff, capped at one hour, and the dispatcher stops after eight attempts. Leave these variables unset to retain alerts locally without outbound delivery.

## Database changes

Alembic revision `0020_operational_slos_alerts_backup_policies` adds:

- `biological_operational_slo_policies`
- `biological_backup_policies`
- `biological_backup_runs`
- `biological_alert_outbox`

Mutable operational rows are intentionally not append-only: policy state, run lifecycle and delivery attempts must change. Mutations are restricted through admin/operator APIs and captured in audit events where applicable.

## Validation status

- Python compilation: passed.
- Automated suite: see `RELEASE_MANIFEST.json` for exact collected/passed/skipped counts.
- SQLite fresh migration to revision `0020`: passed.
- SQLite upgrade from `0019` with prior operational record preserved: passed.
- SQLite downgrade/re-upgrade and Alembic autogenerate check: passed.
- Backup schedule runner: success, failure and two-worker same-occurrence contention tests passed.
- Webhook destination validation: HTTPS, allowlist, credentials and port rejection tests passed.
- Live PostgreSQL multiworker check: not run unless `MEDUSA_TEST_POSTGRES_URL` is configured. Use `scripts/validate_postgres_v470.sh` in an environment with Docker or provision PostgreSQL manually.

## Limitations

- SLOs are based only on records visible to MEDUSA; they do not measure external API availability or user-perceived latency.
- A scheduler such as cron/systemd/Kubernetes must be configured by the operator; policy records alone do not schedule background execution.
- Webhook delivery was tested for configuration validation and queue state transitions, not against a third-party provider in this environment.
- Backup storage is local to the configured directory. Encryption, off-site replication, key management, and immutable object storage remain deployment responsibilities.
- SQLite contention tests do not substitute for a live PostgreSQL multiworker test.
