import json

import click
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from loguru import logger

from vietlott.api import data, suggest
from vietlott.config.products import data_dir

repo_root = data_dir.parent
web_dist = repo_root / "web" / "dist"
crawl_status_file = data_dir / "crawl_status.json"

app = FastAPI(title="Vietlott Data API", version="1.0.0", docs_url="/api/docs", openapi_url="/api/openapi.json")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET"], allow_headers=["*"])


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


@app.get("/api/products/{product}/suggest")
def get_suggest(
    product: str,
    method: str = Query("balanced", description="random | hot | cold | balanced"),
    tickets: int = Query(5, ge=1, le=20),
    size: int | None = Query(None, ge=1, le=10, description="numbers per ticket (Keno: 1-10)"),
    seed: int | None = Query(None, description="fix it to get the same suggestions again"),
) -> dict:
    """Suggested tickets built from past statistics. Draws are random: this does not raise the odds."""
    try:
        return suggest.suggest(_meta(product), method, tickets, size, seed)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.get("/api/products/{product}/backtest")
def get_backtest(
    product: str,
    method: str = Query("balanced"),
    draws: int = Query(200, ge=10, le=2000),
    size: int | None = Query(None, ge=1, le=10),
) -> dict:
    """How a suggestion method would have done on the last `draws` draws, against the random expectation."""
    try:
        return suggest.backtest(_meta(product), method, draws, size)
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
    return {"today": data.today().to_date_string(), "last_crawl": last_crawl, "products": list_products()}


if web_dist.exists():
    app.mount("/assets", StaticFiles(directory=web_dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        """Serve the built Vue app; unknown paths fall back to index.html."""
        file = (web_dist / path).resolve()
        if path and file.is_file() and file.is_relative_to(web_dist.resolve()):
            return FileResponse(file)
        return FileResponse(web_dist / "index.html")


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
