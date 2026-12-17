# Indian Stock Screener

A personal stock research app for Indian equities (NSE and BSE): screen stocks on fundamentals,
read financial statements, view long-term price charts and keep watchlists.

**Status:** Phase 1 (scaffold) complete: backend and frontend skeletons run and talk to each other.
Next: Phase 2 (database models and migrations).
See [docs/architecture.md](docs/architecture.md) for the design and the phase plan.

## Stack

- Backend: Python 3.11+, FastAPI, SQLAlchemy, Alembic, Pandas, yfinance
- Database: SQLite (development), PostgreSQL-ready
- Frontend: Node.js 20.19+ (22+ recommended), Vite, React, TypeScript, Tailwind CSS; Recharts in a later phase

No Docker is required.

## Repository layout

```
backend/    FastAPI app (app/) and tests (tests/)
frontend/   React app (src/) with tests next to the code (*.test.tsx)
docs/       architecture and, later, calculation methodology
```

## Backend: getting started (Windows, Git Bash or PowerShell)

```bash
cd backend
py -m venv .venv                      # or: python3 -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev]"   # macOS/Linux: .venv/bin/python
cp .env.example .env                  # optional; defaults work without it
.venv/Scripts/python -m uvicorn app.main:app --reload
```

Then open http://localhost:8000/api/v1/health or the interactive docs at http://localhost:8000/docs.

### Tests and lint

```bash
cd backend
.venv/Scripts/python -m pytest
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

The frontend reads optional overrides from `frontend/.env.local` (see
[frontend/.env.example](frontend/.env.example)). Only `VITE_*` variables reach the browser, so never put secrets there.

| Variable | Default | Purpose |
|---|---|---|
| `VITE_API_BASE_URL` | `/api/v1` | Base URL the browser uses for API calls |
| `API_PROXY_TARGET` | `http://localhost:8000` | Backend the dev server proxies `/api` to |

## Data sources

Market data will come from [yfinance](https://github.com/ranaroussi/yfinance), an unofficial Yahoo
Finance client, behind a provider abstraction so other sources can be added. It is intended for
personal research; coverage of Indian fundamentals can be incomplete, and missing values are shown
as missing, never as zero.
