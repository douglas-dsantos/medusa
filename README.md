<div align="center">

# 🧬 MEDUSA Research Platform (`v4.63.0` / `4.104.0-RI15`)

**Plataforma científica modular full-stack para pesquisa mecanística, bioinformática multi-ômicas, síntese estatística de evidências, modelagem multiescala e proveniência FAIR (`RO-Crate 1.1` + `W3C PROV-O`).**

[![CI](https://github.com/douglas-dsantos/medusa/actions/workflows/ci.yml/badge.svg)](https://github.com/douglas-dsantos/medusa/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/API-FastAPI%20%2B%20SQLAlchemy-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/Frontend-React%2018%20%2B%20TypeScript%20%2B%20Vite-61DAFB?logo=react&logoColor=black)
![PostgreSQL](https://img.shields.io/badge/Database-PostgreSQL%2016%20%2B%20Alembic%200044-4169E1?logo=postgresql&logoColor=white)
![Non-Clinical](https://img.shields.io/badge/Status-Research%20Only%20%28G5%20Blocked%29-D97706)
![AI-Assisted](https://img.shields.io/badge/Co--Developed%20with-AI%20Assistance-8A2BE2?logo=openai&logoColor=white)

</div>

> [!CAUTION]
> **Protótipo Científico Não Clínico (`clinical_use_authorized = false`):** Este sistema **não realiza diagnóstico clínico, prescrição terapêutica, predição clínica individual ou cálculo de idade biológica**. O gate regulatório **`G5` (Uso Clínico / SaMD — ANVISA RDC 657/2022)** permanece permanentemente bloqueado por desenho em todas as rotas, e modelos mecanicistas/fisiológicos mantêm `calibration_gate.status = "blocked"` até validação experimental externa fora de fixtures sintéticas.

> [!NOTE]
> **Transparência sobre autoria e IA:** Este projeto foi concebido e conduzido com **desenvolvimento assistido por Inteligência Artificial (AI-Assisted Engineering)** — o autor definiu a visão científica, os guardrails epistêmicos, os requisitos regulatórios/FAIR e a verificação experimental dos marcos (`M1–M7`), utilizando modelos de IA como parceiros de arquitetura, implementação e testes.

---

## 🗺️ Arquitetura dos 7 Marcos (Etapas 1–15)

```mermaid
flowchart LR
    M1["M1: Fundação & FAIR (Data Core Append-Only, JWT/RBAC, RO-Crate/PROV-O)"] --> M2["M2: Evidência & Síntese (REML, Perfil, e-LOND/FDR-sup, R 8/8)"]
    M1 --> M3["M3: Bioinformática & Multi-Ômicas (GSE134986 RI4.8, 7 Adaptadores)"]
    M3 --> M4["M4: Mecanismos & Célula (MQC-mtUPR/ISR, SBML/CellML, 4 Módulos)"]
    M4 --> M5["M5: Atlas 8 Órgãos & Fisiologia (DomainState 16/16, 13 Módulos RK4)"]
    M5 --> M6["M6: Intervenções & Validação (Contrafactual RK4, Gates G0-G4, G5 Bloqueado)"]
    M2 --> M7["M7: Web Workbench React + TypeScript (Painéis 1-7 + Proxy /api)"]
    M6 --> M7
```

| Marco | Etapas | Escopo Implementado | Principais Caminhos |
| :--- | :--- | :--- | :--- |
| **M1 — Fundação & FAIR** | 1–4 | Data Core *append-only* (`104` tabelas ORM, `89` classes imutáveis em `IMMUTABLE_RECORD_TYPES`), JWT/Argon2/RBAC (`viewer`, `researcher`, `curator`, `admin`) e exportação `RO-Crate 1.1` + `W3C PROV-O`. | `src/medusa/api/`, `src/medusa/domain/`, `src/medusa/fair/` |
| **M2 — Evidência & Estatística** | 5–6 | Estudos/fontes/claims, elegibilidade, preflight, meta-análise REML/multinível, dependência entre efeitos, inferência sequencial (`e-LOND`, `FDR-sup`, `ACI`) e benchmarks R (`8/8` pacotes). | `src/medusa/domain/evidence_synthesis.py`, `scripts/*.R` |
| **M3 — Bioinformática & Multi-Ômicas** | 7 | Workflow `GSE134986` (`RI4.8` com 5 CSVs publicados verificados por SHA-256), motor EIV/GLS `0.9.0-ri15` (`RI5–RI15`) e **7 adaptadores ômicos** vinculados à migração `0044`. | `src/medusa/transcriptomics/`, `src/medusa/bioinformatics/` |
| **M4 — Mecanismos & Célula** | 8–9 | Catálogo RI1 (`10` módulos), `3` modelos integrados congelados (`MQC`, `mtUPR/ISR`, `MQC–mtUPR/ISR`), exportação/importação **`SBML L3V2` / `CellML 2.0`** e `4` módulos celulares de 4 camadas. | `src/medusa/biology/`, `src/medusa/mechanistic/`, `src/medusa/cellular/` |
| **M5 — Tecidos, Órgãos & Interorgânica** | 10–12 | Atlas visual de **8 órgãos** (`assets/organs/`, SHA-256 verificado sem EXIF), `16/16` domínios (`DomainState(t)`) e `13` módulos fisiológicos (`tissue_microenvironment` + 8 órgãos + 4 eixos). | `src/medusa/physiology/`, `assets/organs/` |
| **M6 — Intervenções & Validação** | 13–14 | Hipóteses de intervenção (`11` riscos, *off-targets*, triagem RK4) + motor Camadas 3–4 e Gates `G0`–`G5` com anti-vazamento (`G5` travado). | `src/medusa/interventions/`, `src/medusa/validation/` |
| **M7 — Web Workbench React** | 15 | UI React 18 + TypeScript + Vite com **7 painéis** (`Overview`, `Omics`, `Simulators`, `OrganAtlas`, `Interventions`, `ValidationGates`, `EvidenceSynthesis`), badges epistêmicos e Nginx/Proxy `/api`. | `apps/web/`, `docs/236_medusa_marco7_platform_web_ui.md` |

---

## 📊 Métricas do Código & Superfície API

- **Backend Python (`src/medusa/`):** `163` arquivos em `14` subpacotes (`api`, `domain`, `fair`, `bioinformatics`, `transcriptomics`, `biology`, `mechanistic`, `cellular`, `physiology`, `interventions`, `validation`, `intelligence`, `longitudinal`, `external`).
- **Banco & Migrações:** `104` tabelas ORM, `44` migrações Alembic até `0044_multiomics_bioinformatics_registry`.
- **REST OpenAPI:** `305` paths e `357` operações HTTP.
- **Testes:** `135` módulos `tests/test_*.py` (incluindo `14` suítes opcionais PostgreSQL 16) + testes Vitest/RTL em `apps/web/`.

---

## 🚀 Início Rápido & Stack Containerizada

### Opção A — Backend + Frontend Local em 1 Comando (`run_local_platform.sh`)

```bash
chmod +x scripts/run_local_platform.sh
./scripts/run_local_platform.sh --username researcher --role researcher --with-gse134986
```

- **Web Workbench:** `http://127.0.0.1:5173`
- **API Swagger:** `http://127.0.0.1:8000/docs`
- **Health Root:** `http://127.0.0.1:8000/`

<details>
<summary><strong>🛠️ Execução manual passo a passo e Docker Compose (PostgreSQL 16 + Nginx)</strong></summary>

#### Execução Manual
```bash
cp .env.example .env
# Defina DATABASE_URL e um MEDUSA_JWT_SECRET_KEY aleatório (>= 32 caracteres)

alembic upgrade head
python scripts/bootstrap_local.py --username researcher --role researcher
uvicorn medusa.api.main:app --host 127.0.0.1 --port 8000
```
Frontend:
```bash
cd apps/web && npm ci && npm run dev
```

#### Docker Compose (`postgres:16` + `api` + `web` Nginx)
Defina `POSTGRES_PASSWORD` e `MEDUSA_JWT_SECRET_KEY` (`>= 32` chars sem `CHANGE-ME`/`REPLACE`) no `.env`:
```bash
docker compose config
docker compose up --build -d
docker compose exec api python scripts/create_user.py researcher --role researcher
```
Workbench em `http://127.0.0.1:${MEDUSA_WEB_PORT:-8080}`.

</details>

---

## 🧪 Verificação e Testes

<details>
<summary><strong>✅ Comandos de verificação Backend, Frontend e PostgreSQL 16</strong></summary>

### Backend & Contratos
```bash
pytest -o addopts="" --tb=short
python scripts/verify_biology_integration.py
python scripts/verify_transcriptomics_integration.py
```
> **Observação:** Os `4` testes que verificam presença direta de `data/GSE134986/api_bundles/GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip` dependem dos binários `.zip` gerados localmente (ignorados pelo `.gitignore`).

### Frontend (`apps/web`)
```bash
cd apps/web
npm ci
npm run typecheck
npm run test
npm run build
```

### PostgreSQL 16 (Triggers Append-Only & M5–M7)
```bash
export MEDUSA_TEST_POSTGRES_URL="postgresql+psycopg://medusa:<sua-senha>@127.0.0.1:5432/medusa"
alembic upgrade head
alembic check
pytest -o addopts="" -v tests/test_postgres*_optional.py
```

</details>

---

## 🔐 Governança & Artefatos Congelados

<details>
<summary><strong>📌 Regras de integridade e documentos principais</strong></summary>

1. Dados públicos/não sintéticos bloqueados por padrão (`MEDUSA_ALLOW_NON_SYNTHETIC_DATA=false`).
2. Artefatos congelados preservados:
   - `src/medusa/biology/integrated/coupled.py` e `__init__.py`
   - `data/GSE134986/analysis/historical-strict/*` e `loso-outlier-check/*`
   - `data/GSE134986/reports/empirical_ri14_bifurcation_and_robust_gls.json`
3. Inventário e consolidação completos: [`docs/230_medusa_architecture_inventory_and_contracts_m1.md`](docs/230_medusa_architecture_inventory_and_contracts_m1.md) e [`docs/237_medusa_final_consolidation_m1_to_m7.md`](docs/237_medusa_final_consolidation_m1_to_m7.md).

</details>

---

## 🤖 Desenvolvimento Assistido por IA & Papel do Autor

Este projeto foi desenvolvido com **engenharia assistida por Inteligência Artificial (AI-Assisted Software Engineering)**:
- **Papel humano (Autor):** formulação científica, definição dos limites epistêmicos e bloqueios não clínicos (`G5`), escolha dos benchmarks em R e do dataset `GSE134986`, validação contínua dos marcos e direção de arquitetura.
- **Papel da IA:** apoio na implementação em Python/FastAPI/SQLAlchemy/React/TypeScript/R, migrações Alembic, pipelines FAIR e redação de testes/documentação.
