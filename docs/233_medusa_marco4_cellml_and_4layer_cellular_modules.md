# MEDUSA Marco 4 — Interoperabilidade CellML 2.0 e Módulos Celulares Completos de 4 Camadas

Este documento registra a entrega do **Marco 4 (Etapas 8 e 9)** mantendo integralmente preservados o núcleo histórico `4.63.0`, o catálogo base `/biology/modules` (`10` módulos RI1), os `3` modelos integrados congelados (`MQC`, `mtUPR/ISR`, `MQC–mtUPR/ISR`), e o limite epistêmico rigoroso (`clinical_use_authorized = False`, `calibration_gate.status = "blocked"`).

## 1. Etapa 8 — Interoperabilidade CellML 2.0 (`src/medusa/mechanistic/cellml.py`)

Complementa o suporte pré-existente de `SBML L3V2 Core` (`sbml.py`) com exportação e importação determinísticas no subconjunto restrito de ODEs por ação das massas em **CellML 2.0** (`http://www.cellml.org/cellml/2.0#` + `MathML`):

- **Rotas adicionadas em `src/medusa/api/main.py`:**
  - `POST /mechanistic-models/import-cellml`: validação de limite (`<= 1 MB`), bloqueio explícito de `<!DOCTYPE>`, `<!ENTITY>` e `<import>` externos, reconstrução de equações `flux_<reaction_id>` e diferenciais `<diff><bvar><ci>time</ci></bvar>`, mais validação dimensional (`units.py`) antes de persistir em `mechanistic_models`.
  - `GET /mechanistic-models/{model_id}/cellml`: exportação em `application/cellml+xml` com definições dimensionais derivadas de `parse_unit`.
- **FAIR `W3C PROV-O`:** `GET /fair/mechanistic-runs/{run_id}/prov` (`jsonld` e `turtle`) cobrindo `MechanisticRunRecord`, `MechanisticModelRecord`, `Dataset` e agente do pesquisador.

## 2. Etapa 9 — Arquitetura Unificada de 4 Camadas (`src/medusa/cellular/`)

Em vez de duplicar código por mecanismo, o pacote `src/medusa/cellular/` implementa um motor compartilhado (`core.py`, `contracts.py`) parametrizado por especificações formais (`modules.py`):

1. **Camada 1 (`layer_1_structural_context` — `declared_context`):**
   Contexto biológico tipado (`species`, `tissue`, `cell_type`, `model_system`, `condition`), validação de códigos de mecanismo (`AGE-01..09`) e domínios (`DOM-001..016`), e grafo estrutural de compartimentos sem inferência causal por alcançabilidade topológica.
2. **Camada 2 (`layer_2_mechanistic_dynamics` — `simulated`):**
   Integração determinística **RK4 de passo fixo** (`dt <= 0.05`, máximo `100.000` passos) sobre proxies normalizados `[0, 1]`, diagnóstico de balanço/conservação por módulo, triagem local de sensibilidade por diferenças finitas centradas (`practical_identifiability_assessed = False`), e exportação de esqueleto linearizado em **SBML L3V2** e **CellML 2.0**.
3. **Camada 3 (`layer_3_evidence_and_assay_qc` — `derived`):**
   Auditoria contextual de `EvidenceRecord` (exigência de perturbação/resgate para alegações causais) somada a regras específicas contra erros interpretativos conhecidos na literatura:
   - **`autophagy_flux` (`AGE-05`):** discrimina acúmulo de autofagossomos por indução vs bloqueio lisossomal/de fusão e bloqueia alegações de fluxo baseadas apenas em marcadores estáticos (`static_lc3_p62_cannot_infer_autophagic_flux`).
   - **`dna_repair_ddr` (`AGE-01`, `AGE-02`):** saturação Michaelis-Menten de BER/NER e NHEJ/HR, acoplamento com sinalização de telômeros (`telomere_uncapping_load`), exigência de controle de ciclo celular S/G2 para HR e bloqueio de alegações de "idade biológica" a partir de taxa de mutação ou focos `gamma-H2AX`.
   - **`epigenetic_remodeling` (`AGE-03`):** acoplamento de reserva de cofatores (`SAM/alpha-KG/NAD+`), deriva de manutenção de heterocromatina/eucromatina, controle de deconvolução celular e bloqueio incondicional de alegações de idade biológica/rejuvenescimento por relógios epigenéticos (`epigenetic_clock_age_claims_blocked = True`).
   - **`stem_cell_dynamics` (`AGE-09`):** balanço entre reservatório quiescente `Q`, ativo `S`, progenitor `P` e exausto `E` (divisão assimétrica vs diferenciação/inflamação de nicho), bloqueio de alegações de potência regenerativa por marcadores de superfície ou assinatura single-cell isolados, e obrigatoriedade de vigilância de estabilidade genômica (critério de segurança de *Atala et al.*).
4. **Camada 4 (`layer_4_governance_and_fair` — `governance`):**
   Registro imutável de `ModelVersion` (`experimental`, digest SHA-256), persistência append-only em `biological_module_runs` + `biological_run_links` (`model_component`, `output_variable`, `input_measurement`, `evidence_context`), `AuditEvent`, `calibration_gate.status = "blocked"` e exposição FAIR em `/fair/cellular/runs/{run_id}/{prov,ro-crate}`.

## 3. Endpoints Adicionados

- `GET /biology/cellular/modules` e `GET /biology/cellular/modules/{module_code}`
- `GET /biology/cellular/modules/{module_code}/sbml` e `GET /biology/cellular/modules/{module_code}/cellml`
- `POST /biology/cellular/autophagy/run`
- `POST /biology/cellular/dna-repair/run`
- `POST /biology/cellular/epigenetic/run`
- `POST /biology/cellular/stem-cell/run`
- `GET /biology/cellular/runs`, `GET /biology/cellular/runs/{run_id}`, `GET /biology/cellular/runs/{run_id}/lineage`
- `GET /fair/mechanistic-runs/{run_id}/prov`, `GET /fair/cellular/runs/{run_id}/prov`, `GET /fair/cellular/runs/{run_id}/ro-crate`

