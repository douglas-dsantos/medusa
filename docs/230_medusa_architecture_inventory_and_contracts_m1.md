# Doc 230 — Auditoria Real, Arquitetura Oficial, Contratos e Mapa dos 7 Marcos (Marco 1)

**Status:** Documento de auditoria e consolidação do Marco 1 (Etapas 2 e 3 do Plano Mestre)  
**Diretório canônico consolidado:** `$REPO_ROOT`  
**Especificação científica vinculada:** [229_medusa_scientific_specification_v1.md](docs/229_medusa_scientific_specification_v1.md)

---

## 1. Linha de Desenvolvimento Oficial e Política de Versionamento

A auditoria verificou múltiplas tags históricas convivendo no projeto (`4.63.0`, `4.84.0-R..4.93.0-R`, `4.93.0-RI1..RI4`, `4.94.0-RI5..4.104.0-RI15`). Para manter total retrocompatibilidade de contratos e testes, fica formalizada a hierarquia oficial de versões:

| Camada / Artefato | Versão Oficial | Localização Verificada | Regra de Preservação |
|---|---|---|---|
| **Application Core (`core_version`)** | `4.63.0` | `VERSION.txt`, `pyproject.toml`, `GET / -> version`, `medusa_build_info` | **Preservada** (`test_data_core_api.py`, `test_biology_integration_v493_ri1.py`, `test_operations_*.py`). |
| **Integrated Extension (`integration_release` / `latest_extension`)** | `4.104.0-RI15` | `INTEGRATION_VERSION.txt`, `GET / -> integration_release`, `/biology/integrated-models`, `/biology/transcriptomics` | Identifica o marco cumulativo mais recente da plataforma integrada. |
| **Transcriptomics Attenuation Engine** | `0.9.0-ri15` | `src/medusa/transcriptomics/attenuation.py` (`ATTENUATION_ENGINE_VERSION`) | Motor interpretativo RI5–RI15 (pipeline base em `ENGINE_VERSION = "1.0.0"`). |
| **Biology Integration Modules (RI1)** | `4.93.0-RI1` | `GET /biology/modules` (`src/medusa/biology/api.py`) | Mantém compatibilidade com o contrato RI1 de catálogo dos 10 módulos reconstruídos. |
| **GSE134986 Reproduction Workflow (RI4)** | `4.93.0-RI4` | `INTEGRATION_MANIFEST_RI4.json`, `src/medusa/transcriptomics/gse134986/__init__.py` | Identifica a cadeia reprodutível RI4 (`historical-strict`) de `GSE134986`. |
| **Esquema Relacional (Alembic Head)** | `0044_multiomics_bioinformatics_registry` | `alembic/versions/0001..0044`, `GET / -> alembic_head` | Cadeia linear única de 44 migrações validadas em PostgreSQL e SQLite. |

**Lacuna histórica documentada:** O snapshot recuperado da aplicação core é `V4.63.0`; as versões `V4.64–V4.83` permanecem ausentes historicamente e a faixa `V4.84.0-R–V4.93.0-R` corresponde ao ramo reconstruído posteriormente integrado via `RI1–RI4` e expandido em `RI5–RI15`.

---

## 2. Arquitetura Oficial (Monólito Modular Multi-Linguagem)

A plataforma adota arquitetura de **monólito modular** com contratos explícitos entre motores, evitando fragmentação prematura em microsserviços:

