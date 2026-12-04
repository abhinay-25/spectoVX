# T02 — Simulator engine + cloud checkout domain (with hidden ground truth)

**Tier:** must · **Estimate:** 2.5 h · **Depends on:** T01

## Goal
A realistic, seeded, controllable simulator whose hidden causal structure we know. It must contain the
traps that fool normal ML, because the whole demo depends on them. The engine never sees this file's truth.

## Read first
CLAUDE.md, docs/architecture.md (Simulator protocol), specs/cloud_checkout.yaml.

## Build
`sim/base.py`: generic `StructuralSimulator` driven by a list of node functions
`f(state_history, exo, events, rng) -> value` with explicit parents and lags, plus `truth()` returning
`TrueGraph(edges=[(source, target, lag)], latent=[...])`. Supports: `reset(seed)`, `step(n)`,
`apply_intervention({var: value}, at=None)` (true do(): overrides the node's equation from that step),
`inject_fault(name, at)`, `history() -> DataFrame` (one column per spec variable + one 0/1 column per event),
`snapshot()/restore()` (needed to test two fixes from the same state in T08).

`sim/domains/cloud_checkout.py`. One step = 1 minute. Ground truth (document it in a docstring and in
`docs/hidden-truth-cloud.md`, which only evaluate/ and humans read):
- traffic_rps: daily curve (dinner peak 19:00–22:00), noise, ×1.6 surge for 30–60 steps after `campaign_start`.
- **host_contention (latent, NOT exported):** AR(1) with rare bursts; raises web_cpu_pct and db_latency_ms.
- web_replicas: autoscaler sets it from web_cpu_pct at lag 2 (feedback loop) + occasional operator overrides.
- web_cpu_pct ← traffic_rps / web_replicas (lag 0), host_contention.
- cache_hit_rate ← cache_ttl_s (saturating), drops sharply for 20 steps after `cache_flush`.
- db_latency_ms ← traffic × (1 − cache_hit_rate) (lag 1), db_pool_size (pool saturation: sharp nonlinear rise
  when load/pool > 0.8), host_contention, ×1.8 for a bad `deploy` (fault `bad_deploy_query`, appears 3 steps after deploy).
- payment_latency_ms ← traffic / payment_replicas (queueing, lag 1), ×2.5 during `provider_degradation`.
- p99_latency_ms ← nonlinear combination (queueing-style 1/(1−ρ), clipped) of web_cpu, db_latency, payment_latency.
- error_rate_pct ← p99 (lag 1) and db pool saturation.
- Operators make small random adjustments to controllables over history (with realistic frequency) so their
  effects are identifiable from data. Document this — it's what real change logs give you.

**Traps that must exist (write a test for each, using the truth):**
1. *Feedback trap:* web_replicas correlates positively with failures (autoscaler reacts to load), but
   do(web_replicas ↑) lowers risk.
2. *Symptom trap:* error_rate_pct predicts failure strongly but is not controllable and is an effect, not a cause.
3. *Delayed cause:* bad deploy affects db_latency only after 3 steps.
4. *Hidden factor:* host_contention bursts move web_cpu and db_latency together with no observed cause.

Faults (`inject_fault`): payment_provider_slowdown (correct fix: payment_replicas ↑),
bad_deploy_query (correct fix: db_pool_size ↑ partially + note rollback), cache_flush_storm (cache_ttl ↑ / wait),
traffic_surge (web_replicas ↑ and payment_replicas ↑), host_contention_burst (no clean controllable fix → engine
should abstain or suggest partial mitigation). Each fault has `correct_levers` in truth for scoring.

Scenarios (`scenarios()`): at least `payment_slowdown_dinner` (the demo scenario, seed 7), `bad_deploy`,
`cache_storm`. Each = history length (default 3 days = 4320 steps) + fault at a time + seed.

## Robustness
- Same seed ⇒ identical DataFrame (test with `pd.testing.assert_frame_equal`).
- All values physically sane (no negative latency, cpu ≤ 100, hit rate in [0,1]) — property test over 20 seeds.
- `apply_intervention` really changes downstream values and not upstream ones (test against truth).
- Speed: 4320 steps in < 2 s.

## Acceptance checks
- `uv run pytest tests/test_sim_cloud.py -q` passes, including the four trap tests.
- `uv run python -m causaltwin.sim.domains.cloud_checkout --scenario payment_slowdown_dinner --out /tmp/demo.csv`
  writes a CSV; plot 4 key series to `docs/img/sim_preview.png` and look at it — does the failure look real?

## Hand-off
PROGRESS.md (include the failure rate per scenario), commit `T02: cloud simulator`.
