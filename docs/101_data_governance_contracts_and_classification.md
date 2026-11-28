# MEDUSA V4.9.0 — Data contracts, classification and governance

## Purpose

V4.9.0 introduces a technical governance registry for versioned data contracts, append-only classification attestations and immutable point-in-time governance assessments. It is a software governance layer, not a legal opinion, ethics approval, source-license certification or clinical-readiness declaration.

## Data contracts

`biological_data_contracts` stores immutable contract records. Each record contains a resource type, semantic version, status (`draft`, `active`, `deprecated`), canonical JSON contract body, SHA-256 digest, creator and optional superseded contract ID. The database enforces uniqueness for `(resource_type, contract_version)`.

Contracts currently use the `medusa-data-contract/1` envelope with:

- `required_fields`: required properties of the resource representation;
- `field_types`: supported JSON types (`string`, `integer`, `number`, `boolean`, `object`, `array`);
- `classification_allowlist`: permitted classification labels;
- `provenance_required`: whether lineage is required for network node, edge or evidence records;
- a human-readable description.

A curator may register drafts. Only an administrator may publish an `active` record. Contract records are immutable; changing a contract requires a new version that references the previous one. The most recently registered contract for a resource type is treated as the current declaration. If that latest declaration is not active, coverage is not considered active.

The conformance assessor checks all rows up to 1,000 per resource type. When more than 1,000 records exist, the report explicitly marks the result as a sample. Missing attestations and classifications outside the contract allowlist are violations. A sampled result with no observed violations is a warning, not a full-population pass. Contract conformance is a structural check; it does not establish scientific correctness.

## Classification attestations

`biological_data_classifications` stores append-only, resource-scoped statements:

- `synthetic`;
- `public_authorized`;
- `restricted_pseudonymized`.

Access states are `pending`, `approved` and `denied`. Public-authorized records marked approved require a license reference and `terms_reviewed=true`. Restricted-pseudonymized records marked approved require authorization and governance references. A new attestation may supersede an earlier attestation for the same resource; the previous record is retained.

For datasets, the assessor compares the latest attestation against the dataset's existing `source_type`. A mismatch, denial or missing required reference is reported as a failure. Missing or pending attestations are warnings.

These references are internal governance evidence only. Their presence does not prove that a permission, ethics determination or legal basis is valid. A responsible organization must independently verify the documents and applicable requirements.

## Integrity and lineage checks

The readiness report checks:

1. Database integrity (`PRAGMA integrity_check` and `foreign_key_check` for SQLite; connectivity and foreign-key validation state for PostgreSQL).
2. Active contract coverage for populated resource types.
3. Structural conformance to active contracts.
4. Dataset classification coverage and alignment.
5. SHA-256 consistency of successful external snapshots.
6. Agreement between staging bridge source digests and their parent snapshots.
7. Presence of canonical targets referenced by provenance lineage.

The report is point-in-time and immutable. Its digest binds the exact JSON report. A later state change requires a new assessment.

## API

- `POST /governance/data-contracts`
- `GET /governance/data-contracts`
- `GET /governance/data-contracts/{contract_id}`
- `POST /governance/classifications`
- `GET /governance/classifications`
- `GET /governance/summary`
- `POST /governance/assessments`
- `GET /governance/assessments/{assessment_id}`

Curators and administrators may register draft contracts and classifications. Only administrators may publish active contracts. Read-only governance summaries are available to viewer, researcher, curator and admin roles.

## Scientific boundaries

Synthetic test records remain distinct from public reference data and restricted pseudonymized data. An association is not made causal by classification or provenance. Structural data conformance is not biological validation. The governance layer must not be used for diagnosis, prognosis, treatment selection or clinical decisions.
