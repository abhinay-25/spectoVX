# T19 — OPTIONAL: "Explain to me" button (LLM explains, never decides)

**Tier:** optional — start only if T08, T13, T17 and T18 are done or safe · **Estimate:** 1.5 h
**Depends on:** T07 (audit trace), T09, T12 · **Needs from human:** LLM provider choice + API key (NEEDS_FROM_HUMAN #10)

## Goal
One button on the recommendation panel that turns the engine's structured audit trace into a short plain-English
explanation for a non-expert. The LLM only rephrases what the engine already decided. It adds no facts, no numbers,
no new recommendations.

## Read first
CLAUDE.md, docs/design-system.md (Copy), engine/recommend.py (audit trace), DECISIONS.md.

## Build
- `api/explain.py`: `POST /sessions/{sid}/explain` body `{ recommendation_id }` → `{ text, generated: true, model,
  input_tokens, output_tokens, latency_ms, grounded: bool }`. Add to docs/api-contract.md first.
- Provider-agnostic adapter (`ExplainProvider` interface) with one implementation for the provider the human
  chooses. Key from env only (`EXPLAIN_API_KEY`, `EXPLAIN_MODEL`); never commit keys; `.env.example` only.
  Do not guess model names or SDK calls — read the provider's docs or ask the human.
- Prompt: system message says "Rephrase the provided causal analysis for an on-call engineer in at most 80 words.
  Use only facts and numbers present in the JSON. Do not recommend anything not in it. Mention the confidence
  and any warning." User message = the audit trace JSON only.
- **Grounding check:** extract every number and variable name from the output; each must appear in the input JSON
  (allow formatting differences like 0.48 ↔ 48%). If the check fails, retry once; if it fails again, show the
  deterministic template explanation instead and set `grounded: false`.
- No key configured → button still works using the deterministic template, labelled "Template explanation".
- Cache by recommendation id. Timeout 10 s with a clear error message.
- Log token usage and latency per call to `docs/results/explain_usage.json` (feeds the AI checklist token row).
- UI: secondary text button "Explain to me" under "Why this fix". Result appears inline with a small label
  "Generated explanation" and hatched left border (design rule: AI-inferred = hatched). Never orange, never cobalt.

## Acceptance checks
- Tests: grounding check rejects an output containing a number not in the input; template fallback works with no key.
- 3 real explanations for 3 scenarios recorded with token counts in PROGRESS.md "Real results".

## Hand-off
Update T18 checklist: token usage row = numbers from explain_usage.json (core engine still 0 tokens).
Commit `T19: explain button`.
