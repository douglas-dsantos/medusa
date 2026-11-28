# MEDUSA — Complemento do Marco 1 (`FAIR / RO-Crate 1.1 + W3C PROV-O`) e Início do Marco 3 (`Bioinformatics Engine / Etapa 7`)

**Data de referência:** 2026-11-14  
**Base anterior:** commit `d60dcc8` (`docs/229` e `docs/230`)  
**Versão MEDUSA Core declarada:** `4.63.0` (`integration release: 4.104.0-RI15`)  
**Status regulatório e epistemológico:** `clinical_use_authorized = False` | `calibration_gate.status = "blocked"`

---

## 1. Marco 1 — Complemento FAIR (`RO-Crate 1.1` + `W3C PROV-O`)

O complemento pendente do **Marco 1 (Etapa 3 — Data Core & Proveniência)** foi implementado com foco em rastreabilidade determinística, interoperabilidade semântica e preservação estrita das regras de privacidade e governança científica do MEDUSA.

### 1.1 Módulos e Scripts Adicionados
- **Pacote `src/medusa/fair/`:**
  - [`src/medusa/fair/__init__.py`](src/medusa/fair/__init__.py)
  - [`src/medusa/fair/prov.py`](src/medusa/fair/prov.py): `ProvGraphBuilder`, `build_dataset_prov_graph`, `build_model_run_prov_graph`, `build_transcriptomics_prov_graph` e `build_gse134986_prov_graph`, serializando em **W3C PROV-O JSON-LD** e **Turtle (`text/turtle`)** com digests SHA-256 determinísticos (`canonical_json`).
  - [`src/medusa/fair/ro_crate.py`](src/medusa/fair/ro_crate.py): `build_dataset_ro_crate`, `build_transcriptomics_ro_crate`, `build_gse134986_ro_crate` e `export_gse134986_fair_crate`, gerando `ro-crate-metadata.json` conforme o perfil `https://w3id.org/ro/crate/1.1` embutindo `prov_o.jsonld` e `prov_o.ttl`.
  - [`src/medusa/fair/api.py`](src/medusa/fair/api.py): `fair_router` integrado em [`src/medusa/api/main.py`](src/medusa/api/main.py#L9971-L9973).
- **CLI de exportação canônica:**
  - [`scripts/export_fair_crate.py`](scripts/export_fair_crate.py)

### 1.2 Endpoints `/fair/*` Expostos
- `GET /fair/status`
- `GET /fair/datasets/{dataset_id}/prov` (`?format=jsonld|turtle`)
- `GET /fair/datasets/{dataset_id}/ro-crate`
- `POST /fair/datasets/{dataset_id}/ro-crate/export` (registra `AuditEvent` `fair.ro_crate_exported`; bloqueado para `viewer` com HTTP `403`)
- `GET /fair/model-runs/{run_id}/prov`
- `GET /fair/transcriptomics/analyses/{analysis_id}/prov`
- `GET /fair/transcriptomics/analyses/{analysis_id}/ro-crate`
- `GET /fair/gse134986/prov`
- `GET /fair/gse134986/ro-crate`

### 1.3 Exportação Canônica do Estudo Piloto `GSE134986`
A execução de [`scripts/export_fair_crate.py`](scripts/export_fair_crate.py) após a execução do modo moderno gerou os arquivos em `data/GSE134986/fair/`:
- [`ro-crate-metadata.json`](data/GSE134986/fair/ro-crate-metadata.json) (`47.234` bytes, `sha256 = fa7b77e648f3c3372cf532b09771e195377e0b9786d50f20533ba2d78556601a`)
- [`prov_o.jsonld`](data/GSE134986/fair/prov_o.jsonld) (`53.591` bytes, `sha256 = 141d94d2cdcf63a751dbca7a9c2c4431365d42f8dacda25bb560dd554a84a25f`)
- [`prov_o.ttl`](data/GSE134986/fair/prov_o.ttl) (`44.468` bytes, `sha256 = bb316a8cb491abb006a293de1fecdc01d6987a5ec531e1f0759525dce6ffde94`)
- [`fair_export_manifest.json`](data/GSE134986/fair/fair_export_manifest.json):
  - `modes_included`: `["historical-strict", "modern-reanalysis"]`
  - `part_count`: `88`
  - `crate_digest`: `b58dd7e3f343e576d7204c79d1201ce36cbaf6830234e9e8034931d47d7b0751`
  - `prov_digest`: `87cf9a4b7082c1c546e6d5f129adcea88b3d4d50e831b69407cda99b6ed20514`
  - `clinical_use_authorized`: `false`

---

## 2. Marco 3 — Início (`Etapa 7 — Bioinformatics Engine`)

### 2.1 Ambiente Bioconductor Moderno Isolado (`medusa-ri4-modern`) e Execução `modern-reanalysis`
- Provisionado o ambiente isolado `medusa-ri4-modern` (`$HOME/.local/share/mamba/envs/medusa-ri4-modern`), separado do ambiente `historical-strict` (`R 3.5.1`, `tximport 1.8.0`, `DESeq2 1.20.0`), contendo:
  - `R = 4.5.3`
  - `tximport = 1.38.2`
  - `DESeq2 = 1.50.2`
- Executado `workflow.py run-deseq2 --mode modern-reanalysis` em diretório isolado (`data/GSE134986/analysis/modern-reanalysis/`), preservando integralmente `data/GSE134986/analysis/historical-strict/`.
- Gerado o sumário fatorial [`deseq2_attenuation_summary_modern-reanalysis.json`](data/GSE134986/reports/deseq2_attenuation_summary_modern-reanalysis.json) (`sha256 = 94c58f0d554d888724858192ecdb1110f3bee3b4c5f2e457021ed105a3858715`), com bloqueios explícitos (`clinical_use_authorized = false`, `mechanistic_validation_claimed = false`, `parameter_calibration_performed = false`).

### 2.2 Comparador Entre Modos (`historical-strict` vs `modern-reanalysis`)
- Criado [`scripts/gse134986/compare_analysis_modes.py`](scripts/gse134986/compare_analysis_modes.py) (`compare_table_pair`, `compare_modes`) e integrado como subcomando `compare-modes` em [`scripts/gse134986/workflow.py`](scripts/gse134986/workflow.py#L1152-L1190).
- Relatório gerado em [`mode_comparison_historical-strict_vs_modern-reanalysis.json`](data/GSE134986/reports/mode_comparison_historical-strict_vs_modern-reanalysis.json):
  - `contrasts_compared_count`: `14` (`all_contrasts_compared = true`, `15.674` genes comuns nos contrastes fatoriais observados)
  - `min_spearman_rho`: `0.9999999851787932` (observado em `factorial_interaction_HRI_KD.csv`)
  - `min_significant_jaccard`: `1.0` em todos os 14 contrastes
  - `max_abs_log2fc_delta_across_contrasts`: `0.11580775019229961` (observado em `factorial_baseline_DELE1_KD_vs_control.csv`, onde `log2fc_mean_abs_diff = 7.929065451675528e-06`)
  - **Nota epistemológica explícita:** a concordância quantifica apenas a sensibilidade estatística de versão (`R`/`DESeq2`/`tximport`) sobre as mesmas quantificações Salmon `0.14.1`; não valida biologia nem abre `calibration_gate`.

### 2.3 Tratamento Seguro do Bloqueio PoW/HTML em Suplementos PMC (`RI4.8`)
- Atualizado [`scripts/gse134986/compare_supplementary.py`](scripts/gse134986/compare_supplementary.py#L85-L107) com `is_html_placeholder(...)` para detectar placeholders HTML/AWS WAF de anti-bot/PoW em vez de tentar bypass ou falhar no parser CSV.
- As execuções para ambos os modos registraram explicitamente `"status": "blocked_by_remote_challenge"` em [`comparison_report.json`](data/GSE134986/published_reference/comparison_report.json) (e no relatório auxiliar de comparação do modo moderno).

### 2.4 Arquitetura Multi-Ômicas de Entrada e QC (`/bioinformatics/*`)
- Criado o pacote [`src/medusa/bioinformatics/`](src/medusa/bioinformatics/__init__.py):
  - [`catalog.py`](src/medusa/bioinformatics/catalog.py): catálogo de **8 modalidades ômicas** (`genomics`, `epigenomics`, `transcriptomics` em estado `operational_pilot` com `GSE134986`, `proteomics`, `metabolomics`, `lipidomics`, `single_cell` e `spatial_omics`), com padrões ontológicos (`SO`, `EFO`, `MONDO`, `GO`, `Reactome`, `CL`, `UBERON`, `PR`, `PSI-MS`, `CHEBI`, `MSIO`, `OBI`, `LIPID_MAPS`, `HCAO`, `OME`), `valid_data_levels`, `required_reference_fields`, `qc_requirements` e `prohibited_inferences`.
  - [`contracts.py`](src/medusa/bioinformatics/contracts.py): modelos Pydantic estritos (`StrictBioModel`, `OmicsSampleEntry`, `OmicsIntakeValidationRequest` com `extra="forbid"` e exigência de `authorization_reference` + `license_reference` para dados não sintéticos).
  - [`engine.py`](src/medusa/bioinformatics/engine.py): `validate_omics_intake` e `list_bioinformatics_workflows` (auditoria de níveis permitidos, namespaces, metadados de referência, domínios MEDUSA, replicação biológica `<2`, confundimento completo de batch entre condições, ausência de `donor_or_subject_id` em `single_cell`/`spatial_omics`, fração de faltantes `>0.50` como bloqueio e manutenção fixa de `calibration_gate.status = "blocked"` e `clinical_use_authorized = False`).
  - [`api.py`](src/medusa/bioinformatics/api.py): `bioinformatics_router` integrado em [`src/medusa/api/main.py`](src/medusa/api/main.py#L9974-L9975), expondo:
    - `GET /bioinformatics/modalities`
    - `GET /bioinformatics/modalities/{modality_id}`
    - `GET /bioinformatics/workflows`
    - `POST /bioinformatics/intake/validate` (RBAC: `researcher`, `curator`, `admin`; HTTP `403` para `viewer`)

---

## 3. Artefatos Congelados Preservados
Mantidos sem modificação:
- `src/medusa/biology/integrated/coupled.py` e `__init__.py`
- `data/GSE134986/analysis/historical-strict/*` e `loso-outlier-check/*`
- `data/GSE134986/reports/empirical_ri14_bifurcation_and_robust_gls.json`
- `data/GSE134986/api_bundles/GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip` (`sha256 = 1c17d8b952f4afdf01ed11b441998a0968a12d897ea8870cb31dd5ca064747cc`)

---

## 4. Suítes Adicionadas para Verificação
- [`tests/test_fair_ro_crate_prov_m1.py`](tests/test_fair_ro_crate_prov_m1.py)
- [`tests/test_bioinformatics_marco3.py`](tests/test_bioinformatics_marco3.py)

