import pytest

from vietlott.api import data


@pytest.mark.parametrize("product", list(data.PRODUCTS))
def test_every_product_has_consistent_report_data(product: str) -> None:
    """Summary, frequency, gaps and results agree with each other for every product."""
    meta = data.get_meta(product)
    summary = data.summary(meta)
    assert summary["records"] > 0
    assert summary["first_date"] <= summary["last_date"]

    freq = data.frequency(meta, 0)
    assert [i["number"] for i in freq["items"]] == list(range(meta.min_value, meta.max_value + 1))
    assert freq["draws"] == summary["records"]
    assert sum(i["count"] for i in freq["items"]) == freq["total_numbers"] > 0

    gaps = data.gaps(meta)
    assert len(gaps["items"]) == meta.max_value - meta.min_value + 1
    seen = [i["draws_since"] for i in gaps["items"] if i["draws_since"] is not None]
    assert min(seen) == 0, "some number must appear in the latest draw"

    page = data.results(meta, 5, 0, None, None)
    assert page["total"] == summary["records"]
    assert page["items"][0]["id"] == summary["last_id"]
    assert [r["date"] for r in page["items"]] == sorted((r["date"] for r in page["items"]), reverse=True)
    print(f"{product}: report data consistent")


def test_results_date_filter() -> None:
    """Date filters keep only draws inside the range."""
    meta = data.get_meta("power_655")
    page = data.results(meta, 500, 0, "2026-01-01", "2026-01-31")
    assert page["items"]
    assert all("2026-01-01" <= r["date"] <= "2026-01-31" for r in page["items"])


def test_unknown_product() -> None:
    """Unknown product keys are rejected."""
    with pytest.raises(ValueError):
        data.get_meta("lotto")
