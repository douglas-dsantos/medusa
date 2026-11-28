# V4.18.0 — Synthesis Input Package & Preflight Validation

## Purpose
Create an immutable, reproducible input package from a previously frozen protocol selection snapshot. The preflight is a deterministic screening aid; it does not run statistical analysis.

## Workflow
1. Finalize protocol and analysis plan.
2. Complete reviewer screening and adjudication according to protocol policy.
3. Freeze selections into a selection snapshot.
4. Call `POST /biological-network/evidence-synthesis/selection-snapshots/{snapshot_id}/preflight` with a unique `package_id`.
5. Retrieve the package using `GET /biological-network/evidence-synthesis/preflight-packages/{package_id}`.

The API checks that selected result records still exist and that their input digests match the snapshot before creating a package.

## Preflight signals
- Results are grouped by declared outcome ontology, effect measure, unit, taxon, timepoint, exposure and comparator.
- Missing standard error and confidence interval are flagged.
- Missing sample denominators and uncoded outcomes are flagged.
- Similar results from the same evidence record are flagged as possible duplicates.
- Multiple results sharing evidence and population descriptions are flagged for possible cohort overlap/dependence.

## Interpretation
`blocked` means a declared hard data blocker exists. `requires_human_review` means warnings remain and the package must be reviewed against its protocol. `preflight_clear_for_protocol_review` means no coded warning was detected; it is not statistical approval.

No automatic unit conversion, variance derivation, imputation, deduplication, cohort de-duplication, effect calculation, pooling or meta-analysis is performed. A result package is not evidence that results are independent or suitable for a common estimator.
