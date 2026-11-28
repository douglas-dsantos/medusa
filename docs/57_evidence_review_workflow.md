# V3.6.0 — Evidence review workflow

## Purpose

V3.5.0 allowed one provenance reference on a network edge. V3.6.0 adds multiple independent evidence items and immutable curator reviews. The evidence item and the review are separate records: a curator evaluates a source-backed item, not a biological truth in the abstract.

## Data model

`biological_network_evidence` stores the edge, source type/reference, evidence class, direction (`supports`, `contradicts`, `unclear`), ordinal evidence level (`E0`–`E6`), study context, source release and limitations.

`biological_network_evidence_reviews` stores a reviewer decision (`supports`, `contradicts`, `uncertain`), a qualitative quality assessment (`high`, `moderate`, `low`, `very_low`, `not_assessed`), review status (`accepted`, `needs_revision`, `rejected`) and notes/limitations.

Every record is append-only. A submitter cannot review their own evidence item. A reviewer correction or reassessment is a new review record; it does not overwrite the previous assessment.

## Conflict flag

An edge is flagged when at least one distinct evidence item has an accepted `supports` review and at least one other evidence item has an accepted `contradicts` review. `needs_revision` and `rejected` reviews do not enter this summary. This is a signal for human curation, not majority voting, meta-analysis, probability, or evidence of causal effect.

## API sequence

1. Register nodes and an edge through the V3.5.0 registry endpoints.
2. Add each independent reference with `POST /biological-network/edges/{edge_id}/evidence`.
3. Have a curator/admin other than the submitter review each item using `POST /biological-network/evidence/{evidence_id}/reviews`.
4. Inspect `GET /biological-network/edges/{edge_id}/evidence` for the review ledger and conflict summary.

DOI/PMID/HTTPS checks validate only reference shape. They do not confirm that a source exists, supports the statement, is retracted, or is methodologically sound.
