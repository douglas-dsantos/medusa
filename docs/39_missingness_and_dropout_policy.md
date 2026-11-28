# V3.3.2 — Missingness and Dropout Policy

## Data representation

A scheduled visit is a row in `study_visits`, even if no measurement is entered. Its status records whether it is planned, completed, missed, cancelled, or unknown. A controlled reason can be recorded, and variable-specific absence can be attached through an append-only `missingness_records` row.

An absent measurement is never interpreted as zero, normal, unchanged, or a negative result.

## Statistical treatment in V3.3.2

The longitudinal report summarizes visit statuses and missingness reason counts. It does not:

- impute absent values;
- interpolate between observed dates;
- carry the last observation forward;
- weight participants by visit probability;
- fit a joint dropout/outcome model;
- distinguish MAR from MNAR from the reason code alone;
- claim that missingness is ignorable.

The simulation script includes MCAR and informative-dropout stress tests, but these are generated scenarios only. No dropout correction is applied to any observed data.

## Future study requirement

A future analysis plan must define the target estimand, visit schedule, expected windows, reasons for missingness, dropout definition, outcome distribution, and assumptions about missingness. Sensitivity analyses should be selected to match the study design, not added as a generic checkbox. Multiple imputation or weighting must preserve participant clustering and be compatible with the substantive model; MNAR sensitivity analysis requires explicit, defensible assumptions.

## Governance boundary

Only synthetic datasets are accepted in the present Visit Registry. Human and animal research records require institution-specific ethical approval or documented exemption, legal basis and purpose limitation, access controls, retention rules, information-security controls, and applicable regulatory review before any ingestion feature is considered.
