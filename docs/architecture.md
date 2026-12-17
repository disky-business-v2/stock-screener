# Architecture

A personal, single-user stock research app for Indian equities (NSE and BSE).

## Principles

- **Two independent apps.** `backend/` (FastAPI) and `frontend/` (React) have their own
  dependencies, tests and config. They share only the HTTP API (`/api/v1`, OpenAPI schema).
- **No external calls per request.** Market data is ingested into the database by an explicit
  job; the API only reads the database.
- **Provider-independent.** All market data goes through a `MarketDataProvider` interface.
  yfinance is the first provider (`.NS` / `.BO` tickers); tests use a fixture provider and never hit the network.
- **Missing data is explicit.** Missing values are stored as NULL, with a reason where it helps. They are never replaced with zero.
- **Database-agnostic.** SQLite for development (no Docker needed), using portable SQLAlchemy
  types and Alembic migrations so a later move to PostgreSQL is a URL change.
- **Configuration via environment variables.** See `backend/.env.example`. No secrets in code.
- **Minimalist UI.** One primary task per screen, sensible defaults, few visible controls,
  advanced options behind progressive disclosure, a calm neutral palette, numbers formatted for
  Indian readers (₹, lakh/crore).

## Backend layers

```
api/ (routers)  →  services/ (business logic)  →  repositories/ (SQLAlchemy)  →  models/
schemas/  Pydantic request/response DTOs
providers/  MarketDataProvider interface, YFinanceProvider, FixtureProvider
analytics/  pure Pandas functions: ratios, TTM, Indian FY, OHLCV resampling
ingestion/  provider-independent backfill + incremental update pipeline and CLI
core/  settings, logging
```

## Database schema

| Table | Holds | Key |
|---|---|---|
| `companies` | name, ISIN, sector, industry | `id`; ISIN unique |
| `listings` | a company's listing on NSE or BSE (exchange symbol, currency) | `id`; (exchange, symbol) unique |
| `price_bars_daily` | raw daily OHLCV + adjusted close, `provider`, `fetched_at` | (listing, date) |
| `price_coverage` | first/last bar date, bar count, last fetch, `needs_backfill` | listing |
| `corporate_actions` | splits (new shares per old share) and dividends (₹/share) | (listing, ex-date, type) |
| `statement_line_items` | raw statement values with the provider's labels, in absolute ₹ | (company, statement, period type, period end, label, provider) |
| `metrics` | derived values tagged annual/quarterly/TTM with fiscal year and quarter | (company, metric, period type, period end) |
| `watchlists`, `watchlist_items` | named lists of listings | name unique; (watchlist, listing) |

- Fundamentals belong to companies; prices, coverage and watchlist entries belong to listings.
- A financial value may be NULL only with a `missing_reason` (CHECK constraint). Provider NaNs become NULL.
- Enums are VARCHAR + CHECK, timestamps are timezone-aware UTC and prices are double precision. These are portable to PostgreSQL.
- Writes use `INSERT ... ON CONFLICT DO UPDATE`, so re-running an ingestion is idempotent.
- Repositories (`app/repositories/`) flush but never commit; the service or job owns the transaction.
- Routes get a session from `SessionDep` (`app/api/deps.py`).

## Market data providers

- `MarketDataProvider` (`app/providers/base.py`) has four methods. `get_daily_bars(ref, start, end)` returns an inclusive date range; `start=None` means full history. The others are `get_corporate_actions`, `get_profile` and `get_statements`, which returns annual and quarterly income statement, balance sheet and cash flow.
- Providers exchange the plain types in `app/domain/market_data.py` (`ListingRef`, `DailyBar`, ...), which the repositories also use. Missing values are `None`, never NaN or 0.
- Errors: `SymbolNotFoundError` (unknown listing or no history at all) and `ProviderUnavailableError` (network failure, rate limit, HTTP 5xx: retry later). Both subclass `ProviderError`. A date range with no trading days returns `[]`, not an error.
- `YFinanceProvider` turns on yfinance's exceptions (`yf.config.debug.hide_exceptions = False`). Otherwise a network failure would look like an empty result. Yahoo answers an unknown ticker with HTTP 404.
- `FixtureProvider` serves in-memory data or JSON files and can be told to fail for chosen listings. `MARKET_DATA_PROVIDER` selects the provider through `create_provider(settings)`.
- Unit tests use fake tickers and fixtures. `pytest -m network` runs a few live checks against Yahoo.

