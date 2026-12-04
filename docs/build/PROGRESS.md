# Progress and handoff

Claude Code: update this file at the end of every task and whenever context runs low.
A brand-new session must be able to continue from this file alone.

## Deadline
Submission closes 6 Dec 2026 (exact time: see NEEDS_FROM_HUMAN.md). Target: submit by 6 Dec 12:00 IST.

## Status
| Task | Title | Tier | Status | Notes |
|---|---|---|---|---|
| T00 | Repo scaffold and tooling | must | done | Docker images built and API checked in CI |
| T01 | System spec schema + cloud spec | must | done | 22 spec tests incl. property test + PCMCI link-assumption run |
| T02 | Simulator engine + cloud checkout domain | must | done | 24 sim tests; 3 scenarios fail cleanly; traps verified |
| T03 | API contract + fixtures (unblocks web) | must | done | 17 routes; TS types generated; 16 contract tests |
| T04 | Causal discovery + confidence + ground-truth scoring | must | done | strict P 0.55 / R 0.67 (F1 target 0.75 not met), ancestral precision 0.91; random systems P 0.92 / R 0.79 |
| T05 | Structural model + what-if (do) simulation | must | done | multistep-selected per-node models; payment what-if matches truth |
| T06 | Normal-ML baseline + ML-vs-causal comparison | must | done | AUC 0.86 (payment); SHAP blames web_replicas; its fix fails in true sim |
| T07 | Minimum-cost fix recommender + abstain | must | done | robust risk + safety margin; active-incident root-cause mode |
| T08 | Apply-and-verify loop + impact scoreboard | must | done | closed loop now also learns move size (MoveMemory); final runs via scripts/run_final_results.sh |
| T09 | FastAPI server, SSE, jobs | must | done | sessions in memory + disk-cached graphs (DuckDB persistence cut: nothing needs to survive a restart for the demo) |
| T10 | Web foundation + design system | must | done | tokens, fonts, fixtures/live client, store, shell |
| T11 | Causal graph view | must | done | ELK routes, P&ID bubbles, title block, legend, focus path |
| T12 | Control-room panels | must | done | gauge, fix panel, ML vs causal, what-if sliders + band, timeline |
| T13 | Signature moment: apply fix pulse | must | done | lag-timed pulse; ML pulse stops halfway |
| T14 | Story mode, results view, states, accessibility | should | done | Walk me through it; Results page (domains, seeds, generalisation); incident banner |
| T15 | Second domain, Break-it mode, CSV upload | should/stretch | done | factory domain; Break-it menu (live); CSV upload = T22 |
| T16 | Credibility and scale: refuters, hidden confounder, benchmark | should/stretch | done | refutation checks (placebo, half-data), unexplained-link check (hidden cause or missed link), benchmark 10-40 variables |
| T17 | README, demo script, final QA | must | done | GIF, demo script, media prompts, QA (fresh clone, contrast, determinism, links, Docker in CI); deploy waits for a hosting account |
| T18 | Submission pack: deck (PDF on Drive), form text, AI checklist numbers, video ≤ 5 min | must | in progress | form text + measured AI checklist in docs/submission.md; deck and video need the human's details |
| T19 | "Explain to me" button (LLM rephrases audit trace, grounded) | optional | cut | the human chose not to: no LLM keeps 0 tokens and offline use |
| T20 | Extras plan + robustness gate | gate | done | all results on engine c1a22d9; fixtures re-recorded; deps cleaned |
| T21 | Random-system playground in the UI | extra | done | POST /playground + answer key; verified in a browser |
| T22 | Bring your own data (CSV + spec builder) | extra | done | Your data page: example CSV, guessed roles, failure-rule readout; verified in a browser (coolant flow 18 to 29 on the pump example) |
| T23 | Incident report export | extra | done | markdown postmortem from session data; Recommendation API now carries mode, root, rejected levers, escalations, time |
| T24 | Scalability benchmark | extra | done | 10-40 variables: discovery 1.7-77 s, accuracy steady (docs/results/benchmark.md) |
| A1 | Problem statement's example sentence | audit | done | lever_report: every lever probed; fix panel sentence with negligible levers |
| A2 | Downstream effects of an intervention | audit | done | what-if `downstream`; node tags on the graph; "not affected" list |
| A3 | Visibly dynamic graph | audit | done | engine/drift.py; Break-it rewire; diff + change note; 28/30 detected, 2/30 false (random) |
| A4 | Links confirmed by intervention | audit | done | engine/interventions.py; ✓ badge; verified fixes add tests |
| B | Second, independent generator + CIs | audit | done | sim/domains/hard_system.py; 59 systems, 3 seed blocks, 0 crashes; found the raw-space NaN bug |
| C | Second baseline | audit | done | engine/granger.py in scoreboard and generalisation |
| D | Fuzz, concurrency, soak, big upload | audit | done | tests/api/test_fuzz.py; scripts/stress.py; LRU eviction + UI recovery |
| D+ | Event log + mixed sampling rates | audit | done | api/heterogeneous.py; Your data second file |
| F1 | Uploaded systems survive restarts | night | done | backend/.store; sessions rebuilt from store or seed |
| F2 | Mitigation while failing (engine) | night | reverted | dev seeds 7 to 10; held-out: no gain, cost 2.40 to 3.97 |
| F3 | Real data (SMD, root cause) | night | done | 12 servers, 147 incidents: engine 46% top-1 vs most-abnormal 63% |
| E | Final rerun, README, fixtures, republish | audit | done | all results on 74a2a52; fixtures re-recorded; recorded page republished (version 1796402353-86d3) |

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
- Date/time: 2026-12-04 20:00 IST
- Problem-statement audit (plan A to E, approved by the human) implemented: A1-A4, B, C, D, plus event-log ingest.
  Final rerun of every result on engine 658b0f2 running (scripts/run_final_results.sh); then
  `python scripts/update_readme_results.py`, re-record fixtures (CAUSALTWIN_N_BOOT=20 record_session.py), republish
  the recorded page (artifact 74ca5ac8-12bf-4eb9-8620-33fcd331e92c, patch mode), update the project doc.
