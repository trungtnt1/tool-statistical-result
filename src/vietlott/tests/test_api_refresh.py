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


def test_draw_times_follow_vietlott_schedule() -> None:
    """Keno runs 06:08-21:52 every 8 minutes, Bingo18 06:06-21:54 every 6, Power 5/35 at 13:00 and 21:00."""
    import polars as pl

    for product, first, last in [("keno", "06:08:00", "21:52:00"), ("bingo18", "06:06:00", "21:54:00")]:
        df = data.load(data.get_meta(product))
        day = df.filter(pl.col("date") < pl.lit(data.today())).filter(pl.col("draw_time").is_not_null())
        latest_full_day = day["date"].max()
        times = day.filter(pl.col("date") == latest_full_day).sort("id_num")["draw_time"].to_list()
        assert times[0] == first and times[-1] == last, product
    p535 = data.load(data.get_meta("power_535"))
    assert set(p535["draw_time"].drop_nulls().unique().to_list()) <= {"13:00:00", "21:00:00"}
    assert data.results(data.get_meta("power_655"), 1, 0, None, None)["items"][0]["draw_time"] == "18:00:00"


def test_results_carry_fetch_time_field() -> None:
    """Every result row has a fetched_at key (None when the draw was not fetched by the refresh button)."""
    page = data.results(data.get_meta("keno"), 5, 0, None, None)
    assert all("fetched_at" in r for r in page["items"])
