import json
from collections.abc import Iterator
from contextlib import contextmanager

import click
from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from loguru import logger
from pydantic import BaseModel, Field

from vietlott.api import accounts, data, history, manual, refresh, suggest
from vietlott.config.products import data_dir

repo_root = data_dir.parent
web_dist = repo_root / "web" / "dist"
crawl_status_file = data_dir / "crawl_status.json"
MAX_HISTORY_BATCH = 1000

app = FastAPI(title="Vietlott Data API", version="1.0.0", docs_url="/api/docs", openapi_url="/api/openapi.json")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "POST", "DELETE"], allow_headers=["*"])


def _meta(product: str) -> data.ProductMeta:
    try:
        return data.get_meta(product)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@app.get("/api/products")
def list_products() -> list[dict]:
    """All products with their basic statistics."""
    return [data.summary(m) for m in data.PRODUCTS.values()]


@app.get("/api/products/{product}")
def get_product(product: str) -> dict:
    """Basic statistics of one product."""
    return data.summary(_meta(product))


@app.get("/api/products/{product}/results")
def get_results(
    product: str,
    limit: int = Query(20, ge=1, le=500),
    offset: int = Query(0, ge=0),
    date_from: str | None = Query(None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    date_to: str | None = Query(None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
) -> dict:
    """Draw results, newest first."""
    return data.results(_meta(product), limit, offset, date_from, date_to)


@app.get("/api/products/{product}/frequency")
def get_frequency(product: str, days: int = Query(0, ge=0, description="last N days, 0 = all time")) -> dict:
    """How often each number appeared."""
    return data.frequency(_meta(product), days)


@app.get("/api/products/{product}/gaps")
def get_gaps(product: str) -> dict:
    """Days since each number last appeared."""
    return data.gaps(_meta(product))


def _int_list(text: str) -> list[int]:
    try:
        return [int(x) for x in text.replace(" ", ",").split(",") if x.strip()]
    except ValueError as e:
        raise ValueError(f"expected comma separated numbers, got {text!r}") from e


@app.get("/api/products/{product}/next-draws")
def get_next_draws(product: str, after: str = Query(..., description="comma separated numeric draw ids")) -> dict:
    """The first draw after each given id: used to compare saved suggestions with the real result."""
    try:
        ids = _int_list(after)[:200]
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {str(k): v for k, v in data.next_draws(_meta(product), ids).items()}


@app.get("/api/products/{product}/suggest")
def get_suggest(
    product: str,
    method: str = Query("balanced", description="random | hot | cold | balanced"),
    tickets: int = Query(5, ge=1, le=20),
    size: int | None = Query(None, ge=1, le=10, description="numbers per ticket (Keno: 1-10)"),
    seed: int | None = Query(None, description="fix it to get the same suggestions again"),
    window: int | None = Query(None, description="past draws used for hot/cold statistics"),
    include: str = Query("", description="comma separated numbers put on every ticket"),
    exclude: str = Query("", description="comma separated numbers never picked"),
) -> dict:
    """Suggested tickets built from past statistics. Draws are random: this does not raise the odds."""
    try:
        return suggest.suggest(
            _meta(product), method, tickets, size, seed, window, _int_list(include), _int_list(exclude)
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.get("/api/products/{product}/backtest")
def get_backtest(
    product: str,
    method: str = Query("balanced"),
    draws: int = Query(200, ge=10, le=2000),
    size: int | None = Query(None, ge=1, le=10),
    window: int | None = Query(None),
) -> dict:
    """How a suggestion method would have done on the last `draws` draws, against the random expectation."""
    try:
        return suggest.backtest(_meta(product), method, draws, size, window)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.get("/api/status")
def get_status() -> dict:
    """Data freshness per product and the outcome of the last scheduled crawl."""
    last_crawl = None
    if crawl_status_file.exists():
        try:
            last_crawl = json.loads(crawl_status_file.read_text(encoding="utf-8-sig"))
        except ValueError:
            logger.warning(f"cannot parse {crawl_status_file}")
    can, reason = refresh.can_refresh()
    return {
        "today": data.today().to_date_string(),
        "now": data.now_time(),
        "can_refresh": can,
        "refresh_note": reason,
        "last_crawl": last_crawl,
        "products": list_products(),
    }


@app.post("/api/products/{product}/refresh")
def post_refresh(product: str) -> dict:
    """Fetch the latest results of a product from vietlott.vn right now."""
    meta = _meta(product)
    try:
        return refresh.refresh(meta)
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except RuntimeError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except Exception as e:  # network errors, Vietlott blocking, parse errors
        logger.exception(f"refresh {product} failed")
        raise HTTPException(status_code=502, detail=f"Không lấy được kết quả từ Vietlott: {e}") from e


# ---- accounts ----


class Credentials(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=200)


@contextmanager
def _db_errors() -> Iterator[None]:
    try:
        yield
    except history.Unavailable as e:
        raise HTTPException(status_code=503, detail=str(e)) from e
    except accounts.AuthError as e:
        raise HTTPException(status_code=401, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:  # database down, wrong DATABASE_URL, ...
        logger.exception("database error")
        raise HTTPException(status_code=502, detail=f"Lỗi database: {e}") from e


_history_errors = _db_errors  # older name


def _token(authorization: str | None) -> str | None:
    scheme, _, token = (authorization or "").partition(" ")
    return token.strip() if scheme.lower() == "bearer" and token.strip() else None


def _user(authorization: str | None) -> dict:
    """The logged-in account (header `Authorization: Bearer <token>`), or 401."""
    with _db_errors():
        user = accounts.user_for(_token(authorization))
    if not user:
        raise HTTPException(status_code=401, detail="Cần đăng nhập.")
    return user


@app.post("/api/auth/register")
def post_register(body: Credentials) -> dict:
    """Create an account; returns a session token for the `Authorization: Bearer` header."""
    with _db_errors():
        return accounts.register(body.username, body.password)


@app.post("/api/auth/login")
def post_login(body: Credentials) -> dict:
    """Log in; returns a session token for the `Authorization: Bearer` header."""
    with _db_errors():
        return accounts.login(body.username, body.password)


@app.post("/api/auth/logout")
def post_logout(authorization: str | None = Header(None)) -> dict:
    if token := _token(authorization):
        with _db_errors():
            accounts.logout(token)
    return {"ok": True}


@app.get("/api/auth/me")
def get_me(authorization: str | None = Header(None)) -> dict:
    """The logged-in account."""
    return {"user": _user(authorization)}


# ---- the logged-in account's suggestion history ----


class HistoryIds(BaseModel):
    ids: list[str] = Field(default_factory=list, max_length=MAX_HISTORY_BATCH)


def _sync_results() -> None:
    """Store winning Power 6/55 / Mega 6/45 suggestions, then delete old suggestions; never fails the request."""
    try:
        if added := history.sync_results():
            logger.info(f"stored {added} winning suggestion(s)")
        if purged := history.purge_old():
            logger.info(f"deleted {purged} suggestion(s) older than {history.KEEP_DAYS} days")
    except history.Unavailable:
        raise
    except Exception:
        logger.exception("could not store suggestion results")


@app.get("/api/history")
def get_history(product: str | None = None, authorization: str | None = Header(None)) -> dict:
    """The account's suggestions of the last KEEP_DAYS days, newest first."""
    user = _user(authorization)
    with _db_errors():
        _sync_results()
        return {**history.info(), "user": user, "entries": history.list_entries(user["id"], product)}


@app.get("/api/history/results")
def get_history_results(product: str | None = None, authorization: str | None = Header(None)) -> dict:
    """The account's stored wins (Power 6/55, Mega 6/45): draw, date, method and tickets matching >= 3 numbers."""
    user = _user(authorization)
    with _db_errors():
        _sync_results()
        return {"win_hits": history.WIN_HITS, "results": history.list_results(user["id"], product)}


@app.post("/api/history")
def post_history(entries: list[dict], authorization: str | None = Header(None)) -> dict:
    """Save suggestions to the account (an id that already exists is skipped, so re-uploading is safe)."""
    user = _user(authorization)
    if len(entries) > MAX_HISTORY_BATCH:
        raise HTTPException(status_code=400, detail=f"at most {MAX_HISTORY_BATCH} entries per request")
    with _db_errors():
        return {"added": history.add_entries(user["id"], entries)}


@app.post("/api/history/delete")
def post_history_delete(body: HistoryIds, authorization: str | None = Header(None)) -> dict:
    """Delete some of the account's suggestions for good."""
    user = _user(authorization)
    with _db_errors():
        return {"deleted": history.delete_entries(user["id"], body.ids)}


@app.delete("/api/history")
def delete_history(product: str | None = None, authorization: str | None = Header(None)) -> dict:
    """Delete all the account's suggestions (of one product, when given)."""
    user = _user(authorization)
    with _db_errors():
        return {"deleted": history.clear(user["id"], product)}


# ---- results entered by hand, tickets picked by hand ----


class ManualResult(BaseModel):
    draw_id: str = Field(max_length=12)
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    numbers: list[int] = Field(max_length=10)
    extra: int | None = Field(None, description="Power 6/55: bonus number; Power 5/35: special number")


@app.post("/api/products/{product}/manual-results")
def post_manual_result(product: str, body: ManualResult, authorization: str | None = Header(None)) -> dict:
    """Enter a draw result by hand (Power 6/55, Mega 6/45, Power 5/35) until the crawler has it."""
    _meta(product)
    user = _user(authorization)
    with _db_errors():
        return manual.add(user["id"], product, body.draw_id, body.date, body.numbers, body.extra)


@app.delete("/api/products/{product}/manual-results/{draw_id}")
def delete_manual_result(product: str, draw_id: str, authorization: str | None = Header(None)) -> dict:
    """Delete a result entered by hand (by the account that entered it, or an admin)."""
    _meta(product)
    user = _user(authorization)
    with _db_errors():
        deleted = manual.delete(user, product, draw_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Không có kết quả nhập tay này, hoặc không phải bạn nhập.")
    return {"deleted": deleted}


class PickedTicket(BaseModel):
    numbers: list[int] = Field(max_length=10)
    special: int | None = None


class Picks(BaseModel):
    tickets: list[PickedTicket] = Field(max_length=20)


@app.post("/api/products/{product}/pick")
def post_pick(product: str, body: Picks) -> dict:
    """Tickets chosen by hand, checked and returned in the same shape as /suggest (method "manual")."""
    try:
        return suggest.pick(_meta(product), [t.model_dump() for t in body.tickets])
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


if web_dist.exists():
    app.mount("/assets", StaticFiles(directory=web_dist / "assets"), name="assets")

    # index.html names the hashed asset files of the current build: never let a browser keep an old copy,
    # or after a new deploy it asks for assets that no longer exist and the page stays blank
    NO_CACHE = {"Cache-Control": "no-cache, no-store, must-revalidate"}

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        """Serve the built Vue app; unknown paths fall back to index.html."""
        file = (web_dist / path).resolve()
        if path and file.is_file() and file.is_relative_to(web_dist.resolve()) and file.name != "index.html":
            return FileResponse(file)
        return FileResponse(web_dist / "index.html", headers=NO_CACHE)


@click.command()
@click.option("--host", default="127.0.0.1", help="0.0.0.0 to allow other machines on the LAN")
@click.option("--port", default=8000, type=int)
@click.option("--reload", is_flag=True, help="auto reload on code change (development)")
def serve(host: str, port: int, reload: bool) -> None:
    """Run the API (and the built web app, if web/dist exists)."""
    import uvicorn

    if not web_dist.exists():
        logger.warning(f"{web_dist} not found: only the API is served. Build it with `npm run build` in web/")
    uvicorn.run("vietlott.api.app:app", host=host, port=port, reload=reload)


if __name__ == "__main__":
    serve()
