from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi import HTTPException

from vietlott.api import app as api
from vietlott.api import data, history, manual


@pytest.fixture(autouse=True)
def empty_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """An empty SQLite database; "boss" is the admin account."""
    for name in ("DATABASE_URL", "POSTGRES_URL", "VERCEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ADMIN_USERNAMES", "boss")
    monkeypatch.setattr(history, "repo_root", tmp_path)  # no .env
    monkeypatch.setattr(history, "sqlite_path", tmp_path / "history.sqlite3")
    monkeypatch.setattr(history, "_next_draws", lambda product, after: {})  # no draw known yet
    monkeypatch.setattr(history, "KEEP_DAYS", 100_000)  # the fixed test dates are never purged
    manual.invalidate()
    yield
    manual.invalidate()


def register(name: str = "anh") -> str:
    """Register an account; returns its `Authorization` header."""
    return "Bearer " + api.post_register(api.Credentials(username=name, password="secret1"))["token"]


def entry(i: int, product: str = "power_655") -> dict:
    return {
        "id": f"e{i}",
        "product": product,
        "method": "hot",
        "method_label": "Tỷ lệ ra cao",
        "created_at": f"2026-12-0{i}T01:00:00.000Z",
        "after_id_num": 1400 + i,
        "tickets": [{"numbers": [1, 2, 3, 4, 5, 6], "special": None}],
    }


def ids(auth: str, product: str | None = None) -> list[str]:
    return [e["id"] for e in api.get_history(product, auth)["entries"]]


def status_of(call) -> int:
    with pytest.raises(HTTPException) as e:
        call()
    return e.value.status_code


# ---- accounts ----


def test_register_login_me_logout() -> None:
    auth = register("An.Nguyen")
    assert api.get_me(auth)["user"]["username"] == "an.nguyen"
    assert not api.get_me(auth)["user"]["is_admin"]
    assert status_of(lambda: register("an.nguyen")) == 400  # name taken (case-insensitive)
    assert status_of(lambda: api.post_login(api.Credentials(username="an.nguyen", password="wrong!"))) == 401
    assert status_of(lambda: api.post_login(api.Credentials(username="nobody", password="secret1"))) == 401
    token = api.post_login(api.Credentials(username="AN.NGUYEN", password="secret1"))["token"]
    assert api.get_me(f"Bearer {token}")["user"]["username"] == "an.nguyen"
    api.post_logout(f"Bearer {token}")
    assert status_of(lambda: api.get_me(f"Bearer {token}")) == 401
    assert api.get_me(auth)["user"]  # the other session still works
    print("accounts ok")


def test_bad_registration_is_rejected() -> None:
    assert status_of(lambda: api.post_register(api.Credentials(username="ab", password="secret1"))) == 400
    assert status_of(lambda: api.post_register(api.Credentials(username="có dấu", password="secret1"))) == 400
    assert status_of(lambda: api.post_register(api.Credentials(username="okname", password="12345"))) == 400


def test_passwords_and_tokens_are_not_stored_in_clear() -> None:
    token = api.post_register(api.Credentials(username="anh", password="secret1"))["token"]
    with history.connect() as (conn, _):
        stored = conn.execute("SELECT password_hash FROM app_user").fetchone()[0]
        sessions = [r[0] for r in conn.execute("SELECT token_hash FROM user_session").fetchall()]
    assert stored.startswith("scrypt$") and "secret1" not in stored
    assert token not in sessions and len(sessions) == 1


def test_history_needs_login() -> None:
    assert status_of(lambda: api.get_history(None, None)) == 401
    assert status_of(lambda: api.post_history([entry(1)], None)) == 401
    assert status_of(lambda: api.get_history(None, "Bearer made-up")) == 401


# ---- history per account ----


def test_add_list_and_reupload_is_idempotent() -> None:
    """Entries come back newest first; uploading the same ids again adds nothing."""
    auth = register()
    assert api.post_history([entry(1), entry(2)], auth) == {"added": 2}
    assert api.post_history([entry(2), entry(3)], auth) == {"added": 1}
    body = api.get_history(None, auth)
    assert body["backend"] == "sqlite" and body["user"]["username"] == "anh"
    assert ids(auth) == ["e3", "e2", "e1"]
    assert body["entries"][0]["tickets"] == entry(3)["tickets"]


