# T06 — Normal-ML baseline + ML-vs-causal comparison

**Tier:** must · **Estimate:** 1.5 h · **Depends on:** T04 (T05 for the comparison)

## Goal
A strong, fair predictive baseline, so "the ML model picks the wrong lever" is a real finding, not a straw man.

## Read first
CLAUDE.md, docs/api-contract.md (BaselineResult).

## Build
`engine/baseline.py`
- Features: current + lagged values (up to max_lag) of all variables and event indicators; label: failure within
  horizon. Time-ordered split. LightGBM classifier with sensible defaults + early stopping. Report AUC on the
  held-out tail — it should be high (the baseline is good at *predicting*).
- SHAP (TreeExplainer) global ranking aggregated per base variable.
- **Naive fix (how a team would actually use this model):** take the top-ranked *controllable* variable, and
  using the predictive model itself (partial dependence at the current state), move it within bounds and
  max_step_change in the direction that lowers predicted risk the most. Express as `InterventionOption` with cost.
- `compare(baseline, recommendation)` → a small structure the UI uses: which lever each picks, whether they agree.

## Robustness
- Test: on the demo scenario the baseline AUC ≥ 0.85 (it predicts well) — record the real value.
- Test (evaluate/): confirm via the true simulator whether the naive fix prevents the failure. Record the result,
  whatever it is. If the baseline happens to be right in the demo scenario, report it honestly and pick the demo
  scenario where the difference is real; never fake the baseline.

## Acceptance checks
- `uv run pytest tests/test_baseline.py -q` passes. PROGRESS.md has AUC and the naive fix chosen.

## Hand-off
Commit `T06: baseline`.
