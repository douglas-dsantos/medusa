# MEDUSA V4.38.0 — Sharded Predictive Campaigns & Pinned R References

## Scope

V4.38 adds scenario-level sharding for the V4.37 two-arm predictive validation campaign. The sharding strategy partitions the study-count factor `K` round-robin; for each assigned `K`, every sample-size design, true `tau^2`, and random-effects distribution is crossed as declared in the campaign configuration. Each shard has its own resumable checkpoint and a SHA-256 sidecar. V4.37 checkpoints are historical and are not resumed by V4.38 because the checkpoint schema and normalized configuration now include method-specific draw budgets; start a new V4.38 output directory. A merger verifies full-configuration identity, shard configuration identity, file hashes, non-overlapping scenario IDs, and complete shard-index coverage before producing a consolidated report.

The merged artifact is a reporting snapshot, not an individual resumable shard checkpoint. Resume each shard from its own checkpoint. Only one process may write to a given shard checkpoint; separate shard checkpoints may be run in parallel.

## Method-specific compute budgets

The campaign configuration now accepts `classical_predictive_draws` independently of `pcd_predictive_draws` and `nagashima_bootstrap_draws`. This is backward-compatible: when omitted, `classical_predictive_draws` defaults to `pcd_predictive_draws`. `score_target_draws` and `rank_pit_ensemble_size` continue to control scoring/PIT Monte Carlo budgets. These are inner simulation budgets; outer datasets remain paired across methods so that differences can be analyzed on the same synthetic datasets.

## Commands

Plan three shards:

```bash
python scripts/predictive_campaign_shards_v438.py plan \
  --config examples/v437_article_aligned_72scenario_1000rep.json \
  --output-dir results/v438_campaign \
  --shards 3
```

Run or resume shard zero (use a different `--shard-index` for other shards):

```bash
python scripts/predictive_campaign_shards_v438.py run \
  --config examples/v437_article_aligned_72scenario_1000rep.json \
  --output-dir results/v438_campaign \
  --shards 3 --shard-index 0 --max-batches 10
```

Merge the shard results only after all desired shard work has been run:

```bash
python scripts/predictive_campaign_shards_v438.py merge \
  --config examples/v437_article_aligned_72scenario_1000rep.json \
  --output-dir results/v438_campaign --shards 3
```

The command `--max-batches` limits each invocation, not total campaign size. The CLI caps the estimated draw budget at 10,000,000 per invocation. Resume by repeating the same command and checkpoint location until the shard reports `complete`. Shard configurations and checkpoint identity are immutable; create a new output directory for changed configurations.

## External R reference environment

The R setup pins `pimeta` 1.1.3, `cdmeta` 1.1-1, and `metafor` 5.2-1 and installs `jsonlite`. Install R separately, then run:

```bash
Rscript scripts/install_r_reference_environment_v438.R
python scripts/export_predictive_design_fixture_v438.py \
  --csv examples/v438_reference_fixture.csv \
  --json results/v438_python_reference_fixture.json \
  --bootstrap-draws 1000 --pcd-draws 1000
Rscript scripts/run_r_reference_validation_v438.R \
  examples/v438_reference_fixture.csv results/v438_r_reference_outputs.csv 5000
```

The R script reports `pimeta` Nagashima/HTS/HK, `cdmeta`, and `metafor` REML+HK prediction intervals (including the Riley prediction-type option). `cdmeta` obtains default `tau^2` draws from `pimeta`; this is a related cross-check, not a fully independent replication of that variance component. `metafor` prediction intervals and Partlett–Riley intervals do not use identical approximations; compare only explicitly matched variants. Monte Carlo RNG streams need not agree across languages, so reference comparisons require predeclared tolerances and should not treat small discrepancies as implementation defects automatically.

## Validation completed in this release

- Unit tests cover K-shard partitioning, per-method draw budgets, deterministic resume, merge identity, missing shards, and checkpoint tampering.
- Python compilation and focused statistical regression tests are run during release validation.
- A deterministic pilot runs all shards with reduced test-only evaluator output to verify merge mechanics; it does not benchmark method accuracy.
- R execution remains pending if `Rscript` is not installed in the build environment. The R installer and adapter are provided for a reproducible external run, not represented as executed when unavailable.

## Scientific and safety boundaries

All campaign datasets are generated synthetically. The predictive laboratory assumes one independent effect per study and retains the declared normal-normal working model for interval methods; non-normal generating distributions are stress tests under misspecification. Within-study observed standard errors are conditioned on as supplied model inputs after being generated from study arm sample variances. This is not equivalent to modeling uncertainty in the observed standard errors during interval construction.

No patient data, diagnosis, prognosis, treatment decisions, clinical inference, or production dependent-effect pooling is authorized. A completed campaign records computational completion, not scientific validity, adequate Monte Carlo precision, coverage calibration, or method superiority.
