# Estimand grouping, dependence and variance checks

The preflight groups results only on exact declared dimensions. It does not harmonize ontology concepts, convert units, normalize follow-up times or infer comparable populations. A group is a candidate organizational stratum, not an estimate-ready set.

Repeated outcomes, multiple timepoints, multiple arms, shared controls and overlapping cohorts can create dependence. This release emits conservative warnings based on shared evidence and population descriptors; it cannot establish whether participants overlap. Review source locators, cohort identifiers and publication families before statistical synthesis.

For conventional inverse-variance methods, a standard error or usable confidence interval is generally required. This release only flags when both are absent. It does not derive standard errors from p-values, sample sizes or other summary statistics.
