# Segurança, privacidade e governança — MEDUSA V3.2.2

## Nível atual

Protótipo de pesquisa com autenticação JWT local, senha Argon2 e RBAC básico. O ambiente recomendado continua sendo dados sintéticos. Não está pronto para dados reais de saúde.

## Controles implementados

| Risco | Mitigação prototípica | Limite |
|---|---|---|
| Conta/credencial | Argon2, JWT com expiração, papel consultado no banco | Sem MFA, reset, lockout ou rate limit |
| Acesso por função | viewer/researcher/curator/admin | Sem ABAC, tenant ou isolamento por projeto |
| Segredo JWT | Não inicia sessão com placeholder; segredo vem do ambiente | Sem rotação/KMS/secret manager |
| Alteração de dados de pesquisa | Append-only no ORM e triggers no banco para objetos críticos | DBA/superuser pode alterar esquema e controles |
| Auditoria | Evento de login e escrita com ator autenticado | Sem SIEM/WORM externo |
| Inserção de dado não sintético | Bloqueado por padrão | A flag de configuração não aprova uso real |

## Regras antes de dados humanos

1. Aprovação ética aplicável e protocolo documentado.
2. Base legal, finalidade e autorização verificadas pela instituição responsável.
3. Consentimento quando aplicável.
4. Pseudonimização com chave separada e custódia institucional.
5. Proibição de dados diretamente identificáveis no Data Core.
6. Autenticação forte, segregação de projeto e menor privilégio.
7. TLS e criptografia em repouso com gestão de chaves.
8. Auditoria centralizada e monitorada.
9. Plano de retenção, descarte, backup, recuperação e resposta a incidentes.
10. Avaliação LGPD e análise de impacto quando aplicável.
11. Revisão regulatória caso o software passe a apoiar diagnóstico/prognóstico/terapia.

A flag `MEDUSA_ALLOW_NON_SYNTHETIC_DATA=true` remove um bloqueio de engenharia; não constitui autorização ética, legal ou institucional.
