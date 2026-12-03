# T13 — Signature moment: apply fix pulse + verify

**Tier:** must (never cut) · **Estimate:** 2.5 h · **Depends on:** T11, T12 (T09 for live mode)

## Goal
The single moment judges remember: the fix travels through real causes and the failure is prevented;
the ML model's fix travels along a correlation and dies.

## Read first
CLAUDE.md, docs/design-system.md (Motion section — follow it exactly), fixtures verify_*.json.

## Build
- Orchestrator (`useInterventionPlayback`): given the option's `path_edge_ids` and lags, schedules hops:
  hop i starts after Σ lag × 350 ms. Uses Motion for timing; edges animate via an SVG circle travelling along
  the edge path (`getPointAtLength`) plus a stroke-dash glow in `--act` behind the edge.
- Node value tick when the pulse arrives (number counts to the new p50 value over 300 ms).
- After the last hop: call verify; gauge tweens to new risk; timeline gets a green "Failure prevented" marker
  at the verified step; toast "Fix applied. Failure prevented in simulation." Confidence updates
  (`confidence_update`) flash the affected edge labels once (e.g. 48/50 → 49/50).
- "Try the ML model's fix": pulse leaves the ML lever, travels along the dashed correlation edge, stops at
  50%, fades over 400 ms; gauge does not move; toast "ML fix applied. Failure not prevented." The verify result
  decides the text — if the real result differs, the UI must show the real result.
- "Reset scenario" restores the snapshot (live mode) or fixture state.
- Reduced motion: sequential edge highlights, no travel; same timings halved.
- Total sequence ≤ 4 s; interruptible (pressing Reset cancels cleanly, no stuck animations).

## Acceptance checks
- Record a short Playwright video (`web/screenshots/t13.webm`) of both sequences in fixture mode. Watch it.
  Does the difference read without any text? Note the answer in PROGRESS.md.
- No dropped frames on a normal laptop (Chrome performance panel, note FPS).

## Hand-off
Commit `T13: signature moment`.
