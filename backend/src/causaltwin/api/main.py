"""CausalTwin HTTP API (contract: docs/api-contract.md). Thin layer: all logic lives in the engine."""
from __future__ import annotations

import asyncio
import io
import json
import math
import secrets
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import joblib
import pandas as pd
import structlog
from fastapi import APIRouter, FastAPI, File, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sse_starlette.sse import EventSourceResponse

from causaltwin.api import convert
from causaltwin.api import schemas as S
from causaltwin.api.heterogeneous import hold_slow_columns, merge_event_log
from causaltwin.api.session import JOBS, POOL, ApiError, Session, start_job
from causaltwin.api.settings import settings
from causaltwin.engine.discovery import FAILURE_NODE
from causaltwin.engine.spec import SpecError, SystemSpec, load_spec
from causaltwin.engine.whatif import what_if
from causaltwin.evaluate import verify as V
from causaltwin.sim.domains import cloud_checkout, factory_cell
from causaltwin.sim.domains import random_system as random_domain

log = structlog.get_logger()

# ---- registry ----------------------------------------------------------------------------------------
SIMULATORS = {"cloud_checkout": cloud_checkout, "factory_cell": factory_cell}
PLAYGROUND: list[str] = []   # ids of invented systems, oldest first (kept in memory only)
MAX_PLAYGROUND = 6
SYSTEMS: dict[str, SystemSpec] = {}
SESSIONS: dict[str, Session] = {}


def load_systems() -> None:
    for path in sorted(settings.specs_dir.glob("*.yaml")):
        spec = load_spec(path)
        SYSTEMS[spec.id] = spec
    for path in sorted((settings.store_dir / "systems").glob("*.yaml")):   # systems people registered earlier
        try:
            spec = load_spec(path)
        except Exception as exc:  # noqa: BLE001 - one bad stored file must not stop the server
            log.warning("stored_spec_unreadable", path=str(path), error=str(exc))
            continue
        SYSTEMS.setdefault(spec.id, spec)


UPLOADED = "your-data"   # scenario id of a session rebuilt from a stored upload


def _store(kind: str, system_id: str, suffix: str) -> Path:
    d = settings.store_dir / kind
    d.mkdir(parents=True, exist_ok=True)
    safe = "".join(c for c in system_id if c.isalnum() or c in "-_")[:80] or "system"
    return d / f"{safe}{suffix}"


def _save_upload(spec_text: str | None, system_id: str, data: pd.DataFrame | None, warnings: list[str]) -> None:
    try:
        if spec_text is not None:
            _store("systems", system_id, ".yaml").write_text(spec_text)
        if data is not None:
            joblib.dump({"data": data, "warnings": warnings}, _store("data", system_id, ".joblib"))
    except OSError as exc:   # a read-only disk only costs persistence
        log.warning("store_failed", system=system_id, error=str(exc))


def _system(system_id: str) -> SystemSpec:
    if system_id not in SYSTEMS:
        raise ApiError(404, "unknown_system", f"No system '{system_id}'.", hint=f"Known: {sorted(SYSTEMS)}")
    return SYSTEMS[system_id]


def _session(sid: str) -> Session:
    if sid not in SESSIONS:
        raise ApiError(404, "unknown_session", f"No session '{sid}'.", hint="Start a scenario first.")
    s = SESSIONS[sid]
    s.last_seen = time.monotonic()
    return s


async def _in_pool(fn, *args):
    return await asyncio.get_running_loop().run_in_executor(POOL, fn, *args)


def _new_sim_session(spec: SystemSpec, scenario_id: str, seed: int | None) -> Session:
    mod = SIMULATORS[spec.id]
    sim, sc, fault_start = mod.build_scenario(scenario_id, seed)
    sim.run_until(sc.history_steps)
    s = Session(id="ses-" + uuid.uuid4().hex[:8], spec=spec, sim=sim, scenario_id=scenario_id,
                fault_start=fault_start, live_start=sc.history_steps)
    s.snapshot_live_start()
    return s


