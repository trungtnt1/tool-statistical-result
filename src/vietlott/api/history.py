"""The app's database: accounts, each account's suggestion history, and results entered by hand.

- `DATABASE_URL` (or `POSTGRES_URL`, as set by the Neon / Vercel Postgres integration) -> Postgres.
- otherwise, when running locally -> SQLite file `.data/history.sqlite3` in the repo.
- on Vercel without a database -> unavailable (its file system is read-only / temporary); the web
  then keeps the history in the browser.

Every suggestion belongs to an account (`user_id`). Suggestions older than KEEP_DAYS days (Vietnam dates)
are deleted. Before that, for Power 6/55 and Mega 6/45, every suggestion that won (a ticket matching
>= 3 numbers) is stored for good in `suggestion_result`: the draw, its date and numbers, the method and the
winning tickets.
"""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, time, timedelta, timezone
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


_TABLES = [
    """CREATE TABLE IF NOT EXISTS suggestion_history (
        id          TEXT PRIMARY KEY,
        product     TEXT NOT NULL,
        created_at  TEXT NOT NULL,
        exported_at TEXT,
        data        TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS suggestion_result (
        suggestion_id TEXT PRIMARY KEY,
        product       TEXT NOT NULL,
        method_label  TEXT,
        suggested_at  TEXT NOT NULL,
        draw_id       TEXT NOT NULL,
        draw_date     TEXT NOT NULL,
        draw_numbers  TEXT NOT NULL,
        bonus         INTEGER,
        tickets       INTEGER NOT NULL,
        best_hits     INTEGER NOT NULL,
        win_tickets   INTEGER NOT NULL,
        is_win        INTEGER NOT NULL,
        detail        TEXT NOT NULL,
        checked_at    TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS app_user (
        id            TEXT PRIMARY KEY,
        username      TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL,
        created_at    TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS user_session (
        token_hash TEXT PRIMARY KEY,
        user_id    TEXT NOT NULL,
        created_at TEXT NOT NULL,
        expires_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS manual_result (
        product    TEXT NOT NULL,
        draw_id    TEXT NOT NULL,
        draw_date  TEXT NOT NULL,
        result     TEXT NOT NULL,
        user_id    TEXT NOT NULL,
        created_at TEXT NOT NULL,
        PRIMARY KEY (product, draw_id)
    )""",
]
# columns added after a table was first created: (table, column, type)
_COLUMNS = [("suggestion_history", "user_id", "TEXT"), ("suggestion_result", "user_id", "TEXT")]
_INDEXES = [
    "CREATE INDEX IF NOT EXISTS suggestion_history_product ON suggestion_history (product, created_at)",
    "CREATE INDEX IF NOT EXISTS suggestion_history_user ON suggestion_history (user_id, created_at)",
    "CREATE INDEX IF NOT EXISTS suggestion_result_product ON suggestion_result (product, draw_date)",
    "CREATE INDEX IF NOT EXISTS suggestion_result_user ON suggestion_result (user_id, draw_date)",
]
_ready: set[str] = set()

RESULT_PRODUCTS = ("power_655", "power_645")
WIN_HITS = 3  # a ticket counts as a win from 3 matching numbers
KEEP_DAYS = 7  # suggestions are kept this many days (today included); wins stay in suggestion_result
VN_TZ = timezone(timedelta(hours=7))


def _columns(conn: Any, kind: str, table: str) -> set[str]:
    if kind == "postgres":
        rows = conn.execute("SELECT column_name FROM information_schema.columns WHERE table_name = %s", (table,))
        return {r[0] for r in rows.fetchall()}
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _setup(conn: Any, kind: str) -> None:
    for sql in _TABLES:
        conn.execute(sql)
    for table, column, kind_of in _COLUMNS:
        if column not in _columns(conn, kind, table):
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind_of}")
    for sql in _INDEXES:
        conn.execute(sql)
    conn.commit()


@contextmanager
def connect() -> Iterator[tuple[Any, str]]:
    """Yield (connection, placeholder) with every table created; commits on success."""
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
            _setup(conn, kind)
            _ready.add(key)
        yield conn, ph
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


_connect = connect  # older name


def _in(ph: str, n: int) -> str:
    return ", ".join([ph] * n)


