# MEDUSA V4.48.0 — Contamination Fraction Sensitivity & Clean-Mean Identification

## Purpose

V4.48 transforms a time-uniform confidence sequence for an observed mixture mean into a partial-identification sequence for the clean-distribution mean under a predeclared upper bound on contamination fraction and bounded contaminant mean.

## Statistical contract and assumptions

The feature is a research implementation. Its inferential interpretation is conditional on the exact assumptions stated by the API and caller-supplied protocol. Bounds or nuisance quantities must be justified before inspecting outcome streams. The implementation does not infer that a supplied assumption is true.

## Limitations

This is a mixture-model sensitivity analysis, not a Huber contamination confidence sequence for arbitrary contamination. It requires a constant mixture fraction, a valid observed-mixture moment bound, and valid predeclared bounds on contamination fraction and contaminant mean. It can be very wide.

## Validation

Four tests cover zero-contamination identity, monotone widening, invalid parameter rejection and predeclaration.

No clinical inference, diagnosis, prognosis, treatment selection or production evidence pooling is authorized. All included experiments use synthetic data.
