# PATCH README — V4.102.0-RI13

## Scope
`V4.102.0-RI13` adds:
- Exact York (2004) correlated-error IRLS (`r` in `(-1, 1)`) and unified shared-control correlated EIV, sample-disjoint two-group scaling (`shared_sample_overlap = 0`), and expression-matrix LOSO dispersion sensitivity (`POST /biology/transcriptomics/correlated-disjoint-scaling`, `TXD-`, `medusa.transcriptomics.correlated_disjoint_scaling_audit.v1`)
- Exhaustive $k = 1..4$ assay-subset scan and budget Pareto frontier over sustained and compact washout protocols (`POST /biology/models/coupled-mqc-mtupr/compact-washout-pareto`, `medusa.biology.coupled_compact_washout_pareto.v1`)
- Heteroscedastic naive OLS vs. sandwich vs. GLS Cramér-Rao lower bound auditing and constrained equal-budget Minimax-KL replicate reallocation (`POST /biology/models/coupled-mqc-mtupr/heteroscedastic-gls-reallocation`, `medusa.biology.coupled_heteroscedastic_washout_gls.v1`)
- `GSE134986` live RI13 audit including Salmon/FastQC leverage QC cross-checks and 22-sample `DESeq2 1.20.0` LOSO refit verification (`data/GSE134986/analysis/loso-outlier-check/`)

## Modified & Added Code
- [src/medusa/transcriptomics/attenuation.py](src/medusa/transcriptomics/attenuation.py) (`ATTENUATION_ENGINE_VERSION = "0.7.0-ri13"`)
- [src/medusa/transcriptomics/api.py](src/medusa/transcriptomics/api.py)
- [src/medusa/biology/integrated/heteroscedastic_washout_design.py](src/medusa/biology/integrated/heteroscedastic_washout_design.py)
- [src/medusa/biology/integrated_api.py](src/medusa/biology/integrated_api.py)
- [scripts/gse134986/evaluate_correlated_and_gls_washout_ri13.py](scripts/gse134986/evaluate_correlated_and_gls_washout_ri13.py)
- [scripts/gse134986/workflow.py](scripts/gse134986/workflow.py) (`correlated-gls-washout-audit`, `dossier`)
- [tests/test_correlated_eiv_and_gls_washout_ri13.py](tests/test_correlated_eiv_and_gls_washout_ri13.py) (plus `4.102.0-RI13` / `0.7.0-ri13` version alignment in `tests/test_*_ri6..ri12.py`)
- [docs/226_correlated_disjoint_eiv_and_gls_washout_ri13.md](docs/226_correlated_disjoint_eiv_and_gls_washout_ri13.md)

## Schema & Immutability
- No Alembic schema changes (`0043_transcriptomics_attenuation_audits` remains head; verified with `alembic upgrade head` / `alembic check` on SQLite).
- `src/medusa/biology/integrated/coupled.py`, `src/medusa/biology/integrated/__init__.py`, `data/GSE134986/analysis/historical-strict/*`, and `data/GSE134986/api_bundles/GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip` (`sha256 = 1c17d8b952f4afdf01ed11b441998a0968a12d897ea8870cb31dd5ca064747cc`) are untouched.
