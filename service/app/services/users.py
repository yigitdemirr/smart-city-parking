"""F1 registration and F2 login."""
from __future__ import annotations

from ..db import UNIQUE_VIOLATION, DbError, sqlstate
from ..errors import ApiError
from ..security import hash_password, verify_password


def public_user(row) -> dict:
    return {
        "userId": str(row["id"]),
        "email": row["email"],
        "displayName": row["display_name"],
        "role": row["role"],
    }


def register(conn, email: str, password: str, display_name: str) -> dict:
    try:
        row = conn.execute(
            """INSERT INTO users (email, password_hash, display_name)
               VALUES (%s, %s, %s) RETURNING *""",
            (email, hash_password(password), display_name),
        ).fetchone()
    except DbError as exc:
        if sqlstate(exc) == UNIQUE_VIOLATION:
            raise ApiError(409, "EMAIL_TAKEN", "An account with this e-mail already exists. Log in instead.",
                           {"fields": {"email": "Already registered."}})
        raise
    return {"userId": str(row["id"]), "email": row["email"], "displayName": row["display_name"], "role": row["role"]}


def authenticate(conn, email: str, password: str):
    row = conn.execute("SELECT * FROM users WHERE lower(email) = lower(%s)", (email,)).fetchone()
    ok = verify_password(password, row["password_hash"] if row else None)
    if row is None or not ok:
        raise ApiError(401, "INVALID_CREDENTIALS", "E-mail or password is incorrect.")
    return row


def get_user(conn, user_id):
    return conn.execute("SELECT * FROM users WHERE id = %s", (user_id,)).fetchone()


def set_password(conn, email: str, password: str) -> bool:
    cur = conn.execute(
        "UPDATE users SET password_hash = %s WHERE lower(email) = lower(%s)", (hash_password(password), email)
    )
    return cur.rowcount == 1
