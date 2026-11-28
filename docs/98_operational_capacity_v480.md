# MEDUSA V4.8.0 — Operational Capacity & API Performance

## Escopo

A V4.8.0 adiciona uma visão de capacidade do banco, perfil de contagens por tabela, observações de latência HTTP e avaliações persistidas por digest. Também adiciona simulações não destrutivas de retenção para um subconjunto estritamente operacional.

## Endpoints

- `GET /operations/capacity/summary` — armazenamento, perfil resumido e telemetria HTTP.
- `GET /operations/capacity/profile` — contagens por tabela e tempo de consulta; curator/admin.
- `GET /operations/capacity/api-performance` — contadores e p50/p95 recentes do processo atual.
- `POST /operations/capacity/assessments` — gera e persiste relatório de capacidade imutável (curator/admin).
- `GET /operations/capacity/assessments/{assessment_id}` — consulta e confere o digest.
- `POST /operations/retention/simulations` — cria uma prévia imutável, apenas para `biological_alert_outbox` (admin).
- `GET /operations/retention/simulations/{simulation_id}` — consulta e verifica a prévia.

## Precisão e limites

- SQLite: `COUNT(*)` por tabela é exato; `PRAGMA page_count * page_size` estima o tamanho lógico do banco aberto. A medição do arquivo em disco pode diferir com WAL e arquivos laterais.
- PostgreSQL: tamanho vem de `pg_database_size`; contagens das tabelas usam `pg_class.reltuples` e são estimativas do planejador, atualizadas por `ANALYZE`/autovacuum.
- O perfil mede o tempo de cada consulta durante a requisição. Não é um benchmark de carga.
- Métricas HTTP são in-memory e process-local, com janela recente limitada. Reinicializações limpam o histórico; múltiplos workers não compartilham esses contadores. Em produção, use Prometheus para agregar instâncias/targets, e evite enviar tráfego de scrape a um balanceador que alcance sempre apenas um worker.
- Os números são operacionais. Não indicam capacidade futura, validade científica ou adequação clínica.

## Avaliações persistidas

`biological_capacity_assessments` guarda o relatório JSON e seu SHA-256. O relatório é append-only, mas não é uma assinatura digital. Para comparar execuções, compare os digests e os timestamps.

## Simulação de retenção

Apenas registros terminais (`sent`, `suppressed`, `failed`) da `biological_alert_outbox` podem aparecer como candidatos, com corte por `created_at`. O endpoint limita a amostra a 500 IDs e **não apaga nem altera nada**. Nós, arestas, evidências, proveniência, snapshots externos, backups, verificações e relatórios imutáveis são explicitamente excluídos. Não existe endpoint de exclusão/execução de retenção nesta versão.

## Benchmark sintético isolado

```bash
python scripts/profile_capacity.py --rows 50000 --output results/capacity_microbenchmark_v480.json
```

O script cria uma base SQLite temporária própria, não lê `DATABASE_URL`, não conecta ao banco MEDUSA e apaga o diretório temporário no final. Os resultados são microbenchmark local com dados sintéticos e não servem como previsão de produção nem como comparação PostgreSQL.
