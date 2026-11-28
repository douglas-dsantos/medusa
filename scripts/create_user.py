from __future__ import annotations

import argparse
import re
from getpass import getpass

from medusa.database import SessionLocal
from medusa.domain.models import UserAccount, AuditEvent
from medusa.security import hash_password
from medusa.domain.services import new_id


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a MEDUSA local account")
    parser.add_argument("username")
    parser.add_argument("--role", choices=["viewer", "researcher", "curator", "admin"], default="researcher")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9._-]{3,120}", args.username):
        print("Username must use 3-120 characters: letters, digits, dot, underscore or hyphen.")
        return 2
    password = getpass("Password (at least 12 characters): ")
    confirm = getpass("Confirm password: ")
    if password != confirm:
        print("Passwords do not match.")
        return 2
    try:
        encoded = hash_password(password)
    except ValueError as exc:
        print(str(exc))
        return 2
    with SessionLocal() as session:
        if session.get(UserAccount, args.username):
            print("Username already exists.")
            return 2
        session.add(UserAccount(username=args.username, password_hash=encoded, role=args.role, is_active=True))
        session.add(AuditEvent(
            event_id=new_id("AUD"), actor_id="local-bootstrap-operator",
            action="auth.account_created", resource_type="user_account",
            resource_id=args.username, reason="Local account created through administrative CLI",
            details={"role": args.role},
        ))
        session.commit()
    print(f"Created user '{args.username}' with role '{args.role}'.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
