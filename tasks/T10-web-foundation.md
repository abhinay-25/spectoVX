# T10 — Web foundation + design system in code

**Tier:** must · **Estimate:** 2 h · **Depends on:** T00, T03 · **Can run in a parallel session**

## Goal
The app shell, tokens, fonts, data layer and fixture mode, so every later UI task only builds components.

## Read first
CLAUDE.md, docs/design-system.md (all of it), docs/api-contract.md, web/src/api/types.ts.

## Build
- Tailwind v4 via `@tailwindcss/vite`; define the tokens from design-system.md in `@theme` and **remove the
  default colour palette** so off-system colours fail to compile. Type scale + font families as tokens.
- Self-hosted fonts via @fontsource (no network fetch at demo time). Tabular figures utility class.
- SVG `<defs>` component for shared patterns: the 45° hatch (inferred), arrowheads per edge kind, drafting grid.
- Data layer: `api/client.ts` with two modes via `VITE_API_MODE=fixtures|live`. Fixture mode serves the JSON in
  `/fixtures` with realistic latency (150–600 ms) and replays `stream_sample.ndjson` as a fake SSE stream.
  TanStack Query hooks per endpoint; an `useSessionStream` hook (EventSource with reconnect + backoff).
- Zustand store: selected system, scenario, session id, live/paused, selected node/edge, pending interventions.
- App shell exactly as the layout wireframe: top bar (system + scenario selects using Radix Select, live/paused
  toggle), graph sheet region, right instrument rail, bottom timeline. Empty placeholders are fine.
- Accessibility base: visible focus ring (2px `--act` offset 2px), skip link, `prefers-reduced-motion` hook.
- Playwright: one smoke test that loads the app in fixture mode and takes a screenshot to `web/screenshots/t10.png`.

## Design self-check (do it, write the answer in PROGRESS.md)
Open the screenshot. Does it look like a generic SaaS dashboard (rounded cards, grey shadows, gradient)?
If yes, fix before committing.

## Acceptance checks
- `pnpm -C web typecheck && pnpm -C web lint && pnpm -C web test:e2e` pass.

## Hand-off
Commit `T10: web foundation`.
