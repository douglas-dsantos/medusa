# Doc 228 — V4.104.0-RI15: Sample-Covariance CAMERA VIF Localization, Welch SE Correlation Proxy Audit, and Finite-Sample Kronecker Monte Carlo Verification

**Release:** `4.104.0-RI15` (`ATTENUATION_ENGINE_VERSION = "0.9.0-ri15"`)
**Schema Compatibility:** Non-breaking (Alembic head unchanged at `0043_transcriptomics_attenuation_audits`)
**Frozen Immutability Preserved:**
- [src/medusa/biology/integrated/coupled.py](src/medusa/biology/integrated/coupled.py) untouched
- [src/medusa/biology/integrated/__init__.py](src/medusa/biology/integrated/__init__.py) untouched
- `data/GSE134986/analysis/historical-strict/*` and `data/GSE134986/analysis/loso-outlier-check/*` untouched
- [data/GSE134986/reports/empirical_ri14_bifurcation_and_robust_gls.json](data/GSE134986/reports/empirical_ri14_bifurcation_and_robust_gls.json) untouched
- [data/GSE134986/api_bundles/GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip](data/GSE134986/api_bundles/GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip) untouched (`sha256 = 1c17d8b952f4afdf01ed11b441998a0968a12d897ea8870cb31dd5ca064747cc`)

---

## 1. Scientific Motivation (Closing RI14's Analytical & Design Gaps)

`V4.103.0-RI14` introduced DerSimonian-Laird correlated random-effects EIV bifurcation detection, Benjamini-Hochberg gene-panel localization, and asymptotic Kronecker covariance-aware washout design (`N in {8, 10, 12, 16}`). Two methodological assumptions remained unverified empirically:

1. **Inter-Gene Residual Correlation ($\text{VIF}_P$) & DESeq2 `lfcSE` Shared-Control Proxy Approximation:** Gene-independence localization Z-scores ($Z_P = \frac{1}{\sqrt{m}}\sum_{g \in P} z_g$) inflate false positives whenever panel members share within-condition sample covariance ($\bar\rho_P > 0$). Furthermore, RI14 approximated shared-control correlation $r_i$ from shrunk DESeq2 `lfcSE` ratios without comparing against unshrunk replicate-level Welch variance ratios computed directly from the normalized expression matrix.
2. **Finite-Sample Nonlinear Verification Under True Kronecker Noise ($\Sigma = \Sigma_{\text{arm}} \otimes K_{\text{time}}$):** Asymptotic CRLB standard errors, non-central $\chi^2$ KL divergences, and expected $\Delta\text{BIC}$ margins rely on local linearization around noiseless trajectories. Under finite noise ($\sigma = 0.015$) and nonlinear trust-region reflective (TRF) optimization over bounded kinetics, finite-sample estimation error, empirical 95% Wald confidence-interval coverage, realized $3\times 3$ `H1/H2/H3` $\Delta\text{BIC}$ confusion rates, and sensitivity to covariance misspecification must all be measured directly via Monte Carlo simulation.

---

## 2. Transcriptomics Extensions (`0.9.0-ri15`)

Implemented in [src/medusa/transcriptomics/attenuation.py](src/medusa/transcriptomics/attenuation.py) and exposed in [src/medusa/transcriptomics/api.py](src/medusa/transcriptomics/api.py):

### 2.1 `POST /biology/transcriptomics/correlated-panel-vif-bifurcation` (`TXC-`, `evaluate_sample_covariance_vif_bifurcation`)
- **Schema:** `medusa.transcriptomics.sample_covariance_vif_bifurcation.v1`.
- Builds row-normalized within-condition residual unit vectors `_build_within_condition_residual_unit_matrix` across all replicated experimental conditions ($df = N_{\text{samples}} - C_{\text{replicated}}$).
- Evaluates exact $O(m \cdot N)$ mean inter-gene correlation via sufficient-statistic Gram identity (`mean(U_P)^T mean(U_P)` without materializing $m \times m$ correlation matrices) and computes `_compute_panel_vif_and_camera`:
  - $\text{VIF}_{\text{raw},P} = 1 + (m - 1)\bar\rho_P$, $\text{VIF}_{\text{eff},P} = \max(1.0, \text{VIF}_{\text{raw},P})$
  - Self-contained VIF-adjusted Z-test (`vif_self_contained_z_score = naive_z_score / sqrt(VIF_eff)`)
  - Competitive CAMERA-style two-sample Student-$t$ test ($df = \text{within\_condition\_df}$) incorporating exact $\text{VIF}_{\text{eff},P}$ against the complement background within each partition
  - Benjamini-Hochberg adjusted $q$-values classifying events into `survives_vif_and_camera`, `survives_vif_self_only`, `coexpression_inflated_naive_only`, `camera_competitive_only`, or `not_significant`.
