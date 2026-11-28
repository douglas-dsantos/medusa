# Notas de ambiente e versões

## Ambiente isolado no Bazzite

O guia usa Distrobox porque a documentação oficial do Bazzite recomenda containers Distrobox para usar pacotes de outras distribuições e ferramentas de desenvolvimento sem adicionar dependências ao sistema-base. Distrobox não é uma máquina virtual; seus processos compartilham o kernel do host.

## Pacotes históricos

A especificação RI4 pede:

- Salmon 0.14.1
- tximport 1.8.0
- DESeq2 1.20.0
- GRCh38 / Ensembl 97

A Bioconda mantém builds históricos de Salmon 0.14.1, e há registros de tximport 1.8.0 para Linux 64-bit/R 3.5.1. A página de versões do pacote DESeq2 também lista 1.20.0. Isso sustenta a escolha de uma especificação Conda histórica, mas não prova que o solver atual consiga resolver todos os pacotes no mesmo ambiente sem ajustes. O solve deve ser realizado localmente e o resultado exato (`conda list --explicit`) arquivado antes de processar as amostras.

Não substitua silenciosamente Salmon 0.14.1, tximport 1.8.0 ou DESeq2 1.20.0 por versões atuais. Uma análise com versões atuais deve ser rotulada como `modern-reanalysis`, em diretório separado, e não como `historical-strict`.

## Referências online

- Bazzite Distrobox: https://docs.bazzite.gg/Installing_and_Managing_Software/Distrobox/
- Bioconda Salmon: https://bioconda.github.io/recipes/salmon/README.html
- Arquivos Salmon 0.14.1: https://anaconda.org/bioconda/salmon/files?version=0.14.1
- Arquivos tximport: https://anaconda.org/bioconda/bioconductor-tximport/files?page=1
- Versões DESeq2: https://anaconda.org/bioconda/bioconductor-deseq2/files/manage?channel=main&type=conda
- NCBI SRA Toolkit: https://github.com/ncbi/sra-tools/wiki/01.-Downloading-SRA-Toolkit
