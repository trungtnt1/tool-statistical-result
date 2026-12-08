"""Number suggestions built from past draws, and a backtest of how they would have done.

Lottery draws are independent and uniformly random: no method here can raise the chance of winning.
The backtest exists to show that honestly, by comparing each method with the random expectation.
"""

import random
from collections import Counter
from dataclasses import dataclass

from vietlott.api.data import ProductMeta, load

METHODS = {
    "random": "Ngẫu nhiên",
    "hot": "Số nóng",
    "cold": "Số lâu chưa về",
    "balanced": "Cân bằng",
}


@dataclass(frozen=True)
class TicketRule:
    """What a player picks for one ticket of a product."""

    size: int  # default amount of numbers on a ticket
    min_size: int
    max_size: int
    special: tuple[int, int] | None = None  # extra number range picked separately (Power 5/35)
    special_index: int | None = None  # position of that number in `result`
    window: int = 100  # past draws used for hot/cold statistics


RULES: dict[str, TicketRule] = {
    "power_655": TicketRule(6, 6, 6),
    "power_645": TicketRule(6, 6, 6),
    "power_535": TicketRule(5, 5, 5, special=(1, 12), special_index=5),
    "keno": TicketRule(10, 1, 10, window=1000),
    "3d": TicketRule(1, 1, 1),
    "3d_pro": TicketRule(1, 1, 1),
}


def supported(meta: ProductMeta) -> bool:
    """Whether suggestions are available for a product."""
    return meta.key in RULES


def _history(meta: ProductMeta) -> list[tuple[list[int], int | None]]:
    """Draws oldest first, as (main numbers, special number)."""
    rule = RULES[meta.key]
    df = load(meta).reverse()
    rows = []
    for numbers, result in df.select("numbers", "result").iter_rows():
        special = None
        if rule.special_index is not None and isinstance(result, list) and len(result) > rule.special_index:
            special = result[rule.special_index]
        rows.append(([n for n in numbers if n is not None], special))
    return rows


