# MEDUSA V4.55.0 — Online FDR with e-LOND

## Objective
Control the false discovery rate as hypotheses arrive sequentially, without requiring independence or PRDS across their e-values.

## Procedure
For a fixed discount sequence `gamma_t >= 0` with `sum gamma_t <= 1`, the deterministic e-LOND level is

`alpha_t = q * gamma_t * (R_(t-1) + 1)`.

Reject at time `t` when `E_t >= 1 / alpha_t`. The default schedule is `gamma_t = 1/[t(t+1)]`, which sums to one. The implementation clips levels at one, which is conservative relative to the un-clipped level. A randomized Ue-LOND option is available only when independently generated uniforms are supplied and attested.

A published p-to-e calibrator from Xu & Ramdas is included for valid superuniform p-values. It should not be confused with arbitrary transformation of p-values: the specific calibrator and its alpha/gamma inputs matter.

## Guarantee and limitations
Xu & Ramdas prove `FDR(R_t) <= q` for every t under arbitrary dependence of the e-values. The guarantee is only as good as the validity of the supplied e-values. Reusing the same data to construct invalid e-values is not repaired by e-LOND. The randomized variant requires fresh independent uniforms.

## Validation
Tests cover discount mass, sequential thresholds, discoveries, randomized inputs, and calibrator validation.

## Reference
Xu, Z. & Ramdas, A. (2024). *Online multiple testing with e-values*. AISTATS, PMLR 238:3997–4005. https://proceedings.mlr.press/v238/xu24a.html; full text https://arxiv.org/abs/2311.06412.


## Validation scope
This release was tested with deterministic synthetic fixtures. No clinical use or production evidence pooling is authorized.
