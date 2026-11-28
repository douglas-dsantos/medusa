# MEDUSA V4.99.0-RI10: Minimal Wet-Lab Assay Budget, Perturbation Mode Discriminability, and Basal-vs-Stress Epistasis Decomposition (`GSE134986`)

## 1. Scientific Scope & Guardrails

`V4.99.0-RI10` extends `MEDUSA_RI4` (`4.98.0-RI9`) without introducing an Alembic schema migration (`0043_transcriptomics_attenuation_audits` remains head) and without altering [`src/medusa/biology/integrated/coupled.py`](src/medusa/biology/integrated/coupled.py) or [`src/medusa/biology/integrated/__init__.py`](src/medusa/biology/integrated/__init__.py) (`MEDUSA-BIO-MQC-MTUPR-ISR-1.0.0` code digest compatibility preserved). All outputs obey MEDUSA's research and clinical guardrails:

- `calibration_gate.status = "blocked"` / `eligible_for_parameter_calibration = false`
- `statistics_computed_by_medusa = false` (MEDUSA imports external DESeq2 contrasts and computes descriptive set/rank/sign summaries only)
- `parameter_calibration_performed = false`
- `mechanistic_validation_claimed = false`
- `clinical_use_authorized = false`
- `simulated_outputs_are_not_measurements = true`
- `GSE134986` supplementary published tables remain blocked by upstream PMC Proof-of-Work (`supplementary_tables_acquired_and_hash_verified = false`).

---

## 2. Architecture & API Extensions (`4.99.0-RI10`)

### 2.1 Mechanistic Experimental Budget & Perturbation Mode Discriminability

Added [`src/medusa/biology/integrated/epistasis_design.py`](src/medusa/biology/integrated/epistasis_design.py) and mounted two append-only endpoints in [`src/medusa/biology/integrated_api.py`](src/medusa/biology/integrated_api.py):

1. `POST /biology/models/coupled-mqc-mtupr/minimal-assay-budget` (`evaluate_minimal_assay_budget`, schema `medusa.biology.coupled_minimal_assay_budget.v1`, `analysis_kind = "minimal_assay_budget_optimization"`):
   - Screens `k = 0` (`transcript_proxies_only`), all `k = 1` single-assay additions, and `k = 2` assay pairs across linearized Fisher Information Matrix (FIM) rank/conditioning and nonlinear profile likelihoods over multi-dose `(0.25, 0.80)` × early-kinetic schedules `(0.15, 1.0)`, `(0.15, 0.50, 1.0)`, and `(0.05, 0.15, 0.35, 0.70, 1.0)`.
   - Quantifies the **formal FIM rank vs. practical identifiability gap**: `k = 1` singletons can attain full linearized FIM rank (`nullspace_dimension = 0`) while still failing nonlinear profile-likelihood boundedness (`all_targets_bounded = false`).
   - Identifies the smallest atomic assay subset and sparsest timepoint grid reaching `4 / 4` `practically_identifiable_bounded` target parameters (`energy_damage_sensitivity`, `damage_rate`, `stress_to_isr_coupling`, `mitophagy_activation_rate`).
2. `POST /biology/models/coupled-mqc-mtupr/perturbation-mode-discriminability` (`evaluate_perturbation_mode_discriminability`, schema `medusa.biology.coupled_perturbation_mode_discrimination.v1`, `analysis_kind = "perturbation_mode_discriminability_audit"`):
   - Computes pairwise $L_2$ distance, RMS difference, cosine distance, and signal-to-noise ratio ($\mathrm{SNR} = \|\Delta y\|_2 / \sigma_{\text{noise}}$ vs. threshold `3.0`) among five synthetic mechanistic regimes (`oma1_kd_probe`, `dele1_kd_stress_only_probe`, `dele1_kd_basal_preshifted_probe`, `hri_kd_probe`, `mtupr_selective_attenuation`) across three observation layers (`transcript_proxies_only`, `minimal_mito_bio_budget`, `multilayer_bioenergetic_proteostasis`).
