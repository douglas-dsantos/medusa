# MEDUSA V4.100.0-RI11: Replicate Heteroscedasticity, `lfcSE` EIV Cross-Arm Effect Scaling, and Competing-Hypothesis Model Selection (`GSE134986`)

## 1. Scientific Scope & Guardrails

`V4.100.0-RI11` extends `MEDUSA_RI4` (`4.99.0-RI10`) with zero Alembic schema migrations (`0043_transcriptomics_attenuation_audits` remains head) and without modifying [`src/medusa/biology/integrated/coupled.py`](src/medusa/biology/integrated/coupled.py), [`src/medusa/biology/integrated/__init__.py`](src/medusa/biology/integrated/__init__.py), or the frozen RI5 bundle [`data/GSE134986/api_bundles/GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip`](data/GSE134986/api_bundles/GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip) (`sha256: "1c17d8b952f4afdf01ed11b441998a0968a12d897ea8870cb31dd5ca064747cc"`). All outputs enforce MEDUSA's research and clinical guardrails:

- `calibration_gate.status = "blocked"` / `eligible_for_parameter_calibration = false`
- `statistics_computed_by_medusa = false` (MEDUSA audits imported DESeq2 summaries and normalized expression matrices descriptively only)
- `parameter_calibration_performed = false`
- `mechanistic_validation_claimed = false`
- `clinical_use_authorized = false`
- `simulated_outputs_are_not_measurements = true`
- `supplementary_tables_acquired_and_hash_verified = false` (upstream PMC Proof-of-Work still blocks raw author supplementary downloads in `research_dossier.json`)

---

## 2. Architecture & API Extensions (`4.100.0-RI11`)

### 2.1 Condition-Wise Replicate Dispersion & `lfcSE`-Aware EIV Cross-Arm Scaling

Extended [`src/medusa/transcriptomics/pipeline.py`](src/medusa/transcriptomics/pipeline.py) (`parse_differential_results`), [`src/medusa/transcriptomics/attenuation.py`](src/medusa/transcriptomics/attenuation.py) (`ATTENUATION_ENGINE_VERSION = "0.5.0-ri11"`), and [`src/medusa/transcriptomics/api.py`](src/medusa/transcriptomics/api.py):

1. **Optional `lfcSE` preservation without digest regression:** `parse_differential_results` extracts finite positive `lfcSE` values into `rows_by_contrast` only (excluded from `differential_summary`), preserving backward-compatible `analysis_digest` values on all existing analyses.
2. **`POST /biology/transcriptomics/replicate-dispersion`** (`ReplicateDispersionAuditIn`, prefix `TXV-`, function `evaluate_condition_replicate_dispersion`, schema `medusa.transcriptomics.replicate_dispersion_audit.v1`):
   - Supports expression-only analyses (`require_differential=False`) as well as DE-backed analyses, computing within-condition biological-replicate standard deviations on native log2 scales (`log2_normalized`, `vst`, `rlog`) or `log2(x + 1)` across genes passing `min_global_mean` (`>= 5.0`), flagging `elevated_dispersion` when median variance ratio vs. `reference_condition` exceeds `heteroscedastic_variance_ratio_threshold` (`1.5`), and summarizing per-panel dispersion.
3. **`POST /biology/transcriptomics/effect-scaling`** (`EffectScalingAuditIn`, prefix `TXS-`, function `evaluate_cross_arm_effect_scaling`, schema `medusa.transcriptomics.cross_arm_effect_scaling_audit.v1`):
   - Performs through-origin errors-in-variables (York/Deming iterative weighted regression using `(lfcSE_x, lfcSE_y)`) with OLS fallback when `lfcSE` is absent, computing `slope`, `slope_se`, `ci95_lower`/`ci95_upper`, `z_vs_unity`, `cochran_q`, `q_per_df`, `i2_percent`, `lfcse_ratio_y_over_x`, and `median_abs_wald_z` across `all_arms_shared_significant`, `baseline_significant_universe`, leave-one-out exclusion partitions, and GMT panels.
   - Separates `homogeneous_partial_attenuation` (`slope < 0.85`, `z_vs_unity <= -2.0`, `I2 < 50%`), `unit_collinear_1to1` (`0.85 <= slope <= 1.15`, `|z_vs_unity| < 2.0`, `I2 < 50%`), and `heterogeneous_partial_or_bimodal_attenuation` (`slope < 0.85`, `I2 >= 50%`).
