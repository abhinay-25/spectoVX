# T17 — Deploy, README, demo script, final QA

**Tier:** must (never cut) · **Estimate:** 3 h · **Depends on:** everything that made it

## Read first
CLAUDE.md, PROGRESS.md (Real results), NEEDS_FROM_HUMAN.md (submission requirements — if still open, ask now).

## Build
1. **Deploy** (needs accounts from the human — ask, never guess credentials): backend container to Azure App
   Service (or Railway), web to Vercel with `VITE_API_MODE=live` + API URL. Demo scenario pre-warmed on boot.
   Fallback: if the live API is down during judging, the web automatically switches to a recorded-session mode
   using real exported outputs (export them now from the live engine, NOT the hand-made fixtures), with a small
   "Recorded session" label.
2. **README** (judges may only read this + watch the video):
   problem in 2 sentences → 20-second GIF of the signature moment → results table (truth F1, scoreboard prevented
   and wrong-lever rates, AUC of baseline, runtime) with the command that produced each → architecture diagram →
   how it maps to the 6 judging criteria → how to run (one command) → honest limits → what's next.
   Every number from PROGRESS.md "Real results"; none typed by hand.
3. **Demo script** `docs/demo-script.md`, 3:30–4:00 (form limit is 5 min; leave buffer). Base flow: 0:00 the problem (failure on screen) · 0:20 ML blames
   replicas · 0:45 causal graph shows why · 1:10 Apply fix pulse vs ML fix · 1:45 scoreboard · 2:10 Break-it or
   second domain · 2:40 how it scales + close. Rehearse it against the deployed app.
4. **Media prompts for the human** — `docs/media-prompts.md`: prompts for a 5–8 s intro clip (an on-call engineer
   at night, phone lighting up, food-delivery rush) and one title card, styled to the palette
   (#E6EBEF, #17283A, #1F4FD1, #F2610C). For the video only, never inside the app. Ask the human to generate them.
5. **Final QA checklist:** fresh clone → one command runs; all tests green; no `_fixture` data in live mode;
   no console errors; Lighthouse accessibility ≥ 90; demo scenario identical on 3 runs; links in README work.

## Hand-off
PROGRESS.md final status. Commit `T17: ship`. Tag `v1.0-submission`.
