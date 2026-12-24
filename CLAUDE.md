# CLAUDE.md

Guidance for Claude Code sessions in this repository.

## Project
Personal, single-user Indian equities (NSE/BSE) stock screener. The design and phase plan are in
`docs/architecture.md`. Read it before starting work.

## How we work
- Build one phase at a time, and explain the design decisions before writing code. Stop after each phase for review.
- Every phase ends with passing tests, clean lint and an updated README (and architecture doc if needed).
- Never zero-fill missing financial data; use NULL/None with a reason.
- No secrets in code; config comes from env vars (`backend/.env.example`).
- The UI is minimalist with low cognitive load: few visible controls, sensible defaults, progressive disclosure.
- Commit to `master` when the user asks.

## Environment (Windows)
- `python` is a Microsoft Store alias; use `py` or `backend/.venv/Scripts/python.exe`.
- No Docker. SQLite for development.
- Node.js is in `C:\Program Files\nodejs`; if `node` is not found in a shell, prepend it to PATH.

## Commands
```bash
cd backend
.venv/Scripts/python -m pytest
.venv/Scripts/python -m ruff check . && .venv/Scripts/python -m ruff format --check .
.venv/Scripts/python -m alembic upgrade head
.venv/Scripts/python -m uvicorn app.main:app --reload

cd ../frontend
npm test && npm run lint && npm run format:check && npm run build
npm run dev
```

## Status
- Phase 1 done: backend scaffold (FastAPI, settings, `/api/v1/health`) and frontend shell
  (Vite + React + TS + Tailwind v4, Vitest/RTL, ESLint, Prettier, dev proxy to the backend).
- TypeScript is pinned to ~6.0 because typescript-eslint does not yet support TS 7.
- Phase 2 done: SQLAlchemy 2 models, Alembic (batch mode, settings-driven URL), repositories,
  DB check in `/health`. `tests/test_migrations.py` fails if models and migrations drift.
- Phase 3 done: `MarketDataProvider`, `YFinanceProvider` (yfinance 1.x, lazy import, exceptions
  enabled, HTTP 404 = unknown ticker), `FixtureProvider`, shared types in `app/domain/`.
  Live checks: `pytest -m network` (excluded by default).
- Phase 4 done: `python -m app.ingestion {add,prices,status}`, `PriceIngestor` (backfill vs
  incremental, corporate-action and overlap staleness checks, retries, per-listing transactions),
  `ingestion_runs` table and `price_coverage.adjusted_through` (migration 0002).
- Phase 5 done: `app/analytics/prices.py` (`resolve_date_window`, `resample_bars` for daily,
  `W-FRI` weekly, `ME` monthly), `PriceService`, Pydantic schemas, and `/api/v1/listings` routes
  (`search`, `/{exchange}/{symbol}/prices`, `/{exchange}/{symbol}/corporate-actions`).
- Phase 6 done: `app/analytics/fiscal_year.py` (Indian Apr–Mar FY/quarter helpers),
  `app/analytics/statements.py` (provider label normalization & alias extraction),
  `app/analytics/fundamentals.py` (rolling consecutive-quarter TTM, margins, returns, leverage,
  YoY/3Y CAGR growth, valuation multiples, explicit `missing_reason` codes), and
  `docs/methodology.md`.
- Phase 7 done: `python -m app.ingestion {statements,recompute}` (`StatementIngestor`, company-level
  deduplication, `recompute_company_metrics` including valuation), `CompanyService` &
  `/api/v1/companies/{id}` (`""`, `/statements`, `/metrics`), `ScreenerService` &
  `/api/v1/screener/{metrics,query}`, plus `company_id` on `ListingSummary`.
- Phase 8 done: `WatchlistService`, Pydantic watchlist schemas and `/api/v1/watchlists` CRUD +
  item routes (add by `listing_id` or `exchange`+`symbol`, idempotent `201`/`200`, batched
  latest close / daily change / key metric snapshots, `409` on duplicate names).
- Phase 9 done: `recharts` price & volume charts (`PriceChart`), debounced keyboard-accessible
  `StockSearch`, `StockChartView` with URL-synced listing/period/interval/custom range, truncation
  notice, Adjusted vs Raw Close toggle, coverage & corporate actions disclosure, and `en-IN` /
  Lakh / Crore formatting helpers (`src/utils/format.ts`).
- Phase 10 done: `react-router-dom` routing (`/` & `/screener` default landing, `/chart` &
  `/stocks/:exchange/:symbol`, `/companies/:companyId`, `/watchlists`), `apiPost`/`apiPatch`/`apiDelete`
  with FastAPI `detail` extraction, `ScreenerView` (dynamic catalog filters, column picker, sorting,
  pagination, watchlist quick-add), `CompanyView` (metrics history + ₹ Cr statement tables),
  `WatchlistsView` (CRUD + snapshots), `ErrorBoundary`, lazy-loaded `PriceChart`, and
  `.github/workflows/ci.yml`.
- Technical Analyser module done: `app/analytics/technicals.py` (split/dividend-adjusted OHLC
  normalization, SMA/EMA 20/50/100/200, Bollinger Bands, Supertrend (10,3), Daily & Weekly RSI(14),
  MACD (12,26,9), ADX/DI+/DI-, ATR/ATR%, OBV, CMF(20), 52W/ATH drawdown, 3M/6M/1Y/3Y CAGR returns,
  1Y annualized volatility), `PriceService.get_technicals` with full-history warm-up prior to
  display slicing, `GET /api/v1/listings/{exchange}/{symbol}/technicals`, opt-in overlays &
  oscillators on `PriceChart`, and dedicated `Technicals` tab (`TechnicalAnalysisPanel`) inside
  `StockChartView` (`?tab=technicals`).
- Yahoo BSE tickers use trading symbols (RELIANCE.BO), not scrip codes; BSE history can be short.
- The dev database (`backend/data/screener.db`) holds NSE:RELIANCE, NSE:TCS and BSE:RELIANCE
  with prices, handy for trying the API.

## Next session: start here
Core 10 phases + Technical Analyser module are complete. Potential future work (see `docs/architecture.md`):
technical screener columns (after batch-ingesting prices across the listing universe), intraday data,
candlestick charts (Lightweight Charts), an nsepython provider, PostgreSQL.
