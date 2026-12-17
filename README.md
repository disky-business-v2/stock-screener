# Indian Stock Screener

A personal stock research app for Indian equities (NSE and BSE): screen stocks on fundamentals,
read financial statements, view long-term price charts and keep watchlists.

**Status:** Phase 1 (scaffold). The backend skeleton is running; the frontend comes next.
See [docs/architecture.md](docs/architecture.md) for the design and the phase plan.

## Stack

- Backend: Python 3.11+, FastAPI, SQLAlchemy, Alembic, Pandas, yfinance
- Database: SQLite (development), PostgreSQL-ready
- Frontend: React, TypeScript, Tailwind CSS, Recharts (coming in a later phase)

No Docker is required.

## Repository layout

```
backend/    FastAPI app (app/) and tests (tests/)
frontend/   React app (not yet created)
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

## Data sources

Market data will come from [yfinance](https://github.com/ranaroussi/yfinance), an unofficial Yahoo
Finance client, behind a provider abstraction so other sources can be added. It is intended for
personal research; coverage of Indian fundamentals can be incomplete, and missing values are shown
as missing, never as zero.
