# ScreenerTA — Indian Stock Screener & Technical Analyser

An equity research platform for **Indian stocks (NSE and BSE)** combining fundamental stock screening, custom watchlists, financial statement analysis, and multi-timeframe technical analysis in a single workspace.

> **Live Demo:** **[stock-screener-dun-seven.vercel.app/stocks](https://stock-screener-dun-seven.vercel.app/stocks)**
> *(Hosted on Vercel, backed by FastAPI on Render and Serverless PostgreSQL on Neon. Note: initial page loads may take ~30s if the free-tier Render instance is waking from sleep.)*

---

## What It Offers

### 1. Fundamental Stock Screener
Filter and rank NSE and BSE equities across valuation, profitability, growth, and leverage metrics:
- **Multi-criteria filtering** across TTM, Annual, and Quarterly periods (e.g., `P/E <= 14`, `ROCE >= 15%`, `ROE`, `P/B`, Market Cap) with instant filter chips.
- **Sector, exchange, and symbol search** to narrow down your universe quickly.
- **Customizable columns & sorting** so you can compare the metrics that matter most to your strategy.
- **One-click actions** on every row to jump straight into a stock's **Chart / Technical Analyser** or add it to a **Screener**.

![Fundamental Stock Screener](docs/images/stock-screener.png)

### 2. Technical Analyser & Interactive Charts
Analyze price action, trend regimes, and momentum across **Daily, Weekly, and Monthly** intervals (`1W` to `MAX` or custom date ranges):
- **Regime & Summary Cards**: At-a-glance readouts for Trend Regime (50/200 Golden/Death Cross, Supertrend, ADX), Momentum & Returns (Daily/Weekly RSI, MACD Histogram, 1Y/3Y CAGR), 52-Week Range & ATH Drawdown, and Volume & Volatility (OBV Trend, CMF, ATR, Annualized Volatility).
- **Price Overlays**: Toggle `50 DMA`, `200 DMA`, `Bollinger Bands (20, 2)`, and `Supertrend (10, 3)` directly on the chart.
- **Sub-chart Indicators**: Inspect **Volume & 20 SMA**, **RSI (14)**, **MACD (12, 26, 9)**, **ADX**, and **Drawdown** with warm-up history computed before slicing to your selected window.
- **Moving Averages Table**: Compare `20 / 50 / 100 / 200 SMA` and `20 / 50 / 200 EMA` values, distance from price, slope direction, and bullish/bearish signals.

![Technical Analyser](docs/images/technical-analyser.jpg)

### 3. Custom Screeners & Watchlists
- Save curated lists of stocks as named **Screeners / Watchlists**.
- Track latest close prices, daily changes, and key fundamental ratios in one view.
- Add or remove stocks directly from the screener table or via the API.

### 4. Company Fundamentals & Corporate Actions
- Inspect company profiles and multi-exchange listings (`NSE` / `BSE`).
- Read annual and quarterly **Income Statements**, **Balance Sheets**, and **Cash Flow** statements.
- Review derived TTM, annual, and quarterly metrics (with explicit missing-value handling rather than silent zeros) alongside stored splits and dividends.

---

## Tech Stack

- **Backend:** Python 3.11+, FastAPI, SQLAlchemy 2, Alembic, Pandas, `yfinance`
- **Database:** PostgreSQL ([Neon](https://neon.com/) in production via `psycopg` v3) or SQLite (local development)
- **Frontend:** Node.js 20.19+ (22+ recommended), React, TypeScript, Vite, Tailwind CSS, Recharts
- **Deployment:** Vercel (frontend + `/api/*` rewrite proxy) · Render (FastAPI web service) · Neon (managed Postgres)

No Docker is required.

## Repository Layout

```text
backend/      FastAPI app (app/), Alembic migrations (migrations/), and tests (tests/)
frontend/     React app (src/), Vercel proxy config (vercel.json), and component tests
docs/         Architecture notes, calculation methodology, and screenshots
render.yaml   Render Blueprint for deploying the FastAPI backend
```

---

## Getting Started

### 1. Backend Setup (Windows, Git Bash, or PowerShell)

```bash
cd backend
py -m venv .venv                                 # or: python3 -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev]"   # macOS/Linux: .venv/bin/python
cp .env.example .env                              # optional; defaults work without it
.venv/Scripts/python -m alembic upgrade head      # create or update the database
.venv/Scripts/python -m uvicorn app.main:app --reload
```

Once running, open `http://localhost:8000/api/v1/health` or the interactive API docs at `http://localhost:8000/docs`.

### 2. Load Market Data

Data ingestion is an explicit CLI step—the API never fetches from Yahoo Finance during requests. Run from `backend/`:

```bash
.venv/Scripts/python -m app.ingestion sync-nse                   # bulk-load all NSE EQ listings
.venv/Scripts/python -m app.ingestion snapshots --top            # fast parallel KPIs + prices for top large-caps
.venv/Scripts/python -m app.ingestion add NSE:RELIANCE NSE:TCS   # or: add --file my-stocks.txt
.venv/Scripts/python -m app.ingestion prices                     # first run: full history
.venv/Scripts/python -m app.ingestion prices                     # later runs: incremental updates
.venv/Scripts/python -m app.ingestion statements                 # financial statements & metrics
.venv/Scripts/python -m app.ingestion recompute                  # recompute metrics offline
.venv/Scripts/python -m app.ingestion status                     # coverage and recent runs
```

**Notes on ingestion:**
- Bare symbols default to NSE. Prefer `NSE` where possible, as Yahoo Finance's BSE history can be shorter. For BSE, use the trading symbol (e.g., `BSE:RELIANCE`), not numeric scrip codes.
- Listing files support one symbol per line; `#` starts a comment.
- Use `prices --full` to re-download full history, or `prices NSE:TCS` to update a single stock.
- New splits or dividends automatically trigger a full price re-download for that stock so adjusted prices remain consistent.
- `prices` exits with code `1` if any stock fails, making it easy to schedule (e.g., via Windows Task Scheduler after market close).

### 3. Frontend Setup

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173
```

Keep the backend running alongside the frontend: the Vite dev server proxies `/api` requests to `http://localhost:8000`, and the header status indicator shows live backend connectivity.

---

## API Overview

Once listings are ingested, you can query the FastAPI backend directly or via `/docs`:

- `GET /api/v1/listings/search?q=rel` — search active listings by symbol prefix or company name
- `GET /api/v1/listings/{exchange}/{symbol}/prices?period=1Y&interval=daily` — `daily`, `weekly` (`W-FRI`), or `monthly` (`ME`) OHLCV bars (`MAX`, `10Y`, `5Y`, `3Y`, `1Y`, `6M`, `3M`, `1M`, `1W`, or `period=custom` with `start`/`end`)
- `GET /api/v1/listings/{exchange}/{symbol}/technicals?period=1Y&interval=daily&price_basis=adj_close` — technical indicators (SMA/EMA 20/50/100/200, Bollinger Bands, Supertrend, Daily & Weekly RSI, MACD, ADX, ATR, OBV, CMF, 52W/ATH drawdown, trailing returns & volatility)
- `GET /api/v1/listings/{exchange}/{symbol}/corporate-actions` — stored splits and dividends
- `GET /api/v1/companies/{company_id}` — company profile, listings, latest close, and key metrics
- `GET /api/v1/companies/{company_id}/statements` — annual and quarterly `income`, `balance_sheet`, and `cash_flow` statements
- `GET /api/v1/companies/{company_id}/metrics` — derived annual, quarterly, and TTM metrics
- `GET /api/v1/screener/metrics` — catalog of screenable metrics and formats
- `POST /api/v1/screener/query` — multi-filter stock screen with sorting and pagination
- `GET /api/v1/watchlists`, `POST /api/v1/watchlists` — list and create named screeners/watchlists
- `GET`, `PATCH`, `DELETE /api/v1/watchlists/{watchlist_id}` — inspect, rename, or delete a watchlist
- `POST /api/v1/watchlists/{watchlist_id}/items`, `DELETE /api/v1/watchlists/{watchlist_id}/items/{listing_id}` — add or remove a listing

---

## Database, Tests & Linting

### Database & Migrations
The default SQLite database lives at `backend/data/screener.db` (gitignored). Set `DATABASE_URL` to use another path or PostgreSQL.

```bash
cd backend
.venv/Scripts/python -m alembic upgrade head
.venv/Scripts/python -m alembic revision --autogenerate -m "describe"
.venv/Scripts/python -m alembic downgrade -1
```

> **Windows / OneDrive tip:** OneDrive syncing can lock an open SQLite file. If you encounter `"database is locked"` errors, point `DATABASE_URL` outside OneDrive (e.g., `sqlite:///C:/stock-data/screener.db`).

### Backend Checks
```bash
cd backend
.venv/Scripts/python -m pytest                  # offline test suite
.venv/Scripts/python -m pytest -m network       # optional live Yahoo Finance checks
.venv/Scripts/python -m ruff check .
.venv/Scripts/python -m ruff format --check .
```

### Frontend Checks
```bash
cd frontend
npm test               # Vitest + React Testing Library
npm run lint           # ESLint
npm run format:check   # Prettier (npm run format to fix)
npm run build          # type-check and production build into dist/
```

---

## Configuration

Backend settings are configured via environment variables or `backend/.env` (see [backend/.env.example](backend/.env.example)):

| Variable | Default | Purpose |
|---|---|---|
| `APP_ENV` | `development` | `development`, `test`, or `production` |
| `LOG_LEVEL` | `INFO` | Python logging level |
| `DATABASE_URL` | `sqlite:///./data/screener.db` | SQLAlchemy database URL |
| `CORS_ORIGINS` | `http://localhost:5173` | Comma-separated allowed origins |
| `MARKET_DATA_PROVIDER` | `yfinance` | `yfinance`, or `fixture` for offline development |
| `FIXTURE_DATA_DIR` | (none) | Folder of `<EXCHANGE>_<SYMBOL>.json` fixture files |
| `INGEST_REQUEST_DELAY_SECONDS` | `0.5` | Pause between stocks during ingestion |
| `INGEST_MAX_ATTEMPTS` | `3` | Retry attempts per stock for temporary errors |
| `INGEST_RETRY_BACKOFF_SECONDS` | `2.0` | Initial retry delay (doubles per retry) |
| `PRICE_OVERLAP_DAYS` | `7` | Calendar days re-read before the last stored bar |

Frontend overrides live in `frontend/.env.local` (see [frontend/.env.example](frontend/.env.example)):

| Variable | Default | Purpose |
|---|---|---|
| `VITE_API_BASE_URL` | `/api/v1` | Base URL for API calls |
| `API_PROXY_TARGET` | `http://localhost:8000` | Backend target for the Vite dev proxy |

---

## Deployment (Neon + Render + Vercel)

- **Database (Neon):** Create a Neon PostgreSQL project and copy its `DATABASE_URL`. `create_db_engine` automatically maps `postgresql://` and `postgres://` URLs to `postgresql+psycopg://` (`psycopg` v3).
- **Backend (Render):** Use [render.yaml](render.yaml) (or configure Root Directory `backend`, Build Command `pip install .`, Start Command `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT`). Set `DATABASE_URL`, `APP_ENV=production`, and `CORS_ORIGINS`. When `APP_ENV=production` and `listings` is empty, the server seeds the NSE universe and top large-cap snapshots in a background thread on startup.
- **Frontend (Vercel):** Set Root Directory to `frontend` and point [frontend/vercel.json](frontend/vercel.json) `/api/:path*` rewrites to your Render backend URL.

---

## Data Sources

Market data is fetched via [yfinance](https://github.com/ranaroussi/yfinance) behind a provider abstraction:
- NSE symbols map to `SYMBOL.NS` and BSE symbols to `SYMBOL.BO`.
- `Close` is split-adjusted and `Adj Close` is dividend-adjusted.
- Missing fundamental values are preserved and displayed as missing rather than zero.

For architecture details and indicator formulas, see [docs/architecture.md](docs/architecture.md) and [docs/methodology.md](docs/methodology.md).
