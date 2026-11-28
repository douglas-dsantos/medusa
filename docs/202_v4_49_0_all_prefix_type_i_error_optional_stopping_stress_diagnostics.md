# MEDUSA V4.49.0 — All-Prefix Type-I Error & Optional-Stopping Stress Diagnostics

## Purpose

V4.49 extends sparse monitoring diagnostics to inspect every integer prefix in each synthetic stream and records any-time false directional crossings with Wilson Monte Carlo intervals.

## Statistical contract and assumptions

The feature is a research implementation. Its inferential interpretation is conditional on the exact assumptions stated by the API and caller-supplied protocol. Bounds or nuisance quantities must be justified before inspecting outcome streams. The implementation does not infer that a supplied assumption is true.

## Limitations

Empirical stress rates are diagnostics only; a finite number of streams cannot prove the confidence-sequence theorem or establish a precise type-I error rate. This suite exercises four null families and does not validate misspecified bounds.

## Validation

Three tests verify determinism, all-prefix output, Wilson interval behavior and input guardrails.

No clinical inference, diagnosis, prognosis, treatment selection or production evidence pooling is authorized. All included experiments use synthetic data.
