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

## Suggestion history database

The suggestion history (and the per-method win statistics) is stored by the API in a database, so it is
shared by every browser and by the local and Vercel web:

| Where | Database |
|---|---|
| `DATABASE_URL` or `POSTGRES_URL` set (environment or the repo's `.env`) | Postgres |
| local server without it | SQLite file `.data/history.sqlite3` |
| Vercel without it | none: the web keeps the history in the browser, as before |

Set up on Vercel: project → **Storage** → **Create Database** → **Neon (Postgres)** → connect it to the project
(this adds `DATABASE_URL`), then redeploy. To make the local server use the same database, put that
`DATABASE_URL=...` line in `.env` at the repo root (git-ignored). The table is created on first use.

Optional `HISTORY_WRITE_KEY` (Vercel env / `.env`): adding or deleting history then needs this key; the web asks
for it once and keeps it in the browser. Reading stays open.

On first load the web moves the history kept in the browser (older versions) into the database.
"Xuất CSV" only downloads a file; nothing is removed from the history.
"Xoá" deletes for good.

| Endpoint | Content |
|---|---|
| `GET /api/history?product` | entries of the last 7 days, newest first |
| `POST /api/history` | save entries (JSON list; existing ids are skipped) |
| `POST /api/history/exported` | `{"ids": [...]}`: mark as exported |
| `POST /api/history/delete` | `{"ids": [...]}`: delete |
| `DELETE /api/history?product` | delete all (of one product) |
| `GET /api/history/results?product` | stored wins (Power 6/55, Mega 6/45) |

Suggestions are kept 7 days (Vietnam dates, today included: on 11/12 the 04/12 ones are deleted), checked
whenever the history is opened. Before that, every Power 6/55 / Mega 6/45 suggestion that **won** (a ticket
matching >= 3 numbers) is stored for good in the table `suggestion_result`: `draw_id`, `draw_date`,
`draw_numbers`, `bonus` (6/55), `method_label`, `suggested_at`, `tickets`, `best_hits`, `win_tickets` and
`detail` (JSON: the winning tickets with their matched numbers). Suggestions that did not win are not stored.
Deleting a suggestion by hand also deletes its stored win.

```sql
SELECT draw_date, draw_id, product, method_label, draw_numbers, best_hits, win_tickets, tickets
FROM suggestion_result ORDER BY draw_date DESC;
```

## Daily crawl

`bin/crawl_daily.ps1` crawls every product, backfills Keno/Bingo18 gaps, and writes `logs/crawl_<date>.log`
and `logs/crawl_status.json`. `bin/register_tasks.ps1` registers it in Windows Task Scheduler
("Vietlott Daily Crawl", 13:00 and 23:00); add `-Server` to also start the web at logon, `-Remove` to unregister.
Vietlott blocks non-Vietnam IPs, so the machine must be on a Vietnamese network.
