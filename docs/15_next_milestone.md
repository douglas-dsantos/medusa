# Próximo marco — MEDUSA V3.2.3 Validation Lab

A V3.2.3 deve ser construída antes de qualquer estimador de idade biológica.

## Entregáveis

1. `ValidationProtocol`: protocolo versionado com população, variável-alvo, desfecho, split strategy e plano analítico.
2. `EvaluationRun`: execução de avaliação vinculada a `ModelRun`, dataset e protocolo.
3. Métricas para regressão/classificação, com intervalos de confiança e calibração.
4. Avaliação temporal/externa e análise por subgrupo.
5. Relatório de leakage, missingness, drift e limites de generalização.
6. Gate de promoção de modelo: experimental → internal → external, com revisão e trilha.
7. Dataset sintético de referência para demonstrar o pipeline, sem fingir que ele valida biologia.

## Critério de conclusão

Reproduzir uma avaliação de um modelo demonstrativo em dados sintéticos, com todos os parâmetros, splits, métricas e limitações armazenados. Nenhum score será apresentado como idade biológica ou resultado clínico.
