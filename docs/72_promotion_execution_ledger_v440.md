# MEDUSA V4.4.0 — Promotion Execution Ledger & Reconciliation

## Objetivo

A V4.4.0 formaliza o caminho entre uma avaliação `ready` e a promoção efetiva de mapeamentos ao registro canônico. O plano é imutável e vinculado ao digest da avaliação, ao digest do lote e à lista exata de mapeamentos. A execução gera eventos append-only encadeados por SHA-256.

O ledger registra o início, cada item promovido e a conclusão na mesma transação que grava a promoção e sua linhagem. O evento `started` é persistido antes da execução; se o processo cair depois desse evento e antes de um evento terminal, a execução aparece como `interrupted`.

## Fluxo recomendado

1. Executar `POST /biological-network/imports/{import_id}/promotion-readiness`.
2. Criar um plano com `POST /biological-network/imports/{import_id}/promotion-plans`, enviando `evaluation_id` e `evaluation_digest` de uma avaliação `ready`.
3. Executar `POST /biological-network/promotion-plans/{plan_id}/execute`, informando `execution_id` e `promotion_id`.
4. Consultar `GET /biological-network/promotion-executions/{execution_id}` e validar `event_chain_valid` e `plan_digest_valid`.
5. Se o estado for `interrupted`, chamar `POST /biological-network/promotion-executions/{execution_id}/reconcile` após conferir o estado do registro canônico.

## Endpoints

- `POST /biological-network/imports/{import_id}/promotion-plans` — cria plano imutável baseado em avaliação `ready` e atual.
- `GET /biological-network/imports/{import_id}/promotion-plans` — lista planos do lote.
- `GET /biological-network/promotion-plans/{plan_id}` — consulta plano e integridade do digest.
- `POST /biological-network/promotion-plans/{plan_id}/execute` — inicia e executa a promoção vinculada ao plano.
- `GET /biological-network/promotion-executions/{execution_id}` — consulta eventos, estado derivado e integridade da cadeia.
- `GET /biological-network/imports/{import_id}/promotion-executions` — lista execuções do lote.
- `POST /biological-network/promotion-executions/{execution_id}/reconcile` — classifica uma execução interrompida sem modificar o registro canônico.

## Modelo de dados

### `biological_network_promotion_execution_plans`

Guarda import, evaluation, evaluation digest, digest de lote, mapping IDs, quantidade, digest do plano, autor e timestamp.

### `biological_network_promotion_execution_events`

Guarda `execution_id`, `plan_id`, lote, número sequencial, tipo de evento, payload, digest anterior, digest atual, autor e timestamp. O digest do evento cobre todos os campos contratuais exceto `created_at`, para manter serialização determinística. Os eventos são encadeados; qualquer alteração em evento ou elo anterior invalida a verificação subsequente.

Tipos de evento:

- `started`
- `item_promoted`
- `completed`
- `blocked`
- `failed`
- `reconciled_completed`
- `reconciled_no_mutation`
- `reconciled_partial`

O estado `interrupted` é derivado quando o último evento não é terminal. `integrity_error` é derivado quando a sequência, o encadeamento, os digests do evento ou o digest do plano não conferem. O campo `registry_mutated` refere-se à criação de novas entidades canônicas; uma promoção de mapeamento `matched` pode criar linhagem sem criar uma nova entidade canônica.

## Regras de execução e idempotência

- O plano só pode ser criado a partir de avaliação `ready`, com digest válido e que ainda corresponda a uma reavaliação do mesmo lote.
- A execução revalida lote, plano, avaliação, mapeamentos, revisões independentes, termos e dependências imediatamente antes da promoção.
- O conjunto e a ordem de `mapping_ids` são preservados no plano; o endpoint de execução não aceita uma seleção diferente.
- A primeira execução concluída bloqueia reutilização do mesmo plano.
- Uma execução interrompida ou parcial precisa ser reconciliada; não pode ser automaticamente retomada.
- Falhas e bloqueios são registrados como eventos terminais quando a aplicação consegue concluir a gravação do ledger.
- A operação canônica, as linhagens, os eventos por item e o evento `completed` são gravados na mesma transação. Portanto, uma falha de commit não deve deixar apenas parte das alterações transacionais visíveis.

## Reconciliação

A reconciliação compara os mapping IDs do plano com as linhagens existentes e com o registro de promoção:

- `reconciled_completed`: todos os itens possuem linhagem e o registro de promoção corresponde ao escopo.
- `reconciled_no_mutation`: nenhum item possui linhagem e não existe registro de promoção.
- `reconciled_partial`: a evidência persistida está incompleta ou inconsistente.

A reconciliação é somente de leitura sobre o registro canônico. Ela não tenta completar ou apagar promoções. `reconciled_partial` exige investigação manual do curador antes de qualquer ação.

## Compatibilidade

A rota legada `POST /biological-network/imports/{import_id}/promote` permanece disponível para compatibilidade com clientes existentes. O caminho recomendado na V4.4.0 é criar um plano e usar `/promotion-plans/{plan_id}/execute`, pois essa sequência gera o ledger completo. Clientes que continuarem usando a rota legada não recebem o novo ledger de execução.

## Integridade e segurança

- Planos e eventos são append-only na camada ORM.
- A migração instala triggers SQLite e PostgreSQL para bloquear UPDATE/DELETE.
- Hashes SHA-256 detectam alteração acidental ou não autorizada de payloads; não constituem assinatura criptográfica da identidade do autor.
- Uma conta com privilégios de proprietário do banco pode contornar controles de banco; controles de acesso e backup continuam necessários.
- Reconciliar não é autorização para retomar automaticamente.

## Limitações

Os testes de release usam SQLite e dados sintéticos. PostgreSQL não foi exercitado em um servidor real. O ledger documenta o processo de ingestão e a integridade estrutural dos eventos; não certifica exatidão biológica, causalidade, legalidade da licença ou utilidade clínica.