- Resolves baseline and perturbed arm condition groups (`_resolve_baseline_control_pair`) and computes unshrunk sample-level Welch shared-control correlations $\hat{r}_{\text{Welch}}$ vs DESeq2 `lfcSE` proxy $r_i$ (`_compare_sample_welch_vs_deseq_proxy_r`) alongside side-by-side York EIV slopes and $I^2$ heterogeneity.

---

## 3. Integrated Model Finite-Sample Kronecker Monte Carlo Verification

Implemented in [src/medusa/biology/integrated/covariance_monte_carlo_design.py](src/medusa/biology/integrated/covariance_monte_carlo_design.py) and exposed in [src/medusa/biology/integrated_api.py](src/medusa/biology/integrated_api.py):

### 3.1 `POST /biology/models/coupled-mqc-mtupr/correlated-mc-design-verification` (`evaluate_covariance_mc_design_verification`)
- **Schema:** `medusa.biology.coupled_mc_design_verification.v1` (`analysis_kind = "finite_sample_kronecker_mc_design_verification"`).
- Evaluates candidate washout designs (`DEFAULT_MC_STRATEGIES`: `uniform_n12`, `cov_minimax_n8`, `cov_minimax_n12`, `cov_minimax_n16` at `pulse_duration = 2.0`, `sample_times = (1.0, 5.0, 14.0)`) against asymptotic Fisher CRLB and KL benchmarks:
  - **Estimator Verification (`_fit_nonlinear_gls_estimator_check`):** Draws exact correlated Gaussian noise $\epsilon \sim \mathcal{N}(0, \Sigma_{\text{arm}} \otimes K_{\text{time}})$ (`_draw_kronecker_noise`), solves nonlinear Cholesky-whitened GLS (`_whiten_kronecker`) vs misspecified diagonal-WLS from perturbed interior starts (`_precompute_hyp_jacobian` + `_warm_box_gn_start` + bounded `scipy.optimize.least_squares` with `eff_nfev = max(max_nfev, 2 * (n_p + 1) + 4)`), measuring realized RMSE, RMSE reduction vs diagonal-WLS, and empirical 95% Wald CI coverage.
  - **Model Selection Confusion (`_evaluate_mc_model_selection`):** Runs finite-sample $3\times 3$ `H1_partial_oma1_leakage` / `H2_oma1_independent_bypass` / `H3_basal_preshift_attenuation` $\Delta\text{BIC}$ classification across noisy replicates (`confusion_matrix_gls`, `confusion_matrix_diag_naive_on_gls_fits`, strong $\Delta\text{BIC} \ge 6$ rate, and realized vs asymptotic $\Delta\text{BIC}$ alignment).
  - **Covariance Misspecification Check (`_evaluate_covariance_misspecification_check`):** Quantifies recovery degradation on `cov_minimax_n12` across `nominal_matched`, `uncorrelated_nature` ($\rho_{\text{ctrl}}=\rho_{\text{rep}}=0$), and `underestimated_corr_and_dele1_var` ($\rho_{\text{ctrl}}+0.20, \rho_{\text{rep}}+0.20, 1.75\times \text{DELE1 variance}$).

---

## 4. Empirical Results on `GSE134986` (`historical-strict`)

