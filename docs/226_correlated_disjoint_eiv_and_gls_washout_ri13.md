# Doc 226 — V4.102.0-RI13: Correlated Shared-Control & Disjoint York EIV, Compact Washout Pareto Frontier, and Heteroscedastic GLS Reallocation

**Release:** `4.102.0-RI13` (`ATTENUATION_ENGINE_VERSION = "0.7.0-ri13"`)
**Schema Compatibility:** Non-breaking (Alembic head unchanged at `0043_transcriptomics_attenuation_audits`)
**Frozen Immutability Preserved:**
- [src/medusa/biology/integrated/coupled.py](src/medusa/biology/integrated/coupled.py) untouched
- [src/medusa/biology/integrated/__init__.py](src/medusa/biology/integrated/__init__.py) untouched
- `data/GSE134986/analysis/historical-strict/*` untouched
- [data/GSE134986/api_bundles/GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip](data/GSE134986/api_bundles/GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip) untouched (`sha256 = 1c17d8b952f4afdf01ed11b441998a0968a12d897ea8870cb31dd5ca064747cc`)

---

## 1. Scientific Motivation (Closing RI12's Analytical & Design Gaps)

`V4.101.0-RI12` uncovered three statistical and experimental-design subtleties requiring explicit mathematical treatment:

1. **Shared-control error correlation masking $I^2$ in interaction EIV:** Comparing factorial interactions $\Delta\Delta_X = (\mathrm{KD}_X^{\text{oligo}} - \mathrm{KD}_X^{\text{unt}}) - (\mathrm{Ctrl}^{\text{oligo}} - \mathrm{Ctrl}^{\text{unt}})$ against $\Delta\Delta_Y$ shares the common control baseline error term, inducing positive gene-wise error correlation ($r_i > 0$). Treating errors as independent ($r_i = 0$) inflates weighted residuals' denominator $(\sigma_{y,i}^2 + \beta^2 \sigma_{x,i}^2)$ relative to $(\sigma_{y,i}^2 + \beta^2 \sigma_{x,i}^2 - 2\beta r_i \sigma_{x,i} \sigma_{y,i})$, artificially suppressing Cochran $Q$ and masking true pathway heterogeneity down to $I^2 = 0\%$ even when biological discordance is substantial.
2. **Independence & QC validation on disjoint two-group contrasts + full DESeq2 LOSO sensitivity:** Removing shared-control covariance via sample-disjoint perturbed-stress vs. control-stress contrasts (`shared_sample_overlap = 0`) and running full `DESeq2 1.20.0` 22-sample LOSO refits (excluding `GSM3983157` and `GSM3983162`) tests whether the constitutive offset and variance spikes are genuine baseline phenotypes or Salmon/FastQC library failures.
3. **Minimal assay/budget Pareto optimality and heteroscedastic GLS allocation:** Establishing the minimum assay subset and scalar observation budget needed to identify all `11/11` coupled parameters alongside nuisance terms with strong `H1/H2/H3` discrimination, and quantifying naive OLS SE underestimation vs. Huber-White sandwich SE and GLS Cramér-Rao lower bound (CRLB) alongside equal-budget minimax-KL replicate reallocation under empirical arm heteroscedasticity.

---

## 2. Transcriptomics Extensions (`0.7.0-ri13`)

Implemented in [src/medusa/transcriptomics/attenuation.py](src/medusa/transcriptomics/attenuation.py) and exposed in [src/medusa/transcriptomics/api.py](src/medusa/transcriptomics/api.py):

### 2.1 Exact Correlated-Error York (2004) IRLS (`_york_origin_fit`, `_york_affine_fit`)
- Extended both `_york_origin_fit` and `_york_affine_fit` with optional gene-wise error correlation $r \in (-1, 1)$ using the exact correlated York (2004) weights $W_i = \omega_{x,i} \omega_{y,i} / (\omega_{x,i} + b^2 \omega_{y,i} - 2 b r_i \alpha_i)$, $\alpha_i = \sqrt{\omega_{x,i}\omega_{y,i}}$, ensuring reciprocal symmetry ($\hat\beta_{Y|X}\hat\beta_{X|Y} = 1$, $\hat\alpha_{X|Y} + \hat\alpha_{Y|X}/\hat\beta_{Y|X} = 0$).