def _new_playground_session(seed: int, n_vars: int | None) -> Session:
    """Invent a system nobody designed, run its history and schedule an incident right after it."""
    sim, sc, fault_start = random_domain.random_system(seed, n_vars)
    sim.run_until(sc.history_steps)
    s = Session(id="ses-" + uuid.uuid4().hex[:8], spec=sim.spec, sim=sim, scenario_id=sc.id,
                fault_start=fault_start, live_start=sc.history_steps)
    s.snapshot_live_start()
    return s


def _register_playground(spec: SystemSpec) -> None:
    SYSTEMS[spec.id] = spec
    if spec.id in PLAYGROUND:
        PLAYGROUND.remove(spec.id)
    PLAYGROUND.append(spec.id)
    while len(PLAYGROUND) > MAX_PLAYGROUND:
        old = PLAYGROUND.pop(0)
        if not any(x.spec.id == old for x in SESSIONS.values()):
            SYSTEMS.pop(old, None)


def _evict() -> None:
    """Make room for one more session: close the one nobody has looked at for longest (not simply the oldest)."""
    while len(SESSIONS) >= settings.max_sessions:
        oldest = min(SESSIONS, key=lambda k: SESSIONS[k].last_seen)
        s = SESSIONS.pop(oldest)
        if s._task:
            s._task.cancel()


@asynccontextmanager
async def lifespan(app: FastAPI):
    load_systems()
    if settings.preload_demo and "cloud_checkout" in SYSTEMS:
        def warm():
            s = _new_sim_session(SYSTEMS["cloud_checkout"], "payment_slowdown_dinner", None)
            from causaltwin.api.session import Job
            s.build_first_graph(Job(id="warm", kind="preload"))
            log.info("demo_graph_warm")
        POOL.submit(warm)
    yield
    for s in SESSIONS.values():
        if s._task:
            s._task.cancel()


app = FastAPI(title="CausalTwin API", version="1.0.0", lifespan=lifespan,
              description="Discovers why a system is failing and recommends the smallest fix.")
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.allowed_origins.split(",")],
                   allow_methods=["*"], allow_headers=["*"])


def _err(status: int, code: str, message: str, field: str | None = None, hint: str | None = None) -> JSONResponse:
    body = S.ErrorResponse(error=S.ErrorBody(code=code, message=message, field=field, hint=hint))
    return JSONResponse(status_code=status, content=body.model_dump())


@app.exception_handler(ApiError)
async def _api_error(_: Request, exc: ApiError):
    return _err(exc.status, exc.code, exc.message, exc.field, exc.hint)


@app.exception_handler(SpecError)
async def _spec_error(_: Request, exc: SpecError):
    return _err(422, "invalid_spec", str(exc), hint="Fix the fields listed and send the spec again.")


@app.exception_handler(RequestValidationError)
async def _validation_error(_: Request, exc: RequestValidationError):
    errs = exc.errors()
    first = errs[0] if errs else {}
    loc = [str(x) for x in first.get("loc", []) if x != "body"]
    return _err(422, "invalid_request", str(first.get("msg", "Invalid request.")), ".".join(loc) or None,
                hint="Send JSON in the shape the API contract describes (docs/api-contract.md).")


@app.exception_handler(ValueError)
async def _value_error(_: Request, exc: ValueError):
    return _err(422, "invalid_request", str(exc))


@app.exception_handler(KeyError)
async def _key_error(_: Request, exc: KeyError):
    return _err(404, "not_found", str(exc).strip("'\""))


@app.get("/healthz")
def healthz():
    return {"ok": True, "systems": sorted(SYSTEMS), "sessions": len(SESSIONS)}


r = APIRouter(prefix="/api/v1")


# ---- systems -------------------------------------------------------------------------------------------
@r.get("/systems", response_model=list[S.SystemSummary])
def list_systems():
    return [S.SystemSummary(id=s.id, name=s.name, description=s.description, domain=s.id,
                            n_variables=len(s.variables), has_simulator=s.id in SIMULATORS or s.id in PLAYGROUND) for s in SYSTEMS.values()]


