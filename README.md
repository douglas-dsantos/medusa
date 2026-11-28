# MEDUSA Research Platform (`v4.63.0` / `4.104.0-RI15`)

> **Protótipo Científico Não Clínico (`clinical_use_authorized = false`)**  
> Este sistema **não realiza diagnóstico clínico, prescrição terapêutica, predição clínica individual ou cálculo de idade biológica**.  
> O gate regulatório **`G5` (Uso Clínico / SaMD — ANVISA RDC 657/2022)** permanece permanentemente bloqueado por desenho em todas as rotas, e modelos mecanicistas/fisiológicos mantêm `calibration_gate.status = "blocked"` até validação experimental externa fora de fixtures sintéticas.

**MEDUSA** é uma plataforma modular full-stack (Python `>= 3.11` + FastAPI + SQLAlchemy 2 + Alembic + R/DESeq2/metafor + React 18/TypeScript/Vite) construída para **pesquisa mecanística reproduzível, síntese estatística de evidências, bioinformática multi-ômicas, modelagem multiescala (célula, tecido, órgãos e eixos interorgânicos), triagem contrafactual de hipóteses de intervenção e rastreabilidade FAIR (`RO-Crate 1.1` + `W3C PROV-O`)**.

---

## Métricas e Escala do Projeto

- **Backend (`src/medusa/`):** `163` arquivos Python distribuídos em `14` subpacotes especializados.
- **Esquema Relacional & Imutabilidade:** `104` tabelas ORM, `89` classes protegidas em `IMMUTABLE_RECORD_TYPES` (regime *append-only* auditável em PostgreSQL via triggers e em SQLite via ORM/serviços) e `44` migrações lineares em `alembic/versions/` até o head `0044_multiomics_bioinformatics_registry`.
- **Superfície REST OpenAPI:** `305` paths e `357` operações HTTP (`GET`/`POST`/`PUT`/`DELETE`) com autenticação **JWT + Argon2** e controle **RBAC** (`viewer`, `researcher`, `curator`, `admin`).
- **Frontend (`apps/web/`):** React 18 + TypeScript + Vite 6 com `7` painéis analíticos integrados, banner epistemológico permanente e separação explícita dos 5 tipos de conhecimento.
- **Suíte de Testes:** `135` módulos `tests/test_*.py` (incluindo `14` suítes opcionais de contrato PostgreSQL 16 em `tests/test_postgres*_optional.py`), mais testes Vitest em `apps/web/`.

---

## O que a plataforma faz em cada um dos 7 Marcos (Etapas 1–15)

