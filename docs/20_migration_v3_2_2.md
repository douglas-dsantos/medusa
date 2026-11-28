# V3.2.2 Database Migration

Revision: `0002_research_reproducibility_security`  
Parent revision: `0001_initial_data_core`

Adds:
- user accounts;
- 12-mechanism catalog;
- study registry;
- bibliographic source/evidence claim registry;
- model run/input/output/event tables;
- variable ontology columns;
- `measurements.model_run_id`;
- append-only database triggers for new evidence/run-history tables.

The migration uses schema inspection so it can handle both:
1. a fresh database where the current baseline metadata may already include V3.2.2 tables; and
2. a V3.2.1 database with only the original Data Core tables.

The migration seeds six supplied book records, the 2023 Hallmarks article, and the 12 canonical mechanisms. It creates no user account and no research claim.

Before migrating a shared database, make and verify a backup. The downgrade intentionally does not drop data tables. Test PostgreSQL in an isolated staging database before any institutional deployment.