@r.post("/systems", response_model=S.CreatedId)
async def create_system(request: Request):
    body = (await request.body()).decode("utf-8")
    try:
        spec = load_spec(json.dumps(json.loads(body))) if body.lstrip().startswith("{") else load_spec(body)
    except json.JSONDecodeError as exc:
        raise ApiError(422, "invalid_spec", f"Body is not valid JSON or YAML: {exc}") from exc
    if spec.id in SYSTEMS and spec.id in SIMULATORS:
        raise ApiError(409, "system_exists", f"'{spec.id}' is a built-in system.", hint="Choose another id.")
    SYSTEMS[spec.id] = spec
    _save_upload(body, spec.id, None, [])
    return S.CreatedId(id=spec.id)


@r.get("/systems/{system_id}", response_model=dict)
def get_system(system_id: str):
    return _system(system_id).model_dump(mode="json")


@r.get("/systems/{system_id}/scenarios", response_model=list[S.ScenarioSummary])
def list_scenarios(system_id: str):
    _system(system_id)
    if system_id not in SIMULATORS:
        return []
    return [S.ScenarioSummary(id=sc.id, name=sc.name, description=sc.description, fault=sc.fault)
            for sc in SIMULATORS[system_id].SCENARIOS.values()]


@r.post("/systems/{system_id}/sessions", response_model=S.SessionCreated)
async def create_session(system_id: str, body: S.SessionCreate):
    spec = _system(system_id)
    if system_id not in SIMULATORS and body.scenario_id == UPLOADED:
        return S.SessionCreated(session_id=_upload_session(spec, *_load_upload(system_id)))
    if system_id not in SIMULATORS:
        raise ApiError(409, "no_simulator", f"'{system_id}' has no simulator.", hint="Upload data instead.")
    if body.scenario_id not in SIMULATORS[system_id].SCENARIOS:
        raise ApiError(404, "unknown_scenario", f"No scenario '{body.scenario_id}'.", field="scenario_id")
    _evict()
    s = await _in_pool(_new_sim_session, spec, body.scenario_id, body.seed)
    SESSIONS[s.id] = s
    start_job(s, "discover", s.build_first_graph)
    s._task = asyncio.create_task(s.run_live())
    return S.SessionCreated(session_id=s.id)


@r.post("/playground", response_model=S.PlaygroundCreated)
async def playground(body: S.PlaygroundCreate):
    """Start a live session on a randomly invented system (same seed, same system)."""
    seed = body.seed if body.seed is not None else secrets.randbelow(1_000_000)
    _evict()
    s = await _in_pool(_new_playground_session, seed, body.n_vars)
    _register_playground(s.spec)
    SESSIONS[s.id] = s
    start_job(s, "discover", s.build_first_graph)
    s._task = asyncio.create_task(s.run_live())
    return S.PlaygroundCreated(system_id=s.spec.id, session_id=s.id, seed=seed, n_variables=len(s.spec.variables))


TIME_NAMES = ("time", "timestamp", "date", "datetime", "ts", "time_stamp")


def read_table(raw: bytes, max_rows: int, max_mb: float) -> tuple[pd.DataFrame, list[str]]:
    """CSV (comma, semicolon or tab) to a frame indexed by its time column when it has one; newest rows kept."""
    if len(raw) > max_mb * 1e6:
        raise ApiError(413, "file_too_large", f"The file is {len(raw) / 1e6:.0f} MB; the limit is {max_mb:.0f} MB.",
                       hint="Upload the most recent part of the history.")
    if not raw.strip():
        raise ApiError(422, "invalid_csv", "The file is empty.")
    try:
        head = raw[:8192].decode("utf-8", errors="replace")
        counts = {d: head.splitlines()[0].count(d) for d in (",", ";", "\t")} if head.splitlines() else {",": 1}
        df = pd.read_csv(io.BytesIO(raw), sep=max(counts, key=counts.get), encoding_errors="replace")
    except Exception as exc:
        raise ApiError(422, "invalid_csv", f"Could not read the CSV: {exc}",
                       hint="Use a header row and comma, semicolon or tab separators.") from exc
    df.columns = [str(c).strip() for c in df.columns]
    notes: list[str] = []
    tcol = next((c for c in df.columns if c.lower() in TIME_NAMES), None)
    if tcol is None and len(df.columns) and df[df.columns[0]].dtype == object:
        parsed = pd.to_datetime(df[df.columns[0]], errors="coerce", format="mixed")
        if parsed.notna().mean() > 0.95:
            tcol = df.columns[0]
    if tcol is not None:
        t = pd.to_datetime(df[tcol], errors="coerce", format="mixed")
        if t.isna().mean() > 0.05:
            raise ApiError(422, "invalid_time", f"Column '{tcol}' does not hold readable timestamps.",
                           field=tcol, hint="Use ISO times such as 2026-12-04 20:00:00.")
        df = df.drop(columns=[tcol]).set_index(t)[t.notna().to_numpy()]
    else:
        notes.append("no time column found: rows are taken as consecutive time steps")
    if len(df) > max_rows:
        notes.append(f"kept the latest {max_rows} of {len(df)} rows")
        df = df.sort_index().iloc[-max_rows:] if tcol else df.iloc[-max_rows:]
    return df, notes


