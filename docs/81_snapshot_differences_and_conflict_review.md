# V4.1.0 — Snapshot Differences and Mapping Conflict Review

## Snapshot differences

For a given `(source_catalog, query_type, query_value)`, the workflow selects the most recent successful snapshot whose fetch timestamp precedes the snapshot attached to the bridge. It records both fetch IDs, source release labels, response digests, a status (`first_observation`, `changed`, `unchanged` or `not_comparable`) and up to 100 deterministic JSON paths.

JSON arrays are compared by index. A changed item can therefore be reported at a path such as `response.docs[0].name`; changes in array length are reported with `.__length__` and the indexes of added/removed positions. Array order is not normalized or interpreted.

The change report is strictly syntactic. It does not establish that a scientific conclusion changed, that an external source corrected an error, or that a record is more reliable.

## Mapping conflicts

The workflow separates exact identifier, taxonomic and type checks from label similarity. A mismatch becomes `conflict`; incomplete or multiple candidates become `ambiguous`. These statuses are preserved as non-approved mapping proposals so curators can investigate them without the registry being altered.

Same-batch repeated namespace/accession values are flagged. The first occurrence remains the candidate to inspect; later repeated records become conflict records referencing the first index. This is an ingestion-quality warning, not proof that source content is false.

## Governance requirements

- Mapping creation does not confer approval.
- A curator other than the proposal creator must review a mapping.
- Source terms must receive a separate independent review before promotion.
- Only the existing controlled promotion service can create canonical objects and lineage.
- The workflow never creates relation edges from node metadata.