### 2.2 `POST /biology/transcriptomics/correlated-disjoint-scaling` (`TXD-`, `evaluate_correlated_disjoint_eiv_audit`)
- **Schema:** `medusa.transcriptomics.correlated_disjoint_scaling_audit.v1`.
- Computes three nested interaction EIV models per orthogonal stratum and arm pair: `uncorrelated_eiv`, `correlated_shared_control_eiv` ($r_i = \mathrm{clip}(\mathrm{SE}_{\text{ctrl},i}^2 / (\mathrm{SE}_{x,i}\mathrm{SE}_{y,i}), 0, 0.95)$), and `correlated_heteroscedastic_eiv` scaled by expression-matrix condition dispersion multipliers.
- Evaluates sample-disjoint perturbed-vs-baseline contrasts (`shared_sample_overlap = 0`) and full vs. LOSO dispersion leverage (`_evaluate_loso_matrix_sensitivity`).

---

## 3. Compact Washout Pareto Frontier & Heteroscedastic GLS Reallocation

Implemented in [src/medusa/biology/integrated/heteroscedastic_washout_design.py](src/medusa/biology/integrated/heteroscedastic_washout_design.py) and exposed in [src/medusa/biology/integrated_api.py](src/medusa/biology/integrated_api.py):

### 3.1 `POST /biology/models/coupled-mqc-mtupr/compact-washout-pareto` (`evaluate_compact_washout_pareto_frontier`)
- **Schema:** `medusa.biology.coupled_compact_washout_pareto.v1` (`analysis_kind = "compact_washout_assay_and_budget_pareto"`).
- Scans all $\sum_{k=1}^4 \binom{4}{k} = 15$ candidate assay subsets (identifying unique minimal $k \le 3$ subset achieving `11/11` joint identifiability alongside nuisances) and evaluates budget Pareto optimality across sustained (`288` obs) and compact pulse+washout schedules (`96` to `288` obs).

### 3.2 `POST /biology/models/coupled-mqc-mtupr/heteroscedastic-gls-reallocation` (`evaluate_heteroscedastic_gls_reallocation`)
- **Schema:** `medusa.biology.coupled_heteroscedastic_washout_gls.v1` (`analysis_kind = "heteroscedastic_gls_vs_ols_and_minimax_kl_allocation"`).
- Compares four allocation/estimator regimes on the compact `192`-observation washout protocol under empirical arm variance ratios (`baseline_stress = 1.0`, `OMA1_KD_probe`, `DELE1_KD_probe`, `HRI_KD_probe`):
  1. `homoscedastic_uniform_192`
  2. `heteroscedastic_uniform_ols_vs_gls_192` (naive OLS vs. Huber-White sandwich vs. GLS CRLB)
  3. `heteroscedastic_neyman_gls_192` ($w_a \propto \sqrt{v_a}$)
  4. `heteroscedastic_minimax_kl_gls_192` (constrained optimizer maximizing $\min_{i \neq j} \lambda_{ij}$ at equal total replicate budget $\sum_a w_a = 4.0$, subject to `min_arm_replicate_fraction`).

---

## 4. Empirical & Mechanistic Results on `GSE134986` (`historical-strict`)

Generated via `scripts/gse134986/workflow.py correlated-gls-washout-audit` and `dossier`:
- Report: [data/GSE134986/reports/empirical_ri13_correlated_eiv_and_gls_washout.json](data/GSE134986/reports/empirical_ri13_correlated_eiv_and_gls_washout.json) (`512,283` bytes, `sha256 = 5f3f1dea75a467e6517c3963b3f2997d20a5ac85f7214712ab6dbcf16eea9e22`, `report_sha256 = 9f12158c65df365274d2bc59506da5275c9aa8bdba32d3429e143d3fc8d14b95`)
- Orthogonal GMT: [data/GSE134986/reports/ri13_orthogonal_strata_panels.gmt](data/GSE134986/reports/ri13_orthogonal_strata_panels.gmt) (`9,132` bytes, `sha256 = 543ff7006402c6bff8afba93106d26d32da2968bdf5a3fad77c31116ba3c8410`)
- 22-Sample `DESeq2 1.20.0` LOSO CSVs: [data/GSE134986/analysis/loso-outlier-check/](data/GSE134986/analysis/loso-outlier-check)

