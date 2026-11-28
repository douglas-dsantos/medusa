# V3.3.2 — Visit Registry and Longitudinal Data Contract

## Purpose

V3.3.1 knew only measurement timestamps. It could not distinguish a planned visit from a missed visit, and same-day repeats could not be classified as technical or biological replicates. V3.3.2 adds explicit metadata without changing or rewriting historical measurements.

## StudyVisit

`study_visits` is a mutable current-state record. It stores:

- `visit_id`, `subject_id`, `dataset_id`;
- `visit_code` and human-readable `visit_label`;
- `planned_at`, optional `window_start_at` and `window_end_at`;
- optional `actual_at`;
- `visit_status`: `planned`, `completed`, `missed`, `cancelled`, or `unknown`;
- optional controlled `missing_reason`;
- optional `protocol_version`;
- creation and update timestamps.

The planned time must fall within a declared window. A window is optional, but start and end must be supplied together and start cannot be after end. Only planned visits can be transitioned through the status API. A completed visit requires an actual timestamp; a missed or cancelled visit requires a reason code.

The accepted `missing_reason` codes are `not_collected`, `assay_failure`, `participant_unavailable`, `withdrawal`, `administrative`, and `unknown`.

## MissingnessRecord

`missingness_records` is append-only. Each record references one visit and may optionally reference a variable. It records a controlled missingness type and the actor/time that recorded it. Accepted types are the same six controlled codes above.

This is an audit and descriptive data-coverage layer. Recording a reason does not identify the missingness mechanism (MCAR, MAR, or MNAR), and a reason code is not a statistical adjustment.

## Measurement link

A measurement may have nullable `visit_id`, `replicate_group_id`, and `replicate_type` fields. Existing records remain `NULL` and are still valid. New linked measurements must refer to a completed visit with the same subject and dataset. `observed_at` must have the same UTC calendar date as the linked visit's `actual_at`.

A replicate group requires a type: `technical`, `biological`, or `unspecified`. The engine averages records within an explicit replicate group, then averages grouped means and ungrouped observations into one UTC-day value. This avoids allowing a large technical replicate group to dominate a single timepoint merely because it contains more raw rows.

Biological replicate structure is recorded but not fitted as a separate hierarchical level. Distinct visits on the same UTC date are collapsed to one longitudinal timepoint in V3.3.2. This is a documented resolution limit, not a claim that two visits on the same day are biologically identical.

## Measurement method versions

`measurement_methods.method_version` optionally records a method version. Method registry records are append-only in V3.3.2 so an existing method reference cannot silently change meaning. The longitudinal report includes a count by method version; changes in method versions are visible but not automatically adjusted for.

## Synthetic-only enforcement

The Visit Registry rejects non-synthetic datasets. This release does not handle identifiable data, human/animal cohort records, medical records, exposure histories, treatment allocation, or clinical use. A future exposure registry would need a separate design for time-varying exposure, protocol definitions, permissions, ethics, and legal review.
