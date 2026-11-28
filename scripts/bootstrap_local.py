"""Idempotent local development bootstrap for domains, synthetic demo data, and operator user."""

from __future__ import annotations

import argparse
from getpass import getpass
import os
import re
import sys

from medusa.database import SessionLocal
from medusa.domain.models import (
    AuditEvent,
    Dataset,
    MeasurementMethod,
    ResearchSubject,
    UserAccount,
    VariableDefinition,
)
from medusa.domain.research_services import seed_core_sources, seed_mechanisms
from medusa.domain.schemas import DatasetCreate, MethodCreate, SubjectCreate, VariableCreate
from medusa.domain.services import (
    create_dataset,
    create_method,
    create_subject,
    create_variable,
    new_id,
    seed_domains,
)
from medusa.security import hash_password

USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9._-]{3,120}$")


def ensure_synthetic_demo_catalog(
    actor_id: str = "medusa-demo-seed",
    *,
    session_factory=SessionLocal,
) -> dict[str, bool]:
    """Ensure base reference seeds and synthetic demo fixtures exist without duplicating rows."""
    created = {
        "dataset": False,
        "subject": False,
        "method": False,
        "variable": False,
    }
    with session_factory() as db:
        seed_domains(db)
        seed_mechanisms(db)
        seed_core_sources(db)

        if db.get(Dataset, "DATASET-SYN-001") is None:
            create_dataset(
                db,
                DatasetCreate(
                    dataset_id="DATASET-SYN-001",
                    name="Synthetic validation cohort",
                    version="1.0",
                    source_type="synthetic",
                    access_status="approved",
                ),
                actor_id=actor_id,
            )
            created["dataset"] = True

        if db.get(ResearchSubject, "SUBJ-SYN-001") is None:
            create_subject(
                db,
                SubjectCreate(
                    subject_id="SUBJ-SYN-001",
                    dataset_id="DATASET-SYN-001",
                    pseudonymization_method="synthetic",
                ),
                actor_id=actor_id,
            )
            created["subject"] = True

        if db.get(MeasurementMethod, "METHOD-SYN-001") is None:
            create_method(
                db,
                MethodCreate(
                    method_id="METHOD-SYN-001",
                    name="Synthetic value generator",
                    method_type="synthetic",
                    description="Not a biological assay. Used only for software tests.",
                ),
                actor_id=actor_id,
            )
            created["method"] = True

        if db.get(VariableDefinition, "SYNTHETIC_FEATURE_01") is None:
            create_variable(
                db,
                VariableCreate(
                    variable_code="SYNTHETIC_FEATURE_01",
                    domain_id="DOM-002",
                    display_name="Synthetic feature 01",
                    canonical_unit="arbitrary_unit",
                    allowed_units=["arbitrary_unit"],
                    context_of_use="Software contract testing only",
                    is_demo_only=True,
                ),
                actor_id=actor_id,
            )
            created["variable"] = True

    return created


def ensure_user_account(
    username: str,
    role: str,
    *,
    password_env: str | None = None,
    session_factory=SessionLocal,
) -> str:
    """Ensure local operator user exists; return 'exists' or 'created'."""
    if not USERNAME_PATTERN.fullmatch(username):
        raise ValueError(
            "Username must use 3-120 characters: letters, digits, dot, underscore or hyphen."
        )

    with session_factory() as db:
        if db.get(UserAccount, username) is not None:
            return "exists"

        password = os.getenv(password_env) if password_env else None
        if not password:
            if not sys.stdin.isatty():
                raise RuntimeError(
                    f"User '{username}' does not exist and stdin is non-interactive. "
                    f"Run create_user.py interactively or supply {password_env or 'MEDUSA_BOOTSTRAP_PASSWORD'} (>=12 chars)."
                )
            password = getpass(f"Create password for local user '{username}' (role={role}, min 12 chars): ")
            confirm = getpass("Confirm password: ")
            if password != confirm:
                raise ValueError("Passwords do not match.")

        encoded = hash_password(password)
        db.add(
            UserAccount(
                username=username,
                password_hash=encoded,
                role=role,
                is_active=True,
            )
        )
        db.add(
            AuditEvent(
                event_id=new_id("AUD"),
                actor_id="local-bootstrap-operator",
                action="auth.account_created",
                resource_type="user_account",
                resource_id=username,
                reason="Idempotent local development platform bootstrap",
                details={"role": role},
            )
        )
        db.commit()
        return "created"


def main() -> int:
    parser = argparse.ArgumentParser(description="Idempotent local bootstrap for MEDUSA M1-M7 platform")
    parser.add_argument("--username", default="researcher")
    parser.add_argument(
        "--role",
        choices=["viewer", "researcher", "curator", "admin"],
        default="researcher",
    )
    parser.add_argument(
        "--password-env",
        default="MEDUSA_BOOTSTRAP_PASSWORD",
        help="Environment variable with password (>=12 chars) for non-interactive creation if user is missing",
    )
    parser.add_argument("--skip-demo-seed", action="store_true")
    parser.add_argument("--skip-user", action="store_true")
    args = parser.parse_args()

    if not args.skip_demo_seed:
        created = ensure_synthetic_demo_catalog()
        print(f"Synthetic seed state: {created}")

    if not args.skip_user:
        try:
            status = ensure_user_account(
                args.username,
                args.role,
                password_env=args.password_env,
            )
        except (ValueError, RuntimeError) as exc:
            print(str(exc), file=sys.stderr)
            return 2
        print(f"User '{args.username}' ({args.role}): {status}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