def test_each_account_sees_only_its_history() -> None:
    a, b = register("anh"), register("binh")
    api.post_history([entry(1)], a)
    api.post_history([entry(2)], b)
    assert ids(a) == ["e1"] and ids(b) == ["e2"]
    assert api.post_history_delete(api.HistoryIds(ids=["e1"]), b) == {"deleted": 0}  # not b's
    assert api.delete_history(None, b) == {"deleted": 1}
    assert ids(a) == ["e1"] and ids(b) == []
    print("history is per account")


def test_admin_gets_the_history_saved_before_accounts() -> None:
    """Suggestions saved before accounts existed go to the admin account when it registers."""
    history.add_entries(None, [entry(1), entry(2)])  # pre-account rows have no user_id
    plain = register("anh")
    assert ids(plain) == []
    admin = api.post_register(api.Credentials(username="Boss", password="secret1"))
    assert admin["claimed"] == 2 and admin["user"]["is_admin"]
    assert ids("Bearer " + admin["token"]) == ["e2", "e1"]


def test_delete_and_clear_by_product() -> None:
    auth = register()
    api.post_history([entry(1), entry(2), entry(3, "keno")], auth)
    assert api.post_history_delete(api.HistoryIds(ids=["e1"]), auth) == {"deleted": 1}
    assert api.delete_history("power_655", auth) == {"deleted": 1}
    assert ids(auth) == ["e3"] and ids(auth, "keno") == ["e3"] and ids(auth, "power_655") == []


def test_invalid_entry_is_rejected() -> None:
    bad = entry(1)
    del bad["tickets"]
    assert status_of(lambda: api.post_history([bad], register())) == 400


def test_vercel_without_database_is_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    """On Vercel with no DATABASE_URL the API answers 503 so the web falls back to browser storage."""
    monkeypatch.setenv("VERCEL", "1")
    assert status_of(lambda: api.post_register(api.Credentials(username="anh", password="secret1"))) == 503


def test_database_url_is_read_from_dotenv(tmp_path: Path) -> None:
    """The local server can share the Vercel database through DATABASE_URL in .env."""
    (tmp_path / ".env").write_text('OTHER=1\nDATABASE_URL="postgresql://u:p@host/db"\n', encoding="utf-8")
    assert history.database_url() == "postgresql://u:p@host/db"
    assert history.backend() == "postgres"


def test_old_table_gets_the_user_column(tmp_path: Path) -> None:
    """A database made by the previous version (no user_id column) is upgraded in place."""
    import sqlite3

    conn = sqlite3.connect(history.sqlite_path)
    conn.execute(
        "CREATE TABLE suggestion_history (id TEXT PRIMARY KEY, product TEXT NOT NULL, "
        "created_at TEXT NOT NULL, exported_at TEXT, data TEXT NOT NULL)"
    )
    conn.execute("INSERT INTO suggestion_history VALUES ('old', 'keno', '2026-12-01', NULL, '{\"id\": \"old\"}')")
    conn.commit()
    conn.close()
    history._ready.clear()
    admin = "Bearer " + api.post_register(api.Credentials(username="boss", password="secret1"))["token"]
    assert ids(admin) == ["old"]


# ---- wins ----