- Then (the human's order): deploy (needs Render/Railway + Vercel account), deck (Slides artifact; needs name and IDs),
  video.

## Previous session
- Date/time: 2026-12-04 17:00 IST
- Done: final QA (fresh clone, WCAG contrast fixes, no unnamed controls, 0 console errors live, determinism, links),
  Docker images built and API checked in CI (found and fixed missing libgomp1), README GIF of the fix, demo script,
  media prompts, submission text with measured AI checklist (3 scenarios), first graph without waiting for re-tests
  (38 s instead of ~215 s fresh), accurate not-enough-evidence wording, repo tidy (build files in docs/build).
- All results on engine 8a4f3c9; fixtures re-recorded (re-tested revision); recorded page republished.
- T19 cut (the human's choice). Only T18's deck and video remain: they need the human's name and IDs.
- Next: deck as a Slides artifact from docs/deck-outline.md + docs/results; video from docs/demo-script.md.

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
- Seed-2 cloud scoreboard (engine 021262f): causal prevented 0% vs ML 42%, minutes avoided 43% vs 45%. ML happened to
  blame db_pool_size (a real lever) on that history; the engine picked right levers but undersized DB fixes and its
  second attempt did not escalate. Addressed by MoveMemory (see DECISIONS); final numbers in docs/results.
- SCOREBOARD (judged by the true simulator, 2 attempts each, 24 random incidents per seed):
  seed 1 (17 harmful): causal prevented 41%, avoided 55% of failing minutes, wrong lever 20%; ML 0% / 0% / 100%.
  seed 2 (16 harmful): causal prevented 6%, avoided 10%, acted only 12%; ML 31% / 44% / wrong lever 33%.
  => Not robust yet. Seed 2 failure mode: engine says risk is already under target (forecast too optimistic).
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
| Scoreboard seed 1 (causal vs ML): prevented / minutes avoided / wrong lever | 41% vs 0% / 55% vs 0% / 20% vs 100% | python -m causaltwin.evaluate.scoreboard --n 24 --seed 1 |
| Scoreboard seed 2 (causal vs ML) | 6% vs 31% / 10% vs 44% / 0% vs 33% (causal acted only 12%) | ... --seed 2 |
| Right vs wrong fix (payment) | do(payment_replicas=10) ≤ 2 failing steps; do(web_replicas=30) no improvement | test_right_fix_prevents_failure_and_wrong_fix_does_not |
