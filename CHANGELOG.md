# MEDUSA V4.93.0-RI4 — Reproducible GSE134986 Workflow

- Added a predeclared study/sample manifest and exact GEO sample audit for all 28 GSM records.
- Added GEO ↔ ENA/SRA crosswalk with multiple-run support and explicit identifier provenance.
- Added secure FASTQ planning/download, disk reserve, MD5/size/gzip checks and SHA-256 lineage.
- Added Ensembl 97 reference/annotation preparation and deterministic Salmon index inventory.
- Added Salmon 0.14.1 `--noLengthCorrection` quantification and FASTQ mate-order validation.
- Added tximport 1.8.0 / DESeq2 1.20.0 historical-strict workflow with five paper-linked pairwise contrasts plus separately reported factorial reanalysis.
- Added supplementary-table comparison diagnostics and RI3 import-bundle generation with strict artifact provenance.
- Added research dossier gates; calibration and biological validation remain blocked.
- All tests in this release use synthetic fixtures. No real GSE134986 files were downloaded or analyzed in the build environment.

---

## 4.93.0-RI3 — Transcriptomics Integration

Controlled ingestion of processed transcriptomics matrices, sample manifest auditing, per-sample QC, externally computed differential-result validation, candidate ISR/mtUPR transcript-expression summaries, optional GMT ORA using the measured-gene universe, immutable registry and lineage links to model/evidence/variable context. Raw-read quantification, DESeq2/edgeR/limma execution, calibration and clinical use are not implemented/authorized.

## 4.63.0 — Integrated Sequential Research Review Gate

Integrated research-readiness gate across prequential registry, FDR/FDR-sup, graphical FWER, shift reference validity, ACI accounting, MNAR sensitivity, numeric ledgers, and external review.

## 4.62.0 — Two-Stage Missingness & MNAR Tipping-Point Analysis

Separate never-response from follow-up dropout, report standardized mean differences, compute two-stage IPW from supplied propensities, and perform predeclared pattern-mixture delta/tipping-point sensitivity.

## 4.61.0 — Adaptive Conformal Inference & Long-Run Coverage

Adaptive conformal inference alpha updates with a telescoping long-run miscoverage bound, explicit stopping when alpha exits its admissible interval, and no per-time conditional coverage claim.

## 4.60.0 — Distribution-Shift Detection & Delay Evaluation

Synthetic evaluation of shift detectors with false-alarm probability, post-change detection probability, pre-change alarms, conditional detection delay, and right-censoring.

## 4.59.0 — Fixed-Reference Conditional Conformal Test Martingales

A fixed-reference conditional conformal test-martingale consumer that requires a frozen reference digest, provider provenance, conditional-superuniformity attestation, predictable betting fractions, and log-domain evidence.

## 4.58.0 — Dependent Online FWER Benchmark & Guardrails

Separate finite-sample e-process alpha-spending from asymptotic z-p-value spending for dependent online hypotheses, with correlated-null simulation and Monte Carlo error reporting.

## 4.57.0 — Predeclared Graphical Online FWER

A finite-family predeclared graphical alpha-recycling procedure with weighted Bonferroni local tests, fixed order, transition-matrix validation, and an explicit statement that this is not ADDIS-Graphs.

## 4.56.0 — FDR-Sup with Adjusted Running Maxima

FDR-sup testing with the admissible square-root adjuster applied to running maxima, common-filtration checks, e-BH on adjusted e-processes, and explicit rejection of naive raw-max e-BH.

## 4.55.0 — Online FDR with e-LOND

Online e-LOND FDR control under arbitrary dependence, summable discount sequence, sequential e-value thresholds, optional independent randomization, and a published p-to-e calibrator.

## 4.54.0 — Prequential Evidence Registry & Filtration Integrity

Prequential evidence registry with common-filtration identifiers, preregistered null digests, append-only event hashing, per-stream monotonic time, and Ville anytime-p values.

## 4.53.0 — Sequential Inference Governance & Research Review Gate

MEDUSA research core: auditable readiness gate for sequential predictive-inference protocols and independent scientific review.

## 4.52.0 — Common-Mean and Conditional-Assumption Violation Stress

MEDUSA research core: synthetic stress tests for mean drift and conditional-dependence assumption violations.

## 4.51.0 — Predictable Covariate-Based Moment-Bound Schedules

MEDUSA research core: deterministic covariate-predictable conditional moment-bound paths with explicit provenance.

## 4.50.0 — Analytic Moment-Envelope Audit & Calibration Registry

MEDUSA research core: deterministic audit of declared predictable moment envelopes against known synthetic conditional moments.

## 4.49.0 — All-Prefix Type-I Error & Optional-Stopping Stress Diagnostics

MEDUSA research core: all-prefix synthetic null stress testing for time-uniform Catoni confidence sequences.

## 4.48.0 — Contamination Fraction Sensitivity & Clean-Mean Identification

MEDUSA research core: partial identification of clean means under predeclared bounded-mixture contamination sensitivity.

## 4.47.0 — Simultaneous Multi-Contrast Predictive Comparison

MEDUSA research core: simultaneous time-uniform Catoni inference for predeclared linear contrasts between predictive methods.

## 4.46.0 — Simultaneous Vector Catoni Confidence Rectangles

MEDUSA research core: familywise coordinatewise Catoni confidence rectangles for vector mean endpoints.

## 4.45.0 — Epoch Schedule Sensitivity & Alpha Allocation

MEDUSA research core: predeclared geometric epoch and alpha-spending sensitivity for Catoni confidence sequences.

## 4.44.0 — Geometric Epoch-Stitched Catoni Confidence Sequences

MEDUSA research core: geometric epoch-wise alpha-spending and intersection wrapper for endpoint-governed Catoni/p-Catoni confidence sequences.

## 4.43.0 — Endpoint-Governed Catoni Sequences & Predictable Non-IID Moments

- Added endpoint-specific moment protocols keyed exactly by scenario, metric, confidence level and candidate method. Every primary and sensitivity bound requires predeclared status and documented analytic/external provenance; incomplete and extra protocol keys are rejected.
- Added time-varying predictable conditional central-moment upper bounds `v_t` for Catoni and p-Catoni sequences. Independent non-identically distributed observations are supported when they share one constant target mean and every per-time conditional moment bound is valid. Mean drift is explicitly excluded.
- Added sensitivity analysis over separately predeclared bound scenarios, with Bonferroni allocation across endpoint × bound-assumption families. The engine reports direction stability and does not select the most favourable bound post hoc.
- Matched the p-Catoni `1<p<2` default lambda tuning to the public Wang–Ramdas reference implementation, including its cap at one; equation-level checks cover the influence function and tuning schedule. No external runtime concordance is claimed.
- Added deterministic null stress under heteroscedastic normal, heteroscedastic Student-t(3), centered exponential and heteroscedastic Student-t(1.6) with finite p=1.3 moment.
- Added CLI runners and a template config for endpoint-specific bound analysis. No public API route or database schema change; synthetic-only, clinical use and production pooling remain unauthorized.
- Validation environment has no R/Rscript or live PostgreSQL; external R and PostgreSQL tests remain pending.

