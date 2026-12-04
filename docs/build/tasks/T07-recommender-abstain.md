# T07 — Minimum-cost fix recommender + abstain

**Tier:** must · **Estimate:** 2 h · **Depends on:** T05

## Goal
Find the cheapest change to controllable variables that brings failure risk below the target, explain why,
say how sure we are, and refuse when evidence is weak.

## Read first
CLAUDE.md, DECISIONS.md ("smallest fix" definition), docs/api-contract.md (Recommendation).

## Build
`engine/recommend.py`
- Candidates: only `role: controllable` variables that have a causal path to a failure variable in the graph.
  Prune others immediately (record in explanation why they were skipped).
- Cost: Σ cost_per_unit × |Δ| normalised by each variable's range. Respect bounds and max_step_change. Ints rounded.
- Search: (1) each single variable: bisection on the value needed to reach target risk; (2) pairs among the top 4
  singles with scipy `differential_evolution` (seeded, small budget). Common random numbers throughout so
  comparisons are fair. Return the top 3 options sorted by cost, each with risk_after.
- Confidence per option = min stability of edges on the path × node fit quality (R²-based factor), clipped to [0,1].
  Document the formula in the docstring and in DECISIONS.md.
- Explanation: path edges, e.g. "payment_replicas → payment_latency_ms (1 min, 48/50) → p99_latency_ms (0 min, 50/50)".
- **Abstain** when: no option reaches target; best option confidence < 0.5; or the needed value is outside the
  observed range (extrapolation) — then return the option but `abstain=True` with a specific reason and a next
  step ("run a controlled test raising payment_replicas to 8", "collect data during traffic above 900 req/s").
- Audit trace object per recommendation (evidence edges, stabilities, fit quality, rejected candidates, time taken).

## Robustness
- Tests: picks the only causal lever in a toy SCM even when a non-causal variable is more correlated; abstains on
  the host_contention_burst scenario (or explains partial mitigation) — record what really happens.
- Recommendation for the demo scenario in < 5 s.

## Acceptance checks
- `uv run pytest tests/test_recommend.py -q` passes; PROGRESS.md shows the demo recommendation verbatim.

## Hand-off
Commit `T07: recommender`.