3. `GET /biology/integrated-models` now advertises `latest_extension = "4.99.0-RI10"`, `supports_minimal_assay_budget = true`, and `supports_perturbation_mode_discriminability = true`.

### 2.2 Basal-vs-Stress Factorial Decomposition & Multi-Arm Epistasis Penetrance

Extended [`src/medusa/transcriptomics/attenuation.py`](src/medusa/transcriptomics/attenuation.py) (`ATTENUATION_ENGINE_VERSION = "0.4.0-ri10"`) and [`src/medusa/transcriptomics/api.py`](src/medusa/transcriptomics/api.py):

1. Single-arm basal stratification (`basal_perturbation_contrast_id` on `POST /biology/transcriptomics/audits`, prefix `TXA-`, helper `_classify_basal_stress_stratum`):
   - Separates each gene into `pure_stress_attenuation`, `basal_knockdown_pre_shifted_with_baseline_and_interaction`, `basal_knockdown_pre_shifted_interaction_without_baseline`, `de_novo_stress_sensitized`, `stress_response_only_no_interaction`, `basal_shift_only_no_interaction`, or `non_significant_across_contrasts`.
2. Multi-arm epistasis decomposition (`POST /biology/transcriptomics/epistasis-decomposition`, prefix `TXE-`, stored immutably in `transcriptomics_interpretive_audits`, `evaluate_multi_arm_epistasis_decomposition`, schema `medusa.transcriptomics.multi_arm_epistasis_decomposition.v1`):
   - Partitions the union of interaction-significant genes across 2–6 perturbation arms (`OMA1_KD`, `DELE1_KD`, `HRI_KD`), tracks per-arm basal pre-shifts and DOX confounder overlaps, and quantifies missing-arm **sub-threshold quantitative penetrance** (`_summarize_missing_arm_penetrance`: consensus sign match, two-sided exact binomial sign test, Spearman rank correlation, and sub-threshold cutoff `padj <= subthreshold_padj_cutoff`).
3. `GET /biology/transcriptomics` now advertises `latest_extension = "4.99.0-RI10"`, `supports_basal_perturbation_decomposition = true`, and `supports_epistasis_decomposition = true`.

---

## 3. Reproducible `GSE134986` RI10 Empirical Campaign

Reproducing the full `GSE134986` RI10 audit (without mutating the frozen RI5 bundle `data/GSE134986/api_bundles/GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip`, SHA-256 `1c17d8b952f4afdf01ed11b441998a0968a12d897ea8870cb31dd5ca064747cc`, using opt-in `FACTORIAL_BASELINE_SPECS` augmentation in memory):

```bash
python scripts/gse134986/workflow.py --workdir data/GSE134986 epistasis-budget-audit
python scripts/gse134986/workflow.py --workdir data/GSE134986 dossier
```

Artifacts produced (`research_dossier.json` updated to `19` hashed artifacts, `status: "research_workflow_partial"`):

- Derived RI10 basal/epistasis GMT: [`data/GSE134986/reports/ri10_basal_stress_panels.gmt`](data/GSE134986/reports/ri10_basal_stress_panels.gmt) (`6,054` bytes, `sha256: "e10a34e88312255ac784ce2bdc3baedfb1e6721b520bd0ec354453acfc4133e6"`)
- Empirical RI10 report: [`data/GSE134986/reports/empirical_ri10_basal_epistasis_and_budget.json`](data/GSE134986/reports/empirical_ri10_basal_epistasis_and_budget.json) (`117,911` bytes, file `sha256: "d36133a06c56cf1669508b257c4e163278a940d5cd2efa80d23cc306c26587d7"`, `report_sha256: "d00d35a3b2e69b021f8bd8b34b66060211c974d8dd15e376f18d955e245881a2"`)
- Isolated SQLite store: `data/GSE134986/api_ingest/medusa_ri10_epistasis.sqlite` (`analysis_id: "TX-GSE134986-RI10-BASAL-HISTORICAL_STRICT"`)

---

## 4. Empirical Findings on `GSE134986`