## 4.42.0 — Heavy-Tail Catoni Confidence Sequences & False-Superiority Stress Testing

- Added a native Catoni-style time-uniform confidence sequence for the mean of paired predictive-loss improvements under a known, predeclared upper bound on the conditional variance. Confidence-set endpoints are obtained by monotone numerical inversion of the Catoni estimating equation.
- Added the p-Catoni extension for `1 < p < 2`, requiring a known upper bound on the conditional central p-th moment; this supports selected infinite-variance distributions when the stated moment exists.
- Added paired checkpoint comparison with orientation `baseline loss - candidate loss`, Bonferroni alpha allocation across scenario × candidate × metric endpoints, predeclared moment-bound provenance, completeness/failure gates, and optional practical superiority margin.
- Added a deterministic null false-superiority stress pilot over normal, unit-variance Student-t(3), contaminated normal, and Student-t(1.6) with a finite 1.3-th absolute moment. The pilot monitors selected prefixes; empirical rates are diagnostics and do not prove theoretical coverage.
- Added tests for Catoni influence functions, p-Catoni moments, root inversion, time-uniform path output, predeclared-bound enforcement, null stress reproducibility, and incomplete-campaign blocking.
- No database migration or public API route change. Synthetic-only; clinical use and production evidence pooling remain unauthorized.
- Validation environment does not have `Rscript` or a live PostgreSQL server; external `seqcomp` and PostgreSQL validation remain pending.

## 4.41.0 — Robust Paired Inference & Sequential Reference Adapter

- Added robust paired-difference summaries for mean, median, trimmed mean and winsorized mean, with MAD, skewness/kurtosis and tail diagnostics. These remain separate estimands.
- Added an exact sign test for zero median and an order-statistic median confidence interval under iid continuous paired differences; the interval is withheld when ties are present or the sample is too small for a finite interval.
- Added deterministic paired-difference percentile bootstrap intervals for mean, median and trimmed mean. Candidate and baseline are differenced within each outer synthetic replication before resampling. Requested familywise tails are withheld when the finite bootstrap ensemble cannot resolve them.
- Added a checkpoint-wide robust comparison workflow with Bonferroni multiplicity, failure/completion gates and no inferred superiority/non-inferiority margins.
- Added paired-loss CSV export and an optional `seqcomp` 0.3.0 R adapter using `cs_asymptotic()` with familywise alpha allocation. It is documented as asymptotic with finite-variance assumptions, not finite-sample distribution-free. CRPS/interval width are not sent through bounded-score empirical-Bernstein/e-process routes or SMCS.
- Added tests for heavy-tailed samples, distinct estimands, exact median interval, ties, small n, bootstrap reproducibility/resolution, failure gates and paired stream export.
- No database migration or public API route change. Synthetic-only; clinical use and production evidence pooling remain unauthorized. External R and PostgreSQL validation remain pending in environments without those runtimes/services.

## 4.40.0 — Campaign Extension, Paired Inference & Resource Governance

- Adds an append-only, SHA-256 hash-chained extension ledger for increasing only `outer_replications` on existing V4.38/V4.39 checkpoints. The extension verifies the previous report/checkpoint identity, preserves scenario seeds and replication indices, archives prior reports by retaining them unchanged, and provides a new report path for the extension.
- Adds fixed-horizon paired t-interval comparisons for CRPS and interval width against a registered baseline, with Bonferroni multiplicity adjustment across the declared scenario × method × metric/level family. Superiority/non-inferiority classifications require user-supplied margins; the documentation requires those margins to be set before comparative outcomes are examined.
- Adds method-level continuous-metric summaries with outer-replication MCSEs and separate inner CRPS Monte Carlo contributions. Shared target draws mean inner-error covariance is not assumed to be zero, so components are reported separately rather than collapsed into a potentially misleading total MCSE.
- Adds campaign-completeness and fit-failure gates for inferential labels. Incomplete campaigns and scenarios with unresolved fit failures remain descriptive only. Continuous metrics are fixed-horizon only; no sequential stopping rule is applied to unbounded CRPS or interval width.
- Adds per-invocation resource snapshots and a hash-chained shard resource ledger, including RSS current, process-lifetime peak RSS where supported, CPU time, wall time, and environment metadata. Process-lifetime peak RSS is explicitly not represented as shard-exclusive memory.
- Adds a V4.40 resume/merge CLI for extended shards. No database migration or public API route changes. Synthetic-only; clinical use and production evidence pooling remain unauthorized.
- Adds verified crash recovery when the checkpoint commit succeeds but the external extension-ledger sidecar remains an exact valid prefix; divergent and ahead-of-checkpoint sidecars are rejected.
- Integrated real-engine synthetic smoke: 10 initial replications extended to 20, 20/20 valid datasets, 0 failures, 10 methods and 18 paired comparisons; the precision target was not reached and no winning method was declared.
- Methodological watchlist: CRAN `seqcomp` 0.3.0 (2026-09-27) adds sequential model-confidence sets. Its bounded empirical-Bernstein/e-process routes require a known score-difference bound; its asymptotic CS route for unbounded differences is not finite-sample. V4.40 does not apply bounded sequential guarantees to unbounded CRPS/width.
- Validation: selected tests executed in groups; live R/seqcomp and PostgreSQL checks remain unavailable in this environment.

## 4.39.0 — Monte Carlo Precision Governance & Adaptive Campaign Execution

- Adds precision planning for bounded mean conditional coverage, including worst-case empirical-Bernstein and fixed-look normal-approximation sample-size estimates with clearly separated guarantees.
- Adds two-sided empirical-Bernstein bounds for `[0,1]` conditional-coverage observations. The release allocates familywise alpha across declared scenario × method × confidence-level endpoints, both tails, and every sample-size look using a `1/n^2` spending schedule.
- Adds a precision gate that checks all declared endpoints and stops only when minimum replication counts and target half-widths are satisfied, all scenarios have zero fit failures and completed/valid/failure accounting is consistent, or when the configured outer-replication cap is reached. Fit failures block precision promotion to avoid silent complete-case conditioning.
- Reports outer Monte Carlo standard errors for CRPS, interval width and paired CRPS differences; these unbounded metrics remain descriptive and do not drive sequential stopping.
- Adds resumable precision-governed single-campaign and sharded-campaign runners, global endpoint multiplicity across shards, report hash validation and merge validation.
- Adds per-batch wall time, outer datasets processed, throughput, checkpoint flush counts, Python/platform/CPU metadata.
- No database schema or public API route changes. Synthetic-only; clinical use and production evidence pooling remain unauthorized.
- Validation: selected tests and focused integration checks only; PostgreSQL and external R validation remain environment-dependent.

