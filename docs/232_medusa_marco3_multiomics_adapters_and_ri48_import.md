# Doc 232 — Marco 3: Adaptadores Multi-Ômicas Quantitativos, Integração Data Core/FAIR e Importação Segura do `RI4.8`

**Escopo:** Continuação do Marco 3 sobre o baseline FAIR/Bioinformática em `$REPO_ROOT` ([230_medusa_architecture_inventory_and_contracts_m1.md](docs/230_medusa_architecture_inventory_and_contracts_m1.md)).  
**Esquema relacional:** Migração Alembic linear `0044_multiomics_bioinformatics_registry` (`revises: 0043_transcriptomics_attenuation_audits`).

---

## 1. Esquema Relacional Imutável (`0044_multiomics_bioinformatics_registry`) e Storage

1. **Novas tabelas `append-only` em [models.py](src/medusa/domain/models.py) e [0044_multiomics_bioinformatics_registry.py](alembic/versions/0044_multiomics_bioinformatics_registry.py):**
   - `multiomics_analyses` (`MultiOmicsAnalysis`): registra `analysis_id`, `dataset_id` (FK restrita para `datasets`), `modality`, `analysis_status`, `data_scope`, `study_accession`, `metadata_json`, `sample_manifest_json`, `qc_report_json`, `result_report_json`, `artifact_manifest_json`, `analysis_digest` (SHA-256 determinístico), `created_by` e `created_at`.
   - `multiomics_analysis_links` (`MultiOmicsAnalysisLink`): liga opcionalmente cada análise a `model_versions` (`model_component`), `evidence_claims` (`evidence_context`) ou `variable_definitions` (`variable_context`) com check constraint de alvo exclusivo (`= 1`).
   - Ambos os modelos integram `IMMUTABLE_RECORD_TYPES` (proteção ORM) e possuem triggers SQLite (`BEFORE UPDATE` / `BEFORE DELETE`) e PostgreSQL (`trg_multiomics_analyses_no_update_delete` e `trg_multiomics_links_no_update_delete`, ambos `<= 63` bytes).
   - Versão exposta em [`GET /`](src/medusa/api/main.py) e `ALEMBIC_HEAD` em [ro_crate.py](src/medusa/fair/ro_crate.py) atualizada para `0044_multiomics_bioinformatics_registry`.

2. **Storage local verificado em [storage.py](src/medusa/bioinformatics/storage.py):**
   - Diretório configurável via `MEDUSA_BIOINFORMATICS_STORAGE` (padrão `var/bioinformatics`, protegido no `.gitignore`).
   - Persistência exclusiva de nomes permitidos (`sample_manifest.csv`, `quant_matrix.csv`, `cell_manifest.csv`, `counts_matrix.csv`, `derived_pseudobulk_counts.csv`, `variant_table.csv`, `derived_gene_burden.csv`, `region_matrix.csv`, `spatial_manifest.csv`, `spot_counts.csv`, `derived_spatial_pseudobulk_counts.csv`) com criação exclusiva (`xb`), permissão `0o600`, proteção contra path traversal e verificação SHA-256 em `GET`. Em falha de persistência/link no banco antes do commit, os arquivos são revertidos atomicamente (`delete_artifacts`).

---

## 2. Todos os 7 Adaptadores Multi-Ômicas Operacionais (`8/8` Modalidades da Etapa 7 Ativas)

O catálogo em [catalog.py](src/medusa/bioinformatics/catalog.py) conclui a Etapa 7 com **8/8 modalidades operacionais**: `transcriptomics` em `operational_pilot` (`GSE134986`) e **7 adaptadores operacionais** (`genomics`, `epigenomics`, `proteomics`, `metabolomics`, `lipidomics`, `single_cell`, `spatial_omics`), com `contract_ready_modalities = []`.

