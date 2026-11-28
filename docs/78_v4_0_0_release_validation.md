# MEDUSA V4.0.0 — Relatório de validação

## Escopo verificado

- Suíte completa: **157 testes aprovados**.
- `python -m compileall -q src tests`: aprovado.
- `alembic check`: sem operações pendentes após migração limpa.
- Atualização de banco com revisão `0012_external_reference_adapters` até `0013_external_snapshot_staging_bridge`: aprovada; registro biológico anterior preservado.
- Migração limpa, downgrade de uma revisão e reupgrade: aprovados em SQLite descartável.

- Transformação HGNC `response.docs[]` para candidatos de genes.
- Transformação UniProtKB para candidatos de proteínas com taxon opcional.
- Transformação Reactome Pathway/Reaction/ReactionlikeEvent para candidatos de processos.
- Rejeição de snapshot sem sucesso, payload sem registro normalizável e classe Reactome não suportada.
- Idempotência por `fetch_id` e `import_id`.
- Preservação do digest do snapshot e geração de digest do payload normalizado.
- Fluxo ponta a ponta de staging, proposta, revisão independente de termos, aprovação do mapeamento, promoção e linhagem preservando o nome real da fonte externa.
- Consulta de sugestões locais sem criação de nós canônicos.
- Migração `0013_external_snapshot_staging_bridge` em SQLite.
- Triggers append-only na tabela nova; UPDATE e DELETE diretos foram bloqueados no SQLite.

## Limitações

- Testes de transformadores usam respostas de fixture e não constituem validação independente dos esquemas externos atuais.
- A conectividade HTTP com HGNC, UniProtKB e Reactome depende do ambiente de execução e não foi demonstrada por esta suíte offline.
- PostgreSQL real não foi executado.
- A migração valida SQLite; diferenças de trigger/DDL em serviços PostgreSQL gerenciados exigem teste operacional.
- Nenhuma qualidade, validade ou causalidade biológica é avaliada pela normalização.
- O bridge não cria relações entre os registros nem promove dados canônicos.

## Critérios de aceite

A release é considerada tecnicamente empacotável quando os testes automatizados, compilação Python, migração limpa SQLite, `alembic check`, downgrade/reupgrade e integridade ZIP passam. Isso não implica validação científica das fontes ou de conteúdo biológico.
