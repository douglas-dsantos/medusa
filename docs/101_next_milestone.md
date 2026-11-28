# Next milestone — MEDUSA V4.39.0

## Proposed scope: Monte Carlo Precision Governance & Campaign Operations

1. Add online confidence intervals and Monte Carlo standard errors for coverage, failure rates, CRPS differences, and PIT-bin frequencies.
2. Add predeclared stopping rules based on target Monte Carlo precision, with hard maximum budgets and deterministic continuation.
3. Extend campaign sharding from K-factor partitioning to optional named scenario manifests for arbitrary factorial subsets.
4. Add a machine-readable run ledger with package versions, hardware/runtime metadata, per-shard duration, throughput, and interrupted-run recovery checks.
5. Execute and archive the pinned R reference workflow on a host with R/Rscript, then compare explicitly matched methods while keeping related-but-not-identical benchmarks separate.
6. Do not promote any predictive method on a small pilot; require high-replication coverage and interval-width evidence with Monte Carlo uncertainty.

V4.39 should remain synthetic-only and should not change production pooling or clinical-use authorization.
