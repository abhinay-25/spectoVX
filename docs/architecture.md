# Architecture

```
            YAML spec  +  time-series/events (simulator, CSV, or stream)
                               │
                       ┌───────▼────────┐
                       │ ingest         │ align series + events on one timeline,
                       │                │ events → 0/1 indicator (and decayed) series
                       └───────┬────────┘
                       ┌───────▼────────┐
                       │ discovery      │ PCMCI+ with spec rules as link assumptions
                       │ + confidence   │ block-bootstrap edge stability
                       └───────┬────────┘
                       ┌───────▼────────┐
                       │ scm            │ one equation per node from its lagged parents
                       │ + hidden check │ unexplained links: hidden cause or missed link
                       └───────┬────────┘
          ┌────────────────────┼────────────────────┐
  ┌───────▼───────┐    ┌───────▼───────┐    ┌───────▼───────┐
  │ whatif        │    │ recommend     │    │ baseline      │
  │ do() Monte    │    │ min-cost fix, │    │ LightGBM+SHAP │
  │ Carlo rollout │    │ refute/abstain│    │ naive fix     │
  └───────┬───────┘    └───────┬───────┘    └───────┬───────┘
          └────────────────────┼────────────────────┘
                       ┌───────▼────────┐
                       │ verify (sim)   │ apply both fixes in the simulator, compare,
                       │ + learn        │ feed outcome back (link trust + size of the next move)
                       └───────┬────────┘
                         FastAPI + SSE → React control room
```

## Package boundaries
- `causaltwin.engine.*` — pure functions/classes over pandas/numpy + spec. No sim imports, no I/O except via arguments.
- `causaltwin.sim.*` — `Simulator` protocol: `reset(seed)`, `step(n, interventions=None) -> DataFrame`,
  `inject_fault(name, at)`, `apply_intervention(dict, at)`, `truth() -> TrueGraph` (truth used only by evaluate/).
- `causaltwin.evaluate.*` — compares engine vs truth, runs the impact scoreboard and benchmarks.
- `causaltwin.api.*` — thin HTTP layer. Business logic stays in engine.

## Key engine objects (Pydantic)
- `SystemSpec` — `engine/spec.py`; examples in `specs/`.
- `CausalGraph` — nodes, `edges: [Edge(source, target, lag, kind, strength, stability, p_value)]`,
  `kind ∈ {causal, correlation_only, hidden_confounder, undirected}`, `version`, `created_at`, `data_window`.
- `WhatIfResult` — per-variable forecast bands (p10/p50/p90) over horizon, failure risk before/after.
- `Recommendation` — list of `InterventionOption(changes, cost, risk_before, risk_after, confidence,
  extrapolation: bool, path_edge_ids, explanation, refutation)`, plus `abstain`, `abstain_reason`, `mode`, `root`,
  `rejected`, `escalated`.
- `VerifyResult` — outcome of causal fix vs baseline fix in the simulator, prevented: bool, metrics.

## Why each choice is robust
- Link assumptions from the spec (exogenous vars have no parents; no effects backwards in time) cut false edges.
- Block bootstrap keeps time structure; stability is an honest confidence.
- Common random numbers make Monte Carlo risk smooth, so optimisation is stable and results repeatable.
- Out-of-range check stops the model from trusting itself where it has never seen data.
