# 50 — Métodos numéricos e referências da V3.4.0

## Integração ODE e tolerâncias

O motor base usa o solver RK45 do `scipy.integrate.solve_ivp`. A rotina compara níveis sucessivamente mais estritos de `rtol`/`atol` e executa uma integração DOP853 adicional. O SciPy descreve RK45 como método explícito Runge–Kutta de ordem 5(4), e DOP853 como método explícito de ordem 8; métodos explícitos são indicados para problemas não rígidos, enquanto Radau e BDF são opções implícitas para problemas rígidos. A MEDUSA não identifica automaticamente rigidez nem troca para solver implícito nesta release.

Referências:

- SciPy documentation. `solve_ivp`, Integration and ODEs. https://docs.scipy.org/doc/scipy/reference/generated/scipy.integrate.solve_ivp.html
- SciPy documentation. `RK45`. https://docs.scipy.org/doc/scipy/reference/generated/scipy.integrate.RK45.html

## Screening de sensibilidade global

Morris (1991) introduziu planos de amostragem para experimentos computacionais com efeitos elementares OAT. O método fornece triagem eficiente dos fatores, sem ser uma decomposição da variância de saída. Sumner, Shephard e Bogle discutem o uso de análise de sensibilidade global em saídas dependentes do tempo em modelos de biologia de sistemas e comparam Morris com métodos baseados em variância, salientando o trade-off de custo e informação.

Referências:

- Morris, M. D. (1991). Factorial Sampling Plans for Preliminary Computational Experiments. *Technometrics*, 33(2), 161–174. https://doi.org/10.1080/00401706.1991.10484804
- Sumner, T., Shephard, E., & Bogle, I. D. L. (2012). A methodology for global-sensitivity analysis of time-dependent outputs in systems biology modelling. *Journal of the Royal Society Interface*, 9(74), 2156–2166. https://doi.org/10.1098/rsif.2011.0891

## Interpretação de incerteza

Incerteza paramétrica só é tão defensável quanto as distribuições atribuídas aos parâmetros. A V3.4.0 utiliza uniforme independente sobre limites declarados como opção de engenharia para testar propagação numérica. Não presume que essa distribuição seja a crença científica apropriada; não propaga incerteza de observação, processo, estrutura ou escolha do modelo.

## Relação com SBML

O SBML Level 3 Version 2 Core é um padrão declarativo e modular para intercâmbio de modelos computacionais; seus pacotes adicionam capacidades específicas. A interoperabilidade está planejada para uma release posterior porque unidade, compartment/species semantics e kinetic law precisam de mapeamento validado, não apenas geração de XML.

Referências:

- SBML.org. SBML Level 3 Version 2 Core, Release 2. https://sbml.org/documents/specifications/level-3/version-2/core/
- Hucka, M. et al. (2018). The Systems Biology Markup Language (SBML): Language Specification for Level 3 Version 2 Core. *Journal of Integrative Bioinformatics*, 15(1), 20190081. https://doi.org/10.1515/jib-2017-0081
