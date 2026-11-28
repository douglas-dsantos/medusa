# MEDUSA V4.46.0 — Simultaneous Vector Catoni Confidence Rectangles

## Purpose

V4.46 adds coordinatewise Catoni/p-Catoni confidence sequences for vector-valued mean targets. A Bonferroni allocation across coordinates yields simultaneous rectangular confidence sets over all requested times, while allowing arbitrary contemporaneous dependence between coordinates.

## Statistical contract and assumptions

The feature is a research implementation. Its inferential interpretation is conditional on the exact assumptions stated by the API and caller-supplied protocol. Bounds or nuisance quantities must be justified before inspecting outcome streams. The implementation does not infer that a supplied assumption is true.

## Limitations

Each coordinate needs its own valid predictable conditional moment bound and constant mean. Bonferroni can be conservative. This is not a full covariance-adaptive multivariate confidence sequence and does not model causal relationships between endpoints.

## Validation

Four tests cover correlated coordinates, familywise alpha allocation, p-moment coordinates and dimension/protocol validation.

No clinical inference, diagnosis, prognosis, treatment selection or production evidence pooling is authorized. All included experiments use synthetic data.
