from __future__ import annotations

from dataclasses import dataclass
import os
from datetime import datetime, timedelta, timezone
from typing import Callable

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from medusa.config import settings
from medusa.database import get_session
from medusa.domain.models import UserAccount

_password_hasher = PasswordHasher()
_bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class Actor:
    username: str
    role: str


def hash_password(password: str) -> str:
    if len(password) < 12:
        raise ValueError("Password must contain at least 12 characters")
    return _password_hasher.hash(password)


def verify_password(password: str, encoded: str) -> bool:
    try:
        return _password_hasher.verify(encoded, password)
    except (VerifyMismatchError, InvalidHashError, ValueError):
        return False


def _configured_secret() -> str:
    secret = os.getenv("MEDUSA_JWT_SECRET_KEY", settings.jwt_secret_key)
    if len(secret) < 32 or "CHANGE-ME" in secret or "REPLACE" in secret:
        raise RuntimeError("Configure MEDUSA_JWT_SECRET_KEY with a random secret of at least 32 characters")
    return secret


def create_access_token(username: str, role: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": username,
        "role": role,
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_minutes),
        "token_type": "access",
    }
    return jwt.encode(payload, _configured_secret(), algorithm="HS256")


def get_current_actor(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_session),
) -> Actor:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise unauthorized
    try:
        payload = jwt.decode(
            credentials.credentials,
            _configured_secret(),
            algorithms=["HS256"],
            issuer=settings.jwt_issuer,
            audience=settings.jwt_audience,
            options={"require": ["exp", "iat", "sub", "iss", "aud"]},
        )
    except jwt.PyJWTError:
        raise unauthorized
    if payload.get("token_type") != "access":
        raise unauthorized
    account = db.get(UserAccount, payload.get("sub"))
    if account is None or not account.is_active:
        raise unauthorized
    return Actor(username=account.username, role=account.role)


def require_roles(*allowed_roles: str) -> Callable:
    def dependency(actor: Actor = Depends(get_current_actor)) -> Actor:
        if actor.role not in allowed_roles:
            raise HTTPException(status_code=403, detail="Insufficient role for this operation")
        return actor
    return dependency
