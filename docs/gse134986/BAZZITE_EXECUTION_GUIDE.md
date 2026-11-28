# MEDUSA RI4 — execução no Bazzite (x86_64)

## Objetivo e limites

Este guia prepara um ambiente isolado para executar o workflow GSE134986. Ele não baixa os FASTQ sozinho, não altera o sistema-base Bazzite e não transforma a análise em validação biológica.

A distribuição RI4 deve ser extraída para uma pasta persistente dentro de `$HOME`, por exemplo `~/Projetos/MEDUSA_RI4`. Os dados podem ocupar dezenas de GB; mantenha o diretório de dados fora de partições pequenas.

## 1. Criar um Distrobox

O Bazzite recomenda Distrobox para ferramentas de desenvolvimento e pacotes de outras distribuições, evitando adicionar dependências ao sistema-base. Consulte a documentação oficial: https://docs.bazzite.gg/Installing_and_Managing_Software/Distrobox/.

No terminal do Bazzite:

```bash
distrobox create --name medusa-ri4 --image quay.io/fedora/fedora:42 --yes
distrobox enter medusa-ri4
```

Se o Distrobox disser que o nome já existe, entre no container existente com `distrobox enter medusa-ri4` em vez de recriá-lo.

Dentro do container:

```bash
sudo dnf install -y \
  bash curl wget git tar gzip bzip2 xz unzip pigz \
  python3 python3-pip python3-devel \
  java-1.8.0-openjdk-headless \
  gcc gcc-c++ make cmake
```

Não execute `rpm-ostree install` no host para esta etapa. O container é o ambiente de ferramentas.

## 2. Instalar micromamba dentro do Distrobox

Dentro do Distrobox:

```bash
mkdir -p "$HOME/.local/bin"
curl -Ls https://micro.mamba.pm/api/micromamba/linux-64/latest \
  | tar -xvj -C "$HOME/.local/bin" bin/micromamba

echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.bashrc
export PATH="$HOME/.local/bin:$PATH"
```

Confira:

```bash
micromamba --version
```

## 3. Criar o ambiente histórico

Copie a pasta `environment/conda` que acompanha o pacote RI4 (ou o kit operacional) para dentro do diretório do projeto. Depois:

```bash
micromamba env create -f environment/conda/ri4-historical-linux-64.yml
micromamba activate medusa-ri4-historical
```

O arquivo fixa Salmon 0.14.1, R 3.5.1, tximport 1.8.0 e DESeq2 1.20.0. O solve do Conda não foi executado neste ambiente de desenvolvimento; se o solver não encontrar uma combinação compatível, **não remova os pins**. Registre o erro e prepare uma imagem/container histórico separado. Não troque silenciosamente para versões atuais e continue chamando de reprodução histórica.

A Bioconda mantém arquivos antigos de Salmon 0.14.1 e tximport 1.8.0; a existência de builds antigos não garante que todos os canais e dependências atuais ainda resolvam sem ajuste. Consulte os pacotes e builds antes de modificar o lock:

- https://bioconda.github.io/recipes/salmon/README.html
- https://anaconda.org/bioconda/salmon/files?version=0.14.1
- https://anaconda.org/bioconda/bioconductor-tximport/files?page=1
- https://anaconda.org/bioconda/bioconductor-deseq2/files/manage?channel=main&type=conda

## 4. Instalar o projeto MEDUSA

Na raiz da distribuição RI4:

```bash
python -m pip install --upgrade pip
python -m pip install -e '.[dev]'
```

Confirme versões:

```bash
python --version
salmon --version
Rscript --version
Rscript -e 'cat("tximport=", as.character(packageVersion("tximport")), "\\n", sep=""); cat("DESeq2=", as.character(packageVersion("DESeq2")), "\\n", sep="")'
fastqc --version
multiqc --version
```

## 5. Rodar o preflight

No Bazzite com Distrobox ativo, a raiz do projeto é visível no mesmo caminho do HOME:

```bash
python scripts/gse134986/preflight_env.py \
  --phase metadata \
  --workdir data/GSE134986
```

Depois da instalação de todas as ferramentas:

```bash
python scripts/gse134986/preflight_env.py \
  --phase full \
  --workdir data/GSE134986
```

O relatório será gravado em `data/GSE134986/logs/environment_preflight.json`.

## 6. Configuração conservadora para 16 GB RAM

Comece com duas threads e execute os estágios em sequência, não em paralelo:

```bash
export MEDUSA_THREADS=2
export MEDUSA_WORKDIR="$HOME/Projetos/MEDUSA_RI4/data/GSE134986"
```

Ajuste `MEDUSA_WORKDIR` para a pasta persistente real. Em SSD com pouco espaço, não coloque FASTQ, índice e arquivos temporários em partições separadas sem conferir os caminhos e permissões.

## 7. Executar por etapa

O script `scripts/gse134986/run_stage.sh` só executa uma etapa por chamada:

```bash
./scripts/gse134986/run_stage.sh preflight-metadata
./scripts/gse134986/run_stage.sh resolve
./scripts/gse134986/run_stage.sh processed
./scripts/gse134986/run_stage.sh supplements
./scripts/gse134986/run_stage.sh reference
./scripts/gse134986/run_stage.sh combine
./scripts/gse134986/run_stage.sh fastq-plan
```

**Pare após `fastq-plan`.** Abra `data/GSE134986/raw/fastq_download_plan.json`, confira o número de arquivos, o total de bytes e o espaço livre. Só então execute:

```bash
./scripts/gse134986/run_stage.sh fastq-download
```

O script pede que você digite `BAIXAR`. Depois continue:

```bash
./scripts/gse134986/run_stage.sh qc
./scripts/gse134986/run_stage.sh salmon-index
./scripts/gse134986/run_stage.sh salmon-quant
./scripts/gse134986/run_stage.sh deseq2
./scripts/gse134986/run_stage.sh compare
./scripts/gse134986/run_stage.sh bundles
./scripts/gse134986/run_stage.sh dossier
```

## 8. Como lidar com falhas

- Falha de DNS: não reinicie a pipeline inteira; corrija a conexão e repita a etapa. Downloads concluídos são preservados e revalidados.
- `.part`: nunca trate como arquivo concluído; o downloader RI4 remove arquivos parciais quando a transferência falha.
- Hash diferente: não prossiga nem substitua o arquivo silenciosamente; adquira novamente e mantenha o registro da falha.
- Salmon detecta library type inesperado: interrompa a quantificação completa e registre a discrepância; `-l A` é uma escolha operacional, não uma opção original comprovada.
- Falha de memória: reduza para uma thread, execute amostras sequencialmente e evite manter aplicações pesadas abertas.

## 9. O que significa concluir

Concluir o workflow técnico significa ter artefatos de reprodução para revisão. Isso não prova validade biológica, causalidade, atividade proteica ou calibração do modelo MQC/mtUPR. O gate de calibração continua fechado por política.
