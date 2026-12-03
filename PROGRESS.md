# Progress and handoff

Claude Code: update this file at the end of every task and whenever context runs low.
A brand-new session must be able to continue from this file alone.

## Deadline
Submission closes 6 Dec 2026 (exact time: see NEEDS_FROM_HUMAN.md). Target: submit by 6 Dec 12:00 IST.

## Status
| Task | Title | Tier | Status | Notes |
|---|---|---|---|---|
| T00 | Repo scaffold and tooling | must | done | built in Claude's cloud workspace; Docker build not tested (no Docker there) |
| T01 | System spec schema + cloud spec | must | done | 22 spec tests incl. property test + PCMCI link-assumption run |
| T02 | Simulator engine + cloud checkout domain | must | done | 24 sim tests; 3 scenarios fail cleanly; traps verified |
| T03 | API contract + fixtures (unblocks web) | must | done | 17 routes; TS types generated; 16 contract tests |
| T04 | Causal discovery + confidence + ground-truth scoring | must | done | strict F1 0.60 (target 0.75 NOT met), ancestral precision 0.91; demo lever found |
| T05 | Structural model + what-if (do) simulation | must | done | payment what-if ≈ truth; DB-saturation faults under-predicted |
| T06 | Normal-ML baseline + ML-vs-causal comparison | must | done | AUC 0.86 (payment); SHAP blames web_replicas; its fix fails in true sim |
| T07 | Minimum-cost fix recommender + abstain | must | done | right lever on payment; first fix undersized (7), learns to 8 after 4 min |
| T08 | Apply-and-verify loop + impact scoreboard | must | todo | |
| T09 | FastAPI server, DuckDB, SSE, jobs | must | todo | |
| T10 | Web foundation + design system | must | todo | |
| T11 | Causal graph view | must | todo | |
| T12 | Control-room panels | must | todo | |
| T13 | Signature moment: apply fix pulse | must | todo | |
| T14 | Story mode, scoreboard view, states, accessibility | should | todo | |
| T15 | Second domain, Break-it mode, CSV upload | should/stretch | todo | |
| T16 | Credibility and scale: refuters, hidden confounder, benchmark | should/stretch | todo | |
| T17 | Deploy, README, demo script, final QA | must | todo | |
| T18 | Submission pack: deck (PDF on Drive), form text, AI checklist numbers, video ≤ 5 min | must | todo | |
| T19 | "Explain to me" button (LLM rephrases audit trace, grounded) | optional | todo | only if T08/T13/T17/T18 safe |

Status values: todo, in progress, done, blocked (say why), cut (say why).

## Schedule (IST)
- 3 Dec afternoon–night: T00, T01, T02, T03, start T04. Second session in parallel: T10.
- 4 Dec: T04, T05, T06, T07 (session A). T11, T12 against fixtures (session B).
- 5 Dec: T08, T09, connect web to real API, T13, T14.
- 5 Dec night: start T18 measurements; deck draft.
- 6 Dec morning: T15/T16 only if time, then T17, T18 (deck PDF, video, form). Submit before noon.

Submission form needs: problem statement, proposed solution text, technologies text, PPT Drive link (PDF ok),
GitHub link, demo video link (max 5 min). See tasks/T18-submission-pack.md.

Cut order if late: T15 CSV upload → Break-it → second domain → T16 LPCMCI → benchmark → T14 story mode.
Never cut: T08 verify + scoreboard, T13, T17, T18.

Always record (for the AI checklist slide): runtime of every engine stage, end-to-end latency, peak memory, hardware.

## Last session
- Date/time: 2026-12-03 21:30 IST
- Task: T07
- Done: engine/recommend.py (levers with a causal path only; per-lever direction + bisection for the smallest change
  that lowers risk by >= 5 points and reaches target; pairs if no single lever suffices; robust risk = worst of nominal,
  1.5x noise, and 80th-percentile bootstrap-ensemble member; widest-path explanation with tie-break to shorter/stronger;
  confidence = weakest link stability x fit; abstain on no option / low confidence / extrapolation, with next step;
  audit trace). scm.py: bootstrap_copy (ensemble), exo_stress option, settings never drift in "do nothing",
  exogenous forecast chosen by validation (same-time-yesterday vs AR(1)).
- Half-done: none.
- Next exact step: T08 verify loop + learn + scoreboard. Build the closed loop: recommend -> apply in sim -> observe
  N min -> refit SCM on new data (same graph) -> recommend again; scoreboard reports first-attempt and after-learning.
- Files touched: engine/recommend.py, engine/scm.py, tests/test_recommend.py
- Test output summary: all backend tests pass.

