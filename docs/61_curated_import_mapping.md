# MEDUSA V3.7.0 — Curated import mapping

## Purpose

V3.7.0 adds a controlled mapping layer between immutable source batches and the canonical biological registry. A staged record is not a canonical entity. Suggestions are string-based candidates only and must be checked against organism/taxon, namespace, source release, biological context, and applicable terms.

## Workflow

1. Create an immutable import batch with source catalogue, release, source URI when appropriate, payload digest, and staged records.
2. A curator other than the batch author records source terms using `POST /biological-network/imports/{import_id}/license-reviews`. The latest assessment must be `approved_for_ingestion`, `terms_checked=true`, and `ingestion_permitted=true` before any promotion. Record attribution obligations and redistribution/derivative permissions.
3. Configure `mapping_profile` with optional `source_identifier_path`, `label_path`, and `identifier_namespace` values.
4. Call `GET /biological-network/imports/{import_id}/mapping-suggestions`. The endpoint performs only local string comparisons against node identifiers and labels. It does not mutate the registry or prove semantic identity.
5. Submit explicit mapping proposals with `POST /biological-network/imports/{import_id}/mappings`. Mapping status is `new`, `matched`, `ambiguous`, `unmapped`, or `conflict`; the strategy is `exact_identifier`, `cross_reference`, `label_candidate`, or `manual`.
6. A curator other than the mapping author independently reviews each proposal using `POST /biological-network/import-mappings/{mapping_id}/reviews`.
7. Only mappings whose latest independent decision is `approve` can be promoted with `POST /biological-network/imports/{import_id}/promote`.
8. Query source lineage for an entity using `GET /biological-network/provenance/{node|edge|evidence}/{entity_id}`.

## Promotion behavior

Promotion is a single database transaction. New entities are created in dependency order: nodes, edges, then evidence. A `matched` mapping points to an existing canonical entity and does not recreate it. One source record is promoted to at most one canonical entity across the entire batch; a mapping can only be promoted once. If a source row conceptually contains multiple entities, split it into multiple staged records or use a future multi-entity mapping contract rather than silently creating several mappings from one index. All promoted records receive immutable source-lineage records with the original record digest, source catalogue/release, source identifier, mapping method, curator/promotion metadata, and the source-terms review that gated ingestion.

A database transaction rollback is performed if any dependency, duplicate identifier, foreign key, or validation check fails. A successful promotion is a controlled ingestion event, not scientific validation of a source statement.

## Limits

- The current suggestion engine performs exact namespace/value matching and case-insensitive exact label equality only. It is not a biological ontology reasoner or sequence-based matcher.
- No live remote API fetch is performed in this release.
- No catalogue license is presumed. Confirm source terms, attribution, redistribution, and derivative-data requirements before staging or promoting imported records.
- Source content remains the responsibility of the data curator; the MEDUSA digest proves payload identity, not authenticity or accuracy.
- The staging contract rejects common personal/clinical identifier field names. This is a safeguard, not a privacy certification.
- The recorded source-terms assessment is an internal governance record, not legal advice, and does not replace institutional legal/compliance review.
- Clinical, patient-level, or personally identifying datasets remain outside the synthetic-only release scope.