| Componente | Stack Verificada | Papel na Plataforma |
|---|---|---|
| **Backend & Orquestração** | Python `>=3.11`, FastAPI, Pydantic `v2`, Auth JWT + roles (`viewer`, `researcher`, `curator`, `admin`), `CORSMiddleware` | Exposição REST (`305` paths OpenAPI / `357` operações HTTP), validação estrita de contratos e persistência auditável. |
| **Banco Relacional & Migrações** | PostgreSQL (via `psycopg 3`), SQLAlchemy `2.x`, Alembic (`44` migrações) | `104` tabelas mapeadas no ORM; `89` registradas em `IMMUTABLE_RECORD_TYPES` (append-only no ORM e por triggers `BEFORE UPDATE OR DELETE` no PG). SQLite apenas em desenvolvimento/testes isolados. |
| **Estatística & Simulação Numérica** | `numpy`, `scipy`, `scikit-learn` (Python) + scripts de validação cruzada em R (`scripts/*.R`) | Síntese meta-analítica REML/multinível, modelagem ODE MQC–mtUPR/ISR e RK4 fisiológico/celular, análise GLS/EIV/CAMERA e Monte Carlo. |
| **Bioinformática & Ambientes** | Micromamba (`$HOME/.local/share/mamba/envs/`): `medusa-ri4-historical` (`R 3.5.1`, `tximport 1.8.0`, `DESeq2 1.20.0`), `medusa-r-ref`, `medusa-pg` | Quantificação Salmon `0.14.1` (`--noLengthCorrection`) e contrastes reproduzíveis `GSE134986`. |
| **Interface Web (Marco 7)** | React `18`, TypeScript `5.7`, Vite `6`, Vitest `3` (`apps/web`) + proxy Nginx (`/api/` -> `api:8000`) | Workbench científico consumindo a API FastAPI com separação visual obrigatória dos 5 tipos de conhecimento e bloqueios (`clinical_use_authorized = False`, `G5` bloqueado). |
| **Versionamento Git** | Repositório Git inicializado na raiz `MEDUSA_RI4` com `.gitignore` protegendo artefatos genômicos brutos (`raw/`, `reference/`, `quant/`, caches e logs pesados). | Histórico rastreável de código, migrações, contratos, relatórios canônicos e documentação. |

---

## 3. Inventário Real Verificado por Pacote (`src/medusa/`)

Contagem verificada após fechamento e consolidação operacional pós-Marco 7 (**Marcos 1–7 + Trilhas 1–3**): **163 arquivos Python em `src/medusa/`** (`5` arquivos na raiz do pacote + `14` subpacotes), **135 arquivos `test_*.py` em `tests/`**, **44 migrações em `alembic/versions/`**, **305 paths OpenAPI** (`357` operações HTTP) e frontend TypeScript completo em `apps/web/`.

