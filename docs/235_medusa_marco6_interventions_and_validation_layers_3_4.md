# Doc 235 — MEDUSA Marco 6: Hipóteses de Intervenção (Etapa 13) e Validação Camadas 3–4 / Gates `G0`–`G5` (Etapa 14)

**Data:** 2026-11-14  
**Release de Integração:** `4.104.0-RI15` (Core `4.63.0`, Alembic head `0044_multiomics_bioinformatics_registry`)  
**Pacote Principal:** [src/medusa/interventions/](src/medusa/interventions/__init__.py)

---

## 1. Resumo Executivo

O **Marco 6** implementa as **Etapas 13 (Intervention Hypotheses & Safety-First Evaluation)** e **14 (Validation Layers 3–4 & Promotion Gates `G0`–`G5`)** sobre o Data Core append-only da MEDUSA e exportação FAIR (`W3C PROV-O` JSON-LD/Turtle e `RO-Crate 1.1`), preservando integralmente os limites científicos e regulatórios da plataforma (`clinical_use_authorized = False`, `therapeutic_recommendation_authorized = False`, `rejuvenation_claim_authorized = False`).

---

## 2. Etapa 13 — Registro Estruturado e Avaliação de Segurança de Hipóteses de Intervenção

Implementado em [catalog.py](src/medusa/interventions/catalog.py), [contracts.py](src/medusa/interventions/contracts.py) e [engine.py](src/medusa/interventions/engine.py):

1. **Camada 1 — Escopo, Alvos e Mapa de Off-Targets / Spillover Interorgânico:**
   - Cataloga **6 modalidades de perturbação computacional** (`metabolic_nutrient_modulation`, `senomorphic_or_senolytic_perturbation`, `mitochondrial_biogenesis_and_qc_modulation`, `epigenetic_or_lineage_stability_modulation`, `ecm_remodeling_and_vascular_support`, `neuro_endocrine_or_immune_axis_modulation`).
   - Valida alvos contra os **12 mecanismos (`AGE-01`–`AGE-12`)**, **8 órgãos (`ORG-BRAIN`–`ORG-IMMUNE`)** e **16 domínios (`DOM-001`–`DOM-016`)**, identificando automaticamente órgãos acoplados (`coupled_spillover_organs_to_monitor`) via compartilhamento de domínios companheiros.
   - Mantém `selectivity_index_assumption` explicitamente rotulado como `"assumed_prior_not_measured"`.
2. **Camada 2 — Tela Contrafactual In-Silico (Opcional, via RK4 compartilhado):**
   - Pode acoplar qualquer dos 17 módulos mecanicistas existentes (4 celulares do Marco 4 + 13 fisiológicos do Marco 5) via `integrate_rk4` sem duplicar solucionadores ODE.
   - Executa cenários *baseline* vs. multiplicadores limitados e rotula todas as saídas como `epistemological_status = "simulated"`, `counterfactual_hypothesis_only = True`, `supports_prescribing = False`.
3. **Camada 3 — Governança de Segurança (`docs/07_safety_governance.md`), Evidência Negativa e Bloqueios:**
   - Avalia os **11 domínios de risco adverso/durabilidade**: `loss_of_cell_identity`, `genomic_instability`, `tumorigenicity_abnormal_proliferation`, `immune_reaction`, `fibrosis`, `ectopic_tissue`, `arrhythmogenesis`, `organ_toxicity`, `impaired_barrier_or_vascular_integration`, `transient_benefit` e `lack_of_durability`.
   - Impõe avaliação obrigatória por modalidade e órgão-alvo (ex.: `arrhythmogenesis` quando `ORG-HEART` está envolvido; `loss_of_cell_identity` e `tumorigenicity_abnormal_proliferation` em modulação epigenética).
   - Exibe **integralmente** itens em `negative_and_contradictory_evidence` e bloqueia hipóteses diante de evidência nula/adversa replicada, alegações causais sem evidência de perturbação/resgate, `intended_use != "research_exploration"` ou padrões proibidos (`FORBIDDEN_CLAIM_PATTERNS`: prescrição terapêutica, protocolo clínico, cura universal ou "rejuvenescimento sistêmico").
4. **Camada 4 — Governança & Persistência:**
   - Em `Etapa 13`, `calibration_gate.status` é sempre `"blocked"`, exigindo passagem subsequente pela **Etapa 14**.

---

## 3. Etapa 14 — Motor das Camadas 3–4 e Adjudicação dos Gates `G0`–`G5`

Conecta-se nativamente ao Data Core (`ModelVersion`, `Dataset`, `ValidationRun`, `BiologicalModuleRun`, `TranscriptomicsAnalysis`, `MultiOmicsAnalysis` e `EvidenceClaim`) para julgar promoção rigorosa:

- **`G0` (Escopo):** `intended_use == "research_exploration"`, objetivo declarado, bloqueio de termos clínicos/rejuvenescimento, exigência de perturbação para inferência causal.
- **`G1` (Integridade dos Dados):** Integridade SHA-256 de simulações/hipóteses vinculadas e `access_status == "approved"` para datasets não sintéticos.
- **`G2` (Validação Computacional — Camadas 1–2):** Verificação matemática/determinística explícita ou via `BiologicalModuleRun` íntegro.
- **`G3` (Validação Interna e Anti-Vazamento — Camada 3):** Bloqueia divisão por linha repetida (`row_or_sample_only` com medidas repetidas), pré-processamento fora de `training`, falta de calibração/análise de resíduos/limites OOD ou falhas em `ValidationRun` vinculado.
- **`G4` (Concordância Biológica Além de mRNA & Replicação Externa — Camada 4):**
  - Bloqueia dados puramente sintéticos (`synthetic_only_source = True`) e proxies isolados (`mrna_only_proxy`, `simulated_proxy_only`).
  - Exige leitura ortogonal compatível em contexto (`protein_abundance_or_activity`, `physiological_functional_assay`, `histopathology_or_imaging` ou `survival_or_resilience_endpoint`), replicação externa independente (`cohorts >= 1`, `labs >= 1` com ensaio/evidência independente), avaliação interespécie/plataforma e heterogeneidade por subgrupo.
  - Se leituras negativas/contraditórias forem equivalentes ou superiores às concordantes, classifica `evidence_strength = "contradictory"` e bloqueia `G4`.
- **`G5` (Utilidade, Segurança e Conformidade Regulatória):** Permanece **sempre `"blocked"`** na versão de pesquisa (`clinical_use_authorized = False`; futura transição médica no Brasil exigiria avaliação como SaMD sob **ANVISA RDC 657/2022** e aprovação ética).

---

## 4. Endpoints Expotos & Exportação FAIR

- `GET /biology/interventions/catalog` — Taxonomia de modalidades, 11 domínios de risco, 4 camadas e critérios `G0`–`G5`.
- `POST /biology/interventions/hypotheses/run` — Registra e avalia hipótese de intervenção (Etapa 13).
- `POST /biology/validation-layers/evaluate` — Adjudica Camadas 3–4 e Gates `G0`–`G5` (Etapa 14).
- `GET /biology/interventions/runs`, `/runs/{run_id}`, `/runs/{run_id}/lineage` — Leitura, auditoria SHA-256 e linhagem semântica Data Core.
- `GET /fair/interventions/runs/{run_id}/prov?format=jsonld|turtle` e `/fair/interventions/runs/{run_id}/ro-crate` — Exportação W3C `PROV-O` e `RO-Crate 1.1`.

