from dataclasses import dataclass
from pathlib import Path
from threading import Lock

import pendulum
import polars as pl

from vietlott.config.products import data_dir

TZ = "Asia/Ho_Chi_Minh"


@dataclass(frozen=True)
class ProductMeta:
    """Describe how one product's data file is read and analysed."""

    key: str
    label: str
    file: str
    kind: str  # "numbers" (list of ints) or "prizes" (dict of prize -> list of 3-digit strings)
    min_value: int
    max_value: int
    main_size: int  # how many leading numbers of `result` are the main draw (rest are bonus/special)


PRODUCTS: dict[str, ProductMeta] = {
    m.key: m
    for m in [
        ProductMeta("power_655", "Power 6/55", "power655.jsonl", "numbers", 1, 55, 6),
        ProductMeta("power_645", "Mega 6/45", "power645.jsonl", "numbers", 1, 45, 6),
        ProductMeta("power_535", "Power 5/35", "power535.jsonl", "numbers", 1, 35, 5),
        ProductMeta("keno", "Keno", "keno.jsonl", "numbers", 1, 80, 20),
        ProductMeta("bingo18", "Bingo18", "bingo18.jsonl", "numbers", 1, 6, 3),
        ProductMeta("3d", "Max 3D", "3d.jsonl", "prizes", 0, 999, 0),
        ProductMeta("3d_pro", "Max 3D Pro", "3d_pro.jsonl", "prizes", 0, 999, 0),
    ]
}


fetched_times_file = data_dir / "fetched_times.json"


def fetched_times(product: str) -> dict[str, str]:
    """When each draw was first fetched by the on-demand refresh, keyed by draw id."""
    import json

    if not fetched_times_file.exists():
        return {}
    try:
        return json.loads(fetched_times_file.read_text(encoding="utf-8")).get(product, {})
    except ValueError:
        return {}


def get_meta(product: str) -> ProductMeta:
    """Return the metadata of a product or raise ValueError when unknown."""
    if product not in PRODUCTS:
        raise ValueError(f"unknown product {product!r}, expected one of {list(PRODUCTS)}")
    return PRODUCTS[product]


def data_path(meta: ProductMeta) -> Path:
    """Return the NDJSON file of a product."""
    return data_dir / meta.file


_cache: dict[str, tuple[tuple, pl.DataFrame]] = {}
_file_cache: dict[str, tuple[float, pl.DataFrame]] = {}
_lock = Lock()


def load_file(meta: ProductMeta) -> pl.DataFrame:
    """The product's data file as read (no results entered by hand); cached until the file changes."""
    path = data_path(meta)
    mtime = path.stat().st_mtime
    with _lock:
        cached = _file_cache.get(meta.key)
        if cached and cached[0] == mtime:
            return cached[1]
    df = pl.read_ndjson(path, infer_schema_length=None)
    with _lock:
        _file_cache[meta.key] = (mtime, df)
    return df


def load(meta: ProductMeta) -> pl.DataFrame:
    """Load a product's draws sorted newest first, with a flat `numbers` list column.

    Results entered by hand (vietlott.api.manual) are added for draws the data file does not have yet;
    they carry `manual = true`."""
    from vietlott.api import manual

    path = data_path(meta)
    mtime = path.stat().st_mtime
    extra = manual.rows(meta.key)
    sig = (mtime, tuple((r["id"], r["date"], tuple(r["result"])) for r in extra))
    with _lock:
        cached = _cache.get(meta.key)
        if cached and cached[0] == sig:
            return cached[1]

    df = load_file(meta).with_columns(pl.lit(False).alias("manual"))
    if extra:
        known = set(df["id"].cast(pl.String).to_list())
        new = [r for r in extra if r["id"] not in known]
        if new:
            added = pl.DataFrame(
                [{**r, "manual": True} for r in new],
                schema={"date": pl.String, "id": pl.String, "result": pl.List(pl.Int64), "manual": pl.Boolean},
            )
            df = pl.concat([df, added], how="diagonal_relaxed")

    if meta.kind == "numbers":
        df = df.with_columns(pl.col("result").list.head(meta.main_size).alias("numbers"))
    else:
        prize_cols = df.schema["result"].fields
        df = df.with_columns(
            pl.concat_list([pl.col("result").struct.field(f.name) for f in prize_cols])
            .list.eval(pl.element().cast(pl.Int64, strict=False))
            .alias("numbers")
        )

    df = df.with_columns(
        pl.col("date").str.to_date(),
        pl.col("id").cast(pl.String).str.replace("#", "").cast(pl.Int64).alias("id_num"),
    ).sort(["date", "id_num"], descending=True)
    df = _with_draw_time(meta, df)

    with _lock:
        _cache[meta.key] = (sig, df)
    return df


