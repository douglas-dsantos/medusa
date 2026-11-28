# Próximo marco — MEDUSA V4.1.0

## Snapshot-to-mapping workflow orchestration

A próxima etapa deve tornar o fluxo de revisão mais operacional sem automatizar decisões científicas:

1. Criar rascunhos de mapeamento a partir dos candidatos normalizados, inicialmente apenas com status `unmapped` ou `ambiguous`.
2. Mostrar compatibilidade de tipo de entidade, namespace e taxon como verificações separadas.
3. Permitir que curadores comparem snapshot anterior e atual antes de revisar a proposta.
4. Ligar revisões a um digest preciso do snapshot e do payload proposto.
5. Criar relatórios de lote com pendências, duplicidades, rejeições e registros ignorados.
6. Preservar a revisão independente de termos, mapeamentos e promoção existentes.
7. Não gerar automaticamente arestas, associações, mecanismos ou hipóteses causais.

O escopo permanece HGNC, UniProtKB e Reactome até que os conectores e seus contratos estejam testados em ambiente operacional.
