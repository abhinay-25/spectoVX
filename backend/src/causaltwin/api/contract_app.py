"""Contract-only FastAPI app: every v1 route with its request/response model, no behaviour.

Used to export docs/openapi.json (and from it the web's TypeScript types) before the real server exists.
T09's real app must expose the same paths and models; a test compares them.
"""
from __future__ import annotations

from fastapi import APIRouter, FastAPI, File, UploadFile

from causaltwin.api import schemas as S

router = APIRouter(prefix="/api/v1")
_R = {422: {"model": S.ErrorResponse}, 404: {"model": S.ErrorResponse}}


def _todo():
    raise NotImplementedError("contract stub")


@router.get("/systems", response_model=list[S.SystemSummary])
def list_systems(): _todo()


@router.post("/systems", response_model=S.CreatedId, responses=_R)
def create_system(spec: dict): _todo()


@router.get("/systems/{system_id}", response_model=dict, responses=_R)
def get_system(system_id: str): _todo()


@router.get("/systems/{system_id}/scenarios", response_model=list[S.ScenarioSummary], responses=_R)
def list_scenarios(system_id: str): _todo()


@router.post("/systems/{system_id}/sessions", response_model=S.SessionCreated, responses=_R)
def create_session(system_id: str, body: S.SessionCreate): _todo()


@router.post("/systems/{system_id}/data", response_model=S.UploadResult, responses=_R)
def upload_data(system_id: str, file: UploadFile = File(...), events: UploadFile | None = File(None)): _todo()


@router.get("/sessions/{sid}/stream", responses=_R)
def stream(sid: str):
    """Server-Sent Events: tick, risk, graph, job (payloads: TickEvent, RiskEvent, CausalGraph, JobEvent)."""
    _todo()


@router.post("/sessions/{sid}/discover", response_model=S.JobCreated, responses=_R)
def discover(sid: str, body: S.DiscoverRequest): _todo()


@router.get("/sessions/{sid}/graph", response_model=S.CausalGraph, responses=_R)
def get_graph(sid: str, rev: int | None = None): _todo()


@router.get("/sessions/{sid}/graph/history", response_model=list[S.GraphRevision], responses=_R)
def graph_history(sid: str): _todo()


@router.post("/sessions/{sid}/whatif", response_model=S.WhatIfResult, responses=_R)
def whatif(sid: str, body: S.WhatIfRequest): _todo()


@router.get("/sessions/{sid}/recommend", response_model=S.Recommendation, responses=_R)
def recommend(sid: str, target_risk: float = 0.2): _todo()


@router.get("/sessions/{sid}/baseline", response_model=S.BaselineResult, responses=_R)
def baseline(sid: str): _todo()


@router.post("/sessions/{sid}/verify", response_model=S.VerifyResult, responses=_R)
def verify(sid: str, body: S.VerifyRequest): _todo()


@router.post("/sessions/{sid}/reset", response_model=S.OkMessage, responses=_R)
def reset(sid: str): _todo()


@router.get("/jobs/{job_id}", response_model=S.JobEvent, responses=_R)
def job_status(job_id: str): _todo()


@router.get("/systems/{system_id}/scoreboard/latest", response_model=S.Scoreboard, responses=_R)
def scoreboard_latest(system_id: str): _todo()


@router.get("/sessions/{sid}/audit", response_model=list[S.AuditTrace], responses=_R)
def audit(sid: str): _todo()


@router.post("/systems/{system_id}/scoreboard", response_model=S.JobCreated, responses=_R)
def scoreboard(system_id: str, body: S.ScoreboardRequest): _todo()


@router.get("/jobs/{job_id}/scoreboard", response_model=S.Scoreboard, responses=_R)
def scoreboard_result(job_id: str): _todo()


@router.get("/results", response_model=S.ResultsBundle)
def results(): _todo()


@router.post("/playground", response_model=S.PlaygroundCreated, responses=_R)
def playground(body: S.PlaygroundCreate): _todo()


@router.get("/sessions/{sid}/truth-score", response_model=S.TruthScore, responses=_R)
def truth_score(sid: str): _todo()


@router.get("/sessions/{sid}/faults", response_model=list[S.FaultOption], responses=_R)
def faults(sid: str): _todo()


@router.post("/sessions/{sid}/break", response_model=S.BreakResult, responses=_R)
def break_it(sid: str, body: S.BreakRequest): _todo()


# SSE payload models are not routes; expose them so they land in the OpenAPI components
@router.get("/_contract/sse-models", include_in_schema=True)
def sse_models() -> dict[str, S.TickEvent | S.RiskEvent | S.JobEvent | S.CausalGraph]:
    _todo()


def build_contract_app() -> FastAPI:
    app = FastAPI(title="CausalTwin API", version="1.0.0",
                  description="Contract for the CausalTwin causal digital twin.")
    app.include_router(router)
    return app
