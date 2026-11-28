# V3.6.0 — Network versioning and reproducible snapshots

## Contract

`biological_networks` holds the stable identity/name/description. Each `biological_network_versions` row captures a point-in-time JSON snapshot of selected registered nodes and edges, plus all evidence items and reviews attached to the selected edges at snapshot time. Every edge endpoint must be present in the same snapshot.

The snapshot is canonicalized (sorted keys and compact JSON) and hashed with SHA-256. The hash supports integrity comparison; it is not a digital signature and does not prove source authenticity or biological validity.

Versions are sequential per network and immutable. To change content, create another version with a new selection of current registry node and edge IDs and a human-written change summary. The historical snapshot retains the exact serialized record content that was selected at creation time.

## API

- `POST /biological-network/networks` creates the network and its initial version 1.
- `POST /biological-network/networks/{network_id}/versions` creates the next snapshot.
- `GET /biological-network/networks/{network_id}` lists version metadata.
- `GET /biological-network/networks/{network_id}/versions/{version_number}` reads the complete snapshot.
- `GET /biological-network/versions/compare?base_version_id=...&target_version_id=...` reports added/removed node and edge IDs.

The diff reports added/removed node IDs, edge IDs, evidence IDs and review IDs. It does not interpret the meaning or quality of changes. A new version is not automatically better, more complete, more accurate or more valid than an earlier version.
