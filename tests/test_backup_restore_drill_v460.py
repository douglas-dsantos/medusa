from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.backup_database import create_backup
from scripts.restore_drill import run_restore_drill


def _make_minimal_medusa_db(path: Path):
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)")
        connection.execute("INSERT INTO alembic_version VALUES ('0019_operational_observability_checks')")
        connection.execute("CREATE TABLE biological_network_promotion_execution_events (event_id TEXT PRIMARY KEY)")
        connection.execute("CREATE TABLE biological_operational_checks (check_id TEXT PRIMARY KEY)")
        connection.execute("CREATE TABLE sample_data (value TEXT NOT NULL)")
        connection.execute("INSERT INTO sample_data VALUES ('backup-fixture')")
        connection.commit()


def test_sqlite_full_backup_and_isolated_restore_drill(tmp_path: Path):
    source = tmp_path / "medusa.db"
    backups = tmp_path / "backups"
    _make_minimal_medusa_db(source)
    manifest = create_backup(f"sqlite:///{source}", backups, keep=3)
    manifest_path = backups / manifest["manifest_file"]
    assert manifest_path.is_file()
    assert manifest["verification"]["integrity_check"] == "ok"
    assert manifest["verification"]["alembic_revision"] == "0019_operational_observability_checks"

    report = run_restore_drill(manifest_path, tmp_path / "drills")
    assert report["status"] == "pass"
    assert report["restore_performed"] is True
    assert report["integrity_check"] == "ok"
    assert report["alembic_revision"] == "0019_operational_observability_checks"
    assert Path(report["restored_database"]).is_file()


def test_restore_drill_rejects_changed_backup_bytes(tmp_path: Path):
    source = tmp_path / "medusa.db"
    backups = tmp_path / "backups"
    _make_minimal_medusa_db(source)
    manifest = create_backup(f"sqlite:///{source}", backups, keep=3)
    backup_path = backups / manifest["backup_file"]
    backup_path.write_bytes(backup_path.read_bytes() + b"tampered")
    with pytest.raises(ValueError, match="does not match"):
        run_restore_drill(backups / manifest["manifest_file"], tmp_path / "drills")


def test_restore_drill_rejects_tampered_manifest_digest(tmp_path: Path):
    source = tmp_path / "medusa.db"
    backups = tmp_path / "backups"
    _make_minimal_medusa_db(source)
    manifest = create_backup(f"sqlite:///{source}", backups, keep=3)
    manifest_path = backups / manifest["manifest_file"]
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    payload["database_engine"] = "postgresql"
    manifest_path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="manifest digest"):
        run_restore_drill(manifest_path, tmp_path / "drills")


def test_backup_refuses_in_memory_sqlite(tmp_path: Path):
    with pytest.raises(ValueError, match="file-backed"):
        create_backup("sqlite:///:memory:", tmp_path / "backups", keep=3)
