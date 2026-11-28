# MEDUSA V4.6.0 — Observability, Verified Backups & Recovery Drills

## Purpose and scope

V4.6.0 adds operational telemetry for the promotion ledger, derived alerts, immutable operational-check reports, a verified full-database backup command and isolated restoration drills. These controls describe software operations only; they do not establish scientific validity, patient safety or clinical readiness.

## API endpoints

- `GET /operations/database/readiness` — database ping, SQLAlchemy dialect and Alembic revision.
- `GET /operations/observability/summary` — counts, execution statuses, observed execution durations and lease counts.
- `GET /operations/alerts` — expired leases, interrupted executions and integrity alerts.
- `GET /operations/integrity/ledger` — read-only verification of plan digests, event chains, idempotency references and leases.
- `POST /operations/integrity/ledger/checks` — run and persist an immutable ledger-integrity report.
- `POST /operations/checks` — admin-only registration of a separately produced backup-verification or restore-drill report.
- `GET /operations/checks` — list persisted operational checks.

All reports are scoped operational diagnostics. They are not a biological quality score. The summary computes durations only where valid start and terminal events are present; it does not fabricate missing timestamps.

## Full-database backup

Set `DATABASE_URL` and optionally:

```dotenv
MEDUSA_BACKUP_DIR=./backups
MEDUSA_BACKUP_KEEP=14
```

Run:

```bash
python scripts/backup_database.py --keep 14
```

SQLite is copied with the SQLite online backup API and checked with `PRAGMA integrity_check` and `PRAGMA foreign_key_check`. PostgreSQL uses `pg_dump` custom format; the resulting archive is inspected with `pg_restore --list`. PostgreSQL backups require `pg_dump` and `pg_restore` installed and database credentials supplied by libpq environment or a configured password file.

The script writes a SHA-256 manifest and rotates only files matching the MEDUSA backup filename pattern inside the configured backup directory. `--keep` is a count of retained backups, not days. The operation is a command-line task; this release does not install a scheduler or run unattended in the background. Use cron, systemd timers or the operating system's task scheduler to schedule it.

## Disaster-recovery drill

For a SQLite backup:

```bash
python scripts/restore_drill.py --manifest ./backups/<backup-file>.manifest.json --target-dir ./recovery-drills
```

The script verifies the manifest digest, file size and backup hash, copies the database into a newly created isolated drill directory, and checks SQLite integrity, foreign keys, expected MEDUSA tables and Alembic revision. It never overwrites the configured source database.

For PostgreSQL, set `MEDUSA_RECOVERY_DATABASE_URL` to a different, empty recovery database and run the same command. The script refuses a target that equals `DATABASE_URL` or contains existing public tables. `pg_restore` is called without `--clean`; the target must be explicitly provisioned as a disposable isolated database. Without a recovery URL, PostgreSQL archive listing is checked, but a full restore is not performed and the report is `warning`.

A restore drill should be repeated after schema migrations, backup tool updates and material infrastructure changes. Keep verified backups off-host or in a separately controlled storage system; this release writes backups to the configured local directory and does not provide cloud object-storage replication or encryption-at-rest management.

## Recording external drill reports

An administrator can register a CLI report in the MEDUSA operational-check history using `POST /operations/checks`:

```json
{
  "check_type": "restore_drill",
  "status": "pass",
  "report": {
    "restore_performed": true,
    "database_engine": "sqlite",
    "integrity_check": "ok",
    "alembic_revision": "0019_operational_observability_checks"
  }
}
```

The API hashes and stores the submitted report immutably. This registration does not independently rerun the restore; preserve the original CLI report and backup manifest as evidence.

## PostgreSQL validation

Run the optional live checks with Docker Compose:

```bash
export POSTGRES_PASSWORD='use-a-new-local-secret'
bash scripts/validate_postgres_v460.sh
```

The helper starts the bundled PostgreSQL 16 service, applies all Alembic migrations, runs `alembic check`, verifies required tables and the immutable-check trigger, and tests PostgreSQL unique-constraint behavior under competing transactions. The concurrent-claim probe validates database uniqueness semantics; it is not a full multiworker HTTP load test of the application.

## Limitations

- PostgreSQL live validation is optional and was not performed in the build environment if Docker/server binaries are unavailable.
- The SQLite backup/restore tests use synthetic fixture databases.
- PostgreSQL full restore requires a separately provisioned empty recovery database and adequate privileges.
- The scripts do not encrypt backup files or copy them off-host.
- The application does not schedule backups; scheduling is an operator responsibility.
- A passing integrity scan or restore drill does not prove data correctness, scientific validity or clinical suitability.
- SHA-256 digests detect accidental modification against a preserved manifest; they are not digital signatures and cannot prevent a database administrator from rewriting both data and hashes.
