# 105 — Claim Scope, Study Design and Causal Language

## Controlled study design

- `interventional_experimental`
- `observational`
- `in_vitro`
- `in_silico`
- `systematic_review`
- `database_curated`
- `case_report`
- `unknown`

## Controlled claim scope

- `direct_observation`: an outcome/interaction is reported as observed in the stated context; do not imply universal or causal status.
- `statistical_association`: variables co-vary or an association is reported; association is not itself causal evidence.
- `mechanistic_hypothesis`: an explanation or mechanism is proposed but remains a hypothesis.
- `causal_evidence`: a causality-oriented claim is explicitly described with eligible design and documented causal-inference basis; scope and limitations remain necessary.
- `unknown`: insufficient information to classify.

The API blocks `causal_evidence` when the design is observational, in silico, database-curated, a case report, unknown, or the evidence class is `hypothesis`. It also requires `causal_inference_basis` of at least 20 characters. Eligible designs in this release are interventional experimental, in vitro and systematic review. This is a conservative software gate, not a complete hierarchy of research methods; the design, model, species and context still require expert appraisal.

## Latest review semantics

All curator reviews remain append-only. For current status, V4.10 selects the latest review by `(created_at, review_id)` for each evidence item. A newer `needs_revision` or `rejected` review supersedes an earlier accepted status for current assessment; the historical review is not deleted.

An edge marked `causal_supported` needs at least one linked evidence item whose latest review is `accepted`, decision is `supports`, claim scope is `causal_evidence`, design is eligible and causal basis is recorded. Contradictory accepted evidence remains visible. If accepted reviews both support and contradict, the report records a conflict signal rather than tallying votes.

A mismatch between the submitter's `evidence_direction` and the latest curator decision is also shown. Neither direction is discarded.

## Domain and mechanism taxonomy

`domain_codes` map to the existing MEDUSA domain catalog (`DOM-001` … `DOM-016`). `mechanism_codes` map to the local aging-mechanism taxonomy (`AGE-01` … `AGE-12`). These tags support filtering and aggregation. They are not causal pathways, treatment suggestions or proof of organ-level effects.

## Important limitation

No single design label, database entry, review decision, confidence value or evidence count proves causality. Reports are for research curation and quality control. They do not constitute clinical, regulatory, legal or ethics approval.