## 4.38.0 — Sharded Predictive Campaigns & Pinned R Reference Adapters

- Added deterministic scenario-level sharding by K with independent per-shard checkpoints, SHA-256 sidecars, resume, and a strict merger that checks configuration identity, shard completeness, non-overlapping scenario IDs, and checkpoint hashes.
- Added a separate `classical_predictive_draws` budget; it defaults to `pcd_predictive_draws` for backward compatibility. PCD, classical forecast generation, Nagashima bootstrap, future-target scoring, and rank-PIT ensemble budgets can now be tuned independently.
- Added CLI commands to plan, run/resume, and merge scenario shards. The merged artifact is a consolidated report; resumable source-of-truth checkpoints remain shard-specific. Each shard checkpoint requires a single writer.
- Added a pinned external R environment for `pimeta` 1.1.3, `cdmeta` 1.1-1, and `metafor` 5.2-1, plus an R adapter for Nagashima, HTS, HK, CD-propagation, and REML/HK Riley prediction intervals.
- `cdmeta` remains a related, partially dependent cross-check because its default tau-squared samples come from `pimeta`. `metafor` prediction intervals and Riley-type intervals are distinct approximations and are not treated as interchangeable.
- No R execution is claimed where Rscript is unavailable; installer and runner are packaged for external execution. Campaign pilot validates sharding mechanics, not predictive method quality.
- No DB migration, public API endpoint, observed-evidence workflow, clinical inference, or production dependent-effect pooling authorization.

## 4.37.0 — Design-Variable Predictive Validation & External Reference Adapters

- Added a two-arm mean-difference DGP with equal arm allocation, study-specific total sample sizes, chi-square generated arm sample variances, observed standard errors derived from those variances, and theoretical sampling variances used for observed-effect generation.
- Added the six 2026 paper DGP families: normal, skew-normal with target skewness 0.50/0.75/0.99, the authors' `EnvStats::rnormMix` bimodal mixture (component means `mu ± 0.8*tau`, variances `tau^2/5` and `0.52*tau^2`), and uniform; also retained Student-t and contaminated-normal stress DGPs. The standardized bimodal generator now matches the public source parameterization and preserves unit variance.
- Added the article-aligned grids for K, total sample size, tau-squared and distribution families. The included 72-scenario / 1,000-replication campaign is a selected subset, not a full reproduction of the article's 3,024 scenarios or method-specific replication counts.
- Added an atomic, deterministic, resumable synthetic campaign runner with configuration digest, CRPS, conditional-coverage distribution, interval widths, per-target randomized ensemble-rank PIT, sample-SE diagnostics and failure accounting.
- Added a pinned five-study synthetic fixture and R replication scripts for `pimeta` (Nagashima/HTS/HK), `cdmeta` (confidence-distribution predictive interval) and `metafor` (REML/HKSJ Riley PI). `cdmeta` obtains its default tau-squared draws through `pimeta`; this is a partially dependent cross-check. R execution remains pending because R/Rscript is unavailable in the build environment.
- Pilot: 2 scenarios, 20 valid synthetic meta-analyses, 10 methods, 0 failures. Functional small pilot only; no coverage or method-superiority claim.
- No DB migration, public API endpoint or dependent-effect pooling change. Synthetic-only; clinical use and production pooling remain unauthorized.

## 4.36.0 — Expanded Predictive Benchmark & Distributional Calibration

- Expanded the predictive interval roster to the six HTS variants tested by Mátrai et al. (2026), plus Nagashima bootstrap, Wang–Lee, PCD-full and PCD-fixed.
- Added randomized ensemble-rank PIT diagnostics with independently resampled ensembles per future target; report histograms, PIT moments, tail rates and per-dataset rank discrepancy.
- Added study-count support through K=100, a bounded resumable V4.36 campaign runner and a 72-scenario / 1,000-replication configuration template.
- Corrected the Wang–Lee empirical interval to use two-sided alpha/2 and 1-alpha/2 quantiles; added direct formula tests.
- Focused pilot: 2 scenarios, 20 valid synthetic meta-analyses, 0 failures, 10 methods, 640 rank-PIT cases per method/scenario. Pilot only; no coverage or superiority claims.
- Ten V4.36 tests and 38 combined V4.33–V4.36 predictive tests passed. No DB migration or public API change. External R and PostgreSQL checks remain pending. Synthetic-only; no clinical use or production pooling.

## 4.35.0 — Predictive Calibration, Proper Scoring & Heavy-Tail Robustness

- Added empirical-distribution CRPS for the full predictive forecast draws from Nagashima, PCD-full, PCD-fixed, HTS-DL t(K-2) and Partlett–Riley/HK t(K-2).
- Added paired CRPS differences against PCD-full, within-dataset target-draw MCSE, outer Monte Carlo SE and oracle-normalized interval-width diagnostics.
- Added standardized Student-t(3), Student-t(5) and contaminated-normal random-effects DGPs with exact CDF/quantile support for conditional coverage and oracle widths.
- Extended predictive sample return as an opt-in internal flag; default method outputs remain compact.
- Improved resumable campaign checkpoints with deterministic replication seeds and atomic fsync/replace after every scenario chunk; configuration digest and single-runner constraints are explicit.
- Completed focused pilot: 4 scenarios, 40 valid synthetic meta-analyses, 0 failures. Broad 8-scenario profiling campaign remains partial (32 valid, 0 failures). 1,000-replication campaign template included but not executed to completion.
- 7 new tests and predictive/regression/compatibility tests recorded in V4.35 validation report. No DB migration or public API change. Synthetic-only; no clinical use or production pooling.

## 4.34.0 — Independent Predictive Benchmarks & Resumable Validation

