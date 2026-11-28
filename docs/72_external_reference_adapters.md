# MEDUSA V3.9.0 — External Reference Adapters

## Purpose

Provide a bounded, read-only path from MEDUSA to public biological reference services. The adapter layer retrieves public records and stores immutable snapshots. It does not promote, merge, overwrite, or otherwise mutate the canonical biological registry.

## Supported adapters

| Catalog key | Service | Supported query | Request pattern |
|---|---|---|---|
| `hgnc` | HGNC REST | `symbol`, `hgnc_id` | `/fetch/{field}/{value}` with `Accept: application/json` |
| `uniprot` | UniProtKB REST | `accession` | `/uniprotkb/{accession}.json` |
| `reactome` | Reactome Content Service | `stable_id` | `/ContentService/data/query/{stable_id}` |

Hosts are fixed in the adapter. A user cannot submit a URL, hostname, path, arbitrary search expression, or API credential. Source-specific values are syntax-checked before a network request. Redirects are accepted only if the final URL remains HTTPS on the same allow-listed host.

## Retrieval controls

- HTTP timeout: 12 seconds.
- Maximum response body: 2 MiB.
- `Accept: application/json` for record requests (Reactome release metadata uses `text/plain`).
- MEDUSA User-Agent identifies the client.
- Process-local conservative pacing is applied between requests. It does not coordinate multiple application workers or machines.
- 404, 429, non-200, timeout, connection, malformed response and oversized body are stored as explicit outcomes.
- HTTP 429 preserves `Retry-After` when supplied. MEDUSA does not retry automatically.
- Successful results are cached for one hour by source/query key. `force_refresh=true` bypasses cache.

## API

`GET /external-references/sources` lists the fixed supported services and official documentation references.

`POST /external-references/lookups` body example:

```json
{
  "source_catalog": "hgnc",
  "query_type": "symbol",
  "query_value": "TP53",
  "force_refresh": false
}
```

Other examples:

```json
{"source_catalog":"uniprot","query_type":"accession","query_value":"P05067"}
{"source_catalog":"reactome","query_type":"stable_id","query_value":"R-HSA-141409"}
{"source_catalog":"hgnc","query_type":"hgnc_id","query_value":"HGNC:11998"}
```

`GET /external-references/lookups` lists snapshots. Optional filters: `source_catalog`, `query_value`; `limit` is bounded to 500.

`GET /external-references/lookups/{fetch_id}` returns one recorded snapshot.

`GET /external-references/changes/{source_catalog}/{query_type}/{query_value}` compares the two latest successful snapshots for the same lookup key.

## Access control

- Lookup: `researcher`, `curator`, `admin`.
- Catalogue, history, snapshot and diff reads: `viewer`, `researcher`, `curator`, `admin`.
- Every live lookup creates an audit event.

## Scientific boundary

A returned external record is a source assertion, not MEDUSA-validated biological truth. A `success` status means the service returned an object that passed a minimal structural check. It does not prove that an accession is correctly assigned to a node, that annotations are experimentally supported, or that a relationship is causal. Human curation and the V3.7/V3.8 identity and provenance contracts remain separate steps.

## Optional live smoke test

After installing MEDUSA, run `python scripts/smoke_external_sources.py` from the project root. This performs one bounded lookup against each service, prints status/release/digest metadata, does not write to the database and does not modify canonical data. A network/firewall failure is reported as a source error; it is not a software test failure.

## Official service documentation

- HGNC REST web-service help: https://www.genenames.org/help/rest/
- UniProt API documentation: https://www.uniprot.org/api-documentation
- UniProt API retrieval guide: https://github.com/ebi-uniprot/uniprot-manual/blob/main/help/api_queries.md
- Reactome Content Service: https://reactome.org/dev/content-service/

HGNC requests are paced conservatively; the HGNC service documentation states a maximum of 10 requests per second. MEDUSA's process-local limiter is not a distributed rate limiter. See the official HGNC help before deploying multiple workers or increasing throughput.
