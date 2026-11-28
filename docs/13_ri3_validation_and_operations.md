# RI3 validation and operations

## Automated checks

RI3 adds contract and API tests for:

- successful synthetic expression matrix import;
- sample/feature reconciliation and replicate accounting;
- candidate ISR/mtUPR expression summaries on transformed matrices;
- count-level QC-only behavior;
- imported differential results with method/version/design metadata;
- ORA with the measured-gene universe and BH adjustment;
- invalid/duplicate sample and gene IDs;
- fractional raw-count rejection;
- default block on non-synthetic/public data;
- public-authorized opt-in and license reference;
- calibration gate remains blocked;
- links and analysis records are append-only;
- imported analyses never create Data Core Measurement rows;
- stored artifact corruption is detected by SHA-256 recheck.

## Artifact storage

Set `MEDUSA_TRANSCRIPTOMICS_STORAGE` to a durable local directory. The default is `./var/transcriptomics`. Do not point this at a public web root. Backups and access controls must preserve the directory structure and database rows together.

## Enabling public datasets

The default setting is `MEDUSA_ALLOW_NON_SYNTHETIC_DATA=false`. Enabling it is an institutional configuration decision, not an application recommendation. Before enabling, confirm dataset terms, license/authorization, institutional approvals, privacy review, data classification, security controls and retention requirements. The RI3 endpoint still rejects `restricted_pseudonymized` datasets and does not support patient data.

## Database

Alembic head: `0042_transcriptomics_analysis_registry`. New tables:

- `transcriptomics_analyses`
- `transcriptomics_analysis_links`

Both tables have append-only triggers for SQLite/PostgreSQL and ORM-level immutability protection. PostgreSQL live validation was not performed in this build.
