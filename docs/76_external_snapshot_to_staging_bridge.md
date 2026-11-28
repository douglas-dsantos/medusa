# V4.0.0 — External Snapshot to Curated Staging Bridge

## Propósito

A V4.0.0 cria uma ponte determinística entre um snapshot bem-sucedido de HGNC, UniProtKB ou Reactome e o mecanismo de importação curada já existente no MEDUSA.

O snapshot externo permanece imutável na tabela `biological_external_reference_fetches`. A ponte cria um novo `biological_network_import_batches` com `source_catalog=generic`, pois os catálogos da importação curada legada ainda não incluem HGNC e UniProt. O catálogo específico da fonte, o `fetch_id`, a release, o digest de resposta e a versão do transformador ficam preservados no perfil de mapeamento e em `biological_external_staging_bridges`. Na promoção futura, a linhagem recupera o catálogo real da origem a partir do perfil, e não registra genericamente `generic`.

## Fluxo

1. O cliente executa uma consulta permitida em `POST /external-references/lookups`.
2. O MEDUSA armazena a resposta bruta, status, release declarada, URI e digest.
3. Um pesquisador ou curador solicita a ponte em `POST /external-references/staging-bridges`.
4. O transformador valida a forma da resposta e gera apenas candidatos de nós.
5. O lote fica em quarentena na infraestrutura de importação curada.
6. O usuário consulta sugestões locais e propõe os mapeamentos.
7. A avaliação dos termos, a revisão independente dos mapeamentos e a promoção continuam sob os controles V3.7.0.

## Contrato da transformação

A transformação é versionada (`1.0.0`) e não pretende ser um parser completo das bases de origem.

- HGNC: aceita `response.docs[]` com `hgnc_id` numérico e `symbol`; cria candidato `gene`, taxon 9606.
- UniProtKB: aceita uma entrada com `primaryAccession`; cria candidato `protein`; usa `organism.taxonId` quando informado.
- Reactome: aceita `stId` e `displayName` para `Pathway`, `Reaction` ou `ReactionlikeEvent`; cria candidato `process`; extrai taxon somente quando presente na estrutura retornada.

Campos normalizados: identificador de origem, CURIE, namespace, rótulo, tipo de nó, taxon, organismo, descrição, sinônimos selecionados, digest do registro, `fetch_id`, digest do snapshot, release e URI.

O corpo original completo permanece acessível no snapshot. A staging guarda campos selecionados e o digest individual, evitando duplicar todo o JSON bruto.

## Limites e controles

- Apenas snapshots com `fetch_status=success`, JSON armazenado e digest podem ser usados.
- Um snapshot pode ser ligado a um único bridge; `fetch_id` e `import_id` são únicos.
- Limite de 500 registros e 500 KB para o payload normalizado.
- Reactome só produz candidatos `process` para classes explicitamente aceitas; outros objetos são rejeitados/contabilizados como ignorados.
- Não são criadas arestas, interações, evidências, identificadores canônicos ou afirmações de identidade automaticamente.
- A rota de sugestões de mapeamento é somente leitura.
- O registro canônico não muda com a criação do bridge.
- Termos/licenças e mapeamentos continuam sujeitos aos fluxos independentes já existentes.

## Endpoints

- `POST /external-references/staging-bridges`: cria bridge e lote em quarentena.
- `GET /external-references/staging-bridges`: lista bridges.
- `GET /external-references/staging-bridges/{bridge_id}`: consulta metadados e estado do lote.
- `GET /external-references/staging-bridges/{bridge_id}/records`: consulta registros normalizados.
- `GET /biological-network/imports/{import_id}/mapping-suggestions`: gera sugestões locais sem gravar decisões.
- Endpoints V3.7.0 de mapeamento, revisão de termos e promoção continuam válidos.

## Modelo de confiança

O digest SHA-256 detecta alteração de bytes/canonical JSON do snapshot e do payload normalizado; não autentica a fonte e não verifica a correção biológica. A presença de um identificador oficial não comprova equivalência semântica com um nó do MEDUSA. Similaridade de rótulo e coincidência de identificador são apenas candidatos a revisão.
