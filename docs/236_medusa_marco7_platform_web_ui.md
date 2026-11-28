# MEDUSA — Marco 7 (Etapa 15): Plataforma & UI TypeScript (`apps/web`)

- **Core:** `4.63.0` (`VERSION.txt`)
- **Integration Release:** `4.104.0-RI15` (`INTEGRATION_VERSION.txt`)
- **Schema Head:** `0044_multiomics_bioinformatics_registry`
- **Status Clínico / Regulatório:** **Não autorizado para uso clínico** (`clinical_use = False`, `calibration_gate = "blocked"`, `G5 = "blocked"` sob ANVISA RDC 657/2022).

---

## 1. Visão Geral

O **Marco 7 (Etapa 15)** entrega a interface web TypeScript/React (`apps/web`) consumindo a API FastAPI do `MEDUSA_RI4` via proxy de desenvolvimento/preview (`/api` -> backend) e suporte explícito a CORS configurável no backend (`MEDUSA_CORS_ORIGINS` em `src/medusa/api/main.py`).

A interface materializa visualmente as regras epistemológicas de `docs/229_medusa_scientific_specification_v1.md`:

1. **Barra Permanente de Bloqueio Regulatório (`GovernanceBanner`):** exibe em todas as telas `clinical_use: false`, `calibration_gate: blocked` e `G5: permanently blocked (ANVISA RDC 657/2022 SaMD)`.
2. **Separação Explícita dos 5 Tipos de Conhecimento (`EpistemicBadge`):**
   - **Observed Measurement** (`OBS`, esmeralda): medições reais ou manifestos; valores ausentes permanecem explicitamente como `not_measured` (nunca convertidos silenciosamente em zero).
   - **Derived Statistic / QC** (`DRV`, azul): contrastes externos, auditorias Layer 3 e métricas estatísticas derivadas.
   - **Estimated Parameter / CI** (`EST`, âmbar): parâmetros estimados e screening de sensibilidade local sob limites sintéticos.
   - **Simulated Model Output** (`SIM`, violeta): trajetórias RK4 ODE de módulos celulares/fisiológicos, sempre rotuladas com a faixa **`SIMULATED TRAJECTORY — NOT A BIOLOGICAL MEASUREMENT`**.
   - **Mechanistic Hypothesis** (`HYP`, magenta) + **Governance / Gate** (`GOV`, carmesim): hipóteses especulativas de intervenção (Etapa 13) e matriz de portões `G0`–`G5` (Etapa 14).

---

## 2. Estrutura de `apps/web` e Painéis Implementados

