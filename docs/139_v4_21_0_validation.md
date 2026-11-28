# V4.21.0 validation record

## Validation scope and actual result

The baseline grouped regression executed all 56 test modules. That run collected 418 tests: **381 passed and 37 optional PostgreSQL tests were skipped** because no live `MEDUSA_TEST_POSTGRES_URL` was configured. After the final effect-measure scope correction, all 59 synthesis tests and compile checks passed. A fresh grouped rerun then completed its first 24 modules successfully but exceeded the environment time limit while running the next group; the post-correction full regression is therefore not certified as complete. The focused synthesis group contains 59 passing tests.

Synthetic, deterministic unit fixtures test the method implementation. The API end-to-end fixture tests the complete synthetic protocol-to-execution workflow. These tests do not validate the assumptions of a real biomedical study, independently reproduce a published review, or certify clinical use.

## Test fixtures

The test module `tests/test_synthesis_meta_analysis_v421.py` covers known-answer common-effect and DerSimonian-Laird calculations, log-ratio transformation and back-transformation, confidence-level-specific CI-to-SE derivation, digest binding, plan/model binding, unsupported measures, reported-CI requirement, arm/dependence gates, distinct study units, asymmetric confidence intervals, nonpositive ratio limits, minimum study count, and method rejection.

## Executed checks

- 59 synthesis tests passed, including known-answer common-effect and DerSimonian-Laird calculations, log-ratio transformation, digest/plan/eligibility gates and a complete API integration flow.
- Python `compileall` passed.
- FastAPI imported successfully at version `4.21.0`; meta-analysis execution and generic execution-retrieval routes were registered.
- Fresh SQLite migration to `0033_synthesis_eligibility_adjudication` passed; Alembic `check` reported no pending operations.
- SQLite downgrade to `0032_reproducible_synthesis_execution` and re-upgrade to head passed.
- SQLite `PRAGMA integrity_check` returned `ok`; `PRAGMA foreign_key_check` returned no violations.
- Existing append-only triggers for `biological_evidence_synthesis_executions` were present after migration.
- Baseline grouped runs before the final scope correction covered all 56 test modules: 381 passed and 37 optional PostgreSQL tests skipped. The post-correction rerun completed the first 24 modules and then timed out in the next group; the final full regression remains incomplete.

## Limitations

The `risk_difference` measure remains deliberately unsupported until its SQL CHECK constraint can be updated through a dedicated, validated migration. PostgreSQL must not be described as validated unless a real server is used. The historical test modules were executed in grouped invocations rather than one monolithic pytest run; the grouped results are reported above. Method-specific synthetic fixtures validate arithmetic and guardrails, not the scientific validity of the selected model or input effect estimates.
