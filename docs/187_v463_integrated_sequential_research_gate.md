# MEDUSA V4.63.0 — Integrated Sequential Research Review Gate

## Purpose
Integrate the evidence registry, e-LOND online FDR, FDR-sup adjusters, graphical online FWER, fixed-reference shift testing, adaptive conformal calibration, and MNAR sensitivity into one research-readiness assessment.

## Gate logic
- Verify preregistration, registry hash chain, filtration identity, and event order.
- Check hypothesis counts and unresolved model-fit failures using numeric ledgers rather than optimistic flags alone.
- When e-LOND is used, require e-value validity provenance and a registered procedure.
- When FDR-sup is claimed, require the supported adjuster, common filtration, and reject direct use of raw running maxima.
- When graphical FWER is used, require a predeclared graph, valid marginal p-values, and alpha spent no greater than budget.
- When conformal shift detection is used, require a frozen reference digest and conditional-superuniformity provider attestation.
- When ACI is used, require complete processed/miscoverage counts and explicit long-run-bound reporting.
- When MNAR sensitivity is used, require a predeclared delta grid and a reported tipping point.

## Gate statuses
`blocked`, `research_review_ready_external_replication_pending`, and `research_review_ready`. The latter is a readiness for independent scientific review, not certification of scientific validity, clinical utility, or regulatory readiness.

## Non-authorizations
Clinical use and production evidence pooling remain explicitly false. The project continues synthetic-only until appropriate data governance, ethics, legal basis, independent validation, and regulatory assessment are completed.


## Validation scope
This release was tested with deterministic synthetic fixtures. No clinical use or production evidence pooling is authorized.