### 4.1 Minimal-Budget Wet-Lab Search & Formal FIM Rank vs. Practical Gap (`BIO-GSE134986-RI10-MIN-BUDGET`)

`run_digest: "963637e1c988a7ec0a7a401bd1974baf16f21b31a923243c9f884e116bb77018"`, `digest_valid = true`, `linkage_manifest_valid = true` (`noise_sd = 0.015`, `relative_span = 0.65`, `grid_points = 7`):

| Subset (`stress = [0.25, 0.80]`) | Observables (`k` assays) | Scalar Obs | FIM Rank / Cond. Number | Practically Bounded (`4`) | Unbounded Target Parameters |
| :--- | :---: | :---: | :---: | :---: | :--- |
| `k0_base_layer` | 3 (`0`) | 120 | `nullspace > 0` / `1327.85` | `1 / 4` | `energy_damage_sensitivity`, `damage_rate`, `mitophagy_activation_rate` |
| `k1_mitochondrial_damage_mitophagy` | 5 (`1`) | 200 | `4 / 4` / `130.91` | `3 / 4` | `energy_damage_sensitivity` |
| `k1_bioenergetics_ocr_atp` | 4 (`1`) | 160 | `4 / 4` / `147.40` | `3 / 4` | `mitophagy_activation_rate` |
| `k1_proteostasis_chaperone_burden` | 5 (`1`) | 200 | `4 / 4` / `1357.04` | `1 / 4` | `energy_damage_sensitivity`, `damage_rate`, `mitophagy_activation_rate` |
| `k1_translation_eif2a_attenuation` | 4 (`1`) | 160 | `4 / 4` / `1564.43` | `1 / 4` | `energy_damage_sensitivity`, `damage_rate`, `mitophagy_activation_rate` |
| `k2_bioenergetics_ocr_atp+mitochondrial_damage_mitophagy` | 6 (`2`) | 240 (`5` tp) | `4 / 4` / **`5.1617`** | **`4 / 4`** | None (`mean_relative_ci95_width = 0.196805`) |

- **Formal rank insufficiency proved:** `4 / 4` `k = 1` singletons satisfy full linearized FIM rank, yet `0 / 4` achieve full nonlinear practical boundedness (`formal_fim_rank_insufficient_for_practical_bounds = true`).
- **Temporal sparsification on the minimal `k = 2` pair (`bioenergetics_ocr_atp` + `mitochondrial_damage_mitophagy`):**
  - `[0.15, 1.0]` (`96` scalar obs): `3 / 4` bounded (`stress_to_isr_coupling` stays `one_sided_bounded`, `max_delta_chi2 = 12.256945`).
  - **`[0.15, 0.50, 1.0]` (`144` scalar obs):** **`4 / 4` `practically_identifiable_bounded`** (`stress_to_isr_coupling` `max_delta_chi2 = 18.058745`, relative 95% CI width `0.525385`; `damage_rate` `0.073415`; `energy_damage_sensitivity` `0.175789`; `mitophagy_activation_rate` `0.044718`; overall `mean_relative_ci95_width = 0.204827`), reducing wet-lab scalar observation count by **60.0%** (**2.5× compression**) compared to the `360`-observation full multilayer schedule (`mean_relative_ci95_width = 0.146195`).

### 4.2 Forward Perturbation Mode Discriminability (`BIO-GSE134986-RI10-MODE-DISC`)

`run_digest: "dd2c814ace8b3898b3c46d8a25dea8e5427d97c7a8676bdaa622dfcea5523d3d"`, `digest_valid = true`, `linkage_manifest_valid = true` (`stress = [0.25, 0.80]`, `fractions = [0.15, 0.50, 1.0]`, `noise_sd = 0.015`, SNR threshold `3.0`):

