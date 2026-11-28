# Curator Review Workspace — MEDUSA V4.2.0

## Purpose

The workspace makes existing import mappings reviewable in a single curator queue. It does not decide biological identity, merge entities, validate source claims, or promote records automatically.

## Queue

`GET /biological-network/curation/queue`

Curator/admin only. Optional filters: `import_id`, `review_status` (`pending`, `approve`, `reject`, `request_changes`, `stale`, `all`), `mapping_status`, plus bounded `limit` and `offset`.

The queue exposes identifiers, mapping state, source release, digest, reviewer and whether the latest review is still bound to the current comparison.

## Side-by-side comparison

`GET /biological-network/curation/mappings/{mapping_id}/comparison`

Returns the exact staged source record, its source-record SHA-256, source catalog/release/payload digest, external bridge/fetch response digest when present, the mapping proposal, a compact current canonical-entity snapshot (when mapped), a digest for that canonical snapshot, and a comparison digest. The endpoint returns HTTP 409 when the staged source record no longer matches the immutable mapping digest.

## Digest-bound review

`POST /biological-network/curation/mappings/{mapping_id}/reviews`

```json
{
  "review_id": "REVIEW-EXAMPLE-001",
  "decision": "approve",
  "rationale": "Independent review rationale for the reviewed synthetic fixture.",
  "comparison_digest": "<64 lowercase hexadecimal characters returned by the comparison endpoint>"
}
```

A curator cannot review their own mapping. A digest mismatch is rejected with HTTP 409. The immutable review row stores the exact source record and canonical snapshot that were reviewed, plus their source and comparison digests. Existing legacy review rows remain readable but have no V4.2 comparison binding and are treated as `stale` in the new workspace; a fresh independent review is required before promotion.

The older review endpoint remains available for compatibility. It now captures the current comparison snapshots and digests on the server at decision time.

## Batch quality reports

Create an immutable report:

`POST /biological-network/imports/{import_id}/quality-reports`

```json
{"report_id": "QUALITY-IMPORT-001"}
```

List reports at `GET /biological-network/imports/{import_id}/quality-reports`.

Read JSON at `GET /biological-network/quality-reports/{report_id}` and CSV at `GET /biological-network/quality-reports/{report_id}?format=csv`.

Metrics include record coverage, mapping state counts, independent review state, source digest mismatches, duplicate source identifiers, multiple mappings for one source record, promotion state, source-terms review, latest workflow digests, snapshot-difference paths and workflow conflict explanations when available. CSV output includes source/release/digest, reviewer/rationale and issue columns, and neutralizes spreadsheet formula-leading values. They are process and governance metrics, not a biological quality score.

## Governance constraints

- Mapping proposals and review records are append-only.
- Reviews are independent from the mapping author.
- Approval binds to the exact source-record and canonical-comparison snapshots.
- Promotion remains a separate curator operation and also requires independent source-terms approval.
- No automatic identity resolution, causal inference, edge creation, or promotion occurs.
- PostgreSQL deployment requires independent validation; the release test suite uses SQLite.
