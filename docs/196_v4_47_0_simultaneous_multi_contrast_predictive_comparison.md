# MEDUSA V4.47.0 — Simultaneous Multi-Contrast Predictive Comparison

## Purpose

V4.47 builds predeclared linear contrasts from common per-replication predictive score matrices and produces simultaneous Catoni/p-Catoni confidence sequences with Bonferroni allocation over contrasts.

## Statistical contract and assumptions

The feature is a research implementation. Its inferential interpretation is conditional on the exact assumptions stated by the API and caller-supplied protocol. Bounds or nuisance quantities must be justified before inspecting outcome streams. The implementation does not infer that a supplied assumption is true.

## Limitations

A direct valid conditional moment bound is required for every contrast; marginal score bounds are not silently combined to manufacture a contrast bound. The score rows must be aligned across methods and represent independent outer replications or satisfy the declared conditional assumption.

## Validation

Three tests cover multi-contrast execution, alpha allocation and rejection of malformed contrasts/bounds.

No clinical inference, diagnosis, prognosis, treatment selection or production evidence pooling is authorized. All included experiments use synthetic data.