- **`oma1_kd_probe` vs. `dele1_kd_stress_only_probe`** remains `noise_limited_or_weakly_separable` across all observation layers (`SNR = 1.7217` in `transcript_proxies_only` [`18` obs] -> `1.8589` in `minimal_mito_bio_budget` [`36` obs] -> `1.9258` in `multilayer_bioenergetic_proteostasis` [`54` obs]), demonstrating why terminal transcript/proteostasis readouts alone cannot reliably resolve quantitative upstream attenuation differences within the linear OMA1-DELE1 relay.
- **`dele1_kd_stress_only_probe` vs. `hri_kd_probe`** clears noise floor (`SNR = 4.5037` -> `4.8625` -> `5.0959`).
- **Distinguishing unstressed basal pre-shifts (`dele1_kd_basal_preshifted_probe`) from pure stress-relay attenuation:**
  - `vs. dele1_kd_stress_only_probe`: `SNR` jumps from `18.8590` (`transcript_proxies_only`) to `31.7300` (`minimal_mito_bio_budget`, `1.6825×`) and `36.0906` (`multilayer`, `1.9137×`).
  - `vs. oma1_kd_probe`: `18.6097` -> `31.9219` (`1.7153×`) -> `36.3409` (`1.9528×`).
  - `vs. hri_kd_probe`: `17.9057` -> `30.2797` (`1.6911×`) -> `35.1625` (`1.9638×`).

### 4.3 Basal Knockdown Remodeling & Multi-Arm Epistasis Decomposition (`TXA-GSE134986-*-RI10`, `TXE-GSE134986-RI10-3KD-EPISTASIS`)

Across the common universe of `11,498` genes (`baseline_significant_in_universe = 661`, `union_interaction_significant_count = 326`; all four audits `audit_digest_valid = true`, `epistasis_decomposition` `audit_digest = "7c3998805dec203e168fb235498a3f254db038f1c85a693da058dbb98b64436f"`):

- **Single-arm basal remodeling (`factorial_baseline_*_KD_vs_control`):**
  - `DELE1_KD` (`TXA-GSE134986-DELE1_KD-RI10`, shared universe `12,967` genes) alters **`95`** genes at unstressed baseline (`27` of `275` interaction-significant genes = `9.82%`, including `19` `basal_knockdown_pre_shifted_interaction_without_baseline` and `8` `basal_knockdown_pre_shifted_with_baseline_and_interaction`), alongside `85` `de_novo_stress_sensitized` and `163` `pure_stress_attenuation` (`TXE` 3-arm universe `11,498`: `162` pure stress attenuation, `84` de novo stress-sensitized).
  - By contrast, `HRI_KD` (`TXA-GSE134986-HRI_KD-RI10`) alters only `6` genes basally (`4` in the 3-arm universe; `3` overlapping interaction) and `OMA1_KD` (`TXA-GSE134986-OMA1_KD-RI10`) alters only `6` genes basally (`2` overlapping interaction).
  - `4` genes of the `31`-gene `OMA1_KD + DELE1_KD + HRI_KD` interaction core are already basally shifted at `FDR <= 0.05` (`CORE_BASAL_SHIFTED_ANY_KD`: `DNAJA1`, `HSPA8`, `PSAT1`, `SLC7A11`; `DELE1_KD` basal = `3`, `OMA1_KD` basal = `1`, `HRI_KD` basal = `0`), while `ISR_ATF4_RESPONSE_CANDIDATE` shows mean untreated `DELE1_KD` `log2FC = -0.480899`.

- **Combinatorial interaction partitions & missing-arm quantitative penetrance (`subthreshold_padj_cutoff = 0.20`):**

