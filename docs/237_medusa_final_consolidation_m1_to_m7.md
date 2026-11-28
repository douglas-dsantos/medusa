# Doc 237 — Consolidação Operacional & Hardening Final (Marcos 1–7)

**Status:** Consolidação final do Plano Mestre MEDUSA (`Marcos 1–7` / `Etapas 1–15`)  
**Versão Core Preservada:** `4.63.0` (`INTEGRATION_VERSION = 4.104.0-RI15`)  
**Esquema Relacional (Alembic Head):** `0044_multiomics_bioinformatics_registry`

---

## 1. Resumo Executivo dos 7 Marcos (Etapas 1–15)

A plataforma MEDUSA foi entregue e consolidada em monólito modular multi-linguagem cobrindo todos os sete marcos previstos em [`docs/229_medusa_scientific_specification_v1.md`](229_medusa_scientific_specification_v1.md) e inventariados em [`docs/230_medusa_architecture_inventory_and_contracts_m1.md`](230_medusa_architecture_inventory_and_contracts_m1.md):

1. **Marco 1 — Fundação (`Etapas 1–4`):**
   - Especificação científica dos 5 tipos de conhecimento e bloqueios regulatórios (`docs/229`, `docs/230`, `docs/231`).
   - Data Core relacional append-only (`104` tabelas ORM, `89` classes em `IMMUTABLE_RECORD_TYPES`), autenticação JWT + Argon2 + RBAC (`viewer`, `researcher`, `curator`, `admin`) e exportação determinística `RO-Crate 1.1` + `W3C PROV-O` (`JSON-LD` e `Turtle`).
2. **Marco 2 — Evidência e Estatística (`Etapas 5–6`):**
   - Registro estruturado de fontes/claims, fluxo de elegibilidade, preflight estatístico, síntese meta-analítica REML/multinível, modelagem de dependência entre efeitos, verossimilhança de perfil e scripts de validação cruzada em R (`scripts/*.R`).
3. **Marco 3 — Bioinformática & Multi-Ômicas (`Etapa 7`):**
   - Pipeline reprodutível `GSE134986` (`RI4.8` fechado com 5 CSVs publicados verificados), motor de atenuação `0.9.0-ri15`, `7` adaptadores ômicos ativos (`genomics`, `epigenomics`, `proteomics`, `metabolomics`, `lipidomics`, `single_cell`, `spatial_omics`) e persistência `0044`.
4. **Marco 4 — Mecanismos & Célula (`Etapas 8–9`):**
   - Modelo acoplado `MQC–mtUPR/ISR` (`RI5–RI15`), exportação/importação **`SBML L3V2`** e **`CellML 2.0`** em `src/medusa/mechanistic/`, além de `4` módulos celulares de 4 camadas (`autophagy_flux`, `dna_repair_ddr`, `epigenetic_remodeling`, `stem_cell_dynamics`) em `src/medusa/cellular/` (`docs/233`).
5. **Marco 5 — Tecidos, Órgãos & Interorgânica (`Etapas 10–12`):**
   - Acervo visual anatômico dos `8` órgãos em `assets/organs/` com integridade SHA-256 verificável, cobertura `16/16` domínios (`DOM-001..DOM-016`, `DomainState(t)`), e `13` módulos fisiológicos de 4 camadas (`1` tecido + `8` órgãos + `4` eixos interorgânicos) integrados ao Data Core e FAIR (`docs/234`).
6. **Marco 6 — Intervenções & Validação Externa (`Etapas 13–14`):**
   - Motor de hipóteses de intervenção (`src/medusa/interventions/`) com matriz obrigatória dos `11` riscos de segurança, *off-targets* interorgânicos, evidência negativa explícita e triagem contrafactual RK4; validação Camadas 3–4 e Gates `G0`–`G5` com anti-vazamento e gate `G5` permanentemente bloqueado (`docs/235`).
