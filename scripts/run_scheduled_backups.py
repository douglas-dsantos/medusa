#!/usr/bin/env python3
"""Run due MEDUSA backup policies once; schedule this script with cron/systemd.

No background scheduler is started inside the API. Database compare-and-swap
claiming prevents two runners from claiming the same scheduled occurrence.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Any

from sqlalchemy import select, update

from medusa.config import settings
from medusa.database import SessionLocal
from medusa.domain.models import BiologicalBackupPolicy, BiologicalBackupRun
from medusa.domain.services import new_id
try:  # direct script execution places scripts/ on sys.path
    from backup_database import create_backup
except ImportError:  # package import or test harness may not expose repository root
    try:
        from scripts.backup_database import create_backup
    except ImportError:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from backup_database import create_backup


def run_due_backups(now: datetime | None = None, backup_fn: Callable[..., dict[str, Any]] = create_backup) -> list[dict[str, Any]]:
    now = now or datetime.now(timezone.utc)
    outcomes: list[dict[str, Any]] = []
    with SessionLocal() as db:
        policy_ids = db.scalars(
            select(BiologicalBackupPolicy.policy_id)
            .where(BiologicalBackupPolicy.enabled.is_(True), BiologicalBackupPolicy.next_run_at <= now)
            .order_by(BiologicalBackupPolicy.next_run_at, BiologicalBackupPolicy.policy_id)
        ).all()
        for policy_id in policy_ids:
            policy = db.get(BiologicalBackupPolicy, policy_id)
            if policy is None or not policy.enabled:
                continue
            scheduled_for = policy.next_run_at
            run_id = new_id("BACKUP")
            # Atomic compare-and-swap: only one runner can advance this due occurrence.
            claim = db.execute(
                update(BiologicalBackupPolicy)
                .where(BiologicalBackupPolicy.policy_id == policy_id,
                       BiologicalBackupPolicy.enabled.is_(True),
                       BiologicalBackupPolicy.next_run_at == scheduled_for)
                .values(next_run_at=scheduled_for + timedelta(hours=policy.interval_hours), last_run_at=now,
                        updated_at=now)
            )
            if claim.rowcount != 1:
                db.rollback()
                continue
            run = BiologicalBackupRun(run_id=run_id, policy_id=policy_id, status="started",
                scheduled_for=scheduled_for, started_at=now, report_json={}, created_by="scheduled-backup-runner")
            db.add(run)
            db.commit()
            try:
                allowed_root = Path(os.getenv("MEDUSA_BACKUP_ROOT", os.getenv("MEDUSA_BACKUP_DIR", "./backups"))).expanduser().resolve()
                resolved_dir = Path(policy.backup_dir).expanduser().resolve()
                if resolved_dir != allowed_root and allowed_root not in resolved_dir.parents:
                    raise ValueError("Stored backup directory is outside the configured MEDUSA_BACKUP_ROOT")
                result = backup_fn(settings.database_url, str(resolved_dir), policy.retention_count)
                run = db.get(BiologicalBackupRun, run_id)
                run.status = "succeeded"
                run.completed_at = datetime.now(timezone.utc)
                run.backup_file = result.get("backup_file")
                run.manifest_file = result.get("manifest_file")
                run.sha256 = result.get("sha256")
                run.size_bytes = result.get("size_bytes")
                run.report_json = {"database_engine": result.get("database_engine"),
                    "verification": result.get("verification"),
                    "retention_removed": result.get("retention_removed", [])}
                db.commit()
                outcomes.append({"policy_id": policy_id, "run_id": run_id, "status": "succeeded", "sha256": run.sha256})
            except Exception as exc:  # persist failure; next scheduled attempt remains bounded by policy interval
                db.rollback()
                run = db.get(BiologicalBackupRun, run_id)
                if run is not None:
                    run.status = "failed"
                    run.completed_at = datetime.now(timezone.utc)
                    run.error_message = str(exc)[:1000]
                    run.report_json = {"failure_type": type(exc).__name__}
                    db.commit()
                outcomes.append({"policy_id": policy_id, "run_id": run_id, "status": "failed",
                                 "error": str(exc)[:300]})
    return outcomes


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="Run due policies once and exit (default behavior).")
    args = parser.parse_args()
    print(json.dumps({"generated_at": datetime.now(timezone.utc).isoformat(),
                      "outcomes": run_due_backups()}, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