def test_only_winning_power_suggestions_are_stored(monkeypatch: pytest.MonkeyPatch) -> None:
    """Once the draw is known, 6/55 and 6/45 suggestions with a ticket matching >= 3 numbers are stored
    for their account, with only their winning tickets; misses, pending draws and other products are not."""
    draws = {
        1401: {
            "id": "01402",
            "date": "2026-12-03",
            "numbers": [1, 2, 3, 40, 41, 42],
            "result": [1, 2, 3, 40, 41, 42, 6],
        },
        1402: {
            "id": "01403",
            "date": "2026-12-05",
            "numbers": [7, 8, 9, 10, 11, 12],
            "result": [7, 8, 9, 10, 11, 12, 13],
        },
    }
    monkeypatch.setattr(history, "_next_draws", lambda product, after: {a: draws.get(a) for a in after})
    auth, other = register("anh"), register("binh")
    e1, e2, e3, e4 = entry(1), entry(2), entry(3, "keno"), entry(4)
    e1["tickets"].insert(0, {"numbers": [1, 9, 10, 11, 12, 13], "special": None})  # 1 hit: not stored
    e3["after_id_num"] = 1401
    api.post_history([e1, e2, e3, e4], auth)  # e2 misses, e4 is not drawn yet
    results = api.get_history_results(None, auth)["results"]
    assert [r["suggestion_id"] for r in results] == ["e1"]
    assert api.get_history_results(None, other)["results"] == []
    r = results[0]
    assert (r["draw_id"], r["draw_date"], r["draw_numbers"], r["bonus"], r["method_label"]) == (
        "01402",
        "2026-12-03",
        "01 02 03 40 41 42",
        6,
        "Tỷ lệ ra cao",
    )
    assert (r["tickets"], r["best_hits"], r["win_tickets"], r["is_win"]) == (2, 3, 1, True)
    assert r["detail"] == [{"ticket": 2, "numbers": [1, 2, 3, 4, 5, 6], "matched": [1, 2, 3], "hits": 3, "bonus": True}]
    assert history.sync_results() == 0  # stored once

    api.post_history_delete(api.HistoryIds(ids=["e1"]), auth)
    assert api.get_history_results(None, auth)["results"] == []


def test_old_suggestions_are_purged_but_wins_stay(monkeypatch: pytest.MonkeyPatch) -> None:
    """On 11/12 (Vietnam time) suggestions from 04/12 and before are deleted; their wins are kept."""
    monkeypatch.setattr(history, "KEEP_DAYS", 7)
    now = datetime(2026, 12, 11, 3, 0, tzinfo=UTC)  # 11/12 10:00 in Vietnam
    assert history.cutoff(now) == "2026-12-04T17:00:00"  # 05/12 00:00 in Vietnam
    draws = {
        1401: {"id": "01402", "date": "2026-12-03", "numbers": [1, 2, 3, 4, 40, 41], "result": [1, 2, 3, 4, 40, 41, 6]}
    }
    monkeypatch.setattr(history, "_next_draws", lambda product, after: {a: draws.get(a) for a in after})
    user_id = api.post_register(api.Credentials(username="anh", password="secret1"))["user"]["id"]
    old = entry(1) | {"id": "old", "created_at": "2026-12-04T16:59:59.000Z"}  # 04/12 23:59 in Vietnam
    kept = entry(2) | {"id": "kept", "created_at": "2026-12-04T17:00:00.000Z"}  # 05/12 00:00 in Vietnam
    history.add_entries(user_id, [old, kept])
    assert history.sync_results() == 1  # "old" won: stored before it is purged
    assert history.purge_old(now) == 1
    assert [e["id"] for e in history.list_entries(user_id)] == ["kept"]
    assert [r["suggestion_id"] for r in history.list_results(user_id)] == ["old"]


def test_outcome_with_real_draw() -> None:
    """Against the real 6/55 data: draw 00001 is followed by 00002 (2017-08-03, 4 9 24 25 27 45 | bonus 40)."""
    draw = data.next_draws(data.get_meta("power_655"), [1])[1]
    e = entry(1) | {"tickets": [{"numbers": [4, 9, 24, 1, 2, 40], "special": None}]}
    row = history._outcome(e, draw)
    assert row[4:12] == ("00002", "2017-08-03", "04 09 24 25 27 45", 40, 1, 3, 1, 1)
    assert '"matched": [4, 9, 24]' in row[12]


# ---- results entered by hand ----


TODAY = datetime.now(UTC).date().isoformat()


def _latest(product: str) -> dict:
    return data.load(data.get_meta(product)).row(0, named=True)


