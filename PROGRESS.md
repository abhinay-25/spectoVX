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
| T02 | Simulator engine + cloud checkout domain | must | todo | |
| T03 | API contract + fixtures (unblocks web) | must | todo | |
| T04 | Causal discovery + confidence + ground-truth scoring | must | todo | |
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
- Date/time: 2026-12-03 20:30 IST
- Task: T00
- Done: uv backend (Python 3.11, all deps), engine/sim/api/evaluate packages, boundary test, smoke test (PCMCI+ recovers toy chain), Vite React TS web with all deps, Tailwind v4 plugin, docker-compose + Dockerfiles, Makefile.
- Half-done: none.
- Next exact step: T01 system spec.
- Files touched: backend/*, web/*, docker-compose.yml, Makefile, .gitignore
- Test output summary: backend pytest 3 passed; web typecheck, build, lint (oxlint) clean.

## Known issues / open questions
-

## Real results (only numbers produced by code that ran)
| Metric | Value | Command that produced it |
|---|---|---|