| Marco | Etapas | Escopo Implementado | Pacotes / Caminhos Principais |
| :--- | :--- | :--- | :--- |
| **Marco 1 — Fundação & FAIR** | 1–4 | Data Core *append-only* (`datasets`, `subjects`, `methods`, `variables`, `measurements`, `visits`, `audit-events`), segurança JWT/Argon2/RBAC e exportação determinística `RO-Crate 1.1` + `W3C PROV-O` (`JSON-LD` e `Turtle`). | `src/medusa/api/`, `src/medusa/domain/`, `src/medusa/fair/`, `docs/229_*.md`, `docs/231_*.md` |
| **Marco 2 — Evidência & Síntese Estatística** | 5–6 | Registro estruturado de estudos, fontes e claims; fluxo de elegibilidade e preflight; síntese meta-analítica REML/multinível, dependência entre efeitos, verossimilhança de perfil, inferência sequencial prequencial (`e-LOND`, `FDR-sup`, `ACI`) e validação cruzada contra `8/8` pacotes de referência em R (`metafor`, `clubSandwich`, etc.). | `src/medusa/domain/evidence_synthesis.py`, `src/medusa/domain/synthesis_*.py`, `scripts/*.R` |
| **Marco 3 — Bioinformática & Multi-Ômicas** | 7 | Pipeline reproduzível **`GSE134986`** (`RI4.8`, com 5 tabelas suplementares publicadas CSV verificadas por SHA-256), motor de atenuação e análise EIV/GLS (`0.9.0-ri15`, `RI5–RI15`) + **7 adaptadores multi-ômicas** (`genomics`, `epigenomics`, `proteomics`, `metabolomics`, `lipidomics`, `single_cell`, `spatial_omics`) ligados ao head `0044`. | `src/medusa/transcriptomics/`, `src/medusa/bioinformatics/`, `scripts/gse134986/`, `data/GSE134986/` |
| **Marco 4 — Mecânica & Biologia Celular** | 8–9 | Catálogo RI1 (`10` módulos biológicos), `3` modelos acoplados congelados (`MQC`, `mtUPR/ISR`, **`MQC–mtUPR/ISR`** com análises `RI5–RI15`), importação/exportação **`SBML L3V2`** e **`CellML 2.0`**, e `4` módulos celulares de 4 camadas (`autophagy_flux`, `dna_repair_ddr`, `epigenetic_remodeling`, `stem_cell_dynamics`). | `src/medusa/biology/`, `src/medusa/mechanistic/`, `src/medusa/cellular/`, `docs/233_*.md` |
| **Marco 5 — Tecidos, Órgãos & Interorgânica** | 10–12 | Atlas visual de **8 órgãos** em `assets/organs/` verificados por SHA-256 (`brain`, `heart`, `liver`, `skeletal_muscle`, `lungs`, `kidneys`, `endocrine_system`, `immune_system`), cobertura `16/16` domínios (`DOM-001..DOM-016` via contrato `DomainState(t)`), e `13` módulos fisiológicos de 4 camadas (`tissue_microenvironment` + `organ_*` + `4` eixos interorgânicos endócrino/metabólico/imune/vascular). | `src/medusa/physiology/`, `assets/organs/`, `docs/234_*.md` |
| **Marco 6 — Intervenções & Validação** | 13–14 | Motor de hipóteses de intervenção (`src/medusa/interventions/`) com matriz obrigatória dos `11` riscos de segurança, *off-targets* interorgânicos, evidência negativa explícita e triagem contrafactual RK4; motor de validação Camadas 3–4 e Gates `G0`–`G5` com anti-vazamento e `G5` travado. | `src/medusa/interventions/`, `src/medusa/validation/`, `docs/235_*.md` |
| **Marco 7 — Plataforma & Workbench Web** | 15 | Interface React 18 + TypeScript + Vite com **7 painéis**: `OverviewPanel`, `OmicsPanel` (`RI6–RI15`), `SimulatorsPanel`, `OrganAtlasPanel`, `InterventionsPanel`, `ValidationGatesPanel` e `EvidenceSynthesisPanel` (Marco 2), com viewer autenticado de imagens e proxy `/api`. | `apps/web/`, `docs/236_*.md` |

---

## Estrutura de Diretórios

| Caminho | Função |
| :--- | :--- |
| `src/medusa/` | Núcleo FastAPI e subpacotes científicos (`api`, `domain`, `fair`, `bioinformatics`, `transcriptomics`, `biology`, `mechanistic`, `cellular`, `physiology`, `interventions`, `validation`, `intelligence`, `longitudinal`, `external`). |
| `apps/web/` | Aplicação frontend React 18 + TypeScript + Vite (`src/components/panels/`, Nginx em `apps/web/nginx.conf`, Dockerfile multi-estágio em `apps/web/Dockerfile`). |
| `alembic/` & `alembic.ini` | `44` migrações relacionais versionadas até `0044_multiomics_bioinformatics_registry`. |
| `assets/organs/` | `8` ilustrações anatômicas verificadas por SHA-256 servidas com autenticação pelo backend/UI do Atlas. |
| `data/GSE134986/` | Metadados, manifestos `Salmon`/`DESeq2`, tabelas suplementares publicadas verificadas, relatórios empíricos (`RI6–RI15`), `research_dossier.json` e crate FAIR (`RO-Crate 1.1` / `PROV-O`). *(Binários `.zip` e `FASTQs` brutos ficam fora do Git via `.gitignore`.)* |
| `scripts/` | Launchers (`run_local_platform.sh`), bootstrap (`bootstrap_local.py`, `create_user.py`, `populate_dev_workbench.py`), scripts de validação em R/Python, exportação FAIR e pipeline `scripts/gse134986/`. |
| `docs/` | Documentação arquitetural, científica, regulatória e histórica (`01` a `237`, mais `docs/gse134986/` e `docs/history/`). |
| `tests/` | `135` arquivos `test_*.py` cobrindo backend, modelos ODE/RK4, bioinformática, FAIR, segurança e contratos PostgreSQL 16. |
| `Dockerfile`, `docker-compose.yml`, `.env.example` | Orquestração containerizada (`postgres:16` + `api` não-root + `web` Nginx). |

