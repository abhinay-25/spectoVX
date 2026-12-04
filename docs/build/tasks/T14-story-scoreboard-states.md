# T14 — Story mode, scoreboard view, states, accessibility

**Tier:** should · **Estimate:** 2.5 h · **Depends on:** T13 (T08 for real scoreboard)

## Goal
A first-time viewer understands the product in 60 seconds, and the measured impact is visible.

## Build
- **Story mode** ("Walk me through it" in the top bar): 5 steps, each highlighting one region and one sentence:
  1) "Checkout is failing during dinner rush." (gauge) 2) "The ML model blames web replicas." (ML column + dashed edge)
  3) "Replicas rise because load rises. They are a response, not the cause." (feedback edge)
  4) "The cause is the payment service. Adding 3 replicas fixes it." (path + fix) 5) plays T13. Sentences must be
  filled from real data fields where they mention variables or numbers. Esc exits; arrows navigate.
- **Scoreboard view** (route `/results`): from scoreboard.json — a plain table + one visx dot-plot per method
  (prevented vs cost). Headline sentence from data: "Over 50 injected faults, the causal fix prevented N%;
  the ML fix prevented M%." Include the per-fault table with the honest losses.
- **Graph history drawer:** list of revisions with trigger and added/removed edges; selecting one shows it.
- States: empty (no session → "Start a scenario"), loading per panel, SSE disconnected banner with auto-retry,
  API error messages from the contract's `hint`.
- Accessibility pass: axe-core in Playwright (no serious violations), keyboard-only run-through of the main flow,
  colour-blind check of cobalt/orange/red/green with a simulator; screen-reader labels on gauge and graph.

## Acceptance checks
- e2e: story mode completes; axe has zero serious/critical issues; screenshots saved.

## Hand-off
Commit `T14: story + results`.
