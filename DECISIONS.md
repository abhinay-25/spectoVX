# Decisions (append-only, one line each)

- 2026-12-03 — Problem: SNH-AI-01 CausalTwin. Least crowded, provable against hidden ground truth, strongest demo.
- 2026-12-03 — Engine is domain-agnostic; domains are YAML specs + optional simulator plug-in.
- 2026-12-03 — Primary demo domain: cloud checkout service. Second: factory machine cell (~6 vars). Plus CSV upload (stretch).
- 2026-12-03 — Discovery: tigramite PCMCI+ (lagged), LPCMCI for hidden confounders (stretch).
- 2026-12-03 — Effects: per-node structural equations (linear + HistGradientBoosting), Monte Carlo do() rollouts with common random numbers.
- 2026-12-03 — Confidence: bootstrap edge stability (block bootstrap, default 50 resamples; 20 in dev).
- 2026-12-03 — "Smallest fix" = minimum normalised cost over controllable variables s.t. predicted failure risk <= target, within observed range unless flagged.
- 2026-12-03 — Baseline: LightGBM + SHAP; its fix = move the top SHAP controllable feature in the direction the predictive model says lowers risk.
- 2026-12-03 — Backend: FastAPI + Pydantic v2, DuckDB, SSE, in-process background jobs.
- 2026-12-03 — Frontend: React + Vite + TS, React Flow + ELK, visx, Motion, Radix, Tailwind v4 custom tokens, TanStack Query + Zustand.
- 2026-12-03 — Design: control-room schematic; colour = meaning; Barlow family; one signature pulse animation.
- 2026-12-03 — No LLM in core loop. No generated images inside the app.
- 2026-12-03 — Deploy: Docker Compose; backend Azure App Service (sponsor) or Railway; web on Vercel.
- 2026-12-03 — Submission needs deck (PDF on Drive), GitHub link, video ≤ 5 min, solution + tech text. Added T18. AI checklist: token usage = 0 by design (no LLM); measure latency, training time, memory, hardware.
- 2026-12-03 — Optional T19: 'Explain to me' button. LLM only rephrases the audit trace; grounding check on numbers/variables; template fallback without a key. Built last, only if must-haves are safe.
- 2026-12-03 — Installed versions: tigramite 5.2.10.1, lightgbm 4.7.0, shap 0.51.0, dowhy 0.14, scikit-learn 1.9.1, pydantic 2.14.4, fastapi 0.165.1, duckdb 2.0.1. Web: React 19, Vite 8, TypeScript 7, Tailwind 4.3, @xyflow/react 13.
- 2026-12-03 — Web lint uses oxlint (Vite template default) instead of eslint: faster, same purpose.
- 2026-12-03 — docker-compose builds the API from the repo root (backend/Dockerfile.compose) so specs/ is in the build context.