| Modalidade & Endpoint | Pipeline Estatístico & Diagnósticos QC Verificados | Guardrails & Artefatos |
|---|---|---|
| **Genômica** (`POST /bioinformatics/analyses/genomics`, [genomics.py](src/medusa/bioinformatics/adapters/genomics.py)) | Filtra variantes por `filter_status`, `min_vaf`, `min_gq`; audita razão **Ti/Tv**, profundidade média, taxa de contaminação por amostra e confounding lote×condição; persiste matriz derivada `derived_gene_burden.csv`; executa teste exato de Fisher + BH FDR de carga gênica por contraste e verifica portadores em genes MQC (`OMA1`, `DELE1`, `PINK1`, `PRKN`, etc.). | `variant_penetrance_or_causality_inferred = False`, `calibration_gate.status = "blocked"`, `clinical_use_authorized = False`. |
| **Epigenômica** (`POST /bioinformatics/analyses/epigenomics`, [epigenomics.py](src/medusa/bioinformatics/adapters/epigenomics.py)) | Valida domínio numérico (`beta_values` em `[0, 1]`, picos `>= 0`); converte *beta-values* para **M-values logit2** (`peak_counts` em `log2(CPM+1)`); audita FRiP / conversão bissulfito, fração celular por condição, correlação entre réplicas, PCA 2D e confounding lote/Chip; Welch + BH FDR e cobertura de loci MQC. | `epigenetic_clock_age_claims_blocked = True`; proíbe emissão de relógio epigenético como idade biológica validada de órgão. |
| **Proteômica** (`POST /bioinformatics/analyses/proteomics`, [proteomics.py](src/medusa/bioinformatics/adapters/proteomics.py)) | Remove decoys reversos (`REV__`, `reverse=+`) e contaminantes (`CON__`, `potential_contaminant=+`); detecção de escala linear vs `log2` com normalização por mediana; correlação pareada entre réplicas; PCA 2D SVD; auditoria de confounding lote×condição; diagnóstico Spearman **MAR vs MNAR** entre intensidade média e taxa de detecção (`intensity_dependent_mnar_signal` quando $\rho > 0.30$ e $p < 0.05$); testes Welch bicaudais + BH FDR por contraste e varredura descritiva de marcadores proteostase/MQC (`OMA1`, `DELE1`, `EIF2AK1`, `ATF4`, `DDIT3`, etc.). | `calibration_gate.status = "blocked"`, `clinical_use_authorized = False`; nenhuma imputação silenciosa nos testes de contraste. |
| **Metabolômica** (`POST /bioinformatics/analyses/metabolomics`, [metabolomics.py](src/medusa/bioinformatics/adapters/metabolomics.py)) | Suporta `sample_role` (`biological`, `pooled_qc`, `extraction_blank`); auditoria de **Pooled QC RSD%** e drift Spearman por `injection_order` via helper compartilhado em [common.py](src/medusa/bioinformatics/adapters/common.py); detecção de *carryover* `blank/biológico`; normalização por padrão interno (`internal_standard_and_log2`), mediana ou `log2(x+1)`; PCA 2D, Welch + BH FDR e cálculo descritivo de razão redox/energia (`NAD+/NADH`, `GSH/GSSG`, `ATP/ADP`). | Explicitado que *pools* estacionários não medem fluxo metabólico nem calibram taxas MQC/ISR. |
| **Lipidômica** (`POST /bioinformatics/analyses/lipidomics`, [lipidomics.py](src/medusa/bioinformatics/adapters/lipidomics.py)) | Reutiliza auditoria Pooled QC RSD%, drift por `injection_order` e *carryover* de branco; audita recuperação de *spike*, anotações de aduto/classe e grupos isobáricos não resolvidos; normaliza via padrão interno por classe (`class_internal_std_and_log2`), mediana ou `log2(x+1)`; resume médias descritivas por classe (`CL`, `CER`, etc.) + Welch + BH FDR. | `membrane_permeability_inference_blocked = True`; impede inferir transição de permeabilidade mitocondrial apenas por classes lipídicas. |
| **Single-cell Pseudobulk** (`POST /bioinformatics/analyses/single-cell`, [single_cell.py](src/medusa/bioinformatics/adapters/single_cell.py)) | Exige `cell_id`, `donor_or_subject_id`, `condition` e `cell_type` no manifesto celular (recusa `log_normalized_cells`); aplica QC celular configurável (`min_umi_per_cell`, `min_genes_per_cell`, `max_pct_mt`, `is_doublet`); soma contagens inteiras brutas de UMI por `(donor_or_subject_id, condition, cell_type)` respeitando `min_cells_per_donor_celltype`; persiste `derived_pseudobulk_counts.csv`; normaliza em `log2(CPM+1)` e executa Welch + BH FDR estritamente em nível de **doador/sujeito** (`min_donors_per_condition >= 2`). | Bloqueia explicitamente pseudorreplicação celular (`statistical_unit = "donor_or_subject_id"`, `pseudoreplication_prevented = True`). |
| **Spatial Omics** (`POST /bioinformatics/analyses/spatial-omics`, [spatial_omics.py](src/medusa/bioinformatics/adapters/spatial_omics.py)) | Audita `in_tissue`, `fiducial_aligned`, razão mediana `out_of_tissue / in_tissue`, `total_counts`, `detected_features` e `pct_mt`; calcula **Moran's I** k-NN estritamente descritivo (`descriptive_spatial_autocorrelation_only = True`); agrega spots retidos em pseudobulk por `(donor_or_subject_id, niche)` (`derived_spatial_pseudobulk_counts.csv`) e executa Welch + BH FDR em `log2(CPM+1)` estritamente no nível de **espécime/doador** (`min_donors_per_condition >= 2`). | Bloqueia pseudorreplicação por spot e causalidade parácrina (`paracrine_causality_inferred = False`). |

