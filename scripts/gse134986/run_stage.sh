#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd -- "$SCRIPT_DIR/../.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-python3}"
WORKDIR="${MEDUSA_WORKDIR:-$ROOT/data/GSE134986}"
THREADS="${MEDUSA_THREADS:-2}"
WORKFLOW="$ROOT/scripts/gse134986/workflow.py"
PREFLIGHT="$SCRIPT_DIR/preflight_env.py"

usage() {
  cat <<'EOF'
Uso:
  ./scripts/gse134986/run_stage.sh <etapa>

Etapas:
  preflight-metadata   Verifica Python, espaço e acesso GEO/ENA
  preflight-full       Verifica todas as ferramentas e versões históricas
  audit-tools          Salva inventário de executáveis
  resolve              Resolve GEO GSM <-> ENA/SRA
  processed            Baixa matrizes normalizadas do GEO
  supplements          Baixa tabelas suplementares do artigo
  reference            Baixa/prepara GRCh38 Ensembl 97 e tx2gene
  combine              Combina as matrizes normalizadas para QC/assinaturas
  fastq-plan           Gera plano de FASTQ sem baixar
  fastq-download       Executa os downloads depois da inspeção do plano
  qc                   Executa FastQC/MultiQC
  salmon-index         Constrói índice Salmon histórico
  salmon-quant         Quantifica os 28 grupos de amostras
  deseq2               Executa DESeq2 no modo histórico estrito
  compare              Compara resultados com tabelas suplementares
  bundles              Prepara pacotes de importação para a MEDUSA
  dossier              Atualiza o dossiê de prontidão

Variáveis:
  MEDUSA_WORKDIR       Diretório de dados (padrão: <projeto>/data/GSE134986)
  MEDUSA_THREADS       Threads (padrão: 2; recomendado para 16 GB RAM)
  MEDUSA_MIN_FREE_GB   Espaço mínimo livre exigido no preflight (padrão: 15.0)
  PYTHON_BIN           Executável Python (padrão: python3)

O FASTQ só é baixado na etapa fastq-download; ela exige inspeção prévia do plano.
EOF
}

if [[ $# -ne 1 ]]; then usage; exit 2; fi
STAGE="$1"
mkdir -p "$WORKDIR/logs"

run_workflow() {
  "$PYTHON_BIN" "$WORKFLOW" --workdir "$WORKDIR" "$@"
}

case "$STAGE" in
  preflight-metadata)
    "$PYTHON_BIN" "$PREFLIGHT" --phase metadata --workdir "$WORKDIR" --min-free-gb "${MEDUSA_MIN_FREE_GB:-15.0}"
    ;;
  preflight-full)
    "$PYTHON_BIN" "$PREFLIGHT" --phase full --workdir "$WORKDIR" --min-free-gb "${MEDUSA_MIN_FREE_GB:-15.0}"
    ;;
  audit-tools)
    run_workflow audit-tools
    ;;
  resolve)
    run_workflow resolve
    ;;
  processed)
    run_workflow download-processed
    ;;
  supplements)
    run_workflow download-supplements
    ;;
  reference)
    run_workflow prepare-reference
    ;;
  combine)
    run_workflow combine-processed
    ;;
  fastq-plan)
    run_workflow download-fastq
    ;;
  fastq-download)
    echo "Confirme que raw/fastq_download_plan.json foi revisado e que há espaço livre suficiente."
    read -r -p "Digite BAIXAR para iniciar os FASTQ: " confirmation
    [[ "$confirmation" == "BAIXAR" ]] || { echo "Cancelado."; exit 3; }
    run_workflow download-fastq --execute --reserve-gb 15
    ;;
  qc)
    run_workflow qc-fastq --threads "$THREADS"
    ;;
  salmon-index)
    run_workflow salmon-index --historical-strict
    ;;
  salmon-quant)
    run_workflow salmon-quant --historical-strict --threads "$THREADS" --library-type A
    ;;
  deseq2)
    run_workflow run-deseq2 --mode historical-strict
    ;;
  compare)
    run_workflow compare-supplements --analysis-mode historical-strict
    ;;
  bundles)
    run_workflow build-api-bundles --analysis-mode historical-strict
    ;;
  dossier)
    run_workflow dossier
    ;;
  *)
    usage
    exit 2
    ;;
esac
