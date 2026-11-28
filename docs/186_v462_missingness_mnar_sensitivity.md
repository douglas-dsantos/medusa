# MEDUSA V4.62.0 — Two-Stage Missingness & MNAR Tipping-Point Analysis

## Methodological motivation
A 2026 scoping review/worked example describes three practical elements: distinguish never-responders from follow-up dropout; compare observed covariates using standardized mean differences; and combine a MAR-oriented IPW analysis with MNAR delta sensitivity and an explicit tipping point.

## Implemented components
1. Diagnostics separately report never-response and dropout patterns.
2. Two-stage IPW computes weights `1/[P(baseline response)*P(follow-up response)]` from propensities supplied by the researcher, with optional percentile truncation and effective sample size.
3. Pattern-mixture delta adjustment shifts predicted missing outcomes by a predeclared delta and finds the first grid value at which the specified decision changes.

## Assumptions and limits
IPW requires sequential conditional MAR, positivity, and correctly specified/valid response probabilities. This module does not fit the propensity models, estimate their uncertainty, or prove MAR. The delta parameter is not identified by observed data; the grid and decision threshold must be justified and declared before looking at sensitivity results. Do not use an illustrative delta threshold as a universal clinical meaningful difference. This is a synthetic research utility, not a patient-data tool.

## Reference
Eriksson, J. (2026). *A pragmatic workflow for handling missing PROM data in registry studies: a methodological scoping review and simulated worked example*. BMC Medical Research Methodology 26:225, published 19 October 2026. DOI: 10.1186/s12874-026-03058-x.


## Validation scope
This release was tested with deterministic synthetic fixtures. No clinical use or production evidence pooling is authorized.
