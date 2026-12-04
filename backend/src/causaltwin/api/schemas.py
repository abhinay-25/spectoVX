"""API contract v1 as Pydantic models. Mirrors docs/api-contract.md exactly; change that file first."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

EdgeKind = Literal["causal", "correlation_only", "hidden_confounder", "undirected"]
NodeRole = Literal["measured", "controllable", "exogenous", "failure", "hidden", "event"]
JobStatus = Literal["queued", "running", "done", "failed"]


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---- errors --------------------------------------------------------------------------------------
class ErrorBody(_M):
    code: str
    message: str
    field: str | None = None
    hint: str | None = None


class ErrorResponse(_M):
    error: ErrorBody


# ---- systems -------------------------------------------------------------------------------------
class SystemSummary(_M):
    id: str
    name: str
    description: str
    domain: str
    n_variables: int
    has_simulator: bool


class ScenarioSummary(_M):
    id: str
    name: str
    description: str
    fault: str


class CreatedId(_M):
    id: str


class SessionCreate(_M):
    scenario_id: str
    seed: int | None = None


class SessionCreated(_M):
    session_id: str


class PlaygroundCreate(_M):
    seed: int | None = Field(None, ge=0, le=1_000_000, description="Same seed, same invented system.")
    n_vars: int | None = Field(None, ge=6, le=14, description="Number of variables (random 6-11 if omitted).")


class PlaygroundCreated(_M):
    system_id: str
    session_id: str
    seed: int
    n_variables: int


class UploadResult(_M):
    session_id: str
    rows: int
    columns: list[str]
    warnings: list[str]


# ---- graph ---------------------------------------------------------------------------------------
class InterventionEvidence(_M):
    """Changes to a lever treated as experiments on this link (see engine/interventions.py)."""
    tested: int = Field(description="Clean past lever changes (and verified fixes) that tested this link.")
    agreed: int = Field(description="The effect moved the way the link says.")
    opposed: int = Field(description="The effect moved the other way. The rest showed no visible move.")
    from_fixes: int = Field(0, description="How many of the tests were fixes verified in this session.")
    verdict: Literal["confirmed", "contradicted"] | None = None


class Edge(_M):
    id: str
    source: str
    target: str
    lag: int = Field(ge=0)
    kind: EdgeKind
    strength: float
    stability: float = Field(ge=0, le=1)
    n_boot: int = Field(ge=0)
    p_value: float | None = None
    alt_lags: list[int] = []
    origin: Literal["discovered", "knowledge", "definition", "recent"] = "discovered"
    tests: InterventionEvidence | None = None


class Node(_M):
    id: str
    label: str
    role: NodeRole
    unit: str = ""


class DataWindow(_M):
    start: str
    end: str
    n_steps: int


class CausalGraph(_M):
    system_id: str
    rev: int
    created_at: str
    data_window: DataWindow
    nodes: list[Node]
    edges: list[Edge]
    overall_stability: float = Field(ge=0, le=1)
    trigger: str = "manual"
    added: list[str] = Field(default_factory=list, description="Edge ids not in the previous revision.")
    removed: list[str] = Field(default_factory=list, description="Edge ids of the previous revision that are gone.")
    change_note: str | None = Field(None, description="What changed since the previous revision, in words.")


class GraphRevision(_M):
    rev: int
    created_at: str
    n_edges: int
    added: list[str]
    removed: list[str]
    trigger: str


class DiscoverRequest(_M):
    tau_max: int | None = None
    alpha: float | None = None
    n_boot: int | None = None


class JobCreated(_M):
    job_id: str


# ---- what-if / recommend / baseline / verify ----------------------------------------------------
class Band(_M):
    t: list[int]
    p10: list[float]
    p50: list[float]
    p90: list[float]


class Extrapolation(_M):
    var: str
    value: float
    observed_min: float
    observed_max: float


class WhatIfRequest(_M):
    interventions: dict[str, float]
    horizon_steps: int = 15


class DownstreamEffect(_M):
    """How one variable's forecast moves under the intervention (mean over the horizon, median of samples)."""
    var: str
    before: float
    after: float
    change_sd: float = Field(description="Change in units of the variable's usual spread (standard deviation).")
    moved: bool = Field(description="True when the change is at least 0.1 standard deviations.")