| Pacote (`src/medusa/`) | Qtd `.py` | Escopo Implementado e Verificado | Status Real |
|---|---|---|---|
| `api/` | 2 | `main.py`: Data Core, Segurança/Auth, CORS (`MEDUSA_CORS_ORIGINS`), Governança, Identificadores, Rede Biológica, Evidence Synthesis (`GET` benchmarks REML/PL + `r-reference-checks`), Observabilidade Prometheus/Capacidade, interoperabilidade SBML + CellML 2.0, mais routers `biology`, `integrated_biology`, `transcriptomics`, `fair`, `bioinformatics`, `cellular`, `physiology` e `interventions`. | **Implementado e testado** |
| `domain/` | 54 | Modelos ORM (`104` tabelas), schemas Pydantic, catálogo de `16` domínios (`DOM-001..DOM-016`), registro de estudos/fontes/claims, elegibilidade, preflight, meta-análise REML, dependência entre efeitos, multinível, verossimilhança de perfil, benchmarks (`v410..v463`) e auditoria read-only de scripts R (`r_reference_status.py`). | **Implementado e extensamente testado** |
| `bioinformatics/` | 15 | Contratos estritos (`contracts.py`), catálogo das 8 ômicas (`catalog.py`), storage SHA-256 `0o600` (`storage.py`), persistência Data Core + AuditEvent (`engine.py`, `api.py`), e **7 adaptadores operacionais multi-ômicas** (`genomics`, `epigenomics`, `proteomics`, `metabolomics`, `lipidomics`, `single_cell`, `spatial_omics`) em `adapters/`. | **Implementado (8/8 modalidades ativas)** |
| `cellular/` | 5 | Motor compartilhado RK4/sensibilidade/persistência (`core.py`, `contracts.py`), especificação de **4 módulos celulares completos de 4 camadas** (`modules.py`: `autophagy_flux`, `dna_repair_ddr`, `epigenetic_remodeling`, `stem_cell_dynamics`) + API `/biology/cellular/*` com exportação SBML/CellML e links `BiologicalRunLink`. | **Implementado (Marco 4)**; `calibration_gate = "blocked"` |
| `physiology/` | 7 | Atlas visual de **8 órgãos** (`assets/organs/` + SHA-256), cobertura completa `16/16` domínios (`DomainState(t)`), **13 módulos fisiológicos de 4 camadas** (`1` tecido + `8` órgãos + `4` eixos interorgânicos), exportação SBML L3V2 / CellML 2.0 e rotas `/biology/organs/*` + `/biology/physiology/*` (Marco 5). | **Implementado (Marco 5)**; `calibration_gate = "blocked"` |
| `interventions/` | 6 | Etapa 13: hipóteses de intervenção com seletividade, *off-targets* interorgânicos, 11 riscos de segurança (`docs/07_safety_governance.md`), evidência negativa obrigatória e triagem contrafactual RK4; Etapa 14: Camadas 3–4 e Gates `G0`–`G5` com anti-vazamento e `G5` bloqueado (Marco 6). | **Implementado (Marco 6)**; `G5 = "blocked"`, `clinical_use_authorized = False` |
| `fair/` | 4 | Exportação determinística `RO-Crate 1.1` + `W3C PROV-O` (`JSON-LD` e `Turtle`), redação de sujeitos restritos, cobrindo Data Core, `Cellular`, `Physiology` / Atlas de 8 Órgãos, `Interventions`/`Validation Layers`, `Transcriptomics`, `Bioinformatics` e `GSE134986` em `/fair/*`. | **Implementado e testado** |
| `biology/` (base) | 15 | 10 módulos reconstruídos (`pathway`, `nutrient_sensing`, `senescence`, `bioenergetics`, `mitochondrial_balance`, `proteostasis`, `sasp`, `extracellular_vesicles`, `interorgan`, `review_gate`) + persistência imutável em `biological_module_runs` (`0040`). | **Implementado** (`interorgan.py` topológico; dinâmica interorgânica ativa em `physiology/`) |
| `biology/integrated/` | 13 | Motor acoplado `MQC–mtUPR/ISR` (`coupled.py` congelado, `registry.py` com 3 versões `experimental`), perturbação pareada (`RI6`), identificabilidade prática/estrutural (`RI7–RI9`), epistasia e orçamento mínimo (`RI10`), seleção e *washout* GLS heteroscedástico/correlacionado (`RI11–RI14`) e verificação Monte Carlo Kronecker (`RI15`). | **Implementado (`4.104.0-RI15`)**; calibração bloqueada sem dados funcionais |
| `transcriptomics/` | 11 | Pipeline `GSE134986` (`study.py`, `acquisition.py`, `runner.py`), leitores read-only `RI6–RI15` com SHA-256 (`gse134986_reports.py`), contratos/storage SHA-256 (`pipeline.py`, `storage.py`) e motor interpretativo `attenuation.py` (`0.9.0-ri15`: concordância ORA, coesão, especificidade, epistasia, alavancagem, York/EIV, bifurcação e CAMERA VIF / Welch proxy). | **Implementado (`4.104.0-RI15`)**; `RI4.8` fechado com 5 CSVs verificados |
| `mechanistic/` | 7 | Engine ODE (`solve_ivp`), checagem dimensional de unidades (`units.py`), digest canônico, interoperabilidade **`SBML L3V2`** (`sbml.py`) e **`CellML 2.0`** (`cellml.py`). | **Implementado e testado (SBML + CellML 2.0)** |
| `intelligence/` | 14 | Registro de 8 engines (`age`, `molecular`, `cell`, `tissue`, `organ`, `network`, `longitudinal`, `causal`). (`organ_engine.py` e `tissue_engine.py` cobrem descritivos de escala; modelagem fisiológica multiescala dedicada foi entregue em `physiology/`). | **Ativo no domínio escalar; fisiologia multiescala em `physiology/`** |
| `validation/` | 3 | Avaliação de modelos classificatórios/contínuos (`evaluate_predictions`), protocolos e registro de execuções (`validation-protocols`, `validation-runs`) integrados às Camadas 3–4 e Gates `G0`–`G5` em `interventions/`. | **Implementado (Camadas 1–4 + Gates `G0`–`G5`)** |
| `external/` | 2 | Adaptadores de referência externa (`hgnc`, `uniprot`, `reactome`) com snapshot e staging bridge. | **Implementado (referências genéticas/proteicas)** |

