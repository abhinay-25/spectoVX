"""Live sessions: a simulated (or uploaded) system, its causal graph, model, learning state and subscribers.

CPU-heavy engine work runs in worker threads; the asyncio loop only steps the simulator and fans out events.
"""
from __future__ import annotations

import asyncio
import copy
import hashlib
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import structlog

from causaltwin.api import convert
from causaltwin.api import schemas as S
from causaltwin.api.settings import settings
from causaltwin.engine.baseline import fit_baseline
from causaltwin.engine.confidence import bootstrap_stability
from causaltwin.engine.discovery import DiscoveredGraph, GraphEdge, discover
from causaltwin.engine.drift import augment, new_links
from causaltwin.engine.hidden import unexplained_links
from causaltwin.engine.ingest import Prepared, prepare, prepare_like
from causaltwin.engine.interventions import LinkTests, from_verified_fix, natural_experiments
from causaltwin.engine.learn import EdgeReliability, MoveMemory
from causaltwin.engine.recommend import Recommender
from causaltwin.engine.scm import StructuralModel, risk
from causaltwin.engine.spec import SystemSpec

log = structlog.get_logger()
POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="engine")


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, field: str | None = None, hint: str | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.field, self.hint = status, code, message, field, hint


# ---- jobs ------------------------------------------------------------------------------------------
@dataclass
class Job:
    id: str
    kind: str
    status: str = "queued"
    progress: float = 0.0
    message: str = ""
    result: object = None
    session_id: str | None = None

    def event(self) -> S.JobEvent:
        return S.JobEvent(job_id=self.id, kind=self.kind, status=self.status, progress=self.progress,
                          message=self.message)


JOBS: dict[str, Job] = {}


# ---- graph cache (survives restarts) ----------------------------------------------------------------
def _graph_cache_path(key: str) -> Path:
    return settings.cache_dir / "graphs" / f"{key}.joblib"


def cached_discovery(spec: SystemSpec, prep: Prepared, n_boot: int) -> DiscoveredGraph:
    h = hashlib.sha256(prep.data.tobytes()).hexdigest()[:16]
    path = _graph_cache_path(f"{spec.id}_{h}_{n_boot}")
    if path.exists():
        return joblib.load(path)
    # re-tests start from the (cached) plain discovery instead of discovering again
    g = copy.deepcopy(cached_discovery(spec, prep, 0)) if n_boot else discover(spec, prep=prep)
    if n_boot:
        bootstrap_stability(spec, prep, g, n_boot=n_boot, cache_dir=settings.cache_dir / "discovery")
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(g, path)
    return g


@dataclass
class Revision:
    rev: int
    created_at: str
    graph: DiscoveredGraph
    trigger: str
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    note: str | None = None

    def api(self) -> S.CausalGraph:
        return convert.graph(self.graph, self.rev, self.created_at, self.trigger, self.added, self.removed, self.note)


