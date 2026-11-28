# Mapeamento ciência → dados

Este documento separa conceitos encontrados nos livros enviados das decisões de engenharia construídas para o projeto.

| Fonte | Conteúdo consultado | Consequência de modelagem |
|---|---|---|
| McDonald, *Biology of Aging*, 2ª ed., cap. 1–2 | Variabilidade individual, sistemas biology, medida individual e longitudinal | Guardar série temporal, população/fonte e contexto do biomarcador; não produzir idade única automática |
| Guyton & Hall, 15ª ed., cap. 1 | Homeostase, feedback, compensações fisiológicas e interação de sistemas | Manter domínio biológico e relações entre sistemas; não avaliar órgão isoladamente |
| Alberts et al., *Molecular Biology of the Cell*, 7ª ed., capítulos sobre organização/regulação celular e análise de sistemas | Redes regulatórias e variabilidade estocástica de células | Permitir níveis de amostra/tecido/célula e registrar método/contexto; evitar pressupor homogeneidade |
| Nelson, Cox & Hoskins, *Lehninger*, 8ª ed., cap. 19 | Fosforilação oxidativa e múltiplas funções mitocondriais | Não reduzir estado mitocondrial a um único indicador de ATP |
| Atala et al., *Principles of Regenerative Medicine*, 3ª ed., capítulos sobre ECM, células-tronco, biomateriais e biocompatibilidade | Microambiente, scaffolds, heterogeneidade, segurança e tradução | Incluir método, origem celular/material, contexto do tecido, segurança e desfechos funcionais |
| Klipp et al., *Systems Biology: A Textbook*, 2009, introdução/sumário consultados visualmente | Formulação de modelos, sistemas dinâmicos, identificação/ajuste de parâmetros, redes, modelos estocásticos | Preservar versão de modelo, dados de treino, entradas, parâmetros, incerteza e estado de validação |

## O que é projeto de engenharia, não afirmação dos livros

As entidades `Dataset`, `ResearchSubject`, `Measurement`, `VariableDefinition`, `ModelVersion`, `MeasurementLineage` e `AuditEvent` são decisões de arquitetura da MEDUSA. Os livros fornecem fundamentos conceituais, mas não prescrevem esse esquema de banco.

## Limitação bibliográfica

O PDF de *Systems Biology: A Textbook* está digitalizado e a extração textual é insuficiente. O mapeamento dessa fonte foi limitado à identificação visual da capa, introdução e sumário; afirmações detalhadas sobre capítulos devem aguardar leitura visual dirigida.
