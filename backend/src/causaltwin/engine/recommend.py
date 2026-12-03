"""Minimum-cost fix: the cheapest change to controllable variables that brings failure risk below target.

Only levers with a causal path to failure are considered. Each candidate is searched (direction from the
model, then bisection for the smallest sufficient change); pairs are tried only if no single lever is enough.
Every option says how sure we are (weakest link on its causal path x model fit x past outcomes) and why.
The engine abstains, with a concrete next step, when no option reaches the target, confidence is low, or the
needed setting lies outside anything seen in the data.
"""
from __future__ import annotations

import itertools
import time
import uuid
from dataclasses import dataclass, field

import numpy as np

from causaltwin.engine.discovery import FAILURE_NODE, DiscoveredGraph, GraphEdge
from causaltwin.engine.scm import StructuralModel, risk

MIN_CONFIDENCE = 0.5
MIN_EFFECT = 0.05          # a lever must lower risk by at least this much to count
UNBOOTSTRAPPED_STABILITY = 0.5
ROBUST_NOISE = 1.5         # fixes must also work if unexplained variation is 50% larger than measured
ENSEMBLE_QUANTILE = 0.8    # ...and for a pessimistic member of the bootstrap ensemble (model uncertainty)


@dataclass
class Option:
    id: str
    changes: dict[str, tuple[float, float]]       # var -> (from, to)
    cost: float
    risk_before: float
    risk_after: float          # robust estimate (worse of nominal and wide-noise model)
    confidence: float
    extrapolation: bool
    path_edge_ids: list[str]
    explanation: str


@dataclass
class Recommendation:
    id: str
    target_risk: float
    risk_now: float
    options: list[Option]
    abstain: bool
    abstain_reason: str | None
    next_step: str | None
    audit: dict = field(default_factory=dict)


