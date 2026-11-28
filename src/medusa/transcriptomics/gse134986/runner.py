from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence


def executable_version(executable: str, args: Sequence[str] = ("--version",)) -> dict:
    resolved = shutil.which(executable)
    if not resolved:
        return {"available": False, "executable": executable}
    try:
        result = subprocess.run([resolved, *args], capture_output=True, text=True, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"available": False, "executable": executable, "error": str(exc)}
    return {
        "available": result.returncode == 0,
        "executable": resolved,
        "returncode": result.returncode,
        "stdout": result.stdout.strip()[:4000],
        "stderr": result.stderr.strip()[:4000],
    }


def run_command(command: Sequence[str], *, cwd: str | Path, log_path: str | Path, timeout: int = 86400) -> dict:
    """Execute an argument vector without shell expansion and persist stdout/stderr."""
    cwd = Path(cwd).resolve()
    cwd.mkdir(parents=True, exist_ok=True)
    log_path = Path(log_path).resolve()
    log_path.parent.mkdir(parents=True, exist_ok=True)
    started = datetime.now(timezone.utc)
    result = subprocess.run(list(command), cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False)
    payload = {
        "command": list(command),
        "cwd": str(cwd),
        "started_at": started.isoformat(),
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "returncode": result.returncode,
        "stdout": result.stdout,
        "stderr": result.stderr,
    }
    encoded = json.dumps(payload, sort_keys=True, indent=2).encode("utf-8")
    log_path.write_bytes(encoded)
    payload["log_sha256"] = hashlib.sha256(encoded).hexdigest()
    if result.returncode != 0:
        raise RuntimeError(f"Command failed ({result.returncode}); see {log_path}: {result.stderr[-2000:]}")
    return payload


def require_version(executable: str, expected_fragment: str, args: Sequence[str] = ("--version",)) -> dict:
    report = executable_version(executable, args)
    if not report.get("available"):
        raise RuntimeError(f"Required executable is not available: {executable}")
    observed = report.get("stdout", "") + "\n" + report.get("stderr", "")
    if expected_fragment not in observed:
        raise RuntimeError(f"{executable} version mismatch: expected fragment {expected_fragment!r}, got {observed[:500]!r}")
    return report