Generated via `scripts/gse134986/workflow.py sample-cov-vif-mc-audit` and `dossier`:
- Report: [data/GSE134986/reports/empirical_ri15_vif_and_mc_verification.json](data/GSE134986/reports/empirical_ri15_vif_and_mc_verification.json) (`300,496` bytes, `sha256 = c5a824850fdffb3a97502377188527eddfa8de0393b3b224fb0c3ad504e0a878`, `report_sha256 = 1375edfb12651841c776c0dfe4afb5a3853462c1b005ae07f1854512c7baee0f`)
- Orthogonal GMT: [data/GSE134986/reports/ri15_orthogonal_strata_panels.gmt](data/GSE134986/reports/ri15_orthogonal_strata_panels.gmt) (`4,779` bytes, `sha256 = 785af57e090fb072472ff089b8cf043496d4e0d9d513a17c52d159253cbcc496`)

### 4.1 Sample-Covariance VIF, CAMERA Localization & Welch Proxy Audit (`TXC-GSE134986-RI15`)
- **Sample Covariance Context:** `10` replicated conditions across `28` samples (`within_condition_df = 18`), `15,461` expressed genes (`15,451` non-zero within-condition variance; `10` zero-variance genes excluded).
- **VIF & CAMERA Pruning:** `max_observed_vif_across_panels = 3.0479`, **`32` events survive both self-contained VIF and conservative CAMERA Student-$t$ ($df = 18$) adjustment**, while **`14` naive-FDR-only events fail once inter-gene residual correlation is accounted for** (`coexpression_inflated_naive_only`).
- On `baseline_all_significant` (`DELE1_KD__on__OMA1_KD`):
  - `CTRL_UP_ORTHOGONAL_SIG` (`166` genes): $\bar\rho = 0.012412$, $\text{VIF} = 3.0479$, `naive_padj_bh = 0.0`, `vif_self_contained_padj_bh = 4.1123e-06`, `camera_t_stat = 4.1323`, `camera_padj_bh = 0.00438` (`survives_vif_and_camera`).
  - `CTRL_DN_ORTHOGONAL_SIG` (`119` genes): $\bar\rho = 0.007066$, $\text{VIF} = 1.8338$, `naive_padj_bh = 5.92e-05`, `vif_self_contained_padj_bh = 0.00655`, `camera_t_stat = -3.2249`, `camera_padj_bh = 0.01644` (`survives_vif_and_camera`).
  - `MITO_ENCODED_OXPHOS_MT` (`5` genes, `mean_intergene_correlation = 0.417568`, $\text{VIF} = 2.6703$): `naive_padj_bh = 5.94e-06` and `vif_self_contained_padj_bh = 0.00793`, while BH CAMERA reaches `0.08768` (`camera_t_stat = -2.2449`, `survives_vif_self_only`) on `DELE1_KD__on__OMA1_KD`, and `0.03334` (`camera_t_stat = -2.901`, `survives_vif_and_camera`) alongside `ISR_ATF4_EXTENDED_CANDIDATE` (`10` genes, `VIF_eff = 1.0`, `camera_t_stat = -3.058`, `camera_padj_bh = 0.03334`) on `HRI_KD__on__OMA1_KD`.
- **Welch Sample SE Proxy vs DESeq2 `lfcSE` Proxy (`659` genes in `baseline_all_significant`, `homoscedastic_balanced_design_r = 0.50`):**
  - `DELE1_KD__on__OMA1_KD`: `deseq_proxy_r_median = 0.461553`, `sample_welch_r_median = 0.336473` (Spearman $\rho = 0.4457$), with closely matching York EIV slopes (`1.3776` vs. `1.3994`) and heterogeneity $I^2$ (`47.7%` vs. `43.63%`).
  - `HRI_KD__on__OMA1_KD`: `deseq_proxy_r_median = 0.464633`, `sample_welch_r_median = 0.399384` (Spearman $\rho = 0.2958$), York slopes `1.2307` vs. `1.2974` ($I^2 = 1.19\%$ vs. $6.5\%$).

### 4.2 Finite-Sample Kronecker Monte Carlo Design Verification (`BIO-RI15-MC-001`)
Controls grounded directly from `GSE134986`: `rho_ctrl = 0.4646`, `rho_rep = 0.30`, `noise_sd = 0.015`, `arm_variance_ratios = {baseline_stress: 1.0, OMA1_KD_probe: 1.161123, DELE1_KD_probe: 3.284214, HRI_KD_probe: 1.798081}`, `n_mc_replicates_per_hypothesis = 8` (`24` trials per strategy), `mc_seed = 1501`, `max_nfev = 20`, `dt = 0.05`.