class Recommender:
    def __init__(self, model: StructuralModel, graph: DiscoveredGraph, horizon: int | None = None,
                 n_samples: int = 200, seed: int = 0, settle: int = 2,
                 edge_reliability: dict[str, float] | None = None, robust_noise: float = ROBUST_NOISE,
                 ensemble: list[StructuralModel] | None = None):
        self.m, self.g = model, graph
        self.spec = model.spec
        self.H = horizon or self.spec.failure.horizon_steps
        self.S, self.seed, self.settle = n_samples, seed, settle
        self.robust_noise = robust_noise
        self.ensemble = ensemble or []
        self.reliability = edge_reliability or {}
        self.current = {v.id: float(model.prep.raw[v.id].iloc[-1]) for v in self.spec.variables}
        self._cache: dict[tuple, float] = {}
        self.n_evals = 0

    # ---- risk evaluation (cached; common random numbers via fixed seed) --------------------------
    def risk_of(self, changes: dict[str, float]) -> float:
        key = tuple(sorted((k, round(v, 6)) for k, v in changes.items()))
        if key not in self._cache:
            # robust risk: the worse of the nominal model and a model with wider unexplained variation
            nominal = risk(self.m.simulate(self.H, changes, self.S, self.seed), self.settle)
            wide = risk(self.m.simulate(self.H, changes, self.S, self.seed, noise_scale=self.robust_noise), self.settle)
            members = [risk(em.simulate(self.H, changes, self.S // 2, self.seed), self.settle) for em in self.ensemble]
            pess = float(np.quantile(members, ENSEMBLE_QUANTILE)) if members else 0.0
            self._cache[key] = max(nominal, wide, pess)
            self.n_evals += 1
        return self._cache[key]

    # ---- causal paths ------------------------------------------------------------------------------
    def _stab(self, e: GraphEdge) -> float:
        if e.origin in ("definition",):
            return 1.0
        base = e.stability if e.n_boot else UNBOOTSTRAPPED_STABILITY
        if e.origin == "knowledge":
            base = max(base, 0.8)
        return base * self.reliability.get(e.id, 1.0)

    def best_path(self, lever: str) -> list[GraphEdge] | None:
        """Widest path (max of min stability) from lever to the failure node over usable causal edges."""
        edges = [e for e in self.g.causal_edges(include_definition=True) if self.m._usable(e)]
        out: dict[str, list[GraphEdge]] = {}
        for e in edges:
            out.setdefault(e.source, []).append(e)
        best: dict[str, tuple[float, list[GraphEdge]]] = {lever: (1.0, [])}
        frontier = [lever]

        def better(nw, npath, cur):
            if cur is None:
                return True
            cw, cpath = cur
            if nw > cw + 1e-9:
                return True
            if abs(nw - cw) <= 1e-9:   # tie: prefer the shorter path, then the stronger links
                if len(npath) != len(cpath):
                    return len(npath) < len(cpath)
                return sum(abs(e.strength) for e in npath) > sum(abs(e.strength) for e in cpath) + 1e-9
            return False

        while frontier:
            n = frontier.pop()
            w, path = best[n]
            for e in out.get(n, []):
                if any(p.target == e.target for p in path) or e.target == lever:
                    continue
                nw, npath = min(w, self._stab(e)), [*path, e]
                if better(nw, npath, best.get(e.target)):
                    best[e.target] = (nw, npath)
                    frontier.append(e.target)
        return best[FAILURE_NODE][1] if FAILURE_NODE in best else None

    def confidence(self, path: list[GraphEdge]) -> float:
        if not path:
            return 0.0
        weakest = min(self._stab(e) for e in path)
        fits = [self.m.models[e.target].r2 for e in path if e.target in self.m.models]
        fit = float(np.clip(min(fits), 0, 1)) if fits else 1.0
        return round(float(np.clip(weakest * (0.5 + 0.5 * fit), 0, 1)), 3)

    def explain(self, path: list[GraphEdge]) -> str:
        label = {n["id"]: n["label"] for n in self.g.nodes}
        parts = [label.get(path[0].source, path[0].source).lower()]
        for e in path:
            if e.origin == "definition":
                parts.append("failure")
                continue
            how = "from your knowledge" if e.origin == "knowledge" else (
                f"{round(e.stability * e.n_boot)}/{e.n_boot}" if e.n_boot else "not yet re-tested")
            parts.append(f"{label.get(e.target, e.target).lower()} ({e.lag} min, {how})")
        return " → ".join(parts)

    # ---- search ------------------------------------------------------------------------------------
    def _bounds(self, var: str) -> tuple[float, float]:
        v = self.spec.var(var)
        lo, hi = v.bounds
        step = v.max_step_change or (hi - lo)
        cur = self.current[var]
        return max(lo, cur - step), min(hi, cur + step)

    def _snap(self, var: str, x: float) -> float:
        return float(round(x)) if self.spec.var(var).dtype == "int" else float(x)

    def _cost(self, changes: dict[str, float]) -> float:
        c = 0.0
        for var, to in changes.items():
            v = self.spec.var(var)
            c += v.cost_per_unit * abs(to - self.current[var]) / v.range
        return round(c, 4)

    def search_single(self, var: str, target: float, r0: float) -> tuple[float, float] | None:
        """Smallest change of one lever reaching target (or the best it can do). Returns (value, risk)."""
        lo, hi = self._bounds(var)
        cur = self.current[var]
        ends = [(x, self.risk_of({var: x})) for x in {self._snap(var, lo), self._snap(var, hi)} if x != cur]
        if not ends:
            return None
        end, r_end = min(ends, key=lambda p: p[1])
        if r0 - r_end < MIN_EFFECT:
            return None
        target = min(target, r0 - MIN_EFFECT)  # a fix must lower risk meaningfully, not just cross the line
        if r_end > target:
            return end, r_end
        a, b = cur, end  # risk(a) > target >= risk(b); find the smallest change that reaches target
        for _ in range(12):
            mid = self._snap(var, (a + b) / 2)
            if mid in (a, b):
                break
            if self.risk_of({var: mid}) <= target:
                b = mid
            else:
                a = mid
        return b, self.risk_of({var: b})

    def search_pairs(self, singles: dict[str, tuple[float, float]], target: float) -> list[dict[str, float]]:
        out = []
        top = sorted(singles, key=lambda v: singles[v][1])[:4]
        for a, b in itertools.combinations(top, 2):
            best = None
            for fa, fb in itertools.product([0.5, 1.0], [0.5, 1.0]):
                ch = {a: self._snap(a, self.current[a] + fa * (singles[a][0] - self.current[a])),
                      b: self._snap(b, self.current[b] + fb * (singles[b][0] - self.current[b]))}
                r = self.risk_of(ch)
                if r <= target and (best is None or self._cost(ch) < self._cost(best)):
                    best = ch
            if best is None:
                ch = {a: singles[a][0], b: singles[b][0]}
                if self.risk_of(ch) < min(singles[a][1], singles[b][1]):
                    best = ch
            if best:
                out.append(best)
        return out

    # ---- main --------------------------------------------------------------------------------------
    def recommend(self, target_risk: float = 0.2) -> Recommendation:
        t0 = time.perf_counter()
        r0 = self.risk_of({})
        rec_id = "rec-" + uuid.uuid4().hex[:8]
        rejected: list[dict] = []
        if r0 <= target_risk:
            return Recommendation(rec_id, target_risk, r0, [], False, None, None,
                                  {"message": f"risk {r0:.0%} is already below the {target_risk:.0%} target",
                                   "time_taken_s": round(time.perf_counter() - t0, 2)})
        singles: dict[str, tuple[float, float]] = {}
        paths: dict[str, list[GraphEdge]] = {}
        for v in self.spec.controllables:
            path = self.best_path(v.id)
            if path is None:
                rejected.append({"var": v.id, "reason": "no causal path to failure"})
                continue
            res = self.search_single(v.id, target_risk, r0)
            if res is None:
                rejected.append({"var": v.id, "reason": f"changing it within its allowed step lowers risk by < {MIN_EFFECT:.0%}"})
                continue
            singles[v.id], paths[v.id] = res, path
        candidates: list[dict[str, float]] = [{v: val} for v, (val, _) in singles.items()]
        if singles and not any(r <= target_risk for _, r in singles.values()):
            candidates += self.search_pairs(singles, target_risk)
        options: list[Option] = []
        for ch in candidates:
            r = self.risk_of(ch)
            lever_paths = [paths[v] for v in ch]
            conf = min(self.confidence(p) for p in lever_paths)
            extrap = any(not (self.m.observed_min[v] <= x <= self.m.observed_max[v]) for v, x in ch.items())
            path = lever_paths[int(np.argmin([self.confidence(p) for p in lever_paths]))]
            options.append(Option(
                id="opt-" + uuid.uuid4().hex[:6],
                changes={v: (self.current[v], x) for v, x in ch.items()}, cost=self._cost(ch),
                risk_before=round(r0, 3), risk_after=round(r, 3), confidence=conf, extrapolation=extrap,
                path_edge_ids=[e.id for e in path],
                explanation="; ".join(self.explain(paths[v]) for v in ch),
            ))
        options.sort(key=lambda o: (o.risk_after > target_risk, o.cost if o.risk_after <= target_risk else o.risk_after))
        options = options[:3]
        abstain, reason, nxt = False, None, None
        if not options:
            abstain = True
            reason = "No controllable change lowers the risk. The cause may be outside your levers or not in the data."
            nxt = "Check for a hidden factor (host, network, provider) and collect data on it."
        else:
            best = options[0]
            if best.risk_after > target_risk:
                abstain = True
                reason = (f"No change we tested brings risk below {target_risk:.0%}; the best option leaves it at "
                          f"{best.risk_after:.0%}.")
                nxt = "Apply the best option as mitigation and escalate; the cause may be partly outside your levers."
            elif best.confidence < MIN_CONFIDENCE:
                abstain = True
                reason = f"Not enough evidence: the weakest link on this fix's path holds in only {best.confidence:.0%} of re-tests."
                nxt = "Run a controlled test of this change for a few minutes, or collect more data."
            elif best.extrapolation:
                (var, (_, to)), = list(best.changes.items())[:1]
                abstain = True
                reason = (f"Not enough evidence: we have no data with {self.spec.var(var).label.lower()} at {to:g} "
                          f"(seen {self.m.observed_min[var]:g}–{self.m.observed_max[var]:g}).")
                nxt = f"Run a controlled test raising {self.spec.var(var).label.lower()} to {to:g}, or collect more data."
        audit = {
            "risk_now": r0, "target_risk": target_risk, "current": {v.id: self.current[v.id] for v in self.spec.controllables},
            "rejected_candidates": rejected, "evaluations": self.n_evals,
            "fit_quality": self.m.fit_quality, "time_taken_s": round(time.perf_counter() - t0, 2),
        }
        return Recommendation(rec_id, target_risk, round(r0, 3), options, abstain, reason, nxt, audit)