| Partition (`TXE-GSE134986-RI10-3KD-EPISTASIS`) | Genes | Baseline Stress Sig. | DOX Sig. / Indep. | Missing Arm | Same-Sign Concordance | Subthreshold (`padj <= 0.20` Same-Sign) | Exact Binomial $p$ / Spearman $\rho$ | Penetrance Classification |
| :--- | :---: | :---: | :---: | :--- | :---: | :---: | :---: | :--- |
| `OMA1_KD+DELE1_KD+HRI_KD` | 31 | 30 | `8` / `23` | — | — | — | — | Complete 3-KD core |
| `DELE1_KD+HRI_KD` | 56 | 48 | `6` / `50` | `OMA1_KD` | **`55 / 56` (`98.21%`)** | `18` | `p = 0.0`, $\rho = 0.8872$ ($8.74\times 10^{-20}$) | `predominantly_quantitative_subthreshold_penetrance` |
| `OMA1_KD+HRI_KD` | 11 | 11 | `0` / `11` | `DELE1_KD` | **`11 / 11` (`100.0%`)** | `5` | `p = 9.77\times 10^{-4}$, $\rho = 0.7273$ | `predominantly_quantitative_subthreshold_penetrance` |
| `OMA1_KD+DELE1_KD` | 5 | 5 | `0` / `5` | `HRI_KD` | `5 / 5` (`100.0%`) | `3` | `p = 0.0625`, $\rho = 1.0000$ | `arm_selective_or_qualitatively_divergent` ($n=5$) |
| `DELE1_KD` only | 181 | 87 | `0` / `181` | `OMA1_KD` / `HRI_KD` | `156 / 181` (`86.19%`) / `176 / 181` (`97.24%`) | `9` / `22` | `p = 0.0` / `0.0`, $\rho = 0.7422$ / `0.8508` | Both `predominantly_quantitative_subthreshold_penetrance` |
| `HRI_KD` only | 24 | 19 | `2` / `22` | `OMA1_KD` / `DELE1_KD` | `24 / 24` (`100%`) / `24 / 24` (`100%`) | `9` / `9` | `1.19\times 10^{-7}$, $\rho = 0.9574$ / `0.9478` | Both `predominantly_quantitative_subthreshold_penetrance` |
| `OMA1_KD` only | 18 | 17 | `0` / `18` | `DELE1_KD` / `HRI_KD` | `15 / 18` (`83.33%`) / `18 / 18` (`100%`) | `5` / `5` | `7.54\times 10^{-3}$ / `7.63\times 10^{-6}` | `partially_concordant_...` (`DELE1_KD`) / `predominantly_quantitative_...` (`HRI_KD`) |

ORA enrichment (`enrichment_report` across all `11` contrasts in `derived_ri10_ora_enrichment`) confirms that `DELE1_HRI_NON_OMA1_OVERLAP` (`56` tested genes in universe) is strongly enriched in `control_oligomycin_vs_untreated` (`47 / 56`, `padj_bh = 4.92e-56`) and `factorial_interaction_DELE1_KD` / `HRI_KD` (`56 / 56`), while `DELE1_DE_NOVO_STRESS_SENSITIZED` (`83` tested genes) shows `0 / 83` hits in `control_oligomycin_vs_untreated` and `control_dox50_vs_dox0` (`padj_bh = 1.0`) yet `83 / 83` in `factorial_interaction_DELE1_KD` (`padj_bh = 4.96e-153`).

---

## 5. Remaining Gaps After RI10

1. **Quantitative attenuation dominates apparent single/double-KD exclusivity:** Almost every apparent `DELE1_KD+HRI_KD`, `DELE1_KD`-only, or `HRI_KD`-only interaction subset in `GSE134986` shows `86%`–`100%` same-sign concordance and strong Spearman rank correlation ($\rho = 0.70$–`0.96`) in the absent arms (`mean |LFC| = 0.4500` vs. `0.8022` in `OMA1_KD` vs. `DELE1_KD+HRI_KD`), indicating lower effect-size power / partial knockdown penetrance rather than qualitative pathway branching.
2. **Untreated `DELE1_KD` baseline remodeling + indistinguishable relay noise floor:** `DELE1_KD` alters `95` genes prior to oligomycin treatment (`9.82%` of its stress interaction hits), while simulated `oma1_kd_probe` vs. `dele1_kd_stress_only_probe` stays below `SNR < 2.0` across all observation layers; empirical calibration remains blocked (`calibration_gate.status = "blocked"`) pending paired multi-dose (`0.25, 0.80`) time-resolved (`0.15, 0.50, 1.0`) bioenergetic (`OCR/ATP`) + mitochondrial damage/mitophagy acquisition at replicate noise $\sigma \le 0.015$.

