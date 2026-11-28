# MEDUSA Research Platform

> **Protótipo de Pesquisa Científica Não Clínico (`clinical_use_authorized = false`)**  
> Este sistema **não realiza diagnóstico clínico, prescrição terapêutica, predição clínica individual ou cálculo de idade biológica**.  
> O gate regulatório **`G5` (Uso Clínico / SaMD — ANVISA RDC 657/2022)** permanece bloqueado por desenho em todas as rotas.

Plataforma modular científica (`core_version = 4.63.0`, `integration_release = 4.104.0-RI15`, esquema relacional Alembic head `0044_multiomics_bioinformatics_registry`) para pesquisa mecanística, bioinformática multi-ômicas, modelagem multiescala (celular, tecidual, órgãos e eixos interorgânicos), hipóteses experimentais de intervenção, validação externa e proveniência FAIR (`RO-Crate 1.1` + `W3C PROV-O`).

---

## Visão Geral dos 7 Marcos (Etapas 1–15)

| Marco | Etapas | Escopo Implementado | Principais Caminhos |
|---|---|---|---|
| **Marco 1 — Fundação** | 1–4 | Especificação científica, arquitetura monólito modular, Data Core append-only, segurança JWT/Argon2/RBAC e exportador FAIR `RO-Crate 1.1` + `W3C PROV-O` | [`src/medusa/api/main.py`](src/medusa/api/main.py), [`src/medusa/domain/`](src/medusa/domain/), [`src/medusa/fair/`](src/medusa/fair/), [`docs/229_medusa_scientific_specification_v1.md`](docs/229_medusa_scientific_specification_v1.md) |
| **Marco 2 — Evidência e Estatística** | 5–6 | Registro de estudos/evidências, elegibilidade, preflight, síntese meta-analítica REML, dependência entre efeitos, multinível e benchmarks em R | [`src/medusa/domain/evidence_synthesis.py`](src/medusa/domain/evidence_synthesis.py), [`scripts/`](scripts/) |
| **Marco 3 — Bioinformática & Multi-Ômicas** | 7 | Workflow reprodutível `GSE134986` (`RI4.8`), motor de atenuação `0.9.0-ri15` + 7 adaptadores ômicos (`genomics`, `epigenomics`, `proteomics`, `metabolomics`, `lipidomics`, `single_cell`, `spatial_omics`) | [`src/medusa/transcriptomics/`](src/medusa/transcriptomics/), [`src/medusa/bioinformatics/`](src/medusa/bioinformatics/) |
| **Marco 4 — Mecanismos & Célula** | 8–9 | Modelo acoplado `MQC–mtUPR/ISR` (`RI5–RI15`), exportação `SBML L3V2` + `CellML 2.0`, e 4 módulos celulares de 4 camadas (`autophagy_flux`, `dna_repair_ddr`, `epigenetic_remodeling`, `stem_cell_dynamics`) | [`src/medusa/biology/`](src/medusa/biology/), [`src/medusa/mechanistic/`](src/medusa/mechanistic/), [`src/medusa/cellular/`](src/medusa/cellular/) |
| **Marco 5 — Tecidos, Órgãos & Interorgânica** | 10–12 | Atlas anatômico de 8 órgãos com SHA-256 verificável (`assets/organs/`), cobertura `16/16` domínios (`DomainState(t)`), 13 módulos fisiológicos de 4 camadas + eixos endócrino/metabólico/imune/vascular | [`src/medusa/physiology/`](src/medusa/physiology/), [`assets/organs/`](assets/organs/) |
| **Marco 6 — Intervenções & Validação** | 13–14 | Registro de hipóteses de intervenção com seletividade/off-targets e triagem contrafactual RK4; validação Camadas 3–4 e Gates `G0`–`G5` com bloqueio anti-vazamento e `G5` bloqueado | [`src/medusa/interventions/`](src/medusa/interventions/), [`src/medusa/validation/`](src/medusa/validation/) |
| **Marco 7 — Plataforma & Workbench Web** | 15 | Interface React 18 + TypeScript + Vite (`apps/web`, Painéis 1–7 incluindo `OmicsPanel` RI6–RI15 e `EvidenceSynthesisPanel`) com separação epistemológica explícita dos 5 tipos de conhecimento e proxy `/api` | [`apps/web/`](apps/web/), [`docs/236_medusa_marco7_platform_web_ui.md`](docs/236_medusa_marco7_platform_web_ui.md) |

---

## Início Rápido Local (Backend + Frontend em Um Comando)

O script [`scripts/run_local_platform.sh`](scripts/run_local_platform.sh) funciona a partir de qualquer diretório, aplica as migrações Alembic (`alembic upgrade head`), executa o bootstrap idempotente (domínios, fixtures sintéticas `DATASET-SYN-001` e usuário operador local se ainda não existir) e sobe simultaneamente o backend FastAPI e o frontend Vite:

