# Doc 225 — V4.101.0-RI12: Replicate LOSO Dispersion Leverage, Selection-Free Affine York EIV Scaling, and Mechanistic Washout-Recovery Design

**Release:** `4.101.0-RI12` (`ATTENUATION_ENGINE_VERSION = "0.6.0-ri12"`)
**Schema Compatibility:** Non-breaking (Alembic head unchanged at `0043_transcriptomics_attenuation_audits`)
**Frozen Immutability Preserved:**
- `src/medusa/biology/integrated/coupled.py` untouched
- `src/medusa/biology/integrated/__init__.py` untouched
- `data/GSE134986/api_bundles/GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip` untouched (`sha256 = 1c17d8b952f4afdf01ed11b441998a0968a12d897ea8870cb31dd5ca064747cc`)

---

## 1. Scientific Motivation (Addressing RI11's Four Open Frontiers)

`V4.100.0-RI11` left four sharp methodological and mechanistic questions open:

1. **Transcriptomics variance localization:** RI11 established severe condition-level heteroscedasticity in `DELE1_KD__UNTREATED` (`median var ratio = 3.28x`) and `HRI_KD__UNTREATED` (`1.80x`), raising the question of whether variance inflation is diffuse across biological replicates or driven by individual outlier libraries/dropouts — and whether basal ATF4/ISR transcriptional suppression in `DELE1_KD__UNTREATED` is reproducible across all replicates.
2. **Collider/selection-free scaling & intercept separation:** Through-origin York EIV regression (`y = b x`) conflates baseline offsets (`alpha != 0`) with biological effect-size heterogeneity (`Cochran I^2`), especially when strata are selected on knockdown interaction contrasts rather than orthogonal predictors.
3. **Resolving the `mtupr_deactivation_rate` blind spot at equal observation budget:** Under RI11's 5.0 h sustained constant stress (`288` scalar observations, `k = 3` assays), `10/11` kinetic parameters are jointly identifiable alongside efficacy/basal nuisances, while `mtupr_deactivation_rate` remains blinded (`rel_SE = 0.5046`, nuisance-marginalized profile `practically_unidentifiable_flat`, `max_delta_chi2 = 1.4978`).
4. **H1/H2/H3 discrimination under dynamic washout with freed mtUPR kinetics:** Evaluating competing mechanisms (`H1_partial_oma1_leakage`, `H2_oma1_independent_bypass`, `H3_basal_preshift_attenuation`) when both `mtupr_activation_rate` and `mtupr_deactivation_rate` vary freely as nuisance parameters under stress-pulse + washout protocols.

---

## 2. Transcriptomics Extensions (`0.6.0-ri12`)

Implemented in [src/medusa/transcriptomics/attenuation.py](src/medusa/transcriptomics/attenuation.py) and exposed in [src/medusa/transcriptomics/api.py](src/medusa/transcriptomics/api.py):

### 2.1 `POST /biology/transcriptomics/replicate-leverage` (`TXL-`, `evaluate_replicate_dispersion_leverage`)
- **Method:** Leave-One-Sample-Out (LOSO) jackknife over log2 expression matrices on expressed genes (`global_mean >= min_global_mean`), computing per-omission `loo_median_within_condition_sd`, `loo_median_variance_ratio_vs_reference`, `variance_reduction_fraction`, RMS deviation, Pearson correlation with remaining replicates, and extreme dropout/spike genes (`|deviation| >= extreme_deviation_log2_threshold`).
- **Panel Concordance Diagnostics:** `_summarize_panel_replicate_concordance` resolves each replicate's mean log2 shift relative to the reference condition across GMT/canonical panels, separating reproducible multi-replicate basal remodeling (`concordant_basal_shift = True`) from single-sample variance artifacts.
- **Schema:** `medusa.transcriptomics.replicate_leverage_audit.v1`.

### 2.2 `POST /biology/transcriptomics/affine-scaling` (`TXF-`, `evaluate_selection_free_affine_scaling`)
- **Method:** Orthogonally stratified partitions defined solely by `baseline_contrast_id` significance, stress polarity (`baseline_stress_induced_up`, `baseline_stress_repressed_down`), baseline `|LFC|` quartiles (`baseline_abs_lfc_q1_smallest` .. `q4_largest`), optional `basal_perturbation_contrast_id` (`baseline_sig_excluding_basal_sig`, `baseline_and_basal_shared_sig`), and GMT `panel:*` memberships.
- **Nested EIV Comparison:** Pairs through-origin York regression (`_york_origin_fit`, `y = b x`) against exact York (2004) IRLS affine regression (`_york_affine_fit`, `y = a + b x`), reporting `delta_chi2_intercept`, `intercept_z`, and `delta_i2_percent`.
- **Schema:** `medusa.transcriptomics.selection_free_affine_scaling_audit.v1`.

