# MEDUSA 4.98.0-RI9 — Multi-Contrast Specificity, Experimental Design Optimization & Stress-Dose Identifiability

## 1. Scientific Motivation & Guardrails

MEDUSA `4.98.0-RI9` closes three open diagnostic gaps left by `4.97.0-RI8`:

1. **Closing the residual one-sided profile likelihood (`stress_to_isr_coupling`):** In RI8 (`noise_sd = 0.015`, single-stress dose `0.80`, sampling fractions `[0.25, 0.50, 1.00]`, `relative_span = 0.5`), three of four target parameters became `practically_identifiable_bounded` under `multilayer_bioenergetic_proteostasis`, while `stress_to_isr_coupling` stayed `one_sided_bounded`. RI9 tests whether pairing a low stress dose (`0.25`) with high stress (`0.80`) and denser early kinetics (`[0.05, 0.15, 0.35, 0.70, 1.00]`) bounds `stress_to_isr_coupling`, computes a greedy non-redundant atomic wet-lab assay schedule (`ATOMIC_ASSAY_IDS`), and maps the noise floor where practical identifiability breaks down.
2. **Exact-MLE straddled-minimum CI fix in profile likelihood:** Narrow valleys whose coarse grid brackets the true MLE with $\min(\text{neighbor } \Delta\chi^2) > \chi^2_{0.95,1} = 3.841459$ previously skipped zero crossings during CI interpolation and could be mislabeled `practically_unidentifiable_flat`. `_solve_profile_likelihood` now inserts `(mle_val, 0.0)` into the monotonic interpolation curve while preserving raw `grid_values` and `delta_chi2`.
3. **Confounder-aware uploaded-GMT specificity audits:** RI8 discovered an empirical `31`-gene `OMA1 ∩ DELE1 ∩ HRI` core alongside significant `control_dox50_vs_dox0` overlap in `GSE134986`. RI9 parses arbitrary uploaded GMT panels (`parse_gmt_bytes`) and quantifies panel-level & transcriptome-wide confounder overlap via two-sided and one-sided Fisher exact tests (`ATTENUATION_ENGINE_VERSION = "0.3.0-ri9"`).

All calibration and clinical guardrails remain strictly locked:

- `calibration_gate.status = "blocked"` (`eligible_for_parameter_calibration = false`)
- `statistics_computed_by_medusa = false`
- `parameter_calibration_performed = false`
- `mechanistic_validation_claimed = false`
- `clinical_use_authorized = false`
- `simulated_outputs_are_not_measurements = true`
- `coupled.py` and `src/medusa/biology/integrated/__init__.py` remain untouched (`code_digest` compatibility preserved).

---

## 2. Design Optimization & Noise-Floor Diagnostics (`src/medusa/biology/integrated/`)

### 2.1 Core Functions (`src/medusa/biology/integrated/design_optimizer.py`)

- `DEFAULT_OPTIMIZED_STRESS_LEVELS = (0.25, 0.80)` vs. `DEFAULT_BASELINE_FRACTIONS = (0.25, 0.5, 1.0)`
- `DEFAULT_EARLY_KINETIC_FRACTIONS = (0.05, 0.15, 0.35, 0.70, 1.0)`
- `DEFAULT_NOISE_SWEEP_LEVELS = (0.005, 0.015, 0.03, 0.08)`
- `ATOMIC_ASSAY_IDS = ("bioenergetics_ocr_atp", "proteostasis_chaperone_burden", "mitochondrial_damage_mitophagy", "translation_eif2a_attenuation")`
- `evaluate_multi_stress_practical_identifiability(...)`: compares `baseline_single_dose_coarse_multilayer`, `optimized_multi_dose_transcript_only`, and `optimized_multi_dose_multilayer`, reporting `per_parameter_gain`, `newly_bounded_by_multi_dose_early_kinetics`, and `ci95_width_narrowing_factor`.
- `optimize_sequential_assay_schedule(...)`: greedily selects atomic wet-lab assay blocks over `transcript_proxies_only` by `rank_gain`, `condition_number` reduction, and `delta_log10_d_optimality`.
- `sweep_practical_identifiability_noise(...)`: evaluates `transcript_proxies_only` vs. `multilayer_bioenergetic_proteostasis` across increasing `noise_sd` values to locate `multilayer_max_noise_sd_all_bounded` and `multilayer_first_breakdown_noise_sd`.
- Shared helpers extracted cleanly without logic duplication: `_summarize_jacobian_svd` in `identifiability.py`, plus `_validate_profile_controls` and `_solve_profile_likelihood` in `practical_identifiability.py`.