class WhatIfResult(_M):
    interventions: dict[str, float]
    horizon_steps: int
    forecasts: dict[str, Band]
    risk_before: float = Field(ge=0, le=1)
    risk_after: float = Field(ge=0, le=1)
    extrapolation: list[Extrapolation]
    downstream: list[DownstreamEffect] = Field(default_factory=list,
                                               description="Every other variable, most affected first.")


class Change(_M):
    from_: float = Field(alias="from")
    to: float
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Refutation(_M):
    """Checks that try to knock the top fix down before it is shown."""
    checked: bool
    passed: bool
    note: str
    knowledge_link: bool = False
    effect: float | None = Field(None, description="How far the fix pulls failure metrics back (standardised).")
    placebo_effect: float | None = Field(None, description="The same, with the levers' history scrambled.")
    half_effects: list[float] = Field(default_factory=list, description="The same, fitted on each usable half.")


class InterventionOption(_M):
    id: str
    changes: dict[str, Change]
    cost: float = Field(ge=0)
    risk_before: float = Field(ge=0, le=1)
    risk_after: float = Field(ge=0, le=1)
    confidence: float = Field(ge=0, le=1)
    extrapolation: bool
    path_edge_ids: list[str]
    explanation: str
    refutation: Refutation | None = None


class LeverEffect(_M):
    """What one lever does at its best allowed setting (the "changing Z produces negligible improvement" part)."""
    var: str
    from_: float = Field(alias="from")
    to: float
    risk_after: float | None = Field(None, description="Failure risk at that setting (risk mode).")
    effect: float = Field(description="Risk points removed (risk mode) or share of the problem removed (incident mode).")
    verdict: Literal["recommended", "alternative", "negligible", "not chosen"]
    reason: str | None = None
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class RejectedLever(_M):
    var: str
    reason: str


class Recommendation(_M):
    id: str
    target_risk: float = Field(ge=0, le=1)
    options: list[InterventionOption]
    abstain: bool
    abstain_reason: str | None = None
    next_step: str | None = None
    mode: Literal["risk", "severity"] = Field("risk", description="severity: active incident the model expects to "
                                              "end by itself; options ranked by how far they push failure metrics down")
    root: str | None = Field(None, description="Most upstream abnormal variable (severity mode only).")
    rejected: list[RejectedLever] = Field(default_factory=list, description="Levers considered and why not chosen.")
    levers: list[LeverEffect] = Field(default_factory=list, description="Every lever's best effect, chosen or not.")
    escalated: list[str] = Field(default_factory=list, description="Levers moved further because their last "
                                 "verified change fell short of its forecast.")
    time_taken_s: float | None = None


class ShapItem(_M):
    var: str
    importance: float
    controllable: bool


class BaselineResult(_M):
    shap_ranking: list[ShapItem]
    naive_fix: InterventionOption
    model_auc: float = Field(ge=0, le=1)


class VerifyRequest(_M):
    option: Literal["causal", "baseline"]
    changes: dict[str, float]


class TracePoint(_M):
    t: int
    value: float


class ConfidenceUpdate(_M):
    edge_id: str
    before: float
    after: float


class VerifyResult(_M):
    option: Literal["causal", "baseline"]
    prevented: bool
    risk_trace: list[TracePoint]
    failure_steps_before: int
    failure_steps_after: int
    reduction: float = 0.0
    p99_trace: list[float] = []
    cost: float
    confidence_update: list[ConfidenceUpdate]


