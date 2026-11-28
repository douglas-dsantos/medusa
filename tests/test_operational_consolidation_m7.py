"""Operational consolidation and hardening contract tests across Marcos 1-7."""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from medusa.domain.models import Dataset, UserAccount

REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_bootstrap_local():
    spec = importlib.util.spec_from_file_location("bootstrap_local", REPO_ROOT / "scripts" / "bootstrap_local.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_operational_deliverables_and_container_stack_present() -> None:
    expected = [
        REPO_ROOT / "README.md",
        REPO_ROOT / ".env.example",
        REPO_ROOT / ".dockerignore",
        REPO_ROOT / "Dockerfile",
        REPO_ROOT / "docker-compose.yml",
        REPO_ROOT / "apps" / "web" / "Dockerfile",
        REPO_ROOT / "apps" / "web" / "nginx.conf",
        REPO_ROOT / "scripts" / "bootstrap_local.py",
        REPO_ROOT / "scripts" / "run_local_platform.sh",
        REPO_ROOT / "tests" / "test_postgres_marco5_6_7_optional.py",
        REPO_ROOT / "docs" / "230_medusa_architecture_inventory_and_contracts_m1.md",
        REPO_ROOT / "docs" / "237_medusa_final_consolidation_m1_to_m7.md",
    ]
    missing = [str(p.relative_to(REPO_ROOT)) for p in expected if not p.is_file()]
    assert missing == [], f"Missing consolidation deliverables: {missing}"

    compose_text = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    for required_service in ("postgres:", "api:", "web:", "postgres:16"):
        assert required_service in compose_text

    nginx_text = (REPO_ROOT / "apps" / "web" / "nginx.conf").read_text(encoding="utf-8")
    assert "location /api/" in nginx_text
    assert "proxy_pass http://api:8000/;" in nginx_text
    assert "try_files $uri $uri/ /index.html;" in nginx_text

    dockerfile_text = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "COPY data/GSE134986/reports ./data/GSE134986/reports" in dockerfile_text
    assert "COPY results/v437_external_reference_status.json ./results/v437_external_reference_status.json" in dockerfile_text


def test_run_local_platform_shell_syntax_and_help() -> None:
    script = REPO_ROOT / "scripts" / "run_local_platform.sh"
    bash_bin = shutil.which("bash") or "/bin/bash"
    syntax = subprocess.run([bash_bin, "-n", str(script)], capture_output=True, text=True, check=False)
    assert syntax.returncode == 0, syntax.stderr

    help_res = subprocess.run([bash_bin, str(script), "--help"], capture_output=True, text=True, check=False)
    assert help_res.returncode == 0, help_res.stderr
    assert "--db-url" in help_res.stdout
    assert "--web-port" in help_res.stdout


def test_bootstrap_local_idempotent_on_migrated_sqlite(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bootstrap_local = _load_bootstrap_local()
    db_file = tmp_path / "medusa_bootstrap_test.db"
    db_url = f"sqlite:///{db_file}"

    env = dict(os.environ)
    env["DATABASE_URL"] = db_url
    env["PYTHONPATH"] = str(REPO_ROOT / "src") + (f":{env['PYTHONPATH']}" if env.get("PYTHONPATH") else "")
    mig = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(REPO_ROOT / "alembic.ini"), "upgrade", "head"],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert mig.returncode == 0, mig.stderr or mig.stdout

    engine = create_engine(db_url, connect_args={"check_same_thread": False})
    LocalSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    monkeypatch.setenv("MEDUSA_BOOTSTRAP_PASSWORD", "MedusaBootstrap123!")

    first_seed = bootstrap_local.ensure_synthetic_demo_catalog(session_factory=LocalSession)
    assert first_seed == {"dataset": True, "subject": True, "method": True, "variable": True}
    first_user = bootstrap_local.ensure_user_account(
        "local.operator",
        "researcher",
        password_env="MEDUSA_BOOTSTRAP_PASSWORD",
        session_factory=LocalSession,
    )
    assert first_user == "created"

    # Second run must succeed idempotently without HTTP 409 / duplicate key errors.
    second_seed = bootstrap_local.ensure_synthetic_demo_catalog(session_factory=LocalSession)
    assert second_seed == {"dataset": False, "subject": False, "method": False, "variable": False}
    second_user = bootstrap_local.ensure_user_account(
        "local.operator",
        "researcher",
        password_env="MEDUSA_BOOTSTRAP_PASSWORD",
        session_factory=LocalSession,
    )
    assert second_user == "exists"

    with LocalSession() as db:
        datasets = db.scalars(select(Dataset)).all()
        users = db.scalars(select(UserAccount)).all()
        assert [d.dataset_id for d in datasets] == ["DATASET-SYN-001"]
        assert [u.username for u in users] == ["local.operator"]

    engine.dispose()


def test_run_local_platform_help_lists_with_gse134986_flag() -> None:
    import subprocess
    from pathlib import Path

    repo_root = Path(__file__).resolve().parents[1]
    res = subprocess.run(
        ["bash", str(repo_root / "scripts" / "run_local_platform.sh"), "--help"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "--with-gse134986" in res.stdout


def test_populate_dev_workbench_idempotent(tmp_path) -> None:
    import os
    import subprocess
    import sys
    from pathlib import Path
    from sqlalchemy import select
    from sqlalchemy.orm import sessionmaker

    repo_root = Path(__file__).resolve().parents[1]
    scripts_dir = str(repo_root / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)

    from medusa.database import build_engine
    from medusa.domain.models import (
        BiologicalModuleRun,
        Dataset,
        MultiOmicsAnalysis,
        TranscriptomicsAnalysis,
        TranscriptomicsInterpretiveAudit,
        ValidationProtocol,
        ValidationRun,
    )
    import populate_dev_workbench

    db_path = tmp_path / "workbench.db"
    db_url = f"sqlite:///{db_path}"
    tx_storage = tmp_path / "var_tx"
    bio_storage = tmp_path / "var_bio"

    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(repo_root),
        env={**os.environ, "DATABASE_URL": db_url},
        check=True,
    )

    first = populate_dev_workbench.populate_dev_workbench(
        db_url=db_url,
        tx_storage_dir=tx_storage,
        bio_storage_dir=bio_storage,
    )
    second = populate_dev_workbench.populate_dev_workbench(
        db_url=db_url,
        tx_storage_dir=tx_storage,
        bio_storage_dir=bio_storage,
    )

    expected_audits = {
        "TXA-GSE134986-OMA1_KD",
        "TXA-GSE134986-DELE1_KD",
        "TXA-GSE134986-HRI_KD",
        "TXE-GSE134986-RI10-3KD-EPI",
        "TXV-GSE134986-RI11-DISP",
        "TXS-GSE134986-RI11-SCALE",
        "TXD-GSE134986-RI13-EIV",
        "TXR-GSE134986-RI14-BIF",
        "TXC-GSE134986-RI15-VIF",
    }
    expected_multiomics = {
        "MO-GEN-DEMO-SYN-01",
        "MO-EPIGEN-DEMO-SYN-01",
        "MO-PROT-DEMO-SYN-01",
        "MO-METAB-DEMO-SYN-01",
        "MO-LIPID-DEMO-SYN-01",
        "MO-SC-DEMO-SYN-01",
        "MO-SPAT-DEMO-SYN-01",
    }
    expected_marco2 = {
        "STUDY-SYN-MQC-01",
        "SRC-GUO-2020-GSE134986",
        "SRC-SYN-V427-REML",
        "CLAIM-GSE134986-ATTEN",
        "CLAIM-HEK293T-SCOPE-NEG",
        "CLAIM-SYN-REML-XCHK",
        "BIO-NODE-OMA1",
        "BIO-NODE-DELE1",
        "BIO-NODE-HRI",
        "BIO-NODE-ATF4",
        "BIO-NODE-ISR",
        "BIO-EDGE-OMA1-DELE1",
        "BIO-EDGE-DELE1-HRI",
        "BIO-EDGE-HRI-ATF4",
        "BIO-EDGE-ATF4-ISR",
        "VARCOMP-DEV-SYN-01",
        "PROFILE-DEV-SYN-01",
    }

    assert first["gse134986"]["dataset_created"] is True
    assert first["gse134986"]["analysis_created"] is True
    assert first["gse134986"]["artifact_integrity_valid"] is True
    assert set(first["gse134986"]["audits_created"]) == expected_audits
    assert set(first["multiomics_synthetic_demos"]["created"]) == expected_multiomics
    assert set(first["marco2_demos"]["created"]) == expected_marco2

    expected_workbench = {
        "CELL-DEV-AUTOPHAGY-01",
        "PHYS-DEV-LIVER-MUSCLE-01",
        "INTV-DEV-AUTOPHAGY-01",
        "INTV-DEV-BLOCKED-02",
        "VAL-PROTO-SYN-DEV-01",
        "VAL-RUN-SYN-DEV-01",
        "VAL4-DEV-GSE134986-MRNA-01",
        "VAL4-DEV-SYNTH-ANTILEAK-02",
    }
    assert set(first["workbench_demos"]["created"]) == expected_workbench

    assert second["gse134986"]["dataset_created"] is False
    assert second["gse134986"]["analysis_created"] is False
    assert second["gse134986"]["audits_created"] == []
    assert set(second["gse134986"]["audits_existing"]) == expected_audits
    assert second["multiomics_synthetic_demos"]["created"] == []
    assert set(second["multiomics_synthetic_demos"]["existing"]) == expected_multiomics
    assert second["workbench_demos"]["created"] == []
    assert set(second["workbench_demos"]["existing"]) == expected_workbench
    assert second["marco2_demos"]["created"] == []
    assert set(second["marco2_demos"]["existing"]) == expected_marco2

    engine = build_engine(db_url)
    LocalSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with LocalSession() as db:
        assert {d.dataset_id for d in db.scalars(select(Dataset)).all()} == {"DATASET-SYN-001", "GSE134986"}
        assert {a.analysis_id for a in db.scalars(select(TranscriptomicsAnalysis)).all()} == {
            "TX-GSE134986-RI5-MULTI-HISTORICAL_STRICT",
            "TX-GSE134986-HISTORICALSTRICT-RI14",
            "TX-GSE134986-HISTORICALSTRICT-RI14-LOSO",
        }
        assert {a.audit_id for a in db.scalars(select(TranscriptomicsInterpretiveAudit)).all()} == expected_audits
        assert {a.analysis_id for a in db.scalars(select(MultiOmicsAnalysis)).all()} == expected_multiomics
        run_ids = {r.run_id for r in db.scalars(select(BiologicalModuleRun)).all()}
        assert {
            "CELL-DEV-AUTOPHAGY-01",
            "PHYS-DEV-LIVER-MUSCLE-01",
            "INTV-DEV-AUTOPHAGY-01",
            "INTV-DEV-BLOCKED-02",
            "VAL4-DEV-GSE134986-MRNA-01",
            "VAL4-DEV-SYNTH-ANTILEAK-02",
        }.issubset(run_ids)
        assert [p.protocol_id for p in db.scalars(select(ValidationProtocol)).all()] == ["VAL-PROTO-SYN-DEV-01"]
        assert [v.validation_run_id for v in db.scalars(select(ValidationRun)).all()] == ["VAL-RUN-SYN-DEV-01"]
    engine.dispose()

