"""Suggestion history stored in a database, shared by every browser and by the local + Vercel deployments.

- `DATABASE_URL` (or `POSTGRES_URL`, as set by the Neon / Vercel Postgres integration) -> Postgres.
- otherwise, when running locally -> SQLite file `.data/history.sqlite3` in the repo.
- on Vercel without a database -> unavailable (its file system is read-only / temporary); the web
  then keeps the history in the browser as before.

Exporting to CSV only marks entries as exported: they leave the list but still count in the statistics.
"""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from collections.abc import Iterator
from typing import Any

from vietlott.config.products import data_dir

repo_root = data_dir.parent
sqlite_path = repo_root / ".data" / "history.sqlite3"
MAX_ENTRIES = 5000  # returned per request


class Unavailable(RuntimeError):
    """No database is configured where one is required."""


def _dotenv(name: str) -> str | None:
    """Read one variable from the repo's .env (so the local server can share the Vercel database)."""
    env = repo_root / ".env"
    if not env.is_file():
        return None
    for line in env.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and key.strip().removeprefix("export ").strip() == name:
            return value.strip().strip('"').strip("'")
    return None


def database_url() -> str | None:
    for name in ("DATABASE_URL", "POSTGRES_URL"):
        value = os.environ.get(name) or _dotenv(name)
        if value:
            return value
    return None


def backend() -> str:
    """postgres | sqlite | none"""
    if database_url():
        return "postgres"
    return "none" if os.environ.get("VERCEL") else "sqlite"


def write_key() -> str | None:
    """When set, adding or deleting history needs this key (header X-History-Key)."""
    return os.environ.get("HISTORY_WRITE_KEY") or _dotenv("HISTORY_WRITE_KEY")


_SCHEMA = """
CREATE TABLE IF NOT EXISTS suggestion_history (
    id          TEXT PRIMARY KEY,
    product     TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    exported_at TEXT,
    data        TEXT NOT NULL
)
"""
_INDEX = "CREATE INDEX IF NOT EXISTS suggestion_history_product ON suggestion_history (product, created_at)"
_ready: set[str] = set()


@contextmanager
def _connect() -> Iterator[tuple[Any, str]]:
    """Yield (connection, placeholder) with the table created."""
    kind = backend()
    if kind == "none":
        raise Unavailable("Chưa cấu hình database (DATABASE_URL) cho bản web này.")
    if kind == "postgres":
        import psycopg  # only needed when a Postgres database is configured

        conn = psycopg.connect(database_url(), connect_timeout=10)
        ph = "%s"
    else:
        sqlite_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(sqlite_path)
        ph = "?"
    try:
        key = f"{kind}:{database_url() or sqlite_path}"
        if key not in _ready:
            conn.execute(_SCHEMA)
            conn.execute(_INDEX)
            conn.commit()
            _ready.add(key)
        yield conn, ph
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _row(row: tuple) -> dict:
    entry = json.loads(row[0])
    entry["exported_at"] = row[1]
    return entry


def list_entries(product: str | None = None) -> list[dict]:
    """Newest first, exported ones included (flagged with `exported_at`)."""
    with _connect() as (conn, ph):
        sql = "SELECT data, exported_at FROM suggestion_history"
        args: tuple = ()
        if product:
            sql += f" WHERE product = {ph}"
            args = (product,)
        sql += f" ORDER BY created_at DESC LIMIT {MAX_ENTRIES}"
        return [_row(r) for r in conn.execute(sql, args).fetchall()]


_REQUIRED = ("id", "product", "created_at", "tickets")


def add_entries(entries: list[dict]) -> int:
    """Insert entries; an id that already exists is left as it is (safe to re-upload)."""
    rows = []
    for e in entries:
        missing = [k for k in _REQUIRED if not e.get(k)]
        if missing:
            raise ValueError(f"entry {e.get('id')!r} is missing {', '.join(missing)}")
        body = {k: v for k, v in e.items() if k != "exported_at"}
        rows.append((str(e["id"]), str(e["product"]), str(e["created_at"]), e.get("exported_at"), json.dumps(body)))
    if not rows:
        return 0
    with _connect() as (conn, ph):
        sql = (
            "INSERT INTO suggestion_history (id, product, created_at, exported_at, data) "
            f"VALUES ({ph}, {ph}, {ph}, {ph}, {ph}) ON CONFLICT (id) DO NOTHING"
        )
        before = _count(conn)
        for r in rows:
            conn.execute(sql, r)
        return _count(conn) - before


def _count(conn: Any) -> int:
    return conn.execute("SELECT COUNT(*) FROM suggestion_history").fetchone()[0]


def _in(ph: str, n: int) -> str:
    return ", ".join([ph] * n)


def mark_exported(ids: list[str]) -> int:
    if not ids:
        return 0
    now = datetime.now(UTC).isoformat()
    with _connect() as (conn, ph):
        cur = conn.execute(
            f"UPDATE suggestion_history SET exported_at = {ph} WHERE exported_at IS NULL AND id IN ({_in(ph, len(ids))})",
            (now, *ids),
        )
        return cur.rowcount


def delete_entries(ids: list[str]) -> int:
    if not ids:
        return 0
    with _connect() as (conn, ph):
        return conn.execute(f"DELETE FROM suggestion_history WHERE id IN ({_in(ph, len(ids))})", tuple(ids)).rowcount


def clear(product: str | None = None) -> int:
    with _connect() as (conn, ph):
        if product:
            return conn.execute(f"DELETE FROM suggestion_history WHERE product = {ph}", (product,)).rowcount
        return conn.execute("DELETE FROM suggestion_history").rowcount


def info() -> dict:
    return {"backend": backend(), "write_protected": bool(write_key())}
