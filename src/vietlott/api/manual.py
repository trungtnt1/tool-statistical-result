"""Draw results entered by hand (e.g. from a phone, when the crawler cannot run).

They are stored in the database (`manual_result`) and merged into the product's data, so results, statistics,
suggestions and the comparison of saved suggestions all use them. Once the crawler has a draw with the same id,
the crawled result is used instead.
"""

from __future__ import annotations

import json
import re
import time
from datetime import UTC, date, datetime, timedelta

from loguru import logger

from vietlott.api import history

# product -> (main numbers, range, extra number: None | ("bonus", same range) | ("special", (1, 12)))
RULES: dict[str, tuple[int, tuple[int, int], tuple[str, tuple[int, int]] | None]] = {
    "power_655": (6, (1, 55), ("bonus", (1, 55))),
    "power_645": (6, (1, 45), None),
    "power_535": (5, (1, 35), ("special", (1, 12))),
}
CACHE_SECONDS = 30
_cache: tuple[float, dict[str, list[dict]]] | None = None


def supported(product: str) -> bool:
    return product in RULES


def validate(product: str, draw_id: str, draw_date: str, numbers: list[int], extra: int | None) -> dict:
    """Check one result and return the row stored for it: {id, date, result}."""
    if product not in RULES:
        raise ValueError("Chỉ nhập tay được kết quả Power 6/55, Mega 6/45 và Power 5/35.")
    size, (lo, hi), extra_rule = RULES[product]
    digits = re.sub(r"\D", "", str(draw_id or ""))
    if not digits or int(digits) <= 0:
        raise ValueError("Kỳ quay phải là một số, vd 01600.")
    draw_id = digits.zfill(5)
    try:
        day = date.fromisoformat(draw_date)
    except (TypeError, ValueError) as e:
        raise ValueError("Ngày quay không hợp lệ.") from e
    if day > datetime.now(UTC).date() + timedelta(days=1):
        raise ValueError("Ngày quay không được ở tương lai.")
    nums = [int(n) for n in numbers or []]
    if len(nums) != size or len(set(nums)) != size:
        raise ValueError(f"Cần đúng {size} số khác nhau.")
    if any(not lo <= n <= hi for n in nums):
        raise ValueError(f"Các số phải trong khoảng {lo}–{hi}.")
    result = sorted(nums)
    if extra_rule:
        name, (elo, ehi) = extra_rule
        label = "số bonus" if name == "bonus" else "số đặc biệt"
        if extra is None:
            raise ValueError(f"Cần nhập {label}.")
        extra = int(extra)
        if not elo <= extra <= ehi:
            raise ValueError(f"{label.capitalize()} phải trong khoảng {elo}–{ehi}.")
        if name == "bonus" and extra in result:
            raise ValueError("Số bonus phải khác 6 số chính.")
        result.append(extra)
    return {"id": draw_id, "date": day.isoformat(), "result": result}


def add(user_id: str, product: str, draw_id: str, draw_date: str, numbers: list[int], extra: int | None) -> dict:
    """Save (or correct) one result; a draw the crawler already has cannot be entered."""
    from vietlott.api import data

    row = validate(product, draw_id, draw_date, numbers, extra)
    crawled = data.load_file(data.get_meta(product))
    if row["id"] in set(crawled["id"].cast(str).to_list()):
        raise ValueError(f"Kỳ {row['id']} đã có kết quả chính thức, không cần nhập tay.")
    with history.connect() as (conn, ph):
        conn.execute(
            "INSERT INTO manual_result (product, draw_id, draw_date, result, user_id, created_at) "
            f"VALUES ({history._in(ph, 6)}) ON CONFLICT (product, draw_id) DO UPDATE SET "
            "draw_date = excluded.draw_date, result = excluded.result, user_id = excluded.user_id, "
            "created_at = excluded.created_at",
            (product, row["id"], row["date"], json.dumps(row["result"]), user_id, datetime.now(UTC).isoformat()),
        )
    invalidate()
    return {**row, "product": product}


def delete(user: dict, product: str, draw_id: str) -> int:
    """Delete a result entered by hand: by the account that entered it, or by an admin."""
    with history.connect() as (conn, ph):
        sql = f"DELETE FROM manual_result WHERE product = {ph} AND draw_id = {ph}"
        args: tuple = (product, str(draw_id))
        if not user.get("is_admin"):
            sql += f" AND user_id = {ph}"
            args = (*args, user["id"])
        n = conn.execute(sql, args).rowcount
    invalidate()
    return n


def invalidate() -> None:
    global _cache
    _cache = None


def rows(product: str) -> list[dict]:
    """Results entered by hand for a product: [{id, date, result}], cached for a few seconds.

    Returns [] when there is no database (results then come from the data files only)."""
    global _cache
    if product not in RULES:
        return []
    if _cache is None or time.monotonic() - _cache[0] > CACHE_SECONDS:
        found: dict[str, list[dict]] = {}
        try:
            with history.connect() as (conn, _):
                for p, draw_id, draw_date, result in conn.execute(
                    "SELECT product, draw_id, draw_date, result FROM manual_result ORDER BY draw_id"
                ).fetchall():
                    found.setdefault(p, []).append({"id": draw_id, "date": draw_date, "result": json.loads(result)})
        except history.Unavailable:
            pass
        except Exception:
            logger.exception("cannot read results entered by hand")
        _cache = (time.monotonic(), found)
    return _cache[1].get(product, [])
