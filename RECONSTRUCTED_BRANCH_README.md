# MEDUSA reconstructed biological branch V4.84.0-R to V4.93.0-R

## Important historical status
This distribution is a clearly marked reconstruction. It is **not** the missing original V4.84–V4.93 ZIP. The original archive and its complete conversation-level specifications were not available. All ten releases are rebuilt as a cumulative extension of the recoverable V4.63.0 source snapshot. V4.64–V4.83 remain missing.

## What is included
- Complete recoverable V4.63.0 application source as an unchanged base.
- Ten cumulative reconstructed releases (one new biology module per release).
- Context and evidence contracts, tests, synthetic-only quickstart and bibliography.
- Version manifests and SHA-256 inventory.

## Architecture choice
The new code is isolated under `src/medusa/biology/`. There are no new FastAPI routes or Alembic migrations. The API and core application version remain 4.63.0; the new `RECONSTRUCTION_VERSION.txt` identifies the parallel reconstructed branch. This prevents falsely claiming that V4.84–V4.93 have been fully integrated into the historical API/database layer.

## Install/test
Python 3.11 or newer is required by the historical V4.63 application. The new modules use only the Python standard library.

```powershell
$env:PYTHONPATH = "src"
py -m unittest discover -s tests -p "test_reconstructed_biology_v484_493.py" -v
py -m compileall -q src/medusa/biology tests examples
py examples/reconstructed_biology_quickstart.py
```

## Scientific limitations
This branch is for synthetic and research-prototype use only. It does not accept patient data by default, diagnose, estimate biological age, recommend treatment, or support clinical decisions. Biological models are qualitative or simplified proxies and are not calibrated to human experimental datasets.
