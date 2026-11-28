# MEDUSA V4.57.0 — Predeclared Graphical Online FWER

## Method
This release implements a finite-family, fixed-order graphical alpha-recycling procedure with weighted Bonferroni local tests. Initial weights are declared before seeing p-values and sum to at most one. A nonnegative transition matrix determines how the local alpha of a rejected hypothesis is redistributed to later, still-unprocessed hypotheses; each row sum is at most one. Non-rejected nodes do not recycle their local alpha.

Because the total alpha budget never exceeds the prespecified global alpha, and each marginal p-value is valid under its own null, the first false rejection argument gives strong FWER control by a union-bound accounting of alpha spent before the first false rejection. Dependence between p-values may be arbitrary.

## Important naming boundary
Fischer, Bofill Roig & Brannath's ADDIS-Graphs (2025) use adaptive-discarding ideas and a specific graphical online framework. The MEDUSA module is **not** their algorithm. It is a simpler, auditable graphical alpha-recycling baseline; the paper motivates the need for graph-based online error control, including settings with shared controls.

## Limitations
The family and order must be finite and preregistered. The graph cannot be changed after seeing p-values. The method is not a general-purpose infinite-horizon ADDIS implementation.

## Reference
Fischer, L., Bofill Roig, M. & Brannath, W. (2025). *ADDIS-Graphs for Online Error Control With Application to Platform Trials*. Biometrical Journal 67(5), e70075. DOI: 10.1002/bimj.70075.


## Validation scope
This release was tested with deterministic synthetic fixtures. No clinical use or production evidence pooling is authorized.
