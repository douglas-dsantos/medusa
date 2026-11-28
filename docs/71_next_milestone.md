# Próximo marco — MEDUSA V3.9.0

Recomendação: **External Reference Adapters & Versioned Source Sync**.

1. Definir adaptadores isolados por fonte com schema de resposta, limites de taxa, timeout e retries.
2. Implementar primeiro uma integração de consulta pontual para uma fonte, começando por HGNC ou UniProtKB.
3. Capturar data/hora, versão/release, request digest, response digest e URL de origem.
4. Separar resposta externa bruta, mapeamento local e aprovação curatorial.
5. Respeitar limites e termos da fonte; para HGNC, a documentação de serviço recomenda limitar chamadas para evitar sobrecarregar a API.
6. Criar testes de contrato usando fixtures gravadas, sem depender da disponibilidade remota para a suíte normal.
7. Adicionar uma verificação opcional de integridade contra a fonte real, desligada por padrão.

Não integrar todas as fontes de uma vez. Escolher uma fonte, validar contrato e licença, medir limites e só então expandir. Nenhum adaptador poderá fundir entidades nem promover automaticamente assertions sem revisão.

Referência operacional para um futuro adaptador HGNC: a documentação oficial da REST API pede que clientes não excedam 10 chamadas por segundo; o MEDUSA deve implementar uma taxa significativamente conservadora, cache por release e backoff para erros antes de ativar qualquer consulta remota. Isso não significa que o adaptador esteja incluído na V3.8.0.