7. **Marco 7 — Plataforma Web TypeScript (`Etapa 15`):**
   - Workbench React 18 + TypeScript + Vite 6 (`apps/web`) com separação visual obrigatória dos 5 tipos de conhecimento, banner permanente não clínico, viewer autenticado de imagens do Atlas e fluxo JWT/RBAC (`docs/236`).

---

## 2. Entregas de Consolidação Operacional & Hardening (M1–M7)

| Entrega | Arquivo(s) | Finalidade Verificada |
|---|---|---|
| **Bootstrap Idempotente Local** | `scripts/bootstrap_local.py` | Executa `seed_domains`, `seed_mechanisms`, `seed_core_sources`, cria `DATASET-SYN-001` / `SUBJ-SYN-001` / `METHOD-SYN-001` / `SYNTHETIC_FEATURE_01` apenas se ausentes (evitando HTTP 409 em reinícios) e garante usuário operador local. |
| **Launcher Unificado Dev** | `scripts/run_local_platform.sh` | Executa a partir de qualquer diretório (`REPO_ROOT`), resolve venv Python e toolchain Node, aplica `alembic upgrade head`, chama `bootstrap_local.py`, inicia FastAPI (`uvicorn`) + `apps/web` (`vite dev` com proxy `/api`) e encerra ambas as árvores de processos no encerramento (`trap cleanup INT TERM EXIT`). |
| **Containerização Backend** | `Dockerfile`, `.dockerignore` | Imagem Python `3.12-slim` não-root (`medusa`), contexto enxuto preservando `src/`, `alembic/`, `scripts/`, `assets/` e artefatos leves de `data/GSE134986/` (`fair`, `metadata`, `reports`, `published_reference`), com migração + bootstrap automático e `HEALTHCHECK` em `GET /`. |
| **Containerização Frontend & Nginx** | `apps/web/Dockerfile`, `apps/web/nginx.conf` | Build multi-estágio Node `22-alpine` -> Nginx `1.27-alpine`, fallback SPA `try_files` e proxy reverso `/api/` -> `http://api:8000/`. |
| **Orquestração Compose Completa** | `docker-compose.yml`, `.env.example` | Orquestra `postgres` (`postgres:16`), `api` (`medusa-api`) e `web` (`medusa-web`) com healthchecks encadeados, volumes `medusa_postgres_data` e `medusa_var_data`, e variáveis `MEDUSA_CORS_ORIGINS` / `MEDUSA_WEB_PORT` documentadas. |
| **Suíte PostgreSQL 16 (M5–M7)** | `tests/test_postgres_marco5_6_7_optional.py` | Verifica head `0044`, triggers append-only (`BEFORE UPDATE OR DELETE`) em `biological_module_runs` e `biological_run_links` sobre execuções reais de Marco 5 (`/biology/physiology/organs/brain/run`), Marco 6 (`/biology/interventions/hypotheses/run`, `/biology/validation-layers/evaluate`) e roundtrip CORS + JWT/RBAC Marco 7. |
| **Contratos Operacionais M7** | `tests/test_operational_consolidation_m7.py` | Verifica presença dos artefatos de deploy, sintaxe `--help` do launcher `run_local_platform.sh` e idempotência real de `bootstrap_local.py` após `alembic upgrade head`. |
| **Documentação Raiz Consolidada** | `README.md`, `docs/230_*.md`, `docs/236_*.md` | Documentação atualizada cobrindo M1–M7, Painéis 1–7, comandos de execução local/Docker/testes e contagens verificadas. |
| **Consolidação Pós-M7 (Trilhas 1–3 & Hardening)** | `scripts/validate_*_v427/v428.R`, `scripts/run_python_reference_fixture_v434.py`, `src/medusa/domain/r_reference_status.py`, `src/medusa/transcriptomics/gse134986_reports.py`, `src/medusa/mechanistic/sbml.py`, `src/medusa/validation/engine.py`, `scripts/populate_dev_workbench.py`, `apps/web/src/hooks/useArtifactAction.ts`, `OmicsPanel.tsx`, `EvidenceSynthesisPanel.tsx` | Alinhamento Harville/Patterson–Thompson REML (`metafor 5.2-1`), suíte R completa **8/8** verificada (`clubSandwich 0.7.0`, `edgemeta 1.0`, `seqcomp 0.3.0`, `pimeta 1.1.3`, `cdmeta 1.1-1`, `DESeq2`/`tximport`), leitores read-only `GSE134986 RI6–RI15` + endpoints `GET` Marco 2, seeding idempotente `8/8` modalidades + Marco 2, endurecimento de finitude em `sbml.py` / limiares `(0, 1)` em `validation/engine.py`, tratamento compartilhado de erros assíncronos em React (`useArtifactAction`), Painel 4 `RI6–RI15` e Painel 7 `Evidence & Synthesis (M2)`. |