class Stats:
    """Rolling frequency (over the last `window` draws) and last-seen position of every number."""

    def __init__(self, meta: ProductMeta, window: int) -> None:
        self.universe = list(range(meta.min_value, meta.max_value + 1))
        self.window = window
        self.draws: list[list[int]] = []
        self.counts: Counter[int] = Counter()
        self.last_seen: dict[int, int] = {}

    def add(self, numbers: list[int]) -> None:
        """Push one draw (chronological order)."""
        idx = len(self.draws)
        self.draws.append(numbers)
        self.counts.update(numbers)
        for n in numbers:
            self.last_seen[n] = idx
        if len(self.draws) > self.window:
            self.counts.subtract(self.draws[len(self.draws) - 1 - self.window])

    def draws_since(self, n: int) -> int:
        """Draws passed since `n` last appeared (all draws if never)."""
        return len(self.draws) - 1 - self.last_seen.get(n, -1)

    def weights(self, method: str) -> dict[int, float]:
        """Sampling weight of every number for a method."""
        if method == "hot":
            return {n: self.counts[n] + 1.0 for n in self.universe}
        if method == "cold":
            return {n: self.draws_since(n) + 1.0 for n in self.universe}
        if method == "balanced":
            hot = {n: self.counts[n] + 1.0 for n in self.universe}
            cold = {n: self.draws_since(n) + 1.0 for n in self.universe}
            hot_total, cold_total = sum(hot.values()), sum(cold.values())
            return {n: hot[n] / hot_total + cold[n] / cold_total + 1.0 / len(self.universe) for n in self.universe}
        return {n: 1.0 for n in self.universe}

    def tags(self) -> tuple[set[int], set[int]]:
        """Numbers in the top quarter by frequency (hot) and by draws since last seen (cold)."""
        q = max(1, len(self.universe) // 4)
        hot = sorted(self.universe, key=lambda n: self.counts[n], reverse=True)[:q]
        cold = sorted(self.universe, key=self.draws_since, reverse=True)[:q]
        return set(hot), set(cold)


def _weighted_sample(weights: dict[int, float], k: int, rng: random.Random) -> list[int]:
    pool = dict(weights)
    picked = []
    for _ in range(min(k, len(pool))):
        n = rng.choices(list(pool), weights=list(pool.values()))[0]
        picked.append(n)
        del pool[n]
    return sorted(picked)


def _is_balanced(meta: ProductMeta, ticket: list[int]) -> bool:
    """Roughly as many odd as even, and low as high numbers (only meaningful for 4+ numbers)."""
    k = len(ticket)
    if k < 4:
        return True
    mid = (meta.min_value + meta.max_value) / 2
    odd = sum(n % 2 for n in ticket)
    low = sum(n <= mid for n in ticket)
    return abs(odd - k / 2) <= 1 and abs(low - k / 2) <= 1


def _ticket(meta: ProductMeta, stats: Stats, method: str, size: int, rng: random.Random) -> list[int]:
    weights = stats.weights(method)
    ticket = _weighted_sample(weights, size, rng)
    if method == "balanced":
        for _ in range(200):
            if _is_balanced(meta, ticket):
                break
            ticket = _weighted_sample(weights, size, rng)
    return ticket


def _check(meta: ProductMeta, method: str, size: int | None) -> tuple[TicketRule, int]:
    if not supported(meta):
        raise ValueError(f"suggestions are not available for {meta.key}")
    if method not in METHODS:
        raise ValueError(f"unknown method {method!r}, expected one of {list(METHODS)}")
    rule = RULES[meta.key]
    size = rule.size if size is None else size
    if not rule.min_size <= size <= rule.max_size:
        raise ValueError(f"size must be between {rule.min_size} and {rule.max_size} for {meta.key}")
    return rule, size


def suggest(meta: ProductMeta, method: str, tickets: int, size: int | None, seed: int | None) -> dict:
    """Generate `tickets` suggestions from all draws so far."""
    rule, size = _check(meta, method, size)
    rng = random.Random(seed)
    history = _history(meta)
    stats = Stats(meta, rule.window)
    specials: Counter[int] = Counter()
    for numbers, special in history:
        stats.add(numbers)
        if special is not None:
            specials[special] += 1
    hot, cold = stats.tags()

    out = []
    for _ in range(tickets):
        nums = _ticket(meta, stats, method, size, rng)
        item = {"numbers": [{"n": n, "hot": n in hot, "cold": n in cold} for n in nums]}
        if rule.special:
            item["special"] = rng.randint(*rule.special)
        out.append(item)
    return {
        "product": meta.key,
        "method": method,
        "method_label": METHODS[method],
        "size": size,
        "window": rule.window,
        "based_on_draws": len(history),
        "special_range": rule.special,
        "tickets": out,
    }


def backtest(meta: ProductMeta, method: str, draws: int, size: int | None, seed: int = 7) -> dict:
    """Replay the last `draws` draws: before each one, make a ticket from earlier draws only and count hits."""
    rule, size = _check(meta, method, size)
    rng = random.Random(seed)
    history = _history(meta)
    draws = min(draws, max(0, len(history) - 1))
    start = len(history) - draws

    stats = Stats(meta, rule.window)
    for numbers, _ in history[:start]:
        stats.add(numbers)

    hits_hist: Counter[int] = Counter()
    total_hits = 0
    drawn_per_draw = 0
    for numbers, _ in history[start:]:
        ticket = _ticket(meta, stats, method, size, rng)
        drawn = set(numbers)
        hits = len(drawn.intersection(ticket))
        hits_hist[hits] += 1
        total_hits += hits
        drawn_per_draw += len(drawn)
        stats.add(numbers)

    universe = meta.max_value - meta.min_value + 1
    avg_drawn = drawn_per_draw / draws if draws else 0
    return {
        "product": meta.key,
        "method": method,
        "method_label": METHODS[method],
        "size": size,
        "draws": draws,
        "avg_hits": round(total_hits / draws, 4) if draws else 0,
        # a random ticket of `size` numbers hits size * drawn / universe numbers on average
        "expected_random_hits": round(size * avg_drawn / universe, 4),
        "hits_distribution": [{"hits": h, "draws": hits_hist[h]} for h in range(0, size + 1)],
    }
