# Próximo marco — MEDUSA V4.5.0

## Transactional Promotion Recovery & Operational Resilience

A V4.4.0 cria plano imutável, eventos encadeados e reconciliação read-only. O próximo marco deve testar e reforçar a resiliência operacional sem tentar contornar a imutabilidade ou repetir mutações cegamente.

Escopo proposto:

1. Testes de concorrência e idempotência em SQLite e PostgreSQL.
2. Chaves de idempotência e proteção contra duplo clique/reenvio HTTP.
3. Recuperação transacional orientada a eventos, com ações explícitas e auditadas para casos parciais.
4. Reconciliação assistida com relatório de divergências entre promoção, linhagem e entidades canônicas.
5. Retenção, exportação e verificação independente do ledger.
6. Testes de backup/restauração e recuperação após reinício do serviço.
7. Instrumentação operacional com métricas de bloqueio, falha, interrupção e reconciliação.

Nenhuma ação de recuperação deve excluir dados imutáveis, criar entidades sem nova validação ou afirmar consistência sem inspeção do registro canônico. PostgreSQL real deverá fazer parte da matriz de testes antes de declarar suporte operacional a esse banco.
