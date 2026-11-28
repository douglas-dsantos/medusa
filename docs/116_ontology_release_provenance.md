# 116 — Ontology release provenance

MEDUSA V4.14.0 records the identity and version of ontology releases used to interpret curated context mappings.

Each release record stores an ontology code/name, release version/date, HTTPS source URI, license reference, optional source-content SHA-256, retrieved timestamp, and a MEDUSA-computed release digest. Registering a release is a provenance assertion; it does not independently verify the remote content, license interpretation, or semantic validity.

A context mapping can be linked to a specific release only after its latest independent review is `accepted` and its mapping digest remains valid. The release ontology code must match the mapping target namespace. The release-use row snapshots the exact mapping digest, so later mapping changes cannot silently rewrite the provenance record.

Historical mappings remain usable under the existing V4.13 comparison behavior; absence of a release-use record is reported as missing provenance rather than fabricated retroactively.
