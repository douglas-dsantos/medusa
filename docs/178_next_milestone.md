# Next milestone — MEDUSA V4.38.0

Recommended focus: **High-Replication Campaign Sharding & External R Execution Gate**.

1. Split the full 3,024-scenario source-aligned design into deterministic bounded shards with separate checkpoints and a campaign manifest.
2. Support method-specific outer and inner replication counts (including the published 5,000 outer repetitions for classical methods and 1,000 for NNF bootstrap, where appropriate).
3. Execute the shared synthetic fixture under pinned R versions of `pimeta`, `cdmeta` and `metafor`; preserve `sessionInfo()`, package versions, output digests and endpoint differences.
4. Add a matrix-level Python/R comparison report with predeclared absolute/relative tolerances and explicit non-comparable methods. Treat `cdmeta` as a related method unless its inferential construction is matched exactly.
5. Run selected high-replication scenario shards first and report Monte Carlo precision before expanding the campaign.

Do not promote any predictive method based on the V4.37 functional pilot. External package agreement on one fixture is a software cross-check, not validation of coverage over the scenario population.
