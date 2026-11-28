"""Shared helpers for optional PostgreSQL schema and trigger verification tests."""
from __future__ import annotations

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

PG_MAX_IDENTIFIER_BYTES = 63
REPO_ROOT = Path(__file__).resolve().parents[1]


def pg_ident(identifier: str) -> str:
    """Return the PostgreSQL-truncated identifier matching NAMEDATALEN - 1 (63 bytes)."""
    return identifier.encode("utf-8")[:PG_MAX_IDENTIFIER_BYTES].decode("utf-8", errors="ignore")


def assert_postgres_revision_at_least(current_revision: str, minimum_revision: str) -> None:
    """Verify PostgreSQL is at Alembic head and includes ``minimum_revision`` in its ancestry."""
    cfg = Config()
    cfg.set_main_option("script_location", str(REPO_ROOT / "alembic"))
    script = ScriptDirectory.from_config(cfg)
    heads = set(script.get_heads())
    assert current_revision in heads, (
        f"Expected PostgreSQL revision at Alembic head {sorted(heads)}, got {current_revision!r}"
    )
    applied = {rev.revision for rev in script.walk_revisions(base="base", head=current_revision)}
    assert minimum_revision in applied, (
        f"Expected revision {minimum_revision!r} in applied history of {current_revision!r}"
    )
