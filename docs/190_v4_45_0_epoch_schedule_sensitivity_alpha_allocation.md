# MEDUSA V4.45.0 — Epoch Schedule Sensitivity & Alpha Allocation

## Purpose

V4.45 generalizes the V4.44 epoch-intersection composition to predeclared integer growth factors and summable power-law alpha schedules. Multiple schedule hypotheses receive familywise alpha allocation before outcomes are inspected.

## Statistical contract and assumptions

The feature is a research implementation. Its inferential interpretation is conditional on the exact assumptions stated by the API and caller-supplied protocol. Bounds or nuisance quantities must be justified before inspecting outcome streams. The implementation does not infer that a supplied assumption is true.

## Limitations

No schedule is selected after seeing scores. Different schedules are not guaranteed to be uniformly tighter. The construction remains a MEDUSA union-bound wrapper, not the exact Fang et al. boundary.

## Validation

Five tests verify partition coverage, alpha summability, p=2 execution, schedule-family alpha allocation and rejection of duplicate labels.

No clinical inference, diagnosis, prognosis, treatment selection or production evidence pooling is authorized. All included experiments use synthetic data.
