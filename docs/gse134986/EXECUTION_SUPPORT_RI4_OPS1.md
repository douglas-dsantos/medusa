# RI4 OPS1 — execution support release

Adds:
- standard-library environment preflight;
- staged Linux/Bazzite and PowerShell runners;
- a pinned historical Linux Conda environment specification;
- local execution runbook and current diagnostic snapshot.

No sample data were downloaded in the build environment. The current preflight is blocked by unavailable DNS and missing Salmon/FastQC/R. `model_calibration_authorized=false` and `biological_validation_passed=false` remain unchanged.
