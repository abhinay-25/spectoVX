# T16 — Credibility and scale: refuters, hidden-factor detection, benchmark

**Tier:** should (refuters, benchmark) / stretch (LPCMCI) · **Estimate:** 2.5 h · **Depends on:** T04, T05

## Build
1. **Refuters (DoWhy)** — `engine/refute.py`: for the recommended lever → failure-driver edge, unroll lagged data
   into a tabular frame (treatment at t−lag, outcome at t, adjust for the graph's parents) and run placebo
   treatment, random common cause and data-subset refuters. Result per option: passed/failed + numbers. Show in
   the recommendation's "How sure we are" detail. A failed refuter lowers confidence and is shown, not hidden.
   Check the installed DoWhy API before coding.
2. **Hidden factor (LPCMCI)** — run LPCMCI (verify the installed API) on a window; edges marked as latent
   confounding (`<->`) become a `hidden` node "Hidden factor (inferred)" linked to both variables. Validate on
   the host_contention_burst scenario: does it flag web_cpu ↔ db_latency? Record honestly. Off by default if slow.
3. **Scalability benchmark** — `evaluate/benchmark.py`: random sparse SCMs with 10, 20, 30, 40 variables,
   4320 steps: discovery time, recovery F1, memory. Save `docs/results/benchmark.json` + a chart for the README
   and the results page. Write the honest-limits paragraph: where it slows, and the hierarchical plan
   (per-service discovery, then across services) for 2,000-metric systems.

## Acceptance checks
- Tests for refute and benchmark scripts pass; real numbers in PROGRESS.md.

## Hand-off
Commit `T16: credibility + scale`.
