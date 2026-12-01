"""PostgreSQL access with psycopg 3.

Connections run in autocommit mode; every data-changing operation opens an
explicit transaction with ``with conn.transaction():`` (nested blocks become
SAVEPOINTs). Rows are returned as dicts.
"""
from __future__ import annotations

from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

# SQLSTATE codes used by the service
UNIQUE_VIOLATION = "23505"
EXCLUSION_VIOLATION = "23P01"
FOREIGN_KEY_VIOLATION = "23503"


def sqlstate(exc: BaseException) -> str | None:
    return getattr(exc, "sqlstate", None)


class Database:
    def __init__(self, url: str, min_size: int = 1, max_size: int = 10):
        self.pool = ConnectionPool(
            url,
            min_size=min_size,
            max_size=max_size,
            kwargs={"autocommit": True, "row_factory": dict_row},
            open=True,
        )

    @contextmanager
    def connection(self):
        with self.pool.connection() as conn:
            yield conn

    def close(self) -> None:
        self.pool.close()


DbError = psycopg.Error
OperationalError = psycopg.OperationalError
