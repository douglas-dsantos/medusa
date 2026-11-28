# MEDUSA V4.22.0 validation record

## Scope

This record covers the small-sample inference extension: REML and Paule-Mandel estimators, Hartung-Knapp and modified Hartung-Knapp confidence intervals, and a guarded Cochrane simple prediction interval. All fixtures use synthetic study-level effects.

## Results

- **Full grouped regression:** all 57 test modules executed in groups against the final package; 439 tests collected, 402 passed, and 37 optional PostgreSQL tests skipped because `MEDUSA_TEST_POSTGRES_URL` was not configured.
- **Focused synthesis regression:** 49 passed, covering V4.16–V4.22 synthesis functionality and four end-to-end API runs (common-effect, DerSimonian-Laird, REML and Paule-Mandel).
- **Independent numerical cross-checks:** five synthetic fixtures compared Paule-Mandel and DerSimonian-Laird with statsmodels' corresponding routines, and REML with an independently optimized restricted-likelihood profile; all matched within stated tolerances.
- **Compilation:** `python -m compileall -q src tests alembic` passed.
- **API:** imported at version `4.22.0`; meta-analysis and execution retrieval routes are registered.
- **SQLite:** fresh database upgraded to Alembic head `0033_synthesis_eligibility_adjudication`; `alembic check` found no pending operations; integrity check returned `ok`; foreign-key check returned no violations; append-only execution UPDATE/DELETE triggers were present.
- **PostgreSQL:** no live validation. The 37 optional PostgreSQL tests were skipped, not passed.

## Statistical validation details

Known-answer fixtures returned \(\\hat{\\tau}^2=3\) for REML and Paule-Mandel when study effects were `[0, 2, 4]` with within-study variances all equal to 1. A separate heteroscedastic fixture was cross-checked against independent calculation values for all three estimators. Hartung-Knapp and modified Hartung-Knapp were tested with `q_HK < 1`; the modified method applied `max(1, q_HK)`. The prediction interval was generated for five independent studies, suppressed for four, and blocked for a common-effect model. Plan-prespecification and funnel-plot non-assessment warnings were tested.

These checks establish implementation behavior for selected synthetic scenarios only. They do not establish nominal type-I error, general confidence-interval coverage, estimator performance for all data-generating processes, validity of extracted study effects, biological truth or clinical suitability. Monte Carlo operating-characteristic studies and independent validation against additional implementations remain important future work.

## Schema and provenance

The release reuses `biological_evidence_synthesis_executions`; no schema migration is introduced. The Alembic head remains `0033_synthesis_eligibility_adjudication`. Selected methods and inference parameters remain tied to the immutable analysis plan, review, package, snapshot, protocol and execution digests.
