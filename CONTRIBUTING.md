# Contributing

## Setup
- Backend: Python 3.11 with [uv](https://docs.astral.sh/uv/): `cd backend && uv sync`
- Web: Node 20+ with pnpm: `cd web && pnpm install`

## Before opening a pull request
```bash
make lint                      # ruff (backend, scripts) and oxlint (web)
cd backend && uv run pytest    # fast suite; add `-m slow` for the end-to-end scenarios
pnpm -C web typecheck
```
CI runs the same checks and builds the Docker image.

## Conventions
- The API contract lives in `docs/api-contract.md`; after changing `backend/src/causaltwin/api/schemas.py`, run
  `cd backend && uv run python ../scripts/export_openapi.py` and `pnpm -C web gen:types`.
- A change to the engine, simulators or evaluation invalidates the published results: rerun
  `scripts/run_final_results.sh`, then `python3 scripts/update_readme_results.py`. Every result records the commit
  it was produced on.
- Record a design decision and its reason in `docs/DECISIONS.md` (one entry, dated).
- Never tune on the evaluation seeds: develop on fresh seeds, then check on the published held-out sets.
