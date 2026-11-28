# Doc 229 — Especificação Científica Oficial da MEDUSA v1.0 (Etapa 1 / Marco 1)

**Status:** Documento oficial de especificação científica — Marco 1  
**Baseline técnico:** Core `4.63.0` | Extensão integrada `4.104.0-RI15` | Alembic head `0043_transcriptomics_attenuation_audits`  
**Escopo autorizado:** Pesquisa computacional, síntese de evidências e modelagem mecanística exploratória (**uso clínico não autorizado**).

---

## 1. Objetivo Científico Geral e Específicos

### 1.1 Objetivo Geral
Investigar de forma rastreável, reproduzível e multi-escala como alterações moleculares, celulares, teciduais, orgânicas e interorgânicas se relacionam com a perda de capacidade funcional e reserva fisiológica associada ao envelhecimento, avaliando também hipóteses de preservação ou recuperação funcional sem presumir que o envelhecimento possa ser revertido globalmente.

### 1.2 Objetivos Específicos
1. **Estruturar e qualificar evidências científicas** por desenho experimental, espécie, tecido, faixa etária/estágio de vida, risco de viés, resultados negativos e contradições (`domain/`).
2. **Integrar análises estatísticas e bioinformáticas reproduzíveis** com propagação explícita de incerteza, dependência entre estudos e controle de falso positivo/colinearidade (`domain/`, `transcriptomics/`).
3. **Construir e testar modelos mecanísticos** explícitos quanto a identificabilidade estrutural e prática, limitações de desenho experimental e separação rigorosa entre simulação e medida biológica (`mechanistic/`, `biology/integrated/`).
4. **Representar perfis biológicos por escala e por domínio/órgão** sem reduzir biologia complexa a um único "escore universal de idade biológica" não validado (`intelligence/`, `DomainState(t)`).
5. **Avaliar hipóteses de preservação e reparo** somente após rastrear evidências, seletividade, riscos, efeitos fora do alvo e lacunas experimentais, definindo critérios objetivos de validação externa antes de qualquer inferência forte.

---

## 2. Definição Operacional e Distinção Conceitual Obrigatória

A MEDUSA adota como princípio que métricas distintas não podem ser fundidas nem tratadas como sinônimos:

| Conceito | Definição Operacional na MEDUSA | Regra de Interpretação e Proibições |
|---|---|---|
| **Idade cronológica** | Tempo decorrido desde o nascimento ou marco temporal comparável em organismos modelo. | Variável de contexto/estratificação; nunca equivale isoladamente a dano celular ou falha orgânica. |
| **Alterações moleculares** (`molecular`) | Variações medidas em RNA, proteínas, metabólitos, modificações pós-traducionais ou marcas epigenéticas. | **Proibido** inferir atividade enzimática, fluxo metabólico/autofágico, respiração mitocondrial ou patologia tecidual apenas por expressão de mRNA (`04_interpretation_and_limits.md`, `calibration_gate = "blocked"`). |
| **Capacidade funcional** (`F` em `DomainState(t)`) | Desempenho mensurável de uma célula, tecido ou órgão em sua função fisiológica específica (ex.: filtração renal, contratilidade cardíaca, força muscular, OCR basal/máximo). | Requer ensaio funcional direto compatível com o domínio; não é substituível por assinatura transcriptômica. |
| **Reserva fisiológica / Resiliência** (`R`) | Margem de resposta adaptativa e taxa/capacidade de recuperação após estresse ou perturbação controlada (ex.: estresse oxidativo, carga metabólica, protocolo *washout*). | **Nunca** pode ser inferida por uma única medição estática em repouso (`03_biological_domain_atlas.md`); exige dados longitudinais ou desenho de perturbação/recuperação. |
| **Envelhecimento biológico (operacional)** | Processo dinâmico, heterogêneo entre órgãos, tecidos e espécies, caracterizado por acúmulo variável de alterações moleculares/celulares, remodelamento tecidual e alteração de capacidade funcional ou reserva fisiológica ao longo do tempo. | A MEDUSA proíbe explicitamente emitir `"biological_age_estimate"`, `"organ_age_estimate"`, `"organ_health_score"` ou `"rejuvenation_score"` sem validação biológica e externa independente (`registry.py`, `organ_engine.py`). |

---

## 3. Hierarquia Multi-Escala e Primeiro Eixo Biológico Piloto

