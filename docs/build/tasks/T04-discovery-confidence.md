# T04 — Causal discovery + confidence + ground-truth scoring

**Tier:** must · **Estimate:** 3 h · **Depends on:** T01, T02

## Goal
From spec + data, produce a `CausalGraph` with lags, strengths, edge kinds and honest stability scores,
and measure how close it is to the simulator's hidden truth.

## Read first
CLAUDE.md, docs/architecture.md, docs/api-contract.md (CausalGraph, Edge), DECISIONS.md.

## Build
`engine/ingest.py`
- Align series to the spec time step; forward-fill gaps up to 3 steps, beyond that mark missing (tigramite mask).
- Events → 0/1 indicator columns; also an optional decayed version over `effect_window`.
- Standardise per variable (store means/stds for inverse transform). Report warnings (constant columns,
  too few rows for max_lag, controllables that never changed → "effect of X cannot be learned: X never changed").

`engine/discovery.py`
- `discover(spec, df, tau_max=None, alpha=0.01, method="pcmciplus") -> CausalGraph`.
- PCMCI+ with ParCorr by default (fast); allow `RobustParCorr` or `CMIknn` via a parameter (slow; dev only).
  Verify the actual installed tigramite API by reading its source before coding against it.
- Use `spec.link_assumptions(tau_max)`: exogenous vars and events have no parents; forbidden edges removed.
- Map tigramite's output graph symbols to our kinds: directed lagged/contemporaneous → `causal`;
  unresolved contemporaneous (`o-o`, `x-x`) → `undirected`.
- **correlation_only edges:** pairs with strong lagged/contemporaneous correlation (|r| above a threshold and
  significant) that discovery did NOT keep as causal. These are what the ML model will latch onto. Store the
  top N (default 6) with their correlation as `strength`.
- One edge per (source, target): keep the lag with the strongest effect, store others in `alt_lags`.

`engine/confidence.py`
- Block bootstrap (block length ≈ 2 × tau_max, resample blocks with replacement), rerun discovery `n_boot`
  times in parallel with joblib, `stability = fraction of runs containing the edge (same direction)`.
- Default n_boot 50 for demo, 20 in dev. Cache results keyed by (data hash, params) to disk.
- `overall_stability` = mean stability of causal edges.

`evaluate/truth_score.py`
- Compare against `sim.truth()`: precision, recall, F1 (direction must match; lag within ±1 counts), SHD.
- Report separately for "observed-only truth" (latent edges removed) — that is the fair target.

## Robustness
- Unit tests on 3 tiny synthetic SCMs with known graphs (chain, fork/confounder, collider) — the engine must
  recover them (F1 ≥ 0.9) with seeds fixed.
- On the cloud demo scenario: record precision/recall/F1/SHD in PROGRESS.md "Real results". Target F1 ≥ 0.75
  on observed truth. If below: tune alpha/tau_max/indicator handling, document what you tried. Do not tune on
  the truth by peeking edge by edge — tune parameters only, then report.
- The feedback trap: check web_replicas→web_cpu is found with negative strength (more replicas, less cpu).
- Runtime: single discovery on 4320×15 under 20 s on a laptop; report actual time.

## Out of scope
LPCMCI / hidden confounder (T16). Graph versioning store (T09).

## Acceptance checks
- `uv run pytest tests/test_discovery.py tests/test_confidence.py tests/test_truth_score.py -q` passes.
- `uv run python -m causaltwin.evaluate.truth_score --scenario payment_slowdown_dinner --n-boot 20` prints the metrics.

## Hand-off
PROGRESS.md with real metrics and runtime, commit `T04: discovery + confidence`.
