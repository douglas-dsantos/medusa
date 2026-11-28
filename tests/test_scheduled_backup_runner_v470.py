from __future__ import annotations

import importlib.util
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

from medusa.database import Base
from medusa.domain.models import BiologicalBackupPolicy, BiologicalBackupRun

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "run_scheduled_backups.py"
spec = importlib.util.spec_from_file_location("medusa_scheduled_backups_v470", SCRIPT)
runner = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(runner)


def _prepare_db(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDUSA_BACKUP_ROOT", str(tmp_path))
    db_path = tmp_path / "ops.sqlite3"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"timeout": 10})

    @event.listens_for(engine, "connect")
    def _fk(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    local = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    monkeypatch.setattr(runner, "SessionLocal", local)
    return engine, local


def test_scheduled_backup_runner_executes_a_due_policy_once(tmp_path, monkeypatch):
    engine, local = _prepare_db(tmp_path, monkeypatch)
    now = datetime.now(timezone.utc)
    with local() as db:
        db.add(BiologicalBackupPolicy(policy_id="daily", enabled=True, interval_hours=24,
            retention_count=5, backup_dir=str(tmp_path / "backups"), next_run_at=now - timedelta(minutes=1),
            created_by="test", updated_by="test"))
        db.commit()

    calls = []
    def fake_backup(database_url, backup_dir, keep):
        calls.append((database_url, backup_dir, keep))
        return {"backup_file": "medusa-test.sqlite3", "manifest_file": "medusa-test.sqlite3.manifest.json",
                "sha256": "a" * 64, "size_bytes": 123, "database_engine": "sqlite",
                "verification": {"integrity_check": "ok"}, "retention_removed": []}

    try:
        outcomes = runner.run_due_backups(now=now, backup_fn=fake_backup)
        assert len(outcomes) == 1 and outcomes[0]["status"] == "succeeded"
        assert len(calls) == 1
        assert runner.run_due_backups(now=now, backup_fn=fake_backup) == []
        with local() as db:
            runs = db.scalars(select(BiologicalBackupRun)).all()
            policy = db.get(BiologicalBackupPolicy, "daily")
            assert len(runs) == 1
            assert runs[0].status == "succeeded"
            assert runs[0].sha256 == "a" * 64
            scheduled = policy.next_run_at if policy.next_run_at.tzinfo else policy.next_run_at.replace(tzinfo=timezone.utc)
            assert scheduled > now
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_two_workers_cannot_claim_the_same_scheduled_backup_occurrence(tmp_path, monkeypatch):
    engine, local = _prepare_db(tmp_path, monkeypatch)
    now = datetime.now(timezone.utc)
    with local() as db:
        db.add(BiologicalBackupPolicy(policy_id="contended", enabled=True, interval_hours=12,
            retention_count=3, backup_dir=str(tmp_path / "backups"), next_run_at=now - timedelta(seconds=2),
            created_by="test", updated_by="test"))
        db.commit()

    started = threading.Event()
    release = threading.Event()
    def slow_backup(_database_url, _backup_dir, _keep):
        started.set()
        assert release.wait(5)
        return {"backup_file": "backup.sqlite3", "manifest_file": "backup.manifest.json",
                "sha256": "b" * 64, "size_bytes": 456, "database_engine": "sqlite",
                "verification": {"integrity_check": "ok"}, "retention_removed": []}

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(runner.run_due_backups, now, slow_backup)
            assert started.wait(5), "first worker did not claim the scheduled occurrence"
            second = pool.submit(runner.run_due_backups, now, slow_backup)
            second_result = second.result(timeout=5)
            release.set()
            first_result = first.result(timeout=5)
        assert len(first_result) == 1
        assert second_result == []
        with local() as db:
            runs = db.scalars(select(BiologicalBackupRun).where(BiologicalBackupRun.policy_id == "contended")).all()
            assert len(runs) == 1
    finally:
        release.set()
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_scheduled_backup_failure_is_recorded_and_not_reported_as_success(tmp_path, monkeypatch):
    engine, local = _prepare_db(tmp_path, monkeypatch)
    now = datetime.now(timezone.utc)
    with local() as db:
        db.add(BiologicalBackupPolicy(policy_id="failing", enabled=True, interval_hours=24,
            retention_count=4, backup_dir=str(tmp_path / "backups"), next_run_at=now - timedelta(seconds=1),
            created_by="test", updated_by="test"))
        db.commit()
    def fail_backup(*_args):
        raise RuntimeError("synthetic backup failure")
    try:
        result = runner.run_due_backups(now=now, backup_fn=fail_backup)
        assert result[0]["status"] == "failed"
        with local() as db:
            run = db.scalar(select(BiologicalBackupRun).where(BiologicalBackupRun.policy_id == "failing"))
            assert run.status == "failed"
            assert "synthetic backup failure" in run.error_message
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()
