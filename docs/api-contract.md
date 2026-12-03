# API contract (v1)

Source of truth for backend responses and web TypeScript types. T03 turns this into Pydantic models,
generated OpenAPI, TS types and JSON fixtures. Change this file first, then code.

Base URL: `/api/v1`. All times ISO-8601 UTC. All errors: `{ "error": { "code": str, "message": str, "field": str|null, "hint": str|null } }`.

## Systems and scenarios
- `GET  /systems` → `[{ id, name, description, domain, n_variables, has_simulator }]`
- `POST /systems` (body: YAML spec text or JSON) → `{ id }` — validates spec, 422 with field-level errors.
- `GET  /systems/{system_id}` → `SystemSpec`
- `GET  /systems/{system_id}/scenarios` → `[{ id, name, description, fault }]` (simulator domains only)
- `POST /systems/{system_id}/sessions` body `{ scenario_id, seed }` → `{ session_id }` — starts a simulated run (history + live).
- `POST /systems/{system_id}/data` (CSV upload, multipart) → `{ session_id, rows, columns, warnings[] }`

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
- `GET  /sessions/{sid}/audit` → list of decision traces (what evidence, edges, confidence, outcome)

## Evaluation (simulator domains)
- `POST /systems/{system_id}/scoreboard` body `{ n_faults, seed }` → `{ job_id }`
- `GET  /jobs/{job_id}/scoreboard` → `Scoreboard` (when the job is done)
- `GET  /sessions/{sid}/truth-score` → `{ precision, recall, f1, shd, n_true, n_found }` (computed in evaluate/, demo transparency)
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
  extrapolation: { var: string; value: number; observed_min: number; observed_max: number }[]; }
interface InterventionOption { id: string; changes: Record<string, { from: number; to: number }>;
  cost: number; risk_before: number; risk_after: number; confidence: number;
  extrapolation: boolean; path_edge_ids: string[]; explanation: string; }
interface Recommendation { id: string; target_risk: number; options: InterventionOption[];
  abstain: boolean; abstain_reason: string | null; next_step: string | null; }
// Risk after an intervention is P(failure in steps [t+settle, t+horizon]); settle defaults to 2 minutes.
interface BaselineResult { shap_ranking: { var: string; importance: number; controllable: boolean }[];
  naive_fix: InterventionOption; model_auc: number; }
interface VerifyResult { option: "causal"|"baseline"; prevented: boolean;
  risk_trace: { t: number; value: number }[]; failure_steps_before: number; failure_steps_after: number;
  cost: number; confidence_update: { edge_id: string; before: number; after: number }[]; }
interface Scoreboard { n_faults: number; causal: Stats; baseline: Stats;
  per_fault: { fault: string; causal_prevented: boolean; baseline_prevented: boolean;
    causal_cost: number; baseline_cost: number; abstained: boolean }[]; }
interface Stats { prevented_rate: number; wrong_lever_rate: number; mean_cost: number;
  abstain_rate: number; mean_time_to_recommendation_s: number; }
```
