# MEDUSA V4.93.0-RI2 — incremental patch

## Target base

This patch targets exactly the source tree distributed as `MEDUSA_V4_93_RI1_Integrated_Source.zip` (integration release `4.93.0-RI1`, historical core `4.63.0`). It is not intended for a raw V4.63 checkout or another source tree.

## Apply safely

1. Back up the full RI1 source directory and database.
2. Extract the patch into the RI1 source root, allowing the listed files to overwrite existing files.
3. Verify the patch SHA-256 before extraction.
4. Create a database backup.
5. Install the project's declared dependencies in a virtual environment.
6. Run `alembic upgrade head`.
7. Run `python scripts/verify_biology_integration.py`.
8. Run `pytest -q tests/test_biology_integrated_models_ri2.py tests/test_biology_integration_v493_ri1.py`.
9. Open `/docs` and confirm the three RI2 endpoints are present.

## PowerShell example

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"

# Extract this patch over the RI1 source root before running migrations.
alembic upgrade head
python scripts\verify_biology_integration.py
pytest -q tests\test_biology_integrated_models_ri2.py tests\test_biology_integration_v493_ri1.py
```

## Data rules

The API remains `synthetic_only`. Do not enable real patient/clinical data. A linked Data Core measurement changes a model input only when an explicit `measurement_bindings` item maps it to one of the allowed normalized inputs; otherwise it is a provenance reference only. Simulated outputs are not saved as `Measurement` rows.

## Known limitations

The original V5.14–V5.73 source archives were unavailable. RI2 reimplements documented concepts instead of claiming a literal source port. PostgreSQL live migrations, full-suite completion, model calibration and biological external validation remain pending.
