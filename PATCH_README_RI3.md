# MEDUSA V4.93.0-RI3 — incremental patch

## Base required

Apply this patch only to the source distribution `MEDUSA_V4_93_RI2_Integrated_Source.zip`. Do not apply it directly to the historical V4.63 source or to the RI1-only source.

## Apply

1. Make a complete backup of the RI2 source directory and database.
2. Extract this ZIP into the RI2 source root, preserving relative paths and allowing the new files to overwrite their matching files.
3. Install the updated project dependencies: `pip install -e ".[dev]"`.
4. Set and protect `MEDUSA_TRANSCRIPTOMICS_STORAGE`; preserve it in backups with the database.
5. Run `alembic upgrade head` (new head `0042_transcriptomics_analysis_registry`).
6. Run `python scripts/verify_transcriptomics_integration.py`.
7. Run `pytest -q tests/test_transcriptomics_integration_ri3.py` and focused RI1/RI2 regression tests.

## Data controls

`MEDUSA_ALLOW_NON_SYNTHETIC_DATA` remains `false` by default. Public-authorized datasets require explicit institutional approval and both authorization/license references. Do not load patient identifiers or clinical data. The import pipeline does not execute raw-read quantification or differential-expression statistics. Calibration remains blocked.

## Rollback

Stop the application and back up the database first. For a disposable/test database, `alembic downgrade 0041_integrated_biological_model_links` removes the two RI3 tables. Do not downgrade a production database containing RI3 analysis records without a formal archival/retention plan; the tables are append-only and intentionally restrictive.
