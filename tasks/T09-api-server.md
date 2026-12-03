# T09 — FastAPI server, DuckDB, SSE, background jobs

**Tier:** must · **Estimate:** 2.5 h · **Depends on:** T03, T04–T08

## Goal
Expose everything in docs/api-contract.md over HTTP with live streaming, so the web can switch from fixtures
to the real engine by changing one setting.

## Read first
CLAUDE.md, docs/api-contract.md, api/schemas.py.

## Build
- `api/main.py` FastAPI app, router per area, CORS for the web origin, `/healthz`, structured logging (structlog),
  request ids, global error handler emitting the contract's error shape.
- `api/store.py` DuckDB: tables `sessions`, `ticks` (long format), `events`, `graphs` (rev, json, created_at,
  trigger), `audit`. Graph history = diff consecutive revisions (added/removed edge ids).
- `api/sessions.py`: a session owns a simulator (or uploaded data) and a background loop that advances the
  simulator at a configurable speed (default 4 steps/s), writes ticks, pushes SSE `tick` and `risk` events, and
  re-runs discovery every N steps or when an event fires (trigger recorded) → SSE `graph`. This is the
  "continuously updating" requirement — make it visible.
- Jobs: in-process `asyncio` + `ThreadPoolExecutor`; job table with progress; SSE `job` events; one discovery
  job per session at a time (reject duplicates with a clear 409).
- Startup preload: on boot, pre-run discovery for the demo scenario (seed 7) and cache it, so the first demo
  click is instant.
- Settings via env (pydantic-settings): speed, n_boot, cache dir, allowed origins.

## Robustness
- httpx tests for every route (happy path + one error each). SSE test reads ≥ 5 events.
- Kill-safety: restarting the server keeps finished graphs (DuckDB file) and recovers sessions or reports them as ended.
- `docs/openapi.json` regenerated and web types regenerated; typecheck stays green.

## Acceptance checks
- `uv run pytest tests/api -q` passes. `uvicorn` up, `curl /api/v1/systems` returns the cloud system.

## Hand-off
PROGRESS.md: "Web can switch to live API: set VITE_API_MODE=live." Commit `T09: api`.
