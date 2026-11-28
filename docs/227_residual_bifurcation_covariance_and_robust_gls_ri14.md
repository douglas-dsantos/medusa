# Doc 227 — V4.103.0-RI14: DerSimonian-Laird Residual Bifurcation, Kronecker Covariance-Aware GLS, and Integer Corner-Robust Washout Design

**Release:** `4.103.0-RI14` (`ATTENUATION_ENGINE_VERSION = "0.8.0-ri14"`)
**Schema Compatibility:** Non-breaking (Alembic head unchanged at `0043_transcriptomics_attenuation_audits`)
**Frozen Immutability Preserved:**
- [src/medusa/biology/integrated/coupled.py](src/medusa/biology/integrated/coupled.py) untouched
- [src/medusa/biology/integrated/__init__.py](src/medusa/biology/integrated/__init__.py) untouched
- `data/GSE134986/analysis/historical-strict/*` and `data/GSE134986/analysis/loso-outlier-check/*` untouched
- [data/GSE134986/api_bundles/GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip](data/GSE134986/api_bundles/GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip) untouched (`sha256 = 1c17d8b952f4afdf01ed11b441998a0968a12d897ea8870cb31dd5ca064747cc`)

---

## 1. Scientific Motivation (Closing RI13's Analytical & Design Gaps)

`V4.102.0-RI13` unmasked substantial cross-arm heterogeneity ($I^2 \approx 32\text{–}50\%$) once shared-control correlation ($r_i$) was incorporated, and introduced continuous heteroscedastic GLS allocation. Three foundational gaps remained:

1. **Outlier Artifact vs. Diffuse Polygenic Bifurcation & Pathway Localization:** Fixed-effects correlated York $I^2$ does not distinguish whether excess Cochran $Q$ comes from a handful of extreme DEG outliers or a distributed pathway-level bifurcation, nor does it adjust parameter SEs for random-effects variance $\tau^2$ or test whether standardized residuals localize to specific functional gene sets under Benjamini-Hochberg FDR control.
2. **Off-Diagonal Kronecker Error Covariance ($\Sigma = \Sigma_{\text{arm}} \otimes K_{\text{time}}$):** Shared untreated controls induce between-arm correlation ($\rho_{\text{ctrl}}$) across perturbation probes while repeated sampling from longitudinal washout plates introduces temporal AR(1) correlation ($\rho_{\text{rep}}$). Optimizing arm replicate weights and temporal pulse/washout sampling under the true non-diagonal GLS whitener ($L_{\text{arm}}^{-1} \otimes L_{\text{time}}^{-1}$) rather than misspecified diagonal weights eliminates covariance efficiency loss.
3. **Integer Plate Quantization & Multi-Corner Uncertainty Robustness:** Continuous optimal arm weights cannot be pipetted directly and may degrade if true nuisance parameters (`oma1_efficacy_scale`, `dele1_basal_state_shift`) deviate from nominal assumptions or `H3` basal preshift is conservative. Enumerating all exact integer simplex allocations ($\binom{N-1}{3}$ compositions) under a 5-corner maximin objective yields concrete experimental plate counts with quantified quantization loss.

---

## 2. Transcriptomics Extensions (`0.8.0-ri14`)

Implemented in [src/medusa/transcriptomics/attenuation.py](src/medusa/transcriptomics/attenuation.py) and exposed in [src/medusa/transcriptomics/api.py](src/medusa/transcriptomics/api.py):

### 2.1 `POST /biology/transcriptomics/residual-bifurcation` (`TXR-`, `evaluate_correlated_residual_bifurcation_audit`)
- **Schema:** `medusa.transcriptomics.correlated_residual_bifurcation.v1`.
- Computes correlated York (2004) fixed-effects and DerSimonian-Laird random-effects EIV regressions ($\tau^2_{\text{vert}}$, $\tau^2_{\text{iso}}$ preserving $(X,Y)$ reciprocal symmetry of $\hat\sigma_{\text{iso}}$) across seven baseline gene partitions (`baseline_all_significant`, `baseline_stress_induced_up`, `baseline_stress_repressed_down`, and four `|LFC|` quartiles) over both `correlated_interaction_eiv` and `disjoint_pairwise_arms`.
- Classifies each ordered arm pair into `homogeneous_no_excess_bifurcation`, `outlier_driven_residual`, `diffuse_polygenic_bifurcation`, or `mixed_outlier_and_bifurcation` using $|z_i| \ge z_{\text{thresh}}$ and top-5% $|z|$ trimming.
- Flags low-signal $X$ arms (`_weighted_signal_i2`, `weak_x_instrument_slope_instability` when $I^2_X < 25\%$), computes two-sided localization $Z$-scores and BH $q$-values across built-in and uploaded GMT panels (`gene_symbol`/`symbol` unified matching), and supports full-vs-reference residual Spearman $\rho$ and top-driver Jaccard comparisons via `reference_analysis_id`.

---

## 3. Covariance-Aware GLS & Integer Corner-Robust Washout Design

