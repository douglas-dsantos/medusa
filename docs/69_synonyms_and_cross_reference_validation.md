# V3.8.0 — Sinônimos e validação de cross-references

## Sinônimos

A proposta de sinônimo requer referência e tipo:

- `exact`: termo declarado como intercambiável na definição da fonte;
- `related`: relacionado semanticamente, sem equivalência estrita;
- `broad`: termo mais amplo;
- `narrow`: termo mais específico.

Uma proposta é `pending` até a primeira revisão. A revisão pode aceitar, rejeitar ou solicitar alterações. A aplicação usa a decisão mais recente para exibição, preservando todas as decisões. Revisão independente é obrigatória. Sinônimo aceito continua sem efeito de merge e não substitui identificador canônico.

## Cross-reference assertion

Uma assertion liga `namespace + accession` a um `node_id`. A aplicação valida existência do nó, status do namespace, compatibilidade de tipo e formato. Uma constraint única impede que dois nós novos reivindiquem a mesma combinação namespace/accession.

Se dados legados em `node.identifiers` já reivindicarem o accession por outro nó, a assertion é bloqueada para reconciliação manual.

## API

### Validar

`POST /biological-identifiers/validate`

```json
{
  "validation_id": "VAL-001",
  "identifier": "hgnc:1234",
  "requested_node_type": "gene",
  "requested_taxon_id": "9606"
}
```

A resposta registra status, candidatos, detalhes, solicitante e timestamp. A requisição não faz HTTP externo.

### Registrar assertion

`POST /biological-identifiers/nodes/{node_id}/identifiers`

Requer curador/admin. Prefixo e accession precisam corresponder ao perfil. Uma assertion duplicada ou conflitante retorna conflito HTTP 409.

### Propor e revisar sinônimo

- `POST /biological-identifiers/nodes/{node_id}/synonyms`
- `POST /biological-identifiers/synonyms/{synonym_id}/reviews`

O autor não pode revisar a própria proposta. A revisão registra decisão e justificativa imutáveis.

## Validação de resultado

A palavra `matched` significa uma correspondência única dentro do registro local do MEDUSA. Não é sinônimo de "validado pela fonte", "biologicamente equivalente", "curado pelo fornecedor" ou "cientificamente verdadeiro".
