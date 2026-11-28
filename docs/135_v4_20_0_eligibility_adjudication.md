# MEDUSA V4.20.0 — Statistical Synthesis Eligibility & Dependence Adjudication

## Purpose

This release adds a human-adjudicated screening layer between a frozen V4.18 input package and any future inferential synthesis method. It does not calculate or pool effects.

## Required adjudication for every result

- `study_unit_id`: stable study-level identifier assigned after source review.
- `independence_status`: `independent`, `dependent` or `uncertain`.
- `arm_structure`: `single_arm`, `multi_arm_no_shared_control`, `shared_control` or `unknown`.
- `variance_status`: `reported_se`, `reported_ci`, `missing`, `not_applicable` or `unverified`.
- `decision`: `eligible_for_method_review`, `ineligible` or `hold`.
- `rationale`: at least 20 characters explaining the evidence behind the review.

All results in the frozen package must be adjudicated exactly once. `eligible_for_method_review` requires explicitly independent results, known non-shared-control arm structure and a reported SE or CI. Before accepting a review, the API revalidates the package digest, snapshot and selection digests, exact selected-result set, and each selected result digest. The software does not validate whether the reviewer’s factual attestation is correct.

## Group-level conservative checks

A group is only labelled `candidate_for_later_method_specific_review` when all result decisions are eligible, study units are distinct within the estimand group, no shared-control structure is present and sampling variance is reported. Otherwise the group remains `not_eligible_pending_resolution` with explicit blocker codes.

A candidate is not a meta-analysis approval. Multi-arm/shared-control corrections, variance derivation, transformations, unit conversion, cohort matching and pooling are outside this release.

## API

`POST /biological-network/evidence-synthesis/preflight-packages/{package_id}/eligibility-reviews`

Example body:

```json
{
  "review_id": "ELIGIBILITY-REVIEW-001",
  "adjudications": [
    {
      "result_id": "RESULT-001",
      "study_unit_id": "STUDY-001",
      "independence_status": "independent",
      "arm_structure": "single_arm",
      "variance_status": "reported_se",
      "decision": "eligible_for_method_review",
      "rationale": "The source reports a unique study cohort and standard error."
    }
  ]
}
```

The example is illustrative; real requests must include every result in the package. Retrieve with `GET /biological-network/evidence-synthesis/eligibility-reviews/{review_id}`.

## Safety and validity

Synthetic-data-only prototype. Reviewer adjudications are not independently verified. Statistical eligibility is method-specific and may require additional information beyond this screen. No clinical use, diagnosis, prognosis, treatment or clinical decisions. No meta-analysis is performed or authorized.