### 2.2 New API Endpoints (`src/medusa/biology/integrated_api.py`)

- `GET /biology/integrated-models` advertises `latest_extension: "4.98.0-RI9"`, `supports_design_optimization: true`, and `supports_noise_breakdown_sweep: true`.
- `POST /biology/models/coupled-mqc-mtupr/design-optimization` (`201 Created`, `CoupledDesignOptimizationIn`): runs multi-stress/early-kinetic practical identifiability comparison + sequential atomic assay scheduler, persists append-only `BiologicalModuleRun` via `_persist_coupled_ri8_diagnostic(..., milestone_extension="4.98.0-RI9")`, and verifies `digest_valid` / `linkage_manifest_valid`.
- `POST /biology/models/coupled-mqc-mtupr/noise-breakdown-sweep` (`201 Created`, `CoupledNoiseSweepIn`): sweeps replicate noise SDs and persists append-only breakdown metrics with blocked `calibration_gate`.

---

## 3. Uploaded-GMT & Confounder Specificity Audits (`src/medusa/transcriptomics/`)

- `src/medusa/transcriptomics/pipeline.py` exports shared `parse_gmt_bytes(data: bytes) -> dict[str, dict[str, Any]]` and reuses it in `parse_gmt_and_run_ora`.
- `src/medusa/transcriptomics/attenuation.py` (`ATTENUATION_ENGINE_VERSION = "0.3.0-ri9"`) adds `_fisher_overlap_summary` and extends `evaluate_perturbation_attenuation` and `_summarize_panel_attenuation` with optional uploaded GMT panels and `confounder_contrast_id`:
  - `panel_source`: `"builtin_candidate_signature"` vs. `"uploaded_gmt"`
  - `confounder_specificity`: transcriptome-wide overlap (`shared_universe_count`, `baseline_significant_in_universe`, `confounder_significant_in_universe`, `shared_significant_count`, `shared_same_direction_count`, `shared_opposite_direction_count`, `fisher_overlap`)
  - Per-panel `confounder_overlap`: `baseline_only_specific_count`, `baseline_and_confounder_significant_count`, `fisher_overlap_against_common_universe`, `mean_confounder_log2fc`, and `specificity_classification` (`shared_with_confounder`, `partially_shared_with_confounder`, `baseline_dominant_confounder_depleted`, or `non_significant_in_baseline_and_confounder`).
- `src/medusa/transcriptomics/api.py` updates `GET /biology/transcriptomics` (`latest_extension: "4.98.0-RI9"`, `supports_uploaded_gmt_attenuation_panels: true`, `supports_confounder_specificity_audit: true`) and extends `InterpretiveAuditIn` with `include_uploaded_gene_sets: bool = False` and `confounder_contrast_id: str | None = None`, enforcing HTTP `422` when uploaded panels are requested without a stored GMT or when `confounder_contrast_id` collides with `baseline_contrast_id` or `perturbed_contrast_id`.

---

## 4. Empirical `GSE134986` RI9 Results

Executed via:

```bash
python scripts/gse134986/workflow.py --workdir data/GSE134986 specificity-design-audit
python scripts/gse134986/workflow.py --workdir data/GSE134986 dossier
```

Artifacts produced on `GSE134986` (`historical-strict`, `FDR <= 0.05`, bundle SHA-256 `1c17d8b952f4afdf01ed11b441998a0968a12d897ea8870cb31dd5ca064747cc`):

