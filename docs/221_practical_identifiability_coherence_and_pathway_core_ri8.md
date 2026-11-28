# MEDUSA 4.97.0-RI8 — Practical Identifiability, Assay Prioritization, Panel Coherence & Empirical Pathway-Core Audit

## 1. Scientific Motivation & Guardrails

MEDUSA `4.97.0-RI8` addresses three open diagnostic questions identified in `4.96.0-RI7`:

1. **Structural rank vs. finite-noise practical identifiability:** RI7's linearized SVD FIM analysis reported `10/11` structural rank for `transcript_proxies_only`, with only `energy_damage_sensitivity` in the theoretical nullspace. RI8 tests whether finite observation noise collapses practically flat parameters under nonlinear profile likelihood (`least_squares` + $\Delta\chi^2$ vs. $\chi^2_{0.95, 1} = 3.841459$) and quantifies how candidate multi-layer lab readouts restore boundedness and conditioning.
2. **Transcript panel internal coherence and model polarity:** RI5–RI7 classified `MTUPR_PROTEOSTASIS_CANDIDATE` as `attenuated_toward_baseline` under `OMA1_KD`, `DELE1_KD`, and `HRI_KD` even though 5/7 genes in that panel (`ATF5`, `HSPE1`, `HSPD1`, `CLPP`, `DNAJA3`) are downregulated under acute oligomycin in `GSE134986`, and `OMA1_KD` overshoots `directional_attenuation_fraction = 1.5668 > 1.15`. RI8 adds additive panel coherence and empirical-vs-ODE polarity checks without breaking existing RI5/RI6 schemas.
3. **Transcriptome-wide `OMA1 ∩ DELE1 ∩ HRI` core & DOX overlap:** Rather than relying solely on small preselected GMT lists, RI8 partitions all `15,674` commonly tested genes across the three factorial knockdown interactions and tests Fisher exact enrichment against the separate `control_dox50_vs_dox0` contrast.

All calibration and clinical locks remain unchanged:

- `calibration_gate.status = "blocked"` (`eligible_for_parameter_calibration = false`)
- `statistics_computed_by_medusa = false`
- `parameter_calibration_performed = false`
- `mechanistic_validation_claimed = false`
- `clinical_use_authorized = false`
- `simulated_outputs_are_not_measurements = true`

---

## 2. Profile-Likelihood Practical Identifiability & Assay Ranking (`src/medusa/biology/integrated/`)

### 2.1 Code Layout & Digest Compatibility

- `src/medusa/biology/integrated/identifiability.py` exposes `evaluate_stacked_vector` publicly (retaining `_evaluate_stacked_vector` alias). `coupled.py` and `__init__.py` remain unmodified so the SHA-256 `code_digest` of `MEDUSA-BIO-MQC-MTUPR-ISR-1.0.0` stays backwards-compatible.
- `src/medusa/biology/integrated/practical_identifiability.py` implements:
  - `profile_parameter_likelihood(...)`: constrained profile likelihood over `grid_points` using `scipy.optimize.least_squares(method="trf")` over `DEFAULT_ANALYZED_PARAMETERS` nuisance parameters with matched per-`(scenario, fraction, observable)` Gaussian noise draws (`_generate_matched_noise_bank`), classifying each parameter against `CHI2_THRESHOLD_95_1DF = 3.841459` (`practically_identifiable_bounded`, `one_sided_bounded`, or `practically_unidentifiable_flat`).
  - `compare_practical_identifiability_layers(...)` (`medusa.biology.coupled_practical_identifiability.v1`): side-by-side comparison of `transcript_proxies_only` vs. `multilayer_bioenergetic_proteostasis` across `DEFAULT_PRACTICAL_TARGET_PARAMETERS = ("energy_damage_sensitivity", "damage_rate", "stress_to_isr_coupling", "mitophagy_activation_rate")`.
  - `rank_experimental_assay_designs(...)` (`medusa.biology.coupled_assay_design_ranking.v1`): ranks `CANDIDATE_LAB_ASSAYS` incrementally added to `transcript_proxies_only` by FIM `rank_gain`, `nullspace_dimension`, `condition_number_reduction_factor`, and `delta_log10_d_optimality`.

### 2.2 New API Endpoints (`src/medusa/biology/integrated_api.py`)

