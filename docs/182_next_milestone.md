# Next milestone — MEDUSA V4.40.0

## Proposed title

**Monte Carlo Campaign Extension & Continuous-Metric Precision Diagnostics**

## Proposed work

1. Add explicit, auditable checkpoint migration for increasing the maximum outer-replication cap without changing the DGP, method roster, seed derivation, sample-design grid or precision criteria.
2. Add valid bounded-score transformations for selected continuous performance metrics where scientifically justified, rather than reusing an unbounded-mean stop rule.
3. Investigate time-uniform confidence sequences for paired bounded comparisons and simultaneous superiority/non-inferiority claims; predeclare margins and multiplicity.
4. Add performance budgets and memory measurement where portable, retaining throughput by shard.
5. Run selected external R references when an R environment is available and reconcile fixtures by numeric tolerance and package version.

## Non-goals

- No clinical use or patient-level inference.
- No automatic selection of a winning predictive method based on one score.
- No production pooling of dependent effects.
- No claim that Monte Carlo precision proves scientific validity.
