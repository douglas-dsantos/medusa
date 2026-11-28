# 47 — Sensibilidade global e incerteza paramétrica

## 1. Sensibilidade local versus global

A sensibilidade local herdada da V3.3.3 perturba cada parâmetro próximo ao ponto nominal. O resultado pode mudar conforme o ponto escolhido e não representa por si só o comportamento no intervalo completo.

A V3.4.0 acrescenta o screening de Morris: parâmetros são normalizados para a faixa declarada e perturbados em trajetórias OAT aleatorizadas. Para cada saída terminal, calcula:

- `mu`: média assinada dos efeitos elementares;
- `mu_star`: média dos valores absolutos dos efeitos elementares, usada para triagem de influência;
- `sigma`: desvio-padrão dos efeitos, que pode refletir efeitos não lineares e/ou interações.

`relative_mu_star_percent` normaliza `mu_star` entre os parâmetros de uma saída. É uma participação relativa para triagem, não uma contribuição percentual causal ou uma decomposição da variância.

O método de Morris é reconhecido como screening eficiente e qualitativo, não substitui métodos de variância como Sobol quando a pergunta exige índices de primeira ordem ou efeitos totais calibrados.

## 2. Amostragem e limites

`global_sensitivity_trajectories` aceita 5–100 trajetórias; `global_sensitivity_levels` aceita 4, 6 ou 8 níveis. Cada parâmetro percorre seu intervalo `lower_bound`–`upper_bound`, com uma semente registrada.

O cálculo usa o valor final de cada estado. Sensibilidade da curva inteira, picos, tempos de pico, área sob a curva e outputs funcionais derivados não fazem parte desta entrega.

## 3. Ensemble Monte Carlo

Quando `uncertainty_samples` é ativado (50–2000), cada parâmetro é amostrado independentemente por distribuição uniforme no intervalo declarado. Cada vetor de parâmetros é integrado e o sistema resume o estado final por média, desvio-padrão, mediana, quantis 2,5/97,5%, mínimo e máximo observados.

A semente permite reprodução. As hipóteses precisam permanecer visíveis:

- independência entre parâmetros;
- distribuição uniforme limitada por `lower_bound`/`upper_bound`;
- somente incerteza paramétrica, sem ruído de medição, variabilidade do processo ou incerteza de estrutura/modelo;
- limites declarados não são automaticamente uma distribuição de probabilidade baseada em evidências.

Os quantis 2,5% e 97,5% do ensemble não são intervalo de confiança nem intervalo de credibilidade. Não se deve convertê-los em probabilidade clínica ou faixa de referência.

## 4. Custo computacional

Com `p` parâmetros e `r` trajetórias Morris, o screening usa aproximadamente `r*(p+1)` integrações de saída terminal. O ensemble usa uma integração por amostra. O número de parâmetros e limites foram restritos para que a API não dispare análises arbitrariamente grandes.

## 5. Próximas evoluções

Antes de índices Sobol, será necessário estabelecer desenho de amostragem e orçamento computacional, testar estimadores de primeira ordem/total, convergência dos índices, interações e outputs dependentes do tempo. A V3.4.0 não implementa Sobol.
