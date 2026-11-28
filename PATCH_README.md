# RI4 Execution Support Patch

Base required: `MEDUSA_V4_93_RI4_Integrated_Source.zip` (the RI4 source package).

1. Extract the RI4 source ZIP into a backup copy.
2. Extract this patch at the project root, preserving folders.
3. Run `python scripts/gse134986/preflight_env.py --phase metadata --workdir data/GSE134986`.
4. Follow `docs/gse134986/BAZZITE_EXECUTION_GUIDE.md`.

The patch adds only execution-preflight scripts, staged runners, an environment specification and operational documentation/reports. It does not replace the RI4 transcriptomics workflow, change the MEDUSA database schema, or install software automatically.

The Conda environment file is an exact version specification, not a tested lockfile. Its solver must run successfully on the user's machine and the resolved package list must be archived before analysis.
