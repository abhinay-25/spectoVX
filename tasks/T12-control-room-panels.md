# T12 — Control-room panels: risk, ML vs causal, recommendation, what-if, timeline

**Tier:** must · **Estimate:** 3 h · **Depends on:** T10 (T11 for cross-highlighting)

## Goal
The right instrument rail and the bottom timeline that tell the story around the graph.

## Read first
CLAUDE.md, docs/design-system.md, fixtures (recommendation, baseline, whatif, stream_sample).

## Build
- **Failure risk gauge** (visx arc): 0–100%, `--risk` only above the target line, tabular number, horizon text
  ("in the next 15 min"). Updates from SSE `risk` events with a 200 ms tween.
- **ML vs causal panel:** two short columns. Left "What the ML model blames": top 3 SHAP variables as dashed-grey
  bars, its naive fix. Right "What actually causes it": the causal path as a mini chain of bubbles in cobalt.
  One plain sentence under it computed from data, e.g. "The ML model blames web replicas because the autoscaler
  adds them when load rises. Adding replicas does not cause failures."
  (Template sentences filled from real fields; no hard-coded claims.)
- **Recommended fix:** top option in `--act`: changes ("payment replicas 4 → 7"), risk before → after, cost,
  "How sure we are" (confidence as "48 of 50 re-runs agree" + fit quality), path explanation, extrapolation
  warning if any. Buttons: "Apply fix" (primary, orange) and "Try the ML model's fix" (secondary, grey outline).
  Other options in a disclosure "2 other fixes". Abstain state with its reason and next step.
- **What-if sliders:** Radix sliders for each controllable, bounds from spec, observed range shaded on the track,
  extrapolation zone hatched. On change (debounced 250 ms) call whatif and draw p10–p90 band + p50 line for
  p99 latency and risk (visx). Moving a slider highlights that node on the graph in orange.
- **Timeline:** 3–4 thin traces (traffic, p99, error rate, risk) with event ticks (deploy, flush, campaign,
  provider degradation) as labelled marks; the fault onset marked; brushing selects a window (optional).
- Loading: skeleton lines in the panel's own shapes (no spinners). Errors: inline message with retry.

## Acceptance checks
- Fixture mode: whole page tells the story with no live API. Screenshots at 1440 and 1280.
- Typecheck, lint, e2e (slider change triggers whatif request) pass.

## Hand-off
Commit `T12: panels`.
