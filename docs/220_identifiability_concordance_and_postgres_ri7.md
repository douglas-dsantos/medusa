# MEDUSA 4.96.0-RI7 — Structural Identifiability Diagnostics, Cross-Quantification Concordance & Live PostgreSQL Head Validation

## 1. Scientific Motivation & Architectural Guardrails

MEDUSA `4.96.0-RI7` closes two empirical-to-mechanistic diagnostic gaps identified in `4.95.0-RI6` without relaxing any scientific guardrail:

1. **In silico identifiability before parameter fitting:** Comparing pathway attenuation signs against transcriptomic contrasts cannot prove that kinetic parameters of the coupled MQC-mtUPR-ISR ODE (`MEDUSA-BIO-MQC-MTUPR-ISR-1.0.0`) are identifiable from transcript proxies alone. RI7 adds exact local sensitivity Jacobians, Fisher Information Matrix (FIM) SVD rank / nullspace decomposition, multi-layer observation comparisons, and deterministic perturbation sensitivity envelopes.
2. **Real-server PostgreSQL verification:** Previous releases left PostgreSQL migration and append-only trigger execution unverified against a live PostgreSQL server. RI7 verifies the complete `0001 -> 0043_transcriptomics_attenuation_audits -> base -> 0043` Alembic lifecycle and all head append-only triggers on **PostgreSQL 16.16** (`psycopg 3.3.9`).

Strict scientific locks remain active everywhere:

- `calibration_gate.status = "blocked"` (`eligible_for_parameter_calibration = false`): linearized FIM rank diagnostics show **theoretical local structural identifiability** under idealized observation assumptions and never trigger or authorize parameter estimation on transcriptomics data alone.
- `statistics_computed_by_medusa = false`
- `parameter_calibration_performed = false`
- `mechanistic_validation_claimed = false`
- `clinical_use_authorized = false`

---

## 2. Mechanistic Sensitivity & FIM/SVD Identifiability (`src/medusa/biology/integrated/`)

### 2.1 Module Structure (`identifiability.py`)

`src/medusa/biology/integrated/identifiability.py` computes finite-difference relative sensitivity matrices and SVD-based identifiability diagnostics over `CoupledParameters`, leaving `coupled.py` and `__init__.py` untouched so the SHA-256 `code_digest` of `MEDUSA-BIO-MQC-MTUPR-ISR-1.0.0` remains compatible with existing RI6 databases.

Predefined `OBSERVATION_LAYERS`:

| Observation Layer | State Count | Observed Variables |
| :--- | :---: | :--- |
| `transcript_proxies_only` | 3 | `isr_activity`, `mtupr_program`, `import_competence` |
| `transcript_and_translation` | 4 | `isr_activity`, `mtupr_program`, `import_competence`, `translation_brake` |
| `multilayer_bioenergetic_proteostasis` | 9 | `isr_activity`, `mtupr_program`, `translation_brake`, `import_competence`, `proteotoxic_burden`, `proteostasis_capacity`, `damaged_fraction`, `energy_capacity`, `mitophagy_engagement` |

Core functions implemented in `identifiability.py`:

- `compute_sensitivity_jacobian(...)`: normalized central finite differences across stacked `(scenario, sample_fraction, observable)` vectors.
- `analyze_identifiability_design(...)`: SVD with `full_matrices=True` to derive `numerical_rank`, `nullspace_dimension`, `effective_condition_number`, `full_condition_number`, `log10_d_optimality`, per-parameter `identifiable_subspace_fraction` vs `nullspace_fraction`, and highest pairwise cosine collinearities.
- `compare_observation_identifiability(...)`: compares (a) single-condition endpoint transcript proxies, (b) multi-perturbation time-course transcript proxies, and (c) multi-perturbation time-course multi-layer bioenergetic/proteostasis readouts over the same 11 `DEFAULT_ANALYZED_PARAMETERS`.
- `evaluate_sensitivity_envelope(...)`: deterministic uniform hypercube parameter sampling (`relative_spread` around nominal `CoupledParameters`) across paired baseline vs attenuated runs to quantify sign invariance (`dominant_sign_stability`, `sign_invariant_under_envelope`, quantiles `q05_delta`/`q95_delta`).