- Added Nagashima–Noma–Furukawa confidence-distribution predictive intervals with generalized fixed-weight Cochran-Q numerical CDF evaluation (rank-two Bessel-I0 and Imhof branches) and adaptive-grid/PCHIP tau-squared inversion.
- Added official HTS (DL, t[K-2]) and Partlett–Riley/HK (REML + Hartung–Knapp, t[K-2]) comparators; corrected the earlier provisional comparator labeling.
- Added standardized normal, skew-normal, uniform and bimodal random-effects DGPs; non-normal cases are explicitly labeled misspecification stress tests.
- Added deterministic, resumable, batch-oriented Monte Carlo campaigns with atomic checkpoints and configuration-digest validation.
- Added an R reference runner for `pimeta` (Nagashima/HTS/HK) and `edgemeta` (PCD-full), plus a five-study reference fixture. External R execution remains pending because R/Rscript is unavailable in the build environment.
- Pilot: 8 scenarios, 10 outer data sets each, 80 valid data sets, 0 failures, with 1,000 internal predictive draws. Functional pilot only; no nominal-coverage claim.
- No DB migration or public API change. Synthetic-only; no clinical use or production pooling authorization.

## 4.33.0 — Predictive Confidence Distributions & Coverage-Distribution Diagnostics

- Added research-only CD-Edgington PCD-fixed and PCD-full predictive distributions for independent one-effect-per-study normal-normal meta-analysis.
- Added generalized-Q confidence-distribution sampling for `tau_squared` and conditional Edgington mean confidence-distribution inversion.
- Added synthetic conditional prediction-interval coverage distribution summaries and HTS-REML `t_(k-2)` comparator.
- Added explicit synthetic provenance attestation and strict study independence/normality/known-variance assumptions.
- No database migration or API endpoint; no clinical use or production pooling authorized.
- Added 20-replication broad functional pilot, 90-replication focused subset, 100,000-draw reproducibility fixture and validation documentation.
- External validation against `edgemeta` R remains pending.

## 4.32.0 — Joint-Nuisance Bootstrap Confidence-Set Inversion

- Extended synthetic tau-squared inference to estimate compound-symmetric sampling-error `rho` jointly, including constrained nuisance profiling at each candidate `tau_squared`.
- Added candidate-specific parametric-bootstrap LR test inversion. Accepted candidate values form finite-grid confidence sets, retaining disconnected components and explicitly identifying candidates without sufficient valid bootstrap fits.
- Added a joint plug-in percentile bootstrap comparator that re-estimates both `tau_squared` and `rho`, plus an asymptotic profile-LR comparator.
- Added bounded compute-cost validation, deterministic scenario seeds, Monte Carlo uncertainty and convergence/failure reporting.
- Focused tests: 13 domain tests passed; the new API persistence/digest integration test passed separately. A broader mixed test command exceeded the execution window; the full historical suite is not claimed as passed. PostgreSQL and external `metafor` checks remain pending.
- Synthetic pilot: two bounded scenarios (3 studies at `tau_squared=0` and 5 studies at `tau_squared=0.2`), each with 10 outer repetitions and 10 inner bootstrap repetitions. Results are diagnostic only, not evidence of nominal coverage.
- No database migration, clinical authorization, observed-data synthesis, or production dependent-effect pooling added.

## 4.31.0 — Bootstrap Coverage & Small-Sample Calibration Pilot

- Added a bounded repeated-sampling coverage benchmark for the study random-intercept variance `tau_squared`, evaluating study counts 3, 5, 8, 10, 20 and 40 and multiple true variance-component settings.
- Compared (a) restricted-likelihood ratio test inversion using the asymptotic chi-square(1) reference, (b) a plug-in percentile bootstrap interval for the estimator, and (c) candidate-specific parametric-bootstrap LR test inversion. Coverage is evaluated at the known true candidate; this release does not construct bootstrap-LR interval endpoints.
- Added outer Monte Carlo coverage standard errors, valid outer denominators, inner-bootstrap validity and failure counts, deterministic scenario seeds, and empirical bootstrap critical-value summaries.
- Deliberately restricted this first coverage study to an oracle-rho submodel: within-study compound-symmetric sampling-error correlation is fixed at its known generating value. This isolates tau-squared boundary behavior and does not validate the full joint model where rho is estimated.
- Small pilot runs only; 20 inner replicates are not adequate for stable 99% tail calibration, and small outer replication counts produce wide Monte Carlo uncertainty. Larger simulations are configurable within an explicit compute budget.
- No database schema migration, observed-data synthesis, clinical use, or production dependent-effect pooling added. PostgreSQL and external `metafor` validation remain separate progression gates.

## 4.30.0 — Parametric Bootstrap LR Calibration & Null-Size Diagnostics

- Added a distinct parametric-bootstrap calibration for the likelihood-ratio test of `tau_squared = 0`, fitting the null with `tau_squared` fixed at zero and estimating compound-symmetric sampling-error `rho` under the null.
- Added empirical 90%, 95% and 99% LR quantiles, plus-one bootstrap upper-tail p-value, null rejection diagnostics at chi-square(1) and conditional 50:50 mixture cutoffs, Monte Carlo SEs, deterministic seeds and failure counts.
- Kept the V4.29 estimator-percentile bootstrap separate; the new null test calibration does not construct confidence intervals or establish interval coverage.
- The calibration is opt-in (`lr_bootstrap_replicates`: 20–200; default 0/disabled) because it refits two models per replicate. Enabled runs are functional pilots rather than precise tail-calibration studies. Larger offline Monte Carlo work is required for stable tail quantiles.
- No schema migration, external `metafor` validation, live PostgreSQL validation, production pooling or clinical authorization added.

## 4.29.0 — Boundary-Calibrated Variance Inference & Bootstrap Evaluation

- Extended the pinned synthetic profile-likelihood fixture with a seeded plug-in parametric bootstrap for REML estimates of `tau_squared` and compound-symmetric sampling-error `rho` (20 default replicates; configurable 20–200).
- Added a repeated-sampling boundary stress experiment with true `tau_squared = 0`, reporting zero-boundary frequency, estimator summaries, and optimizer/fit failures.
- Added explicit warnings that percentile bootstrap summaries are exploratory: they do not calibrate the likelihood-ratio cutoff, establish nominal coverage, or resolve nonregular boundary inference.
- Kept the existing asymptotic profile-likelihood intervals and production evidence-synthesis behavior unchanged; no dependent-effect pooling or clinical use is authorized.
- Focused domain/API tests: 7 passed. Historical regression: 560 collected across 70 modules; 522 passed, 38 optional PostgreSQL tests skipped, 0 failures. Large groups were split and slow historical modules rerun individually. Fresh SQLite migration through `0039`, `alembic check`, integrity and foreign-key checks passed.
- External `metafor 5.2-1` execution and live PostgreSQL validation remain outstanding.

## 4.28.0 — Profile Likelihood Uncertainty & Covariance Structure Diagnostics

