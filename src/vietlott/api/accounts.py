"""Accounts: register / log in with a username and password; a session token identifies the account.

Passwords are stored as scrypt hashes (random salt per account). The session token is given to the browser
once; the database keeps only its SHA-256, so a leaked table cannot be used to log in.

Admin accounts are named in ADMIN_USERNAMES (env or .env, comma separated; default "trungtnt"): an admin
account gets the suggestions saved before accounts existed when it registers, and can delete any result
entered by hand. No password is kept in the code: the admin registers like anyone else.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
from datetime import UTC, datetime, timedelta

from vietlott.api import history

SESSION_DAYS = 30
USERNAME = re.compile(r"^[a-z0-9_.-]{3,32}$")
MIN_PASSWORD = 6
MAX_PASSWORD = 200
_SCRYPT = {"n": 2**14, "r": 8, "p": 1, "dklen": 32}


class AuthError(ValueError):
    """Wrong username/password, or a missing / expired session."""


def admin_usernames() -> set[str]:
    raw = os.environ.get("ADMIN_USERNAMES") or history._dotenv("ADMIN_USERNAMES") or "trungtnt"
    return {normalize_username(n) for n in raw.split(",") if n.strip()}


def _user(user_id: str, username: str) -> dict:
    return {"id": user_id, "username": username, "is_admin": username in admin_usernames()}


def _now() -> datetime:
    return datetime.now(UTC)


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt, digest = stored.split("$")
    except ValueError:
        return False
    if scheme != "scrypt":
        return False
    return hmac.compare_digest(hash_password(password, bytes.fromhex(salt)), stored)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def normalize_username(username: str) -> str:
    return (username or "").strip().lower()


def _check(username: str, password: str) -> str:
    name = normalize_username(username)
    if not USERNAME.match(name):
        raise ValueError("Tên đăng nhập cần 3–32 ký tự: chữ thường không dấu, số, dấu chấm, gạch dưới hoặc gạch ngang.")
    if not MIN_PASSWORD <= len(password or "") <= MAX_PASSWORD:
        raise ValueError(f"Mật khẩu cần ít nhất {MIN_PASSWORD} ký tự.")
    return name


def _new_session(conn, ph: str, user_id: str) -> str:
    token = secrets.token_urlsafe(32)
    now = _now()
    conn.execute(
        f"INSERT INTO user_session (token_hash, user_id, created_at, expires_at) VALUES ({history._in(ph, 4)})",
        (_token_hash(token), user_id, now.isoformat(), (now + timedelta(days=SESSION_DAYS)).isoformat()),
    )
    conn.execute(f"DELETE FROM user_session WHERE expires_at < {ph}", (now.isoformat(),))
    return token


def register(username: str, password: str) -> dict:
    """Create an account and log it in. An admin account also gets the history saved before accounts existed."""
    name = _check(username, password)
    user_id = secrets.token_hex(8)
    with history.connect() as (conn, ph):
        if conn.execute(f"SELECT 1 FROM app_user WHERE username = {ph}", (name,)).fetchone():
            raise ValueError("Tên đăng nhập này đã có người dùng.")
        conn.execute(
            f"INSERT INTO app_user (id, username, password_hash, created_at) VALUES ({history._in(ph, 4)})",
            (user_id, name, hash_password(password), _now().isoformat()),
        )
        token = _new_session(conn, ph, user_id)
    user = _user(user_id, name)
    claimed = history.claim_unowned(user_id) if user["is_admin"] else 0
    return {"token": token, "user": user, "claimed": claimed}


def login(username: str, password: str) -> dict:
    name = normalize_username(username)
    with history.connect() as (conn, ph):
        row = conn.execute(f"SELECT id, password_hash FROM app_user WHERE username = {ph}", (name,)).fetchone()
        # hash even when the user does not exist, so both cases take the same time
        ok = verify_password(password or "", row[1] if row else hash_password("x"))
        if not row or not ok:
            raise AuthError("Sai tên đăng nhập hoặc mật khẩu.")
        token = _new_session(conn, ph, row[0])
    return {"token": token, "user": _user(row[0], name)}


def user_for(token: str | None) -> dict | None:
    """The account a session token belongs to, or None."""
    if not token:
        return None
    with history.connect() as (conn, ph):
        row = conn.execute(
            "SELECT u.id, u.username FROM user_session s JOIN app_user u ON u.id = s.user_id "
            f"WHERE s.token_hash = {ph} AND s.expires_at > {ph}",
            (_token_hash(token), _now().isoformat()),
        ).fetchone()
    return _user(row[0], row[1]) if row else None


def logout(token: str) -> None:
    with history.connect() as (conn, ph):
        conn.execute(f"DELETE FROM user_session WHERE token_hash = {ph}", (_token_hash(token),))
