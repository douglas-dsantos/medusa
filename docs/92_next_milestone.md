# Próximo marco — MEDUSA V4.6.0

## Observability, Backup Automation & Disaster-Recovery Drills

A próxima etapa recomendada é adicionar observabilidade e ensaios documentados de recuperação:

1. Métricas de duração, falhas, bloqueios, leases expiradas e retries idempotentes.
2. Identificadores de correlação entre importação, plano, execução e promoção.
3. Verificações periódicas de integridade do hash-chain, sem modificar o ledger.
4. Política de retenção e rotação de backups completos do banco.
5. Ensaios automatizados de restauração em ambiente isolado, comparando contagens e digests.
6. Alertas operacionais para leases expiradas e execuções interrompidas.
7. Primeira validação PostgreSQL real com testes concorrentes em duas sessões e falha simulada.

Não automatizar uma restauração sobre produção nem retomar promoções parciais sem revisão humana. O marco V4.6 deve fortalecer observabilidade e recuperação antes de ampliar fontes ou volume de ingestão.
