#!/usr/bin/env python3
"""Create a verified full-database backup with bounded retention.

SQLite uses the online backup API. PostgreSQL uses pg_dump custom format and
validates the archive with pg_restore --list. DATABASE_URL must be configured.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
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


def _sqlite_source_path(url) -> Path:
    if not url.database or url.database == ":memory:":
        raise ValueError("SQLite backup requires a file-backed DATABASE_URL")
    source = Path(url.database).expanduser()
    return source if source.is_absolute() else (Path.cwd() / source).resolve()


def _sqlite_backup(source: Path, target: Path) -> dict[str, Any]:
    if not source.is_file():
        raise FileNotFoundError(f"SQLite database does not exist: {source}")
    target.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(f"file:{source}?mode=ro", uri=True) as src, sqlite3.connect(target) as dst:
        src.backup(dst)
        integrity = dst.execute("PRAGMA integrity_check").fetchone()[0]
        fk_issues = dst.execute("PRAGMA foreign_key_check").fetchall()
        if integrity != "ok":
            raise RuntimeError(f"SQLite backup integrity_check failed: {integrity}")
        if fk_issues:
            raise RuntimeError(f"SQLite backup contains {len(fk_issues)} foreign-key violations")
        tables = {row[0] for row in dst.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        revision = None
        if "alembic_version" in tables:
            revision = dst.execute("SELECT version_num FROM alembic_version").fetchone()[0]
        return {"integrity_check": integrity, "foreign_key_violations": len(fk_issues),
                "table_count": len(tables), "alembic_revision": revision}


def _pgpass_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace(":", "\\:").replace("\n", "")


def _postgres_env(url, temp_dir: Path) -> dict[str, str]:
    env = os.environ.copy()
    if (url.query or {}).get("sslmode"):
        env["PGSSLMODE"] = str((url.query or {})["sslmode"])
    if url.password and not env.get("PGPASSWORD") and not env.get("PGPASSFILE"):
        pgpass = temp_dir / ".pgpass"
        host = url.host or "localhost"
        port = str(url.port or 5432)
        database = url.database or "*"
        username = url.username or "*"
        pgpass.write_text(":".join(_pgpass_escape(x) for x in
            (host, port, database, username, url.password)) + "\n", encoding="utf-8")
        os.chmod(pgpass, 0o600)
        env["PGPASSFILE"] = str(pgpass)
    return env


def _postgres_backup(url, target: Path) -> dict[str, Any]:
    pg_dump = shutil.which("pg_dump")
    pg_restore = shutil.which("pg_restore")
    if not pg_dump or not pg_restore:
        raise RuntimeError("PostgreSQL backup requires pg_dump and pg_restore on PATH")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="medusa-pg-backup-") as temp:
        env = _postgres_env(url, Path(temp))
        args = [pg_dump, "--format=custom", "--no-owner", "--no-acl", "--no-password",
                "--file", str(target), "--host", url.host or "localhost",
                "--port", str(url.port or 5432), "--username", url.username or "postgres",
                "--dbname", url.database or "postgres"]
        subprocess.run(args, check=True, env=env, capture_output=True, text=True)
        listing = subprocess.run([pg_restore, "--list", str(target)], check=True,
                                 env=env, capture_output=True, text=True)
        if not listing.stdout.strip():
            raise RuntimeError("pg_restore returned an empty archive listing")
        return {"archive_listing_entries": sum(1 for line in listing.stdout.splitlines() if line.strip()),
                "archive_format": "custom", "pg_dump_verified": True}


def _rotate(backups_dir: Path, keep: int) -> list[str]:
    candidates = sorted(
        (p for p in backups_dir.iterdir()
         if re.fullmatch(r"medusa-\d{8}T\d{6}Z\.(sqlite3|dump)", p.name)),
        key=lambda p: p.stat().st_mtime, reverse=True,
    )
    removed = []
    for path in candidates[keep:]:
        manifest = path.with_name(path.name + ".manifest.json")
        path.unlink(missing_ok=True)
        manifest.unlink(missing_ok=True)
        removed.append(path.name)
    return removed


def create_backup(database_url: str, backup_dir: str | Path, keep: int = 14) -> dict[str, Any]:
    if keep < 1 or keep > 1000:
        raise ValueError("keep must be between 1 and 1000")
    url = make_url(database_url)
    kind = "sqlite" if url.drivername.startswith("sqlite") else (
        "postgresql" if url.drivername.startswith("postgresql") else None)
    if kind is None:
        raise ValueError(f"Unsupported database engine: {url.drivername}")
    directory = Path(backup_dir).expanduser().resolve()
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(directory, 0o700)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    extension = "sqlite3" if kind == "sqlite" else "dump"
    filename = f"medusa-{stamp}.{extension}"
    final_path = directory / filename
    temp_path = directory / (filename + ".partial")
    if final_path.exists() or temp_path.exists():
        raise FileExistsError("Backup filename already exists; wait for the next UTC second")
    try:
        verification = (_sqlite_backup(_sqlite_source_path(url), temp_path)
                        if kind == "sqlite" else _postgres_backup(url, temp_path))
        os.chmod(temp_path, 0o600)
        temp_path.replace(final_path)
        manifest: dict[str, Any] = {
            "manifest_schema_version": 1, "created_at": datetime.now(timezone.utc).isoformat(),
            "database_engine": kind, "backup_file": filename,
            "size_bytes": final_path.stat().st_size, "sha256": _sha256(final_path),
            "verification": verification,
        }
        manifest["manifest_digest"] = hashlib.sha256(_canonical_json(manifest).encode()).hexdigest()
        manifest_path = final_path.with_name(final_path.name + ".manifest.json")
        temp_manifest = manifest_path.with_suffix(manifest_path.suffix + ".partial")
        temp_manifest.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.chmod(temp_manifest, 0o600)
        temp_manifest.replace(manifest_path)
        removed = _rotate(directory, keep)
        return {**manifest, "manifest_file": manifest_path.name, "retention_removed": removed}
    except Exception:
        temp_path.unlink(missing_ok=True)
        final_path.unlink(missing_ok=True)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", default=os.getenv("DATABASE_URL"))
    parser.add_argument("--backup-dir", default=os.getenv("MEDUSA_BACKUP_DIR", "./backups"))
    parser.add_argument("--keep", type=int, default=int(os.getenv("MEDUSA_BACKUP_KEEP", "14")))
    args = parser.parse_args()
    if not args.database_url:
        parser.error("Set DATABASE_URL or pass --database-url")
    result = create_backup(args.database_url, args.backup_dir, args.keep)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