### 4.1 Correlated EIV Unmasking & Sample-Disjoint Confirmation
- Across all strata and panels, **`32`** interaction pairs have heterogeneity $I^2$ unmasked once shared-control correlation ($r_{\text{median}} \approx 0.45\text{–}0.48$) is modeled (with reciprocal symmetry $\hat\beta_{Y|X}\hat\beta_{X|Y} = 1.000000$, $\hat\alpha_{X|Y} + \hat\alpha_{Y|X}/\hat\beta_{Y|X} = 0.0$):
  - `baseline_all_significant` (`659` genes), `DELE1_KD__on__HRI_KD` ($r_{\text{median}} = 0.4653$): uncorrelated $I^2 = \mathbf{0.0\%}$ $\rightarrow$ correlated $I^2 = \mathbf{32.56\%}$ (`slope = 1.0664`, `intercept = -0.0376`, $z_\alpha = -5.6192$).
  - `baseline_all_significant`, `DELE1_KD__on__OMA1_KD` ($r_{\text{median}} = 0.4616$): uncorrelated $I^2 = \mathbf{11.36\%}$ $\rightarrow$ correlated $I^2 = \mathbf{47.70\%}$ (heteroscedastic-adjusted $I^2 = \mathbf{49.78\%}$).
  - `baseline_stress_induced_up` (`268` genes), `DELE1_KD__on__OMA1_KD` ($r_{\text{median}} = 0.4521$): uncorrelated $I^2 = \mathbf{0.0\%}$ $\rightarrow$ correlated $I^2 = \mathbf{35.77\%}$ (heteroscedastic $I^2 = \mathbf{42.56\%}$).
  - `baseline_stress_repressed_down` (`391` genes), `DELE1_KD__on__HRI_KD` ($r_{\text{median}} = 0.4726$): uncorrelated $I^2 = \mathbf{0.0\%}$ $\rightarrow$ correlated $I^2 = \mathbf{31.77\%}$.
- **Sample-disjoint perturbed-vs-baseline pairs (`shared_sample_overlap = 0`):** **`10`** arm $\times$ stratum blocks confirm `complete_stress_block_with_constitutive_offset` and **`7`** confirm `complete_stress_block_homogeneous`. On `baseline_all_significant` (`659` genes): `DELE1_KD` (`slope = 0.1895`, `intercept = -0.0646`, $z_\alpha = -9.2458$, $I^2 = 46.24\%$) and `HRI_KD` (`slope = 0.1795`, `intercept = -0.0298`, $z_\alpha = -6.0199$, $I^2 = 46.56\%$) show complete stress block with constitutive shift, whereas `OMA1_KD` retains `partial_stress_attenuation_disjoint` (`slope = 0.3014`, `intercept = +0.0332`, $z_\alpha = +7.9274$, $I^2 = 19.80\%$).

### 4.2 Salmon/FastQC Technical QC & 22-Sample DESeq2 1.20.0 LOSO Cross-Check
- Cohort medians across all `28` FASTQ/Salmon runs: **`51.2509%`** Salmon mapped, **`20.3841%`** FastQC duplicates.
- Leverage drivers pass technical QC cleanly: `GSM3983157` (`DELE1_KD_untreated_3`, `SRR9850540`: `4,649,335` reads, `51.7842%` mapped, `18.8329%` duplicates, `38.0%` GC) and `GSM3983162` (`HRI_KD_untreated_2`, `SRR9850545`: `4,349,089` reads, `50.9782%` mapped, `28.7846%` duplicates, `40.0%` GC) rule out failed library alignment/sequencing as the cause of baseline dispersion spikes (`3.2842x` in `DELE1_KD__UNTREATED`, `-78.35%` to `0.7109x` on LOSO; `1.7981x` in `HRI_KD__UNTREATED`, `-66.25%` to `0.6069x` on LOSO).
- On the 22-sample `DESeq2 1.20.0` LOSO refit, `OMA1_KD` median `lfcSE` drops **`11.14%`** (`0.212592 -> 0.188902`) on `baseline_stress_induced_up` (`269` genes) and **`16.84%`** (`0.158085 -> 0.131459`) on `baseline_stress_repressed_down` (`394` genes), while `baseline_stress_repressed_down` retains its negative affine offset (`intercept = -0.865136`, $z_\alpha = -9.6847$, correlated $I^2 = 42.93\%$).

