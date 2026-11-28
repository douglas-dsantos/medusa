# 117 — Cohort denominators and visit-level missingness

V4.14.0 supplements the V4.13 aggregate cohort-flow record with append-only stage details and visit/variable missingness records.

A stage detail stores the reported count, denominator, unit of analysis, stage order, optional visit, denominator basis, source locator, and digest bound to the parent flow digest. When the stage maps to a standard flow field (screened, eligible, enrolled, baseline, followed-up, completed, analyzed), the detailed count must agree with the parent flow's reported count when that value is present.

Visit-level missingness is recorded per flow, visit, and variable. Each row explicitly satisfies `expected_n = observed_n + missing_n + not_assessed_n`; unresolved assessments have an explicit count rather than being concealed in a percentage. The API calculates the descriptive missing percentage but never infers MCAR/MAR/MNAR, imputes values, or pools denominators.

Reports warn when units of analysis or denominators differ across stages. Counts from participants, samples, specimens, cells, visits, or records are never silently treated as interchangeable. All records are aggregate; participant-level and identifiable data are outside this registry's scope.
