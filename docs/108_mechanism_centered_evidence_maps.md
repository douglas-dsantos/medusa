# V4.11.0 — Mechanism-Centered Evidence Maps

## Purpose

The mechanism map organizes existing immutable biological nodes, edges, evidence records and the latest evidence reviews into a descriptive, point-in-time view. It does not create facts or infer unrecorded biology.

## Mechanism scope

`GET /biological-network/mechanism-maps?scope_type=mechanism&mechanism_codes=AGE-07` returns edges whose linked evidence explicitly includes the requested mechanism code. Each evidence item retains its `study_design`, `claim_scope`, direction, source reference and latest review state.

## Cross-domain scope

The map compares the domain codes assigned to the source and target nodes. A pair of distinct domain codes is reported as a `cross_domain_edge`. Only a registered edge whose `relation_type` equals `organ_cross_talk` is labelled `registered_cross_organ_edge`.

The domain catalog is intentionally broader than a strict anatomical organ ontology: entries may describe organs, systems or functional domains. Therefore, different domain codes do not independently establish a physiological organ-to-organ pathway.

## Snapshot contract

A curator or administrator can create a snapshot with `POST /biological-network/mechanism-maps/snapshots`. The stored JSON includes selected filters, nodes, edges, domains, mechanisms, evidence metadata and latest reviews. A SHA-256 digest is computed over canonical JSON. Retrieval recalculates the digest; snapshots are append-only.

## Interpretation

- Membership in a map is descriptive, not a causal inference.
- Evidence conflicts remain visible; there is no majority-vote resolver.
- A review decision is curation metadata and does not certify scientific truth.
- Map results do not imply temporal ordering, direction of physiological effect, mediation or intervention response.
