# MEDUSA Data Core — arquitetura (V3.2.2)

## 1. Objetivo

Persistir dados de pesquisa, metadados científicos, proveniência, versões de modelos e eventos de auditoria. O Data Core não calcula idade biológica nem valida hipóteses clínicas.

## 2. Entidades e relações

- `BiologicalDomainModel` 1:N `VariableDefinition`.
- `MechanismModel` 1:N `EvidenceClaim`.
- `Dataset` 1:N `ResearchSubject` e 1:N `Measurement`.
- `ResearchSubject` 1:N `Measurement`.
- `MeasurementMethod` 1:N `Measurement`.
- `ModelVersion` 1:N `ModelRun`.
- `ModelRun` N:N `Measurement` em papéis de entrada/saída por `ModelRunInput` e `ModelRunOutput`.
- `Measurement` N:N `Measurement` via `MeasurementLineage`.
- `ResearchStudy` pode referenciar dataset e é referenciado por claims/runs.
- `EvidenceClaim` aponta para fonte bibliográfica, estudo opcional, mecanismo e domínio opcionais; revisões criam nova claim com `supersedes_claim_id`.
- `UserAccount` autentica e autoriza operações por role; cada operação de escrita gera `AuditEvent`.

## 3. Medição e proveniência

| Provenance | Significado | Requisitos |
|---|---|---|
| observed | Valor registrado diretamente a partir de uma fonte | método, dataset, sujeito; sem modelo/linhagem |
| derived | Resultado de transformação registrada | `transformation_id` e medição-pai |
| estimated | Resultado inferido por modelo | `model_version_id`, `model_run_id` e entradas-pai |
| simulated | Cenário hipotético computacional | `model_version_id`, `model_run_id` e entradas-pai |

`quality_status` é uma marca de fluxo de trabalho, não uma certificação automática de validade científica. `observed` também não significa “clinicamente validado”.

## 4. Variáveis

O cadastro da variável contém domínio, nome, unidade canônica, lista de unidades permitidas, contexto de uso e campos de ontologia mínimos. A API não faz conversão automática UCUM, validação LOINC/SNOMED ou inferência de equivalência de variáveis.

## 5. Execuções de modelos

`ModelVersion` identifica código/versão; `ModelRun` identifica uma execução específica. Cada run possui digest de parâmetros, digest de código, ambiente, seed, dataset, estudo opcional, entradas, saídas e eventos de estado. Um output estimado/simulado só pode existir se apontar para uma execução em andamento e entradas registradas.

## 6. Append-only e correções

Medições, lineage, auditoria, fontes, claims e eventos de execução são append-only no ORM e por trigger no banco. Uma correção não sobrescreve silenciosamente um registro. Para claims, a nova versão usa `supersedes_claim_id`. O fluxo formal de correção de medições será detalhado em futura versão.

## 7. Limites

- Não é um repositório clínico ou sistema de prontuário.
- Sem validação científica dos valores, métodos ou claims.
- Sem execução real de modelos, apenas registro de lifecycle.
- Sem processamento de imagens DICOM ou pipelines ômicos.
- Sem validação externa ou certificação regulatória.
