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

## Commands
```bash
cd backend
.venv/Scripts/python -m pytest
.venv/Scripts/python -m ruff check . && .venv/Scripts/python -m ruff format --check .
.venv/Scripts/python -m uvicorn app.main:app --reload
```

## Status
- Phase 1 backend scaffold: done (FastAPI app factory, settings, `/api/v1/health`, tests).
- Next: Phase 1 frontend shell (Vite + React + TS + Tailwind + Vitest/RTL) once Node.js is
  installed, then Phase 2 (SQLAlchemy models, Alembic, repositories).