@r.post("/systems/{system_id}/data", response_model=S.UploadResult)
async def upload_data(system_id: str, file: UploadFile = File(...), events: UploadFile | None = File(None)):
    """Readings (one table) and, optionally, an event log (time, event) that is placed on the readings' grid."""
    spec = _system(system_id)
    raw = await file.read()
    df, notes = read_table(raw, settings.max_upload_rows, settings.max_upload_mb)
    df, held = hold_slow_columns(df, spec)
    notes += held
    if events is not None:
        log, log_notes = read_table(await events.read(), 10**6, settings.max_upload_mb)
        df, ev_notes = merge_event_log(df, log, spec)
        notes += [n for n in log_notes if not n.startswith("kept the latest")] + ev_notes
    from causaltwin.engine.ingest import prepare
    prep = prepare(spec, df)  # validates columns and length early
    prep.warnings[:0] = notes
    _save_upload(None, spec.id, prep.raw, prep.warnings)
    sid = _upload_session(spec, prep.raw, prep.warnings)
    return S.UploadResult(session_id=sid, rows=len(prep.raw), columns=list(df.columns), warnings=prep.warnings)


def _load_upload(system_id: str) -> tuple[pd.DataFrame, list[str]]:
    path = _store("data", system_id, ".joblib")
    if not path.exists():
        raise ApiError(404, "no_stored_data", f"No stored data for '{system_id}'.", hint="Upload the CSV again.")
    d = joblib.load(path)
    return d["data"], d["warnings"]


def _upload_session(spec: SystemSpec, data: pd.DataFrame, warnings: list[str]) -> str:
    """A session on recorded data: the cleaned, grid-aligned numbers every later step (risk, what-if) reads."""
    _evict()
    s = Session(id="ses-" + uuid.uuid4().hex[:8], spec=spec, data=data, live_start=len(data))
    SESSIONS[s.id] = s
    s._loop = asyncio.get_running_loop()
    start_job(s, "discover", s.build_first_graph)   # discovery itself is cached on disk by data hash
    return s.id


# ---- streaming -------------------------------------------------------------------------------------------
@r.get("/sessions/{sid}/stream")
async def stream(sid: str, request: Request):
    s = _session(sid)
    q: asyncio.Queue = asyncio.Queue(maxsize=2000)
    s._loop = asyncio.get_running_loop()
    s.subscribers.append(q)

    async def gen():
        try:
            if s.revisions:
                rv = s.revisions[-1]
                yield {"event": "graph", "data": rv.api().model_dump_json()}
            if s.sim is not None:  # recent history so a new viewer sees context
                for t in range(max(0, s.sim.t - 120), s.sim.t):
                    yield {"event": "tick", "data": s.tick_payload(t).model_dump_json()}
            elif s.data is not None and s.model is not None:   # uploaded data: its recent rows and the risk now
                for event, data in s.data_backlog():
                    yield {"event": event, "data": data}
            while True:
                if await request.is_disconnected():
                    break
                try:
                    event, data = await asyncio.wait_for(q.get(), timeout=15)
                    yield {"event": event, "data": data}
                except TimeoutError:
                    yield {"event": "ping", "data": "{}"}
        finally:
            if q in s.subscribers:
                s.subscribers.remove(q)

    return EventSourceResponse(gen())


