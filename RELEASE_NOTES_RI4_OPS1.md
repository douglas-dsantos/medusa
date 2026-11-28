# MEDUSA RI4-OPS1 — execution support

This support release does not change the scientific analysis plan, model equations, database schema or RI4 release number. It adds operational checks and safe staged runners for local execution.

## Included

- `scripts/gse134986/preflight_env.py`
- `scripts/gse134986/run_stage.sh`
- `scripts/gse134986/run_stage.ps1`
- `environment/conda/ri4-historical-linux-64.yml`
- `docs/gse134986/BAZZITE_EXECUTION_GUIDE.md`
- `docs/gse134986/ENVIRONMENT_AND_VERSION_NOTES.md`
- `docs/gse134986/CURRENT_ENVIRONMENT_STATUS.md`
- `tests/test_gse134986_preflight_env.py`

## Validation

- 5 tests for the new preflight passed.
- 20 existing RI4 workflow tests passed alongside the new preflight tests (25 total in this focused run).
- Bash syntax check passed.
- Python compilation passed.
- Full preflight in the build environment returned `blocked`: DNS resolution failed for GEO/ENA/Ensembl/PMC; Salmon, FastQC and Rscript were absent.
- The current GSE134986 dossier remains `research_workflow_partial`, with all 14 gates unmet.
- The Conda solver and PowerShell runner were not executed in this environment.
