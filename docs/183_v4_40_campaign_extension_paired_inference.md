# MEDUSA V4.40.0 — Campaign Extension, Paired Inference & Resource Governance

## 1. Purpose

V4.40 adds three workflows to the V4.39 synthetic predictive benchmark:

1. Audited extension of an existing campaign by increasing only the outer replication cap.
2. Paired fixed-horizon comparison of continuous metrics (CRPS and predictive interval width).
3. Resource telemetry per invocation/shard.

The V4.39 empirical-Bernstein stopping procedure remains the only sequential precision gate. V4.40 does not treat unbounded CRPS or interval width as bounded observations.

## 2. Append-only campaign extension

`extend_campaign` accepts an existing V4.38/V4.39 campaign checkpoint and the latest precision report that references that checkpoint hash. It validates:

- Checkpoint schema and campaign configuration digest.
- Previous report checkpoint hash and campaign configuration digest.
- Completed = valid + failed accounting for every scenario.
- Metric-array lengths against the number of valid outer replications.
- Scenario IDs, deterministic scenario seeds, and study-count membership.
- New cap strictly greater than the existing cap and no greater than the V4.37 engine limit of 100,000.

Only `outer_replications` may change. DGP parameters, method budgets, confidence levels, sample-size design and master seed remain unchanged. The engine derives each replication seed from the scenario seed and the replication index; extension therefore continues at the next integer replication index without regenerating prior data.

Every extension appends an event to a SHA-256 hash chain. The event records old/new caps, reason, previous checkpoint/report hashes, immutable-design digest, timestamp and seed-continuation rule. The checkpoint embeds the ledger and is the commit point; a sidecar copy is written for audit convenience. If a process stops after the checkpoint commit but before refreshing the sidecar, the next extension repairs the sidecar only when it is a cryptographically valid strict prefix of the embedded ledger. Divergent or ahead-of-checkpoint sidecars are rejected. A new extension-specific report path is returned and the previous report is left unchanged.

Hash chaining detects accidental changes and basic tampering but is not a digital signature. It does not establish authorship or protect against a party who can rewrite all artifacts and recompute every hash.

## 3. Paired continuous-metric inference

Methods are evaluated on the same synthetic outer dataset and same future target draw stream. For a candidate method `m` and baseline `b`, the comparison is:

`delta_i = score(m, dataset_i) - score(b, dataset_i)`.

Negative differences favour the candidate because lower CRPS and shorter intervals are preferred.

For each scenario/method/metric/level, MEDUSA reports:

- Mean paired difference.
- Paired sample standard deviation and outer-replication MCSE.
- Fixed-horizon Student-t confidence interval.
- Bonferroni-adjusted per-comparison alpha for the requested comparison family.
- Optional classification against numerical superiority/non-inferiority margins supplied in the comparison request.

No margin is inferred from the data. Margins are meaningful only when specified before examining comparative outcomes. An example configuration is supplied in `examples/v440_paired_comparison_protocol.json`; its numeric values are illustrative and must be replaced with context-justified margins before analysis.

Inferential labels are suppressed when the campaign is incomplete or if any outer fit failed. Unequal paired-observation counts are rejected. This reduces, but does not eliminate, bias risk; failure-related data loss can still be informative and needs separate investigation.

### Fixed-horizon assumptions

Student-t intervals are approximate and rely on independent outer replications with finite-variance paired differences; they are not valid under unrestricted repeated peeking. Normality of paired differences is not guaranteed by the code. The approximation may be poor in small samples or under strong heavy tails. Bonferroni addresses the declared comparison multiplicity, not selection or unregistered margins.

### CRPS inner Monte Carlo error

The report separates outer replication MCSE from the inner predictive-target simulation MCSE contribution. Candidate and baseline methods share future target draws; their inner Monte Carlo errors may therefore be correlated. V4.40 does not assume that covariance is zero and does not produce a combined CRPS-difference MCSE without estimating that covariance.

## 4. Resource telemetry

The resource ledger records per-invocation wall time, current RSS, process user/system CPU time, process-lifetime maximum RSS when supported, platform, Python version, logical CPU count, report hash and invocation label.

The high-water RSS is process-lifetime, not memory attributable exclusively to one shard. The event ledger is hash chained and requires a single writer per ledger. It should be stored with the corresponding campaign checkpoints and backed up.

## 5. Methodological update: `seqcomp` and sequential forecast comparison

CRAN `seqcomp` 0.3.0 was published on 2026-09-27. It implements pairwise sequential forecast comparisons and Sequential Model Confidence Sets, including methods following Choe & Ramdas (2024), Waudby-Smith & Ramdas (2024), and Arnold et al. (2026). It is a relevant external benchmark for future MEDUSA work.

The package documentation distinguishes bounded-score methods from unbounded-score methods:

- Empirical-Bernstein confidence sequences/e-processes require a valid, known score-difference bound.
- Its asymptotic confidence sequence accepts unbounded score differences under a finite-variance assumption, but is asymptotic, not a finite-sample guarantee.
- Its weak Sequential Model Confidence Set uses a joint-confidence-sequence construction with multiplicity adjustment for bounded differences.

CRPS and interval width in the current MEDUSA benchmark are not known to have a finite universal bound. V4.40 therefore does not apply bounded-score sequential guarantees to those metrics. No `seqcomp` R execution or external agreement is claimed in this release.

References:

- Choe YJ, Ramdas A. (2024). Comparing Sequential Forecasters. *Operations Research*, 72(4), 1368–1387. DOI: `10.1287/opre.2021.0792`.
- Howard SR, Ramdas A, McAuliffe J, Sekhon J. (2021). Time-uniform, nonparametric, nonasymptotic confidence sequences. *Annals of Statistics*, 49(2), 1055–1080.
- Waudby-Smith I, Ramdas A. (2024). Estimating means of bounded random variables by betting. *JRSS B*, 86(1), 1–27. DOI: `10.1093/jrsssb/qkad009`.
- Arnold S, Gavrilopoulos G, Schulz B, Ziegel J. (2026). Sequential model confidence sets. *JRSS B*, DOI: `10.1093/jrsssb/qkag066`.
- CRAN package documentation: `seqcomp` 0.3.0, published 2026-09-27.

## 6. Safety and scientific boundary

All V4.40 workflows are synthetic-only. A narrow Monte Carlo interval quantifies simulation error, not biological truth, predictive validity, external validity or clinical utility. This release does not authorize patient-level analysis, diagnosis, treatment, clinical decision support or production evidence pooling. PostgreSQL and live R package validation remain pending.