Implemented in [src/medusa/biology/integrated/covariance_robust_washout_design.py](src/medusa/biology/integrated/covariance_robust_washout_design.py) and exposed in [src/medusa/biology/integrated_api.py](src/medusa/biology/integrated_api.py):

### 3.1 `POST /biology/models/coupled-mqc-mtupr/covariance-aware-gls-design` (`evaluate_covariance_aware_gls_design`)
- **Schema:** `medusa.biology.coupled_covariance_aware_gls_design.v1` (`analysis_kind = "non_diagonal_covariance_aware_gls_and_joint_temporal_design"`).
- Builds Kronecker Cholesky whiteners `_build_kronecker_whitener` combining compound-symmetric arm covariance ($\rho_{\text{ctrl}}$, heteroscedastic `arm_variance_ratios`, replicate weights) and exponentially decaying temporal correlation ($\rho_{\text{rep}}^{|t_a - t_b| / \Delta \bar{t}}$).
- Compares exact GLS CRLB vs. misspecified diagonal-GLS and OLS Huber-White sandwiches, benchmarks diagonal minimax vs. covariance-aware minimax allocation, sweeps $(\rho_{\text{ctrl}}, \rho_{\text{rep}})$ sensitivity, and jointly optimizes replicate weights across candidate pulse-washout schedules (`DEFAULT_TEMPORAL_CANDIDATE_SCHEDULES`).

### 3.2 `POST /biology/models/coupled-mqc-mtupr/integer-robust-washout-design` (`evaluate_integer_and_robust_washout_design`)
- **Schema:** `medusa.biology.coupled_integer_robust_washout.v1` (`analysis_kind = "integer_replicate_quantization_and_maximin_corner_robustness"`).
- Evaluates integer plate budgets $N \in \{8, 10, 12, 16\}$ across all exact simplex integer compositions (`_integer_compositions`, $\binom{N-1}{3}$ candidates: `35` at $N=8$ up to `455` at $N=16$) and compares against Hamilton largest-remainder rounding (`_hamilton_round_weights`) and balanced allocation.
- Scores each candidate over 5 nuisance uncertainty corners (`DEFAULT_UNCERTAINTY_CORNER_REGIMES`) plus both nominal (`0.26`) and conservative (`0.22`) `H3_basal_preshift_attenuation` truth shifts using active-bound KL tangents and full non-linear exact KL verification.

---

## 4. Empirical & Mechanistic Results on `GSE134986` (`historical-strict`)

Generated via `scripts/gse134986/workflow.py residual-bifurcation-robust-gls-audit` and `dossier`:
- Report: [data/GSE134986/reports/empirical_ri14_bifurcation_and_robust_gls.json](data/GSE134986/reports/empirical_ri14_bifurcation_and_robust_gls.json) (`1,325,820` bytes, `sha256 = c35a59a28ea9a251e5389a9c766f143c9a69e49b1e4c960f40808d0623130b71`, `report_sha256 = 216e95a1028997b49006053484e035ac296282ea850ce3258bb4bc6035e0ee8b`)
- Orthogonal + mtDNA GMT: [data/GSE134986/reports/ri14_orthogonal_strata_panels.gmt](data/GSE134986/reports/ri14_orthogonal_strata_panels.gmt) (`4,779` bytes, `sha256 = 785af57e090fb072472ff089b8cf043496d4e0d9d513a17c52d159253cbcc496`; `9` panels including canonical 13-gene `MITO_ENCODED_OXPHOS_MT`)

### 4.1 Residual Bifurcation, Panel Localization & LOSO Concordance (`TXR-GSE134986-RI14`)
- Across all partitions and domains, **`14`** ordered pairs classify as `diffuse_polygenic_bifurcation`, **`0`** as `outlier_driven_residual`, and **`10`** trigger weak-$X$ instrument warnings (primarily inside single-sign stress-induced/repressed strata where within-stratum $X$ dynamic range narrows).
- On `baseline_all_significant` (`285` genes):
  - `DELE1_KD__on__OMA1_KD` ($r_{\text{median}} = 0.494359$): `diffuse_polygenic_bifurcation` ($I^2 = 49.81\%$, top-5%-trimmed $I^2 = 36.23\%$, $\hat\sigma_{\text{iso}} = 0.153088$, `re_slope_se_inflation = 1.4155x`), confirmed sample-disjointly on `DELE1_KD_stress__on__OMA1_KD_stress` ($I^2 = 41.07\%$, top-5%-trimmed $I^2 = 25.47\%$, $\hat\sigma_{\text{iso}} = 0.159785$). Standardized residuals polarize cleanly across stress directionality (`CTRL_UP_ORTHOGONAL_SIG`: $m=166$, $Z=+4.4922$, $q_{\text{BH}}=3.52\times 10^{-5}$; `CTRL_DN_ORTHOGONAL_SIG`: $m=119$, $Z=-3.2359$, $q_{\text{BH}}=0.003032$).
  - `HRI_KD__on__OMA1_KD` ($r_{\text{median}} = 0.495932$): `homogeneous_no_excess_bifurcation` ($I^2 = 10.86\%$, top-5%-trimmed $I^2 = 0.0\%$).
  - `DELE1_KD__on__HRI_KD` ($r_{\text{median}} = 0.494706$): `mixed_outlier_and_bifurcation` ($I^2 = 33.49\%$, top-5%-trimmed $I^2 = 13.5\%$, $\hat\sigma_{\text{iso}} = 0.106645$).