## Price ingestion

`python -m app.ingestion` runs `add` (create company and listing from the provider's profile; a
matching ISIN attaches the listing to an existing company), `prices` and `status`.
`PriceIngestor` (`app/ingestion/prices.py`) processes each listing in its own transaction:

1. Upsert the provider's corporate actions.
2. Choose a **full backfill** (download the maximum history and replace stored bars) when:
   - there is no stored history,
   - `--full` was given, or `needs_backfill` is set,
   - a split or dividend dated today or earlier is not yet reflected: it is newly seen, or its
     ex-date is after `price_coverage.adjusted_through`, the latest action the stored history includes.
     Actions announced for a future date trigger the backfill once that date passes.
3. Otherwise do an **incremental update**: re-fetch from the last stored bar minus
   `PRICE_OVERLAP_DAYS` and upsert. If a re-fetched bar in the overlap differs from the stored
   one by more than 0.1% (close or adjusted close), the history was re-adjusted and a full
   backfill is done instead. The newest stored bar is excluded, since it may have been a partial
   intraday bar.
4. Refresh `price_coverage`; after a backfill, set `adjusted_through`.

Rows with no price at all are skipped. "Today" is the India date (fixed +05:30 offset).
`ProviderUnavailableError` is retried with exponential backoff; other provider errors fail the
listing at once. A failure rolls back only that listing. Each run is logged in `ingestion_runs`
(status, counts, per-listing errors). A run interrupted mid-way stays `running`.

## Frontend

```
src/api/         typed fetch client (apiGet/apiPost/apiPatch/apiDelete, ApiError) and resource modules
src/components/  screen and presentational components (ScreenerView, StockChartView, PriceChart, CompanyView, WatchlistsView, StockSearch, ErrorBoundary)
src/utils/       Indian currency (₹, Cr/L), ratio/percent, missing-reason and date formatting helpers
src/test/        Vitest setup
```

- In development, the browser calls relative `/api/v1/...` URLs and Vite proxies them to the backend.
- Plain `fetch` + `react-router-dom` (`/`, `/screener`, `/chart`, `/stocks/:exchange/:symbol`, `/companies/:companyId`, `/watchlists`), with Recharts lazy-loaded on chart routes.
- Tests live next to the code and stub `fetch`; they never need a running backend.

## Data

- **Raw and derived data kept apart.** Statement line items and daily price bars are stored
  as received, with `provider` and `fetched_at`. Ratios are computed into a separate metrics table and can always be recomputed.
- **Indian fiscal year.** The year ending 31 Mar 2025 is FY2025, and Q1 is Apr–Jun. Each metric is tagged as annual, quarterly or TTM.
- **Prices.** The maximum available daily OHLCV history (with adjusted close) is stored per listing.
  Weekly and monthly bars are derived from daily bars. Coverage (first and last bar date) is tracked per
  listing. Incremental updates re-fetch a small overlap. A new split or dividend triggers a
  re-backfill of that one listing.
- **Chart periods.** MAX, 10Y, 5Y, 3Y, 1Y, 6M, 3M, 1M, 1W and a custom range, anchored to each stock's
  latest bar. A requested period longer than the listing's history is flagged as truncated.

## Phases

1. Scaffold: repo layout, config, health endpoint, test runners. (done)
2. Database: models, Alembic, repositories (done)
3. Provider layer: interface, fixture provider, yfinance provider (done)
4. Price ingestion: backfill, incremental updates, coverage (done)
5. Price analytics and API: resampling, periods, metadata (done)
6. Financial analytics: FY helpers, TTM, ratios, `docs/methodology.md` (done)
7. Statement ingestion, screener, company and statements APIs (done)
8. Watchlists API (done)
9. Frontend price chart (done)
10. Frontend screener, fundamentals and watchlists; hardening and CI (done)

Later: intraday data, candlestick charts (Lightweight Charts), an nsepython provider, PostgreSQL.
