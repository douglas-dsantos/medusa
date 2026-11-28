# 43 — Metodologia, identificabilidade e referências do V3.3.3

## Como interpretar modelos mecanísticos

Uma EDO codifica hipóteses sobre estados, fluxos e parâmetros. Uma execução bem-sucedida demonstra somente que a especificação foi numericamente integrada sob condições definidas. Isso não demonstra que a topologia, as taxas, os estados ou os parâmetros correspondam à biologia real.

## Distinções obrigatórias

1. **Sensibilidade:** quanto uma saída simulada muda quando um parâmetro é perturbado localmente.
2. **Identificabilidade estrutural:** se os parâmetros podem, em princípio, ser recuperados de forma única a partir da estrutura matemática e de observações ideais.
3. **Identificabilidade prática:** se os dados disponíveis, com ruído, cobertura e desenho reais, permitem estimar esses parâmetros com precisão.
4. **Incerteza:** faixa de resultados compatíveis com incerteza nos parâmetros, dados, modelo e estrutura.

V3.3.3 implementa somente um rastreio local de sensibilidade em saídas simuladas. Não executa prova estrutural, ajuste a dados ou diagnóstico prático de identificabilidade.

## Por que isso importa

Parâmetros podem produzir saídas semelhantes; dados escassos ou pouco informativos dificultam distinguir parâmetros e estruturas. A sensibilidade ajuda a localizar parâmetros influentes, mas não substitui uma análise formal de identificabilidade nem a avaliação de incerteza. A documentação de modelos e benchmarking com dados são importantes para a reprodutibilidade e a interpretação.

## Referências externas

- Wieland, F.-G. et al. (2025). *On structural and practical identifiability: Current status and update of results*. Current Opinion in Systems Biology, 41, 100546. https://doi.org/10.1016/j.coisb.2025.100546
- Preston, A. et al. (2025). *Think before you fit: Parameter identifiability, sensitivity and uncertainty in systems biology models*. Current Opinion in Systems Biology, 42, 100563. https://doi.org/10.1016/j.coisb.2025.100563
- Wanika, L. et al. (2024). *Structural and practical identifiability analysis in bioengineering: a beginner's guide*. Journal of Biological Engineering, 18, 20. https://doi.org/10.1186/s13036-024-00410-x
- Hucka, M. et al. (2019). *The Systems Biology Markup Language (SBML): Language Specification for Level 3 Version 2 Core Release 2*. Journal of Integrative Bioinformatics, 16(2), 20190021. https://sbml.org/documents/specifications/

Essas referências orientam a engenharia e a metodologia; não validam os modelos abstratos incluídos nesta release.
