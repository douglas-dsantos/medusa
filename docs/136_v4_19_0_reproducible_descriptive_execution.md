# MEDUSA V4.19.0 — Reproducible descriptive synthesis execution

## Purpose
V4.19.0 introduces a deliberately narrow execution layer between the frozen synthesis input package and any future inferential synthesis. It runs descriptive summaries of extracted study-level numeric estimates only, within the exact estimand groups already declared by the V4.18.0 preflight package.

## Eligibility and binding
- Execution requires a persisted V4.18.0 preflight package.
- The package digest, snapshot digest, selection digest, protocol digest, finalized analysis-plan digest and current selected-result digests are rechecked at execution time.
- The analysis plan must be finalized and explicitly use `synthesis_approach=descriptive`.
- An effect measure must be listed in `planned_effect_measures`; otherwise that group is not executed.
- The preflight status `blocked` rejects execution.
- Possible duplicate-result or shared-cohort/dependence warnings prevent aggregation of the affected group pending source-level adjudication.

## Computation
For a permitted group, finite numeric `estimate` values are summarized by count, minimum, maximum, arithmetic mean, median and sample standard deviation (only when at least two values exist). Missing or non-finite estimates are listed and are not imputed.

The count is the number of extracted result records. It is not a participant count, number of independent studies, or proof of independence. The summary describes the distribution of entered estimates and is not a pooled effect.

## Explicit non-capabilities
V4.19.0 does not calculate meta-analysis, pooled effects, confidence intervals, p-values, inferential tests, heterogeneity statistics, standard errors or variances. It does not derive variance from confidence intervals, convert units, impute missing data, de-duplicate records, adjudicate shared controls, resolve multi-arm dependence, or infer cohort overlap. It does not make causal or clinical claims.

## Provenance
Each immutable execution record binds the exact input package, selection snapshot, protocol and analysis plan digests. It stores method identifier/version, application/Python/platform and available numerical package versions, explicit parameters, output JSON and output digest, actor and timestamp. SQLite append-only triggers and PostgreSQL trigger definitions are included in the migration; PostgreSQL runtime validation has not been performed in this release.

## API
- `POST /biological-network/evidence-synthesis/preflight-packages/{package_id}/execute-descriptive` with body `{"execution_id":"..."}`
- `GET /biological-network/evidence-synthesis/executions/{execution_id}`

Execution requires curator/admin authorization; retrieval is available to viewer/researcher/curator/admin roles.

## Scientific status
This is a software execution and provenance capability, not validation of the underlying biology, source extraction, estimand compatibility, independence, or the statistical appropriateness of any future meta-analysis. Test fixtures are synthetic. The platform remains research-only and must not be used for diagnosis, prognosis, treatment or clinical decisions.