# ---- engine ---------------------------------------------------------------------------------------------
@r.post("/sessions/{sid}/discover", response_model=S.JobCreated)
def run_discover(sid: str, body: S.DiscoverRequest):
    s = _session(sid)
    if any(j.session_id == sid and j.kind == "discover" and j.status in ("queued", "running") for j in JOBS.values()):
        raise ApiError(409, "discovery_running", "Discovery is already running for this session.")
    job = start_job(s, "discover", lambda job: s.rediscover("manual") if s.revisions else s.build_first_graph(job))
    return S.JobCreated(job_id=job.id)


@r.get("/sessions/{sid}/graph", response_model=S.CausalGraph)
def get_graph(sid: str, rev: int | None = None):
    s = _session(sid)
    _ = s.graph  # raises 409 if not ready
    rv = s.revisions[-1] if rev is None else next((x for x in s.revisions if x.rev == rev), None)
    if rv is None:
        raise ApiError(404, "unknown_revision", f"No graph revision {rev}.", field="rev")
    return rv.api()


@r.get("/sessions/{sid}/graph/history", response_model=list[S.GraphRevision])
def graph_history(sid: str):
    s = _session(sid)
    out, prev = [], set()
    for rv in s.revisions:
        ids = {e.id for e in rv.graph.edges}
        out.append(S.GraphRevision(rev=rv.rev, created_at=rv.created_at, n_edges=len(ids),
                                   added=sorted(ids - prev) if prev else [], removed=sorted(prev - ids),
                                   trigger=rv.trigger))
        prev = ids
    return out


@r.post("/sessions/{sid}/whatif", response_model=S.WhatIfResult)
async def post_whatif(sid: str, body: S.WhatIfRequest):
    s = _session(sid)

    def run():
        m, _ = s.live_model()
        measured = [v.id for v in s.spec.variables if v.role == "measured"]
        return what_if(m, body.interventions, body.horizon_steps, n_samples=150, variables=measured)
    return convert.whatif(await _in_pool(run))


@r.get("/sessions/{sid}/recommend", response_model=S.Recommendation)
async def get_recommend(sid: str, target_risk: float = 0.2):
    if not 0 < target_risk < 1:
        raise ApiError(422, "invalid_target", "target_risk must be between 0 and 1.", field="target_risk")
    s = _session(sid)
    return convert.recommendation(await _in_pool(s.recommend, target_risk))


@r.get("/sessions/{sid}/baseline", response_model=S.BaselineResult)
async def get_baseline(sid: str):
    s = _session(sid)
    b = await _in_pool(s.baseline)
    f = b.naive_fix
    if f is None:
        raise ApiError(409, "no_controllable", "The ML model ranks no controllable variable.")
    corr = [e for e in s.graph.edges if e.kind == "correlation_only" and f.var in (e.source, e.target)]
    naive = S.InterventionOption(
        id="naive-" + uuid.uuid4().hex[:6], changes={f.var: S.Change(**{"from": f.from_value, "to": f.to_value})},
        cost=f.cost, risk_before=min(f.risk_before, 1), risk_after=min(f.risk_after, 1), confidence=0.0,
        extrapolation=False, path_edge_ids=[e.id for e in corr[:1]],
        explanation=("Top controllable feature by SHAP. " + (
            "Higher values go with higher predicted risk, so the model's reading is to lower it."
            if f.method == "shap_direction" and f.to_value < f.from_value else
            "The predictive model says this change lowers risk.")),
    )
    return S.BaselineResult(shap_ranking=[S.ShapItem(**x) for x in b.shap_ranking[:8]], naive_fix=naive,
                            model_auc=float(b.auc) if b.auc == b.auc else 0.0)


