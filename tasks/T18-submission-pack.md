# T18 — Submission pack: deck, form text, AI checklist numbers

**Tier:** must (never cut) · **Estimate:** 2.5 h · **Depends on:** T17 (needs real numbers)

The submission form asks for: Registration ID, Project ID, full name, email, mobile, problem statement,
proposed solution (text), technologies used (text), **PPT as a Google Drive link (PDF ok, anyone with link can view)**,
**GitHub repo link**, **demo video link (max 5 min)**. Deadline: 6 Dec 2026 (exact time unknown — submit by noon).

## 1. Measure the AI checklist numbers (Claude Code does this)
`scripts/measure_checklist.py` → `docs/results/checklist.json` + markdown table. Run on the demo machine,
fixed seed, report median of 5 runs. Every value must come from this script:
- Models used: PCMCI+ (ParCorr), structural equations (Ridge / HistGradientBoosting per node), LightGBM baseline,
  Monte Carlo do() simulator, optional LPCMCI. Provider: open-source (tigramite, scikit-learn, LightGBM, DoWhy).
- Datasets: simulated cloud checkout (steps, variables, events, seeds, fault types) and factory cell; how generated.
- Fine-tuning: none (no pretrained models). Training time: discovery time, bootstrap time (n_boot), SCM fit time,
  LightGBM train time.
- Token usage: 0 for all scenarios — no LLM in the pipeline (state this as a design choice: no API cost, no
  hallucinated explanations, runs offline).
- End-to-end latency for 3 scenarios (payment slowdown, bad deploy, cache storm): data in → graph (cached and
  cold) → recommendation → verify. Report each stage.
- Hardware: CPU model, cores, RAM, peak memory (tracemalloc / psutil). GPU: none required. VRAM: n/a.
- Embedding/vector DB: none (not needed; explain why). Pipeline details: the architecture flow.

## 2. Form text drafts (Claude Code writes `docs/submission-text.md`)
- Problem statement: "SNH-AI-01 CausalTwin: AI that discovers why a system is failing."
- Proposed solution: ≤ 200 words, plain language, with 2 real numbers from the scoreboard.
- Technologies used: one line per layer (engine, backend, frontend, deploy).

## 3. The deck (built with Claude in chat from the real numbers, exported to PDF)
Order is fixed by the organisers' format page:
1. Basic information — full name, track (AI), project ID, project title.
2. Problem & context — problem, target users (SRE / on-call engineers, plant reliability engineers), why it
   matters (wrong fixes cost money and downtime), mapped challenge SNH-AI-01.
3. Solution overview — architecture diagram, key technologies, what was built during the hackathon (commit history dates).
4. AI approach (AI track block only) — causal discovery, structural causal model, do() simulation, ML baseline,
   bootstrap confidence, abstain; list each AI-powered component.
5. Impact & demo summary — scoreboard numbers, differentiators (closed loop verify, ML-vs-causal, hidden factor,
   domain-agnostic), demo flow and "what the jury should notice": the pulse moment.
6. AI checklist — the table from step 1.
Upload the PDF to Google Drive, set "Anyone with the link can view", test the link in a private window.

## 4. Video (max 5 min; aim 3:30–4:00)
Follow docs/demo-script.md, add the scoreboard and Break-it/second domain. Upload (YouTube unlisted or Drive,
anyone with link), test the link logged out.

## 5. Final check before pressing Submit
GitHub repo public (or access confirmed), README renders, all three links open logged out, IDs correct.