- Added profile-likelihood intervals for `tau_squared` and compound-symmetric within-study sampling-error correlation `rho` on a deterministic synthetic fixture.
- Added profile curves, boundary-truncation flags, local peak / disconnected-support screens, a coarse joint-likelihood ridge diagnostic, and comparison with the V4.27 optimizer maximum.
- Added immutable digest-bound benchmark persistence, curator/admin creation and read-only retrieval endpoints, audit event, and Alembic migration `0039_profile_likelihood_diagnostics`.
- Added deterministic CSV/JSON fixture exports and an external validation script pinned to `metafor 5.2-1`; R/Rscript was unavailable, so external validation was not executed.
- The profile intervals use an asymptotic chi-square(1) likelihood-ratio cutoff and are not boundary-calibrated or finite-sample guaranteed. The joint grid is only a diagnostic screen. No alternative covariance structure, observed-evidence pooling or clinical use is added.
- Focused tests: 7 domain/API passed. Grouped historical regression: 560 collected across 70 modules, 522 passed, 38 optional PostgreSQL skipped, 0 failed. SQLite migration, downgrade/re-upgrade, integrity, foreign-key and append-only checks passed. Live PostgreSQL validation remains outstanding.

## 4.27.0 — Variance Component Estimation & Covariance Structure Identification

- Added synthetic profile-REML estimation for study-level random-intercept variance (`tau_squared`) and compound-symmetric within-study sampling-error correlation (`rho`).
- Added comparisons of independent sampling errors, estimated compound symmetry and an oracle-known-rho synthetic comparator.
- Added exploratory REML AIC/AICc/BIC, boundary/convergence diagnostics and covariance conditioning checks.
- Added deterministic 72-observation `metafor 5.2-1` external validation fixture and R script; the external script was not executed in this environment.
- Added immutable benchmark API/table and migration `0038_variance_component_estimation`.
- Production evidence synthesis remains unchanged; no dependent-effect pooling or clinical use is authorized.
- Focused tests: 14 domain + 5 API passed. Grouped historical regression across 68 modules: 553 collected, 515 passed, 38 optional PostgreSQL tests skipped, 0 failures. PostgreSQL live validation was not performed.

## 4.26.0 — Multilevel Dependence Models & External CR2 Validation Foundation

- Added a synthetic one-moderator GLS meta-regression benchmark with study-level random-intercept DGP, multiple effects per study and independent study clusters.
- Separated true DGP covariance from analyst-specified working covariance, including random-intercept variance and within-study sampling correlation.
- Added CR0, explicitly defined CR1-G, coefficient-specific CR2/Satterthwaite, and CR3 leverage-adjusted comparators after block whitening; no variance components are estimated.
- Added coefficient-specific Monte Carlo bias, RMSE, coverage, Monte Carlo SE, interval width, standard error, df, rejection-rate and convergence diagnostics.
- Added fixed CR2 matrix fixture and independent dense-matrix equation cross-check; maximum covariance and df discrepancy is recorded.
- Added a pinned R `clubSandwich` 0.7.0 external validation script. It was not executed because R/Rscript was unavailable; package equivalence remains unverified.
- Added immutable benchmark persistence, API creation/retrieval endpoints and Alembic migration `0037_multilevel_dependence_inference`.
- Production evidence synthesis remains unchanged; no automatic dependent-effect pooling, variance-component estimation, multi-parameter contrasts or clinical use is enabled.

## 4.25.0 — Dependence-Aware Inference & Covariance Uncertainty Foundation

- Added a bounded synthetic clustered-effect DGP with independent study clusters, shared study random intercepts, balanced/unbalanced cluster sizes and declared true within-cluster sampling correlation.
- Added a separately specified working covariance so simulations can quantify covariance-parameter misspecification without pretending unknown covariance is estimated from real evidence.
- Added an intercept-only weighted GLS fit with model-based intervals and clustered sandwich comparators: CR0, explicitly defined CR1-G (`G/(G-1)`), and CR2 bias-reduced linearization with scalar Satterthwaite degrees of freedom after whitening.
- Added operating-characteristic outputs for bias, Monte Carlo SE, RMSE, coverage, coverage Monte Carlo SE, interval width, standard error, Satterthwaite degrees of freedom and convergence failures.
- Added a fixed known-answer CR2 fixture and an independent CR0 cross-check against Statsmodels WLS plus `cov_cluster(use_correction=False)`.
- Added an optional R `clubSandwich` CR2 fixture script; external CR2 validation was not executed because `Rscript` was unavailable in the release environment.
- Added immutable digest-bound benchmark storage, curator/admin creation and read-only retrieval API endpoints, audit event, and Alembic migration `0036_dependence_aware_inference`.
- CR2 is restricted to an intercept-only whitened GLS model. No moderators, multi-parameter contrasts, general multilevel model or production dependent-effect pooling are enabled.

# Changelog

## 4.24.0 — Robustness Scenarios & Dependence-Aware Simulation Design

- Added synthetic true-effect marginals: normal, standardized Student-t, standardized skew-normal and variance-standardized contaminated normal.
- Added normal, standardized Student-t and contaminated-normal sampling-error stress distributions.
- Added a two-contrast shared-control simulation design with an explicitly declared sampling-error correlation and known block covariance matrix.
- Added naive-independence and known-covariance GLS estimators, with bias, Monte Carlo SE, RMSE, empirical SD, interval coverage, coverage Monte Carlo SE, mean width and convergence metrics.
- Added positive-definiteness and covariance condition-number checks.
- Added a fixed GLS cross-implementation fixture against Statsmodels GLS with known covariance scale (`scale=1`).
- Added immutable, digest-bound robustness benchmark records, retrieval/creation API endpoints and Alembic migration `0035_dependence_aware_robustness`.
- Production synthesis is unchanged; no dependent-effect pooling, covariance estimation, robust variance estimation or clinical use is enabled.

## 4.23.0 — Simulation-Based Statistical Verification & Cross-Implementation Validation

- Added a bounded, deterministic synthetic Monte Carlo runner for the univariate normal-normal random-effects model.
- Compared DerSimonian-Laird, REML and Paule-Mandel operating characteristics across replications.
- Reported tau-squared bias, Monte Carlo standard error of bias, RMSE, boundary-zero rate, pooled-mean bias/RMSE, Hartung-Knapp and modified Hartung-Knapp coverage, coverage Monte Carlo SE and mean interval width.
- Added balanced and heterogeneous within-study standard-error simulation designs, explicit PCG64 seed recording and strict simulation budgets.
- Added independent reference checks against Statsmodels for DL/PM and a separate restricted-likelihood optimizer for REML.
- Added immutable, SHA-256-bound simulation benchmark records and API retrieval/creation endpoints.
- Added Alembic migration `0034_statistical_simulation_benchmarks` with SQLite/PostgreSQL append-only trigger definitions.
- Simulation is synthetic-only and explicitly excludes dependent effects, multi-arm/shared-control designs, missingness, selective reporting, non-normal effects and clinical/biological validation.

