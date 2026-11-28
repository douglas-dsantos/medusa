# MEDUSA V4.50.0 — Analytic Moment-Envelope Audit & Calibration Registry

## Purpose

V4.50 adds a deterministic audit that compares caller-supplied theoretical conditional central moments with the predeclared upper-bound path, including a synthetic heteroscedastic normal envelope generator.

## Statistical contract and assumptions

The feature is a research implementation. Its inferential interpretation is conditional on the exact assumptions stated by the API and caller-supplied protocol. Bounds or nuisance quantities must be justified before inspecting outcome streams. The implementation does not infer that a supplied assumption is true.

## Limitations

A pass only means the supplied truth path is below the supplied bounds. The module cannot verify unknown real-data assumptions or prove the source is correct. Empirical sample moments are not accepted as proof of a conditional moment bound.

## Validation

Three tests cover true-envelope pass, underbound detection and provenance/parameter validation.

No clinical inference, diagnosis, prognosis, treatment selection or production evidence pooling is authorized. All included experiments use synthetic data.
