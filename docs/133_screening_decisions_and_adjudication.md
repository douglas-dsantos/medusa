# 133 — Screening decisions, reviewer disagreement and adjudication

Screening decisions are tied to both the protocol digest and the exact evidence-result extraction digest. Each immutable record includes reviewer identity from the authenticated actor, stage, round, decision, rationale and optional exclusion reason.

Stages: `title_abstract`, `full_text`, `adjudication`.

Decisions: `include`, `exclude`, `awaiting_full_text`, `unclear`, `duplicate_record`.

Exclusion and duplicate decisions require an explicit reason. Adjudication is curator/admin-only and accepts only include or exclude. Re-review is recorded in a higher `screening_round`; the previous decision is never overwritten.

Screening policy is explicit per protocol:

- `single_reviewer`: at least one full-text reviewer decision per result.
- `dual_independent`: at least two distinct full-text reviewers; unresolved disagreements block selection freeze.
- `dual_independent_with_adjudication`: at least two distinct full-text reviewers; disagreements require a curator adjudication.

The disagreement endpoint reports differences and always returns `automatic_consensus: false`. A selection snapshot can be created when every screened result has a resolved final decision. It may legitimately contain zero included results when all screened records are excluded. The snapshot preserves the exact selection records used and does not silently resolve disagreement.