### Rotas OpenAPI por Prefixo (`305` paths / `357` operações HTTP)
- `/biological-network/*`: `106` paths (evidências, ontologias, síntese, meta-análise REML, benchmarks e `r-reference-checks`);
- `/biology/*`: `81` paths (`10` módulos RI1, `19` endpoints integrados `/biology/models/*` RI5–RI15, `15` `/biology/transcriptomics/*` incluindo `/gse134986/ri-reports*`, `11` `/biology/cellular/*`, `4` `/biology/organs/*`, `10` `/biology/physiology/*`, `5` `/biology/interventions/*`, `1` `/biology/validation-layers/evaluate`, além de `/biology/runs*`, `/biology/integrated-models`, `/biology/modules`, `/biology/review-gate/assess` e `/biology/pathways/validate`);
- `/operations/*`: `22` paths (saúde, capacidade, SLOs, backups, alertas, métricas);
- `/fair/*`: `19` paths (`/fair/status`, datasets, model-runs, mechanistic-runs, cellular, `biology/physiology` e Atlas dos 8 órgãos, `interventions`/validação, transcriptomics, bioinformatics multi-omics e `GSE134986`);
- `/bioinformatics/*`: `13` paths (modalidades, workflows, intake/validate, `/bioinformatics/analyses` e 7 adaptadores multi-ômicas);
- `/external-references/*`: `9`, `/biological-identifiers/*`: `8`, `/mechanistic-models/*`: `6` (`SBML` + `CellML 2.0`), `/governance/*`: `6`, `/model-runs/*`: `5`, `/visits/*`: `3`, além de Data Core (`/datasets`, `/subjects`, `/methods`, `/variables`, `/measurements`, `/domains`, `/studies`, `/evidence-*`, `/validation-*`, `/intelligence-*`, `/audit-events`, `/auth/*`).

---

## 4. Contratos Transversais do Data Core, Banco e FAIR

1. **Imutabilidade estrutural (`append-only`):** `89` dos `104` modelos ORM pertencem a `IMMUTABLE_RECORD_TYPES` (proíbe `UPDATE`/`DELETE` em sessão SQLAlchemy) e possuem triggers no PostgreSQL (`trg_<tabela>_no_update_delete`, respeitando o limite oficial de **63 bytes** `NAMEDATALEN - 1`).
2. **Proveniência e linhagem obrigatórias:**
   - Todo `Measurement` exige `provenance` (`observed`, `derived`, `estimated`, `simulated`), `quality_status`, método e dataset.
   - Execuções biológicas, transcriptômicas e multi-ômicas são seladas com `run_digest` / `analysis_digest` / `audit_digest` SHA-256 e ligadas a versões de modelo, claims e variáveis via `biological_run_links`, `transcriptomics_analysis_links` e `multiomics_analysis_links`.
3. **Política anti-vazamento e bloqueio de uso clínico:** Split por sujeito/coorte documentado em `06_validation_plan.md`; todas as rotas biológicas, mecanísticas, transcriptômicas e multi-ômicas retornam `clinical_use_authorized = False` e os modelos MQC/mtUPR preservam `calibration_gate.status = "blocked"`.
4. **Conformidade FAIR:** Os artefatos e registros utilizam manifestos JSON versionados, somas SHA-256 reprodutíveis e exportação padronizada **`RO-Crate 1.1` + `W3C PROV-O`** (`JSON-LD` e `Turtle`) em `src/medusa/fair/`, cobrindo datasets, model-runs, análises transcriptômicas, análises multi-ômicas e `GSE134986`.
5. **Política de testes PostgreSQL:** Os **14** arquivos `tests/test_postgres*_optional.py` verificam o schema e triggers contra PostgreSQL real usando `tests/postgres_test_helpers.py` (`assert_postgres_revision_at_least` até o head `0044_multiomics_bioinformatics_registry` e `pg_ident` de 63 bytes).

---

## 5. Estado Consolidado dos 7 Marcos / 15 Etapas