# ---- one account's suggestions ----


def list_entries(user_id: str, product: str | None = None) -> list[dict]:
    """The account's suggestions, newest first."""
    with connect() as (conn, ph):
        sql = f"SELECT data FROM suggestion_history WHERE user_id = {ph}"
        args: list = [user_id]
        if product:
            sql += f" AND product = {ph}"
            args.append(product)
        sql += f" ORDER BY created_at DESC LIMIT {MAX_ENTRIES}"
        return [json.loads(r[0]) for r in conn.execute(sql, tuple(args)).fetchall()]


_REQUIRED = ("id", "product", "created_at", "tickets")


def add_entries(user_id: str, entries: list[dict]) -> int:
    """Insert entries for the account; an id that already exists is left as it is (safe to re-upload)."""
    rows = []
    for e in entries:
        missing = [k for k in _REQUIRED if not e.get(k)]
        if missing:
            raise ValueError(f"entry {e.get('id')!r} is missing {', '.join(missing)}")
        body = {k: v for k, v in e.items() if k != "exported_at"}
        rows.append((str(e["id"]), str(e["product"]), str(e["created_at"]), json.dumps(body), user_id))
    if not rows:
        return 0
    with connect() as (conn, ph):
        added = 0
        for r in rows:
            cur = conn.execute(
                "INSERT INTO suggestion_history (id, product, created_at, data, user_id) "
                f"VALUES ({_in(ph, 5)}) ON CONFLICT (id) DO NOTHING",
                r,
            )
            added += max(cur.rowcount, 0)
        return added


def delete_entries(user_id: str, ids: list[str]) -> int:
    """Delete the account's suggestions (and their stored wins)."""
    if not ids:
        return 0
    with connect() as (conn, ph):
        args = (user_id, *ids)
        conn.execute(
            f"DELETE FROM suggestion_result WHERE user_id = {ph} AND suggestion_id IN ({_in(ph, len(ids))})", args
        )
        return conn.execute(
            f"DELETE FROM suggestion_history WHERE user_id = {ph} AND id IN ({_in(ph, len(ids))})", args
        ).rowcount


def clear(user_id: str, product: str | None = None) -> int:
    """Delete all the account's suggestions and stored wins (of one product, when given)."""
    with connect() as (conn, ph):
        where, args = f"user_id = {ph}", [user_id]
        if product:
            where += f" AND product = {ph}"
            args.append(product)
        conn.execute(f"DELETE FROM suggestion_result WHERE {where}", tuple(args))
        return conn.execute(f"DELETE FROM suggestion_history WHERE {where}", tuple(args)).rowcount


def claim_unowned(user_id: str) -> int:
    """Give the suggestions saved before accounts existed to this account (the first one registered)."""
    with connect() as (conn, ph):
        conn.execute(f"UPDATE suggestion_result SET user_id = {ph} WHERE user_id IS NULL", (user_id,))
        return conn.execute(f"UPDATE suggestion_history SET user_id = {ph} WHERE user_id IS NULL", (user_id,)).rowcount


# ---- winning suggestions (Power 6/55, Mega 6/45) ----


def _next_draws(product: str, after_ids: list[int]) -> dict[int, dict | None]:
    from vietlott.api import data

    return data.next_draws(data.get_meta(product), after_ids)


def _outcome(entry: dict, draw: dict) -> tuple:
    """The suggestion_result row of one suggestion compared with the draw that followed it (without user_id).

    `detail` keeps only the winning tickets (`ticket` is their 1-based number in the suggestion)."""
    main = [int(n) for n in draw["numbers"]]
    bonus = int(draw["result"][6]) if entry["product"] == "power_655" and len(draw["result"]) > 6 else None
    drawn = set(main)
    tickets = []
    for i, t in enumerate(entry.get("tickets") or [], start=1):
        numbers = [int(n) for n in t.get("numbers") or []]
        matched = [n for n in numbers if n in drawn]
        tickets.append(
            {
                "ticket": i,
                "numbers": numbers,
                "matched": matched,
                "hits": len(matched),
                "bonus": bonus is not None and bonus in numbers,
            }
        )
    hits = [d["hits"] for d in tickets]
    detail = [d for d in tickets if d["hits"] >= WIN_HITS]
    wins = len(detail)
    return (
        str(entry["id"]),
        entry["product"],
        entry.get("method_label") or entry.get("method"),
        str(entry["created_at"]),
        str(draw["id"]),
        str(draw["date"]),
        " ".join(f"{n:02d}" for n in main),
        bonus,
        len(tickets),
        max(hits, default=0),
        wins,
        int(wins > 0),
        json.dumps(detail),
        datetime.now(UTC).isoformat(),
    )


