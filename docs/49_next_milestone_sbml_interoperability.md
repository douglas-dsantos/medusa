# 49 — Próximo marco: MEDUSA V3.4.1 SBML Interoperability

## Objetivo

Criar uma camada de intercâmbio de modelos entre MEDUSA e ferramentas compatíveis com Systems Biology Markup Language (SBML), sem presumir que converter XML valida a biologia do modelo.

## Escopo proposto

1. Especificar uma subset explícita de SBML Level 3 Version 2 Core compatível com o executor atual: compartments simples, species abstratas, parâmetros constantes, reações e kinetic laws de ação de massa.
2. Implementar exportação de modelo MEDUSA para SBML e importação apenas para subset suportada.
3. Preservar anotações de proveniência, unidade temporal, unidades de estados/parâmetros e limitações.
4. Validar XML contra esquema SBML e validar semântica por ferramenta independente (preferência por libSBML quando disponível).
5. Adicionar fixtures de ida/volta e comparar o comportamento ODE entre modelo original e importado/exportado.
6. Rejeitar claramente constructs não suportados (events, rules, assignment/rate rules, packages, compartments dinâmicos, kinetic law arbitrária, species com semantics não representadas).

## Por que não incluir uma conversão incompleta na V3.4.0

SBML Level 3 Core tem arquitetura modular: o Core é ampliado por pacotes opcionais. A validação sintática de XML, por si só, não garante semântica correta. O mapeamento de unidade, compartimento, species amount/concentration e kinetic law precisa estar definido de forma explícita antes de declarar interoperabilidade.

## Referências

- SBML.org. *SBML Level 3 Version 2 Core*, Release 2 (2019). https://sbml.org/documents/specifications/level-3/version-2/core/
- Hucka, M. et al. (2018). The Systems Biology Markup Language (SBML): Language Specification for Level 3 Version 2 Core. *Journal of Integrative Bioinformatics*, 15(1), 20170081. https://doi.org/10.1515/jib-2017-0081

## Critério de saída

A V3.4.1 só poderá declarar intercâmbio básico quando fixtures de exportação e importação, validação semântica independente e equivalência numérica sob tolerâncias declaradas tiverem sido executadas. Não implica validação biológica.
