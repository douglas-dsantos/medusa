[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)]
    [ValidateSet('preflight-metadata','preflight-full','audit-tools','resolve','processed','supplements','reference','combine','fastq-plan','fastq-download','qc','salmon-index','salmon-quant','deseq2','compare','bundles','dossier')]
    [string]$Stage,
    [string]$Workdir = $(if ($env:MEDUSA_WORKDIR) { $env:MEDUSA_WORKDIR } else { 'data/GSE134986' }),
    [int]$Threads = $(if ($env:MEDUSA_THREADS) { [int]$env:MEDUSA_THREADS } else { 2 })
)
$ErrorActionPreference = 'Stop'
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$root = (Resolve-Path (Join-Path $scriptDir '..\..\..')).Path
$python = if ($env:PYTHON_BIN) { $env:PYTHON_BIN } else { 'python' }
$workflow = Join-Path $root 'scripts\gse134986\workflow.py'
$preflight = Join-Path $scriptDir 'preflight_env.py'

function Invoke-Workflow([string[]]$Arguments) {
    & $python $workflow --workdir $Workdir @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Workflow falhou com código $LASTEXITCODE. Confira logs e relatórios em $Workdir." }
}

Push-Location $root
try {
    switch ($Stage) {
        'preflight-metadata' { & $python $preflight --phase metadata --workdir $Workdir }
        'preflight-full' { & $python $preflight --phase full --workdir $Workdir }
        'audit-tools' { Invoke-Workflow @('audit-tools') }
        'resolve' { Invoke-Workflow @('resolve') }
        'processed' { Invoke-Workflow @('download-processed') }
        'supplements' { Invoke-Workflow @('download-supplements') }
        'reference' { Invoke-Workflow @('prepare-reference') }
        'combine' { Invoke-Workflow @('combine-processed') }
        'fastq-plan' { Invoke-Workflow @('download-fastq') }
        'fastq-download' {
            $confirm = Read-Host 'Confirme que o plano foi revisado. Digite BAIXAR para iniciar'
            if ($confirm -ne 'BAIXAR') { throw 'Download cancelado pelo usuário.' }
            Invoke-Workflow @('download-fastq','--execute','--reserve-gb','15')
        }
        'qc' { Invoke-Workflow @('qc-fastq','--threads',"$Threads") }
        'salmon-index' { Invoke-Workflow @('salmon-index','--historical-strict') }
        'salmon-quant' { Invoke-Workflow @('salmon-quant','--historical-strict','--threads',"$Threads",'--library-type','A') }
        'deseq2' { Invoke-Workflow @('run-deseq2','--mode','historical-strict') }
        'compare' { Invoke-Workflow @('compare-supplements','--analysis-mode','historical-strict') }
        'bundles' { Invoke-Workflow @('build-api-bundles','--analysis-mode','historical-strict') }
        'dossier' { Invoke-Workflow @('dossier') }
    }
    if ($LASTEXITCODE -ne 0) { throw "Preflight/etapa retornou código $LASTEXITCODE." }
}
finally { Pop-Location }
