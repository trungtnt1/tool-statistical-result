import pytest

from vietlott.api import data, refresh


def test_refresh_is_disabled_on_vercel(monkeypatch: pytest.MonkeyPatch) -> None:
    """On Vercel the refresh button is disabled with an explanation, and refresh() refuses to crawl."""
    monkeypatch.setenv("VERCEL", "1")
    ok, reason = refresh.can_refresh()
    assert not ok and "Vercel" in reason
    with pytest.raises(PermissionError):
        refresh.refresh(data.get_meta("keno"))
    print("refresh disabled on Vercel")


def test_refresh_is_enabled_locally(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without the Vercel environment the refresh is available."""
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("VIETLOTT_DISABLE_REFRESH", raising=False)
    assert refresh.can_refresh() == (True, "")


def test_results_carry_fetch_time_field() -> None:
    """Every result row has a fetched_at key (None when the draw was not fetched by the refresh button)."""
    page = data.results(data.get_meta("keno"), 5, 0, None, None)
    assert all("fetched_at" in r for r in page["items"])
