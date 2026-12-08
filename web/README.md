# Vietlott report web + API

Vue 3 + Vite front end, served by the FastAPI app in `src/vietlott/api`.

## Run

```powershell
python -m uv sync --extra dev --extra api --python 3.13   # once
cd web; npm install; npm run build; cd ..                  # after changing the web code
python -m uv run vietlott-api                              # http://localhost:8000
python -m uv run vietlott-api --host 0.0.0.0               # also reachable from the LAN
```

Front-end development with hot reload: keep `vietlott-api` running and run `npm run dev` in `web/`
(http://localhost:5173, `/api` is proxied to port 8000).

## API

Interactive docs: http://localhost:8000/api/docs

| Endpoint | Content |
|---|---|
| `GET /api/status` | data freshness of every product + result of the last scheduled crawl |
| `GET /api/products` | statistics of every product |
| `GET /api/products/{p}/results?limit&offset&date_from&date_to` | draws, newest first |
| `GET /api/products/{p}/frequency?days=90` | how often each number appeared (`days=0`: all time) |
| `GET /api/products/{p}/gaps` | draws / days since each number last appeared |

`{p}`: `power_655`, `power_645`, `power_535`, `keno`, `bingo18`, `3d`, `3d_pro`.

## Daily crawl

`bin/crawl_daily.ps1` crawls every product, backfills Keno/Bingo18 gaps, and writes `logs/crawl_<date>.log`
and `logs/crawl_status.json`. `bin/register_tasks.ps1` registers it in Windows Task Scheduler
("Vietlott Daily Crawl", 13:00 and 23:00); add `-Server` to also start the web at logon, `-Remove` to unregister.
Vietlott blocks non-Vietnam IPs, so the machine must be on a Vietnamese network.
