"""Tests run against a REAL PostgreSQL 16 database (the rules under test –
exclusion constraint, row locks, transactions – live in the database).

    TEST_DATABASE_URL=postgresql://parking:parking_dev_only@localhost:5432/parking_test

The database is rebuilt from database/schema.sql + migrations + seed.sql
before every test. Never point TEST_DATABASE_URL at a database you need.
"""
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

SERVICE_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = SERVICE_DIR.parent
sys.path.insert(0, str(SERVICE_DIR))

import psycopg  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402

from app.services import operations, users  # noqa: E402

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://parking:parking_dev_only@localhost:5432/parking_test"
)

# seed.sql identifiers
DRIVER_ID = "00000000-0000-0000-0000-000000000002"
FAC_MANUFAKTURA = "10000000-0000-0000-0000-000000000001"
FAC_PIOTRKOWSKA = "10000000-0000-0000-0000-000000000002"
FAC_FABRYCZNA = "10000000-0000-0000-0000-000000000003"
NEAR_CENTRE = (51.7700, 19.4600)     # position used in the M1 report example


def sql_files():
    files = [REPO_DIR / "database" / "schema.sql"]
    files += sorted((REPO_DIR / "database" / "migrations").glob("*.sql"))
    files.append(REPO_DIR / "database" / "seed.sql")
    return files


def connect():
    return psycopg.connect(TEST_DATABASE_URL, autocommit=True, row_factory=dict_row)


@pytest.fixture
def conn():
    c = connect()
    c.execute("DROP SCHEMA IF EXISTS public CASCADE")
    c.execute("CREATE SCHEMA public")
    for f in sql_files():
        c.execute(f.read_text(encoding="utf-8"))
    try:
        yield c
    finally:
        c.close()


def space_id(conn, label: str):
    return conn.execute("SELECT id FROM parking_spaces WHERE label = %s", (label,)).fetchone()["id"]


def make_user(conn, email: str, role: str = "DRIVER"):
    u = users.register(conn, email, "test-password-1", email.split("@")[0])
    if role != "DRIVER":
        conn.execute("UPDATE users SET role = %s WHERE id = %s", (role, u["userId"]))
    return conn.execute("SELECT * FROM users WHERE id = %s", (u["userId"],)).fetchone()


def period(hours_from_now: float = 1, length_h: float = 2):
    base = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    start = base + timedelta(hours=hours_from_now - 1)
    return start, start + timedelta(hours=length_h)


def run(conn, user, op_type, path, body, action, op_id=None, method="POST"):
    return operations.execute(
        conn, user_id=user["id"], operation_id=op_id or uuid.uuid4(), operation_type=op_type,
        method=method, path=path, body=body, action=action,
    )