@r.post("/sessions/{sid}/verify", response_model=S.VerifyResult)
async def post_verify(sid: str, body: S.VerifyRequest):
    s = _session(sid)
    if s.sim is None:
        raise ApiError(409, "no_simulator", "Verification needs a simulator or a real experiment.",
                       hint="For uploaded data, apply the change in a controlled test and upload the result.")
    for var, val in body.changes.items():
        v = s.spec.var(var)
        if v.role != "controllable":
            raise ApiError(422, "not_controllable", f"'{var}' is not controllable.", field="changes")
        lo, hi = v.bounds
        if not lo <= val <= hi:
            raise ApiError(422, "out_of_bounds", f"{var}={val} is outside [{lo}, {hi}].", field="changes")

    def run():
        with s.lock:
            now = s.sim.t
            before = s.sim.history(now - 1, now).iloc[-1]
            o = V.outcome(s.sim, now, body.changes)
            s.sim.apply_intervention(body.changes, at=now)
        updates = []
        rec = next(reversed(list(s.recommendations.values())), None) if body.option == "causal" else None
        if rec is not None and rec.options:
            opt = rec.options[0]
            first = o.failing_trace[: s.spec.failure.horizon_steps]
            updates = s.reliability.update(opt.path_edge_ids, opt.risk_after, any(first),
                                           sum(first) / max(len(first), 1))
            s.moves.record({k: (float(before[k]), float(v)) for k, v in body.changes.items()}, opt.risk_after,
                           any(first), sum(first) / max(len(first), 1))
            for a in s.audit:
                if a["recommendation_id"] == rec.id:
                    a["outcome"] = {"prevented": o.prevented, "reduction": o.reduction}
        try:
            s.record_fix_test(body.changes, rec.options[0].path_edge_ids if rec is not None and rec.options else [], o)
        except Exception as exc:  # noqa: BLE001 - the verified outcome stands even if the graph update fails
            log.warning("fix_test_failed", error=str(exc))
        cost = sum(s.spec.var(k).cost_per_unit * abs(v - float(s.sim.history(now - 1, now)[k].iloc[-1]))
                   / s.spec.var(k).range for k, v in body.changes.items())
        return S.VerifyResult(option=body.option, prevented=o.prevented,
                              risk_trace=[S.TracePoint(**p) for p in V.risk_trace(o)],
                              failure_steps_before=o.failing_minutes_no_action,
                              failure_steps_after=o.failing_minutes_with_fix, reduction=o.reduction,
                              p99_trace=o.p99_trace, cost=round(cost, 4),
                              confidence_update=[S.ConfidenceUpdate(**u) for u in updates])

    res = await _in_pool(run)
    start_job(s, "refit", lambda job: s.refit_on_latest())  # closed loop: learn from what happens next
    return res


@r.post("/sessions/{sid}/reset", response_model=S.OkMessage)
async def post_reset(sid: str):
    s = _session(sid)
    await _in_pool(s.reset)
    return S.OkMessage(ok=True, message="Scenario reset to the start of the live window.")


@r.get("/sessions/{sid}/audit", response_model=list[S.AuditTrace])
def get_audit(sid: str):
    return [S.AuditTrace(**a) for a in _session(sid).audit]


@r.get("/jobs/{job_id}", response_model=S.JobEvent)
def job_status(job_id: str):
    if job_id not in JOBS:
        raise ApiError(404, "unknown_job", f"No job '{job_id}'.")
    return JOBS[job_id].event()


# ---- evaluation (simulated systems) ----------------------------------------------------------------------
@r.post("/systems/{system_id}/scoreboard", response_model=S.JobCreated)
def post_scoreboard(system_id: str, body: S.ScoreboardRequest):
    _system(system_id)
    from causaltwin.evaluate import scoreboard as sb
    if system_id not in sb.DOMAINS:
        raise ApiError(409, "no_simulator", "The scoreboard needs a simulator with known faults.",
                       hint=f"Available: {sorted(sb.DOMAINS)}")
    job = start_job(None, "scoreboard", lambda job: sb.run(body.n_faults, body.seed, settings.n_boot, n_jobs=1,
                                                            domain=system_id))
    return S.JobCreated(job_id=job.id)


@r.get("/jobs/{job_id}/scoreboard", response_model=S.Scoreboard)
def scoreboard_result(job_id: str):
    job = JOBS.get(job_id)
    if job is None or job.kind != "scoreboard":
        raise ApiError(404, "unknown_job", f"No scoreboard job '{job_id}'.")
    if job.status != "done":
        raise ApiError(409, "not_ready", f"Scoreboard job is {job.status}.", hint=job.message)
    res = job.result
    return S.Scoreboard(params=res["params"], runtime_s=res["runtime_s"], summary=res["summary"],
                        incidents=res["incidents"])


