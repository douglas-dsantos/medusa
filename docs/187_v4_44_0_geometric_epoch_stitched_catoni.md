# MEDUSA V4.44.0 — Geometric Epoch-Stitched Catoni Confidence Sequences

## Scope

V4.44 adds a transparent geometric epoch-wise alpha-spending/intersection wrapper around the endpoint-governed Catoni/p-Catoni confidence sequences in V4.43. Epoch lengths are 1, 2, 4, 8, ... and epoch error budgets are alpha_j = alpha * 6/(pi^2 j^2), whose infinite sum is alpha. For each epoch, MEDUSA runs the V4.43 time-uniform sequence on the observed portion of that epoch and intersects all available epoch confidence sets. By a union bound, the intersection is simultaneously valid over time if each epoch sequence is valid at its allocated alpha_j and the common-mean/conditional-moment assumptions hold.

This is a MEDUSA geometric epoch-stitching composition; it is **not** claimed to reproduce verbatim the paper-specific stitched boundary in Fang et al. It is deliberately named differently to avoid overstating source equivalence. The method can be conservative and intersections can be empty when assumptions fail or a low-probability error event occurs.

## Assumptions

- Constant mean across the full stream and across epochs.
- Per-observation conditional central p-th moment upper bounds are valid, predictable and predeclared.
- Epoch partition and alpha weights are fixed before observing outcomes.
- No mean drift or arbitrary dependence outside the conditional-moment condition.

## Diagnostics

At every requested prefix, reports each epoch interval, its alpha allocation, and the intersection. Empty intersections are explicitly reported and are never replaced with a convex hull or fabricated interval.

## Validation

Tests cover partition exactness, alpha summability, p=2 and 1<p<2 execution, reference-mean inclusion in deterministic synthetic streams, and invalid protocol rejection. These are implementation tests, not external proof or empirical coverage validation.

## References

1. Fang G, Bhatt S, Li P, Samorodnitsky G. Catoni-type Confidence Sequences under Infinite Variance. *Statistica Sinica*, DOI: 10.5705/ss.202024.0249. The paper motivates tighter stitched constructions; V4.44 implements the explicitly documented epoch-wise union-bound composition, not a verbatim implementation of its boundary.
2. Wang H, Ramdas A. Catoni-style confidence sequences for heavy-tailed mean estimation. *Stochastic Processes and their Applications*. 2023;163:168–202. DOI: 10.1016/j.spa.2023.05.007.

Synthetic-only. No clinical inference or production evidence pooling is authorized.
