# Reviewer divergence and sensitivity scenarios

## Reviewer comparison

`POST /biological-network/appraisal-comparisons` requires 2–10 appraisals of the same evidence ID, profile code and target result, and at least two distinct assessors.

Per domain, the report records:

- `agreement`: all selected reviewers used the same normalized and external judgement;
- `disagreement`: judgements differ;
- `coverage_difference`: at least one selected appraisal omitted the domain.

The exact-agreement ratio is descriptive only, excludes domains with coverage differences, and is not Cohen's kappa or another validated inter-rater reliability statistic. No consensus is inferred and disagreements are not auto-resolved.

## Sensitivity scenarios

Sensitivity is enabled only for risk-of-bias capture and internal appraisal profiles, not reporting-only profiles.

- `exclude_unknown`: excludes `unclear` and `not_assessed` from the displayed counts;
- `optimistic_bound`: recodes only `unclear` and `not_assessed` to `low_concern` for a scenario count;
- `pessimistic_bound`: recodes only `unclear` and `not_assessed` to `high_concern` for a scenario count.

`not_reported` and `not_applicable` remain separate categories. Scenarios are not an estimate of actual bias, do not create a composite score and do not create an overall risk-of-bias judgement.

Endpoints:

- `POST /biological-network/appraisal-sensitivities`
- `GET /biological-network/appraisal-sensitivities/{sensitivity_id}`

All comparison and sensitivity outputs are append-only and carry SHA-256 digests.