def sync_results() -> int:
    """Store every Power 6/55 / Mega 6/45 suggestion that won, once its draw is known; returns rows added.

    Suggestions that did not win are not stored (they are checked again until they are deleted)."""
    with connect() as (conn, ph):
        # rows stored by the first version (misses, or every ticket in `detail`): stored again below
        conn.execute("""DELETE FROM suggestion_result WHERE is_win = 0 OR detail NOT LIKE '%"ticket"%'""")
        pending = conn.execute(
            "SELECT h.data, h.user_id FROM suggestion_history h "
            "LEFT JOIN suggestion_result r ON r.suggestion_id = h.id "
            f"WHERE r.suggestion_id IS NULL AND h.product IN ({_in(ph, len(RESULT_PRODUCTS))})",
            RESULT_PRODUCTS,
        ).fetchall()
        by_product: dict[str, list[tuple[dict, str | None]]] = {}
        for body, user_id in pending:
            e = json.loads(body)
            if isinstance(e.get("after_id_num"), int):
                by_product.setdefault(e["product"], []).append((e, user_id))
        rows = []
        for product, entries in by_product.items():
            draws = _next_draws(product, sorted({e["after_id_num"] for e, _ in entries}))
            for e, user_id in entries:
                if draw := draws.get(e["after_id_num"]):
                    row = _outcome(e, draw)
                    if row[11]:  # is_win
                        rows.append((*row, user_id))
        for row in rows:  # psycopg connections have no executemany
            conn.execute(
                "INSERT INTO suggestion_result (suggestion_id, product, method_label, suggested_at, draw_id, draw_date, "
                "draw_numbers, bonus, tickets, best_hits, win_tickets, is_win, detail, checked_at, user_id) "
                f"VALUES ({_in(ph, 15)}) ON CONFLICT (suggestion_id) DO NOTHING",
                row,
            )
        return len(rows)


def cutoff(now: datetime | None = None) -> str:
    """Suggestions created before this UTC time are deleted: the start (Vietnam time) of the oldest kept day.

    With KEEP_DAYS = 7, on 11/12 the days 05/12 .. 11/12 are kept and 04/12 is deleted."""
    today = (now or datetime.now(UTC)).astimezone(VN_TZ).date()
    start = datetime.combine(today - timedelta(days=KEEP_DAYS - 1), time(), VN_TZ)
    return start.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S")


def purge_old(now: datetime | None = None) -> int:
    """Delete suggestions older than KEEP_DAYS days; their wins stay in suggestion_result."""
    with connect() as (conn, ph):
        return conn.execute(f"DELETE FROM suggestion_history WHERE created_at < {ph}", (cutoff(now),)).rowcount


_RESULT_COLS = [
    "suggestion_id",
    "product",
    "method_label",
    "suggested_at",
    "draw_id",
    "draw_date",
    "draw_numbers",
    "bonus",
    "tickets",
    "best_hits",
    "win_tickets",
    "is_win",
    "detail",
    "checked_at",
]


def list_results(user_id: str, product: str | None = None) -> list[dict]:
    """The account's stored wins, latest draw first."""
    with connect() as (conn, ph):
        sql = f"SELECT {', '.join(_RESULT_COLS)} FROM suggestion_result WHERE user_id = {ph}"
        args: list = [user_id]
        if product:
            sql += f" AND product = {ph}"
            args.append(product)
        sql += f" ORDER BY draw_date DESC, suggested_at DESC LIMIT {MAX_ENTRIES}"
        out = []
        for r in conn.execute(sql, tuple(args)).fetchall():
            row = dict(zip(_RESULT_COLS, r))
            row["detail"] = json.loads(row["detail"])
            row["is_win"] = bool(row["is_win"])
            out.append(row)
        return out


def info() -> dict:
    return {"backend": backend()}
