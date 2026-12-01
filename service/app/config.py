"""Configuration from environment variables (optionally service/.env).

Secrets (JWT_SECRET, database password) are never committed: service/.env is
git-ignored and only service/.env.example with placeholders is in Git.
"""
from __future__ import annotations

import logging
import os
import secrets
from dataclasses import dataclass
from pathlib import Path

SERVICE_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = SERVICE_DIR.parent
log = logging.getLogger("parking")


def load_dotenv(path: Path) -> None:
    """Minimal KEY=VALUE loader; real environment variables win."""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    database_url: str
    jwt_secret: str
    jwt_ttl_seconds: int = 3600          # F2: JWT valid for 1 hour
    hold_minutes: int = 10               # F6: hold lasts 10 minutes
    expiry_interval_seconds: int = 30    # F12: expiry job period (0 = disabled)
    max_radius_m: int = 5000
    max_results: int = 50                # N5


def load_settings() -> Settings:
    load_dotenv(SERVICE_DIR / ".env")
    secret = os.environ.get("JWT_SECRET")
    if not secret:
        secret = secrets.token_urlsafe(32)
        log.warning("JWT_SECRET is not set - using a random secret; tokens become invalid after restart.")
    return Settings(
        database_url=os.environ.get(
            "DATABASE_URL", "postgresql://parking:parking_dev_only@localhost:5432/parking"
        ),
        jwt_secret=secret,
        jwt_ttl_seconds=_int("JWT_TTL_SECONDS", 3600),
        hold_minutes=_int("HOLD_MINUTES", 10),
        expiry_interval_seconds=_int("EXPIRY_INTERVAL_SECONDS", 30),
    )
