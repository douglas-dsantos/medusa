# V4.8.0 — Release Validation

## Implementado

- Dashboard de capacidade com volume do banco, perfil das tabelas e interpretação da precisão das métricas.
- Contadores HTTP process-local, rota FastAPI normalizada, códigos de status e janelas recentes p50/p95.
- Exposição Prometheus de contagem HTTP e p95 recente por rota.
- Avaliações de capacidade imutáveis, vinculadas a SHA-256.
- Simulação de retenção sem exclusão, restrita a registros terminais da outbox de alertas.
- Benchmark reproduzível em SQLite temporário com carga sintética.
- Migração `0021_operational_capacity_assessments` com triggers append-only SQLite/PostgreSQL.

## Validação executada

- `compileall` para `src`, `tests` e `scripts`.
- Suíte pytest completa; relatório numérico exato consta de `RELEASE_MANIFEST.json`.
- Migração SQLite limpa até `0021_operational_capacity_assessments`.
- Upgrade de um banco iniciado em `0020`, preservando `biological_operational_checks`.
- Downgrade e reupgrade da revisão `0021` em banco descartável.
- `alembic check`: nenhuma operação pendente.
- Triggers append-only criados para `biological_capacity_assessments` e `biological_retention_simulations`.
- Benchmark micro sintético isolado executado, sem acessar `DATABASE_URL`.
- ZIP verificado por `ZipFile.testzip()`.

## PostgreSQL

A certificação ao vivo não foi executada durante esta compilação porque este ambiente não possui servidor/Docker PostgreSQL disponível. Há testes opcionais em `tests/test_postgres_v480_optional.py` e script `scripts/validate_postgres_v480.sh`. Execute-os em banco descartável após backup e migração para a revisão `0021`. Até lá, não declarar PostgreSQL certificado.

## Limitações

- Métricas HTTP são por processo e reiniciam quando a aplicação reinicia.
- `pg_class.reltuples` é estimativa; use `ANALYZE`/autovacuum e confirme com queries dedicadas antes de planejar capacidade.
- O benchmark usa SQLite local sintético, não reproduz carga real da API nem concorrência PostgreSQL.
- A prévia de retenção não executa deleção e não deve ser interpretada como autorização para eliminar dados.
- Armazenamento externo, object storage, backup off-site, cifragem/KMS, monitoramento black-box e continuidade de negócio continuam sendo responsabilidades de implantação.
- Nenhum teste operacional valida conteúdos, hipóteses ou modelos biológicos.