def test_manual_result_is_merged_into_the_data() -> None:
    """A result entered by hand becomes the latest draw everywhere (results, next draws) until crawled."""
    auth = register()
    last = _latest("power_645")
    next_id = str(last["id_num"] + 1).zfill(5)
    body = api.ManualResult(draw_id=str(last["id_num"] + 1), date=TODAY, numbers=[45, 1, 2, 3, 4, 5])
    saved = api.post_manual_result("power_645", body, auth)
    assert saved == {"id": next_id, "date": TODAY, "result": [1, 2, 3, 4, 5, 45], "product": "power_645"}

    page = api.get_results("power_645", limit=2, offset=0, date_from=None, date_to=None)
    assert page["items"][0]["id"] == next_id and page["items"][0]["manual"] is True
    assert page["items"][1]["manual"] is False
    nxt = data.next_draws(data.get_meta("power_645"), [last["id_num"]])[last["id_num"]]
    assert nxt["id"] == next_id and nxt["numbers"] == [1, 2, 3, 4, 5, 45]

    # correcting it replaces the numbers; another account cannot delete it; the one who entered it can
    api.post_manual_result("power_645", body.model_copy(update={"numbers": [6, 7, 8, 9, 10, 11]}), auth)
    assert _latest("power_645")["numbers"] == [6, 7, 8, 9, 10, 11]
    assert status_of(lambda: api.delete_manual_result("power_645", next_id, register("binh"))) == 404
    assert api.delete_manual_result("power_645", next_id, auth) == {"deleted": 1}
    assert _latest("power_645")["id"] == last["id"]
    print("manual results ok")


def test_manual_result_rules() -> None:
    auth = register()
    last = _latest("power_655")
    nid = str(last["id_num"] + 1)

    def bad(product: str, **kw) -> int:
        fields = {"draw_id": nid, "date": TODAY, "numbers": [1, 2, 3, 4, 5, 6], "extra": 7} | kw
        return status_of(lambda: api.post_manual_result(product, api.ManualResult(**fields), auth))

    assert bad("power_655", extra=None) == 400  # bonus required
    assert bad("power_655", extra=6) == 400  # bonus among the main numbers
    assert bad("power_655", numbers=[1, 1, 2, 3, 4, 5]) == 400
    assert bad("power_655", numbers=[1, 2, 3, 4, 5, 56]) == 400
    assert bad("power_655", draw_id=last["id"]) == 400  # already crawled
    assert bad("keno") == 400  # not supported
    assert bad("power_535", numbers=[1, 2, 3, 4, 5], extra=13) == 400
    assert (
        status_of(
            lambda: api.post_manual_result(
                "power_655", api.ManualResult(draw_id=nid, date=TODAY, numbers=[1, 2, 3, 4, 5, 6], extra=7), None
            )
        )
        == 401
    )


def test_admin_deletes_any_manual_result() -> None:
    auth, admin = register("anh"), register("boss")
    nid = str(_latest("power_645")["id_num"] + 1)
    api.post_manual_result("power_645", api.ManualResult(draw_id=nid, date=TODAY, numbers=[1, 2, 3, 4, 5, 6]), auth)
    assert api.delete_manual_result("power_645", nid.zfill(5), admin) == {"deleted": 1}


# ---- tickets picked by hand ----


def test_pick_checks_tickets() -> None:
    res = api.post_pick("power_535", api.Picks(tickets=[api.PickedTicket(numbers=[35, 1, 2, 3, 4], special=12)]))
    assert res["method"] == "manual" and res["method_label"] == "Tự chọn"
    assert [n["n"] for n in res["tickets"][0]["numbers"]] == [1, 2, 3, 4, 35] and res["tickets"][0]["special"] == 12
    assert res["after_id_num"] == _latest("power_535")["id_num"]
    for product, ticket in [
        ("power_655", api.PickedTicket(numbers=[1, 2, 3, 4, 5])),  # 5 numbers
        ("power_655", api.PickedTicket(numbers=[1, 1, 2, 3, 4, 5])),  # repeated
        ("power_645", api.PickedTicket(numbers=[1, 2, 3, 4, 5, 46])),  # out of range
        ("power_535", api.PickedTicket(numbers=[1, 2, 3, 4, 5])),  # no special number
        ("bingo18", api.PickedTicket(numbers=[1, 2, 3])),  # not supported
    ]:
        assert status_of(lambda: api.post_pick(product, api.Picks(tickets=[ticket]))) == 400
    keno = api.post_pick("keno", api.Picks(tickets=[api.PickedTicket(numbers=[80, 1, 2])]))
    assert keno["size"] == 3