4. `GET /biology/transcriptomics` advertises `latest_extension = "4.100.0-RI11"`, `supports_replicate_dispersion_audit = true`, and `supports_cross_arm_effect_scaling_audit = true`.

### 2.2 Joint 11-Parameter + Nuisance Frontier & Competing-Hypothesis Discrimination

Added [`src/medusa/biology/integrated/hypothesis_identifiability.py`](src/medusa/biology/integrated/hypothesis_identifiability.py) and mounted two routes in [`src/medusa/biology/integrated_api.py`](src/medusa/biology/integrated_api.py):

1. **`POST /biology/models/coupled-mqc-mtupr/joint-nuisance-frontier`** (`CoupledJointFrontierIn`, function `evaluate_joint_nuisance_identifiability_frontier`, schema `medusa.biology.coupled_joint_nuisance_frontier.v1`, `analysis_kind = "joint_full_parameter_nuisance_frontier"`):
   - Evaluates the full 11 kinetic parameters from `CoupledParameters` jointly with `(oma1_kd_efficacy_scale, dele1_basal_state_shift)` (13 parameters total) across six progressive experimental budgets (`transcript_only_stress`, `ri10_k2_minimal_stress`, `ri10_k2_plus_basal`, `ri11_k3_proteostasis_plus_basal`, `ri11_k3_translation_plus_basal`, `multilayer_full_plus_basal`), comparing fixed-nuisance vs. joint-nuisance condition numbers, well-conditioned counts (`rel_SE < 0.25`), and nonlinear profile-likelihood transitions.
2. **`POST /biology/models/coupled-mqc-mtupr/hypothesis-discrimination`** (`CoupledHypothesisDiscriminationIn`, function `evaluate_hypothesis_discrimination`, schema `medusa.biology.coupled_hypothesis_discrimination.v1`, `analysis_kind = "competing_hypothesis_bic_discrimination"`):
   - Computes worst-case minimax profile KL non-centrality $\lambda_{ij}$, expected $\Delta\mathrm{BIC} = \lambda_{ij} + (k_j - k_i)\ln n_{\text{obs}}$, theoretical confusion bound, and Monte Carlo TRF-fit BIC confusion matrices across three competing `OMA1`/`DELE1` mechanisms (`H1_partial_oma1_leakage`, `H2_oma1_independent_bypass`, `H3_basal_preshift_attenuation`), flagging `strong_bic_separability_unlocked` when `min_expected_delta_bic >= 6.0` and `mc_accuracy >= 0.9999`.
3. `GET /biology/integrated-models` advertises `latest_extension = "4.100.0-RI11"`, `supports_joint_nuisance_frontier = true`, and `supports_hypothesis_discrimination = true`.

---

## 3. Reproducible `GSE134986` RI11 Empirical Campaign

Command executed (reconstructing `lfcSE` in memory from `data/GSE134986/analysis/historical-strict/*.csv` while keeping `GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip` untouched):

```bash
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 $HOME/.venvs/medusa/bin/python scripts/gse134986/workflow.py heteroscedasticity-hypothesis-audit
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 $HOME/.venvs/medusa/bin/python scripts/gse134986/workflow.py dossier
```

Artifacts produced and registered in [`data/GSE134986/reports/research_dossier.json`](data/GSE134986/reports/research_dossier.json) (`21` hashed artifacts, `status = "research_workflow_partial"`):