- On `baseline_stress_induced_up` (`166` genes), excess residuals localize significantly to the ATF4/ISR core (`DELE1_KD__on__OMA1_KD` on `ISR_ATF4_RESPONSE_CANDIDATE`: $m=5$, $Z=+3.0107$, $q_{\text{BH}}=0.010427$, local $I^2=67.99\%$; `DELE1_KD__on__HRI_KD` on `ISR_ATF4_EXTENDED_CANDIDATE`: $m=9$, $Z=+2.6726$, $q_{\text{BH}}=0.026774$, local $I^2=62.18\%$, and `ISR_ATF4_RESPONSE_CANDIDATE`: $m=5$, $Z=+2.4733$, $q_{\text{BH}}=0.026774$, local $I^2=67.6\%$).
- **22-Sample LOSO Reference Concordance (`TX-GSE134986-HISTORICALSTRICT-RI14-LOSO`, omitting `GSM3983157` & `GSM3983162`):** On `DELE1_KD__on__OMA1_KD` (`285` genes), FE $I^2$ matches (`49.81%` vs. `50.08%`), residual ranking is strongly conserved (Spearman $\rho = 0.9061$), and regime remains `diffuse_polygenic_bifurcation`; Spearman $\rho$ is `0.9141` (`HRI_KD__on__OMA1_KD`) and `0.8726` (`DELE1_KD__on__HRI_KD`).

### 4.2 Non-Diagonal Covariance-Aware GLS & Joint Temporal Optimization (`BIO-RI14-COV-001`)
- Empirical design inputs extracted from `TXD-GSE134986-RI14`: `rho_ctrl = 0.45`, `rho_rep = 0.30`, `noise_sd = 0.015`, `arm_variance_ratios = {baseline_stress: 1.0, OMA1_KD_probe: 1.161123, DELE1_KD_probe: 3.284214, HRI_KD_probe: 1.798081}`.
- On the `192`-observation washout protocol, exact GLS CRLB reduces maximum parameter SE by **`23.06%`** vs. diagonal-GLS sandwich (`0.2451` vs. `0.3089`) and **`35.10%`** vs. OLS sandwich under uniform allocation, while preserving `11/11` joint identifiability.
- Covariance-aware minimax allocation (`{baseline_stress: 0.4, OMA1_KD_probe: 0.4, DELE1_KD_probe: 2.8, HRI_KD_probe: 0.4}`) lifts $\min \mathrm{KL}$ from `3.452` (uniform correlated) to **`9.575`** (**`+177.38%`**).
- Joint temporal + replicate optimization selects **`short_p20_mid_t10_50_140`** (`pulse_duration = 2.0h`, `sample_times = [1.0, 5.0, 14.0]h`, weights `{baseline_stress: 0.4, OMA1_KD_probe: 0.4325, DELE1_KD_probe: 2.7675, HRI_KD_probe: 0.4}`), lifting $\min \mathrm{KL}$ to **`10.663`** (**`+208.89%`** over uniform, $\min \Delta\mathrm{BIC} = 15.92$) with `11/11` identifiability preserved.

### 4.3 Integer Plate Quantization & 5-Corner Robustness (`BIO-RI14-INT-001`)
- **Minimal 11/11 robust integer budget:** $N = 8$ (`{baseline_stress: 2, OMA1_KD_probe: 1, DELE1_KD_probe: 4, HRI_KD_probe: 1}`, `quantization_efficiency_loss_pct = 16.46%`, $\min\mathrm{KL} = 4.609$, all 5 corners `11/11` with `worst_corner_max_relative_se = 0.3018`).
- **Reference $N = 12$ ($3\times 4$) allocation:** `{baseline_stress: 2, OMA1_KD_probe: 1, DELE1_KD_probe: 8, HRI_KD_probe: 1}` (`nominal_min_kl = 9.141`, `conservative_min_kl = 9.141`, `quantization_loss_pct = 9.38%`, `worst_corner_max_se = 0.2896`, all 5 corners `11/11`).
- **Minimal strong-discrimination robust integer budget:** $N = 16$ (`{baseline_stress: 2, OMA1_KD_probe: 2, DELE1_KD_probe: 11, HRI_KD_probe: 1}`, `nominal_min_kl = 12.56`, `conservative_min_kl = 12.56`, `quantization_efficiency_loss_pct = 10.39%`, `worst_corner_max_relative_se = 0.2837`, `robust_strong_discrimination_unlocked = True`).

---

## 5. Scientific Boundaries & Guardrails

All transcriptomics and integrated-model RI14 endpoints enforce:
- `calibration_gate.status = "blocked"` and `eligible_for_parameter_calibration = False`
- `statistics_computed_by_medusa = False`
- `parameter_calibration_performed = False`
- `mechanistic_validation_claimed = False`
- `clinical_use_authorized = False`
- `simulated_outputs_are_not_measurements = True` on all synthetic experimental-design outputs

