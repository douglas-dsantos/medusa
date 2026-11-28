# MEDUSA V3.8.0 — Release validation

## Escopo entregue

- Migration Alembic `0011_ontology_aware_identity`.
- Seis perfis iniciais provisórios de namespaces.
- Identificadores canônicos, taxonomia local, sinônimos revisáveis e validações append-only.
- Novos endpoints documentados no OpenAPI da API.
- Testes sintéticos de autorização, normalização, correspondência local, taxon, conflito, formatos e revisão independente.
- Correção de uma divergência histórica da constraint `uq_biolineage_mapping` em bancos SQLite V3.7 que não continham a restrição, sem remover os dados existentes.

## Critérios de aceite

- CURIE malformado / namespace desconhecido / accession inválido produzem status distintos.
- Assertivas de identificador exigem perfil válido, nó conhecido e tipo compatível.
- Namespace + accession é único entre entidades canônicas.
- Taxon diferente é bloqueado como incompatível; ausência de taxon é explicitada como não verificada.
- Sinônimo não altera a identidade e exige revisão independente.
- Novos registros têm proteção append-only e referências de origem.
- Nenhum serviço remoto é chamado nesta versão.

## Resultados de validação executados em 2026-11-06

| Verificação | Resultado |
|---|---|
| Suíte automatizada | 139 aprovados, 0 falhas |
| `compileall` | Aprovado |
| SQLite fresh install | Aprovado |
| Upgrade de V3.7.0 | Aprovado; 1 nó preexistente preservado |
| `alembic check` em fresh e upgrade | Sem operações pendentes |
| Downgrade para `0010` e reupgrade para head | Aprovado em banco descartável |
| Triggers append-only | UPDATE e DELETE bloqueados em teste |
| Perfis iniciais | 6; todos `provisional` |

Os testes de banco foram executados em SQLite. O downgrade/reupgrade foi verificado em cópia descartável, não como procedimento recomendado para uma base de produção.

## Limitações não cobertas

- PostgreSQL real não foi testado com um servidor nesta sessão.
- Nenhuma importação externa ou atualização dos perfis foi executada.
- As regexes não verificam existência de accession nem release de referência.
- Não há razão de ontologia OBO/OWL, hierarquia GO, cross-species reasoning, sequence matching ou orthology.
- A integração com taxonomia é local e limitada a igualdade textual de taxon ID.
- A compatibilidade SQLite foi testada em instalação, upgrade e downgrade/reupgrade; a compatibilidade semântica dos conteúdos biológicos não foi validada.

## Reprodutibilidade

O sumário legível por máquina está em `results/release_validation_summary_v380.json`. Os comandos devem ser executados no diretório do projeto:

```bash
python -m compileall -q src tests alembic
pytest -o addopts='' -q --disable-warnings
DATABASE_URL=sqlite:////caminho/medusa.db alembic upgrade head
DATABASE_URL=sqlite:////caminho/medusa.db alembic check
```

## Fontes de convenção consultadas

- [Identifiers.org — Compact Identifier syntax](https://docs.identifiers.org/pages/identification_scheme.html): convenção `prefix:accession`.
- [UniProt — Accession numbers](https://www.uniprot.org/help/accession_numbers): padrões e estabilidade de accession UniProtKB.
- [HGNC — About the HGNC](https://hgnc.genenames.org/about/): IDs estáveis para os registros de genes humanos.
- [Ensembl — Gene Naming](https://static.ensembl.org/info/genome/genebuild/gene_names.html): distinção entre símbolos e IDs estáveis de genes.

As fontes sustentam convenções de identificadores, não validam automaticamente os registros armazenados na release. Os perfis do MEDUSA continuam provisórios.
