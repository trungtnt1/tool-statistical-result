"""On-demand crawl of one product, triggered from the report web ("Lấy kết quả mới")."""

import json
import os
import time
from threading import Lock

import pendulum
from loguru import logger

from vietlott.api.data import TZ, ProductMeta, fetched_times_file, load
from vietlott.config.map_class import map_class_name

# pages of the latest results fetched per click: Keno/Bingo18 publish 6 draws per page and draw every few minutes
PAGES = {"keno": 3, "bingo18": 3}
_lock = Lock()
KEEP_TIMES = 3000  # fetch times remembered per product


def _remember_fetch_times(product: str, ids: list[str], fetched_at: str) -> None:
    """Record when each new draw was first fetched (Vietlott does not publish the draw time)."""
    if not ids:
        return
    try:
        times = json.loads(fetched_times_file.read_text(encoding="utf-8")) if fetched_times_file.exists() else {}
    except ValueError:
        times = {}
    per = times.setdefault(product, {})
    for i in ids:
        per.setdefault(i, fetched_at)
    if len(per) > KEEP_TIMES:
        times[product] = dict(sorted(per.items(), key=lambda kv: kv[1])[-KEEP_TIMES:])
    fetched_times_file.write_text(json.dumps(times, ensure_ascii=False, indent=0), encoding="utf-8")


def can_refresh() -> tuple[bool, str]:
    """Whether this server can crawl: not on Vercel (foreign IP is blocked by Vietlott, read-only files)."""
    if os.environ.get("VERCEL"):
        return (
            False,
            "Bản web trên Vercel không lấy được kết quả: Vietlott chặn IP nước ngoài. Hãy dùng web chạy trên máy.",
        )
    if os.environ.get("VIETLOTT_DISABLE_REFRESH"):
        return False, "Tính năng lấy kết quả đã bị tắt trên server này."
    return True, ""


def refresh(meta: ProductMeta) -> dict:
    """Crawl the latest page(s) of a product and report which draws are new."""
    ok, reason = can_refresh()
    if not ok:
        raise PermissionError(reason)
    if not _lock.acquire(blocking=False):
        raise RuntimeError("Đang lấy kết quả, vui lòng đợi lần trước xong.")
    try:
        before = load(meta)
        known = set(before["id"].to_list())
        started = time.monotonic()
        product = map_class_name[meta.key]()
        product.crawl(
            run_date_str=pendulum.now(tz=TZ).to_date_string(),
            index_from=0,
            index_to=PAGES.get(meta.key, 1),
        )
        after = load(meta)
        new = after.filter(~after["id"].is_in(list(known)))
        fetched_at = pendulum.now(tz=TZ)
        _remember_fetch_times(meta.key, new["id"].to_list(), fetched_at.to_iso8601_string())
        logger.info(f"refresh {meta.key}: {new.height} new draws in {time.monotonic() - started:.1f}s")
        latest = after.row(0, named=True)
        return {
            "product": meta.key,
            "fetched_at": fetched_at.to_iso8601_string(),
            "fetched_time": fetched_at.format("HH:mm:ss"),
            "seconds": round(time.monotonic() - started, 1),
            "new_count": new.height,
            "new_ids": new["id"].to_list(),
            "last_id": latest["id"],
            "last_date": str(latest["date"]),
        }
    finally:
        _lock.release()
