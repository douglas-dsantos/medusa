# MEDUSA V4.93.0-RI1 — Biological research branch integration

## Release identity

- Historical application core: V4.63.0 (recovered, not renumbered)
- Biological branch: V4.84.0-R through V4.93.0-R (reconstructed)
- Integration release: V4.93.0-RI1
- Alembic revision: `0040_biological_module_runs`

This release integrates the reconstructed biology modules into the V4.63 API and persistence layer. It does not recover the missing historical releases V4.64–V4.93. The biological modules remain reconstructions and the original V4.84–V4.93 artifact was not found.

## Integration delivered

1. A versioned `/biology` API namespace is mounted in the existing FastAPI application.
2. Ten reconstructed modules are exposed through typed endpoints.
3. Module executions are persisted in `biological_module_runs`.
4. Every run receives canonical JSON SHA-256 provenance and an audit event.
5. Run records are append-only at the ORM layer and through SQLite/PostgreSQL migration triggers.
6. Read access follows existing viewer/researcher/curator/admin roles; execution requires researcher/curator/admin.
7. Only `synthetic_only` data scope is accepted in this integration release.
8. Existing core routes and core version identifier remain V4.63.0. The API namespace exposes integration release V4.93.0-RI1.

## Endpoints

- `GET /biology/modules`
- `POST /biology/pathways/validate`
- `POST /biology/nutrient-sensing/interpret`
- `POST /biology/senescence/evaluate`
- `POST /biology/bioenergetics/ocr`
- `POST /biology/bioenergetics/redox`
- `POST /biology/mitochondria/simulate`
- `POST /biology/proteostasis/summarize`
- `POST /biology/sasp/describe`
- `POST /biology/extracellular-vesicles/review`
- `POST /biology/interorgan/routes`
- `POST /biology/review-gate/assess`
- `GET /biology/runs`
- `GET /biology/runs/{run_id}`

## Data and interpretation safeguards

- Input is limited to `synthetic_only`; no patient-level or clinical data are accepted by this branch.
- Observed, derived, estimated, and simulated values retain distinct provenance labels.
- Causal assertions require context-matched perturbation/rescue evidence in the relevant modules.
- A review-gate result is a software preflight, not peer review, biological validation, diagnosis, prognosis, treatment advice, or clinical readiness.
- Mitochondrial ODE states are abstract normalized proxies and are not calibrated against human tissue data.
- No claim of biological aging reversal, rejuvenation, or therapeutic effectiveness is produced.

## Database migration

Upgrade: `alembic upgrade head`

The migration adds one table and database-level immutable update/delete triggers. It does not rewrite existing tables or records. Downgrade removes the new table and triggers.

## Validation limitations

SQLite migration and tests are included. A live PostgreSQL migration, multi-worker deployment, performance/load tests, penetration testing, and biological external validation are not claimed as completed.