---

## 3. Mechanistic Washout-Recovery Experimental Design

Implemented in [src/medusa/biology/integrated/washout_recovery_design.py](src/medusa/biology/integrated/washout_recovery_design.py) and exposed in [src/medusa/biology/integrated_api.py](src/medusa/biology/integrated_api.py):

### 3.1 `POST /biology/models/coupled-mqc-mtupr/washout-recovery-frontier` (`evaluate_washout_recovery_frontier`)
- Uses unmodified `simulate_coupled(...)` in two consecutive phases (`_simulate_piecewise_pulse_washout_stack`): a stress pulse of duration `pulse_duration` followed by stress-free washout recovery (`environmental_stress = 0.0`) of duration `washout_duration` initialized from the pulse-end state across all 12 state variables (`STATE_NAMES`).
- Evaluates 13-parameter joint Fisher/Schur identifiability (`11` kinetic parameters + `oma1_kd_efficacy_scale` + `dele1_basal_state_shift`) and nuisance-marginalized profile likelihoods (`_solve_profile_likelihood` with `stress_to_isr_coupling` and `mtupr_activation_rate` optimized as free nuisances).
- **Schema:** `medusa.biology.coupled_washout_recovery_frontier.v1` (`analysis_kind = "washout_recovery_11param_frontier"`).

### 3.2 `POST /biology/models/coupled-mqc-mtupr/washout-hypothesis-discrimination` (`evaluate_washout_hypothesis_discrimination`)
- Evaluates `H1_partial_oma1_leakage` vs `H2_oma1_independent_bypass` vs `H3_basal_preshift_attenuation` minimax KL non-centrality ($\lambda_{ij}$), expected $\Delta\mathrm{BIC}$, and Monte Carlo confusion accuracy while freeing 4 kinetic nuisance rates (`stress_to_isr_coupling`, `isr_activation_rate`, `mtupr_activation_rate`, `mtupr_deactivation_rate`).
- **Schema:** `medusa.biology.coupled_washout_hypothesis_discrimination.v1` (`analysis_kind = "washout_competing_hypothesis_bic"`).

---

## 4. Empirical & Mechanistic Results on `GSE134986` (`historical-strict`)

Generated via `scripts/gse134986/workflow.py heteroscedasticity-washout-audit` and archived in:
- Report: [data/GSE134986/reports/empirical_ri12_heteroscedasticity_and_washout.json](data/GSE134986/reports/empirical_ri12_heteroscedasticity_and_washout.json) (`320,242` bytes, `sha256 = 1b27fd682f573fa5448484a07783f7ddbebf509aa736864c6d2e09aa551557f0`, `report_sha256 = 3d12ec953b47482cccc5973f9ff1a3dc6d2f7e53c4d8521965f30741e637d0e7`)
- Orthogonal GMT: [data/GSE134986/reports/ri12_orthogonal_strata_panels.gmt](data/GSE134986/reports/ri12_orthogonal_strata_panels.gmt) (`9,132` bytes, `sha256 = 543ff7006402c6bff8afba93106d26d32da2968bdf5a3fad77c31116ba3c8410`)

### 4.1 LOSO Replicate Dispersion Leverage vs. Reproducible Basal ATF4 Shift
- `DELE1_KD__UNTREATED` (`full_sd = 0.260276`, `full_var_ratio = 3.284214`) classifies as `single_replicate_dispersion_driver`: omitting **`GSM3983157`** reduces `loo_sd` to `0.120991` (`loo_var_ratio = 0.709688`, `variance_reduction_fraction = 0.783909`, `10` extreme dropout/deviation genes $\ge 4.0\ \log_2$ led by `MYL12B -6.736046`, `AC116533.1 -5.976855`, `NEU1 -5.70937`).
- `HRI_KD__UNTREATED` (`full_sd = 0.192585`, `full_var_ratio = 1.798081`) classifies as `single_replicate_dispersion_driver`: omitting **`GSM3983162`** reduces `loo_sd` to `0.112025` (`loo_var_ratio = 0.608409`, `variance_reduction_fraction = 0.661634`, `4` extreme deviations led by `HLA-C -7.967145`, `SPAST -6.074746`, `SMN2 -5.625935`, `EIF3CL -4.082266`).
- Concomitantly, `ISR_ATF4_EXTENDED_CANDIDATE` (`6` expressed genes) shows **multi-replicate concordant basal suppression**:
  - `DELE1_KD__UNTREATED`: `condition_mean_shift = -0.367708`, `replicate_shift_sd = 0.007593`, `all_replicates_same_sign = True`, `concordant_basal_shift = True` (`GSM3983155: -0.37003`, `GSM3983156: -0.37387`, `GSM3983157: -0.359225`).
  - `HRI_KD__UNTREATED`: `condition_mean_shift = -0.251103`, `replicate_shift_sd = 0.028017`, `concordant_basal_shift = True`.