---

## 3. Métricas Finais Verificadas do Repositório

- **Código Backend (`src/medusa/`):** `163` arquivos Python (`5` na raiz do pacote + `14` subpacotes).
- **Esquema & Imutabilidade:** `104` tabelas ORM mapeadas em `Base.metadata.tables`; `89` classes protegidas em `IMMUTABLE_RECORD_TYPES`; `44` migrações lineares em `alembic/versions/` até `0044_multiomics_bioinformatics_registry`.
- **Superfície REST OpenAPI:** `305` paths e `357` operações HTTP (`GET`/`POST`/`PUT`/`DELETE`) com `CORSMiddleware` configurável via `MEDUSA_CORS_ORIGINS`.
- **Suíte de Testes:** `135` arquivos `tests/test_*.py`, incluindo `14` módulos opcionais de validação PostgreSQL 16 (`tests/test_postgres*_optional.py`), além dos testes React/Vitest em `apps/web/`.

---

## 4. Limites Epistêmicos, Regulatórios e Artefatos Congelados

1. **Bloqueio Clínico Inviolável:**
   - Todas as rotas biológicas, celulares, fisiológicas, multi-ômicas, de síntese/referência R, intervenções, validação e exportação FAIR retornam `clinical_use_authorized = False` (`production_pooling_authorized = False` nos benchmarks sintéticos).
   - O gate **`G5`** permanece permanentemente bloqueado (`ANVISA RDC 657/2022` — declarações auto-afirmadas de certificação clínica são rejeitadas automaticamente).
   - Os modelos mecanísticos e fisiológicos mantêm `calibration_gate.status = "blocked"` até validação experimental externa autorizada fora de dados sintéticos.
2. **Integridade de Artefatos Congelados:**
   - `src/medusa/biology/integrated/coupled.py` e `__init__.py`
   - `data/GSE134986/analysis/historical-strict/*` e `data/GSE134986/analysis/loso-outlier-check/*`
   - `data/GSE134986/reports/empirical_ri14_bifurcation_and_robust_gls.json`
   - `data/GSE134986/api_bundles/GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip` (`sha256 = 1c17d8b952f4afdf01ed11b441998a0968a12d897ea8870cb31dd5ca064747cc`)
3. **Execução de Containers Docker e PostgreSQL 16 em Ambiente Local:**
   - A validação estrutural `docker compose config --quiet`, o launcher local `run_local_platform.sh` e a suíte completa de **PostgreSQL 16.16** via ambiente `medusa-pg` (`44/44` em `tests/test_postgres*_optional.py` + idempotência de `scripts/populate_dev_workbench.py`) foram verificados em workspace.
   - Em ambientes Linux onde o usuário local não pertence ao grupo `docker`, o daemon `/var/run/docker.sock` recusa conexão (`permission denied`); para construir as imagens (`docker compose build` / `up`) execute em sessão com acesso ao grupo `docker`, ou utilize diretamente a instância local `medusa-pg` (`PostgreSQL 16.16`) apontando `MEDUSA_TEST_POSTGRES_URL`.

