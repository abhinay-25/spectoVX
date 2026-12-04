# T15 — Second domain, Break-it mode, CSV upload (proves "generic")

**Tier:** should (second domain, Break-it) / stretch (CSV) · **Estimate:** 3 h · **Depends on:** T09, T13

## Goal
Show the same engine, unchanged, working on a different system, and let a judge try to break it.

## Build
1. **Factory cell domain** — `specs/factory_cell.yaml` + `sim/domains/factory_cell.py`, ~7 variables:
   ambient_temp_c (exogenous), spindle_speed_rpm, feed_rate, coolant_flow_lpm (controllable),
   spindle_temp_c, vibration_mm_s, tool_wear (measured), latent coolant_pump_health (not exported).
   Trap: vibration is an *effect* of temperature but the strongest predictor. Fault: pump degradation.
   Reuse `StructuralSimulator`. **Zero changes to engine/** — if you need one, it is a design bug: fix it
   generically and note it in DECISIONS.md. Tests + truth score like T04.
2. **Break-it mode** (UI drawer + `POST /sessions/{sid}/break`): "Inject a fault" (choose type/time) and
   "Change a hidden rule" (e.g. remove payment_replicas→payment_latency, or add a new cause). The engine
   re-discovers on the next cycle; the graph history shows the change. Judges see it adapt.
3. **CSV upload** (stretch): drag a CSV → infer column types → small form to mark exogenous/controllable,
   bounds, cost, failure condition → generates a spec → discovery runs (no verify, no scoreboard: no simulator).
   Clear message that verification needs a simulator or real experiments.

## Acceptance checks
- Domain switcher changes everything; factory scenario runs end to end incl. verify.
- `git diff --stat` for this task shows no changes under `backend/src/causaltwin/engine/` (or a documented generic fix).

## Hand-off
Commit `T15: factory + break-it (+ csv)`.