@r.get("/systems/{system_id}/scoreboard/latest", response_model=S.Scoreboard)
def scoreboard_latest(system_id: str):
    _system(system_id)
    runs = sorted((settings.results_dir / system_id).glob("seed*/scoreboard.json"), key=lambda p: p.stat().st_mtime)
    legacy = settings.results_dir / "scoreboard.json"
    path = runs[-1] if runs else legacy
    if not runs and (system_id != "cloud_checkout" or not legacy.exists()):
        raise ApiError(404, "no_results", "No scoreboard has been run yet.",
                       hint="Run: uv run python -m causaltwin.evaluate.scoreboard")
    res = json.loads(path.read_text())
    return S.Scoreboard(params=res["params"], runtime_s=res["runtime_s"], summary=res["summary"],
                        incidents=res["incidents"])


def load_results(results_dir) -> S.ResultsBundle:
    """Every saved scoreboard (all domains and histories), the random-system generalisation and the benchmark."""
    boards = []
    for f in sorted(results_dir.glob("*/seed*/scoreboard.json")):
        res = json.loads(f.read_text())
        boards.append(S.Scoreboard(params=res["params"], runtime_s=res["runtime_s"], summary=res["summary"],
                                   incidents=res["incidents"]))
    g = results_dir / "generalization.json"
    gen = json.loads(g.read_text())["summary"] if g.exists() else None
    if gen is not None:
        gen["params"] = json.loads(g.read_text())["params"]
    b = results_dir / "benchmark.json"
    bench = None
    if b.exists():
        raw = json.loads(b.read_text())
        bench = {"params": raw["params"], "by_size": raw["by_size"]}
    h = results_dir / "generalization_hard.json"
    hard = None
    if h.exists():
        raw = json.loads(h.read_text())
        hard = {"blocks": raw["blocks"], "ci95": raw["ci95"], "engine_errors": raw["pooled"].get("engine_errors", 0),
                "n_systems": raw["pooled"]["n_systems"], "discovery": raw["pooled"]["discovery"],
                "closed_loop": raw["pooled"]["closed_loop"], "by_trait": raw["pooled"].get("by_trait", {})}
    dr = results_dir / "drift.json"
    drift = None
    if dr.exists():
        raw = json.loads(dr.read_text())
        drift = {"window_steps": raw["window_steps"], "random": raw["random"], "domains": raw["domains"]}
    return S.ResultsBundle(scoreboards=boards, generalization=gen, benchmark=bench, hard=hard, drift=drift)


@r.get("/results", response_model=S.ResultsBundle)
def get_results():
    return load_results(settings.results_dir)


@r.get("/sessions/{sid}/truth-score", response_model=S.TruthScore)
def truth_score(sid: str):
    s = _session(sid)
    if s.sim is None:
        raise ApiError(409, "no_truth", "Ground truth exists only for simulated systems.")
    from causaltwin.evaluate.truth_score import score
    sc = score(s.graph, s.sim.truth())
    return S.TruthScore(precision=sc.precision, recall=sc.recall, f1=sc.f1, shd=sc.shd, n_true=sc.n_true,
                        n_found=sc.n_found, ancestral_precision=sc.ancestral_precision,
                        missed=[list(e) for e in sc.missed], extra=[list(e) for e in sc.extra])


@r.get("/sessions/{sid}/faults", response_model=list[S.FaultOption])
def list_faults(sid: str):
    """Faults that Break-it mode can inject into this session's simulator (none for uploaded data)."""
    s = _session(sid)
    if s.sim is None:
        return []
    labels = getattr(s.sim, "FAULT_LABELS", {})
    out = [S.FaultOption(id=f, label=labels.get(f, f.replace("_", " ").capitalize())) for f in s.sim.FAULTS]
    return out + [S.FaultOption(id=k, label=label, kind="rewire") for k, (label, _) in s.sim.rewires_available().items()]


