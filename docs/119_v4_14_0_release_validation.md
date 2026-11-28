# 119 — V4.14.0 release validation

- Base: MEDUSA V4.13.0.
- Alembic head: `0027_evidence_harmonization_quality_signals`.
- New tables: ontology release records, mapping-to-release use, cohort stage details, visit-level missingness, study quality assessments.
- All new tables are append-only and use database-level UPDATE/DELETE guards.
- Ontology release source URIs require HTTPS; release versions are unique by ontology code and version.
- Ontology mapping release use requires current accepted independent review, valid mapping digest and matching target namespace.
- Stage details preserve unit and denominator; standard stage counts must agree with the parent cohort-flow record when a parent value exists.
- Visit missingness requires expected = observed + missing.
- Study quality assessments use domain signals and intentionally omit any composite score.
- Automated test suite status is recorded in `RELEASE_MANIFEST.json`.
- PostgreSQL integration tests are optional and require `MEDUSA_TEST_POSTGRES_URL`; no claim of live PostgreSQL certification is made unless those tests are executed against a disposable configured database.

All automated fixtures are synthetic. These controls support provenance and study appraisal; they do not establish biological truth, ethics approval, legal compliance, risk-of-bias certification, evidence certainty, clinical validity or causal inference.
