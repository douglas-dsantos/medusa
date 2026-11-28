# V3.7.0 release validation

Validation is performed with synthetic fixtures only. Release checklist:

- Python compilation and complete regression test suite (132 tests collected; suite completed with no failures).
- New SQLite migration from an empty database.
- Upgrade from Alembic revision `0009_evidence_review_network_versioning`, preserving previous V3.6.0 nodes and import batches.
- `alembic check` reported no new schema operations after migration.
- Append-only update/delete triggers on mapping proposals, mapping reviews, source-terms reviews, promotions, and provenance lineage.
- Mapping suggestions do not mutate the canonical registry.
- Mapping author cannot approve their own mapping or source-terms assessment.
- Ambiguous, unmapped, or conflicted proposals cannot be approved.
- Promotion blocked without a valid independent source-terms approval and independent mapping approval.
- Node, edge, evidence promotion tested in dependency order; failure rolls back the transaction.
- A mapping cannot be promoted more than once; one source record index cannot create multiple canonical mappings across separate promotions.
- Canonical entities can be traced to source batch, source release, record digest, mapping strategy, promotion, and license review.

Limitations: PostgreSQL has not been exercised against a live server in this release. No live external catalogue fetching, legal determination, automated semantic identity resolution, or scientific validation is performed. Passing the tests verifies software contracts, not biological truth.
