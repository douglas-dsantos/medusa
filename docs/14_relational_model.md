# Modelo Relacional — MEDUSA V3.2.2

## Núcleo de dados

- `biological_domains` 1:N `variable_definitions`.
- `datasets` 1:N `research_subjects` e `measurements`.
- `research_subjects` 1:N `measurements`.
- `measurement_methods` 1:N `measurements`.
- `model_versions` 1:N `model_runs`.
- `model_runs` N:N `measurements` por `model_run_inputs` e `model_run_outputs`.
- `measurements` N:N `measurements` por `measurement_lineage`.

## Registro científico

- `mechanisms` 1:N `evidence_claims`.
- `evidence_sources` 1:N `evidence_claims`.
- `research_studies` pode ser referenciado por claims e model runs.
- `evidence_claims.supersedes_claim_id` mantém a cadeia de versões sem sobrescrever afirmações.

## Segurança e execução

- `user_accounts` fornece autenticação e role.
- `audit_events` registra ator e ação.
- `model_run_events` registra transições imutáveis.
- `model_runs` contém parâmetros, digest, ambiente, seed, estado, timestamps e resumo/falha.

## Imutabilidade

Medições, linhagem, auditoria, fontes, claims, inputs/outputs de runs e eventos de runs são append-only na camada ORM e por triggers no SQLite/PostgreSQL após migração. `model_runs` permanece atualizável para suportar o ciclo de vida queued/running/succeeded/failed; cada transição é refletida em `model_run_events` e `audit_events`.