### 2.2 New API Endpoints (`src/medusa/biology/integrated_api.py`)

- `GET /biology/integrated-models` preserves `integration_release: "4.93.0-RI2"` and `milestone_extension: "4.95.0-RI6"`, and advertises `latest_extension: "4.96.0-RI7"`, `supports_identifiability_audit: true`, `supports_sensitivity_envelope: true`, and `observation_layers`.
- `POST /biology/models/coupled-mqc-mtupr/identifiability-audit` (`201 Created`): validates bounded contracts (`StrictModel`), executes `compare_observation_identifiability` or `analyze_identifiability_design`, records append-only `BiologicalModuleRun` (`medusa.biology.coupled_identifiability_audit.v1`) and typed `BiologicalRunLink` records via `_prepare_links`, and returns `calibration_gate` blocked.
- `POST /biology/models/coupled-mqc-mtupr/sensitivity-envelope` (`201 Created`): evaluates paired baseline vs modifier-attenuated spread envelopes (`medusa.biology.coupled_sensitivity_envelope.v1`), persists append-only in `biological_module_runs`, and supports full `GET /biology/runs/{run_id}/lineage` digest verification.

---

## 3. Empirical `GSE134986` Concordance, Knockdown QC & RI7 Identifiability (`scripts/gse134986/audit_concordance.py`)

Executed via `workflow.py --workdir data/GSE134986 audit-concordance` against the real 28-sample `GSE134986` dataset (`historical-strict`: `Salmon 0.14.1` -> `tximport 1.8.0` -> `DESeq2 1.20.0`, `R 3.5.1`). Output report: `data/GSE134986/reports/empirical_ri7_concordance_and_identifiability.json` (`report_sha256: "ca9621f09c79ea55ecd84121e3e717e9f2de9d04aa502e61c0924091e830532f"`).

### 3.1 Per-Sample Quantification Concordance (GEO Matrix vs DESeq2 Normalized Counts)

- `samples_compared_count`: `28`
- `geo_matrix_gene_count`: `15,461`
- `deseq2_pairwise_gene_union_count`: `14,345` (`677` DESeq2-only genes outside the GEO matrix across pairwise contrasts)
- `spearman_rho_summary`: `min = 0.926591`, `median = 0.941568`, `max = 0.957301`
- `log2_pearson_r_summary`: `min = 0.911412`, `median = 0.926098`, `max = 0.932070`

### 3.2 Descriptive Sample QC & SVD PCA

- `gene_count = 15,461`, `samples_excluded_automatically = 0`, `status = "descriptive_qc_completed"`
- `intra_group_pearson_r` (`26` within-group replicate pairs): `min = 0.924227`, `mean = 0.948454`, `max = 0.969337`
- `inter_group_pearson_r` (`352` cross-group pairs): `min = 0.816865`, `mean = 0.915395`, `max = 0.964914`
- `pca_variance_explained_top3`: `[0.400233, 0.051028, 0.034793]`

### 3.3 Target Knockdown Depletion, DOX Isolation & Factorial Consistency

- **DOX control stratum (`control_dox50_vs_dox0`):** `disjoint_from_oligomycin_factorial = true`, `sample_count = 4`, `gene_count = 12,025`, `significant_gene_count_fdr05 = 26`.
- **Empirical DESeq2 behavior on strong CRISPRi knockdowns:** In `DESeq2 1.20.0`, near-zero knockdown counts in `DELE1_KD` and `OMA1_KD` trigger independent filtering / Cook's `padj = NA` despite extreme raw depletion (`pvalue = 6.4193e-10` and `1.1107e-31`), whereas `EIF2AK1` in `HRI_KD` retains `padj = 5.7525e-64`. Auditing both GEO log2 delta and DESeq2 `log2FC` + `pvalue`/`padj` status prevents false-negative knockdown rejection without inventing adjusted p-values:

| Knockdown | Target Gene (`Ensembl`) | GEO `Δlog2` | DESeq2 Factorial `log2FC` | DESeq2 `pvalue` / `padj` Status | Pairwise `ΔLFC` vs Factorial Interaction `Spearman ρ` (`N`) | Verified |
| :--- | :--- | :---: | :---: | :--- | :---: | :---: |
| `OMA1_KD` | `OMA1` (`ENSG00000162600`) | `-5.2690` | `-5.3737` | `p = 1.1107e-31`, `padj = NA` (`padj_na_cooks_or_filtered_with_significant_raw_pvalue`) | `0.999921` (`12,954`) | `true` |
| `DELE1_KD` | `DELE1` (`ENSG00000081791`) | `-5.1335` | `-6.4206` | `p = 6.4193e-10`, `padj = NA` (`padj_na_cooks_or_filtered_with_significant_raw_pvalue`) | `0.999659` (`12,967`) | `true` |
| `HRI_KD` | `EIF2AK1` (`ENSG00000086232`) | `-4.1392` | `-4.3941` | `p = 3.6729e-68`, `padj = 5.7525e-64` (`adjusted_pvalue_significant`) | `0.999943` (`13,019`) | `true` |

### 3.4 Coupled MQC-mtUPR-ISR Identifiability & Perturbation Envelopes on `GSE134986` Scenarios

Executed live against the FastAPI endpoints into `data/GSE134986/api_ingest/medusa_ri7_identifiability.sqlite` (`BIO-GSE134986-RI7-IDENT`, `run_digest = "89efa3c63d041ef8746b4cac27a4d6cfc98dfad8a415c4ea1ff5d1cbdf2e462c"`):

| Experimental Design (11 Analyzed Parameters) | Observations | Numerical Rank | Nullspace Dim | Effective Cond # | Full Cond # | `log10(D-opt)` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `single_condition_endpoint_transcript_proxies` | 3 | `3` | `8` | `4.388845` | `null` | `-4.055090` |
| `multi_perturbation_timecourse_transcript_proxies` | 36 | `10` | `1` | `1640.291441` | `20133.121660` | `-32.187565` |
| `multi_perturbation_timecourse_multilayer_readouts` | 108 | `11` | `0` | `36.597466` | `36.597466` | `-13.866424` |

- Adding multi-perturbation + time-course sampling over transcript proxies alone increases numerical rank by `+7` (`3 -> 10`), yet leaves `energy_damage_sensitivity` in an `unidentifiable_or_sloppy_subspace` (`nullspace_fraction = 0.750583`) with `full_condition_number = 20133.12166`.
- Adding bioenergetic and proteostasis layers (`multilayer_bioenergetic_proteostasis`) recovers full linearized rank (`10 -> 11`) and reduces `full_condition_number` by **`550.1234x`** (`20133.12166 -> 36.597466`).
- Across `24`-sample `±20%` deterministic parameter spreads (`seed = 2026`), `BIO-GSE134986-RI7-ENV-OMA1_KD`, `BIO-GSE134986-RI7-ENV-DELE1_KD`, and `BIO-GSE134986-RI7-ENV-HRI_KD` all preserve `dominant_sign_stability = 1.0` (`sign_invariant_under_envelope = true`) across their evaluated state proxies.

---

## 4. Live PostgreSQL 16.16 Schema & Trigger Verification (`tests/test_postgres_head_optional.py`)

Verified against an ephemeral local **PostgreSQL 16.16** cluster using `psycopg 3.3.9`:

1. Clean `alembic upgrade head` (`0001_initial_data_core` -> `0043_transcriptomics_attenuation_audits`): **passed**.
2. `alembic check` after initial upgrade: **`No new upgrade operations detected.`**
3. `alembic downgrade base` -> `alembic upgrade head` -> `alembic check`: **`No new upgrade operations detected.`**, `alembic current` = `0043_transcriptomics_attenuation_audits (head)`.
4. `tests/test_postgres_head_optional.py` (`2 passed`): verified <=63-char PostgreSQL trigger identifiers (`trg_biological_module_runs_no_update_delete`, `trg_biological_run_links_no_update_delete`, `trg_transcriptomics_analyses_no_update_delete`, `trg_transcriptomics_analysis_links_no_update_delete`, `trg_tx_interpretive_audits_no_update_delete`) and confirmed real SQL `UPDATE` and `DELETE` rejections on all five append-only tables.

