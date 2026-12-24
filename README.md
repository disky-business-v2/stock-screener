# Indian Stock Screener

A personal stock research app for Indian equities (NSE and BSE): screen stocks on fundamentals,
read financial statements, view long-term price charts and keep watchlists.

**Status:** All 10 phases complete — FastAPI backend (SQLite/PostgreSQL-ready, yfinance +
fixture ingestion, price/financial analytics, screener, company fundamentals, watchlists)
and React frontend (stock screener, interactive price & volume charts, company statements &
metrics, watchlists, and GitHub Actions CI).
See [docs/architecture.md](docs/architecture.md) for the design and the phase plan.

## Stack

- Backend: Python 3.11+, FastAPI, SQLAlchemy, Alembic, Pandas, yfinance
- Database: SQLite (development), PostgreSQL-ready
- Frontend: Node.js 20.19+ (22+ recommended), Vite, React, TypeScript, Tailwind CSS; Recharts in a later phase

No Docker is required.

## Repository layout

```
backend/    FastAPI app (app/), Alembic migrations (migrations/) and tests (tests/)
frontend/   React app (src/) with tests next to the code (*.test.tsx)
docs/       architecture and, later, calculation methodology
```

## Backend: getting started (Windows, Git Bash or PowerShell)

```bash
cd backend
py -m venv .venv                      # or: python3 -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev]"   # macOS/Linux: .venv/bin/python
cp .env.example .env                  # optional; defaults work without it
.venv/Scripts/python -m alembic upgrade head      # create or update the database
.venv/Scripts/python -m uvicorn app.main:app --reload
```

Then open http://localhost:8000/api/v1/health or the interactive docs at http://localhost:8000/docs.
The health check also reports whether the database is reachable.

### Loading market data

Ingestion is an explicit command; the API never calls Yahoo itself. From `backend/`:

```bash
.venv/Scripts/python -m app.ingestion add NSE:RELIANCE NSE:TCS   # or: add --file my-stocks.txt
.venv/Scripts/python -m app.ingestion prices                     # first run: full history
.venv/Scripts/python -m app.ingestion prices                     # later runs: only new days
.venv/Scripts/python -m app.ingestion statements                 # financial statements & metrics
.venv/Scripts/python -m app.ingestion recompute                  # recompute metrics offline
.venv/Scripts/python -m app.ingestion status                     # coverage and recent runs
```

- A bare symbol means NSE. Prefer NSE: Yahoo's BSE history is sometimes much shorter (it has
  only a few weeks for `BSE:RELIANCE`). For BSE use the trading symbol, e.g. `BSE:RELIANCE`.
- A listing file has one listing per line; `#` starts a comment.
- `prices --full` re-downloads everything; `prices NSE:TCS` updates just one stock.
- A new split or dividend automatically triggers a full re-download of that stock, because
  Yahoo's adjusted prices change for its whole history.
- `prices` exits with code 1 if any stock failed, so it can be scheduled (e.g. Windows Task
  Scheduler after market close). Temporary errors are retried automatically.

### Prices API

Once listings are ingested, query them via the FastAPI server (or `/docs`):

- `GET /api/v1/listings/search?q=rel` — search active listings by symbol prefix or company name
- `GET /api/v1/listings/{exchange}/{symbol}/prices?period=1Y&interval=daily` — daily, `weekly` (`W-FRI`) or `monthly` (`ME`) OHLCV bars with `coverage` and `range` (`truncated` flag) metadata; supports `MAX`, `10Y`, `5Y`, `3Y`, `1Y`, `6M`, `3M`, `1M`, `1W` or `start`/`end` (`period=custom`)
- `GET /api/v1/listings/{exchange}/{symbol}/technicals?period=1Y&interval=daily&price_basis=adj_close` — long-term technical indicators (SMA/EMA 20/50/100/200, Bollinger Bands, Supertrend, Daily & Weekly RSI, MACD, ADX, ATR, OBV, CMF, 52W/ATH drawdown, trailing returns & volatility) with warm-up history computed before slicing to the requested window
- `GET /api/v1/listings/{exchange}/{symbol}/corporate-actions` — stored splits and dividends
- `GET /api/v1/companies/{company_id}` — company profile, listings with latest close and latest key metrics
- `GET /api/v1/companies/{company_id}/statements` — raw annual/quarterly statements (`income`, `balance_sheet`, `cash_flow`)
- `GET /api/v1/companies/{company_id}/metrics` — derived annual, quarterly and TTM metrics with `missing_reason`
- `GET /api/v1/screener/metrics` — catalog of screenable metrics and formats
- `POST /api/v1/screener/query` — multi-filter stock screen with sorting and pagination
- `GET /api/v1/watchlists`, `POST /api/v1/watchlists` — list and create named watchlists
- `GET`, `PATCH`, `DELETE /api/v1/watchlists/{watchlist_id}` — inspect (with latest close, daily change and key metrics), rename or delete a watchlist
- `POST /api/v1/watchlists/{watchlist_id}/items`, `DELETE /api/v1/watchlists/{watchlist_id}/items/{listing_id}` — add (by `listing_id` or `exchange` + `symbol`) or remove a listing