## Known issues / open questions
- Reactive on-call loop does not make payment_replicas look bad in raw data (corr -0.10). Autoscaler trap is the strong one. T06 must report the baseline honestly; if ML picks the right lever in the payment scenario, say so and show where it fails (scoreboard).
- T04 target strict F1 >= 0.75 NOT met: strict P 0.55 / R 0.67 / F1 0.60. Most "extra" edges are real indirect effects (ancestral precision 0.91). Report both numbers honestly in README/deck.
- DB pool -> DB latency and cache hit -> DB latency are not identifiable from this observational data (tried log transform, tiers, rank test, nonlinear lever check, regime masking, more history). They are given as spec knowledge edges, labelled in the UI, excluded from scores.
- What-if accuracy vs true simulator (8 min into incident, risk over 15 min after 2 min settle):
  payment: none 1.00/1.00, payment_replicas=9 0.00/0.03, web_replicas=30 0.99/1.00 (engine/truth) — excellent.
  bad_deploy: db_pool=120 0.40/0.07 (right direction, under-estimated). cache_storm: db_pool=120 0.96/0.00 (missed).
  Cause: DB latency is genuinely persistent (hidden contention) so the model keeps inertia and under-weights pool size
  under saturation. Scoreboard must report this honestly.
- Hand-written fault "correct levers" were wrong for bad_deploy (cache_ttl does not fix it in the true sim). T08 must
  determine correct levers empirically by testing each lever in the true simulator.
- Bad-deploy baseline AUC 0.48: that incident type barely appears before the test window; the predictive model cannot
  anticipate a new kind of failure. Report as is.
- Recommender undersizes the payment fix at peak: picks 5->7 (true risk 0.65, failing min/hour 41 -> 9.3). Reason:
  history only shows degradations fixed by 7 replicas at lower traffic; ensemble and traffic stress do not reveal it.
  The closed loop corrects it: after 4 min of post-fix data the engine recommends 7->8 (true: 1.1 failing min/hour).
  Demo story = closed loop (this is what the problem statement asks for), not a perfect first shot.
- Bootstrap is slow on 2 cores (20 runs ~ 4 min). Precompute + cache for the demo; scoreboard must reuse graphs.
- Docker build not tested in the cloud workspace (no Docker there). Test on the human's machine or in deploy.

## Real results (only numbers produced by code that ran)
| Metric | Value | Command that produced it |
|---|---|---|
| Sim speed, 4320 steps | < 2 s (test) | pytest tests/test_sim_cloud.py::test_speed_three_days_under_two_seconds |
| Failure share after fault: payment / bad deploy / cache storm | 37.5% / 60.8% / 48.3% | python -m causaltwin.sim.domains.cloud_checkout --scenario <id> --out x.csv |
| Payment scenario, true sim, 70 min after fix | causal fix (payment replicas → 9): 42 → 1 failing min; ML-style fix (web replicas +8): 42 → 41 | scripts/make_fixtures.py (verify_*.json) |
| Payment scenario risk (15 min, after 2 min settle), true sim 30 rollouts | none 1.00, payment fix 0.03, web fix 1.00 | scripts/make_fixtures.py |
| Discovery on demo history (7 days, 10080 x 15) | 20 s; strict P 0.545 R 0.667 F1 0.60 SHD 15; ancestral precision 0.909 | python -m causaltwin.evaluate.truth_score |
| Bootstrap 20 resamples (2 cores) | 233 s; overall stability 0.857 | python -m causaltwin.evaluate.truth_score --n-boot 20 |
| What-if vs truth, payment incident (none / pay=9 / web=30) | engine 1.00 / 0.00 / 0.99; truth 1.00 / 0.03 / 1.00 | /tmp scm_vs_truth (now tests/test_scm_whatif.py slow test) |
| SCM fit time (13 nodes, 10k steps) / one 200-sample what-if | ~5 s / ~0.1 s | try_scm script |
| ML baseline AUC (held-out tail): payment / bad deploy / cache storm | 0.86 / 0.48 / 0.83 | /tmp try_baseline (tests/test_baseline.py) |
| ML top SHAP variable (payment incident) and its fix | web_replicas (26%); fix "web replicas 23 -> 13" (SHAP direction); TRUE risk after 1.00 | tests/test_baseline.py |
| Payment incident, true sim, failing minutes in next hour | none 41; replicas 7: 9.3; 8: 1.1; 9: 0.2 | /tmp truth_curve |
| Recommender time (payment, 12 risk evals, no ensemble / with 5-member ensemble) | ~1-2 s / ~6 s (+2.5 s ensemble fit) | /tmp try_rec |
| Right vs wrong fix (payment) | do(payment_replicas=10) ≤ 2 failing steps; do(web_replicas=30) no improvement | test_right_fix_prevents_failure_and_wrong_fix_does_not |