- `GET /biology/integrated-models` advertises `latest_extension: "4.97.0-RI8"`, `supports_practical_identifiability: true`, `supports_assay_design_ranking: true`, and `candidate_lab_assays`.
- `POST /biology/models/coupled-mqc-mtupr/practical-identifiability` (`201 Created`): validates `CoupledPracticalIdentifiabilityIn` (`data_scope = "synthetic_only"`, odd `grid_points`), persists an append-only `BiologicalModuleRun` via `_persist_coupled_ri8_diagnostic`, links evidence via `_prepare_links`, and verifies via `GET /biology/runs/{run_id}/lineage`.
- `POST /biology/models/coupled-mqc-mtupr/assay-design-ranking` (`201 Created`): validates `CoupledAssayRankingIn`, persists append-only assay ranking runs, and returns blocked `calibration_gate`.

---

## 3. Panel Direction-Coherence & Model Polarity Diagnostics (`src/medusa/transcriptomics/`)

`src/medusa/transcriptomics/attenuation.py` (`ATTENUATION_ENGINE_VERSION = "0.2.0-ri8"`) adds:

- Per-panel baseline polarity breakdown: `baseline_positive_count`, `baseline_negative_count`, `baseline_direction_coherence`, `baseline_dominant_direction`, and `coherence_classification` (`coherent_induction_attenuated`, `coherent_repression_attenuated`, `overshoot_or_baseline_reversal`, `insufficient_baseline_shift`).
- Cross-layer concordance checks in `audit_cross_layer_concordance`: adds `empirical_baseline_polarity_aligned_with_proxy` and `baseline_reversal_or_overshoot` per proxy, plus `coherent_aligned_consistent_count` and `heterogeneous_or_polarity_discordant_count` in `proxy_check_summary`, while keeping legacy `directionally_consistent_count` intact.
- `GET /biology/transcriptomics` (`src/medusa/transcriptomics/api.py`) advertises `latest_extension: "4.97.0-RI8"` and `supports_panel_coherence_diagnostics: true`.

---

## 4. Empirical `GSE134986` RI8 Results

Executed via:

```bash
python scripts/gse134986/workflow.py --workdir data/GSE134986 pathway-core-audit
python scripts/gse134986/workflow.py --workdir data/GSE134986 dossier
```

Artifacts produced on `GSE134986` (`historical-strict`, `FDR <= 0.05`):

- Report: `data/GSE134986/reports/empirical_ri8_pathway_core_and_practical_identifiability.json` (`report_sha256: "865707069153c538e9041be23c0314e8972de38e8bf8750d2f3e50385dfdb5ea"`)
- Isolated live SQLite run store: `data/GSE134986/api_ingest/medusa_ri8_practical.sqlite`

### 4.1 Live Practical Identifiability (`BIO-GSE134986-RI8-PRACTICAL`)

`run_digest: "6a2b9dfcec655ae088c96a6fc790f0f9702694a02d4882be878b8b6a364298b8"`, `digest_valid = true`, `linkage_manifest_valid = true` (`noise_sd = 0.015`, `grid_points = 9`, `relative_span = 0.5`):

| Target Parameter | `transcript_proxies_only` Classification ($\max \Delta\chi^2$) | `multilayer_bioenergetic_proteostasis` Classification ($\max \Delta\chi^2$) | Newly Bounded |
| :--- | :--- | :--- | :---: |
| `energy_damage_sensitivity` | `practically_unidentifiable_flat` (`0.000692`) | `practically_identifiable_bounded` (`90.002003`) | `true` |
| `damage_rate` | `practically_unidentifiable_flat` (`2.161991`) | `practically_identifiable_bounded` (`938.5399`) | `true` |
| `mitophagy_activation_rate` | `practically_unidentifiable_flat` (`0.001166`) | `practically_identifiable_bounded` (`779.481494`) | `true` |
| `stress_to_isr_coupling` | `practically_unidentifiable_flat` (`2.346517`) | `one_sided_bounded` (`4.218848`) | `false` |

Summary: `bounded_count_transcript_only = 0`, `bounded_count_multilayer = 3`. Even parameters declared rank-identifiable by linearized local FIM (`damage_rate`, `mitophagy_activation_rate`, `stress_to_isr_coupling`) collapse into flat, practically unidentifiable likelihood profiles under `noise_sd = 0.015` when only transcript proxies are observed.

### 4.2 Incremental Assay Ranking (`BIO-GSE134986-RI8-ASSAY-RANK`)

`run_digest: "c578d5e259f65983d76ae155b2f04499083a9b6d2d83fbf61cecaded456d3e65"`, baseline `transcript_proxies_only` (`36` obs, `numerical_rank = 10`, `nullspace_dimension = 1`, `full_condition_number = 20133.12166`, `log10_d_optimality = -32.187565`, unresolved `["energy_damage_sensitivity"]`):

