# MEDUSA V4.5.0 — Transactional Promotion Resilience

## Objetivo

A V4.5.0 fortalece a execução de promoções já governadas pelas versões V4.3/V4.4. O escopo é operacional: idempotência de requisições, exclusão mútua por plano, leases recuperáveis, resumo operacional e backup/restauração do ledger.

Nenhum desses mecanismos valida biologicamente uma entidade, relação ou evidência. Eles controlam a integridade do processo de ingestão.

## Idempotência de execução

A rota `POST /biological-network/promotion-plans/{plan_id}/execute` aceita `Idempotency-Key` no cabeçalho HTTP. Também aceita `idempotency_key` no JSON para clientes que não possam definir o cabeçalho. O cabeçalho tem precedência. Para clientes legados sem nenhum dos dois, a chave é derivada de `execution_id` (`execution:{execution_id}`).

A chave fica registrada de forma append-only e vinculada a:

- Plano de execução.
- Digest canônico do pedido (plano, promoção e conjunto de mappings).
- ID da execução original.

Repetir a mesma chave e o mesmo pedido retorna o estado da execução original (`idempotent_replay=true`) e não executa outra promoção. Reutilizar a chave com um pedido diferente retorna HTTP 409. Depois de uma reconciliação sem mutação, uma nova tentativa requer uma nova chave e um novo `execution_id`.

## Exclusão mútua e leases

`biological_network_promotion_execution_leases` mantém no máximo uma lease operacional por `plan_id` (chave primária). A aquisição também usa `SELECT ... FOR UPDATE` para serializar as tentativas em PostgreSQL; a restrição única do banco é a última barreira entre processos.

A lease tem validade de 15 minutos. A validade não autoriza roubo automático da lease: uma lease expirada exige reconciliação do ledger. Se o ledger já estiver terminal e com a cadeia íntegra, a API pode remover uma lease órfã sem executar novamente a promoção. A tabela de leases é estado operacional mutável; a trilha hash-chained continua append-only.

A execução atual é síncrona. Para lotes muito longos ou workers distribuídos, a produção deverá acrescentar heartbeat de lease e monitoramento do tempo máximo de execução antes de aumentar os limites do lote.

## Recuperação após falhas

- Falha HTTP tratável: registra evento terminal `failed` ou `blocked` e libera a lease.
- Exceção de aplicação tratável: registra evento `failed` e libera a lease.
- Queda abrupta do processo: deixa o evento `started` e a lease expira; um curador precisa reconciliar.
- Promoção já confirmada antes da queda: a cadeia terminal íntegra comprova a confirmação; a API limpa somente a lease órfã, sem repetir o commit.
- Estado parcial: permanece bloqueado para retry automático e requer análise manual.

A reconciliação é read-only em relação ao registro biológico canônico. Não apaga, reescreve ou tenta compensar automaticamente nós, arestas, evidências ou linhagens.

## Resiliência e observabilidade

`GET /biological-network/promotion-resilience/summary` apresenta contagens de execuções por estado, leases ativas/expiradas e total de chaves de idempotência. O endpoint exige perfil `curator` ou `admin`.

## Backup e restauração do ledger

- `GET /biological-network/promotion-ledger/backup` exporta planos, eventos hash-chained e chaves de idempotência em um envelope JSON com SHA-256.
- `POST /biological-network/promotion-ledger/restore` valida o digest, a sequência dos eventos e as referências antes de inserir registros ausentes. A rota exige `admin`.

O backup é **somente do ledger de promoção**, não da base MEDUSA inteira. A restauração exige que os lotes de importação e avaliações de prontidão referenciados já existam no banco de destino. O arquivo não inclui leases, dados canônicos, snapshots externos, mappings ou demais dependências. Use backup completo do banco (`pg_dump`/restauração PostgreSQL ou cópia consistente SQLite) para recuperação integral. Após restaurar o ledger, execuções interrompidas devem ser reconciliadas.

A restauração é aditiva e idempotente: IDs presentes com conteúdo idêntico são ignorados; colisões com conteúdo diferente bloqueiam a operação. Todo restore aceito gera evento de auditoria.

## Migração

A revisão Alembic `0018_transactional_promotion_resilience` cria:

- `biological_network_promotion_execution_idempotency` — append-only, com chave primária idempotente e `execution_id` único.
- `biological_network_promotion_execution_leases` — lease operacional mutável, com uma linha por plano e `execution_id` único.

SQLite usa triggers para impedir UPDATE/DELETE da tabela de idempotência. PostgreSQL usa a função `medusa_prevent_immutable_mutation()` já instalada pelas migrações anteriores. A lease não é append-only por desenho, pois precisa ser liberada; cada aquisição e liberação está relacionada ao ledger/auditoria.

## Limitações

- PostgreSQL real ainda precisa ser exercitado no ambiente de implantação. O ambiente de construção desta release não possui Docker nem servidor PostgreSQL.
- SQLite é indicado para desenvolvimento e testes locais; para concorrência entre múltiplos workers, use PostgreSQL.
- O backup por API cobre somente o ledger de promoção e não substitui backup completo do banco.
- Idempotência e hash-chain não são assinaturas digitais e não protegem contra administrador do banco que possa alterar dados e triggers.
- Os testes usam fixtures sintéticas e não validam conteúdo biológico.
