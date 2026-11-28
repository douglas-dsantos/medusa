# 42 — MEDUSA V3.3.3 Mechanistic Modeling Foundation

## Objetivo

Criar a primeira infraestrutura executável para representar e simular hipóteses dinâmicas por equações diferenciais ordinárias (EDOs), com parâmetros rastreáveis, resultados reprodutíveis e limites científicos explícitos. A V3.3.3 não afirma que qualquer modelo incluído representa corretamente um processo biológico.

## Escopo implementado

A release inclui um registro versionado e append-only de definições de modelos (`mechanistic_models`) e resultados de execução (`mechanistic_runs`). Uma definição guarda variáveis de estado, unidades declaradas, parâmetros, limites, reações e referências opcionais ao catálogo de mecanismos. A ligação ao catálogo é apenas uma associação curatorial e não estabelece causalidade.

O executor `restricted_mass_action_ode` representa redes de reações por ação de massa:

- taxa da reação: `v_j = k_j * produto(x_i ** ordem_ij)` para os reagentes definidos;
- dinâmica dos estados: `dx/dt = S * v`, em que `S` é a matriz estequiométrica;
- integração numérica com `scipy.integrate.solve_ivp` e método `RK45`;
- condições iniciais não negativas, parâmetros positivos dentro dos limites declarados e malha temporal estritamente crescente.

O escopo atual limita-se a 10 variáveis de estado, 12 parâmetros, 30 reações e 200 pontos temporais. Reagentes e produtos devem pertencer ao conjunto de estados registrados. A soma dos coeficientes de cada reação não precisa ser zero, pois o protótipo não impõe conservação de massa universal.

## Análise de sensibilidade local

Para cada parâmetro, o executor perturba localmente o valor por diferenças finitas centrais ou unilaterais junto a limites, recalcula a trajetória e constrói uma matriz de sensibilidade normalizada. Um valor final por estado também é resumido como elasticidade local quando o estado de saída não está próximo de zero. A SVD fornece valores singulares, posto numérico e número de condição.

A classificação reportada (`rank_deficient_at_evaluated_point`, `ill_conditioned_at_evaluated_point` ou `full_rank_local_sensitivity_only`) é apenas um alerta numérico local. A matriz usa estados simulados do próprio modelo, não observações experimentais com ruído. Mesmo posto completo não comprova identificabilidade estrutural nem identificabilidade prática.

## Segurança e rastreabilidade

- Não há `eval`, `exec`, import dinâmico ou expressão arbitrária fornecida pelo usuário.
- Os dois registros são imutáveis via ORM e triggers SQL do banco.
- A API exige dataset aprovado de origem sintética para executar o modelo.
- A definição e a entrada/saída têm hashes SHA-256; cada execução é persistida com versão do motor.
- Cada registro é acompanhado por evento de auditoria.

## O que ainda não está implementado

Sem ajuste de parâmetros contra dados observacionais, estimação bayesiana/frequentista, perfil de verossimilhança, análise de incerteza paramétrica, desenho ótimo de experimentos, comparação formal de estruturas, análise estrutural por ferramentas como STRIKE-GOLDD/GenSSI/SIAN, atrasos, estocasticidade, PDEs, modelos híbridos ou troca SBML. Unidades são anotadas, mas consistência dimensional não é validada automaticamente.

## Exemplo didático

O exemplo usa três compartimentos abstratos `A`, `B` e `C`, conectados por `A → B → C`. Os números são arbitrários e escolhidos para testar integração, conservação sintética do total e sensibilidade dos parâmetros. Não representam moléculas, células, órgãos, envelhecimento ou tratamento.
