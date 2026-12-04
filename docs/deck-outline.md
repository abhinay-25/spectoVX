# Deck outline (organisers' fixed order; every number from docs/results/)

## 1. Basic information
CausalTwin: AI that finds why a system is failing, and the smallest change that stops it.
Name, Registration ID, Project ID (from the participant). Track: AI. Challenge: SNH-AI-01.
Links: GitHub repository, recorded live page.

## 2. Problem and context
- When checkout fails at the dinner rush, the on-call engineer has minutes. Dashboards and predictive models say
  what will fail, not why.
- Predictive models learn correlation: in our demo the ML model predicts the failure well (AUC 0.86) and blames web
  replicas, a variable that only moves with load. Its fix makes things worse.
- Users: site reliability and on-call engineers, plant reliability engineers, anyone running a system with
  settings they can change and failures they must prevent.

## 3. Solution overview
Pipeline picture: monitoring history + YAML spec → causal graph → what-if simulation → smallest fix (checked,
with confidence, or abstain) → apply, verify, learn. Built 3-6 Dec 2026 (commit history).
Key technologies: Tigramite PCMCI+, scikit-learn, LightGBM + SHAP baseline, FastAPI + SSE, React control room.

## 4. AI approach
1. Causal discovery (PCMCI+): which variable drives which, with delays; spec rules rule out impossible links.
2. Confidence: every link re-tested on resampled history (block bootstrap).
3. Unexplained links: pairs that move together beyond the graph (hidden cause or missed link).
4. Structural equations, one per variable, chosen on multi-step forecast accuracy.
5. What-if (do-calculus by simulation): forecast failure risk under any change.
6. Recommender: cheapest change to a controllable variable that brings risk under target; robust to model error;
   refutation checks (placebo, half the data); abstains when evidence is weak.
7. Closed loop: verify the outcome, adjust trust in each link and the size of the next move.
8. Correlation vs intervention: past lever changes and every verified fix are experiments; links they confirm get a ✓.
9. A changing system: a targeted check notices links that appeared lately and redraws the graph with what changed.
10. Downstream effects: every node's forecast under the change, or "no change" where the lever cannot reach.
11. Baselines for comparison: LightGBM + SHAP and its naive fix; Granger root cause.
No LLM, 0 tokens, CPU only.

## 5. Impact and demo summary
- Demo: engine's fix payment replicas 5 to 7, failing minutes in the next hour 41 to 2; ML's fix 41 to 58.
- Scoreboards, judged by the simulator's hidden truth, both protocols, ML's wins shown as plainly as ours.
- 40 systems nobody designed: closed loop prevents 47% of fixable incidents vs 24% for ML; 0 crashes;
  94% of found links are real effects.
- Harder data from a second, independent generator (heavy tails, interactions, feedback, regime change, scales,
  missing data, 30 s and hourly steps): 3 seed blocks with 95% intervals (docs/results/generalization_hard.md).
- Honest about trade-offs: Granger moves levers by their full step and prevents more on random systems, at a
  higher cost; the engine looks for the smallest change (cost columns in every table).
- The example sentence from the problem statement, written by the engine from its own numbers.
- Works on any system: YAML spec, factory cell on the same code, bring-your-own CSV plus event log,
  invent-a-system answer key, change-how-it-works mode.
- Watch for: the orange pulse travelling the real causal path, and the risk falling when it arrives.

## 6. AI checklist
Table from docs/results/ai-checklist.json (models, datasets, fine-tuning, training time, tokens, latency per
scenario, memory, hardware, vector DB, pipeline).
