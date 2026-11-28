# MEDUSA V3.9.0 — Source Release and Snapshot Contract

## Immutable snapshot fields

Every actual external attempt produces an append-only row in `biological_external_reference_fetches` containing:

- fixed source catalog and source-specific query type/value;
- allow-listed HTTPS request URI and SHA-256 request digest;
- explicit outcome and HTTP status;
- source release and release date only when the adapter can observe them;
- response count and SHA-256 digest of canonical JSON;
- original parsed JSON response when valid and within the 2 MiB bound;
- error code, bounded error summary and `Retry-After` metadata when applicable;
- UTC retrieval timestamp and requesting account.

The response digest is calculated from UTF-8 JSON serialized with sorted keys and compact separators. It is a content-integrity fingerprint, not a source signature and not proof that the remote record is authentic beyond the HTTPS request context.

## Release metadata

- HGNC: adapter reads the source's `/info` metadata and records `lastModified` if available.
- UniProtKB: adapter captures `x-uniprot-release`, `x-uniprot-release-date` or `Last-Modified` headers when present.
- Reactome: adapter asks `/data/database/version` and records the returned release string when available.
- If metadata is absent or unavailable, `source_release` remains `unreported`. MEDUSA never invents a release number from the retrieval date.

## Cache behavior

Only successful snapshots are cacheable, for one hour. A cache hit returns the original fetch ID and original retrieval time; it does not create a new immutable row. `force_refresh=true` always bypasses the cache. Not-found and failed attempts are not cached, so a later request can retry.

## Snapshot comparison

The comparison endpoint takes the latest two successful snapshots for the same normalized source/query key. It reports:

- `first_observation` when one successful snapshot exists;
- `unchanged` when digests match;
- `changed` when digests differ, with deterministic changed JSON paths;
- `not_comparable` if the stored content is unavailable;
- `no_successful_snapshot` when there are no successful snapshots.

This is structural JSON comparison only. It does not calculate biological impact, evidence quality, pathway changes, semantic identity or causality. Nested list changes are reported at the list field rather than semantically matched by biological identity.

## Canonical registry isolation

External fetch rows have no foreign key to canonical nodes and no route that promotes them. Canonical promotion remains controlled by the V3.7 import mapping, independent review, licensing/terms decision and provenance lineage process. A future connector-to-staging bridge must preserve the original payload digest and source release; this release deliberately does not create that bridge automatically.
