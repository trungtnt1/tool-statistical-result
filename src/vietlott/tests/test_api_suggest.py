import pytest

from vietlott.api import data, suggest


@pytest.mark.parametrize("product", list(suggest.RULES))
@pytest.mark.parametrize("method", list(suggest.METHODS))
def test_suggested_tickets_are_valid(product: str, method: str) -> None:
    """Tickets have the right amount of distinct, sorted numbers inside the product's range."""
    meta = data.get_meta(product)
    rule = suggest.RULES[product]
    out = suggest.suggest(meta, method, tickets=3, size=None, seed=1)
    assert len(out["tickets"]) == 3
    for ticket in out["tickets"]:
        nums = [x["n"] for x in ticket["numbers"]]
        assert len(nums) == rule.size == len(set(nums))
        assert nums == sorted(nums)
        assert all(meta.min_value <= n <= meta.max_value for n in nums)
        if rule.special:
            assert rule.special[0] <= ticket["special"] <= rule.special[1]
    print(f"{product}/{method}: tickets valid")


def test_seed_makes_suggestions_reproducible() -> None:
    """The same seed gives the same tickets."""
    meta = data.get_meta("power_655")
    assert suggest.suggest(meta, "hot", 2, None, 42) == suggest.suggest(meta, "hot", 2, None, 42)


def test_backtest_counts_every_draw() -> None:
    """The hit distribution covers every replayed draw and the random expectation is right for 6/55."""
    meta = data.get_meta("power_655")
    out = suggest.backtest(meta, "random", draws=100, size=None)
    assert out["draws"] == 100
    assert sum(h["draws"] for h in out["hits_distribution"]) == 100
    # 6 picks against the 6 main numbers out of 55 (the bonus number is not counted)
    assert out["expected_random_hits"] == pytest.approx(6 * 6 / 55, abs=0.01)


def test_invalid_requests_are_rejected() -> None:
    """Unsupported product, unknown method and out-of-range size raise ValueError."""
    with pytest.raises(ValueError):
        suggest.suggest(data.get_meta("bingo18"), "random", 1, None, None)
    with pytest.raises(ValueError):
        suggest.suggest(data.get_meta("power_655"), "magic", 1, None, None)
    with pytest.raises(ValueError):
        suggest.suggest(data.get_meta("keno"), "random", 1, 11, None)