- Derived specificity GMT: `data/GSE134986/reports/ri9_specificity_panels.gmt` (`3,689` bytes, `sha256: "39d73e32ab15436c066773b4275c0846abf97b8651098f8d834fa740ffa7a943"`)
- Empirical RI9 report: `data/GSE134986/reports/empirical_ri9_specificity_and_design.json` (`118,624` bytes, `report_sha256: "22684adb440bcc0a7cf44352e5404e9a78a5ce1851b817057b72b63c0d6008e1"`)
- Isolated SQLite store: `data/GSE134986/api_ingest/medusa_ri9_design.sqlite`
- Research dossier: `data/GSE134986/reports/research_dossier.json` (`status: "research_workflow_partial"`, `17` hashed artifacts)

### 4.1 Live Confounder Specificity vs. `control_dox50_vs_dox0` (`TXA-GSE134986-*-RI9`)

Across the common universe (`11,548` genes in `DELE1_KD`, `11,555` in `OMA1_KD`, `11,559` in `HRI_KD`), baseline oligomycin alters `661` genes and DOX (`control_dox50_vs_dox0`) alters `25` genes, with **`18 / 25` (`72%`) shared in the exact same direction** (`shared_opposite_direction_count = 0`, Fisher `odds_ratio = 43.510331`–`43.554321`, `fisher_p_greater = 0.0`). Auditing the empirically derived GMT splits the `31`-gene `OMA1 ∩ DELE1 ∩ HRI` core cleanly by DOX confounding:

| Panel (`uploaded_gmt`) | Genes | Specificity Classification | DOX Overlap (`fisher_p_greater`) | `DELE1_KD` Attenuation (`Coherence`) | `HRI_KD` Attenuation | `OMA1_KD` Attenuation |
| :--- | :---: | :--- | :---: | :---: | :---: | :---: |
| `OMA1_DELE1_HRI_CORE_ALL` | 31 | `partially_shared_with_confounder` | `8 / 31` (`0.0`) | — (`insufficient_baseline_shift`) | — (`insufficient_baseline_shift`) | — (`insufficient_baseline_shift`) |
| `OMA1_DELE1_HRI_CORE_INDUCED` | 12 | `shared_with_confounder` | `6 / 12` (`0.0`, OR `606.16`) | `0.9272` (`coherent_induction_attenuated`) | `1.0132` (`coherent_induction_attenuated`) | `0.6931` (`coherent_induction_attenuated`) |
| `OMA1_DELE1_HRI_CORE_REPRESSED` | 19 | `partially_shared_with_confounder` | `2 / 19` (`7.52e-4`) | `coherent_repression_attenuated` | `1.0207` (`coherent_repression_attenuated`) | `coherent_repression_attenuated` |
| `OMA1_DELE1_HRI_DOX_SHARED` | 8 | `shared_with_confounder` | `8 / 8` (`0.0`, OR `inf`, mean DOX LFC `+0.9519`) | `0.8031` | `0.9389` | `0.5784` |
| `OMA1_DELE1_HRI_DOX_INDEPENDENT` | 23 | `baseline_dominant_confounder_depleted` | `0 / 23` (`1.0`, OR `0.0`) | `0.9133` | `0.9689` | — |
| `OMA1_DELE1_HRI_DOX_INDEP_REPRESSED` | 17 | `baseline_dominant_confounder_depleted` | `0 / 17` (`1.0`, OR `0.0`, mean DOX LFC `-0.1089`) | `1.0027` (`coherent_repression_attenuated`) | `1.0267` (`coherent_repression_attenuated`) | `0.8660` (`coherent_repression_attenuated`) |

Built-in `ISR_ATF4_RESPONSE_CANDIDATE` (`7` genes) classifies as `partially_shared_with_confounder` (`2 / 7` DOX-shared, `fisher_p_greater = 9.3866e-5`), whereas built-in `MTUPR_PROTEOSTASIS_CANDIDATE` (`7` genes) and `OMA1_DELE1_HRI_DOX_INDEP_REPRESSED` (`17` sterol/chaperone genes) are `baseline_dominant_confounder_depleted` (`0` DOX-significant genes).

### 4.2 Multi-Dose + Early-Kinetic Practical Identifiability (`BIO-GSE134986-RI9-DESIGN-OPT`)

`run_digest: "59618eaf04025fc63fd8368711a24f1182009bb34c2d9e3679177f4fa9c4a151"`, `digest_valid = true`, `linkage_manifest_valid = true` (`noise_sd = 0.015`, `relative_span = 0.65`, `grid_points = 7`):

