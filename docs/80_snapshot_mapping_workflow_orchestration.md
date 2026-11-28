# MEDUSA V4.1.0 — Snapshot-to-Mapping Workflow Orchestration

## Purpose

V4.1.0 orchestrates the transition from an immutable external snapshot and its normalized staging bridge to **draft** curated mappings. It does not approve mappings, decide biological identity, create edges, or promote records.

Supported source catalogs remain HGNC, UniProtKB and Reactome, as normalized by V4.0.0.

## Workflow operation

`POST /external-references/staging-bridges/{bridge_id}/workflow-runs`

Request body:

```json
{"workflow_id":"WFLOW-EXAMPLE-001"}
```

The workflow verifies all of the following before processing:

1. The bridge exists and references a successful immutable fetch.
2. The source catalog matches the bridge, and recomputing SHA-256 over the stored response JSON equals both the fetch and bridge response digests.
3. The import batch exists and its payload digest equals the bridge digest.
4. Recomputing SHA-256 over canonical `{records, mapping_profile}` JSON produces the same staging digest.
5. The number of staged records equals the bridge record count.

If a check fails, the workflow stops without creating mapping drafts.

## Mapping candidate rules

For each staged node candidate, the engine checks the namespace/accession against both legacy identifiers embedded in node JSON and curated cross-reference assertions in the ontology-aware identity registry.

| Outcome | Rule | Result |
|---|---|---|
| `matched` | Exactly one identifier match, compatible node type, and compatible or both-unspecified taxon context | Draft mapping to a canonical node; independent review still required |
| `conflict` | An exact identifier exists but node type or taxon conflicts, or the same source identifier repeats inside this batch | Non-approvable conflict draft |
| `ambiguous` | More than one exact candidate, incomplete taxon context, or label-only candidate | No canonical target is selected |
| `new` | No exact identifier or label candidate exists and namespace/accession are present | Draft node payload with deterministic candidate ID; not inserted into the canonical registry |
| `unmapped` | Required identifier metadata is missing | Manual resolution required |

A label match is never considered identity proof. The algorithm does not infer homology, orthology, gene/protein equivalence, interaction or causality. Taxon is checked only by exact identifier equality; no taxonomy ancestry inference is performed.

## Record-level digest binding

Every generated mapping stores SHA-256 of the exact staged record. At promotion time, the code recomputes the digest from the immutable import batch and rejects a mapping if its stored digest does not match the record at its stored index. The workflow report itself also receives a SHA-256 digest. A digest supports integrity checking; it is not a digital signature or source authenticity guarantee.

## Snapshot comparison

The workflow compares the current snapshot with the immediately preceding successful snapshot for the same source, query type and query value, where the preceding snapshot timestamp is earlier than the current snapshot. JSON objects and same-index arrays are compared recursively. The result is a structural difference report, not a biological-significance, evidence-quality or release-semantics assessment.

## Idempotency

A workflow with an existing `workflow_id` returns HTTP 409. A later workflow run for the same bridge detects existing mapping proposals for each record index and does not create duplicate proposals when the source-record digest is unchanged. A digest mismatch is surfaced as stale mapping metadata rather than silently reused.

## Persistence and immutability

`biological_external_staging_workflows` stores the bridge/import/fetch identifiers, source release, both source/staging digests, workflow version, report digest, generated mapping IDs and the report. The table is append-only. Mapping proposals and reviews remain governed by the V3.7.0 independent-review contract.

## API endpoints

- `POST /external-references/staging-bridges/{bridge_id}/workflow-runs`
- `GET /external-references/staging-bridges/{bridge_id}/workflow-runs`
- `GET /external-references/workflow-runs/{workflow_id}`

Bridge responses also expose `workflow_runs_endpoint` and `orchestrate_endpoint`.

## Operational sequence

1. Fetch a source record using the V3.9.0 lookup endpoint.
2. Create its V4.0.0 staging bridge.
3. Run V4.1.0 orchestration.
4. Inspect the immutable workflow report and mapping proposals.
5. Have an independent curator review each acceptable mapping.
6. Perform an independent source-terms assessment.
7. Promote only approved and eligible mappings using the existing controlled promotion endpoint.

Promotion is a governed ingestion step, not biological validation. No workflow operation automatically promotes records.
