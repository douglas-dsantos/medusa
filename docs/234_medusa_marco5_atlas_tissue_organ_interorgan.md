# MEDUSA Marco 5 — Atlas dos 8 Órgãos e Modelos Fisiológicos de Tecidos, Órgãos & Interorgânica (Etapas 10–12)

Este documento registra a entrega do **Marco 5 (Etapas 10, 11 e 12)** preservando integralmente o núcleo histórico `4.63.0`, o catálogo RI1 `/biology/modules` (`10` módulos), os `3` modelos integrados congelados (`MQC`, `mtUPR/ISR`, `MQC–mtUPR/ISR`), os `4` módulos celulares do Marco 4, a migração Alembic `0044_multiomics_bioinformatics_registry` e a fronteira epistêmica estrita (`clinical_use_authorized = False`, `calibration_gate.status = "blocked"`).

## 1. Etapa 11 (Fundação do Atlas): Atlas dos 8 Órgãos & `DomainState(t)` (`src/medusa/physiology/atlas.py`)

O acervo visual de 8 ilustrações anatômicas foi incorporado de forma determinística e verificada por SHA-256 em `assets/organs/` (a partir das ilustrações locais de referência):

| Organ ID | Código / Módulo | Domínios Primários (`DOM`) | Domínios Companheiros | Ilustração (`assets/organs/`) | SHA-256 Verificado |
|---|---|---|---|---|---|
| `ORG-BRAIN` | `brain` (`organ_brain`) | `DOM-001` | `DOM-015` | `brain.jpeg` (`cerebro.jpeg`, `1200x1040`) | `42a293e308b38d216df194f88d3514b27d7b4f71a467fa136cb28d2cb6c3b55d` |
| `ORG-HEART` | `heart` (`organ_heart`) | `DOM-002`, `DOM-003` | — | `heart.jpeg` (`coracao.jpeg`, `1802x1752`) | `0d10b3e60592ebffeae653c72cf689bf9e6f6cbbc8a4958dedf139517acb9975` |
| `ORG-LIVER` | `liver` (`organ_liver`) | `DOM-005` | `DOM-008` | `liver.jpeg` (`figado.jpeg`, `2048x2007`) | `9305a8446243185104f01ec31afec46462031caffb49f3a3fd581d36c5e71720` |
| `ORG-MUSCLE` | `muscle` (`organ_muscle`) | `DOM-009` | `DOM-010` | `skeletal_muscle.jpeg` (`musculos.jpeg`, `2048x1230`) | `be03108d06da68628206c9a7c5aa05fd0a76883da159fe683b4037ea4da6ddd2` |
| `ORG-LUNGS` | `lungs` (`organ_lungs`) | `DOM-004` | — | `lungs.jpeg` (`pulmoes.jpeg`, `2048x1287`) | `fc126a9fd6853eaf520487bd40e8eec41b39ce88324b650f14fde5898a77bb91` |
| `ORG-KIDNEYS` | `kidneys` (`organ_kidneys`) | `DOM-006` | — | `kidneys.jpeg` (`rins.jpeg`, `1561x1392`) | `863a1d1fae6f5166aeababb0a333997caf6e6944e293436eaa0aacd92b2fdaae` |
| `ORG-ENDOCRINE` | `endocrine` (`organ_endocrine`) | `DOM-007`, `DOM-013` | `DOM-014` | `endocrine_system.jpeg` (`Sistema endócrino.jpeg`, `2048x2047`) | `6118d5944913edf2eea6d08aa8dc05796dda9ac0e49e4916834b694f398b970e` |
| `ORG-IMMUNE` | `immune` (`organ_immune`) | `DOM-012`, `DOM-016` | `DOM-008`, `DOM-011` | `immune_system.jpeg` (`sistema imune.jpeg`, `1440x1226`) | `0c1b1c9105502b2c50aac6678f89eb5ef47c140ab75af712a5c2fa84a38ff41d` |

- **Cobertura integral dos `16` domínios (`DOM-001..DOM-016`):** verificada programaticamente em `/biology/organs/atlas`.
- **Contrato `DomainState(t) = {F, S, M, C, ECM, H, R, Q}`:** separação estrita entre valores `observed` e `simulated`, preenchimento explícito de ausências como `"not_measured"` (nunca zero silencioso), exigência de protocolo longitudinal/perturbação para `R` e proibição permanente de `"organ_age_estimate"` ou escores compostos não validados.

