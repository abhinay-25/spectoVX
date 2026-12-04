# T03 — API contract as code + JSON fixtures (unblocks the web in parallel)

**Tier:** must · **Estimate:** 1 h · **Depends on:** T01, T02

## Goal
Freeze the shapes the web and backend agree on, so UI work (T10–T13) can run in a separate Claude Code
session against realistic fixtures while the engine is still being built.

## Read first
CLAUDE.md, docs/api-contract.md.

## Build
1. `backend/src/causaltwin/api/schemas.py`: Pydantic models exactly matching docs/api-contract.md
   (CausalGraph, Edge, WhatIfResult, Band, InterventionOption, Recommendation, BaselineResult, VerifyResult,
   Scoreboard, Stats, ErrorResponse, SSE event payloads).
2. `scripts/export_openapi.py` → `docs/openapi.json` (build a minimal FastAPI app with stub routes using these models).
3. Web types: generate `web/src/api/types.ts` from openapi.json with `openapi-typescript` (add as dev dep) and a
   `pnpm -C web gen:types` script.
4. `fixtures/*.json` for the demo scenario, hand-built but **plausible and consistent with the simulator truth**
   (use real variable ids, sensible lags/values): `graph.json` (≥ 14 edges incl. 3 correlation_only and 1 hidden_confounder),
   `graph_history.json`, `whatif.json`, `recommendation.json` (2–3 options + one abstain example in
   `recommendation_abstain.json`), `baseline.json` (SHAP ranks web_replicas or error_rate high), `verify_causal.json`
   (prevented), `verify_baseline.json` (not prevented), `scoreboard.json`, `stream_sample.ndjson` (200 ticks).
   Mark each file with `"_fixture": true` so it can never be mistaken for real output.
5. Test: every fixture validates against its Pydantic model.

## Acceptance checks
- `uv run pytest tests/test_contract.py -q` passes.
- `pnpm -C web gen:types && pnpm -C web typecheck` passes.

## Hand-off
PROGRESS.md: write "Web session can start T10 now." Commit `T03: contract + fixtures`.
