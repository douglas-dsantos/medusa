# Estado do ambiente desta execução

O preflight completo foi executado em 10 nov 2026 UTC dentro do ambiente de build do assistente, não no computador do usuário.

| Item | Resultado |
|---|---|
| Python | 3.13.5 — compatível com o mínimo 3.11 |
| Espaço livre | 29,68 GiB no filesystem de build |
| RAM disponível ao processo | 4,50 GiB reportados pelo host de execução |
| CPU lógica exposta | 3 |
| Salmon | Ausente |
| FastQC | Ausente |
| Rscript | Ausente |
| tximport / DESeq2 | Não verificáveis sem Rscript |
| DNS NCBI GEO | Falhou |
| DNS ENA | Falhou |
| DNS Ensembl | Falhou |
| DNS PMC | Falhou |
| Preflight | `blocked` |

A resolução GEO/ENA foi tentada três vezes pelo downloader RI4 e falhou por `Temporary failure in name resolution`. Nenhum arquivo remoto foi baixado e nenhuma análise biológica foi executada.

A recomendação automática desta máquina de build seria uma thread, devido à memória disponível limitada. Isso não descreve nem mede o computador pessoal do usuário.