| Rank | Assay ID | Added Obs | Rank (`Gain`) | `full_condition_number` (`Reduction`) | $\Delta\log_{10} \text{D-opt}$ | Resolved Parameters |
| :---: | :--- | :---: | :---: | :---: | :---: | :--- |
| 1 | `full_multilayer_panel` | `+72` | `11` (`+1`) | `36.597466` (`550.1234x`) | `+18.321141` | `energy_damage_sensitivity` |
| 2 | `bioenergetics_plus_proteostasis` | `+36` | `11` (`+1`) | `264.536946` (`76.107x`) | `+10.153288` | `energy_damage_sensitivity` |
| 3 | `mitochondrial_damage_mitophagy` (*top single-focus*) | `+24` | `11` (`+1`) | `602.80576` (`33.399x`) | `+7.767393` | `energy_damage_sensitivity` |
| 4 | `bioenergetics_ocr_atp` | `+12` | `11` (`+1`) | `797.369443` (`25.2494x`) | `+3.351636` | `energy_damage_sensitivity` |
| 5 | `proteostasis_chaperone_burden` | `+24` | `10` (`0`) | `18026.560368` (`1.1169x`) | `+7.346158` | `[]` |
| 6 | `translation_eif2a_attenuation` | `+12` | `10` (`0`) | `21928.431187` (`0.9181x`) | `+4.134343` | `[]` |

### 4.3 Empirical Panel Coherence on `TX-GSE134986-RI5-MULTI-HISTORICAL_STRICT`

- `ISR_ATF4_RESPONSE_CANDIDATE` (`7` genes): `baseline_direction_coherence = 1.0` (`7` positive, `0` negative, `"upregulated"`), `coherence_classification = "coherent_induction_attenuated"`, `empirical_baseline_polarity_aligned_with_proxy = true` across `OMA1_KD`, `DELE1_KD`, and `HRI_KD`.
- `MTUPR_PROTEOSTASIS_CANDIDATE` (`7` genes): `baseline_direction_coherence = 0.714286` (`2` positive `LONP1 +0.885827`, `HSPA9 +0.07896`; `5` negative `ATF5 -0.942237`, `HSPE1 -0.561103`, `HSPD1 -0.366073`, `CLPP -0.274804`, `DNAJA3 -0.073547`, `"downregulated"`). Under `DELE1_KD` (`0.4817`) and `HRI_KD` (`0.6994`), RI8 classifies it as `coherent_repression_attenuated`; under `OMA1_KD` (`1.566820`), RI8 classifies it as `overshoot_or_baseline_reversal`. In all three audits `empirical_baseline_polarity_aligned_with_proxy = false`, reducing `coherent_aligned_consistent_count` from `2` to `1` (`heterogeneous_or_polarity_discordant_count = 2`).

### 4.4 Transcriptome-Wide `OMA1 ∩ DELE1 ∩ HRI` Core & DOX Confounder Check

Across `15,674` genes tested in all three factorial interaction tables (`FDR <= 0.05`):

- Significant counts: `OMA1_KD = 66` (`19` exclusive, `5` `OMA1∩DELE1`-only, `11` `OMA1∩HRI`-only), `DELE1_KD = 275` (`182` exclusive, `57` `DELE1∩HRI`-only), `HRI_KD = 125` (`26` exclusive); `union_any_knockdown = 331`; **`shared_all_three = 31`**.
- **Shared 3-KD core directionality (`31` genes):** `12` `baseline_induced_attenuated` (including `SESN2`, `SLC7A11`, `SLC3A2`, `STC2`, `CEBPB`, `TSC22D3`, `CIRBP`, `SEC63`, `PSAT1`), `19` `baseline_repressed_buffered` (including cytosolic chaperones `HSPA8`, `HSP90AA1`, `HSP90AB1`, `HSPH1`, `DNAJA1`, `HSPA4L`, `CCT6A` and sterol genes `SQLE`, `FDFT1`), and `0` `mixed_or_discordant_interaction_direction`.
- **DOX overlap (`control_dox50_vs_dox0`, `25` sig within `11,902` commonly tested genes; `26` total sig):** `8/31` core genes (`HSP90AA1`, `HSPA8`, `STC2`, `SESN2`, `PSAT1`, `SLC7A11`, `SLC3A2`, `CEBPB`) are also significant in `dox50_vs_dox0` (`odds_ratio = 242.537084`, `fisher_two_sided_pvalue = 0.0 < 1e-8`; non-NA `padj` sensitivity universe `3,120`: `8/28`, `odds_ratio = 102.666667`; `union_any_kd`: `16/326`, `odds_ratio = 66.33405`, `p < 1e-8`). This establishes statistically strong shared-stress overlap between the `dox_50` contrast and the oligomycin-responsive `OMA1-DELE1-HRI` gene set.

