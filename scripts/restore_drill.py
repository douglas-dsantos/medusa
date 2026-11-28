#!/usr/bin/env python3
"""Verify a full MEDUSA backup and perform an isolated restoration drill.

SQLite backups are restored into a new subdirectory under --target-dir.
PostgreSQL dumps are listed/verified; to restore them, set
MEDUSA_RECOVERY_DATABASE_URL to a separate, empty PostgreSQL database.
The recovery target must not equal DATABASE_URL.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy.engine import make_url


def _canonical_json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_manifest(manifest_path: Path) -> tuple[dict[str, Any], Path]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    supplied_digest = manifest.pop("manifest_digest", None)
    calculated = hashlib.sha256(_canonical_json(manifest).encode()).hexdigest()
    manifest["manifest_digest"] = supplied_digest
    if not supplied_digest or supplied_digest != calculated:
        raise ValueError("Backup manifest digest is invalid")
    filename = manifest.get("backup_file")
    if not isinstance(filename, str) or Path(filename).name != filename:
        raise ValueError("Backup manifest contains an unsafe backup filename")
    backup_path = manifest_path.parent / filename
    if not backup_path.is_file():
        raise FileNotFoundError("Backup file referenced by manifest was not found")
    if backup_path.stat().st_size != manifest.get("size_bytes") or _sha256(backup_path) != manifest.get("sha256"):
        raise ValueError("Backup file size or SHA-256 does not match its manifest")
    return manifest, backup_path


def _sqlite_drill(backup: Path, target_dir: Path) -> dict[str, Any]:
    target_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    drill_dir = Path(tempfile.mkdtemp(prefix="medusa-restore-drill-", dir=target_dir))
    restored = drill_dir / "restored.sqlite3"
    shutil.copy2(backup, restored)
    with sqlite3.connect(f"file:{restored}?mode=ro", uri=True) as connection:
        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
        fk_issues = connection.execute("PRAGMA foreign_key_check").fetchall()
        if integrity != "ok":
            raise RuntimeError(f"Restored SQLite integrity_check failed: {integrity}")
        if fk_issues:
            raise RuntimeError(f"Restored database contains {len(fk_issues)} foreign-key violations")
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        required = {"alembic_version", "biological_network_promotion_execution_events",
                    "biological_operational_checks"}
        missing = sorted(required - tables)
        if missing:
            raise RuntimeError(f"Restored database is missing expected MEDUSA tables: {missing}")
        revision = connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]
        event_count = connection.execute("SELECT COUNT(*) FROM biological_network_promotion_execution_events").fetchone()[0]
    return {"status": "pass", "database_engine": "sqlite", "restore_performed": True,
            "restored_database": str(restored), "integrity_check": integrity,
            "foreign_key_violations": len(fk_issues), "alembic_revision": revision,
            "promotion_ledger_events": event_count, "required_tables_present": sorted(required),
            "isolated_directory": str(drill_dir)}


def _postgres_drill(backup: Path, source_url: str | None, recovery_url: str | None) -> dict[str, Any]:
    pg_restore = shutil.which("pg_restore")
    if not pg_restore:
        raise RuntimeError("PostgreSQL restore drill requires pg_restore on PATH")
    listing = subprocess.run([pg_restore, "--list", str(backup)], check=True, capture_output=True, text=True)
    entries = sum(1 for line in listing.stdout.splitlines() if line.strip())
    if not recovery_url:
        return {"status": "warning", "database_engine": "postgresql", "restore_performed": False,
                "archive_listing_entries": entries,
                "note": "Archive structure was checked, but a full restore requires MEDUSA_RECOVERY_DATABASE_URL pointing to a separate empty database."}
    target = make_url(recovery_url)
    source = make_url(source_url) if source_url else None
    if source is not None and target.render_as_string(hide_password=True) == source.render_as_string(hide_password=True):
        raise ValueError("Recovery database URL must be different from DATABASE_URL")
    from sqlalchemy import create_engine, inspect, text
    engine = create_engine(recovery_url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            public_tables = inspect(connection).get_table_names(schema="public")
            if public_tables:
                raise RuntimeError("Recovery target is not empty; refusing to restore over existing tables")
        env = os.environ.copy()
        # Keep credentials out of process arguments; libpq reads a protected temporary password file.
        with tempfile.TemporaryDirectory(prefix="medusa-pg-restore-") as credential_dir:
            if target.password and not env.get("PGPASSWORD"):
                pgpass = Path(credential_dir) / ".pgpass"
                def esc(value: str) -> str:
                    return value.replace("\\", "\\\\").replace(":", "\\:").replace("\n", "")
                pgpass.write_text(":".join(esc(x) for x in (
                    target.host or "localhost", str(target.port or 5432), target.database or "*",
                    target.username or "*", target.password)) + "\n", encoding="utf-8")
                os.chmod(pgpass, 0o600)
                env["PGPASSFILE"] = str(pgpass)
            libpq_target = target.set(drivername="postgresql", password=None).render_as_string(hide_password=True)
            subprocess.run([pg_restore, "--no-owner", "--no-privileges", "--exit-on-error",
                            "--dbname", libpq_target, str(backup)], check=True, env=env, capture_output=True, text=True)
        with engine.connect() as connection:
            revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            event_count = connection.execute(text("SELECT COUNT(*) FROM biological_network_promotion_execution_events")).scalar_one()
            check_count = connection.execute(text("SELECT COUNT(*) FROM biological_operational_checks")).scalar_one()
        return {"status": "pass", "database_engine": "postgresql", "restore_performed": True,
                "archive_listing_entries": entries, "alembic_revision": revision,
                "promotion_ledger_events": event_count, "operational_checks": check_count,
                "recovery_database": target.database}
    finally:
        engine.dispose()


def run_restore_drill(manifest_path: str | Path, target_dir: str | Path, source_url: str | None = None,
                      recovery_url: str | None = None) -> dict[str, Any]:
    manifest_file = Path(manifest_path).expanduser().resolve()
    manifest, backup = _validate_manifest(manifest_file)
    if manifest.get("database_engine") == "sqlite":
        report = _sqlite_drill(backup, Path(target_dir).expanduser().resolve())
    elif manifest.get("database_engine") == "postgresql":
        report = _postgres_drill(backup, source_url, recovery_url)
    else:
        raise ValueError("Unsupported database engine in backup manifest")
    report.update({"checked_at": datetime.now(timezone.utc).isoformat(),
                   "backup_file": backup.name, "backup_sha256": manifest["sha256"],
                   "manifest_digest": manifest["manifest_digest"]})
    report["report_digest"] = hashlib.sha256(_canonical_json(report).encode()).hexdigest()
    outdir = Path(target_dir).expanduser().resolve()
    outdir.mkdir(parents=True, exist_ok=True)
    report_path = outdir / f"restore-drill-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    report["report_file"] = str(report_path)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, help="Path to backup manifest JSON")
    parser.add_argument("--target-dir", default=os.getenv("MEDUSA_DRILL_DIR", "./recovery-drills"))
    parser.add_argument("--source-database-url", default=os.getenv("DATABASE_URL"))
    parser.add_argument("--recovery-database-url", default=os.getenv("MEDUSA_RECOVERY_DATABASE_URL"))
    args = parser.parse_args()
    report = run_restore_drill(args.manifest, args.target_dir, args.source_database_url, args.recovery_database_url)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
