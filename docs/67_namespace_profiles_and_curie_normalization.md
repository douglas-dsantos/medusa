# V3.8.0 — Namespaces e normalização de CURIEs

## Perfis iniciais

Os perfis inseridos pela migration `0011_ontology_aware_identity` começam como `provisional`.

| Prefixo local | Tipo de nó permitido | Verificação de formato |
|---|---|---|
| `hgnc` | gene; taxon scope `9606` (human) | `^[0-9]+$` |
| `uniprot` | protein | Padrões principais de accession de 6 ou 10 caracteres |
| `ensembl` | gene | Identificador estável de gene com opção de versão |
| `go` | nenhum até haver contexto de aspecto | accession numérico de 7 dígitos |
| `chebi` | nenhum até haver classificação do papel químico | accession numérico |
| `reactome` | nenhum até distinguir via de reação | `R-XXX-número` |

Esses perfis são um ponto inicial de curadoria local. Não formam um catálogo de namespace completo nem substituem versões atuais das bases oficiais.

### Por que GO não é ligado automaticamente a `process`

Gene Ontology distingue biological process, molecular function e cellular component. O MEDUSA ainda não importa o aspecto/ramo oficial do termo nem dispõe das categorias de nó equivalentes. Por isso o perfil `go` reconhece apenas a sintaxe e não permite criar assertions para um tipo de nó. A associação deve aguardar implementação explícita de aspecto e mapeamento de ontologia.

### Prefixo e accession

Um exemplo de CURIE aceito pelos perfis locais é `hgnc:1234`; o prefixo deve ser registrado e a accession deve corresponder ao padrão declarado. O padrão de CURIE é compatível com a convenção prefixo + dois-pontos + identificador local. As regras de expansão para URI variam por recurso; o MEDUSA não constrói nem consulta URLs por conta própria nesta versão.

### URI templates

`uri_pattern` é opcional e meramente descritivo. Ele só é retornado como template e nunca é requisitado pela API. Só deve ser preenchido após revisão da documentação oficial do namespace e verificação da versão do serviço.

### Recomendação de curadoria

Antes de marcar um namespace como apto a ser usado em pesquisa:

1. Verifique documentação oficial e convenção de accession.
2. Confirme se o namespace é espécie-específico ou multiespécies.
3. Declare os tipos de entidade estritamente suportados.
4. Registre padrão, versão, referência e limitações.
5. Execute validação de amostra contra a release externa pretendida.
6. Registre mudanças de namespace em uma nova versão; não reescreva o histórico.

## Referências de convenção

- [Identifiers.org — Compact Identifier syntax](https://docs.identifiers.org/pages/identification_scheme.html): `prefix:accession` e códigos de provedor.
- [HGNC — Symbol Report help](https://hgnc.genenames.org/help/symbol-report/index.html): HGNC ID no formato `HGNC:n`, atribuído a genes humanos; os IDs são estáveis mesmo quando símbolos/nomenclatura mudam.
- [UniProt — Accession numbers](https://www.uniprot.org/help/accession_numbers): accessions UniProtKB primários com 6 ou 10 caracteres alfanuméricos e padrões documentados.
- [Ensembl — Linking on a stable ID](https://static.ensembl.org/info/docs/webcode/linking.html): padrão de link `/id/{stable id}`.
- [Biolink Model](https://biolink.github.io/biolink-model/docs/): referência de alto nível para categorias e relações de grafos de conhecimento biomédicos. O MEDUSA não implementa o modelo Biolink completo.

Os prefixos locais `hgnc`, `uniprot`, `ensembl`, `go`, `chebi` e `reactome` são perfis provisórios do projeto. Sempre confira a forma CURIE, o accession e a release da fonte antes de promover dados.
