# T05 — Structural causal model + what-if (do) simulation

**Tier:** must · **Estimate:** 2.5 h · **Depends on:** T04

## Goal
Turn the discovered graph into equations, then answer "if I set X to v from now, what happens over the next
H steps, and what is the failure risk?" with uncertainty bands.

## Read first
CLAUDE.md, docs/api-contract.md (WhatIfResult, Band), engine/discovery.py.

## Build
`engine/scm.py`
- For each non-exogenous node, fit an equation from its lagged causal parents (+ its own lags if the graph has them):
  try Ridge and HistGradientBoostingRegressor, pick by time-ordered CV (last 20% as validation), store residuals
  for noise sampling. Record per-node validation R² — expose it (feeds confidence).
- Store observed min/max of every variable (for extrapolation checks).
- `simulate(start_state_history, horizon, interventions, n_samples=200, seed)`:
  forward roll-out in time order; intervened variables are clamped (true do(), their equation is ignored);
  exogenous variables follow a seasonal-naive forecast (same time yesterday) plus bootstrap noise.
  Use **common random numbers**: identical noise draws for the baseline and intervened rollouts.
- Output p10/p50/p90 bands per variable and `risk = P(failure condition met at least once in horizon)`.

`engine/whatif.py` — thin wrapper producing `WhatIfResult` + extrapolation list.

## Robustness
- Test on a known linear SCM: simulated do() effect matches the analytic effect within 10%.
- Test on the cloud simulator (evaluate/ test): compare engine what-if for do(payment_replicas=+3) during the
  payment fault against the TRUE simulator rollout from the same snapshot; report error in PROGRESS.md.
- Deterministic for a given seed. 200 samples × 15 steps in < 1 s (vectorise across samples).
- Clamp predictions to the physical range seen in data ±20%, flag when clamped.

## Acceptance checks
- `uv run pytest tests/test_scm.py tests/test_whatif.py -q` passes.
- Script prints risk_before / risk_after for 3 interventions in the demo scenario; values look sensible.

## Hand-off
PROGRESS.md (real numbers), commit `T05: scm + whatif`.
