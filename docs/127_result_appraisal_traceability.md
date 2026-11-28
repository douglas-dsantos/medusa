# V4.16.0 — Result-level appraisal traceability

A result may be linked to a study appraisal only when both records refer to the same evidence item and the appraisal's `target_result` exactly matches the extracted result's `result_label` (after trimming surrounding whitespace).

The immutable link records the appraisal input digest, result input digest, evidence identifier and a link digest. Linking does not re-run, reinterpret, or endorse the appraisal. A stale appraisal digest or result digest blocks link creation.

The synthesis-readiness screen verifies existing links and checks whether the underlying appraisal remains digest-valid. A result without a valid linked appraisal remains incomplete for human synthesis planning.

This is result-level provenance, not a claim that an appraisal tool is a valid instrument for every research question.
