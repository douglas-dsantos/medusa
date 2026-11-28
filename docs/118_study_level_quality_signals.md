# 118 — Study-level quality signals

V4.14.0 introduces a domain-specific descriptive signal record for a study/evidence item. The initial internal framework is `MEDUSA_STUDY_QUALITY_SIGNALS/1.0.0`.

Supported domains include protocol registration, sampling frame, selection process, randomization, blinding, measurement validity, confounding control, outcome definition, missing-data handling, attrition reporting, analysis transparency, selective reporting, replication, sample-size justification, model validation, and batch effects.

Each domain receives one explicit judgement: `low_concern`, `some_concerns`, `high_concern`, `not_reported`, `not_applicable`, or `unclear`, accompanied by rationale and optional source locator. A `not_applicable` judgement requires a stated applicability basis.

The record deliberately has no composite score, total ranking, risk-of-bias certification, or evidence-certainty grade. The framework is an internal descriptive checklist, not a validated substitute for design-specific instruments or trained systematic-review methods. Signals are curator-recorded, immutable, and versioned; subsequent assessments create new rows rather than overwrite earlier ones.
