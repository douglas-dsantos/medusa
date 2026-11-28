# V3.8.0 — Taxonomia e compatibilidade entre espécies

## Registro local

`biological_taxa` guarda `taxon_id`, nome científico, rank, taxon pai, release, referência e autor da inserção. É append-only. Os dados não são automaticamente atualizados pelo NCBI Taxonomy.

A referência taxonômica mais comum no ecossistema é NCBI Taxonomy, e modelos como Biolink representam taxon como CURIE da ontologia NCBITaxon. O MEDUSA registra o taxon local como string numérica para facilitar a comparação com `taxon_id` já disponível em nós.

## Comparação na V3.8

- Taxon solicitado igual ao valor anotado no nó: passa a comparação simples.
- Taxon solicitado diferente: `incompatible_taxon`.
- Taxon solicitado e nó sem taxon: `taxon_unverified`.
- Sem taxon solicitado: a comparação taxonômica não é reivindicada.

A igualdade de strings não prova identificação taxonômica correta nem equivalência entre subespécies, cepas, linhagens ou versões de taxonomia. A API não percorre relações pai/filho, não infere que um táxon ancestral seja compatível e não infere ortologia.

## Próximas capacidades necessárias

- Sincronização controlada por release do NCBI Taxonomy.
- Registro de nome preferido, sinônimos, rank e relações parentais versionadas.
- Validação de integridade acíclica da árvore e detecção de merged/deleted taxids.
- Relações de equivalência/homologia/ortologia separadas de identidade.
- Regras explícitas para espécie, subespécie, cepa, cultivar e linhagem.

Nenhuma dessas funções é simulada nesta release.