class Stats(_M):
    prevented_rate: float = Field(ge=0, le=1)
    mean_failure_reduction: float
    wrong_lever_rate: float = Field(ge=0, le=1)
    acted_rate: float = Field(ge=0, le=1)
    abstain_rate: float | None = None
    mean_time_to_recommendation_s: float | None = None
    mean_cost: float | None = Field(None, description="Mean total cost of the changes made per incident.")
    cost_per_prevented: float | None = Field(None, description="Total cost of all changes / incidents prevented.")


class FaultSummary(_M):
    n: int
    causal_prevented: int
    ml_prevented: int
    fixable_by_a_lever: int
    causal_monitor_prevented: int | None = None
    granger_prevented: int | None = None


class ScoreSummary(_M):
    n_incidents: int
    causal: Stats
    baseline: Stats
    by_fault: dict[str, FaultSummary]
    causal_monitoring: Stats | None = Field(None, description="Engine consulted every few minutes and allowed to "
                                            "answer 'not yet'; the ML baseline acts whenever asked, so it is unchanged.")
    granger: Stats | None = Field(None, description="Second baseline: Granger root cause, same protocol as the ML one.")


class IncidentRow(_M):
    fault: str
    at_minute_of_day: int
    severity: float
    failing_no_action: int
    effective_levers: list[str]
    causal_failing: int
    causal_levers: list[str]
    causal_changes: list[dict]
    causal_abstained: bool
    causal_time_s: float
    ml_failing: int
    ml_levers: list[str]
    ml_changes: list[dict]
    causal_monitor_failing: int | None = None
    causal_monitor_levers: list[str] = Field(default_factory=list)
    causal_monitor_changes: list[dict] = Field(default_factory=list)
    causal_monitor_abstained: bool = False
    granger_failing: int | None = None
    granger_levers: list[str] = Field(default_factory=list)
    granger_changes: list[dict] = Field(default_factory=list)


class Scoreboard(_M):
    params: dict
    runtime_s: dict
    summary: ScoreSummary
    incidents: list[IncidentRow]


class ScoreboardRequest(_M):
    n_faults: int = 50
    seed: int = 1


class ResultsBundle(_M):
    scoreboards: list[Scoreboard]
    generalization: dict | None = None
    benchmark: dict | None = Field(None, description="Scalability benchmark: by_size means and params.")
    hard: dict | None = Field(None, description="Second generator: per seed block, pooled summary, 95% intervals.")
    drift: dict | None = Field(None, description="Changed-system detection: rewired vs unchanged runs.")


class TruthScore(_M):
    precision: float
    recall: float
    f1: float
    shd: int
    n_true: int
    n_found: int
    ancestral_precision: float | None = None
    missed: list[list[str]] = Field(default_factory=list, description="True links not found: [source, target].")
    extra: list[list[str]] = Field(default_factory=list, description="Found links that are not direct true links.")


class OkMessage(_M):
    ok: bool
    message: str


class FaultOption(_M):
    id: str
    label: str
    kind: Literal["inject_fault", "rewire"] = Field(
        "inject_fault", description="inject_fault: something goes wrong for a while; rewire: the system starts "
                                    "working differently for good (a new cause-and-effect link).")


class BreakRequest(_M):
    kind: Literal["inject_fault", "rewire"]
    params: dict


class BreakResult(_M):
    ok: bool
    message: str


class AuditTrace(_M):
    recommendation_id: str
    created_at: str
    evidence_edges: list[str]
    stabilities: dict[str, float]
    fit_quality: dict[str, float]
    rejected_candidates: list[dict]
    chosen_option_id: str | None
    outcome: VerifyResult | None = None
    time_taken_s: float


# ---- SSE payloads --------------------------------------------------------------------------------
class TickEvent(_M):
    t: int
    time: str
    values: dict[str, float]
    events: list[str]


class RiskEvent(_M):
    t: int
    risk: float = Field(ge=0, le=1)
    horizon_steps: int


class JobEvent(_M):
    job_id: str
    kind: str
    status: JobStatus
    progress: float = Field(ge=0, le=1)
    message: str = ""
