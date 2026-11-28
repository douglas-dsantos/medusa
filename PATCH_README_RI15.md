# PATCH README — V4.104.0-RI15

## Scope
`V4.104.0-RI15` closes RI14's exact transcriptomics and Kronecker washout verification gaps:
- Sample-level within-condition residual covariance estimation ($df = 18$ on `GSE134986`), exact $O(m \cdot N)$ panel Variance Inflation Factors ($\text{VIF}_P = 1 + (m-1)\bar\rho_P$), conservative competitive CAMERA Student-$t$ localization vs. naive gene-independence FDR, and empirical unshrunk Welch SE shared-control correlation $\hat{r}_{\text{Welch}}$ vs. DESeq2 `lfcSE` proxy $r_i$ (`POST /biology/transcriptomics/correlated-panel-vif-bifurcation`, `TXC-`, `medusa.transcriptomics.sample_covariance_vif_bifurcation.v1`)
- Finite-sample nonlinear Kronecker Monte Carlo verification ($\Sigma = \Sigma_{\text{arm}} \otimes K_{\text{time}}$) benchmarking bounded TRF Cholesky-GLS vs. diagonal-WLS RMSE and empirical 95% Wald CI coverage, realized $3\times 3$ `H1/H2/H3` $\Delta\text{BIC}$ confusion matrices across `uniform_n12`, `cov_minimax_n8`, `cov_minimax_n12`, and `cov_minimax_n16`, and covariance-misspecification robustness (`POST /biology/models/coupled-mqc-mtupr/correlated-mc-design-verification`, `medusa.biology.coupled_mc_design_verification.v1`)
- Canonical `GSE134986` RI15 live execution and dossier registration (`data/GSE134986/reports/empirical_ri15_vif_and_mc_verification.json` & `data/GSE134986/reports/ri15_orthogonal_strata_panels.gmt`)

## Modified & Added Code
- [src/medusa/transcriptomics/attenuation.py](src/medusa/transcriptomics/attenuation.py) (`ATTENUATION_ENGINE_VERSION = "0.9.0-ri15"`, `_build_within_condition_residual_unit_matrix`, `_compute_panel_vif_and_camera`, `_resolve_baseline_control_pair`, `_compare_sample_welch_vs_deseq_proxy_r`, `evaluate_sample_covariance_vif_bifurcation`)
- [src/medusa/transcriptomics/api.py](src/medusa/transcriptomics/api.py) (`SampleCovarianceVifAuditIn`, `POST /biology/transcriptomics/correlated-panel-vif-bifurcation`, status `latest_extension = "4.104.0-RI15"`)
- [src/medusa/biology/integrated/covariance_monte_carlo_design.py](src/medusa/biology/integrated/covariance_monte_carlo_design.py) (`COUPLED_MC_DESIGN_VERIFICATION_SCHEMA`, `DEFAULT_MC_STRATEGIES`, `_whiten_kronecker`, `_draw_kronecker_noise`, `_precompute_hyp_jacobian`, `_warm_box_gn_start`, `evaluate_covariance_mc_design_verification`)
- [src/medusa/biology/integrated_api.py](src/medusa/biology/integrated_api.py) (`McDesignStrategyIn`, `CoupledMcDesignVerificationIn`, `POST /biology/models/coupled-mqc-mtupr/correlated-mc-design-verification`, status `latest_extension = "4.104.0-RI15"`)
- [scripts/gse134986/evaluate_sample_cov_vif_and_mc_verification_ri15.py](scripts/gse134986/evaluate_sample_cov_vif_and_mc_verification_ri15.py)
- [scripts/gse134986/workflow.py](scripts/gse134986/workflow.py) (`sample-cov-vif-mc-audit`, `dossier`)
- [tests/test_sample_cov_vif_and_mc_verification_ri15.py](tests/test_sample_cov_vif_and_mc_verification_ri15.py) (plus `4.104.0-RI15` / `0.9.0-ri15` version alignment in `tests/test_*_ri6..ri14.py`)
- [docs/228_sample_covariance_vif_and_mc_verification_ri15.md](docs/228_sample_covariance_vif_and_mc_verification_ri15.md)

## Verification Summary
- `pytest -v tests/test_sample_cov_vif_and_mc_verification_ri15.py`: `5 passed`
- Full SQLite `pytest -q --tb=short`: `857 passed, 40 skipped` (`897` collected; `tests/test_postgres_*.py` skip when `MEDUSA_TEST_POSTGRES_URL` is unset)
- `alembic upgrade head` / `current` / `check` on isolated SQLite & PostgreSQL: `0043_transcriptomics_attenuation_audits (head)`, `No new upgrade operations detected.`

## Schema & Immutability
- Zero Alembic schema changes (`0043_transcriptomics_attenuation_audits` remains head).
- [src/medusa/biology/integrated/coupled.py](src/medusa/biology/integrated/coupled.py), [src/medusa/biology/integrated/__init__.py](src/medusa/biology/integrated/__init__.py), `data/GSE134986/analysis/historical-strict/*`, `data/GSE134986/analysis/loso-outlier-check/*`, [data/GSE134986/reports/empirical_ri14_bifurcation_and_robust_gls.json](data/GSE134986/reports/empirical_ri14_bifurcation_and_robust_gls.json), and [data/GSE134986/api_bundles/GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip](data/GSE134986/api_bundles/GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip) (`sha256 = 1c17d8b952f4afdf01ed11b441998a0968a12d897ea8870cb31dd5ca064747cc`) are untouched.

