# V4.5.0 — Release validation record

## Resultado

**Versão:** 4.5.0  
**Base:** V4.4.0  
**Alembic head:** `0018_transactional_promotion_resilience`

## Testes automatizados

- Suite completa: 201 testes aprovados; 0 falhas; 1 teste PostgreSQL opcional ignorado (`MEDUSA_TEST_POSTGRES_URL` não configurada).
- Python `compileall`: aprovado.
- Repetição de requisição com `Idempotency-Key`: retorna a execução original.
- Reuso de chave com payload diferente: HTTP 409.
- Lease ativa: bloqueia segundo pedido para o mesmo plano.
- Lease expirada: não é tomada automaticamente; exige reconciliação.
- Lease órfã associada a ledger terminal íntegro: limpa somente a lease, nunca repete a promoção.
- Restore de ledger em segundo SQLite com dependências existentes: planos, eventos e chaves restaurados; cadeia verificada; segundo restore idempotente.
- Backup adulterado: rejeitado por digest/validação estrutural.
- Resumo operacional: contagens de estado e leases.

## Migrações SQLite

- Upgrade limpo até `0018_transactional_promotion_resilience`: aprovado.
- `alembic check`: sem operações pendentes.
- Downgrade `0018 -> 0017` e reupgrade: aprovados em banco descartável.
- Upgrade desde `0017` com nó canônico preexistente: aprovado; registro preservado.
- Triggers SQLite na tabela de idempotência: UPDATE e DELETE diretos bloqueados.

## PostgreSQL

**Não testado ao vivo nesta execução.** O ambiente não possui Docker, `postgres`/`pg_ctl` nem módulo `psycopg` instalado. O pacote inclui `scripts/validate_postgres.sh` e `tests/test_postgres_v450_optional.py` para executar a verificação em um ambiente com PostgreSQL. Não declarar compatibilidade operacional até executar esse teste em servidor real.

## Limites científicos

Os testes usam dados sintéticos. Esta release avalia confiabilidade do software e do fluxo de promoção; não é validação biológica, clínica ou jurídica. Hashes não são assinaturas digitais.
