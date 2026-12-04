# T00 — Repo scaffold and tooling

**Tier:** must · **Estimate:** 45 min · **Depends on:** nothing

## Goal
A clean monorepo where backend tests, web typecheck and Docker Compose all run green on an empty app,
so every later task only adds code.

## Read first
CLAUDE.md, DECISIONS.md, docs/architecture.md (package boundaries).

## Build
1. Check tools: `git --version`, `python3 --version` (need 3.11+), `uv --version`, `node -v` (20+), `pnpm -v`,
   `docker --version`. If any is missing, add it to NEEDS_FROM_HUMAN.md with the install command and stop.
2. `git init` (if not already), `.gitignore` for Python, Node, `.venv`, `*.duckdb`, `.env`, `dist`, `coverage`.
3. `backend/` with uv: `pyproject.toml` (name `causaltwin`, Python `>=3.11,<3.13`, src layout `src/causaltwin`),
   subpackages `engine`, `sim`, `api`, `evaluate` each with `__init__.py`.
   Dependencies: numpy, pandas, scipy, scikit-learn, tigramite, lightgbm, shap, dowhy, pydantic>=2, pyyaml,
   fastapi, uvicorn[standard], sse-starlette, duckdb, joblib, structlog. Dev: pytest, pytest-cov, ruff, hypothesis, httpx.
   Run `uv sync`. If a package fails to install on this OS, record the exact error in PROGRESS.md and
   NEEDS_FROM_HUMAN.md — do not silently swap libraries; propose an alternative and wait.
4. `backend/tests/test_boundaries.py`: walks `src/causaltwin/engine/**/*.py` with `ast` and fails if any
   module imports `causaltwin.sim` or `causaltwin.evaluate`. This test must exist from day one.
5. `backend/tests/test_smoke.py`: imports tigramite PCMCI, ParCorr, lightgbm, shap, dowhy; prints versions.
   Record those versions in DECISIONS.md.
6. `web/`: `pnpm create vite web --template react-ts`, add scripts `typecheck` (`tsc --noEmit`), `lint`, `format`.
   Install: @xyflow/react, elkjs, @visx/* (shape, scale, axis, group, gradient, pattern), motion,
   @radix-ui/react-slider, @radix-ui/react-dialog, @radix-ui/react-select, @radix-ui/react-tooltip,
   @tanstack/react-query, zustand, tailwindcss@4 @tailwindcss/vite, @fontsource/barlow,
   @fontsource/barlow-semi-condensed. Dev: @playwright/test, eslint, prettier.
7. `docker-compose.yml`: `api` (python:3.11-slim, uv, port 8000) and `web` (node:20, port 5173). Dockerfiles in each folder.
8. Folders `specs/`, `fixtures/`, `scripts/` with `.gitkeep`.
9. Root `Makefile` (or `justfile`) with `test`, `dev-api`, `dev-web`, `lint`, `demo-seed`.

## Acceptance checks
- `cd backend && uv run pytest -q` → passes (boundary + smoke).
- `pnpm -C web typecheck` → passes.
- `docker compose build` → succeeds (if Docker is installed).
- First commit made.

## Hand-off
Update PROGRESS.md (T00 done, versions installed), commit `T00: scaffold`.
