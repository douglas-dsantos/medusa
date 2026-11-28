# Próximo marco — MEDUSA V3.4.0 (proposta)

O passo posterior não deve aumentar a complexidade das EDOs sem antes fortalecer a validação matemática. Proposta: **Model Verification & Uncertainty Foundation**.

1. Adicionar testes de convergência numérica com redução de passo e tolerâncias.
2. Implementar verificação automática de unidades/dimensões e invariantes declarados pelo curador.
3. Adicionar condições iniciais e cenários parametrizados sob controle de versão.
4. Criar análise de sensibilidade global (por exemplo, Morris ou Sobol), com limites e sementes registrados.
5. Introduzir intervalos de incerteza por ensembles de parâmetros, deixando claro que não são intervalos clínicos.
6. Estudar importação/exportação SBML Level 3 para interoperabilidade, preservando a semântica e as limitações do formato.
7. Integrar ferramenta externa de identificabilidade estrutural somente depois de um contrato e validação próprios.
8. Validar PostgreSQL real, permissões, triggers, concorrência e volume com dados sintéticos.

## Fora do escopo até nova validação

- Calibração de modelos biológicos com dados humanos/animais.
- Rejuvenescimento, idade biológica ou idade de órgãos.
- Recomendações de intervenção, edição genética ou protocolos experimentais em humanos.
- Conclusões causais baseadas em associação de mecanismos no catálogo.