Todas as rotas em [api.py](src/medusa/bioinformatics/api.py) exigem papel `researcher`/`curator`/`admin` para execução (`POST`) e permitem leitura para `viewer+` (`GET /bioinformatics/analyses` e `GET /bioinformatics/analyses/{analysis_id}`), registrando `AuditEvent` (`bioinformatics.analysis_created`) e governança estrita de dataset (`synthetic` aprovado liberado por padrão; `restricted_pseudonymized` bloqueado; `public_authorized` bloqueado enquanto `allow_non_synthetic_data = False`).

---

## 3. Integração FAIR (`RO-Crate 1.1` + `W3C PROV-O`)

- [prov.py](src/medusa/fair/prov.py) e [ro_crate.py](src/medusa/fair/ro_crate.py) adicionam `_attach_multiomics_to_prov`, `build_multiomics_prov_graph` e `build_multiomics_ro_crate`, além de incorporar todas as `MultiOmicsAnalysis` no grafo e crate de `/fair/datasets/{dataset_id}/prov` e `/fair/datasets/{dataset_id}/ro-crate`.
- Novas rotas em [fair/api.py](src/medusa/fair/api.py):
  - `GET /fair/bioinformatics/analyses/{analysis_id}/prov?format=jsonld|turtle`
  - `GET /fair/bioinformatics/analyses/{analysis_id}/ro-crate`
- Todos os artefatos derivados (`derived_pseudobulk_counts`, `derived_gene_burden`, `derived_spatial_pseudobulk_counts`, definidos em `DERIVED_ARTIFACT_ROLES` em [storage.py](src/medusa/bioinformatics/storage.py)) recebem `epistemologicalStatus = "derived"`, enquanto matrizes/manifestos de entrada são anotados como `"observed"` e os resultados/resumos estatísticos como `"estimated"` com `calibrationGateStatus = "blocked"`.

---

## 4. Fechamento Real do `RI4.8` (`workflow.py import-supplements` com CSVs PMC Reais)

