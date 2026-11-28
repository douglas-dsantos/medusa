# MEDUSA V4.51.0 — Predictable Covariate-Based Moment-Bound Schedules

## Purpose

V4.51 adds a whitelist of deterministic moment-bound functions driven by covariates declared available before outcomes. It creates an auditable time-varying upper-bound path and passes it to V4.43.

## Statistical contract and assumptions

The feature is a research implementation. Its inferential interpretation is conditional on the exact assumptions stated by the API and caller-supplied protocol. Bounds or nuisance quantities must be justified before inspecting outcome streams. The implementation does not infer that a supplied assumption is true.

## Limitations

The covariate/rule contract supports predictability but cannot verify that the resulting values dominate the true conditional moments. Users must justify the envelope analytically or externally. Arbitrary callbacks and post-outcome fitting are not supported.

## Validation

Four tests cover schedule determinism, execution, unsupported rules, vector alignment and predeclaration.

No clinical inference, diagnosis, prognosis, treatment selection or production evidence pooling is authorized. All included experiments use synthetic data.