@r.post("/sessions/{sid}/break", response_model=S.BreakResult)
def break_it(sid: str, body: S.BreakRequest):
    s = _session(sid)
    if s.sim is None:
        raise ApiError(409, "no_simulator", "Break-it mode needs a simulator.")
    if body.kind == "inject_fault":
        name = body.params.get("fault")
        name = name if isinstance(name, str) else None
        if name not in s.sim.FAULTS:
            raise ApiError(422, "unknown_fault", f"No fault '{name}' in this system.", field="params.fault",
                           hint=f"Known: {list(s.sim.FAULTS)}")
        delay = int(_num(body.params, "delay", 1, 0, 1440))
        duration = int(_num(body.params, "duration", 60, 5, 240))
        severity = _num(body.params, "severity", 1.2, 0.1, 5.0) * getattr(s.sim, "fault_scale", 1.0)
        with s.lock:
            s.sim.inject_fault(name, at=s.sim.t + delay, duration=duration, severity=severity)
        label = getattr(s.sim, "FAULT_LABELS", {}).get(name, name)
        return S.BreakResult(ok=True, message=f"{label}: starts in {delay} min and lasts {duration} min.")
    if body.kind == "rewire":
        avail = s.sim.rewires_available()
        name = body.params.get("rewire")
        name = name if isinstance(name, str) else None
        if name not in avail:
            raise ApiError(422, "unknown_rewire", f"No rewire '{name}' in this system.", field="params.rewire",
                           hint=f"Known: {list(avail)}")
        if name in s.sim.rewires:
            raise ApiError(409, "already_rewired", "That change has already been made. Reset the scenario to undo it.")
        with s.lock:
            s.sim.rewire(name)
        start_job(s, "discover", lambda job: _after_rewire(s, job, avail[name][0]))
        hours = settings.drift_window // 60
        return S.BreakResult(ok=True, message=f"{avail[name][0]}. Skipping ahead {hours} simulated hours so there is "
                                              "data from after the change, then checking the graph.")
    raise ApiError(422, "unknown_kind", f"Unknown kind '{body.kind}'.")


def _num(params: dict, key: str, default: float, lo: float, hi: float) -> float:
    """A number from free-form params, clipped to [lo, hi]; anything that is not a finite number is a 422."""
    v = params.get(key, default)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ApiError(422, "invalid_param", f"params.{key} must be a number.", field=f"params.{key}")
    return float(min(max(v, lo), hi))


def _after_rewire(s: Session, job, label: str) -> None:
    """Run the system on with the change in place (published as ticks), then look for what changed."""
    deadline = time.monotonic() + 300
    while s._discover_busy and time.monotonic() < deadline:   # a scheduled re-learn is running: let it finish
        time.sleep(0.5)
    s._discover_busy = True
    was_paused, s.paused = s.paused, True   # the live loop waits, so the ticks stay in order
    try:
        job.status, job.message = "running", "Running the changed system forward"
        s.publish("job", job.event())
        for k in range(settings.drift_window):
            with s.lock:
                s.sim.step(1)
                t = s.sim.t - 1
            s.publish("tick", s.tick_payload(t))
            if k % 60 == 59:
                job.progress = 0.7 * (k + 1) / settings.drift_window
                s.publish("job", job.event())
        s.paused = was_paused
        job.progress, job.message = 0.75, "Checking the graph against the newest data"
        s.publish("job", job.event())
        s.rediscover(f"after: {label.split(':')[0].lower()}")
        try:
            s.last_risk = s.compute_risk()
            s.publish("risk", S.RiskEvent(t=s.sim.t - 1, risk=s.last_risk, horizon_steps=s.spec.failure.horizon_steps))
        except Exception as exc:  # noqa: BLE001 - the graph update is the point; risk follows on the next tick
            log.warning("risk_failed", error=str(exc))
        job.status, job.progress, job.message = "done", 1.0, "Graph checked"
        s.publish("job", job.event())
    finally:
        s.paused = was_paused
        s._discover_busy = False


app.include_router(r)
_ = FAILURE_NODE  # re-exported for clients that import from here


if settings.web_dir is not None and (settings.web_dir / "index.html").exists():
    # one-container deploy: the web app on "/" beside the API on /api/v1 (mounted last, so API routes win)
    from fastapi.staticfiles import StaticFiles

    app.mount("/", StaticFiles(directory=settings.web_dir, html=True), name="web")