| Marco | Etapas | Status Atual | Pendências / Critério de Saída para Próximo Passo |
|---|---|---|---|
| **Marco 1 — Fundação** | 1 (Escopo), 2 (Arquitetura), 3 (Data Core), 4 (Atlas base) | **Consolidado + Complemento FAIR entregue** (Docs 229, 230 e 231; exportador determinístico `RO-Crate 1.1` + `W3C PROV-O` JSON-LD/Turtle em `src/medusa/fair/` e rotas `/fair/*`). | Falta apenas a expansão ontológica do Atlas de anatomia para os 8 órgãos específicos no Marco 5. |
| **Marco 2 — Evidência e Estatística** | 5 (Evidence), 6 (Statistical) | **Fundação implementada e testada** em `domain/` + scripts R. | Unificar fluxos ponta-a-ponta com estudos reais curados por mecanismo. |
| **Marco 3 — Bioinformática** | 7 (`GSE134986` + ômicas) | **Concluído no Escopo Multi-Ômicas + `RI4.8` Fechado** (`transcriptomics` `operational_pilot` com `RI4.8` fechado via 5 CSVs verificados de Guo et al. 2020 + `12/12` gates em `research_dossier.json` + export FAIR `verified_published_csv`, e **7 adaptadores operacionais** cobrindo `genomics`, `epigenomics`, `proteomics`, `metabolomics`, `lipidomics`, `single_cell` e `spatial_omics` integrados ao Data Core `0044` + `/fair/*`). | Próximo passo natural: ingerir novos estudos públicos reais autorizados por mecanismo e avançar para **Marco 4** (*Autophagy*, *DNA Repair*, *Epigenetic*, *Stem Cell*) / **Marco 5** (Atlas dos 8 órgãos). |
| **Marco 4 — Mecanismos & Célula** | 8 (Mechanistic), 9 (Cellular) | **Concluído no Escopo Estrutural & Sintético** (Eixo `MQC/mtUPR-ISR` RI15 + **`SBML L3V2`** + **`CellML 2.0`** em `mechanistic/cellml.py` + **4 módulos celulares completos de 4 camadas** em `src/medusa/cellular/` para *Autophagy*, *DNA Repair*, *Epigenetic* e *Stem Cell*, integrados ao Data Core `biological_module_runs`/`biological_run_links` e `/fair/*`; Doc 233). | `calibration_gate` permanece `"blocked"` aguardando dados proteicos/funcionais reais; próximo passo: **Marco 5** (Atlas dos 8 órgãos e modelos fisiológicos de tecidos/órgãos/interorgânica). |
| **Marco 5 — Tecidos, Órgãos & Interorgânica** | 10 (Tissue), 11 (Organ), 12 (Inter-organ) | **Concluído no Escopo Estrutural & Sintético** (Acervo visual de **8 órgãos** indexado em `assets/organs/` com SHA-256 verificável; Atlas cobrindo `16/16` domínios `DOM-001..DOM-016` e contrato `DomainState(t)`; **`13` módulos fisiológicos de 4 camadas** em `src/medusa/physiology/` — `1` tecido + `8` órgãos + `4` eixos interorgânicos — integrados ao Data Core, `SBML L3V2`, `CellML 2.0` e FAIR `PROV-O`/`RO-Crate 1.1`; Doc 234). | `calibration_gate` permanece `"blocked"` aguardando séries fisiológicas longitudinais reais e ensaios de perturbação multi-órgão; próximo passo natural: **Marco 6** / dashboards e calibração experimental autorizada. |
| **Marco 6 — Intervenções & Validação 3–4** | 13 (Intervention), 14 (Validation) | **Concluído no Escopo de Pesquisa & Governança** (`src/medusa/interventions/`: Etapa 13 registro/avaliação de hipóteses de intervenção com seletividade, off-targets interorgânicos, taxonomia de riscos de `docs/07_safety_governance.md`, evidência negativa explícita e tela contrafactual RK4; Etapa 14 Motor das Camadas 3–4 e Gates `G0`–`G5` integrado a `ValidationRun`, `MultiOmicsAnalysis`, `TranscriptomicsAnalysis`, `BiologicalModuleRun` e FAIR `PROV-O`/`RO-Crate 1.1`; Doc 235). | Gate `G5` permanece bloqueado por desenho nesta versão (`clinical_use_authorized = False`); `G4` só desbloqueia para uso estritamente exploratório mediante replicação externa independente e confirmação funcional/proteica além de mRNA/simulação. |
| **Marco 7 — Plataforma & UI TypeScript** | 15 (`apps/web`) | **Concluído + Consolidação Operacional M1–M7** (`apps/web`, CORS configurável, launcher `scripts/run_local_platform.sh`, stack containerizada `Dockerfile` + `docker-compose.yml` + Nginx e suite PG `tests/test_postgres_marco5_6_7_optional.py`; Docs `236` e `237`). | Protótipo de pesquisa operacional; uso clínico permanece bloqueado (`clinical_use_authorized = False`, `G5` bloqueado). |

---

## 6. Registo de Artefatos Congelados (Não Alterar)
Permanecem inalterados e íntegros:
- `src/medusa/biology/integrated/coupled.py` e `src/medusa/biology/integrated/__init__.py`
- `data/GSE134986/analysis/historical-strict/*` e `data/GSE134986/analysis/loso-outlier-check/*`
- `data/GSE134986/reports/empirical_ri14_bifurcation_and_robust_gls.json`
- `data/GSE134986/api_bundles/GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip` (`sha256 = 1c17d8b952f4afdf01ed11b441998a0968a12d897ea8870cb31dd5ca064747cc`)

