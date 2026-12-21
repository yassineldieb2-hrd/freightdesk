"""Thin psycopg3 data-access helpers (explicit SQL, explicit transactions, row locks)."""
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from .config import ROOT, get_settings

_pool: ConnectionPool | None = None


def pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        _pool = ConnectionPool(
            get_settings().database_url,
            min_size=1,
            max_size=10,
            kwargs={"row_factory": dict_row, "autocommit": False, "prepare_threshold": None},
            open=True,
        )
    return _pool


def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


@contextmanager
def tx() -> Iterator[psycopg.Connection]:
    """One transaction: commit on success, rollback on any exception."""
    with pool().connection() as conn:
        try:
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise


def one(conn: psycopg.Connection, sql: str, params: Any = None) -> dict | None:
    return conn.execute(sql, params).fetchone()


def all_(conn: psycopg.Connection, sql: str, params: Any = None) -> list[dict]:
    return conn.execute(sql, params).fetchall()


def jsonb(value: Any) -> Jsonb:
    return Jsonb(value)


def log_activity(conn, entity_type: str, entity_id: int | None, action: str,
                 details: dict | None = None, actor: str = "system") -> None:
    conn.execute(
        "insert into activity_logs(entity_type, entity_id, action, actor, details) values (%s,%s,%s,%s,%s)",
        (entity_type, entity_id, action, actor, Jsonb(details or {})),
    )


def run_migrations() -> None:
    """Apply every migrations/*.sql in order (all are idempotent)."""
    files = sorted((ROOT / "migrations").glob("*.sql"))
    with tx() as conn:
        for f in files:
            conn.execute(Path(f).read_text(encoding="utf-8"))


def demo_now(conn) -> Any:
    row = one(conn, "select demo_now from demo_state where id = 1")
    if row:
        return row["demo_now"]
    return one(conn, "select now() as n")["n"]