### 3.1 Cadeia Hierárquica de Representação
```text
Organismo
 └── Sistema
      └── Órgão / Domínio Biológico (DOM-001..DOM-016)
           └── Tecido (microambiente, MEC, vascularização)
                └── Tipo celular (composição, estado celular)
                     └── Compartimento celular (citosol, mitocôndria, lisossomo, núcleo, RE)
                          └── Moléculas (RNA, proteínas, metabólitos, lipídios)
                               └── Processos biológicos & Mecanismos
```
Uma conexão estrutural entre duas moléculas ou órgãos em um grafo representa apenas topologia candidata (`candidate_route_only_not_causal_chain` em `interorgan.py`), nunca prova automática de regulação causal.

### 3.2 Primeiro Eixo Celular Integrado (Piloto Atual)
**Pergunta científica piloto:** *Em quais condições experimentais a disfunção mitocondrial e o bloqueio de importação proteica ativam e atenuam vias de controle de qualidade mitocondrial (MQC) e resposta integrada ao estresse/proteostase (`OMA1 → DELE1 → HRI/ISR` e `mtUPR`), e que desenhos experimentais com medidas proteicas/funcionais seriam necessários para tornar esses parâmetros identificáveis?*

- **Estudo-piloto de bioinformática conectado (`GSE134986`):** Tag-seq 3' em células humanas **`HEK293T`** sob inibição com oligomicina e *knockdown* (`CONTROL`, `OMA1_KD`, `DELE1_KD`, `HRI_KD`; 28 amostras).
- **Limite estrito de extrapolação:** Resultados observados em células `HEK293T` in vitro servem exclusivamente para auditoria reprodutível de bioinformática e análise de atenuamento/planejamento estatístico (`historical-strict`, RI4–RI15); **não representam envelhecimento de órgãos humanos** nem autorizam calibração dos modelos ODE de MQC/mtUPR apenas por RNA (`model_calibration_authorized = False`).

---

## 4. Separação dos Cinco Tipos de Conhecimento e Rastreabilidade

Toda saída armazenada ou exibida pela MEDUSA deve distinguir explicitamente cinco categorias epistemológicas:

| Tipo | Significado Operacional | Representação Real no Sistema Hoje | Proibição Central |
|---|---|---|---|
| **Observado** (`observed`) | Valor medido diretamente em estudo, ensaio ou fonte identificada. | `Measurement.provenance = "observed"` (`models.py`), sujeito + método + dataset obrigatórios. | Não implica automaticamente validade clínica ou ausência de viés. |
| **Derivado** (`derived`) | Resultado calculado deterministicamente a partir de dados observados (ex.: razões, deltas, agregações). | `Measurement.provenance = "derived"` com `transformation_id` e `parent_measurement_ids`. | Deve preservar linhagem completa até os dados observados de origem. |
| **Estimado** (`estimated`) | Parâmetro ou efeito calculado por modelo estatístico/matemático sob pressupostos explícitos (ex.: REML, DESeq2 LFC, GLS/York, CAMERA VIF). | `Measurement.provenance = "estimated"` ou artefatos auditados (`TranscriptomicsInterpretiveAudit`, sínteses em `domain/`). | Estimativa é condicional ao modelo e aos pressupostos; nunca é medição direta. |
| **Simulado** (`simulated`) | Cenário computacional ou Monte Carlo gerado por execução numérica de hipóteses (`solve_ivp`, simulação acoplada). | `Measurement.provenance = "simulated"`, `simulation_only = True`, `simulated_outputs_are_not_measurements = True`. | **Regra absoluta:** nenhum resultado simulado pode ser apresentado como descoberta experimental ou evidência biológica. |
| **Hipótese** (`hypothesis`) | Proposta mecanística ou de intervenção ainda não demonstrada experimentalmente no contexto-alvo. | `BiologicalMechanisticHypothesisCandidate`, `validation_status = "experimental"`, `causal_claim = False` sem evidência de perturbação/resgate. | Não pode ser promovida a fato causal ou intervenção recomendada sem passar pelos gates de validação. |