## 4.22.0 — Small-Sample Random-Effects Inference & Alternative Tau-Squared Estimators

- Added univariate REML and Paule-Mandel estimators alongside the DerSimonian-Laird baseline.
- Added standard Hartung-Knapp and modified Hartung-Knapp confidence intervals using a Student-t distribution with k−1 degrees of freedom.
- Retained the normal Wald interval in output as a sensitivity reference; random-effects inference no longer defaults to the normal Wald method.
- Added an optional Cochrane simple 95% prediction interval using the t(k−1) multiplier, generated only when at least five independent studies are available.
- Added protocol-bound pre-specification tokens for the selected tau-squared estimator, small-sample inference method and prediction-interval procedure.
- Added Q-based I-squared and a tau-squared / typical-within-study-variance I-squared representation, with distinct labels.
- Reused immutable execution storage; no database schema migration was required.
- Added known-answer, alternative-reference, small-sample and end-to-end API tests.
- Limitations remain: one independent study unit per result, CI-derived standard errors only, symmetric CI requirement, no dependent effects, multilevel models, unit conversion, imputation, subgroup inference, meta-regression, publication-bias testing or clinical use.


## 4.21.0 — Method-Specific Meta-Analysis Foundation

- Added a restricted generic inverse-variance meta-analysis runner for mean difference, risk ratio, odds ratio and hazard ratio.
- Added explicit common-effect inverse-variance and DerSimonian-Laird random-effects methods, with Cochran's Q, I-squared and tau-squared diagnostics.
- Standard errors are obtained only from reported confidence-interval widths, after a scale-specific symmetry check and using the reported confidence level; ratio measures use the log scale.
- Added a curator/admin API endpoint to execute one candidate estimand group from an immutable eligibility review.
- Bound each new execution to package, review, snapshot, protocol, plan, software, parameter, output and digest provenance using the existing immutable execution table.
- Blocks unresolved duplicate/cohort warnings, repeated study units, shared controls, unknown arm structures, non-independent results, unsupported measures and SE-only data.
- `risk_difference` remains deferred until a dedicated database CHECK-constraint migration is implemented and validated. No schema migration was required; Alembic head remains `0033_synthesis_eligibility_adjudication`.

**Scientific and statistical limits:** DerSimonian-Laird is a simple moment estimator; REML, Paule-Mandel, Hartung-Knapp, prediction intervals, multi-level models, shared-control corrections, unit conversion, imputation and meta-regression are not implemented. The pooled CI is a normal Wald interval. Meta-analysis output is research-only and is not biological validation or clinical decision support.

## 4.20.0 — Statistical Synthesis Eligibility & Dependence Adjudication
- Added immutable, package-digest-bound human adjudication reviews for study units, independence, arm structure, reported variance and eligibility decisions.
- Added conservative estimand-group screening that blocks repeated study units within a group, shared controls, unresolved dependence and missing reported variance.
- Added create/retrieve API endpoints and append-only migration `0033_synthesis_eligibility_adjudication`.
- Candidate groups are only eligible for later method-specific review; no meta-analysis is authorized or performed.
- Added synthetic known-answer and guardrail tests.

## 4.19.0 — Reproducible Statistical Synthesis Execution Foundation
- Added immutable, digest-bound descriptive execution records linked to preflight package, selection snapshot, protocol and finalized analysis plan.
- Added a deliberately narrow descriptive runner for finite numeric study-level estimates within predeclared estimand groups.
- Added API endpoints to execute and retrieve descriptive synthesis runs.
- Possible duplicate/dependent-result flags block aggregation; no variance derivation, unit conversion, imputation, inference or meta-analysis is performed.
- Added deterministic known-answer tests and execution governance documentation.

## 4.18.0 — Synthesis Input Package & Preflight Validation

- Added immutable snapshot-bound synthesis input packages with result/evidence IDs, digests, source locators and extracted estimand/result fields.
- Added exact-dimension estimand grouping and preflight warnings for missing variance/denominators, ontology coding gaps, possible duplicate results and possible shared-cohort dependence.
- Added API endpoints for snapshot-bound preflight package creation and retrieval.
- Preflight does not deduplicate, convert units, derive variances, impute missing values, pool results or run meta-analysis.

- Added estimand grouping and preflight warnings for duplicate results, cohort dependence, missing variance and denominators.
- No meta-analysis, unit conversion, imputation, deduplication or pooling.

## 4.17.0 — Synthesis Protocol Registry & Analysis Plan Governance

- Added immutable, versioned synthesis protocol definitions with PICO, PECO, PCC, SPIDER, PICo and custom question structures.
- Added explicit protocol status and registration reference, semantic version succession, and append-only amendment records with reason, timing relative to results access and changed-field details.
- Added protocol-level screening policies: single reviewer, dual independent screening, and dual independent screening with curator adjudication.
- Added immutable, result-digest-bound screening decisions at title/abstract, full-text and adjudication stages; reviewer identity is derived from authentication.
- Added reviewer disagreement reports that preserve conflicting decisions and never infer automatic consensus.
- Added immutable finalized analysis plans covering intended synthesis approach, effect measures, model, heterogeneity, missing-data assumptions, dependence handling, unit harmonization, subgroup and sensitivity plans.
- Added selection snapshots freezing included result IDs, explicit decision records and protocol, plan, selection and result digests. A snapshot can record a completed screening even when no results are eligible.
- No analysis, effect pooling, meta-analysis, imputation, unit conversion or statistical computation is executed.
- Added Alembic revision `0030_synthesis_protocol_governance` with five append-only tables and SQLite/PostgreSQL trigger definitions.
- Added eleven V4.17.0 workflow tests and five optional PostgreSQL integration tests.

**Governance boundaries:** draft protocols cannot be screened or frozen; protocol and plan changes require new immutable versions. A registered protocol requires a registration reference. Screening disagreements are not automatically resolved. A frozen selection snapshot is not authorization to pool results.

## 4.16.0 — Result-Level Evidence Extraction & Synthesis Readiness

