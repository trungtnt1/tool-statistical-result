from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi import HTTPException

from vietlott.api import app as api
from vietlott.api import history


@pytest.fixture(autouse=True)
def empty_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """An empty SQLite history database and no write key."""
    for name in ("DATABASE_URL", "POSTGRES_URL", "HISTORY_WRITE_KEY", "VERCEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(history, "repo_root", tmp_path)  # no .env
    monkeypatch.setattr(history, "sqlite_path", tmp_path / "history.sqlite3")
    monkeypatch.setattr(history, "_next_draws", lambda product, after: {})  # no draw known yet
    monkeypatch.setattr(history, "KEEP_DAYS", 100_000)  # the fixed test dates are never purged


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


def ids(product: str | None = None) -> list[str]:
    return [e["id"] for e in api.get_history(product)["entries"]]


def status_of(call) -> int:
    with pytest.raises(HTTPException) as e:
        call()
    return e.value.status_code


def test_add_list_and_reupload_is_idempotent() -> None:
    """Entries come back newest first; uploading the same ids again adds nothing."""
    assert api.post_history([entry(1), entry(2)], None) == {"added": 2}
    assert api.post_history([entry(2), entry(3)], None) == {"added": 1}
    body = api.get_history()
    assert body["backend"] == "sqlite" and not body["write_protected"]
    assert ids() == ["e3", "e2", "e1"]
    assert body["entries"][0]["tickets"] == entry(3)["tickets"]
    assert body["entries"][0]["exported_at"] is None
    print("history add/list ok")


def test_export_keeps_entries_for_statistics() -> None:
    """Exporting marks entries instead of deleting them."""
    api.post_history([entry(1), entry(2)], None)
    assert api.post_history_exported(api.HistoryIds(ids=["e1"]), None) == {"updated": 1}
    entries = {e["id"]: e for e in api.get_history()["entries"]}
    assert entries["e1"]["exported_at"] and entries["e2"]["exported_at"] is None
    print("export marks entries")


def test_delete_and_clear_by_product() -> None:
    api.post_history([entry(1), entry(2), entry(3, "keno")], None)
    assert api.post_history_delete(api.HistoryIds(ids=["e1"]), None) == {"deleted": 1}
    assert api.delete_history("power_655", None) == {"deleted": 1}
    assert ids() == ["e3"] and ids("keno") == ["e3"] and ids("power_655") == []
    print("delete/clear ok")


def test_invalid_entry_is_rejected() -> None:
    bad = entry(1)
    del bad["tickets"]
    assert status_of(lambda: api.post_history([bad], None)) == 400


def test_write_key_protects_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    """With HISTORY_WRITE_KEY set, writes need the key; reading stays open."""
    monkeypatch.setenv("HISTORY_WRITE_KEY", "s3cret")
    assert status_of(lambda: api.post_history([entry(1)], None)) == 401
    assert status_of(lambda: api.post_history([entry(1)], "wrong")) == 401
    assert api.post_history([entry(1)], "s3cret") == {"added": 1}
    assert status_of(lambda: api.delete_history(None, None)) == 401
    body = api.get_history()
    assert body["write_protected"] and len(body["entries"]) == 1
    print("write key enforced")


def test_vercel_without_database_is_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    """On Vercel with no DATABASE_URL the API answers 503 so the web falls back to browser storage."""
    monkeypatch.setenv("VERCEL", "1")
    assert status_of(lambda: api.get_history()) == 503


def test_database_url_is_read_from_dotenv(tmp_path: Path) -> None:
    """The local server can share the Vercel database through DATABASE_URL in .env."""
    (tmp_path / ".env").write_text('OTHER=1\nDATABASE_URL="postgresql://u:p@host/db"\n', encoding="utf-8")
    assert history.database_url() == "postgresql://u:p@host/db"
    assert history.backend() == "postgres"


def test_only_winning_power_suggestions_are_stored(monkeypatch: pytest.MonkeyPatch) -> None:
    """Once the draw is known, 6/55 and 6/45 suggestions with a ticket matching >= 3 numbers are stored,
    with only their winning tickets; misses, pending draws and other products are not."""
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
    e1, e2, e3, e4 = entry(1), entry(2), entry(3, "keno"), entry(4)
    e1["tickets"].insert(0, {"numbers": [1, 9, 10, 11, 12, 13], "special": None})  # 1 hit: not stored
    e3["after_id_num"] = 1401
    api.post_history([e1, e2, e3, e4], None)  # e2 misses, e4 is not drawn yet
    results = api.get_history_results()["results"]
    assert [r["suggestion_id"] for r in results] == ["e1"]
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

    # a row stored by the first version (all tickets in detail) is replaced by the winning tickets only
    with history._connect() as (conn, ph):
        conn.execute(f"UPDATE suggestion_result SET detail = {ph}", ('[{"numbers": [1, 9]}]',))
    assert history.sync_results() == 1
    assert [t["ticket"] for t in history.list_results()[0]["detail"]] == [2]

    api.post_history_delete(api.HistoryIds(ids=["e1"]), None)
    assert api.get_history_results()["results"] == []
    print("only wins stored")


def test_old_suggestions_are_purged_but_wins_stay(monkeypatch: pytest.MonkeyPatch) -> None:
    """On 11/12 (Vietnam time) suggestions from 04/12 and before are deleted; their wins are kept."""
    monkeypatch.setattr(history, "KEEP_DAYS", 7)
    now = datetime(2026, 12, 11, 3, 0, tzinfo=UTC)  # 11/12 10:00 in Vietnam
    assert history.cutoff(now) == "2026-12-04T17:00:00"  # 05/12 00:00 in Vietnam
    draws = {
        1401: {"id": "01402", "date": "2026-12-03", "numbers": [1, 2, 3, 4, 40, 41], "result": [1, 2, 3, 4, 40, 41, 6]}
    }
    monkeypatch.setattr(history, "_next_draws", lambda product, after: {a: draws.get(a) for a in after})
    old = entry(1) | {"id": "old", "created_at": "2026-12-04T16:59:59.000Z"}  # 04/12 23:59 in Vietnam
    kept = entry(2) | {"id": "kept", "created_at": "2026-12-04T17:00:00.000Z"}  # 05/12 00:00 in Vietnam
    api.post_history([old, kept], None)
    assert history.sync_results() == 1  # "old" won: stored before it is purged
    assert history.purge_old(now) == 1
    assert [e["id"] for e in history.list_entries()] == ["kept"]
    assert [r["suggestion_id"] for r in history.list_results()] == ["old"]
    print("purge ok")


def test_outcome_with_real_draw() -> None:
    """Against the real 6/55 data: draw 00001 is followed by 00002 (2017-08-03, 4 9 24 25 27 45 | bonus 40)."""
    from vietlott.api import data

    draw = data.next_draws(data.get_meta("power_655"), [1])[1]
    e = entry(1) | {"tickets": [{"numbers": [4, 9, 24, 1, 2, 40], "special": None}]}
    row = history._outcome(e, draw)
    assert row[4:12] == ("00002", "2017-08-03", "04 09 24 25 27 45", 40, 1, 3, 1, 1)
    assert '"matched": [4, 9, 24]' in row[12]
