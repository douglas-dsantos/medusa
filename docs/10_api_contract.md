# API Contract — MEDUSA V3.2.2

Base URL local: `http://127.0.0.1:8000`. All routes except `GET /` and `POST /auth/token` require a Bearer JWT. OpenAPI docs are public in this prototype, but protected endpoints still check roles.

## Security

| Method | Route | Role | Purpose |
|---|---|---|---|
| POST | `/auth/token` | Public | Login; returns access JWT |
| GET | `/auth/me` | Any authenticated | Current username and role |

## Registry and data

| Method | Route | Role | Purpose |
|---|---|---|---|
| GET | `/domains`, `/domains/{id}` | All | Biological domains |
| GET | `/mechanisms` | All | Twelve Hallmarks catalog |
| POST/GET | `/datasets` | Write: researcher+; read: all | Dataset registry |
| POST | `/subjects` | researcher+ | Pseudonymous/synthetic subject registry |
| POST | `/methods` | researcher+ | Measurement method registry |
| POST/GET | `/variables` | Write: researcher+; read: all | Variable ontology |
| POST | `/model-versions` | researcher+ | Immutable model version record |
| POST/GET | `/measurements` | Write: researcher+; read: all | Measurements and lineage |
| GET | `/measurements/{id}` | All | Measurement detail |

## Research/evidence

| Method | Route | Role | Purpose |
|---|---|---|---|
| POST/GET | `/studies` | Write: researcher+; read: all | Study/protocol metadata |
| POST | `/evidence-sources` | curator/admin | Bibliographic source records |
| GET | `/evidence-sources` | All | Source metadata |
| POST | `/evidence-claims` | researcher+ | Draft claims; curated claims require curator/admin |
| GET | `/evidence-claims` | All | Claims filtered by mechanism/domain |

## Model reproducibility

| Method | Route | Role | Purpose |
|---|---|---|---|
| POST/GET | `/model-runs` | Create: researcher+; read: all | Register/list runs |
| GET | `/model-runs/{run_id}` | All | Run detail, inputs, outputs, events |
| POST | `/model-runs/{run_id}/start` | researcher/admin | `queued → running` |
| POST | `/model-runs/{run_id}/complete` | researcher/admin | `running → succeeded` |
| POST | `/model-runs/{run_id}/fail` | researcher/admin | `queued/running → failed` |

## Audit

| Method | Route | Role | Purpose |
|---|---|---|---|
| GET | `/audit-events` | admin | Query audit events |

## Request correlation

`X-Request-ID` is optional and used only for correlation. It is not an identity credential.

## Error responses

- `401`: missing/invalid/expired token or inactive account.
- `403`: role insufficient or resource/data class is blocked.
- `404`: resource not found.
- `409`: duplicate identifier or invalid state transition.
- `422`: payload, evidence, provenance, dataset, or foreign-key contract failure.

## Example: create estimated output

An estimated/simulated measurement must provide a `model_version_id`, a `model_run_id`, and parent IDs already registered as inputs of that run. It may only be registered while its run is `running`.
