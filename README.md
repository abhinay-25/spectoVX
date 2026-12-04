# CausalTwin

**AI that discovers why a system is failing, and the smallest change that stops it.**
SNH'26, AI track, challenge SNH-AI-01 (CausalTwin: AI that discovers why a system is failing).

Most AI predicts *what* will fail. CausalTwin learns *why*: it discovers a cause-and-effect graph from monitoring
data, simulates "what if I change X?", recommends the cheapest change to a controllable lever that brings failure
risk under target, says how sure it is (and abstains when it is not), then checks the result and learns from it.
A normal ML model (LightGBM + SHAP) runs beside it to show why prediction is not enough.

![Control room](docs/img/ui_recommendation.png)

**Apply fix**: the change travels along the real causes with their real delays, and the risk falls when it reaches
failure (recorded session, real engine output).

![The fix travelling along the causal path](docs/img/fix_pulse.gif)

## Run it in 2 minutes

Needs Python 3.11 with [uv](https://docs.astral.sh/uv/), and Node 20+ with pnpm.

```bash
# engine + API tests (fast suite, ~2 min)
cd backend && uv sync && uv run pytest

# the full end-to-end suite (real scenarios, ~15 min)
uv run pytest -m slow

# live demo: API + web
uv run uvicorn causaltwin.api.main:app --port 8000        # terminal 1 (learns the graph in ~1 min)
pnpm -C web install && VITE_API_MODE=live pnpm -C web dev # terminal 2, open http://localhost:5173

# no backend? the web also runs on a session recorded from the real engine
pnpm -C web dev
```
Or everything at once: `docker compose up --build`.

## What you will see
1. Checkout is failing at the dinner rush. The graph shows what causes what, with delays and confidence.
2. **Find the fix.** The engine: *payment replicas 5 to 7*, with the causal path and how sure it is (78%).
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
   respond. **Download incident report** turns a session into a postmortem.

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

| Domain | History (seed) | Incidents that hurt | Prevented: causal vs ML | Failing minutes avoided | Wrong lever |
|---|---|---|---|---|---|
| cloud_checkout | 1 | 20 | **65%** vs 0% | **69%** vs 0% | **11%** vs 100% |
| cloud_checkout | 2 | 12 | 8% vs **42%** | **47%** vs 45% | **0%** vs 46% |
| cloud_checkout | 3 | 17 | **29%** vs 6% | **39%** vs 1% | **0%** vs 88% |
| factory_cell | 1 | 12 | 42% vs **92%** | 49% vs **92%** | 0% vs 0% |
| factory_cell | 2 | 24 | 96% vs **100%** | 95% vs **100%** | 0% vs 0% |

**Monitoring protocol**: each method is consulted every 4 minutes for 40 minutes after the page and may make at most two changes. The engine may answer "not yet" until its risk forecast crosses the target (this is how the live control room works). The ML baseline proposes a fix whenever it is asked, so its numbers are the same as above.

| Domain | History (seed) | Incidents that hurt | Prevented: causal vs ML | Failing minutes avoided | Wrong lever |
|---|---|---|---|---|---|
| cloud_checkout | 1 | 20 | **75%** vs 0% | **77%** vs 0% | **10%** vs 100% |
| cloud_checkout | 2 | 12 | 25% vs **42%** | **52%** vs 45% | **9%** vs 46% |
| cloud_checkout | 3 | 17 | **35%** vs 6% | **58%** vs 1% | **0%** vs 88% |
| factory_cell | 1 | 12 | 92% vs 92% | **97%** vs 92% | 0% vs 0% |
| factory_cell | 2 | 24 | 100% vs 100% | 100% vs 100% | 0% vs 0% |

All runs on the same code (commit `8a4f3c9`). Better value in bold. Outcomes measured in the simulator over the hour after the page, against doing nothing from the same moment.
<!-- /SCOREBOARD -->

### Generalisation: systems nobody designed
<!-- GENERALIZATION -->
40 systems invented at random (seeds 2000+, never used during development), no tiers and no knowledge links. Engine crashes: **0**.

| Measure | Causal engine vs ML baseline |
|---|---|
| Discovery vs exact truth (precision / recall / ancestral precision) | 0.92 / 0.79 / 0.94 (ML has no graph) |
| One shot, fixable incidents (n = 17): picked an effective lever | 82% vs 82% |
| One shot, fixable: avoided at least half the failing minutes | **71%** vs 47% |
| One shot, fixable: mean failing minutes avoided | **64%** vs 42% |
| Closed loop (2 attempts), fixable: prevented | **47%** vs 24% |
| Closed loop (2 attempts), fixable: mean failing minutes avoided | **69%** vs 44% |
| Closed loop (2 attempts), all incidents: prevented | **20%** vs 10% |
| Closed loop (2 attempts), all incidents: mean failing minutes avoided | **32%** vs 22% |
| Unexplained links flagged (hidden cause or missed link) | 8 in 6 systems; 8 genuinely related in the true wiring |
| Not fixable by one lever (n = 23): engine abstained | 11 |

<!-- /GENERALIZATION -->

### How it scales
<!-- BENCHMARK -->
| Variables | Discovery (s) | Model fit (s) | Recommendation (s) | Precision | Recall | Ancestral precision |
|---|---|---|---|---|---|---|
| 10 | 1.71 | 4.93 | 1.35 | 0.85 | 0.90 | 0.85 |
| 20 | 21.627 | 11.567 | 2.433 | 0.83 | 0.78 | 0.86 |
| 30 | 42.753 | 18.627 | 6.62 | 0.77 | 0.86 | 0.83 |
| 40 | 83.31 | 23.267 | 15.953 | 0.85 | 0.89 | 0.88 |

Random systems, 3 per size, same history length; machine: x86_64, Linux.
<!-- /BENCHMARK -->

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
| Technical implementation (25%) | causal discovery with priors and bootstrap confidence, structural model selected on multi-step accuracy, robust minimum-cost search, root-cause localisation, refutation checks on every fix (placebo, half-data), unexplained-link check, messy-data hardening, typed API with SSE, CI, 140+ tests |
| Innovation & originality (20%) | ML-vs-causal side by side; closed loop that learns both which links to trust and how far to move a lever when a fix falls short; honest abstain; active-incident mode; pulse along real causal delays; invent-a-system playground with an answer key |
| Problem solving & impact (20%) | the scoreboards (two domains, several histories) and the generalisation test on random systems: prevented incidents, minutes avoided and wrong-lever rate against a strong ML baseline, judged by ground truth, including where ML wins |
| User experience (15%) | control-room UI, story mode, what-if sliders with forecast bands, bring-your-own-data builder, break-it mode, incident report, colour = meaning, keyboard + reduced motion |
| Scalability & feasibility (10%) | domain = YAML spec; the unchanged engine runs a factory cell and systems nobody designed; API-first; honest limits |
| Presentation (10%) | `docs/HOW_IT_WORKS.md`, this README, demo video |

## Third-party technology and AI assistance (disclosure)
Open-source libraries: Tigramite (PCMCI+), scikit-learn, LightGBM, SHAP, NumPy, pandas, SciPy, joblib,
threadpoolctl, FastAPI, Pydantic, sse-starlette, uvicorn, structlog, Matplotlib (simulator plots only), React, Vite,
Tailwind CSS, React Flow (xyflow), ELK.js, Radix UI, TanStack Query, Zustand, Barlow fonts (SIL OFL). Data: all data is generated by the simulators in this repo (no external datasets).
No LLM or external AI API is used at runtime (zero tokens). The project was built during the hackathon with
AI-assisted development (Claude); design decisions and their reasons are logged in `DECISIONS.md`, progress in
`docs/build/PROGRESS.md` (the build plan and task prompts are in `docs/build/`).
