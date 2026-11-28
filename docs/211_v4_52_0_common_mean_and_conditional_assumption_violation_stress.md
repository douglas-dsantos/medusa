# MEDUSA V4.52.0 — Common-Mean and Conditional-Assumption Violation Stress

## Purpose

V4.52 introduces synthetic stress designs for a valid iid common-mean stream, mean drift and AR(1) dependence. It labels out-of-scope scenarios explicitly and records that the confidence-sequence guarantee does not apply under those violations.

## Statistical contract and assumptions

The feature is a research implementation. Its inferential interpretation is conditional on the exact assumptions stated by the API and caller-supplied protocol. Bounds or nuisance quantities must be justified before inspecting outcome streams. The implementation does not infer that a supplied assumption is true.

## Limitations

These are known-design simulations, not a detector that can certify assumptions from an observed real stream. Coverage frequencies under violations are descriptive only. The valid scenario is a small Monte Carlo check, not a proof.

## Validation

Three tests verify deterministic generation, correct scope flags and input validation.

No clinical inference, diagnosis, prognosis, treatment selection or production evidence pooling is authorized. All included experiments use synthetic data.