@dataclass
class Session:
    id: str
    spec: SystemSpec
    sim: object | None = None                 # StructuralSimulator, or None for uploaded data
    data: pd.DataFrame | None = None          # uploaded data
    scenario_id: str | None = None
    fault_start: int | None = None
    live_start: int = 0
    revisions: list[Revision] = field(default_factory=list)
    prep: Prepared | None = None              # preparation the current equations were fitted on
    model: StructuralModel | None = None
    ensemble: list[StructuralModel] = field(default_factory=list)
    reliability: EdgeReliability = field(default_factory=EdgeReliability)
    moves: MoveMemory = field(default_factory=MoveMemory)
    recommendations: dict[str, object] = field(default_factory=dict)
    audit: list[dict] = field(default_factory=list)
    subscribers: list[asyncio.Queue] = field(default_factory=list)
    lock: threading.RLock = field(default_factory=threading.RLock)
    paused: bool = False
    last_risk: float | None = None
    _snapshot: dict | None = None
    _risk_busy: bool = False
    _discover_busy: bool = False
    recent_links: list = field(default_factory=list)   # engine.drift.NewLink: links that appeared lately
    fix_tests: dict = field(default_factory=dict)      # edge id -> engine.interventions.LinkTests, from verified fixes
    last_seen: float = field(default_factory=time.monotonic)   # last request or open stream for this session
    _task: asyncio.Task | None = None
    _loop: asyncio.AbstractEventLoop | None = None

    # ---- data ----------------------------------------------------------------------------------
    def history(self) -> pd.DataFrame:
        with self.lock:
            return self.sim.history() if self.sim is not None else self.data

    @property
    def graph(self) -> DiscoveredGraph:
        if not self.revisions:
            raise ApiError(409, "graph_not_ready", "The causal graph is still being learned.",
                           hint="Wait for the discovery job to finish (see the stream's job events).")
        return self.revisions[-1].graph

    # ---- engine --------------------------------------------------------------------------------
    def build_first_graph(self, job: Job) -> None:
        job.status, job.message = "running", "Learning the causal graph from history"
        self.publish("job", job.event())
        hist = self.history()
        if self.sim is not None:
            hist = hist.iloc[: self.live_start]
        prep = prepare(self.spec, hist)
        # show the graph and allow fixes as soon as discovery is done; re-testing each link runs afterwards
        g = cached_discovery(self.spec, prep, 0)
        job.progress, job.message = 0.7, "Fitting cause-and-effect equations"
        self.publish("job", job.event())
        self._fit(prep, g)
        g.edges += unexplained_links(self.model, g)
        self.add_revision(g, "initial history")
        if self.sim is None:   # uploaded data has no live loop: estimate the risk now and show the recent rows
            try:
                self.last_risk = self.compute_risk()
            except Exception as exc:  # noqa: BLE001 - the graph is still useful without a risk estimate
                log.warning("risk_failed", error=str(exc))
            for event, data in self.data_backlog():
                for q in list(self.subscribers):
                    if self._loop is not None:
                        self._loop.call_soon_threadsafe(_put_nowait, q, (event, data))
        job.status, job.progress, job.message = "done", 1.0, "Causal graph ready"
        self.publish("job", job.event())
        if settings.n_boot:
            start_job(self, "retest", lambda j: self._retest(j, prep))

    def _retest(self, job: Job, prep: Prepared) -> None:
        """Re-test every link on resampled history (block bootstrap) and publish the graph with its stabilities."""
        job.status, job.message = "running", f"Re-testing each link on {settings.n_boot} resampled histories"
        self.publish("job", job.event())
        g = cached_discovery(self.spec, prep, settings.n_boot)
        if self.model is not None:
            g.edges += unexplained_links(self.model, g)
        self.add_revision(g, f"re-tested {settings.n_boot} times")
        job.status, job.progress, job.message = "done", 1.0, "Every link re-tested"
        self.publish("job", job.event())

    def _fit(self, prep: Prepared, g: DiscoveredGraph) -> None:
        model = StructuralModel(self.spec, prep, g).fit()
        ens = [model.bootstrap_copy(k) for k in range(3)]
        if self.recent_links:   # links that appeared lately stay in the equations until history catches up
            for m in [model, *ens]:
                augment(m, self.recent_links)
        with self.lock:
            self.prep, self.model, self.ensemble = prep, model, ens

    def refit_on_latest(self) -> None:
        """Refit equations on all data so far (same graph). Used after a fix is applied (closed loop)."""
        prep = prepare(self.spec, self.history())
        self._fit(prep, self.graph)

    def live_model(self) -> tuple[StructuralModel, list[StructuralModel]]:
        if self.model is None:
            raise ApiError(409, "model_not_ready", "The model is still being fitted.")
        df = self.history()
        p = prepare_like(self.prep, df)
        return self.model.with_data(p), [m.with_data(p) for m in self.ensemble]

    def add_revision(self, g: DiscoveredGraph, trigger: str, note: str | None = None) -> Revision:
        tested = natural_experiments(self.spec, self.prep, g) if self.prep is not None else {}
        for e in g.edges:
            n, f = tested.get(e.id), self.fix_tests.get(e.id)
            if n is None and f is None:
                e.tests = None
                continue
            both = LinkTests(*(getattr(n, k, 0) + getattr(f, k, 0) for k in ("tested", "agreed", "opposed")))
            e.tests = {"tested": both.tested, "agreed": both.agreed, "opposed": both.opposed,
                       "from_fixes": f.tested if f else 0, "verdict": both.verdict}
        with self.lock:
            prev = self.revisions[-1].graph if self.revisions else None
            if prev is not None:  # keep confidence from the bootstrap for edges that persist
                stab = {e.id: (e.stability, e.n_boot) for e in prev.edges}
                for e in g.edges:
                    if e.id in stab and e.n_boot == 0 and e.origin == "discovered":
                        e.stability, e.n_boot = stab[e.id]
                causal = [e.stability for e in g.edges if e.kind == "causal" and e.origin == "discovered"]
                g.overall_stability = round(float(np.mean(causal)), 3) if causal else 0.0
            for lk in self.recent_links:   # keep links that appeared lately on every later revision
                if not any(e.source == lk.source and e.target == lk.target for e in g.edges):
                    g.edges.append(_recent_edge(lk))
            ids = {e.id for e in g.edges}
            old = {e.id for e in prev.edges} if prev is not None else set()
            added, removed = (sorted(ids - old), sorted(old - ids)) if prev is not None else ([], [])
            rev = Revision(len(self.revisions) + 1, convert.now_iso(), g, trigger, added, removed,
                           note or (_change_note(self.spec, g, added, removed) if prev is not None else None))
            self.revisions.append(rev)
        self.publish("graph", rev.api())
        return rev

    def record_fix_test(self, changes: dict[str, float], path_edge_ids: list[str], o) -> None:
        """A verified change is an experiment on the links it moved: record it and publish the graph again."""
        if not o.means_with or not o.means_without or not self.revisions:
            return
        g = copy.deepcopy(self.graph)
        on_path = set(path_edge_ids)
        edges = [e for e in g.edges if e.source in changes or e.id in on_path]
        sds = {v: float(self.prep.raw[v].std()) for v in self.prep.names} if self.prep is not None else {}
        agreed = from_verified_fix(edges, o.means_with, o.means_without, sds, self.fix_tests)
        n = len([e for e in edges if e.id in self.fix_tests])
        note = (f"The change just verified tested {n} link{'s' if n != 1 else ''}; {len(agreed)} moved as predicted."
                if n else None)
        self.add_revision(g, "fix verified", note)

    def rediscover(self, trigger: str) -> None:
        hist = self.history()
        prep = prepare(self.spec, hist)
        g = discover(self.spec, prep=prep)
        if self.model is not None:
            g.edges += unexplained_links(self.model, g)
            # links that appeared in the recent window: full-history discovery would hide them for days
            fresh = [lk for lk in new_links(self.model, prepare_like(self.prep, hist), settings.drift_window)
                     if not any((r.source, r.target) == (lk.source, lk.target) for r in self.recent_links)]
            if fresh:
                with self.lock:
                    self.recent_links = self.recent_links + fresh
                    for m in [self.model, *self.ensemble]:
                        augment(m, fresh)
                trigger = f"{trigger}: new link noticed"
        self.add_revision(g, trigger)

    def compute_risk(self) -> float:
        m, _ = self.live_model()
        return risk(m.simulate(self.spec.failure.horizon_steps, {}, 100, seed=0))

    def recommend(self, target_risk: float) -> object:
        m, ens = self.live_model()
        rec = Recommender(m, self.graph, edge_reliability=self.reliability.as_dict(), ensemble=ens,
                          min_moves=self.moves.shortfalls).recommend(target_risk)
        with self.lock:
            self.recommendations[rec.id] = rec
            self.audit.append({"recommendation_id": rec.id, "created_at": convert.now_iso(),
                               "evidence_edges": rec.options[0].path_edge_ids if rec.options else [],
                               "stabilities": {e.id: e.stability for e in self.graph.edges if e.kind == "causal"},
                               "fit_quality": m.fit_quality, "rejected_candidates": rec.audit.get("rejected_candidates", []),
                               "chosen_option_id": rec.options[0].id if rec.options else None, "outcome": None,
                               "time_taken_s": rec.audit.get("time_taken_s", 0.0)})
        return rec

    def baseline(self):
        prep = prepare(self.spec, self.history())
        return fit_baseline(self.spec, prep)

    # ---- streaming -----------------------------------------------------------------------------
    def publish(self, event: str, payload) -> None:
        data = payload.model_dump_json(by_alias=True) if hasattr(payload, "model_dump_json") else payload
        for q in list(self.subscribers):
            if self._loop is not None:
                self._loop.call_soon_threadsafe(_put_nowait, q, (event, data))

    def tick_payload(self, t: int) -> S.TickEvent:
        with self.lock:
            row = self.sim.history(t, t + 1)
        r = row.iloc[0]
        return S.TickEvent(t=t, time=row.index[0].isoformat(),
                           values={v.id: round(float(r[v.id]), 3) for v in self.spec.variables},
                           events=[e.id for e in self.spec.events if int(r[e.id]) == 1])

    def data_backlog(self, n: int = 360) -> list[tuple[str, str]]:
        """Uploaded data: the last n rows as ticks, then the current risk estimate (if any)."""
        if self.data is None:
            return []
        df = self.data.iloc[-n:]
        step = pd.Timedelta(self.spec.time_step)
        out = []
        for k, (ix, r) in enumerate(df.iterrows()):
            t = len(self.data) - len(df) + k
            when = ix if isinstance(ix, pd.Timestamp) else pd.Timestamp("2026-01-01") + t * step
            vals = {v.id: round(float(r[v.id]), 3) for v in self.spec.variables if np.isfinite(r[v.id])}
            evs = [e.id for e in self.spec.events if e.id in r and np.isfinite(r[e.id]) and r[e.id] > 0]
            out.append(("tick", S.TickEvent(t=t, time=when.isoformat(), values=vals, events=evs).model_dump_json()))
        if self.last_risk is not None:
            out.append(("risk", S.RiskEvent(t=len(self.data) - 1, risk=self.last_risk,
                                            horizon_steps=self.spec.failure.horizon_steps).model_dump_json()))
        return out

    async def run_live(self) -> None:
        self._loop = asyncio.get_running_loop()
        while True:
            await asyncio.sleep(1.0 / max(settings.speed, 0.1))
            if self.paused or self.sim is None or self.model is None:
                continue
            if self.subscribers:
                self.last_seen = time.monotonic()
            elif time.monotonic() - self.last_seen > settings.idle_pause_s:
                continue   # nobody is watching: do not spend the shared engine workers on this session
            with self.lock:
                self.sim.step(1)
                t = self.sim.t - 1
            self.publish("tick", self.tick_payload(t))
            if t % settings.risk_every == 0 and not self._risk_busy:
                self._risk_busy = True
                self._loop.run_in_executor(POOL, self._risk_job, t)
            if ((t - self.live_start) > 0 and (t - self.live_start) % settings.rediscover_every == 0
                    and not self._discover_busy):
                self._discover_busy = True
                start_job(self, "discover", self._scheduled_rediscover)

    def _scheduled_rediscover(self, job) -> None:
        try:
            self.rediscover("schedule")
        finally:
            self._discover_busy = False

    def _risk_job(self, t: int) -> None:
        try:
            r = self.compute_risk()
            self.last_risk = r
            self.publish("risk", S.RiskEvent(t=t, risk=r, horizon_steps=self.spec.failure.horizon_steps))
        except Exception as exc:  # noqa: BLE001 - never let a background estimate kill the loop
            log.warning("risk_failed", error=str(exc))
        finally:
            self._risk_busy = False

    def snapshot_live_start(self) -> None:
        with self.lock:
            self._snapshot = self.sim.snapshot()

    def reset(self) -> None:
        if self.sim is None or self._snapshot is None:
            raise ApiError(409, "no_simulator", "Only simulated sessions can be reset.")
        with self.lock:
            self.sim.restore(self._snapshot)
            self.reliability = EdgeReliability()
            self.moves = MoveMemory()
            undo = bool(self.recent_links or self.fix_tests)
            self.recent_links, self.fix_tests = [], {}
        if self.prep is not None:
            self.refit_on_latest()
        if undo and self.revisions:   # the rewire is undone with the rest: so is the link it added
            g = copy.deepcopy(self.revisions[-1].graph)
            g.edges = [e for e in g.edges if e.origin != "recent"]
            self.add_revision(g, "scenario reset")


