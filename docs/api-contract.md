# API contract (v1)

Source of truth for backend responses and web TypeScript types. T03 turns this into Pydantic models,
generated OpenAPI, TS types and JSON fixtures. Change this file first, then code.

Base URL: `/api/v1`. All times ISO-8601 UTC. All errors: `{ "error": { "code": str, "message": str, "field": str|null, "hint": str|null } }`.

## Systems and scenarios
- `GET  /systems` → `[{ id, name, description, domain, n_variables, has_simulator }]`
- `POST /systems` (body: YAML spec text or JSON) → `{ id }` — validates spec, 422 with field-level errors.
- `GET  /systems/{system_id}` → `SystemSpec`
- `GET  /systems/{system_id}/scenarios` → `[{ id, name, description, fault }]` (simulator domains only)
- `POST /systems/{system_id}/sessions` body `{ scenario_id, seed }` → `{ session_id }` — starts a simulated run (history + live). For an uploaded system, `scenario_id: "your-data"` rebuilds a session from its stored data (kept across restarts).
- `POST /systems/{system_id}/data` (multipart: `file` = readings CSV; optional `events` = event log CSV with `time, event` rows at any moments, placed on the readings' grid; columns read less often than the time step are held between readings) → `{ session_id, rows, columns, warnings[] }`

## Live stream
- `GET /sessions/{sid}/stream` (SSE). Events:
  - `tick` `{ t, time, values: {var: number}, events: [name] }` (1 per simulated step, throttled to ≤10/s)
  - `graph` `CausalGraph` (when a new revision is ready)
  - `risk` `{ t, risk, horizon_steps }`
  - `job` `{ job_id, kind, status: queued|running|done|failed, progress: 0..1, message }`

## Engine
- `POST /sessions/{sid}/discover` body `{ tau_max?, alpha?, n_boot? }` → `{ job_id }`
- `GET  /sessions/{sid}/graph?rev=` → `CausalGraph`
- `GET  /sessions/{sid}/graph/history` → `[{ rev, created_at, n_edges, added: [edge_id], removed: [edge_id], trigger }]`
- `POST /sessions/{sid}/whatif` body `{ interventions: {var: value}, horizon_steps }` → `WhatIfResult`
- `GET  /sessions/{sid}/recommend?target_risk=0.2` → `Recommendation`
- `GET  /sessions/{sid}/baseline` → `BaselineResult` (SHAP ranking + the ML model's naive fix)
- `POST /sessions/{sid}/verify` body `{ option: "causal"|"baseline", changes: {var: value} }` → `VerifyResult`
  (applies the change to the live system AND measures the next hour against doing nothing, from the same state)
- `POST /sessions/{sid}/reset` → `{ ok, message }` — back to the start of the live window (undo applied fixes)
- `GET  /jobs/{job_id}` → `JobEvent` (status of any background job)
- `GET  /sessions/{sid}/audit` → list of decision traces (what evidence, edges, confidence, outcome)

## Evaluation (simulator domains)
- `POST /systems/{system_id}/scoreboard` body `{ n_faults, seed }` → `{ job_id }`
- `GET  /jobs/{job_id}/scoreboard` → `Scoreboard` (when the job is done)
- `GET  /systems/{system_id}/scoreboard/latest` → `Scoreboard` (last saved run for that domain, docs/results/<domain>/seed<n>/)
- `GET  /results` → `{ scoreboards: Scoreboard[], generalization: object | null, benchmark: object | null }` (every saved run, all domains)
- `GET  /sessions/{sid}/truth-score` → `{ precision, recall, f1, shd, n_true, n_found, ancestral_precision, missed, extra }` (computed in evaluate/, demo transparency; the engine never sees it)
- `POST /playground` body `{ seed?, n_vars? }` → `{ system_id, session_id, seed, n_variables }` (invents a random system nobody designed, runs its history, schedules an incident, starts a live session)
- `GET  /sessions/{sid}/faults` → `{ id, label }[]` (faults Break-it mode can inject; empty for uploaded data)
- `POST /sessions/{sid}/break` body `{ kind: "inject_fault"|"rewire", params }` → `{ ok, message }` (Break-it mode)

## Core shapes
```ts
type EdgeKind = "causal" | "correlation_only" | "hidden_confounder" | "undirected";
interface Edge { id: string; source: string; target: string; lag: number; kind: EdgeKind;
  strength: number; stability: number; /* 0..1 */ n_boot: number; p_value: number | null; alt_lags: number[];
  origin: "discovered" | "knowledge" | "definition"; /* knowledge = spec required_edges; definition = failure rule */ }
interface CausalGraph { system_id: string; rev: number; created_at: string;
  data_window: { start: string; end: string; n_steps: number };
  nodes: { id: string; label: string; role: "measured"|"controllable"|"exogenous"|"failure"|"hidden"|"event"; unit: string }[];
  edges: Edge[]; overall_stability: number; trigger: string; }
// Graph conventions: a node with id "failure" (role failure) is added; edges from each failure variable to it
// are kind "causal", strength 1, stability 1 (definition). Hidden factors are nodes "hidden_N".
// Edge id = "<source>__<target>__<lag>" (correlation-only edges add the suffix "__corr").
interface Band { t: number[]; p10: number[]; p50: number[]; p90: number[] }
interface WhatIfResult { interventions: Record<string, number>; horizon_steps: number;
  forecasts: Record<string, Band>; risk_before: number; risk_after: number;
  extrapolation: { var: string; value: number; observed_min: number; observed_max: number }[];
  downstream: { var: string; before: number; after: number; change_sd: number; moved: boolean }[];
  /* every other variable, most affected first; unreachable ones come out exactly unchanged */ }
interface InterventionOption { id: string; changes: Record<string, { from: number; to: number }>;
  cost: number; risk_before: number; risk_after: number; confidence: number;
  extrapolation: boolean; path_edge_ids: string[]; explanation: string;
  refutation: { checked: boolean; passed: boolean; note: string; knowledge_link: boolean; effect: number | null;
    placebo_effect: number | null; half_effects: number[] } | null; /* top option only: placebo + half-data checks */ }
interface Recommendation { id: string; target_risk: number; options: InterventionOption[];
  abstain: boolean; abstain_reason: string | null; next_step: string | null;
  mode: "risk" | "severity"; root: string | null; /* severity: active incident; root = most upstream abnormal variable */
  rejected: { var: string; reason: string }[]; escalated: string[]; time_taken_s: number | null;
  levers: { var: string; from: number; to: number; risk_after: number | null; effect: number;
    verdict: "recommended" | "alternative" | "negligible" | "not chosen"; reason: string | null }[]; }
// Risk after an intervention is P(failure in steps [t+settle, t+horizon]); settle defaults to 2 minutes.
interface BaselineResult { shap_ranking: { var: string; importance: number; controllable: boolean }[];
  naive_fix: InterventionOption; model_auc: number; }
interface VerifyResult { option: "causal"|"baseline"; prevented: boolean;
  risk_trace: { t: number; value: number }[];            // share of failing minutes, rolling 5 min
  failure_steps_before: number; failure_steps_after: number; // failing minutes in the next hour: no action vs with fix
  reduction: number; p99_trace: number[]; cost: number;
  confidence_update: { edge_id: string; before: number; after: number }[]; }
interface Stats { prevented_rate: number; mean_failure_reduction: number; wrong_lever_rate: number;
  acted_rate: number; abstain_rate?: number; mean_time_to_recommendation_s?: number; }
interface Scoreboard { params: Record<string, number>; runtime_s: Record<string, number>;
  summary: { n_incidents: number; causal: Stats; baseline: Stats;
    by_fault: Record<string, { n: number; causal_prevented: number; ml_prevented: number; fixable_by_a_lever: number }> };
  incidents: { fault: string; at_minute_of_day: number; severity: number; failing_no_action: number;
    effective_levers: string[]; causal_failing: number; causal_levers: string[]; causal_changes: object[];
    causal_abstained: boolean; causal_time_s: number; ml_failing: number; ml_levers: string[]; ml_changes: object[] }[]; }
```
