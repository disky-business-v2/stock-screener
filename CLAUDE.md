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
- Yahoo BSE tickers use trading symbols (RELIANCE.BO), not scrip codes; BSE history can be short.
- The dev database (`backend/data/screener.db`) holds NSE:RELIANCE, NSE:TCS and BSE:RELIANCE
  with prices, handy for trying the API.

## Next session: start here
Phases 1–4 of 10 are done (last commit: Phase 4). Six remain, in this order:
5. Price analytics and API: weekly/monthly bars resampled from daily bars; chart periods (MAX,
   10Y, 5Y, 3Y, 1Y, 6M, 3M, 1M, 1W, custom range) anchored to each stock's latest bar, flagged
   when longer than the stock's history; price endpoints with coverage metadata.  <- NEXT
6. Financial analytics: Indian FY helpers, TTM, ratios, `docs/methodology.md`.
7. Statement ingestion, screener, company and statements APIs.
8. Watchlists API.
9. Frontend price chart (first real screen).
10. Frontend screener, fundamentals and watchlists; hardening and CI.

Phases 5–8 are backend only; 9–10 build the UI. Begin Phase 5 by explaining its design
decisions, as for every phase.