def _recent_edge(lk) -> GraphEdge:
    return GraphEdge(lk.source, lk.target, lk.lag, "causal", float(lk.r), p_value=float(lk.p), origin="recent")


def _change_note(spec: SystemSpec, g: DiscoveredGraph, added: list[str], removed: list[str]) -> str:
    by_id = {e.id: e for e in g.edges}
    def lab(v: str) -> str:
        return spec.var(v).label if v in spec.column_ids else v.replace("_", " ")

    def lc(text: str) -> str:   # lower-case mid-sentence, keeping acronyms (DB, CPU)
        return " ".join(w if len(w) > 1 and w.isupper() else w.lower() for w in text.split())

    recent = [by_id[i] for i in added if i in by_id and by_id[i].origin == "recent"]
    parts = [f"New link: {lab(e.source)} now drives {lc(lab(e.target))} (appeared in the last "
             f"{settings.drift_window // 60} h; not in the older history)" for e in recent]
    causal = [i for i in added if i in by_id and by_id[i].kind == "causal" and by_id[i].origin == "discovered"]
    gone = [i for i in removed if not i.endswith(("__corr", "__hidden"))]
    if causal:
        parts.append(f"{len(causal)} cause link{'s' if len(causal) > 1 else ''} added")
    if gone:
        parts.append(f"{len(gone)} link{'s' if len(gone) > 1 else ''} dropped")
    return ". ".join(parts) + "." if parts else "No cause links changed."


def _put_nowait(q: asyncio.Queue, item) -> None:
    try:
        q.put_nowait(item)
    except asyncio.QueueFull:
        pass


def start_job(session: Session | None, kind: str, fn) -> Job:
    job = Job(id="job-" + uuid.uuid4().hex[:8], kind=kind, session_id=session.id if session else None)
    JOBS[job.id] = job

    def run():
        t0 = time.perf_counter()
        try:
            job.status = "running"
            if session:
                session.publish("job", job.event())
            out = fn(job)
            job.result = out if out is not None else job.result
            job.status, job.progress = "done", 1.0
            job.message = job.message or f"done in {time.perf_counter() - t0:.1f}s"
        except Exception as exc:
            log.exception("job_failed", kind=kind)
            job.status, job.message = "failed", str(exc)
        if session:
            session.publish("job", job.event())

    POOL.submit(run)
    return job
