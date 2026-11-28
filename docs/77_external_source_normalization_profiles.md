# V4.0.0 — Perfis de normalização das fontes externas

| Fonte | Entrada esperada | Candidato MEDUSA | Campo identificador | Taxonomia |
|---|---|---|---|---|
| HGNC | `response.docs[]` | `gene` | accession numérico HGNC | 9606 por escopo do catálogo HGNC |
| UniProtKB | objeto de entrada | `protein` | `primaryAccession` | `organism.taxonId`, quando fornecido |
| Reactome | objeto de evento | `process` | `stId` | `species.taxId` ou `taxId`, quando fornecido |

## Regras de rotulagem

- HGNC usa `symbol` como rótulo e `name` como descrição; `alias_symbol` e `prev_symbol` são nomes alternativos candidatos.
- UniProtKB usa o nome recomendado da proteína; se não existir, tenta `submittedName` e depois `uniProtkbId`. O nome do gene é somente um sinônimo candidato.
- Reactome usa `displayName` e preserva `schemaClass` na descrição. Somente `Pathway`, `Reaction` e `ReactionlikeEvent` entram no perfil `process`.

## Regras negativas

A V4.0.0 não infere ortologia, homologia, relação gene-proteína, interação, causalidade, função, tecido, domínio anatômico, mecanismo ou equivalência ontológica. Nenhum campo ausente é preenchido por inferência. `unknown` é mantido quando o organismo não pode ser identificado de forma suportada.

## Evolução

Qualquer mudança de mapeamento de campos, tipos de nó ou tratamento de taxonomia requer novo `transform_version`, novos fixtures versionados e testes de regressão. Snapshots e lotes já criados não devem ser reescritos por alterações futuras do transformador.