### 4.3 Compact Washout Pareto & Heteroscedastic GLS Reallocation (`noise_sd = 0.015`, `k = 3`)
- **Minimal $k \le 3$ Assay Subset:** Unique triplet achieving `11/11` joint+nuisance identifiability is `["bioenergetics_ocr_atp", "proteostasis_chaperone_burden", "mitochondrial_damage_mitophagy"]` (`cond = 18.43`, `max_rel_se = 0.1758`), matching 4-assay identifiability (`cond = 18.42`, `max_rel_se = 0.1742`).
- **Pareto Frontier across Observation Budgets:**
  - `sustained_k3_ri11_288` (`288` obs): `11/11`, `min_kl = 12.127`, `min_expected_delta_bic = 17.790` — **Pareto-dominated** (`pareto_optimal = False`) by equal-budget `washout_k3_full_288` (`min_kl = 14.020`, `min_expected_delta_bic = 19.683`, `pareto_optimal = True`).
  - `washout_k3_compact_192` (`2` doses `[0.0, 0.8]` $\times$ `3` times `[1.5, 6.0, 14.0]`, **`-33.33%` budget**): **minimal `11/11` + `strong_discrimination_unlocked = True` Pareto schedule** (`cond = 18.24`, `max_rel_se = 0.2145`, `isr_deactivation_rate rel_SE = 0.1146`, `min_kl = 9.399`, `min_expected_delta_bic = 14.657`).
  - `washout_k3_twopoint_128` (`-55.56%` budget, `min_kl = 5.232`, `strong = False`) and `washout_k3_single_dose_96` (`-66.67%` budget, minimal `11/11` Fisher schedule, `cond = 25.98`, `min_kl = 4.221`, `strong = False`) lie cleanly on the Pareto trade-off curve.
- **Heteroscedastic GLS & Minimax-KL Allocation on `192`-obs Protocol (`DELE1_KD = 3.2842x`, `HRI_KD = 1.7981x`, `OMA1_KD = 1.1611x`, `ctrl = 1.0x`):**
  - **Naive OLS SE underestimation:** up to **`75.43%`** on `dele1_basal_state_shift` (`naive_ols_ref = 0.0316` vs. `sandwich = 0.0554`) and `57.98%` on `isr_deactivation_rate` (`0.1146` vs. `0.1810`), with mean SE inflation factor `1.3526x` across the `11` kinetics.
  - **GLS CRLB precision gain vs. sandwich OLS:** up to **`12.32%`** SE reduction under uniform allocation (up to **`25.64%`** under minimax allocation).
  - **Neyman paradox vs. Minimax-KL reallocation:** Naive variance-proportional Neyman weights (`{DELE1_KD_probe: 1.3858, HRI_KD_probe: 1.0254, OMA1_KD_probe: 0.8240, baseline_stress: 0.7647}`) *reduce* $\min\text{KL}$ from `6.800` (uniform heteroscedastic) down to **`6.076`**. Constrained Minimax-KL optimization (`{OMA1_KD_probe: 1.6507, HRI_KD_probe: 0.9875, baseline_stress: 0.7999, DELE1_KD_probe: 0.5619}`) increases $\min\text{KL}$ to **`9.568`** (**`+40.71%`** over uniform, **`+57.47%`** over Neyman) while preserving **`11/11` joint Fisher identifiability** (`cond_joint = 19.47`).

---

## 5. Scientific Boundaries & Guardrails

All transcriptomics and integrated-model RI13 endpoints enforce:
- `calibration_gate.status = "blocked"` and `eligible_for_parameter_calibration = False`
- `statistics_computed_by_medusa = False`
- `parameter_calibration_performed = False`
- `mechanistic_validation_claimed = False`
- `clinical_use_authorized = False`
- `simulated_outputs_are_not_measurements = True` on all synthetic experimental-design outputs