| Arquivo | Papel | Endpoints Consumidos |
| :--- | :--- | :--- |
| `src/api/client.ts` | Cliente HTTP tipado (`MedusaApiClient`), sessão JWT em `sessionStorage`, leitura de XML/Turtle/JSON-LD e imagens JPEG autenticadas (`Blob` + `ObjectURL`). | `POST /auth/token`, `GET /auth/me`, todos os routers |
| `src/components/panels/OverviewPanel.tsx` | Saúde da API, login JWT, taxonomia dos 5 níveis epistêmicos, status FAIR e snapshot de domínios/mecanismos/datasets. | `GET /`, `GET /fair/status`, `GET /domains`, `GET /mechanisms`, `GET /datasets` |
| `src/components/panels/OrganAtlasPanel.tsx` | Galeria autenticada dos 8 órgãos (`AuthenticatedImage`), cobertura dos 16 domínios `DOM-001..016`, avaliador interativo de `DomainState(t)` com detecção de `not_measured` e prova de nulidade de `organ_age_estimate` / `biological_age`. | `GET /biology/organs/atlas`, `GET /biology/organs/atlas/{id}/visual`, `POST /biology/organs/domain-state/evaluate`, `GET /fair/organs/atlas/ro-crate` |
| `src/components/panels/SimulatorsPanel.tsx` | Seletor unificado dos módulos 4 camadas celulares (Marco 4) e teciduais/orgânicos/inter-órgãos (Marco 5), gráfico SVG multi-série com watermark sintético (`TrajectoryChart`), sensibilidade local, inspeção SBML/CellML e PROV-O / RO-Crate 1.1. | `GET /biology/cellular/modules*`, `GET /biology/physiology/modules`, `POST /biology/{cellular,physiology}/.../run`, `/sbml`, `/cellml`, `/fair/*/runs/{id}/{prov,ro-crate}` |
| `src/components/panels/OmicsPanel.tsx` | Catálogo das 8 modalidades bioinformáticas (Etapa 7) com cobertura ativa no banco (`8/8`), piloto `GSE134986`, comparação `historical-strict` vs `modern-reanalysis`, tabela interativa `RI6–RI15` com verificação SHA-256 do bundle `RI5`, alerta explícito `HEK293T != human organs`, análises multi-ômicas/transcriptômicas e inspeção JSON de auditorias. | `GET /bioinformatics/modalities`, `GET /bioinformatics/workflows`, `GET /bioinformatics/analyses`, `GET /biology/transcriptomics*`, `GET /biology/transcriptomics/gse134986/ri-reports*` |
| `src/components/panels/InterventionsPanel.tsx` | Construtor de hipóteses de intervenção (Etapa 13), matriz das 11 áreas de risco (`docs/07`), detecção de spillover inter-orgânico acoplado, evidência negativa e bloqueio de alegações proibidas. | `GET /biology/interventions/catalog`, `POST /biology/interventions/hypotheses/run`, `GET /biology/interventions/runs`, `/fair/interventions/runs/{id}/*` |
| `src/components/panels/ValidationGatesPanel.tsx` | Avaliador Etapa 14 (Camadas 3 e 4) integrado ao Validation Lab, matriz de portões `G0`–`G5` (`G5` sempre `blocked`) e inspeção de `BiologicalRunLink` + artefatos FAIR. | `POST /biology/validation-layers/evaluate`, `GET /validation-protocols`, `GET /validation-runs`, `GET /biology/interventions/runs/{id}/lineage` |
| `src/components/panels/EvidenceSynthesisPanel.tsx` | **Painel 7 (`7. Evidence & Synthesis (M2)`)**: registro de estudos, fontes e claims adjudicados; grafo biológico candidato (`candidate_route_only`, não causal); benchmarks sintéticos REML (`V4.27`) e verossimilhança de perfil (`V4.28`) com bloqueio clínico/pooling; matriz externa de scripts R (`V4.26`–`V4.41`, `RI4-HIST`/`MOD`) com verificação **8/8** quando os pacotes R estão instalados e bloqueio fail-closed caso algum falte (`useArtifactAction` unificado nos Painéis 1–7). | `GET /studies`, `GET /evidence-sources`, `GET /evidence-claims`, `GET /biological-network/graph`, `GET /biological-network/evidence-synthesis/variance-component-benchmarks`, `GET /biological-network/evidence-synthesis/profile-likelihood-benchmarks`, `GET /biological-network/evidence-synthesis/r-reference-checks` |

---

## 3. Como Executar Localmente (Desenvolvimento ou Preview)

### 3.1 Subir o Backend FastAPI

```bash
export DATABASE_URL="sqlite:///./medusa_dev.db"
export MEDUSA_JWT_SECRET_KEY="troque-para-segredo-local-seguro-de-32-caracteres"
$HOME/.venvs/medusa/bin/alembic upgrade head
$HOME/.venvs/medusa/bin/python scripts/seed_demo.py
# Ou povoamento completo (8/8 modalidades multi-ômicas, GSE134986 RI6-RI15 e Marco 2):
$HOME/.venvs/medusa/bin/python scripts/populate_dev_workbench.py --db-url "sqlite:///./medusa_dev.db"
$HOME/.venvs/medusa/bin/python scripts/create_user.py researcher --role researcher  # solicita senha interativamente (>= 12 chars)
$HOME/.venvs/medusa/bin/uvicorn medusa.api.main:app --host 127.0.0.1 --port 8000
```

Variável opcional de CORS: `MEDUSA_CORS_ORIGINS` (lista separada por vírgula; padrão local inclui `http://127.0.0.1:5173`, `http://localhost:5173`, `http://127.0.0.1:4173`, `http://localhost:4173`).

### 3.2 Subir a UI TypeScript (`apps/web`)

```bash
cd apps/web
npm install
npm run dev      # http://127.0.0.1:5173 com proxy /api -> http://127.0.0.1:8000
```

Para build de produção e testes unitários/de contrato:

```bash
cd apps/web
npm run typecheck
npm run test
npm run build
npm run preview  # http://127.0.0.1:4173 com proxy /api -> http://127.0.0.1:8000
```
