# How CausalTwin works (plain language)

Read this before any demo or Q&A. Every step names the file that does it, so you can open the code and point.

## The one-sentence idea
Most AI predicts *what* will fail. CausalTwin learns *why* it fails, tests "what if I change X?", recommends the
cheapest change that actually prevents the failure, says how sure it is, and checks the result afterwards.

## The pipeline, step by step

### 1. Describe the system once (YAML spec) — `specs/cloud_checkout.yaml`, `engine/spec.py`
A spec lists every variable and its role: **exogenous** (you can't change it, e.g. traffic), **controllable**
(a lever: replicas, pool size, cache TTL, each with bounds and a cost), or **measured** (latencies, error rate).
It also lists events (deploys, cache flushes) and defines failure (p99 > 800 ms or errors > 2%).
Optional knowledge: same-minute ordering ("tiers") and a few engineering facts ("capacity knob → its latency").
The engine has no domain-specific code: a new system is a new YAML file.

### 2. Clean the data — `engine/ingest.py`
Aligns the time series, fills short gaps, turns events into 0/1 series, log-transforms skewed positive values
(latencies behave multiplicatively), standardises, and warns about anything that limits learning
(e.g. "this lever changed fewer than 5 times").

### 3. Discover cause and effect — `engine/discovery.py`
**PCMCI+** (from the open-source Tigramite library) tests, for every pair of variables and every delay up to
5 minutes, whether one still predicts the other after accounting for everything else that could explain it.
Links that survive are causal candidates, with a direction and a delay ("payment replicas → payment latency,
1 minute"). Strong correlations that do **not** survive are kept separately as "only correlated": those are what a
normal ML model latches onto.

### 4. How sure are we about each link? — `engine/confidence.py`
We re-run discovery 10–50 times on resampled copies of the history (blocks of 6 hours, so time order is kept).
"48/50" means the link reappeared in 48 of 50 re-runs.

### 5. Learn how strong each effect is — `engine/scm.py`
For each variable we fit an equation from its causes (linear or gradient boosting, in log or original units).
We choose the equation by how well it **forecasts 8 minutes ahead**, weighting minutes near failure 10×,
because that is what it is used for. Unexplained deviations (an ongoing incident) persist in the forecast.

### 6. What if? — `engine/whatif.py`
`do(payment_replicas = 9)`: we force that variable to 9 and simulate the system forward 200 times with random
noise, using the learned equations. Risk = share of simulations that fail in the next 15 minutes
(ignoring the first 2 minutes, before any fix can act).

### 7. Recommend the smallest fix — `engine/recommend.py`
Only levers with a causal path to failure are considered. For each, we search for the smallest change that
brings risk under 20%. A fix must still work if the model is somewhat wrong (we also test it with wider noise and
with a pessimistic member of an ensemble of models trained on resampled history).
**It abstains** (says "not enough evidence" with a next step) when no option works, confidence is low, or the
setting was never seen in the data.
**Before showing the top fix, it tries to knock it down.** Placebo: scramble the lever's history (in blocks) and
refit the equations on its path; a real effect should mostly vanish. Halves: refit on each half of history; the fix
should still help in both (a half in which the lever hardly moved is skipped, not failed). If a check fails,
confidence drops and the engine says why. A link you gave as knowledge is reported, never overruled.
**Active-incident mode:** if the system is failing *now* but the model expects it to recover by itself, we do not
believe that (in the past, people always stepped in, so history never shows "nobody acts"). The engine then finds
where the fire is (which variable is abnormal for this time of day, upstream of failure) and recommends the lever
that acts on it most directly, as a mitigation.

### 8. The normal-ML rival — `engine/baseline.py`
LightGBM predicts failure from all variables (it predicts well: AUC ≈ 0.86). SHAP says which variables matter
most. A team would take the top controllable one and move it the way SHAP suggests. In the demo it blames web
replicas (they rise because the autoscaler reacts to load) and says "reduce them": wrong.

### 9. Check and learn — `evaluate/verify.py`, `engine/learn.py`
In the simulator we apply the fix from the exact same moment and compare the next hour with doing nothing.
Each outcome teaches two things. First, each link the fix relied on gets a success/failure record, so future
confidence in it goes up or down. Second, if a change fell short of its forecast, the model has just been shown to be
over-optimistic about that lever right now, and a few new minutes of data will not change its mind. So the next
change to that lever, in the same direction, is at least as large again (like a thermostat that doubles its step
when the room does not warm). If the model now prefers another lever or the other direction, that still wins.
The recommendation says when this happened, and the incident report lists it.

### 10. Proof at scale — `evaluate/scoreboard.py`
Dozens of random incidents on two domains and several histories. A lever counts as "correct" only if, tried alone
in the true simulator, it avoids at least half the failing minutes. Two protocols are reported:
- **Paged**: both methods are asked 8 minutes after the fault starts and again 4 minutes later.
- **Monitoring**: both are consulted every 4 minutes for 40 minutes, at most two changes. The engine may say
  "not yet" (as the live risk gauge does). The ML model proposes a fix whenever it is asked, so its numbers do not
  change. This matters for slow faults: a coolant pump that wears out shows nothing at the page and fails 17-20
  minutes later, so "no failure in the next 15 minutes" is true at the page and wrong an hour later.

### 11. Systems nobody designed — `sim/domains/random_system.py`, `evaluate/generalization.py`
Random size, wiring, delays, nonlinear effects, levers, costs and failure rule; no hints. Discovery is graded
against the exact wiring, and each incident is replayed both as a single recommendation and as a closed loop. The
**Invent a system** button does the same live in the browser, with an answer key the engine never sees.

### 12. Unexplained links — `engine/hidden.py`
If the graph says two variables do not affect each other, what each one's equation leaves unexplained should not
move together. When it does, something outside the graph links them: a hidden common cause (a factor not in the
data) or a link discovery missed. Shown as a dotted line, never used to recommend. On the cloud simulator it finds
the hidden noisy-neighbour factor (web CPU and DB latency) on two of three histories; on random systems every pair
it flagged was genuinely related in the true wiring.

### 13. Your own data — `web/src/components/YourData.tsx`, `engine/ingest.py`
Upload a CSV, mark which columns you can change and when the system counts as failing. Text values, thousands
separators, yes/no events, infinities, gaps, duplicates, unsorted or jittered timestamps and finer sampling are
cleaned (and reported); coarser sampling and unusable columns are refused with the fix. There is no simulator behind
your data, so the fix is not "applied": the engine tells you to test it in a controlled way first.

### 14. Incident report — `web/src/lib/report.ts`
One click turns the session into a postmortem: what failed, the causal path, what the ML model would have done,
the fix, the verified outcome, what was learned, and the audit trail. Every number comes from the session.

### 15. Saying it like the problem statement — `engine/recommend.py` (`lever_report`)
Every lever is tried at its best allowed setting, so the fix panel can say what each would do: "Raising payment
replicas by 40% is predicted to cut failure risk from 100% to 0%, while changing web replicas, DB pool size or cache
TTL produces negligible improvement." Negligible means it lowers the risk by less than 5 points.

### 16. What else moves — `engine/whatif.py` (`downstream`)
A what-if forecasts every variable twice, with and without the change, on the same random numbers. A variable the
lever cannot reach comes out exactly unchanged, so the graph can tag each node with its forecast or "no change":
the difference between a downstream effect and something that merely moves with the lever in the data.

### 17. Links confirmed by intervention — `engine/interventions.py`
Discovery reads cause and effect from patterns. A change somebody made to a lever is different in kind: it is an
experiment. For each lever link, clean past changes (no other lever touched nearby, nothing going wrong beforehand)
are checked: did the effect move the way the link says? A link with enough agreeing changes gets a ✓. Each fix you
apply and verify counts as one more experiment on the links it moved.

### 18. Noticing that the system changed — `engine/drift.py`
Systems change how they work (a deploy adds a dependency). Re-learning on all history hides that for days; learning
on only the last hours forgets every link whose cause did not move lately. So the engine keeps its equations and asks
each one: is what you cannot explain lately predicted by something you do not use? A clear, new, time-ordered link
is added to the graph (drawn as "new lately") and to the equation. Try it: **Break something → the system starts
working differently**.

### 19. Two rivals and harder data — `engine/granger.py`, `sim/domains/hard_system.py`
Besides the ML model, a Granger root-cause baseline (the time-series analyst's answer) runs on every scoreboard. A
second generator, written separately, makes systems with heavy-tailed noise, interactions, long delays, feedback
loops, a change of behaviour mid-history, extreme scales, missing data and 30-second or hourly steps.

### 20. Mixed inputs — `api/heterogeneous.py`
An event log (time, event, at any moments) can be uploaded beside the readings and is placed on their time grid; a
sensor read every few steps is held at its last reading until the next.

### The simulator (where ground truth comes from) — `sim/`
A small, realistic model of a food-delivery checkout: daily traffic, an autoscaler, on-call engineers who react,
5 fault types, and a hidden factor (noisy-neighbour host contention) that is never exported. The engine never
reads its code or truth (a test enforces this: `tests/test_boundaries.py`).

## Questions judges are likely to ask (and honest answers)
**"You designed the simulator, so of course you find the answer."** The engine never sees the hidden rules
(enforced by a test), it misses some links (we report recall 0.67 and strict precision 0.55), and the scoreboard
runs random incidents on several histories, including ones where we lose.

**"Why not just use an LLM?"** An LLM gives a fluent guess. This system estimates effects from data, tests fixes,
says how sure it is, and runs offline at zero token cost.

**"Is it really general?"** The engine reads a YAML spec; nothing in `engine/` mentions clouds or payments.
A second domain (factory machine) uses the same engine unchanged, and so do 40 random systems nobody designed
(press **Invent a system** to make a new one).

**"Where does it lose?"** On some histories the ML model happens to blame a real lever and sizes it boldly (cloud
history 2), and under the paged protocol the engine stays silent on slow hidden faults that have not shown symptoms
yet (factory history 1). Both are in the published tables, next to the monitoring results.

**"Which links did you give it?"** Three "capacity knob → its latency" facts, labelled "from your knowledge" in
the UI and excluded from the accuracy scores. We tried five methods to discover them first; rarely-changed knobs
cannot be identified reliably from observational data. That is an honest limitation of causal discovery.

**"Is the graph really dynamic?"** It is re-learned on a schedule, refit after every fix, and a targeted check
notices new links: on 30 invented systems it found 28 of 30 links switched on mid-run, with false links in 2 of 30
unchanged runs. A slowly drifting new cause is not caught by that check (stated in docs/DECISIONS.md).

**"Does it scale?"** Discovery cost grows with the number of variables and the lag window; see the README's honest
limits. A 20,000-row, 40-column upload reaches its first graph in under two minutes on two cores.
For thousands of metrics: discover per service, then across services.

**"What did you build vs use?"** Libraries: Tigramite (PCMCI+), scikit-learn, LightGBM, SHAP, FastAPI,
React, React Flow, ELK. Everything else (spec, simulator, recommender, active-incident logic, learning loop,
scoreboard, UI) was built for this hackathon, with AI-assisted development (disclosed in the README).