- Added immutable result-level extraction records so each publication/source evidence item can contain multiple distinct primary, secondary, exploratory or safety results.
- Added explicit estimand fields for population, taxon, intervention/exposure, comparator, outcome ontology, timepoint, analysis population, effect measure, estimate, uncertainty, unit and sample-size denominators.
- Added result input digests bound to parent evidence metadata and contextual-evidence digests; context drift invalidates the current result digest without rewriting historical records.
- Added immutable result-to-appraisal links requiring the same evidence and an exact result-label/target-result match, with appraisal and result digest verification.
- Added immutable synthesis-readiness reports comparing estimand dimensions, data completeness and appraisal-link validity. Candidate status only means eligible for human synthesis-protocol review.
- No meta-analysis, pooling, unit conversion, imputation, variance reconstruction, causal inference or evidence-certainty grade is performed.
- Added Alembic revision `0029_result_level_evidence_synthesis` with append-only SQLite and PostgreSQL triggers.
- Added four optional PostgreSQL schema/constraint/trigger tests and a guarded validation script; live PostgreSQL remains untested unless a disposable `MEDUSA_TEST_POSTGRES_URL` is supplied.

**Scientific boundaries:** unit/effect/outcome/timepoint/taxon/contrast compatibility requires explicit matching values; no equivalence is inferred from similar labels. Cross-study synthesis remains a human protocol-level activity.



## V4.15.0 — Study-Design-Specific Evidence Appraisal & Sensitivity Foundations

- Added versioned appraisal profiles for observational reporting, randomized trials, non-randomized intervention cohorts, animal in-vivo research, systematic reviews, in-vitro experiments and computational studies.
- Explicitly separated reporting guideline completeness (STROBE, ARRIVE 2.0, PRISMA 2020) from external risk-of-bias tool capture (RoB 2, ROBINS-I V2) and MEDUSA's internal descriptive signals.
- Added immutable, result-specific appraisal records bound to evidence context digests, profile version, external framework version/variant and assessor.
- Added study-design applicability checks, independent reviewer comparison, disagreement and coverage-difference reporting.
- Added exclude-unknown, optimistic-bound and pessimistic-bound sensitivity scenarios for eligible appraisal profiles; no composite score or automatic overall judgement is generated.
- Added Alembic revision `0028_study_design_specific_appraisal` with three append-only tables.

### Scientific constraints

- Reporting completeness is not a proxy for risk of bias.
- External tool capture stores reviewer-entered judgements and references only; external questionnaires and algorithms are not reproduced.
- ROBINS-I V2 dated 20 November 2025 remains a draft subject to change.
- Reviewer disagreements are descriptive and are not automatically resolved.
- Sensitivity results are scenario counts, not observed truth or certainty-of-evidence grades.

### Validation

- SQLite fresh installation and upgrade from the original V4.14.0 package were validated.
- PostgreSQL live validation remains pending; optional integration tests require a configured server.

## V4.14.0 — Evidence Harmonization & Study-Level Quality Signals

- Added immutable ontology release records with ontology identifier, version, date, HTTPS source URI, license reference, optional source-content digest and MEDUSA release digest.
- Added immutable binding between accepted, digest-valid context ontology mappings and the exact ontology release used; target namespace must match the release code.
- Added aggregate cohort stage details with explicit numerator, denominator, unit of analysis, stage order, visit, denominator basis and source locator.
- Added visit/variable-specific missingness records with exact expected/observed/missing/not-assessed denominator accounting and visit order/time metadata.
- Added digest-verified harmonized cohort-flow reports and warnings where units of analysis or denominators are not directly interchangeable.
- Added study-level domain quality signals with applicability rationale, source locators and limitations; no composite score or study ranking is generated.
- Integrated latest study-quality signal summaries into cohort-comparability evidence profiles without changing comparability classifications.
- Added migration `0027_evidence_harmonization_quality_signals` and append-only triggers for five new tables.
- Preserved V4.13.0 records without inventing historical ontology release, visit missingness or quality-signal metadata.
- Validation: 9 new API tests passed; clean SQLite migration, downgrade/reupgrade, original V4.13.0 legacy upgrade with evidence preservation, `alembic check`, SQLite integrity and foreign-key checks passed.

**Scientific limits:** ontology provenance does not prove semantic equivalence; cohort denominators remain source-reported and are not pooled; missingness mechanisms are not inferred; quality signals are descriptive and not a validated risk-of-bias instrument; no causal or clinical inference is performed.

## Earlier releases

See previous entries below for V4.13.0 and preceding releases.


## V4.13.0 — Evidence Context Ontology Mapping & Cohort Comparability

- Added append-only, curator-reviewed cross-reference records for tissue, cell-type and taxon-specific life-stage terms.
- Added independent mapping reviews; the latest decision controls mapping eligibility, and authors cannot review their own mappings.
- Added aggregate cohort-flow and per-variable missingness records with count/denominator validation and digest provenance.
- Added consecutive-stage and baseline-to-completed attrition summaries.
- Added pairwise evidence/cohort contextual comparability across taxon, tissue, cell type, age, life stage, experimental population, temporal design, intervention, study design and claim scope.
- Added descriptive comparison of attrition and missingness percentage-point differences, without pooling or inference.
- Added immutable comparability assessments with digest verification and explicit truncation reporting.
- Added migration `0026_context_ontology_cohort_comparability`.
- Preserved V4.12.0 aggregate temporal/context records without inventing ontology mappings or cohort-flow values.

**Scientific limits:** ontology cross-references require independent curation and are not remotely validated; cross-species comparisons remain partial; missingness mechanisms are not inferred; no meta-analysis, pooling or causal inference is performed.

## Earlier releases

See prior entries below for V4.12.0 and preceding releases.


## 4.12.0 — Temporal & Contextual Evidence Stratification

- Added append-only aggregate study-context records linked to biological evidence, including locally registered taxon/domain, tissue and cell annotations, life stage, age ranges/units, study population, intervention, ordered timepoints, follow-up and coarse study-period years.
- Added validation for local taxonomy/domain references, age/time units, range consistency and mismatch with existing evidence context. Context payloads reject unrecognized fields and do not accept participant-level identifiers.
- Added descriptive, filterable evidence stratification and immutable assessment snapshots with SHA-256 verification.
- Added longitudinal timepoint sequence summaries without trajectory, effect-size, meta-analysis, statistical heterogeneity or causal inference. Sample sizes are never automatically summed.
- Included context records/digests in mechanism-map evidence, network snapshots and non-executable mechanistic hypothesis review context.
- Added Alembic revision `0025_temporal_contextual_evidence` and append-only triggers for the two new tables.
- Validated SQLite fresh install, legacy V4.11.0 database upgrade with evidence preservation, downgrade/reupgrade, integrity/FK checks, `alembic check`, and direct UPDATE/DELETE trigger rejection.
- Added four optional PostgreSQL schema/trigger tests; live PostgreSQL was unavailable, so those tests were skipped.
- All test records are synthetic. Context stratification is descriptive and is not evidence of biological equivalence, causality or clinical validity.


