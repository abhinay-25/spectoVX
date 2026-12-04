# T20 — Extra features (build ONLY after the core passes the robustness gate)

## Robustness gate (must all be true first)
- [x] Fast suite green in < 2 min (113 passed, 50 s on CI; ~95 s locally on 2 shared cores); slow suite: rerun after dependency cleanup.
- [x] Generalisation: 40 random systems, 0 crashes; ancestral precision 0.94; effective lever 82% vs 82% (tie, not
      "more often"); minutes avoided 64% vs 42% one shot, 69% vs 44% closed loop (docs/results/generalization.md).
- [x] Final scoreboard on frozen code for 3 cloud histories + factory domain (docs/results/), paged and monitoring protocols.
- [ ] Fixtures re-recorded from the real engine (scripts/record_session.py); live mode verified in a browser (playground verified 4 Dec).

## Extras, in priority order (each must keep the gate green)
### T21 — Random-system playground (highest value: proves "works for anything", live)
"Invent a system" button: the API registers a random system (sim/domains/random_system.py) as a live session.
The judge watches the engine learn a system nobody designed, then fix an incident. Graph labels are generic
(Variable 3) and the scoreboard-style truth check is shown ("found 9 of 11 true links").
Acceptance: three different random seeds run end to end in the browser with no errors.

### T22 — Bring your own data
CSV upload with a small spec builder (mark each column exogenous / lever / measured, bounds, cost, failure rule).
Discovery + recommendation without a simulator (no verify; clear message that verification needs a controlled
test). Uses the existing POST /systems and POST /systems/{id}/data. Acceptance: a CSV exported from the factory
simulator, uploaded through the UI, yields a graph and a recommendation.

### T23 — Incident report export
One click: a postmortem (markdown, printable) built from the audit trail: what failed, the root cause path,
what the ML model would have done, the fix, the verified outcome, confidence and caveats.
Acceptance: generated for the demo session; every number traceable to the audit.

### T24 — Scalability benchmark + honest limits (was T16)
Random systems with 10/20/30/40 variables: discovery time and recovery. Chart on the Results page and README.

### T25 — Hidden-factor detection (LPCMCI, was T16), Explain button (T19): only if time remains.