### Database and migrations

The default database is a SQLite file at `backend/data/screener.db` (gitignored). Set
`DATABASE_URL` to use another file or PostgreSQL. Run Alembic from `backend/`:

```bash
.venv/Scripts/python -m alembic upgrade head                            # apply migrations
.venv/Scripts/python -m alembic revision --autogenerate -m "describe"   # after changing models
.venv/Scripts/python -m alembic downgrade -1                            # undo the last migration
```

Review every autogenerated migration before committing it. A test fails if the models and the
migrations disagree.

Tip: OneDrive can interfere with an open SQLite file. If you see "database is locked" errors,
point `DATABASE_URL` at a folder outside OneDrive, e.g. `sqlite:///C:/stock-data/screener.db`.

### Tests and lint

```bash
cd backend
.venv/Scripts/python -m pytest                  # offline; never calls Yahoo
.venv/Scripts/python -m pytest -m network       # optional live checks against Yahoo Finance
.venv/Scripts/python -m ruff check .
.venv/Scripts/python -m ruff format --check .
```

## Frontend: getting started

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173
```

Start the backend too: the dev server proxies `/api` requests to `http://localhost:8000`, so the
browser needs no CORS setup. The header's status dot shows whether the backend is reachable.

### Tests, lint and build

```bash
cd frontend
npm test               # Vitest + React Testing Library (no network; fetch is stubbed)
npm run lint           # ESLint
npm run format:check   # Prettier (npm run format to fix)
npm run build          # type-check and production build into dist/
```

## Configuration

All settings come from environment variables (or `backend/.env`). See
[backend/.env.example](backend/.env.example). The real `.env` is gitignored; API keys must never be
committed.

| Variable | Default | Purpose |
|---|---|---|
| `APP_ENV` | `development` | `development`, `test` or `production` |
| `LOG_LEVEL` | `INFO` | Python logging level |
| `DATABASE_URL` | `sqlite:///./data/screener.db` | SQLAlchemy database URL |
| `CORS_ORIGINS` | `http://localhost:5173` | Comma-separated origins allowed to call the API |
| `MARKET_DATA_PROVIDER` | `yfinance` | `yfinance`, or `fixture` for offline development |
| `FIXTURE_DATA_DIR` | (none) | Folder of `<EXCHANGE>_<SYMBOL>.json` files for the fixture provider |
| `INGEST_REQUEST_DELAY_SECONDS` | `0.5` | Pause between stocks during ingestion |
| `INGEST_MAX_ATTEMPTS` | `3` | Attempts per stock for temporary errors (network, rate limits) |
| `INGEST_RETRY_BACKOFF_SECONDS` | `2.0` | First retry wait; doubles on each further retry |
| `PRICE_OVERLAP_DAYS` | `7` | Calendar days before the last stored bar that an update re-reads |

The frontend reads optional overrides from `frontend/.env.local` (see
[frontend/.env.example](frontend/.env.example)). Only `VITE_*` variables reach the browser, so never put secrets there.

| Variable | Default | Purpose |
|---|---|---|
| `VITE_API_BASE_URL` | `/api/v1` | Base URL the browser uses for API calls |
| `API_PROXY_TARGET` | `http://localhost:8000` | Backend the dev server proxies `/api` to |

## Data sources

Market data comes from [yfinance](https://github.com/ranaroussi/yfinance), an unofficial Yahoo
Finance client, behind a provider abstraction so other sources can be added. NSE symbols map to
`SYMBOL.NS` and BSE symbols to `SYMBOL.BO`; use BSE trading symbols (`BSE:RELIANCE`), not numeric scrip codes, which Yahoo does not recognise. Yahoo's `Close` is already split-adjusted and its
`Adj Close` is also dividend-adjusted. ISINs are often unavailable and are then left empty. It is intended for
personal research; coverage of Indian fundamentals can be incomplete, and missing values are shown
as missing, never as zero.
