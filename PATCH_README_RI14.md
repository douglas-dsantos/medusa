# PATCH README — V4.103.0-RI14

## Scope
`V4.103.0-RI14` adds:
- DerSimonian-Laird correlated random-effects York EIV residual variance estimation ($\tau^2_{\text{vert}}$, $\tau^2_{\text{iso}}$), outlier vs. diffuse-polygenic regime classification (`outlier_driven_residual` vs. `diffuse_polygenic_bifurcation` vs. `homogeneous_no_excess_bifurcation`), weak-$X$ Cochran $I^2_X$ instability screening, Benjamini-Hochberg pathway residual localization (`panel_residual_localization`), and full-vs-LOSO Spearman/Jaccard concordance (`POST /biology/transcriptomics/residual-bifurcation`, `TXR-`, `medusa.transcriptomics.correlated_residual_bifurcation.v1`)
- Non-diagonal Kronecker covariance-aware GLS washout optimization modeling shared-control arm correlation ($\rho_{\text{ctrl}}$) and repeated-timepoint AR(1) correlation ($\rho_{\text{rep}}$) alongside joint temporal schedule optimization (`POST /biology/models/coupled-mqc-mtupr/covariance-aware-gls-design`, `medusa.biology.coupled_covariance_aware_gls_design.v1`)
- Exact integer simplex replicate quantization ($\binom{N-1}{3}$ plate compositions) with Hamilton rounding comparison and 5-corner maximin uncertainty robustness (`POST /biology/models/coupled-mqc-mtupr/integer-robust-washout-design`, `medusa.biology.coupled_integer_robust_washout.v1`)
- Live `GSE134986` RI14 empirical audit with canonical 13-gene `MITO_ENCODED_OXPHOS_MT` GMT panel, sample-filtered LOSO reference upload (`TX-...-LOSO`), and updated research dossier (`data/GSE134986/reports/empirical_ri14_bifurcation_and_robust_gls.json`)

## Modified & Added Code
- [src/medusa/transcriptomics/attenuation.py](src/medusa/transcriptomics/attenuation.py) (`ATTENUATION_ENGINE_VERSION = "0.8.0-ri14"`, deduplicated canonical RI14 module, `gene_symbol`/`symbol` panel normalization, `perturbed_stress_contrast_id`/`perturbed_contrast_id` compatibility)
- [src/medusa/transcriptomics/api.py](src/medusa/transcriptomics/api.py)
- [src/medusa/biology/integrated/covariance_robust_washout_design.py](src/medusa/biology/integrated/covariance_robust_washout_design.py)
- [src/medusa/biology/integrated_api.py](src/medusa/biology/integrated_api.py)
- [scripts/gse134986/evaluate_residual_bifurcation_and_robust_gls_ri14.py](scripts/gse134986/evaluate_residual_bifurcation_and_robust_gls_ri14.py)
- [scripts/gse134986/workflow.py](scripts/gse134986/workflow.py) (`residual-bifurcation-robust-gls-audit`, `dossier`)
- [tests/test_residual_bifurcation_and_robust_gls_ri14.py](tests/test_residual_bifurcation_and_robust_gls_ri14.py) (plus `4.103.0-RI14` / `0.8.0-ri14` version alignment in `tests/test_*_ri6..ri13.py`)
- [docs/227_residual_bifurcation_covariance_and_robust_gls_ri14.md](docs/227_residual_bifurcation_covariance_and_robust_gls_ri14.md)

## Schema & Immutability
- No Alembic schema changes (`0043_transcriptomics_attenuation_audits` remains head; verified with `alembic upgrade head` / `alembic check` on SQLite).
- [src/medusa/biology/integrated/coupled.py](src/medusa/biology/integrated/coupled.py), [src/medusa/biology/integrated/__init__.py](src/medusa/biology/integrated/__init__.py), `data/GSE134986/analysis/historical-strict/*`, `data/GSE134986/analysis/loso-outlier-check/*`, and [data/GSE134986/api_bundles/GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip](data/GSE134986/api_bundles/GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip) (`sha256 = 1c17d8b952f4afdf01ed11b441998a0968a12d897ea8870cb31dd5ca064747cc`) are untouched.
