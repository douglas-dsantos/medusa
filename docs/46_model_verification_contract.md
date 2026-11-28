# 46 — MEDUSA V3.4.0: contrato de verificação de modelos

## Objetivo

A V3.3.3 permitia registrar e integrar uma rede ODE restrita. A V3.4.0 acrescenta verificações que detectam algumas classes de inconsistência matemática/numérica antes que o resultado seja interpretado. Elas não validam o mecanismo biológico representado.

## 1. Unidades

O módulo `medusa.mechanistic.units` usa um parser pequeno e fechado. Não avalia código, expressões Python ou nomes arbitrários. A unidade dos valores de tempo é declarada por `time_unit`; quando ausente, a compatibilidade retroativa usa `time`.

Para uma taxa de ação de massa

`v = k * Π(S_i ** n_i)`,

a ordem total é `q = Σ n_i`. Se todos os estados da rede compartilham a mesma unidade `U`, então a unidade dimensional esperada para `k` é:

`U ** (1 - q) / time_unit`.

A verificação exige dimensões e fator de escala compatíveis com a unidade declarada. Os estados de uma rede devem compartilhar dimensão e escala, pois o motor soma suas derivadas por meio dos coeficientes estequiométricos sem conversões específicas por estado.

O parser aceita um vocabulário delimitado (por exemplo `a.u.`, `mol`, `mmol`, `L`, `mL`, `s`, `min`, `h`, `day`) e operadores `*`, `/`, parênteses e expoentes inteiros de -6 a 6. Unidades não reconhecidas são rejeitadas. Isso não substitui uma biblioteca geral de metrologia nem uma revisão dimensional independente.

## 2. Invariantes estequiométricos

A matriz estequiométrica `S` contém estados nas linhas e reações nas colunas. Vetores `w` que satisfaçam `wᵀS = 0` pertencem ao espaço nulo à esquerda. Cada vetor independente produz uma combinação linear `wᵀx` que deve permanecer constante sob a dinâmica descrita, dentro do erro numérico.

O relatório apresenta a matriz, o posto, os coeficientes dos invariantes e o desvio máximo relativo ao longo da trajetória simulada.

**Limite:** um invariante algébrico não é necessariamente massa física, massa elementar, energia ou quantidade conservada de uma entidade biológica. A interpretação depende da qualidade e semântica da estequiometria fornecida.

## 3. Convergência e comparação de integradores

O sistema executa:

1. RK45 com `rtol` e `atol` solicitados;
2. RK45 com tolerâncias 10 vezes menores;
3. RK45 com tolerâncias 100 vezes menores (com piso numérico interno);
4. DOP853 na tolerância mais estrita usada na comparação.

As métricas incluem erro absoluto máximo e erro máximo escalado, comparando trajetórias nos mesmos pontos de avaliação. A classificação `consistent_under_tested_tolerances` indica que as comparações passaram os limites definidos pelo protótipo. `consistency_not_confirmed` é um alerta para revisar o modelo, escalas, rigidez e integrador.

O resultado não é uma prova formal de convergência, estabilidade matemática, positividade geral ou adequação do solver para todos os regimes. Sistemas rígidos podem demandar métodos implícitos (por exemplo Radau/BDF) e testes específicos.

## 4. Proveniência

A definição versionada e cada execução seguem append-only. Os novos campos ficam dentro de `run_parameters` e do resultado JSON existente, incluídos no hash de entrada/saída. Não há tabela nova nem migração adicional.

## 5. Critérios de rejeição

- Expressão de unidade não reconhecida.
- Dimensão/escala incompatível entre estados acoplados.
- Unidade dimensionalmente incompatível para parâmetro cinético.
- Intervalos de parâmetros degenerados para Morris/ensemble.
- Valores não finitos, pontos no tempo fora de ordem, estado inicial negativo ou integração que saia da região não negativa.

## 6. Compatibilidade

Modelos registrados na V3.3.3 não têm `time_unit`. Eles continuam utilizáveis com unidade temporal abstrata `time`. Novos modelos devem declarar `time_unit` quando os valores de tempo forem segundos, minutos, horas ou dias.