### 4.1 Requisitos Obrigatórios de Rastreabilidade
Qualquer conclusão registrada na MEDUSA deve responder de forma verificável:
1. Qual a **fonte primária** (DOI, PMID, GEO/SRA/BioProject ou registro equivalente) e **licença/autorização**?
2. Qual o **desenho experimental** (in vitro, modelo animal, coorte observacional, ensaio intervencionista), **tamanho amostral** e **risco de viés**?
3. Em qual **espécie, órgão, tecido, tipo celular e idade/estágio** o fenômeno foi observado?
4. Qual **pipeline/método** e **versão exata da MEDUSA** (`core_version`, `integration_release`, digests SHA-256) geraram o artefato derivado/estimado/simulado?
5. Quais **pressupostos, limitações e resultados negativos ou contraditórios** acompanham a conclusão?

---

## 5. Critérios para Classificação de Evidências e Gates de Promoção

### 5.1 Níveis de Força de Evidência
- **Forte:** Múltiplos estudos/coortes independentes de boa qualidade metodológica, consistentes quanto à direção e contexto (espécie/tecido), com evidência causal ou perturbação/resgate (para reivindicações mecanísticas) ou replicação externa pré-especificada (para modelos preditivos), sem viés grave nem conflito inexplicado.
- **Moderada:** Evidência convergente em desenho robusto ou replicação parcial com limitações conhecidas (ex.: amostra moderada, heterogeneidade explicável, ausência de validação interespécie completa).
- **Fraca:** Associação transversal isolada, tamanho amostral reduzido, desenho sem controle adequado de confundidores, proxy molecular sem confirmação funcional, ou dependência crítica de pressupostos não testados.
- **Contraditória:** Estudos comparáveis no mesmo contexto produzem direções opostas ou heterogeneidade substancial incompatível após controle de desenho/unidades.
- **Insuficiente:** Dados ausentes, incompatíveis em espécie/tecido/desfecho, falha de integridade/proveniência ou apenas resultados simulados/hipotéticos.

### 5.2 Critérios de Desenho para Promoção (Gates `G0`–`G5`)
Conforme [docs/06_validation_plan.md](docs/06_validation_plan.md) e o motor de revisão (`biology/review_gate.py`, `validation/engine.py`):
- **`G0` Escopo:** Pergunta científica, estimando, população/modelo e limites declarados antes da análise.
- **`G1` Integridade dos dados:** Proveniência, unidades canônicas, hashes e permissões éticas/legais verificados.
- **`G2` Validação computacional e analítica (Camadas 1–2):** Testes unitários/integração, precisão numérica, determinismo, simulações controladas (recuperação de parâmetros, cobertura de intervalos, robustez).
- **`G3` Validação interna de modelo:** Calibração, métricas pré-definidas, análise de resíduos, prevenção rigorosa de vazamento de dados (split por participante/estudo, nunca por linha repetida) e limites de aplicabilidade.
- **`G4` Validação biológica e externa (Camadas 3–4):** Concordância com medidas funcionais/proteicas experimentais compatíveis com o mecanismo e replicação em conjunto de dados/laboratório independente.
- **`G5` Utilidade, segurança e conformidade:** Análise benefício/risco e aprovações ético-regulatórias aplicáveis antes de qualquer uso fora de pesquisa exploratória.

Falha em qualquer gate bloqueia automaticamente a promoção (`calibration_gate.status = "blocked"`).

---

## 6. Limites Científicos, Éticos e Regulatórios

1. **Plataforma estritamente de pesquisa (`clinical_use_authorized = False`):** Nenhuma saída atual da MEDUSA autoriza diagnóstico clínico, estratificação de risco médico, prescrição ou recomendação terapêutica individual.
2. **Proibição de agregação incompatível:** Resultados de espécies, tecidos, desenhos ou desfechos incompatíveis não devem ser agrupados em meta-análise apenas por compartilharem nomes de vias.
3. **Privacidade e governança:** O uso futuro de dados humanos identificáveis exigirá base legal apropriada, anonimização/pseudonimização controlada, aprovação de comitê de ética e auditoria de acesso.
4. **Enquadramento regulatório futuro (ANVISA RDC 657/2022):** Caso versões futuras da plataforma venham a ser destinadas ao apoio a decisões médicas, diagnóstico ou tratamento no Brasil, estarão sujeitas ao enquadramento e regularização como **Software como Dispositivo Médico (SaMD)** conforme a **RDC 657/2022 da ANVISA** (ou regulamentação vigente na época). Atualmente a plataforma não se destina a essa finalidade e não possui tal certificação.