# Vietlott does not publish the time of each draw; it follows a fixed daily schedule (Vietnam time).
FIXED_DRAW_TIME = {"power_655": "18:00:00", "power_645": "18:00:00", "3d": "18:00:00", "3d_pro": "18:00:00"}
TWICE_DAILY = {"power_535": ["13:00:00", "21:00:00"]}
# (first draw in minutes after midnight, minutes between draws, draws per day)
INTRADAY = {"keno": (6 * 60 + 8, 8, 119), "bingo18": (6 * 60 + 6, 6, 159)}


def _with_draw_time(meta: ProductMeta, df: pl.DataFrame) -> pl.DataFrame:
    """Add `draw_time` (HH:MM:SS) from Vietlott's schedule; null when it cannot be derived reliably."""
    key = meta.key
    if key in FIXED_DRAW_TIME:
        return df.with_columns(pl.lit(FIXED_DRAW_TIME[key]).alias("draw_time"))
    if key in TWICE_DAILY:
        slots = TWICE_DAILY[key]
        rank = pl.col("id_num").rank("ordinal").over("date").cast(pl.Int64) - 1
        return df.with_columns(
            pl.when(rank < len(slots))
            .then(rank.replace_strict(list(range(len(slots))), slots, default=None))
            .otherwise(None)
            .alias("draw_time")
        )
    if key not in INTRADAY:
        return df.with_columns(pl.lit(None, dtype=pl.String).alias("draw_time"))

    start, step, per_day = INTRADAY[key]
    days = (
        df.group_by("date")
        .agg(pl.col("id_num").min().alias("day_min"), pl.col("id_num").max().alias("day_max"))
        .sort("date")
        # the first draw of a day follows the last draw of the previous day (robust to a missing first draw)
        .with_columns(pl.col("day_max").shift(1).alias("prev_max"))
        .with_columns(
            pl.when(pl.col("prev_max").is_not_null() & (pl.col("day_min") - pl.col("prev_max") <= per_day))
            .then(pl.col("prev_max") + 1)
            .otherwise(pl.col("day_min"))
            .alias("day_first")
        )
        # a finished day must have exactly per_day draws, otherwise the schedule was different that day
        .with_columns(
            ((pl.col("day_max") - pl.col("day_first") + 1 == per_day) | (pl.col("date") >= pl.lit(today()))).alias(
                "schedule_ok"
            )
        )
        .select("date", "day_first", "schedule_ok")
    )
    idx = pl.col("id_num") - pl.col("day_first")
    minutes = start + idx * step
    return (
        df.join(days, on="date", how="left")
        .with_columns(
            pl.when(pl.col("schedule_ok") & (idx >= 0) & (idx < per_day))
            .then(
                (minutes // 60).cast(pl.String).str.zfill(2) + ":" + (minutes % 60).cast(pl.String).str.zfill(2) + ":00"
            )
            .otherwise(None)
            .alias("draw_time")
        )
        .drop("day_first", "schedule_ok")
        .sort(["date", "id_num"], descending=True)
    )


def today() -> pendulum.Date:
    """Today's date in Vietnam."""
    return pendulum.now(tz=TZ).date()


def now_time() -> str:
    """Current time in Vietnam, ISO 8601 with seconds."""
    return pendulum.now(tz=TZ).to_iso8601_string()


def results(meta: ProductMeta, limit: int, offset: int, date_from: str | None, date_to: str | None) -> dict:
    """Return a page of draws, newest first, optionally filtered by date range."""
    df = load(meta)
    if date_from:
        df = df.filter(pl.col("date") >= pl.lit(date_from).str.to_date())
    if date_to:
        df = df.filter(pl.col("date") <= pl.lit(date_to).str.to_date())
    total = df.height
    page = df.slice(offset, limit).drop("numbers", "id_num").with_columns(pl.col("date").cast(pl.String))
    times = fetched_times(meta.key)
    items = [{**row, "fetched_at": times.get(row["id"])} for row in page.to_dicts()]
    return {"total": total, "limit": limit, "offset": offset, "items": items}


def next_draws(meta: ProductMeta, after_ids: list[int]) -> dict[int, dict | None]:
    """For each numeric id, the first draw that came after it (None if not drawn yet)."""
    df = load(meta).sort("id_num")
    ids = df["id_num"]
    out: dict[int, dict | None] = {}
    for after in after_ids:
        pos = int(ids.search_sorted(after + 1, side="left"))
        if pos >= df.height:
            out[after] = None
            continue
        row = df.row(pos, named=True)
        out[after] = {"id": row["id"], "date": str(row["date"]), "result": row["result"], "numbers": row["numbers"]}
    return out


def _window(df: pl.DataFrame, days: int) -> pl.DataFrame:
    if days <= 0:
        return df
    start = today().subtract(days=days - 1)
    return df.filter(pl.col("date") >= pl.lit(start.to_date_string()).str.to_date())


def frequency(meta: ProductMeta, days: int) -> dict:
    """Count how often each number appeared in the main draw over the last `days` days (0 = all time)."""
    df = _window(load(meta), days)
    counts = df.select(pl.col("numbers").explode().alias("number")).drop_nulls().group_by("number").len("count")
    universe = pl.DataFrame({"number": range(meta.min_value, meta.max_value + 1)}, schema={"number": pl.Int64})
    out = universe.join(counts, on="number", how="left").with_columns(pl.col("count").fill_null(0)).sort("number")
    total = int(out["count"].sum())
    out = out.with_columns((pl.col("count") / max(total, 1) * 100).round(3).alias("pct"))
    return {"days": days, "draws": df.height, "total_numbers": total, "items": out.to_dicts()}


def gaps(meta: ProductMeta) -> dict:
    """For each number: the last draw it appeared in, how many days ago, and how many draws have passed since."""
    df = load(meta).with_row_index("draws_since")
    last = (
        df.select("draws_since", "date", "id", pl.col("numbers").alias("number"))
        .explode("number")
        .drop_nulls("number")
        .sort("draws_since")
        .group_by("number")
        .first()
        .rename({"date": "last_date", "id": "last_id"})
    )
    universe = pl.DataFrame({"number": range(meta.min_value, meta.max_value + 1)}, schema={"number": pl.Int64})
    ref = pl.lit(today().to_date_string()).str.to_date()
    out = (
        universe.join(last, on="number", how="left")
        .with_columns((ref - pl.col("last_date")).dt.total_days().alias("days_since"))
        .with_columns(pl.col("last_date").cast(pl.String))
        .sort("draws_since", descending=True, nulls_last=False)
    )
    return {"as_of": today().to_date_string(), "total_draws": df.height, "items": out.to_dicts()}


def _missing_recent(df: pl.DataFrame, days: int) -> int:
    ids = _window(df, days)["id_num"]
    if ids.len() == 0:
        return 0
    return max(int(ids.max() - ids.min() + 1) - ids.n_unique(), 0)


def summary(meta: ProductMeta) -> dict:
    """Basic statistics and data-quality figures of one product."""
    path = data_path(meta)
    df = load(meta)
    ids = df["id_num"]
    expected = int(ids.max() - ids.min() + 1) if df.height else 0
    unique = ids.n_unique()
    latest = df.row(0, named=True) if df.height else None
    return {
        "key": meta.key,
        "label": meta.label,
        "kind": meta.kind,
        "min_value": meta.min_value,
        "max_value": meta.max_value,
        "records": df.height,
        "draw_days": df["date"].n_unique(),
        "first_date": str(df["date"].min()),
        "last_date": str(df["date"].max()),
        "first_id": df.row(df.height - 1, named=True)["id"] if df.height else None,
        "last_id": latest["id"] if latest else None,
        "missing_ids": max(expected - unique, 0),
        "missing_ids_30d": _missing_recent(df, 30),
        "duplicate_ids": df.height - unique,
        "file_updated_at": _updated_at(path),
    }


def _updated_at(path: Path) -> str | None:
    """When a data file was last written. Deployments such as Vercel reset file times to a fixed old date,
    so fall back to the end of the last scheduled crawl recorded in data/crawl_status.json."""
    mtime = pendulum.from_timestamp(path.stat().st_mtime, tz=TZ)
    if mtime.year >= 2024:
        return mtime.to_iso8601_string()
    import json

    status = data_dir / "crawl_status.json"
    try:
        return json.loads(status.read_text(encoding="utf-8-sig")).get("finished_at")
    except (OSError, ValueError):
        return None
