"""Tests for MEDUSA Marco 1 consolidation: version contract, Postgres test helpers, and verification scripts."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from postgres_test_helpers import assert_postgres_revision_at_least, pg_ident

REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_script(name: str):
    path = REPO_ROOT / "scripts" / name
    spec = importlib.util.spec_from_file_location(name.replace(".py", ""), path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_version_files_and_healthcheck_alignment(client):
    assert (REPO_ROOT / "VERSION.txt").read_text(encoding="utf-8").strip() == "4.63.0"
    assert (REPO_ROOT / "INTEGRATION_VERSION.txt").read_text(encoding="utf-8").strip() == "4.104.0-RI15"

    body = client.get("/").json()
    assert body["project"] == "MEDUSA"
    assert body["version"] == "4.63.0"
    assert body["integration_release"] == "4.104.0-RI15"
    assert body["alembic_head"] == "0044_multiomics_bioinformatics_registry"
    assert body["clinical_use"] is False


def test_postgres_test_helpers_ident_and_revision_chain():
    long_trigger = "trg_biological_evidence_synthesis_dependence_inference_benchmarks_no_update_delete"
    truncated = pg_ident(long_trigger)
    assert len(truncated) == 63
    assert truncated == "trg_biological_evidence_synthesis_dependence_inference_benchmar"
    assert pg_ident("trg_short") == "trg_short"

    assert_postgres_revision_at_least(
        "0044_multiomics_bioinformatics_registry",
        "0021_operational_capacity_assessments",
    )
    assert_postgres_revision_at_least(
        "0044_multiomics_bioinformatics_registry",
        "0043_transcriptomics_attenuation_audits",
    )
    assert_postgres_revision_at_least(
        "0044_multiomics_bioinformatics_registry",
        "0044_multiomics_bioinformatics_registry",
    )
    with pytest.raises(AssertionError):
        assert_postgres_revision_at_least(
            "0021_operational_capacity_assessments",
            "0021_operational_capacity_assessments",
        )
    with pytest.raises(AssertionError):
        assert_postgres_revision_at_least(
            "0044_multiomics_bioinformatics_registry",
            "9999_nonexistent_revision",
        )


def test_verification_scripts_resolve_included_routers():
    bio_script = _load_script("verify_biology_integration.py")
    assert bio_script.main() == 0

    tx_script = _load_script("verify_transcriptomics_integration.py")
    tx_script.main()

