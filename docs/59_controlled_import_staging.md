# V3.6.0 — Controlled import staging

## Supported catalog namespaces

The staging contract recognizes `reactome`, `string_db`, `biogrid`, `kegg`, `gene_ontology` and `generic`. This is a source-label/mapping namespace, not a claim of live API integration or official endorsement.

## Staging contract

`POST /biological-network/imports` receives a structured JSON array of records, source catalog, source release, declared format (`json`, `csv`, `tsv`), optional HTTPS source URI, mapping profile and notes. The caller is responsible for converting CSV/TSV data into structured records before submission.

The server calculates a SHA-256 digest for the canonical staged record array. It rejects common personal/clinical identifier field names and caps the staged content at 500 KB and 500 records. The staging API does not download the URL, fetch any third-party API, validate a source release, verify license terms or guarantee semantic mapping.

## Quarantine by design

A successful response is `staged_for_review` and declares `registry_mutated: false`. The batch remains in its own immutable table. It does not create/update a node, edge or evidence item. Curators must verify source release and license/terms, inspect field mappings, resolve identifier collisions, assess evidence provenance and then create canonical registry records through the normal APIs.

This release intentionally does not provide an automatic promotion endpoint. That avoids turning a syntactically valid external row into an accepted biological fact. Future promotion workflows should be separately reviewed, auditable, and able to record mapping decisions and rejected rows.
