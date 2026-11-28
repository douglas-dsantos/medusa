# Próximo marco — MEDUSA V3.7.0

## Proposed: Curated Import Mapping & Provenance Lineage

A próxima etapa pode implementar:

1. Perfis de mapeamento versionados por fonte e tipo de entidade.
2. Resolução explícita de identificadores externos, com namespace, versão e regras de equivalência.
3. Relatório por linha: importada, duplicada, inválida, não mapeada ou rejeitada.
4. Promoção transacional e revisada de staging para nós/arestas/evidências canônicos.
5. Linhagem bidirecional entre lote, registro original, nó/aresta canônico e snapshot de rede.
6. Comparação entre versões de catálogos externos e reprodutibilidade do processo de importação.

A automação deve continuar conservadora: nenhuma associação estatística vira causalidade por mapeamento; duplicatas e colisões de identificadores não podem ser resolvidas silenciosamente; licença e proveniência devem acompanhar cada registro.