## 2. Etapa 10 — Microambiente Tecidual & ECM (`tissue_microenvironment`)

- Modela dinamicamente via **RK4** (`integrate_rk4` compartilhado) o acoplamento entre `functional_parenchyma`, `ecm_stiffness_crosslink` (`EXT-AGE-01` rastreado fora dos 12 hallmarks canônicos), `vascular_perfusion`, `paracrine_sasp_burden` e `fibrotic_scar`.
- **Guardas epistêmicas (Camada 3):** bloqueia inferência de rigidez mecânica apenas por assinatura de mRNA, exige controle de composição celular e segurança/biocompatibilidade (*Atala et al.*) e impede reivindicações de regeneração tecidual baseadas apenas em sobrevivência celular ou marcadores moleculares (`Princípios #4 e #5` da Carta Científica).

## 3. Etapa 11 — 8 Modelos Fisiológicos de Órgãos (`organ_*`)

- Fábrica parametrizada de 8 modelos compartilhando integração RK4, triagem local de sensibilidade e persistência no Data Core (`biological_module_runs`, `biological_run_links`, `model_versions`).
- Captura explicitamente o **mascaramento compensatório de Guyton (*Hall & Hall*)**: o ganho compensatório `H` preserva temporariamente a saída aparente enquanto impõe custo de remodelamento/fibrose estrutural e emite `compensatory_masking_detected` / `compensatory_masking_gap`.
- Rastreia riscos específicos de segurança por órgão (ex.: arritmogênese cardíaca, hiperfiltração/fibrose renal, viés clonal hematopoiético, perda de tolerância imunológica).

## 4. Etapa 12 — Comunicação Interorgânica & Trade-Offs Sistêmicos (`interorgan_*`)

- **4 eixos dinâmicos acoplados por mediadores:**
  1. `interorgan_cardiorenal` (`ORG-HEART` <-> `ORG-KIDNEYS`, RAAS / pressão de perfusão / peptídeos natriuréticos)
  2. `interorgan_liver_muscle_endocrine` (`ORG-LIVER` <-> `ORG-MUSCLE` <-> `ORG-ENDOCRINE`, eixo glicose-insulina-miocinas/FGF21)
  3. `interorgan_gut_immune_brain` (`ORG-IMMUNE` / `DOM-008` <-> `ORG-BRAIN`, barreira mucosa-citocinas-BBB-tônus vagal)
  4. `interorgan_cardiopulmonary` (`ORG-LUNGS` <-> `ORG-HEART`, entrega de O2 / resistência vascular pulmonar)
- **Guardas epistêmicas:** bloqueio de transitividade causal por alcançabilidade topológica (`causal_transitivity_from_topology_blocked`), exigência de perturbação/resgate contextual e detecção automática de **trade-offs interorgânicos / custo alostático sistêmico** (`Princípio #6`: benefício em um órgão != benefício no organismo).

## 5. Endpoints & Interoperabilidade (`SBML L3V2`, `CellML 2.0`, `PROV-O`, `RO-Crate 1.1`)

- **Atlas:** `GET /biology/organs/atlas`, `GET /biology/organs/atlas/{organ_key}`, `GET /biology/organs/atlas/{organ_key}/visual`, `POST /biology/organs/domain-state/evaluate`
- **Catálogo & XML:** `GET /biology/physiology/modules`, `GET /biology/physiology/modules/{module_code}`, `.../sbml`, `.../cellml`
- **Execução & Linhagem:** `POST /biology/physiology/tissue/run`, `POST /biology/physiology/organs/{organ_code}/run`, `POST /biology/physiology/interorgan/{axis_code}/run`, `GET /biology/physiology/runs`, `GET /biology/physiology/runs/{run_id}`, `GET /biology/physiology/runs/{run_id}/lineage`
- **FAIR:** `GET /fair/organs/atlas/ro-crate`, `GET /fair/physiology/runs/{run_id}/prov`, `GET /fair/physiology/runs/{run_id}/ro-crate`