---

## Como Executar

### 1. Início Rápido Local (Backend + Frontend em 1 Comando)

O script [`scripts/run_local_platform.sh`](scripts/run_local_platform.sh) aplica `alembic upgrade head`, executa o bootstrap idempotente (domínios, fixtures sintéticas `DATASET-SYN-001` e usuário inicial) e inicia simultaneamente **FastAPI** e **Vite**:

```bash
chmod +x scripts/run_local_platform.sh
./scripts/run_local_platform.sh
```

Para popular também as `8` modalidades bioinformáticas, auditorias `GSE134986` (`RI6–RI15`), demos M4–M6 e registro Marco 2:

```bash
./scripts/run_local_platform.sh --username researcher --role researcher --api-port 8000 --web-port 5173 --with-gse134986
```

Para execuções não interativas, defina `MEDUSA_BOOTSTRAP_PASSWORD` (`>= 12` caracteres) ou utilize `--skip-user` se o usuário já existir.

Acessos após inicialização:
- **Web Workbench:** `http://127.0.0.1:5173`
- **API Swagger / OpenAPI:** `http://127.0.0.1:8000/docs`
- **Health Root:** `http://127.0.0.1:8000/`

### 2. Execução Manual Passo a Passo

```bash
cp .env.example .env
# Defina DATABASE_URL e um MEDUSA_JWT_SECRET_KEY aleatório (>= 32 caracteres) em .env

alembic upgrade head
python scripts/bootstrap_local.py --username researcher --role researcher
uvicorn medusa.api.main:app --host 127.0.0.1 --port 8000
```

Em outro terminal (frontend):

```bash
cd apps/web
npm ci
npm run dev
```

### 3. Docker Compose (PostgreSQL 16 + FastAPI + Nginx)

Configure segredos fortes no `.env` (`POSTGRES_PASSWORD` e `MEDUSA_JWT_SECRET_KEY` aleatório `>= 32` chars sem `CHANGE-ME` ou `REPLACE`):

```bash
docker compose config
docker compose up --build -d
docker compose exec api python scripts/create_user.py researcher --role researcher
```

Workbench acessível por padrão em `http://127.0.0.1:${MEDUSA_WEB_PORT:-8080}`.

---

## Verificação e Testes

### Backend Python e Verificações Contratuais
```bash
pytest -o addopts="" --tb=short
python scripts/verify_biology_integration.py
python scripts/verify_transcriptomics_integration.py
```
> **Nota sobre artefatos `.zip` ignorados pelo Git:** os testes que validam integridade do bundle compactado (`data/GSE134986/api_bundles/GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip`) dependem dos `.zip` gerados localmente pelos scripts do `GSE134986` (não versionados por estarem em `.gitignore`).

### Frontend (`apps/web`)
```bash
cd apps/web
npm run typecheck
npm run test
npm run build
```

### PostgreSQL 16 Real (Triggers Append-Only & M5–M7)
```bash
export MEDUSA_TEST_POSTGRES_URL="postgresql+psycopg://medusa:<sua-senha>@127.0.0.1:5432/medusa"
alembic upgrade head
alembic check
pytest -o addopts="" -v tests/test_postgres*_optional.py
```

---

## Política de Artefatos Congelados & Governança

1. **Bloqueio de dados não sintéticos por padrão:** `MEDUSA_ALLOW_NON_SYNTHETIC_DATA=false` (ver `.env.example`).
2. **Núcleos e relatórios congelados preservados:**
   - `src/medusa/biology/integrated/coupled.py` e `src/medusa/biology/integrated/__init__.py`
   - `data/GSE134986/analysis/historical-strict/*` e `data/GSE134986/analysis/loso-outlier-check/*`
   - `data/GSE134986/reports/empirical_ri14_bifurcation_and_robust_gls.json`
3. **Referências detalhadas:** leia [`docs/230_medusa_architecture_inventory_and_contracts_m1.md`](docs/230_medusa_architecture_inventory_and_contracts_m1.md) e [`docs/237_medusa_final_consolidation_m1_to_m7.md`](docs/237_medusa_final_consolidation_m1_to_m7.md).