```bash
chmod +x scripts/run_local_platform.sh
./scripts/run_local_platform.sh
```

Opções úteis:

```bash
./scripts/run_local_platform.sh --username researcher --role researcher --api-port 8000 --web-port 5173 --with-gse134986
```

A flag `--with-gse134986` executa ainda `scripts/populate_dev_workbench.py`, povoando de forma idempotente todas as **8 modalidades bioinformáticas**, as auditorias `GSE134986` (`RI6–RI15`), demos celulares/fisiológicas/intervenção e o registro Marco 2 (estudos, fontes, claims, grafo candidato e benchmarks REML / profile likelihood).

Para automações não interativas, defina `MEDUSA_BOOTSTRAP_PASSWORD` com pelo menos 12 caracteres ou passe `--skip-user` se o usuário já existir no banco.

Após subir:
- **Web Workbench (Marco 7):** `http://127.0.0.1:5173`
- **API OpenAPI / Swagger:** `http://127.0.0.1:8000/docs`
- **API Health Root:** `http://127.0.0.1:8000/`

### Execução Manual (Passo a Passo)

No diretório raiz do repositório (`MEDUSA_RI4`):

```bash
cp .env.example .env
# Edite .env com DATABASE_URL e MEDUSA_JWT_SECRET_KEY aleatório (>= 32 caracteres)

alembic upgrade head
python scripts/bootstrap_local.py --username researcher --role researcher
uvicorn medusa.api.main:app --host 127.0.0.1 --port 8000
```

Em outro terminal:

```bash
cd apps/web
npm ci
npm run dev
```

---

## Stack Containerizada (Docker Compose: PostgreSQL 16 + FastAPI + Nginx)

O arquivo [`docker-compose.yml`](docker-compose.yml) orquestra três serviços com healthchecks encadeados:
1. **`postgres`**: PostgreSQL 16 (`medusa-postgres`) com volume persistente `medusa_postgres_data`.
2. **`api`**: Imagem Python built a partir de [`Dockerfile`](Dockerfile), executando `alembic upgrade head`, bootstrap idempotente de seeds/domínios e `uvicorn medusa.api.main:app`.
3. **`web`**: Build multi-estágio Vite ([`apps/web/Dockerfile`](apps/web/Dockerfile)) servido por Nginx ([`apps/web/nginx.conf`](apps/web/nginx.conf)) com proxy reverso `/api/` -> `http://api:8000/`.

Antes de subir em qualquer ambiente compartilhado, defina segredos próprios em `.env` (`POSTGRES_PASSWORD` e `MEDUSA_JWT_SECRET_KEY` aleatório >= 32 caracteres sem `CHANGE-ME` ou `REPLACE`):

```bash
docker compose config
docker compose up --build -d
```

Após saudável, o Web Workbench responderá em `http://127.0.0.1:${MEDUSA_WEB_PORT:-8080}` e criará o usuário inicial com:

```bash
docker compose exec api python scripts/create_user.py researcher --role researcher
```

---

## Verificação e Suíte de Testes

### Backend (SQLite isolado + verificações contratuais)

```bash
pytest -o addopts="" --tb=short
python scripts/verify_biology_integration.py
python scripts/verify_transcriptomics_integration.py
```

### Frontend (`apps/web`)

```bash
cd apps/web
npm run typecheck
npm run test
npm run build
```

### PostgreSQL 16 Real (Migrações, Triggers Append-Only & M5–M7)

Exporte `MEDUSA_TEST_POSTGRES_URL` apontando para um banco PostgreSQL 16 já migrado (`alembic upgrade head`) e execute os 14 módulos opcionais (`tests/test_postgres*_optional.py`):

```bash
export MEDUSA_TEST_POSTGRES_URL="postgresql+psycopg://medusa:<sua-senha>@127.0.0.1:5432/medusa"
alembic upgrade head
alembic check
pytest -o addopts="" -v tests/test_postgres*_optional.py
```

---

## Política de Artefatos Congelados & Governança

1. Permanecem congelados e inalterados:
   - `src/medusa/biology/integrated/coupled.py` e `__init__.py`
   - `data/GSE134986/analysis/historical-strict/*` e `loso-outlier-check/*`
   - `data/GSE134986/reports/empirical_ri14_bifurcation_and_robust_gls.json`
   - `data/GSE134986/api_bundles/GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip` (`sha256`: `1c17d8b952f4afdf01ed11b441998a0968a12d897ea8870cb31dd5ca064747cc`)
2. Dados públicos/não sintéticos são bloqueados por padrão (`MEDUSA_ALLOW_NON_SYNTHETIC_DATA=false`).
3. Inventário detalhado por pacote e contrato: [`docs/230_medusa_architecture_inventory_and_contracts_m1.md`](docs/230_medusa_architecture_inventory_and_contracts_m1.md) e [`docs/237_medusa_final_consolidation_m1_to_m7.md`](docs/237_medusa_final_consolidation_m1_to_m7.md).