Após o download manual dos 5 suplementos de Guo et al. (*Nature* 2020, `PMC7147832`) pelo navegador sem contornar o desafio HTML/PoW, foi identificado e corrigido em [compare_supplementary.py](scripts/gse134986/compare_supplementary.py) que as tabelas publicadas nomeiam a primeira coluna de Ensembl IDs como `"Supplemental Table 1"` / `"Supplemental Table 2"` (Tabelas 1 e 2) ou coluna vazia `""` exportada pelo `write.csv()` do R (Tabelas 5, 6 e 7). A função `resolve_gene_id_column` agora resolve essas colunas de forma segura exigindo padrão Ensembl gene ID em $\ge 80\%$ das linhas amostradas (mantendo rejeição fail-closed em colunas genéricas).

Resultado observado ao executar `import-supplements` com os 5 arquivos reais em `~/Downloads` e atualizar `dossier` + export FAIR em `data/GSE134986/`:
- **Manifesto:** [supplementary_manifest.json](data/GSE134986/published_reference/supplementary_manifest.json) (`source = "manual_browser_import"`, 5 arquivos `1556365_SuppTable{1,2,5,6,7}.csv` com SHA-256 verificado).
- **Dossier e FAIR:** `status = "reproduction_artifacts_ready_for_review"` (`12/12` gates requeridos `true`, com `model_calibration_authorized = false` e `biological_validation_passed = false`); crate FAIR re-exportado em [ro-crate-metadata.json](data/GSE134986/fair/ro-crate-metadata.json) (`part_count = 88`, `accessCondition = "verified_published_csv"`).
- **Comparação diagnóstica publicada (`all_comparisons_completed = true`, [comparison_report.json](data/GSE134986/published_reference/comparison_report.json)):**
  - **Tabela 1 (`WT DOX 50 vs DOX 0`):** `11,636` genes comuns, Spearman $\rho = 0.8977$, concordância direcional `0.9289`, MAD `log2FC = 0.1334`, Jaccard FDR<0.05 `= 0.4255` (`41` ref vs `26` comp).
  - **Tabela 2 (`Control oligo vs untreated`):** `12,751` genes comuns, Spearman $\rho = 0.7781$, concordância direcional `0.8494`, MAD `0.2730`, Jaccard FDR<0.05 `= 0.5543` (`544` ref vs `659` comp).
  - **Tabela 5 (`OMA1-KD oligo vs untreated`):** `12,854` genes comuns, Spearman $\rho = 0.7009$, concordância direcional `0.8117`, MAD `0.2539`, Jaccard FDR<0.05 `= 0.1633` (`18` ref vs `39` comp).
  - **Tabela 6 (`DELE1-KD oligo vs untreated`):** `12,862` genes comuns, Spearman $\rho = 0.7318$, concordância direcional `0.8241`, MAD `0.3008`, Jaccard FDR<0.05 `= 0.0526` (`662` ref vs `58` comp — discrepância de contagem FDR preservada integralmente para investigação metodológica, sem ajuste pós-hoc).
  - **Tabela 7 (`HRI-KD oligo vs untreated`):** `12,976` genes comuns, Spearman $\rho = 0.7117$, concordância direcional `0.8188`, MAD `0.2739`, Jaccard FDR<0.05 `= 0.5000` (`35` ref vs `22` comp).

---

## 5. Artefatos Congelados Preservados

Permanecem integralmente preservados sem alteração:
- [coupled.py](src/medusa/biology/integrated/coupled.py) e [__init__.py](src/medusa/biology/integrated/__init__.py)
- `data/GSE134986/analysis/historical-strict/*` e `data/GSE134986/analysis/loso-outlier-check/*`
- `data/GSE134986/reports/empirical_ri14_bifurcation_and_robust_gls.json`
- `data/GSE134986/api_bundles/GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip` (`sha256 = 1c17d8b952f4afdf01ed11b441998a0968a12d897ea8870cb31dd5ca064747cc`)

