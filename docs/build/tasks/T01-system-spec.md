# T01 — System spec schema + cloud checkout spec

**Tier:** must · **Estimate:** 1 h · **Depends on:** T00

## Goal
One Pydantic-validated YAML format that describes ANY monitored system to the engine. This is what makes
the engine domain-agnostic. Nothing domain-specific may appear in engine code after this task.

## Read first
CLAUDE.md, docs/architecture.md, docs/api-contract.md (SystemSpec is returned by GET /systems/{id}).

## Build
`backend/src/causaltwin/engine/spec.py` with models:
```yaml
id: cloud_checkout
name: Cloud checkout service
description: Checkout API of a food-delivery app during dinner rush.
time_step: 1min
variables:
  - id: traffic_rps
    label: Traffic
    unit: req/s
    role: exogenous          # exogenous | controllable | measured
  - id: payment_replicas
    label: Payment replicas
    unit: pods
    role: controllable
    dtype: int               # float | int
    bounds: [1, 12]
    cost_per_unit: 4.0       # cost of changing by 1 unit (normalised later)
    max_step_change: 4       # safety: largest change an operator may make at once
  ...
events:
  - id: deploy
    label: Deploy
    effect_window: 10        # steps after the event during which it may matter
failure:
  label: Checkout failing
  any_of:
    - { var: p99_latency_ms, op: ">", value: 800 }
    - { var: error_rate_pct, op: ">", value: 2.0 }
  horizon_steps: 15          # risk = P(failure within next horizon_steps)
rules:                       # optional domain knowledge, all machine-checkable
  exogenous_have_no_parents: true
  forbidden_edges: [{ source: p99_latency_ms, target: traffic_rps }]
  required_edges: []
  max_lag: 6
```
Validation must reject, with field-level messages: duplicate ids; bounds on non-controllable vars;
controllable without bounds or cost; failure referencing unknown var; rule edges referencing unknown vars;
max_lag < 1 or > 30. Provide `load_spec(path_or_text) -> SystemSpec` and `spec.controllables`,
`spec.exogenous`, `spec.var(id)` helpers, and `spec.link_assumptions(tau_max)` that converts rules into
tigramite's link-assumption format (check the installed tigramite version's docs/source for the exact
format; write a test that runs PCMCI with it on tiny random data).

`specs/cloud_checkout.yaml` — variables (ids fixed, the simulator in T02 uses them):
traffic_rps (exogenous), web_replicas (controllable, autoscaled but overridable, 2–30),
payment_replicas (controllable, 1–12), db_pool_size (controllable, 10–120), cache_ttl_s (controllable, 30–900),
web_cpu_pct, cache_hit_rate, db_latency_ms, payment_latency_ms, p99_latency_ms, error_rate_pct (all measured).
Events: deploy, cache_flush, campaign_start, provider_degradation.
Costs should be realistic relative to each other (a replica costs money, a TTL change is nearly free) and
documented in a comment.

## Robustness
- Property tests (hypothesis) that random valid specs round-trip YAML → model → YAML.
- Error messages include a hint, e.g. "variable 'cache_ttl_s' is controllable but has no bounds. Add bounds: [min, max]."

## Out of scope
Factory spec (T15). CSV inference of specs (T15).

## Acceptance checks
- `uv run pytest tests/test_spec.py -q` passes with ≥ 12 tests including the invalid cases above.
- `load_spec("specs/cloud_checkout.yaml")` works and `link_assumptions` runs through PCMCI on toy data.

## Hand-off
PROGRESS.md, commit `T01: system spec`.
