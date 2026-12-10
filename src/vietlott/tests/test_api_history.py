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