## 4.11.0 — Mechanism-Centered Evidence Maps & Cross-Organ Context

- Added descriptive maps of mechanism-tagged evidence and cross-domain edge context.
- Added immutable SHA-256 snapshots for mechanism and cross-domain maps.
- Added immutable non-executable mechanistic hypothesis candidates with evidence/review digest context, registered edge semantics, and explicit model-design requirements.
- Kept observational association, mechanistic hypothesis and causal evidence distinct; no candidate is executable.
- Added Alembic revision `0024_mechanism_centered_evidence_maps`.
- PostgreSQL live validation was not performed; optional PostgreSQL tests were skipped without a configured server.

## 4.10.0 — Scientific Knowledge Graph Contracts & Evidence Integration

- Added explicit study-design, claim-scope, causal-inference-basis, organ-domain and aging-mechanism metadata to network evidence records.
- Added controlled scopes for direct observation, statistical association, mechanistic hypothesis, causal evidence and unknown claims.
- Added API and database safeguards preventing observational, computational, database-curated, case-report, unknown or hypothesis-class evidence from being labelled causal evidence; causal evidence requires an explicit basis.
- Added knowledge-graph evidence filtering by organ domain and aging mechanism.
- Added edge-level scientific evidence summaries using the latest curator review per evidence item.
- Added immutable graph assessments covering evidence coverage, review coverage, conflicting accepted reviews, direction/review mismatches, causal-claim gaps and active evidence/edge contract conformance.
- Added versioned contracts for `network_edge` and `evidence` through the V4.9 data-contract registry.
- Added migration `0023_scientific_knowledge_graph_evidence`, including compatibility defaults for historical evidence, database checks and append-only assessment records.
- Added optional PostgreSQL 16 schema, check-constraint and immutable-trigger tests; live PostgreSQL was not available in this build.
- Reports are curation/integrity summaries, not proof of biological validity or causality.

## 4.9.0 — Scientific Platform Readiness & Data-Governance Hardening

- Added immutable, versioned data contracts with SHA-256 digests, resource/version uniqueness and admin-only activation.
- Added append-only resource classification attestations for synthetic, public-authorized and restricted-pseudonymized data, including source/authorization reference requirements.
- Added governance readiness reports covering database integrity, active contract coverage, structural record conformance, dataset classification alignment, external snapshot digests, staging linkage and canonical provenance targets.
- Added immutable assessment records and digest verification endpoints.
- Added migration `0022_scientific_platform_governance` with append-only database triggers.
- Added conditional PostgreSQL 16 schema/trigger tests and a guarded validation script; live PostgreSQL was not available during the build.
- Governance results are technical assessments, not legal advice, ethics approvals, scientific validation or clinical readiness.

## 4.8.0 — Operational Dashboards, Capacity Profiling & PostgreSQL Certification Preparation

- Added capacity summary and per-table query profile endpoints, with exact SQLite counts and explicitly labelled PostgreSQL planner estimates.
- Added bounded process-local HTTP request counters and recent p50/p95 observations, exposed through an API dashboard and Prometheus metrics.
- Added immutable, SHA-256-bound capacity assessments.
- Added non-destructive retention simulations restricted to terminal alert outbox records; no deletion endpoint was added.
- Added isolated synthetic SQLite capacity microbenchmark that never connects to the configured MEDUSA database.
- Added migration `0021_operational_capacity_assessments` with database-level append-only triggers.
- Added optional PostgreSQL 16 migration/schema tests and validation script; live PostgreSQL was not available during build.

## 4.7.0 — Operational SLOs, Alert Delivery & Scheduled Backup Policies

- Added configurable operational SLO targets and reports for promotion outcomes, p95 ledger duration and backup freshness.
- Added Prometheus 0.0.4 text exposition for bounded operational metrics.
- Added admin-managed backup schedule policies and a one-shot CAS-claiming runner.
- Added alert outbox with four-hour deduplication and HTTPS allowlisted webhook delivery runner.
- Added migration `0020_operational_slos_alerts_backup_policies`.
- Added SQLite scheduled-backup concurrency tests and optional live PostgreSQL compare-and-swap check.
- No implicit API scheduler was introduced; external scheduling remains explicit.



## Reconstructed branch V4.84.0-R–V4.93.0-R

This is a new reconstruction based on the recoverable V4.63.0 source, not a recovered historical archive. Ten isolated research-only biology modules were added under `src/medusa/biology/`; no API routes or database migrations were changed. See `RECONSTRUCTION_NOTICE.md`.

## V4.93.0-RI1 — Reconstructed biology branch integration

- Mounted ten reconstructed biological research modules under the authenticated `/biology` API namespace.
- Added append-only persistence, canonical SHA-256 run digests, and audit events.
- Added Alembic revision `0040_biological_module_runs` with SQLite/PostgreSQL immutable-record triggers.
- Preserved the historical core identifier and all existing API routes.
- Restricted this integration release to `synthetic_only` data scope.
- This is an integration release over the recovered V4.63 core, not recovery of missing historical releases V4.64–V4.93.

## 4.93.0-RI2 — integrated MQC/mtUPR/ISR and Data Core lineage

- Added a fixed-step RK4, dimensionless coupled model for mitochondrial pools, network fragmentation, energy-capacity proxy, import pressure/competence, proteotoxic burden, ISR, mtUPR, proteostasis, translation brake and mitophagy engagement.
- Registered three experimental `ModelVersion` entries and linked each run to its MQC, mtUPR/ISR and coupled model components.
- Added `biological_run_links` and Alembic revision `0041_integrated_biological_model_links` for immutable links to Data Core variable definitions, approved synthetic measurements and Evidence Registry claims.
- Incorporated a canonical linkage-manifest SHA-256 into the biological run provenance/digest.
- Added `/biology/integrated-models`, `/biology/models/coupled-mqc-mtupr/simulate` and `/biology/runs/{run_id}/lineage`.
- Explicitly retained synthetic-only scope; simulated proxies do not create `Measurement` rows; evidence links are not automatically adjudicated.
- RI2 is a specification-led reimplementation. The original V5 source archives were not available for a literal source port.

## RI4-OPS1 — local execution support

- Added a standard-library preflight for Python, host resources, free storage, external tools, historical R packages and network endpoints.
- Added staged Bash and PowerShell runners; FASTQ download requires a separate explicit confirmation after inspecting the dry-run plan.
- Added a Bazzite/Distrobox runbook and historical Conda environment specification.
- No experimental data were downloaded in the build environment. Preflight remains blocked there due to DNS resolution failure and missing Salmon/FastQC/Rscript.
