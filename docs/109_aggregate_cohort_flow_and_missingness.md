# 109 — Aggregate cohort flow and missingness

`BiologicalCohortFlowRecord` captures one aggregate cohort-flow report attached to an evidence item. It supports screened, eligible, enrolled, baseline, followed-up, completed and analyzed counts. When successive stages are supplied, later stages cannot exceed the previous reported stage.

Per-variable missingness entries store missing count, denominator and a controlled reason. `missing_count` cannot exceed its denominator. Missingness mechanism labels are restricted to `not_reported`, `unknown`, `MCAR_suspected`, `MAR_suspected` or `MNAR_suspected`; a suspected mechanism requires an explicit basis of at least 20 characters.

The mechanism value is a study-author/curator-reported or suspected statement. MEDUSA does not infer MCAR, MAR or MNAR. Attrition percentages are calculated only when the required aggregate denominators and numerators are present. The report states the denominator and the stage transition.

No participant IDs, person-level rows, direct identifiers or individual trajectories are accepted in this aggregate endpoint. Do not use this registry to store person-level or identifiable cohort data.
