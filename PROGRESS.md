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
| T05 | Structural model + what-if (do) simulation | must | todo | |
| T06 | Normal-ML baseline + ML-vs-causal comparison | must | todo | |
| T07 | Minimum-cost fix recommender + abstain | must | todo | |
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
- Task: T04
- Done: engine/ingest.py (align, gaps, events, auto log transform, warnings), engine/discovery.py (PCMCI+ ParCorr with spec
  link assumptions incl. same-step tiers and knowledge edges, one edge per pair, undirected kept, correlation look-alikes,
  failure definition edges), engine/confidence.py (block bootstrap with masked seams, joblib, disk cache),
  evaluate/truth_score.py (strict + ancestral precision, SHD, CLI). Spec gained rules.tiers. History now 7 days.
- Half-done: none.
- Next exact step: T05 structural model + what-if.
- Files touched: engine/{ingest,discovery,confidence,spec}.py, evaluate/truth_score.py, specs/cloud_checkout.yaml, sim (7-day history), api/schemas.py (edge origin), tests.
- Test output summary: 79 passed (incl. slow demo-quality test), ruff clean, deterministic across hash seeds.

## Known issues / open questions
- Reactive on-call loop does not make payment_replicas look bad in raw data (corr -0.10). Autoscaler trap is the strong one. T06 must report the baseline honestly; if ML picks the right lever in the payment scenario, say so and show where it fails (scoreboard).
- T04 target strict F1 >= 0.75 NOT met: strict P 0.55 / R 0.67 / F1 0.60. Most "extra" edges are real indirect effects (ancestral precision 0.91). Report both numbers honestly in README/deck.
- DB pool -> DB latency and cache hit -> DB latency are not identifiable from this observational data (tried log transform, tiers, rank test, nonlinear lever check, regime masking, more history). They are given as spec knowledge edges, labelled in the UI, excluded from scores.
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
| Right vs wrong fix (payment) | do(payment_replicas=10) ≤ 2 failing steps; do(web_replicas=30) no improvement | test_right_fix_prevents_failure_and_wrong_fix_does_not |
