# CausalTwin

[![CI](https://github.com/abhinay-25/spectoVX/actions/workflows/ci.yml/badge.svg)](https://github.com/abhinay-25/spectoVX/actions/workflows/ci.yml)
![Python 3.11](https://img.shields.io/badge/python-3.11-blue) ![React 19](https://img.shields.io/badge/react-19-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

**AI that discovers why a system is failing, and the smallest change that stops it.**
SNH'26, AI track, challenge SNH-AI-01 (CausalTwin: AI that discovers why a system is failing).

**Try it in your browser:** [abhinay-25.github.io/spectoVX](https://abhinay-25.github.io/spectoVX/) (a session recorded from the real engine, replayed; no install). To run the live engine, see [Run it](#run-it-in-2-minutes).

Most AI predicts *what* will fail. CausalTwin learns *why*: it discovers a cause-and-effect graph from monitoring
data, simulates "what if I change X?", recommends the cheapest change to a controllable lever that brings failure
risk under target, says how sure it is (and abstains when it is not), then checks the result and learns from it.
A normal ML model (LightGBM + SHAP) runs beside it to show why prediction is not enough.

![Control room](docs/img/ui_recommendation.png)

**Apply fix**: the change travels along the real causes with their real delays, and the risk falls when it reaches
failure (recorded session, real engine output).

![The fix travelling along the causal path](docs/img/fix_pulse.gif)

## The problem statement, point by point

| SNH-AI-01 asks for | Where it is |
|---|---|
| Ingest heterogeneous time-series and event data | readings at any separator and timestamp format, gaps, duplicates and irregular steps; event columns or a separate event log at any moments; sensors read less often than the time step held between readings (`engine/ingest.py`, `api/heterogeneous.py`, **Your data** page) |
| Discover potential causal relationships | PCMCI+ with lags and your known links as priors; every link re-tested on resampled history; an unexplained-link check for hidden causes (`engine/discovery.py`, `engine/confidence.py`, `engine/hidden.py`) |
| Separate correlation from intervention-based causality | correlations drawn as dashed look-alikes; past lever changes treated as experiments, and every verified fix as one more, so links **confirmed by intervention** carry a ✓; the top fix is refuted with a placebo and a half-data check before it is shown (`engine/interventions.py`, `engine/recommend.py`) |
| Continuously construct and update the causal representation | the graph is re-learned on a schedule; a targeted check notices links that appeared lately (a rewired system) and redraws the graph with what changed; equations refit after every applied fix (`engine/drift.py`, `api/session.py`; **Break something → the system starts working differently**) |
| Simulate what-if interventions | do() on the structural model with forecast bands for every lever (**What if** sliders) |
| Predict the downstream effect of an intervention | each node on the graph shows its forecast under the what-if or the fix, or "no change" when the lever cannot reach it (`engine/whatif.py`) |
| Recommend the smallest intervention that prevents or mitigates the failure | minimum-cost search, robust to model error, abstains when unsure, mitigation mode during an active incident (`engine/recommend.py`) |
| The example sentence | the fix panel writes it from the engine's numbers: *"Raising payment replicas by 40% (5 to 7) is predicted to cut failure risk from 100% to 0% in 15 min, while changing web replicas, DB pool size or cache TTL produces negligible improvement (risk stays at 100%)."* |
| Confidence / explanation layer | causal path with delays, re-test counts, links confirmed by intervention, refutation result, extrapolation warning; the engine says when it is not sure and why |
| Demonstration on simulated or real data | two simulated domains with hidden ground truth, two generators of systems nobody designed, real server monitoring (SMD, root cause), and your own CSV |

## Deploy

One container serves the API and the web app (`Dockerfile`); `docs/deploy.md` gives the one-command Google Cloud
Run deploy and the free recorded demo on GitHub Pages.

## Run it in 2 minutes

**With Docker** (Windows, macOS or Linux): one container, API and web app together.

```bash
docker build -t causaltwin .          # first build ~10-15 min: it learns the demo graphs ahead of time
docker run -p 7860:7860 causaltwin    # open http://localhost:7860
```

**For development** (Python 3.11 with [uv](https://docs.astral.sh/uv/), Node 20+ with pnpm):

```bash
cd backend && uv sync && uv run uvicorn causaltwin.api.main:app --port 8000   # terminal 1
cd web && pnpm install && VITE_API_MODE=live pnpm dev                          # terminal 2: http://localhost:5173
```
On Windows PowerShell, set the variable first: `$env:VITE_API_MODE="live"; pnpm dev`. Without `VITE_API_MODE`
the web app replays a session recorded from the real engine and needs no backend.

Tests: `cd backend && uv run pytest` (fast suite, ~2 min) and `uv run pytest -m slow` (real scenarios, ~15 min).
`make` lists the other tasks (lint, results, readme, record).

## What you will see
1. Checkout is failing at the dinner rush. The graph shows what causes what, with delays and confidence.
2. **Find the fix.** The engine: *payment replicas 5 to 7*, in the problem statement's own sentence ("Raising payment
   replicas by 40% (5 to 7) is predicted to cut failure risk from 100% to 0% in 15 min, while changing web replicas,
   DB pool size or cache TTL produces negligible improvement"), with the causal path and how sure it is. Every node
   on the graph shows its forecast under the fix, or "no change" where the fix cannot reach.
3. The ML model, which predicts failure well (AUC 0.86), blames *web replicas* and suggests 23 to 13.
   Web replicas only rise and fall with failures (the autoscaler reacts to load).
4. **Apply fix**: an orange pulse travels along the real causes with their real delays; the simulator confirms it:
   41 failing minutes in the next hour without action, 2 with the fix. **Try the ML model's fix**: the pulse runs
   along a correlation and dies; failing minutes go from 41 to 58.
5. **Walk me through it** tells the same story step by step. **Results** shows every scoreboard and the
   generalisation test.
6. **Invent a system** (live mode): the server makes up a system nobody designed (random wiring, delays,
   nonlinear effects, levers, failure rule), runs its history and starts an incident. The engine learns it from
   scratch, and an answer key shows how its graph compares with the hidden wiring it never saw.
7. **Your data**: drop in a CSV (or use the example machine history), say which columns you can change and when the
   system counts as failing, and the engine learns your system. Text values, gaps, duplicates, irregular timestamps
   and any separator are handled; anything it cannot use is named with the fix.
8. **Break something** (live mode): inject a fault into the running system and watch the risk climb and the engine
   respond, or **change how the system works** (the payment service moves onto the web servers): the twin notices the
   new link, draws it as new and says what changed. **Download incident report** turns a session into a postmortem.
9. Links marked ✓ are **confirmed by intervention**: past changes to the lever moved the effect the way the link
   says, and every fix you apply is counted as one more test.

These numbers come from the session recorded from the real engine in `fixtures/` (`scripts/record_session.py`).

## Results (all produced by code in this repo; commands included)

| What | Result | Reproduce |
|---|---|---|
| Discovery vs hidden ground truth (demo history) | strict precision 0.52, recall 0.65; **91% of found links are real effects** (direct or indirect) | `uv run python -m causaltwin.evaluate.truth_score` |
| What-if accuracy, demo incident (do nothing / payment fix / ML's lever) | engine 1.00 / 0.00 / 1.00, simulator truth 1.00 / 0.03 / 1.00 | `uv run pytest -m slow -k whatif` |
| ML baseline | predicts failure with AUC 0.86, picks the wrong lever | `uv run pytest -k baseline` |
| Impact scoreboard (cloud: 3 histories; factory: 2) | table below | `uv run python -m causaltwin.evaluate.scoreboard --domain cloud_checkout --seed 1` |
| Generalisation on random systems | table below | `uv run python -m causaltwin.evaluate.generalization --n 40 --seed 2000` |
| Second domain (CNC machining cell), engine unchanged | discovery precision 0.82–1.0; recommended levers verified effective | `uv run pytest -m slow -k factory` |

Every table below at once, on one commit: `scripts/run_final_results.sh` (2–3 hours on 2 cores; resumable),
then `python scripts/update_readme_results.py` fills these tables from `docs/results/`.

### Impact scoreboard (random incidents on known domains)
<!-- SCOREBOARD -->
**Paged protocol**: both methods are asked 8 minutes after the fault starts and again 4 minutes later.

| Domain | History (seed) | Incidents that hurt | Prevented: causal vs ML | Failing minutes avoided | Wrong lever | Mean cost of the changes |
|---|---|---|---|---|---|---|
| cloud_checkout | 1 | 20 | **65%** vs 0% | **69%** vs 0% | **11%** vs 100% | 0.69 vs **0.36** |
| cloud_checkout | 2 | 12 | 8% vs **42%** | **47%** vs 45% | **0%** vs 46% | 0.71 vs **0.11** |
| cloud_checkout | 3 | 17 | **29%** vs 6% | **39%** vs 1% | **0%** vs 88% | **0.53** vs 0.66 |
| factory_cell | 1 | 12 | 42% vs **92%** | 49% vs **92%** | 0% vs 0% | **0.03** vs 0.26 |
| factory_cell | 2 | 24 | 96% vs **100%** | 95% vs **100%** | 0% vs 0% | **0.27** vs 0.32 |

**Monitoring protocol**: each method is consulted every 4 minutes for 40 minutes after the page and may make at most two changes. The engine may answer "not yet" until its risk forecast crosses the target (this is how the live control room works). The ML baseline proposes a fix whenever it is asked, so its numbers are the same as above.

| Domain | History (seed) | Incidents that hurt | Prevented: causal vs ML | Failing minutes avoided | Wrong lever |
|---|---|---|---|---|---|
| cloud_checkout | 1 | 20 | **75%** vs 0% | **77%** vs 0% | **10%** vs 100% |
| cloud_checkout | 2 | 12 | 25% vs **42%** | **52%** vs 45% | **9%** vs 46% |
| cloud_checkout | 3 | 17 | **35%** vs 6% | **58%** vs 1% | **0%** vs 88% |
| factory_cell | 1 | 12 | 92% vs 92% | **97%** vs 92% | 0% vs 0% |
| factory_cell | 2 | 24 | 100% vs 100% | 100% vs 100% | 0% vs 0% |

**Second baseline: Granger root cause** (the lever with the strongest Granger evidence on the failure metric, moved its full allowed step the way its coefficients say; paged protocol, same two attempts).

| Domain | History (seed) | Prevented: causal vs Granger | Failing minutes avoided | Wrong lever | Mean cost of the changes |
|---|---|---|---|---|---|
| cloud_checkout | 1 | **65%** vs 0% | **69%** vs -105% | **11%** vs 80% | **0.69** vs 0.88 |
| cloud_checkout | 2 | 8% vs **50%** | 47% vs **51%** | **0%** vs 46% | 0.71 vs **0.10** |
| cloud_checkout | 3 | **29%** vs 0% | **39%** vs -31% | **0%** vs 100% | **0.53** vs 1.42 |
| factory_cell | 1 | 42% vs **100%** | 49% vs **100%** | 0% vs 0% | **0.03** vs 0.27 |
| factory_cell | 2 | 96% vs **100%** | 95% vs **100%** | 0% vs 0% | 0.27 vs 0.27 |

All runs on the same code (commit `511d3b4`). Better value in bold. Outcomes measured in the simulator over the hour after the page, against doing nothing from the same moment.
<!-- /SCOREBOARD -->

### Generalisation: systems nobody designed
<!-- GENERALIZATION -->
40 systems invented at random (seeds 2000+, never used during development), no tiers and no knowledge links. Engine crashes: **0**.

| Measure | Causal engine vs ML baseline (Granger root cause) |
|---|---|
| Discovery vs exact truth (precision / recall / ancestral precision) | 0.92 / 0.79 / 0.94 (ML has no graph) |
| One shot, fixable incidents (n = 17): picked an effective lever | 82% vs 82% |
| One shot, fixable: avoided at least half the failing minutes | **71%** vs 47% |
| One shot, fixable: mean failing minutes avoided | **64%** vs 42% |
| Closed loop (2 attempts), fixable: prevented | 47% vs 24% (Granger **65%**) |
| Closed loop (2 attempts), fixable: mean failing minutes avoided | 69% vs 44% (Granger **86%**) |
| Closed loop (2 attempts), fixable: mean cost of the changes | **0.71** vs 0.94 (Granger 1.05) |
| Closed loop (2 attempts), fixable: cost per incident prevented | **1.52** vs 3.98 (Granger 1.62) |
| Closed loop (2 attempts), all incidents: prevented | 20% vs 10% (Granger **28%**) |
| Closed loop (2 attempts), all incidents: mean failing minutes avoided | 32% vs 22% (Granger **41%**) |
| Closed loop (2 attempts), all incidents: mean cost of the changes | **0.48** vs 0.91 (Granger 0.88) |
| Closed loop (2 attempts), all incidents: cost per incident prevented | **2.40** vs 9.13 (Granger 3.20) |
| Unexplained links flagged (hidden cause or missed link) | 8 in 6 systems; 8 genuinely related in the true wiring |
| Not fixable by one lever (n = 23): engine abstained | 11 |

Granger root cause moves its lever by the full allowed step every time; the engine looks for the smallest change that brings the forecast risk under target. Read prevention together with cost. Costs are in the spec's units: cost per unit of each lever's range.

<!-- /GENERALIZATION -->

### Harder data: a second, independent generator
<!-- HARD -->
59 systems from a second generator written separately from the first one and from the engine (`sim/domains/hard_system.py`): each draws a random mix of heavy-tailed noise, interactions and thresholds, delays up to 5 steps, feedback loops, a mid-history regime change, extreme scales, missing data with an outage, and 30 s or hourly steps. Engine crashes: **0**.

| Seed block | Systems | Crashes | Ancestral precision | Recall | Closed loop prevented: causal vs ML | Failing minutes avoided |
|---|---|---|---|---|---|---|
| 5000 | 20 | 0 | 0.91 | 0.75 | **25%** vs 10% | **42%** vs 22% |
| 6000 | 19 | 0 | 0.94 | 0.85 | **32%** vs 16% | **34%** vs 18% |
| 7000 | 20 | 0 | 0.94 | 0.81 | **20%** vs 15% | **34%** vs 30% |
| **All** | 59 | 0 | 0.93 | 0.81 | **25%** vs 14% | **37%** vs 24% |

95% bootstrap intervals over systems: causal prevented 15%–37%, ML 5%–22%, lead +5% to +20%. Granger root cause, same loop: prevented 25%, minutes avoided 38%. Mean cost of the changes: causal 0.51, ML 1.01, Granger 0.81. All incidents count, including those no single lever can fix (the engine is expected to abstain).

| Complication | Systems with it | Ancestral precision with / without | Causal prevented with / without | ML prevented with / without |
|---|---|---|---|---|
| feedback | 33 | 0.96 / 0.90 | 18% / 35% | 9% / 19% |
| heavy tails | 28 | 0.90 / 0.96 | 25% / 26% | 18% / 10% |
| interactions | 24 | 0.92 / 0.94 | 21% / 29% | 8% / 17% |
| long delays | 31 | 0.93 / 0.93 | 32% / 18% | 16% / 11% |
| missing | 25 | 0.93 / 0.93 | 36% / 18% | 16% / 12% |
| regime change | 36 | 0.92 / 0.95 | 28% / 22% | 14% / 13% |
| scales | 29 | 0.91 / 0.95 | 24% / 27% | 14% / 13% |
| time step | 30 | 0.90 / 0.96 | 23% / 28% | 13% / 14% |
<!-- /HARD -->

### Noticing when the system changes
<!-- DRIFT -->
A new cause-and-effect link is switched on and the system runs 6 more hours (`scripts/measure_drift.py`).

| Systems | New link found | Unchanged runs that raised a false link |
|---|---|---|
| Invented (random generator) | 28 of 30 | 2 of 30 |
| Demo systems (cloud rewire; cloud and factory unchanged runs) | 3 of 3 | 0 of 6 |

On the unchanged demo runs the same check also caught 3 real links that the first graph had missed.
<!-- /DRIFT -->

### Real data: server monitoring (root cause only)
Server Machine Dataset (SMD; NetManAIOps, MIT licence): real metrics from 12 servers of a large internet company, one
reading a minute, with 147 labelled incidents and, for each, the metrics the operators marked as involved (a median of
4 out of about 30). The data has no settings to change, so no fix can be tested; it tests the first half of the
engine's incident work: where is the problem? The unchanged engine learned each server's causal graph from 8,000
normal minutes (28-34 metrics, 47 s to 16 min on 2 cores; 0 crashes), then named a root for each incident with its
own rule (among abnormal metrics, one with no abnormal cause in the graph).

| Root named for each incident | Engine's causal rule | Most abnormal metric |
|---|---|---|
| Top pick is a labelled metric | 46% | **63%** |
| One of the top 3 is labelled | 73% | **83%** |

On these labels the simple rule wins: the engine's rule often passes over the most abnormal metric because the
learned graph draws a cause for it. Reported as measured; `uv run python ../scripts/real_smd.py --smd <path>`
(`docs/results/real_smd.json`).

### How it scales
<!-- BENCHMARK -->
| Variables | Discovery (s) | Model fit (s) | Recommendation (s) | Precision | Recall | Ancestral precision |
|---|---|---|---|---|---|---|
| 10 | 1.7 | 4.4 | 1.6 | 0.85 | 0.90 | 0.85 |
| 20 | 20.9 | 10.9 | 3.5 | 0.83 | 0.78 | 0.86 |
| 30 | 41.0 | 16.0 | 6.3 | 0.77 | 0.86 | 0.83 |
| 40 | 78.3 | 23.2 | 15.0 | 0.85 | 0.89 | 0.88 |

Random systems, 3 per size, same history length; machine: x86_64, Linux.
<!-- /BENCHMARK -->

### Under load
<!-- STRESS -->
| Test | Result |
|---|---|
| Upload 20,000 rows x 40 columns (15.0 MB CSV) | first graph after 105 s, recommendation returned, peak memory 411 MB |
| 4 sessions at once (what-ifs and a recommendation each) | all answered OK; what-if median 1.3 s, recommendation median 10 s (max 22 s) |
| One session past the limit | the least recently used session is closed; its next request gets a clean `unknown_session` and the web app starts a fresh one |
| 300 s soak at 30x speed | memory 314 to 359 MB, 4 graph revisions |
| Hostile input on every route (`tests/api/test_fuzz.py`) | no 500s; errors in the contract's shape |
<!-- /STRESS -->

**Honest limits.** Discovery uses a linear independence test: when an effect runs through a nonlinear mediator it
can also draw a shortcut link (8 of the 9 extra links on the cloud history are such real indirect effects; strict
precision 0.52, ancestral 0.91). PCMCI+ assumes no hidden causes: a weak hidden factor is flagged as an unexplained
link, a moderate one shows as "linked, direction unknown", a strong one is drawn as a direct link. Three "capacity knob affects its own latency" links are given as engineering knowledge
(rarely-changed knobs cannot be identified reliably from observational data; five discovery methods were tried).
They are labelled in the UI and excluded from discovery scores. The first fix can be undersized; the closed loop
corrects it by moving the same lever at least as far again. A slowly degrading hidden part (the factory's coolant
pump) is invisible until its symptoms show, so when asked once at the page the engine can rightly forecast no
failure in the next 15 minutes and stay silent; watching every few minutes, it acts as the failure begins (see the
monitoring table). DB saturation faults are predicted less accurately than payment faults. Discovery cost grows with the
number of variables; for thousands of metrics, discover per service and then across services.

## How it works
Plain-language walkthrough with file pointers: **[docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md)**.

```
 YAML spec + time series + events
        │
  ingest ─► discovery (PCMCI+) ─► confidence (block bootstrap) ─► structural equations (multi-step selected)
                                                                          │
                     ┌────────────────────────┬───────────────────────────┤
                 what-if (do())       recommender (min cost, robust,   ML baseline
                                      abstain, active-incident RCA)    (LightGBM+SHAP)
                                                │
                                verify in simulator ─► learn (edge reliability + size of the next move)
                                                │
                                 FastAPI + SSE ─► React control room
```

| Folder | What |
|---|---|
| `backend/src/causaltwin/engine/` | domain-agnostic engine; never imports the simulator (enforced by `tests/test_boundaries.py`) |
| `backend/src/causaltwin/sim/` | simulators with hidden ground truth (`docs/hidden-truth-cloud.md`) |
| `backend/src/causaltwin/evaluate/` | truth scoring, verification, scoreboard |
| `backend/src/causaltwin/api/` | FastAPI server (contract: `docs/api-contract.md`, `docs/openapi.json`) |
| `specs/` | system specs: adding a domain = adding a YAML file |
| `web/` | React control room (design system: `docs/design-system.md`) |
| `fixtures/` | a session recorded from the real engine (`scripts/record_session.py`) |

## Judging criteria
| Criterion | Where to look |
|---|---|
| Technical implementation (25%) | causal discovery with priors and bootstrap confidence, structural model selected on multi-step accuracy, robust minimum-cost search, root-cause localisation, refutation checks on every fix (placebo, half-data), links confirmed by intervention, detection of a system that changed how it works, unexplained-link check, event logs and mixed sampling rates, typed API with SSE, fuzzed and stress-tested, CI, 150+ tests |
| Innovation & originality (20%) | ML-vs-causal side by side; closed loop that learns both which links to trust and how far to move a lever when a fix falls short; honest abstain; active-incident mode; pulse along real causal delays; invent-a-system playground with an answer key |
| Problem solving & impact (20%) | the scoreboards (two domains, several histories) against two baselines (ML + SHAP, Granger root cause), the generalisation test on random systems and on a second, harder generator with 95% intervals: prevented incidents, minutes avoided and wrong-lever rate, judged by ground truth, including where the baselines win |
| User experience (15%) | control-room UI, story mode, what-if sliders with forecast bands, bring-your-own-data builder, break-it mode, incident report, colour = meaning, keyboard + reduced motion |
| Scalability & feasibility (10%) | domain = YAML spec; the unchanged engine runs a factory cell and systems nobody designed (two generators, 30 s to hourly steps, scales from thousandths to millions, missing data); 20,000 x 40 uploads; several users at once; API-first; honest limits |
| Presentation (10%) | `docs/HOW_IT_WORKS.md`, this README, demo video |

## Author

Abhinay Palle ([@abhinay-25](https://github.com/abhinay-25)). Released under the MIT licence (`LICENSE`).

## Third-party technology and AI assistance (disclosure)
Open-source libraries: Tigramite (PCMCI+), scikit-learn, LightGBM, SHAP, NumPy, pandas, SciPy, joblib,
threadpoolctl, FastAPI, Pydantic, sse-starlette, uvicorn, structlog, Matplotlib (simulator plots only), React, Vite,
Tailwind CSS, React Flow (xyflow), ELK.js, Radix UI, TanStack Query, Zustand, Barlow fonts (SIL OFL). Data: the
simulators in this repo, plus the Server Machine Dataset (NetManAIOps, MIT licence) for the real-data check, which
is downloaded separately and not redistributed here.
No LLM or external AI API is used at runtime (zero tokens). The project was built during the hackathon with
AI-assisted development (Claude, credited as co-author on the commits); design decisions and their reasons are
logged in `docs/DECISIONS.md`.