| Strategy | Total $N$ | Asymp. $\min\Delta\text{BIC}$ | Realized Med. $\Delta\text{BIC}$ | Empirical Acc. | Strong $\Delta\text{BIC}\ge 6$ | GLS RMSE Reduction vs Diag-WLS | GLS 95% CI Cov. (Mean / Min) | Diag-WLS 95% CI Cov. (Mean / Min) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `uniform_n12` | 12 | 9.285 | 31.975 | 1.0000 (24/24) | 0.9167 | +31.64% (`0.0672` vs `0.1025`) | `0.9583` / `0.875` | `0.875` / `0.750` |
| `cov_minimax_n8` | 8 | 8.922 | 9.616 | 0.9167 (22/24) | 0.7917 | +9.08% | `0.9792` / `0.875` | `0.9583` / `0.875` |
| **`cov_minimax_n12`** | **12** | **9.218** | **15.184** | **1.0000 (24/24)** | **0.9583** | +7.01% (`0.12237` vs `0.14746`) | **`0.9583`** / `0.875` | `0.9583` / `0.875` |
| `cov_minimax_n16` | 16 | 9.237 | 16.093 | 1.0000 (24/24) | 0.9167 | +11.91% | `0.9792` / `0.875` | `0.8958` / `0.625` |

- **Winning Strategy (`highest_accuracy_strategy_id = "cov_minimax_n12"`):** Achieves `100%` (`24/24`) classification accuracy across `H1`/`H2`/`H3` and the highest strong-evidence rate (`0.9583`, `23/24` trials with $\Delta\text{BIC} \ge 6$), while matching nominal `95%` Wald CI calibration (`0.9583`).
- **Diagonal-WLS Failure Under Shared-Control Covariance:** Under `uniform_n12`, ignoring off-diagonal Kronecker covariance increases max parameter RMSE from `0.0672` to `0.1025` (`31.64%` mean GLS RMSE gain) and drops diagonal-WLS 95% CI coverage to `0.875` mean / `0.750` min (and `0.8958` mean / `0.625` min under `cov_minimax_n16`), while `cov_minimax_n8` shows a `0.0417` false strong-evidence error rate (`1/24`) under diagonal scoring.
- **Misspecification Sensitivity (`cov_minimax_n12`, `4` replicates/scenario):** `nominal_matched` (`max_realized_rmse = 0.1564`, `nominal_ci_95_coverage_mean = 0.9167`), `uncorrelated_nature` (`0.13435`, `0.9167`), `underestimated_corr_and_dele1_var` (`0.14098`, `0.9583`).

---

## 5. Verification & Scientific Boundaries

- **Tests Run After Final Code Edits:**
  - `tests/test_sample_cov_vif_and_mc_verification_ri15.py`: **`5 passed`** (`--compact` CLI smoke + live canonical report assertions + unit/API checks)
  - Full test suite (default SQLite): **`857 passed, 40 skipped`** (`897` collected; `tests/test_postgres_*.py` skipped when `MEDUSA_TEST_POSTGRES_URL` is unset)
  - `python -m compileall -q src scripts tests`: exit `0`
  - Isolated SQLite & PostgreSQL Alembic validation (`alembic upgrade head` -> `alembic current` -> `alembic check`): **`0043_transcriptomics_attenuation_audits (head)`**, **`No new upgrade operations detected.`**; `tests/test_postgres_head_optional.py` **`2 passed`** against ephemeral local PostgreSQL (while legacy `tests/test_postgres_v410..v490_optional.py` still fail on historical hardcoded revision string assertions).
- **Guardrails Preserved:** All RI15 endpoints enforce `calibration_gate.status = "blocked"`, `eligible_for_parameter_calibration = False`, `statistics_computed_by_medusa = False`, `parameter_calibration_performed = False`, `mechanistic_validation_claimed = False`, `clinical_use_authorized = False`, and `simulated_outputs_are_not_measurements = True`.
