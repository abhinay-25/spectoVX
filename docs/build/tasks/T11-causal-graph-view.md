# T11 — Causal graph view (the hero)

**Tier:** must · **Estimate:** 3 h · **Depends on:** T10

## Goal
The graph sheet: a readable, schematic causal graph that makes cause vs correlation obvious at a glance.

## Read first
CLAUDE.md, docs/design-system.md (Graph nodes, Colour, Motion), fixtures/graph.json.

## Build
- React Flow with custom node types per role (measured, controllable, exogenous, failure, hidden) exactly as
  specified: instrument bubbles, tag text, live value in tabular figures, risk colour only on the failure node.
- Custom edges: causal = solid `--cause`, thickness by strength (3 steps); correlation_only = dashed `--corr`,
  thin; hidden_confounder = dashed bidirectional to a hatched hidden node; undirected = solid ink, no arrowhead.
  Edge label chip: lag ("2 min") and stability ("48/50"); low stability (< 0.6) edges rendered with hatch
  overlay and reduced opacity.
- Layout: elkjs `layered`, direction RIGHT, exogenous on the far left, failure on the far right, stable
  positions between graph revisions (reuse previous positions for existing nodes; animate only new edges).
- Toggle in the sheet header: "Show correlations" (on by default) — turning it off removes dashed edges.
- Click node → highlight its causal ancestors path to failure; click edge → tooltip with lag, strength,
  stability, p-value, alt lags. Keyboard navigable (Tab through nodes, Enter to select, Esc to clear).
- Title block component bottom-right of the sheet: revision, data window, n_boot, overall stability, last trigger.
- New revision arriving: diff edges; added edges draw in once (600 ms stroke animation), removed edges fade.

## Acceptance checks
- Renders fixtures/graph.json with no overlapping labels at 1440×900 and 1280×800 (screenshot both).
- Typecheck, lint, e2e pass. Screenshot review noted in PROGRESS.md.

## Hand-off
Commit `T11: causal graph`.
