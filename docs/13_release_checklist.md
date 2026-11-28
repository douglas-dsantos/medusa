# Checklist de liberação — MEDUSA Data Core

## Verificação local

- [ ] Python 3.11+ instalado.
- [ ] Ambiente virtual ativado.
- [ ] Dependências instaladas.
- [ ] `.env` criado a partir de `.env.example`.
- [ ] Banco configurado.
- [ ] `alembic upgrade head` executado.
- [ ] `pytest` executado sem falhas.
- [ ] API executada localmente.
- [ ] Catálogo com 16 domínios conferido.
- [ ] Fluxo sintético de dataset → sujeito → método → variável → medição testado.
- [ ] Consulta de auditoria conferida.
- [ ] Teste negativo de unidade e proveniência conferido.

## Bloqueios para produção

- [ ] Autenticação OIDC/MFA.
- [ ] RBAC/ABAC.
- [ ] Segredos em secret manager.
- [ ] TLS e criptografia do banco/backups.
- [ ] Segregação de tenants/projetos.
- [ ] Política de consentimento/base legal/ética.
- [ ] Revisão de segurança.
- [ ] Retenção e descarte.
- [ ] Monitoramento e resposta a incidentes.
- [ ] Backup e restore testados.
- [ ] Validação UCUM e terminologias.
- [ ] Processo de correção/supersessão de dados.
- [ ] Revisão institucional antes de qualquer dado de saúde não sintético.
