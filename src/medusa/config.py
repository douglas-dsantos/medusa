from __future__ import annotations

import os
from dotenv import load_dotenv
from dataclasses import dataclass


load_dotenv()


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    database_url: str
    allow_non_synthetic_data: bool
    jwt_secret_key: str
    jwt_issuer: str
    jwt_audience: str
    access_token_minutes: int


def get_settings() -> Settings:
    return Settings(
        database_url=os.getenv("DATABASE_URL", "sqlite:///./medusa.db"),
        allow_non_synthetic_data=_as_bool(
            os.getenv("MEDUSA_ALLOW_NON_SYNTHETIC_DATA"), False
        ),
        jwt_secret_key=os.getenv("MEDUSA_JWT_SECRET_KEY", "CHANGE-ME-IN-LOCAL-ENV-TO-A-RANDOM-SECRET-32-CHARS"),
        jwt_issuer=os.getenv("MEDUSA_JWT_ISSUER", "medusa-research-local"),
        jwt_audience=os.getenv("MEDUSA_JWT_AUDIENCE", "medusa-research-api"),
        access_token_minutes=max(5, min(720, int(os.getenv("MEDUSA_ACCESS_TOKEN_MINUTES", "30")))),
    )


settings = get_settings()
