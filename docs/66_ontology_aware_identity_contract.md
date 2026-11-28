# V3.8.0 — Contrato de identidade biológica

## Objetivo

Criar uma camada explícita entre o identificador vindo de uma fonte externa e o nó canônico do MEDUSA. A camada separa:

1. **Sintaxe do identificador:** o CURIE contém namespace e accession.
2. **Perfil de namespace:** o MEDUSA conhece localmente um padrão de accession e os tipos de nó que podem ser associados a esse perfil.
3. **Correspondência local:** o identificador já está ligado a um nó canônico local.
4. **Validação externa:** não é executada nesta versão.
5. **Identidade biológica:** não é inferida somente por nome, accession ou taxon.

O formato geral `prefix:accession` e a variante com código de provedor `provider/namespace:accession` seguem o esquema de Compact Identifiers. O suporte do MEDUSA nesta release aceita prefixo registrado localmente e accession literal; não implementa um resolvedor completo nem o registro HATEOAS do Identifiers.org.

## Entidades e tabelas

| Tabela | Propósito |
|---|---|
| `biological_identifier_namespaces` | Perfis locais de prefixo, padrão, tipos permitidos e URI opcional |
| `biological_entity_identifiers` | Assertions canônicas únicas de namespace + accession para nós |
| `biological_taxa` | Registros taxonômicos inseridos e citados localmente |
| `biological_entity_synonyms` | Sinônimos lexicais vinculados a um nó, sem alterar identidade |
| `biological_entity_synonym_reviews` | Decisões append-only e independentes sobre propostas de sinônimo |
| `biological_identifier_validations` | Resultado imutável de cada tentativa de validação local |

Todos os novos registros são append-only em nível ORM e recebem triggers de imutabilidade SQLite/PostgreSQL. O banco e os privilégios de operação continuam parte do modelo de segurança: um administrador de banco pode alterar objetos fora do controle da aplicação.

## CURIEs e normalização

- O CURIE é separado no primeiro `:`; o restante é tratado como accession.
- O prefixo é localizado sem diferenciar maiúsculas/minúsculas, mas a forma canônica usa o prefixo cadastrado.
- A accession é preservada ou normalizada por `case_sensitive` do namespace.
- A accession é verificada por `fullmatch` contra a expressão regular cadastrada.
- Um perfil `provisional` permite validação de formato e assertions por curador, mas permanece explicitamente provisório.
- Um perfil `deprecated` não aceita novas assertions e retorna `unknown_namespace` durante validação.

**Importante:** uma expressão regular valida o formato declarado; não prova que o accession existe, está vigente, pertence à espécie correta ou aponta para a entidade alegada.

## Resultado da validação

| Status | Significado |
|---|---|
| `matched` | Uma única entidade local reivindica a referência e não houve incompatibilidade solicitada |
| `not_found` | Namespace/acession passaram pelo perfil, mas não há nó local correspondente |
| `unknown_namespace` | Prefixo não registrado ou descontinuado |
| `invalid_curie` | A entrada não tem a estrutura mínima `prefix:accession` |
| `invalid_accession` | A accession não corresponde ao padrão local |
| `incompatible_node_type` | Tipo solicitado ou nó encontrado é incompatível com o perfil |
| `incompatible_taxon` | O taxon solicitado difere do taxon anotado no nó |
| `taxon_unverified` | Foi solicitado taxon, mas o nó não tem taxon anotado |
| `ambiguous` | Há ambiguidade de correspondência local |
| `duplicate_conflict` | Mais de um nó canônico reivindica a mesma referência |

O status `matched` é estritamente local. A resposta sempre informa que nenhuma consulta externa foi executada.

## Regras de identidade

- Um namespace/accession pode pertencer a no máximo um nó canônico na tabela de cross-references.
- Dados legados da propriedade JSON `identifiers` são inspecionados para detectar colisões antes de adicionar assertions novas.
- Sinônimos não são identificadores estáveis.
- Um sinônimo `exact` é uma proposta lexical revisável, não uma instrução para fundir nós.
- O autor de uma proposta de sinônimo não pode revisar a própria proposta.
- Não há inferência de ortologia, homologia ou equivalência entre espécies.