- Derived GMT: [`data/GSE134986/reports/ri11_scaling_panels.gmt`](data/GSE134986/reports/ri11_scaling_panels.gmt) (`1,806` bytes, `sha256: "88d93cf0e52081e900e51322e1e184c6f25ead7ec28b6ef82c75bdc3d7486bc6"`): `RI11_CORE_3KD_INTERACTION` (`31`), `RI11_DELE1_HRI_EXCLUDING_OMA1` (`57`), `RI11_CONTROL_OLIGO_SIG_LFC1` (`47`).
- Empirical RI11 report: [`data/GSE134986/reports/empirical_ri11_heteroscedasticity_and_model_selection.json`](data/GSE134986/reports/empirical_ri11_heteroscedasticity_and_model_selection.json) (`171,041` bytes, file `sha256: "4bde8922c560ebad9b69d5bf7396798a2883c701146d2b3148eb6914744581c0"`, `report_sha256: "54ddc2cbb234464481b7a0914f789e67db38409f9b0b8cdb3a8cecd328b49064"`).

---

## 4. Empirical Findings on `GSE134986`

### 4.1 Condition-Wise Heteroscedasticity Audit (`TXV-GSE134986-RI11`)

`audit_digest = "d21c242f1e1bcf3587c3e974f58286a649c7cca5902029f9b179ca2473da6e2c"`, `audit_digest_valid = true`, `dispersion_scale = "native_log2_normalized"`, `expressed_gene_count = 6564` / `15461` (`min_global_mean = 5.0`), reference `CONTROL__UNTREATED` (`median_within_condition_sd = 0.143621`):

| Condition | Replicates (`n`) | Median SD (`log2`) | Variance Ratio vs. Ref | Fraction `> Ref p90` | Flag |
| :--- | :---: | :---: | :---: | :---: | :--- |
| `CONTROL__UNTREATED` | 3 | `0.143621` | `1.0` | `0.100091` | `comparable_to_reference` |
| `OMA1_KD__UNTREATED` | 3 | `0.154759` | `1.161123` | `0.112584` | `comparable_to_reference` |
| `HRI_KD__UNTREATED` | 3 | `0.192585` | `1.798081` | `0.210542` | `elevated_dispersion` |
| `DELE1_KD__UNTREATED` | 3 | `0.260276` | **`3.284214`** | `0.368373` | **`elevated_dispersion`** |
| `CONTROL__OLIGOMYCIN` | 3 | `0.150461` | `1.097525` | `0.106490` | `comparable_to_reference` |
| `OMA1_KD__OLIGOMYCIN` | 3 | `0.142838` | `0.989125` | `0.096283` | `comparable_to_reference` |
| `DELE1_KD__OLIGOMYCIN` | 3 | `0.143818` | `1.002748` | `0.097806` | `comparable_to_reference` |
| `HRI_KD__OLIGOMYCIN` | 3 | `0.146119` | `1.035093` | `0.091865` | `comparable_to_reference` |
| `CONTROL__DOX_0` / `DOX_50` | 2 / 2 | `0.142902` / `0.118763` | `0.990009` / `0.683799` | `0.163772` / `0.103595` | `comparable_to_reference` / `reduced_dispersion_low_df` |

- Within-condition dispersion spikes selectively in **untreated** `DELE1_KD` (`3.2842×` variance ratio) and `HRI_KD` (`1.7981×`), reaching `20.4682×` on `ISR_ATF4_EXTENDED_CANDIDATE` (`6` genes, `median SD = 0.483931`), `7.5634×` on `RI11_CORE_3KD_INTERACTION` (`30` genes), and `0.7790×` on `OXPHOS_NUCLEAR_REFERENCE_SET` (`8` genes) under `DELE1_KD__UNTREATED`, then returns to baseline (`0.989×`–`1.098×`) across all four oligomycin-treated genotypes.
- Independent two-group DESeq2 normalized-counts cross-check reproduces the exact ordering (`untreated_var_ratio_vs_control_untreated`: `CONTROL = 1.0`, `OMA1_KD = 1.2185`, `HRI_KD = 1.7206`, `DELE1_KD = 2.5474`; `untreated_vs_oligomycin_var_ratio` `DELE1_KD = 2.5769`).

