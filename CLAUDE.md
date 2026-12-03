# CausalTwin — rules for every Claude Code session

You are building **CausalTwin**, a solo entry for SNH'26 (AI track, problem SNH-AI-01).
Hard deadline: **submission closes 6 December 2026**. Every decision trades polish against finishing.

## Start of every session (do this first, always)
1. Read `PROGRESS.md` (where we are, what is next, open problems).
2. Read `DECISIONS.md` (what is already decided — do not re-decide it).
3. Read the task file you were pointed to in `tasks/`. Read only the docs that task lists.
4. Say in 3–5 lines what you are about to do and which files you will touch, then start.

## End of every task (never skip)
1. Run the task's acceptance checks. Paste the real output summary into `PROGRESS.md`.
2. Update `PROGRESS.md`: status table, "Last session" block, next task, known issues.
3. Append any new decision to `DECISIONS.md` (one line: date, decision, why).
4. `git add -A && git commit -m "T0X: <what changed>"`.

If the conversation is getting long or you sense context is running low: stop, write a full
handoff into the "Last session" block of `PROGRESS.md` (what is done, what is half-done, exact
next step, files involved), commit, and tell the human to run `/clear` and resume.

## Never fabricate — ask the human
Anything outside the repo and your tools goes into `NEEDS_FROM_HUMAN.md` and you tell the human:
API keys, cloud accounts, deploy credentials, images, videos, real datasets, the submission
form's requirements, or a library behaviour you could not verify by running it.
Do not invent dataset URLs, package versions, API signatures or benchmark numbers.
When unsure how an installed library works, inspect it (`help()`, source, a 5-line test) first.
Every number shown in the UI, README or demo must come from code that actually ran.

## Product in one paragraph
A domain-agnostic causal engine. It ingests time-series plus event data for any system described
by a YAML spec, discovers a lagged causal graph, separates real causes from correlation, simulates
`do()` interventions, recommends the minimum-cost fix using only controllable variables, states its
confidence (and abstains when evidence is weak), then verifies the fix in a simulator and learns.
A normal ML model (LightGBM + SHAP) is shown side by side to prove it picks the wrong lever.

## Repo layout
```
backend/                 Python 3.11, managed with uv
  src/causaltwin/
    engine/              domain-agnostic causal engine (NO imports from sim/)
    sim/                 simulators + hidden ground truth (only engine-free code)
    api/                 FastAPI app
    evaluate/            ground-truth scoring, impact scoreboard, benchmarks (may import sim + engine)
  tests/
specs/                   YAML system specs (one per domain)
fixtures/                JSON responses that match the API contract (used by web before API exists)
web/                     React + Vite + TypeScript
docs/                    architecture, API contract, design system
tasks/                   one prompt file per task
```

## Non-negotiable engineering rules
- **The engine never sees the hidden truth.** `causaltwin.engine` must not import `causaltwin.sim`.
  A test enforces this. Only `evaluate/` may compare engine output with ground truth.
- **Determinism.** Every random process takes a `seed`. The demo scenario must produce identical
  output on every run. Tests use fixed seeds.
- **Typed boundaries.** Pydantic v2 models for every spec, request and response. TypeScript types in
  `web/` are generated from or kept identical to `docs/api-contract.md`.
- **Fail loudly, explain clearly.** Invalid specs/data raise errors that name the field and the fix.
- **Honest uncertainty.** Every causal claim carries a confidence. Interventions outside the range
  seen in data are flagged as extrapolation. Weak evidence → abstain with a reason.
- **Tests are part of done.** `uv run pytest` and `pnpm -C web typecheck` must pass before commit.
- Lint/format: `ruff` (Python), `eslint` + `prettier` (web). Keep functions small; docstrings on public API.
- No LangChain, no LLM in the core loop (the only allowed LLM use is the optional T19 Explain button, which rephrases and never decides), no Celery/Redis, no Kubernetes, no Next.js, no shadcn defaults.

## Design rules (full detail in docs/design-system.md)
- Visual language: engineering control-room schematic (P&ID / instrument panel). Light, precise, calm.
- Colour carries meaning: cobalt = real cause, dashed grey = correlation only, safety orange =
  intervention, red = failure only, hatched = AI-inferred/uncertain. Never use colour decoratively.
- Type: Barlow (UI), Barlow Semi Condensed with tabular figures (readings). Self-hosted via @fontsource.
- One signature motion moment: the intervention pulse. Everything else is quiet. Respect reduced motion.
- Copy: sentence case, plain verbs, no all-caps labels, no "→" on buttons, no "A · B · C" strings.
- No AI-generated images inside the app.

## Commands
- Backend: `cd backend && uv sync && uv run pytest && uv run uvicorn causaltwin.api.main:app --reload`
- Web: `pnpm -C web install && pnpm -C web dev`
- Everything: `docker compose up --build`
