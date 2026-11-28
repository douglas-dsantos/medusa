# 44 — V3.3.3 release validation

## Escopo entregue

- `MechanisticModelRecord` e `MechanisticRunRecord`, append-only.
- Revisão Alembic `0007_mechanistic_modeling`.
- API: `POST/GET /mechanistic-models`, `GET /mechanistic-models/{model_id}`, `POST/GET /mechanistic-runs`, `GET /mechanistic-runs/{run_id}`.
- Motor de EDO por ação de massa restrita com integração RK45.
- Rastreio local de sensibilidade por diferenças finitas e resumo SVD.
- Exemplo executável e request HTTP.

## Testes executados nesta release

- Suíte de regressão completa do pacote: **102 testes aprovados**.
- `compileall` para `src` e `tests`: aprovado.
- Migração SQLite desde banco vazio até `0007_mechanistic_modeling`: aprovada.
- Migração de uma base parada na `0006_longitudinal_visit_registry` até `0007_mechanistic_modeling`: aprovada.
- Um registro de `intelligence_reports` preexistente foi criado antes da atualização e permaneceu após a migração.
- Tabelas novas, índices e triggers de imutabilidade foram verificados no SQLite.
- Tentativas diretas de `UPDATE` em `mechanistic_models` e `DELETE` em `mechanistic_runs` foram bloqueadas pelos triggers SQLite.

## Limitações da verificação

- PostgreSQL real não foi iniciado; a migração e os triggers PostgreSQL não foram executados contra servidor.
- Não foi feito benchmark de carga, concorrência ou grande dimensionalidade.
- Não houve validação científica independente de um modelo biológico real.
- Não foram usados dados humanos, animais ou clínicos.
- O motor não estima parâmetros com observações empíricas e não comprova identificabilidade.

## Estado de uso

Protótipo de pesquisa in silico, restrito a dados sintéticos no fluxo da API. Não é dispositivo médico, não apoia diagnóstico, prognóstico ou decisão terapêutica.