### 4.2 `lfcSE` EIV Cross-Arm Effect Scaling (`TXS-GSE134986-RI11`)

`audit_digest = "3076ff65df2cb9ffbe1600265280724ea1d3bf4d08b4fb260763cbde975a6f84"`, `audit_digest_valid = true`, `shared_universe_gene_count = 12809` (`22` `homogeneous_partial_attenuation_findings`, `25` `unit_collinear_1to1_findings`, `0` `heterogeneous_divergence_findings`):

| Partition (`n` genes) | Pair (`y` on `x`) | EIV Slope ± SE | `z` vs. `1.0` | `Q/df` / `I²` | `lfcSE` Ratio / Med `|z|` | Classification |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| `all_arms_shared_significant` (`31`) | `HRI_KD__on__DELE1_KD` | `1.0354 ± 0.0480` | `0.7371` | `0.8033` / `0.0%` | `0.9995` / `(4.8385, 5.5094)` | `unit_collinear_1to1` |
| `all_arms_shared_significant` (`31`) | `OMA1_KD__on__DELE1_KD` | `0.8030 ± 0.0427` | `-4.6108` | `0.6793` / `0.0%` | `1.0151` / `(4.8385, 4.1902)` | `homogeneous_partial_attenuation` |
| `DELE1_KD+HRI_KD_excluding_OMA1_KD` (`57`) | `HRI_KD__on__DELE1_KD` | `0.9438 ± 0.0391` | `-1.4389` | `0.4376` / `0.0%` | `0.9745` / `(4.1714, 4.2350)` | `unit_collinear_1to1` |
| `DELE1_KD+HRI_KD_excluding_OMA1_KD` (`57`) | `OMA1_KD__on__DELE1_KD` | **`0.4950 ± 0.0316`** | **`-15.9599`** | `0.9137` / **`0.0%`** | `0.9846` / `(4.1714, 2.4530)` | **`homogeneous_partial_attenuation`** |
| `DELE1_KD+HRI_KD_excluding_OMA1_KD` (`57`) | `OMA1_KD__on__HRI_KD` | **`0.5202 ± 0.0332`** | **`-14.4622`** | `0.8080` / **`0.0%`** | `1.0103` / `(4.2350, 2.4530)` | **`homogeneous_partial_attenuation`** |
| `panel:RI11_CONTROL_OLIGO_SIG_LFC1` (`47`) | `OMA1_KD__on__DELE1_KD` | `0.6878 ± 0.0419` | `-7.4596` | `0.6703` / `0.0%` | `1.0114` / `(3.3377, 2.8598)` | `homogeneous_partial_attenuation` |
| `panel:ISR_ATF4_RESPONSE_CANDIDATE` (`7`) | `OMA1_KD__on__DELE1_KD` | `0.6276 ± 0.1100` | `-3.3859` | `1.4484` / `30.96%` | `0.9945` / `(2.5494, 2.9923)` | `homogeneous_partial_attenuation` |
| `baseline_significant_universe` (`659`) | `OMA1_KD__on__DELE1_KD` | `0.6527 ± 0.0168` | — | `—` / `29.43%` | — | `homogeneous_partial_attenuation` |

- `lfcSE` magnitudes are symmetric across `OMA1_KD`, `DELE1_KD`, and `HRI_KD` (`lfcse_ratio_y_over_x = 0.9745`–`1.0363`); the `57`-gene `DELE1+HRI` interaction set excluding `OMA1_KD` exhibits `0.0%` Cochran heterogeneity (`I² = 0.0%`) around a uniform `~0.50` `OMA1_KD` slope with reduced Wald `|z|` (`2.4530` vs. `4.1714–4.2350`), ruling out bimodal branch splitting in the interaction log-fold changes.

