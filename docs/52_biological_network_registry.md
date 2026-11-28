# 52 — Biological Network Registry

## Purpose
V3.5.0 stores versionable, append-only descriptions of entities and relations. Node types: gene, protein, metabolite, cell type, process, organ, system and phenotype. `organism_code` defaults to `unknown`; do not silently assume human biology. External identifiers are stored as namespace/value pairs. Domain codes connect entities to the existing Organ Atlas without asserting that anatomical and functional domains are interchangeable.

## API
- `POST/GET /biological-network/nodes`
- `GET /biological-network/nodes/{node_id}`
- `POST/GET /biological-network/edges`
- `GET /biological-network/edges/{edge_id}`
- `GET /biological-network/graph`
- `POST /biological-network/build-candidate`

Writes require researcher/curator/admin; reads require viewer or above. Records are append-only. Corrections should be new records with explicit versioning/notes in a later extension, not edits in place.

## Synthetic demonstration
Use identifiers such as `SYN-PROTEIN-A` and `SYN-PROCESS-B`, with `synthetic=true`, to test the API. Such examples are software fixtures, not claims about real biology.
