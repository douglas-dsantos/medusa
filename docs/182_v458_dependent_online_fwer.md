# MEDUSA V4.58.0 — Dependent Online FWER Benchmark & Guardrails

## Motivation
In shared-control, platform, and overlapping evidence settings, sequential test statistics can be dependent. A 2026 paper by Jankovic, Fischer and Brannath develops an asymptotic framework for online FWER control under dependent test statistics. Its guarantees are asymptotic, not finite-sample exact.

## Two explicitly separated tracks
### A. Finite-sample e-process spending
For each hypothesis, supply a valid e-process. Assign fixed weights `w_i >= 0` with `sum w_i <= 1`; reject when its running maximum crosses `1/(alpha*w_i)`. Ville's inequality plus the union bound gives strong FWER <= alpha under arbitrary dependence between hypotheses. This is a conservative, finite-sample baseline.

### B. Asymptotic marginal p-value spending
Convert z-statistics to two-sided normal asymptotic p-values and compare each against a predeclared spending allocation. The FWER statement is explicitly asymptotic and depends on marginal asymptotic superuniformity. No finite-sample exactness is claimed, and the 2026 paper's specific procedure is not reproduced by this adapter.

## Validation
A correlated Gaussian null generator estimates empirical FWER and Monte Carlo standard error. This is a diagnostic, not proof of asymptotic validity.

## Reference
Jankovic, V., Fischer, L. & Brannath, W. (2026). *Asymptotic online FWER control for dependent test statistics*. Statistical Methods in Medical Research 35(8):1693–1708. DOI: 10.1177/09622802261461776.


## Validation scope
This release was tested with deterministic synthetic fixtures. No clinical use or production evidence pooling is authorized.