- **Protocol comparison:**
  - `baseline_single_dose_coarse_multilayer` (`stress = [0.80]`, `fractions = [0.25, 0.5, 1.0]`): `3 / 4` bounded (`stress_to_isr_coupling` remains `one_sided_bounded`, $\max\Delta\chi^2 = 18.8011$).
  - `optimized_multi_dose_transcript_only` (`stress = [0.25, 0.80]`, `fractions = [0.05, 0.15, 0.35, 0.70, 1.0]`): `1 / 4` bounded (`stress_to_isr_coupling` is bounded, `damage_rate`, `energy_damage_sensitivity`, `mitophagy_activation_rate` collapse to `practically_unidentifiable_flat`).
  - `optimized_multi_dose_multilayer`: **`4 / 4` bounded**, upgrading `stress_to_isr_coupling` to `practically_identifiable_bounded` ($\max\Delta\chi^2 = 39.3549$, `newly_bounded_by_multi_dose_early_kinetics = ["stress_to_isr_coupling"]`) while narrowing `mitophagy_activation_rate` and `damage_rate` 95% CI widths by factors `0.5541` and `0.7955` respectively.
- **Greedy sequential atomic assay schedule (from `transcript_proxies_only`, baseline `120` obs, `numerical_rank = 11`, `full_condition_number = 4541.5731`, `log10_d_optimality = -35.1795`):**
  1. `mitochondrial_damage_mitophagy` -> `200` obs, condition number `343.9583` (`13.2038x`), $\Delta\log_{10} D = +14.8344$
  2. `bioenergetics_ocr_atp` -> `240` obs, condition number `130.6981` (`2.6317x`), $\Delta\log_{10} D = +3.9914$
  3. `proteostasis_chaperone_burden` -> `320` obs, condition number `34.4089` (`3.7984x`), $\Delta\log_{10} D = +4.9148$
  4. `translation_eif2a_attenuation` -> `360` obs, condition number `33.9325` (`1.0140x`), $\Delta\log_{10} D = +1.4260$

### 4.3 Replicate Noise-Floor Breakdown (`BIO-GSE134986-RI9-NOISE-SWEEP`)

`run_digest: "ac6429a927a072783378e3896bd9bf796344eb6d81be301e2ad375ba1ffeb9a6"`, `digest_valid = true`, `linkage_manifest_valid = true`:

| `noise_sd` | `multilayer` Bounded (`4`) | `transcript_only` Bounded (`4`) | Breakdown / Classifications (`multilayer`) |
| :---: | :---: | :---: | :--- |
| `0.005` | `4 / 4` | `1 / 4` | All bounded; relative 95% CI widths `0.43%`–`11.17%` |
| `0.015` | `4 / 4` | `1 / 4` | All bounded (`multilayer_max_noise_sd_all_bounded = 0.015`); `stress_to_isr_coupling` CI width `61.72%` |
| `0.030` | `3 / 4` | `0 / 4` | **First breakdown (`multilayer_first_breakdown_noise_sd = 0.03`):** `stress_to_isr_coupling` reverts to `one_sided_bounded`; transcript-only drops to `0 / 4` |
| `0.080` | `2 / 4` | `0 / 4` | `stress_to_isr_coupling` -> `practically_unidentifiable_flat`; `energy_damage_sensitivity` -> `one_sided_bounded` |

---

## 5. Remaining Gaps After RI9

1. **Confounder separation at wet-lab / transcript level:** In `GSE134986`, DOX shares a strong transcriptional footprint (`72%` of DOX-significant genes overlap oligomycin in the same direction, including `6 / 12` genes of the `OMA1-DELE1-HRI` induced core), reinforcing the need for non-DOX genetic perturbation systems and multi-layer non-transcript measurements.
2. **Paired multi-layer time-series acquisition:** Multi-dose (`0.25, 0.80`) + early-kinetic sampling requires `noise_sd <= 0.015` (normalized scale) plus mitochondrial damage/mitophagy, OCR/ATP, and chaperone readouts before empirical calibration can be unblocked (`supplementary_tables_acquired_and_hash_verified` remains `false` due to upstream PMC PoW gating).

