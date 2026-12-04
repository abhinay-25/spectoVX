# T08 — Apply-and-verify loop + impact scoreboard

**Tier:** must (never cut) · **Estimate:** 2.5 h · **Depends on:** T06, T07

## Goal
Close the loop: apply the causal fix and the ML fix from the same simulator state, show which one actually
prevents the failure, learn from the outcome, and prove it statistically over many random faults.

## Read first
CLAUDE.md, docs/api-contract.md (VerifyResult, Scoreboard).

## Build
`evaluate/verify.py`
- `verify(sim, snapshot, changes, horizon)` → restore snapshot, apply interventions (respect max_step_change),
  run the true simulator, report prevented, failure steps before/after (vs a no-action rollout from the same
  snapshot and seed), risk trace, cost.

`engine/learn.py` (engine side; receives only outcomes, never truth)
- Given predicted risk_after vs observed outcome, update a per-edge reliability score (simple Beta posterior:
  success/failure counts on edges along the path). Feed it into future confidence (T07 formula uses it when present).
  Return `confidence_update` list for the UI.

`evaluate/scoreboard.py`
- `run(n_faults=50, seed)`: random fault type, random time (in peak and off-peak), random severity. For each:
  run discovery (cache graphs per history window to keep it fast), recommend, baseline, verify both.
  Metrics: prevented rate, **wrong-lever rate** (lever not in truth's `correct_levers`), mean cost, abstain rate,
  time to recommendation. Per-fault table. Save to `docs/results/scoreboard.json` and a markdown table.
- CLI: `uv run python -m causaltwin.evaluate.scoreboard --n 50 --seed 1`. Must finish in < 10 min; if slower,
  reuse one discovered graph per scenario family and say so in the README.

## Robustness
- Results are whatever they are. Never edit numbers. If causal does not beat the baseline on some fault type,
  keep it in the table and write one honest line on why (that honesty scores with judges).
- Test: verify on a no-op change reproduces the no-action rollout exactly (determinism).

## Acceptance checks
- `uv run pytest tests/test_verify.py tests/test_learn.py -q` passes.
- Scoreboard runs and PROGRESS.md "Real results" has prevented rate and wrong-lever rate for both methods.

## Hand-off
Commit `T08: verify + scoreboard`.