### 4.2 Orthogonal Conditioning + Affine York EIV Findings (`OMA1_KD` on `DELE1_KD`)
| Orthogonal Stratum | Genes | Origin Slope | Origin $I^2$ | Affine Intercept ($z_\alpha$) | Affine Slope | Affine $I^2$ | $\Delta\chi^2$ | Classification |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `baseline_all_significant` | 659 | 0.652749 | 29.43% | +0.090345 (11.7970) | 0.752250 | 11.36% | 191.1706 | `affine_offset_dominant` |
| `baseline_stress_induced_up` | 268 | 0.612673 | 1.34% | -0.012948 (-0.5764) | 0.661217 | 0.00% | 8.5371 | `through_origin_homogeneous_partial` |
| `baseline_stress_repressed_down` | 391 | 0.694926 | 39.06% | +0.219764 (20.8116) | 0.345500 | 0.00% | 306.8896 | `affine_offset_dominant` |
| `baseline_abs_lfc_q1_smallest` | 164 | 0.429843 | 44.71% | +0.100293 (9.2487) | 0.585669 | 14.72% | 104.8328 | `affine_offset_dominant` |
| `baseline_abs_lfc_q4_largest` | 165 | 0.720342 | 0.00% | +0.037615 (1.5432) | 0.779648 | 0.00% | 5.7216 | `through_origin_homogeneous_partial` |
| `baseline_sig_excluding_basal_sig` | 645 | 0.657346 | 29.23% | +0.092239 (11.8765) | 0.758231 | 10.33% | 192.9049 | `affine_offset_dominant` |

### 4.3 Washout-Recovery 11-Parameter Unlock & Model Discrimination (`noise_sd = 0.015`, `k = 3`)
- **Equal-budget (`288` obs) Fisher/Schur + Nuisance Profile:**
  - `sustained_k3_ri11_288` (`pulse = 5.0h, washout = 0.0h, t = [0.75, 2.5, 5.0]`): `cond_13 = 33.51`, `10/11` well-conditioned, `mtupr_deactivation_rate` `rel_SE = 0.5046` (blinded), nuisance profile `practically_unidentifiable_flat` (`max_delta_chi2 = 1.497822`).
  - `sustained_k3_matched_window_288` (`pulse = 14.0h, washout = 0.0h, t = [1.5, 6.0, 14.0]`): `cond_13 = 20.95`, `11/11`, `mtupr_deactivation_rate` `rel_SE = 0.1674`.
  - **`washout_k3_equal_288` (`pulse = 3.0h, washout = 11.0h, t = [1.5, 6.0, 14.0]`):** lowest equal-budget **`cond_13 = 17.67`**, **`11/11` well-conditioned** (`blinded = []`, `mtupr_deactivation_rate` `rel_SE = 0.1715`), and nuisance-marginalized profile becomes **`practically_identifiable_bounded`** (`ci95 = [0.070722, 0.134777]`, `max_delta_chi2 = 10.602436`, `relative_ci95_width = 0.640545`).
  - `washout_k3_dense_384` (`4` timepoints, `384` obs): `cond_13 = 16.22`, `11/11`, `mtupr_deactivation_rate` `rel_SE = 0.1418`.
- **H1 / H2 / H3 Discrimination (`4` kinetic nuisances freed):**
  - `sustained_k3_ri11_288`: `H1 -> H2 = 7.555`, `H1 -> H3 = 20.214`, `min_ncp = 7.555`, `min_expected_delta_bic = 9.712`, `mc_median_delta_bic_margin = 17.420`, `mc_accuracy = 1.0`.
  - `washout_k3_equal_288`: **`H1 -> H2 = 34.291` (`4.54x` gain)**, `H1 -> H3 = 14.205`, **`min_ncp = 14.205` (`1.88x`)**, **`min_expected_delta_bic = 19.868` (`2.05x`)**, **`mc_median_delta_bic_margin = 54.274` (`3.12x`)**, `mc_accuracy = 1.0`.
  - `washout_k3_dense_384`: `H1 -> H2 = 42.333`, `H1 -> H3 = 19.393`, `min_ncp = 19.393`, `min_expected_delta_bic = 25.343`, `mc_median_delta_bic_margin = 84.184`, `mc_accuracy = 1.0`.

---

## 5. Scientific Boundaries & Guardrails

All transcriptomics and integrated-model RI12 endpoints enforce:
- `calibration_gate.status = "blocked"` and `eligible_for_parameter_calibration = False`
- `statistics_computed_by_medusa = False`
- `parameter_calibration_performed = False`
- `mechanistic_validation_claimed = False`
- `clinical_use_authorized = False`
- `simulated_outputs_are_not_measurements = True` on all synthetic experimental-design outputs