### 4.3 Joint 11-Parameter Frontier & `H1/H2/H3` Discrimination (`BIO-RI11-GSE134986-FRONTIER`, `BIO-RI11-GSE134986-HYPDISC`)

- **Joint frontier (`BIO-RI11-GSE134986-FRONTIER`, `run_digest: "54c70f88f90830cefc9210c10fe3fdb74c8511fd8adb29055af301a6aa8fd3e3"`, `digest_valid = true`, `linkage_manifest_valid = true`):**
  - `transcript_only_stress` (`72` obs): `cond_joint = 39865.03`, `2 / 11` well-conditioned parameters (`rel_SE < 0.25`).
  - `ri10_k2_minimal_stress` (`144` obs): `cond_joint = 315.28`, `6 / 11` well-conditioned (`blinded = ["stress_to_isr_coupling", "mtupr_activation_rate", "mtupr_deactivation_rate", "translation_activation_rate", "proteostasis_induction_rate"]`); nonlinear profile confirms `proteostasis_induction_rate` (`max_delta_chi2 = 0.161992`) and `translation_activation_rate` (`1.923265`) remain `practically_unidentifiable_flat`.
  - `ri10_k2_plus_basal` (`216` obs): `cond_joint = 268.52`, `8 / 11` well-conditioned.
  - **`ri11_k3_proteostasis_plus_basal` (`288` obs):** **`cond_joint = 33.51`** (**`9.41×` condition-number improvement vs. `ri10_k2_minimal_stress`**), **`10 / 11` well-conditioned jointly with both nuisances** (`nuisance rel_SE`: `dele1_basal_state_shift = 0.0207`, `oma1_kd_efficacy_scale = 0.0564`; only `mtupr_deactivation_rate` remains blinded), and `4 / 4` profiled targets (`energy_damage_sensitivity`, `proteostasis_induction_rate` [`max_delta_chi2 = 26.893629`, rel CI95 `0.295195`], `stress_to_isr_coupling`, `translation_activation_rate` [`19.710954`, rel CI95 `0.422260`]) transition to `practically_identifiable_bounded`.
  - `ri11_k3_translation_plus_basal` (`252` obs) reaches only `9 / 11` (`cond_joint = 270.54`).

- **Hypothesis discrimination (`BIO-RI11-GSE134986-HYPDISC`, `run_digest: "9d7c37e5b1f7e4d036739413c304ab374e098d671b42ac01c8fa9600bc2283cb"`, `digest_valid = true`, `linkage_manifest_valid = true`):**
  - `transcript_only_stress` (`72` obs): `min_pairwise_noncentrality = 5.064`, `min_expected_delta_bic = 2.620`, `strong_bic_separability_unlocked = false`.
  - `ri10_k2_minimal_stress` (`144` obs): `min_pairwise_noncentrality = 5.733` (`H1` vs. `H2`), `min_expected_delta_bic = 3.233`, `mc_accuracy = 0.8333` (`H2` misclassified once as `H1`), `strong_bic_separability_unlocked = false`.
  - `ri10_k2_plus_basal` (`216` obs): `min_expected_delta_bic = 9.867`, `mc_accuracy = 0.8333`, `strong_bic_separability_unlocked = false`.
  - **`ri11_k3_proteostasis_plus_basal` (`288` obs):** `min_pairwise_noncentrality = 7.872`, `min_expected_delta_bic = 9.662`, `max_theoretical_pairwise_confusion_error = 0.0803`, **`mc_accuracy = 1.0`** (`6 / 6` exact confusion diagonal across seeds `7, 19`), `mc_median_delta_bic_margin = 17.046`, **`strong_bic_separability_unlocked = true`**.

