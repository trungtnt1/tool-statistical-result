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

## Database: accounts, suggestion history, results entered by hand

The API keeps accounts, each account's suggestion history and results entered by hand in a database:

| Where | Database |
|---|---|
| `DATABASE_URL` or `POSTGRES_URL` set (environment or the repo's `.env`) | Postgres |
| local server without it | SQLite file `.data/history.sqlite3` |
| Vercel without it | none: the web keeps the history in the browser |

Set up on Vercel: project → **Storage** → **Create Database** → **Neon (Postgres)** → connect it to the project
(this adds `DATABASE_URL`), then redeploy. To make the local server use the same database, put that
`DATABASE_URL=...` line in `.env` at the repo root (git-ignored). Tables are created (and older ones upgraded)
on first use.

### Accounts

Register / log in from the top right of the web. Passwords are stored as scrypt hashes; the browser keeps only
the session token (30 days), never the username or password. Logged out, suggestions stay in the browser and
move into the account at the next login.

Admin accounts are listed in `ADMIN_USERNAMES` (env / `.env`, comma separated, default `trungtnt`). When an admin
account registers it gets every suggestion saved before accounts existed; an admin can also delete any result
entered by hand. No password is kept in the code: the admin registers on the web like anyone else.

| Endpoint | Content |
|---|---|
| `POST /api/auth/register`, `POST /api/auth/login` | `{"username", "password"}` → `{"token", "user"}` |
| `GET /api/auth/me`, `POST /api/auth/logout` | with `Authorization: Bearer <token>` |

### Suggestion history (per account, `Authorization` required)

"Xuất CSV" only downloads a file; "Xoá" deletes for good.

| Endpoint | Content |
|---|---|
| `GET /api/history?product` | the account's entries of the last 7 days, newest first |
| `POST /api/history` | save entries (JSON list; existing ids are skipped) |
| `POST /api/history/delete` | `{"ids": [...]}`: delete |
| `DELETE /api/history?product` | delete all (of one product) |
| `GET /api/history/results?product` | the account's stored wins (Power 6/55, Mega 6/45) |

Suggestions are kept 7 days (Vietnam dates, today included: on 11/12 the 04/12 ones are deleted), checked
whenever the history is opened. Before that, every Power 6/55 / Mega 6/45 suggestion that **won** (a ticket
matching >= 3 numbers) is stored for good in the table `suggestion_result` (with its `user_id`): `draw_id`,
`draw_date`, `draw_numbers`, `bonus` (6/55), `method_label`, `suggested_at`, `tickets`, `best_hits`,
`win_tickets` and `detail` (JSON: the winning tickets with their matched numbers). Suggestions that did not win
are not stored. Deleting a suggestion by hand also deletes its stored win.

```sql
SELECT u.username, r.draw_date, r.draw_id, r.product, r.method_label, r.draw_numbers, r.best_hits
FROM suggestion_result r LEFT JOIN app_user u ON u.id = r.user_id ORDER BY r.draw_date DESC;
```

### Results entered by hand, tickets picked by hand

"✍ Nhập kết quả" (Power 6/55, Mega 6/45, Power 5/35; logged in) stores a draw in the table `manual_result`.
It is merged into that product's data right away (results, statistics, suggestions, comparing saved
suggestions; shown with a "nhập tay" tag) until the crawler has the same draw, whose official result then wins.
Entering the same draw again corrects it.

"Tự chọn" in the suggestion panel lets you pick the numbers of each ticket yourself; they are saved to the
history (method `manual`) and compared like any suggestion.

| Endpoint | Content |
|---|---|
| `POST /api/products/{p}/manual-results` | `{"draw_id", "date", "numbers", "extra"}` (`extra`: 6/55 bonus, 5/35 special) |
| `DELETE /api/products/{p}/manual-results/{draw_id}` | by the account that entered it, or an admin |
| `POST /api/products/{p}/pick` | `{"tickets": [{"numbers": [...], "special": n}]}` → same shape as `/suggest` |

## Daily crawl

`bin/crawl_daily.ps1` crawls every product, backfills Keno/Bingo18 gaps, and writes `logs/crawl_<date>.log`
and `logs/crawl_status.json`. `bin/register_tasks.ps1` registers it in Windows Task Scheduler
("Vietlott Daily Crawl", 13:00 and 23:00); add `-Server` to also start the web at logon, `-Remove` to unregister.
Vietlott blocks non-Vietnam IPs, so the machine must be on a Vietnamese network.
