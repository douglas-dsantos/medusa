# MEDUSA V3.6.0 — Release validation

## Added

- Immutable multi-source evidence items for biological network edges.
- Curator-only, independent review records with qualitative quality assessments and explicit decisions/status.
- Edge-level conflict flag when distinct accepted evidence items support and contradict the same relation.
- Immutable network identity/version records, canonical snapshot JSON and SHA-256 digest.
- Version diff for added/removed node, edge, evidence and review IDs.
- Quarantined source import batches with content digest and conservative personal/clinical identifier-field rejection.
- Alembic revision `0009_evidence_review_network_versioning`.

## Validation checklist

Run in the release environment:

```bash
python -m compileall -q src tests
pytest -q
DATABASE_URL=sqlite:////tmp/medusa_v360_fresh.db alembic upgrade head
```

For migration compatibility, apply V3.5.0 through revision `0008_biological_networks` to a separate SQLite database, then run the V3.6.0 `alembic upgrade head` against the same file. Confirm all V3.5.0 rows remain queryable and the five V3.6.0 tables/triggers are present.

## Resultado local deste build (2026-11-06)

- `python -m compileall -q src tests`: aprovado.
- Suite completa: 128 testes aprovados.
- Migração SQLite limpa até `0009_evidence_review_network_versioning`: aprovada.
- Upgrade de banco criado em V3.5.0 (revision `0008`) para V3.6.0: aprovado.
- Registros sintéticos preexistentes de nós/arestas permaneceram após a migração.
- Triggers SQLite `no_update`/`no_delete` presentes nas cinco novas tabelas; tentativa de UPDATE em nó legado foi bloqueada.
- PostgreSQL live: não testado.

## Limits

PostgreSQL was not exercised against a live service in this release build. Public-source data have not been fetched or independently validated. Import staging does not confirm licenses, identifiers or biological meanings. Snapshot hashes establish content integrity only. Review states and E0–E6 are project metadata, not universal standards or quantified probabilities. Synthetic tests do not constitute biological validation.
