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
import pandas as pd

from causaltwin.engine.discovery import FAILURE_NODE, DiscoveredGraph, GraphEdge
from causaltwin.engine.scm import Rollout, StructuralModel, risk

MIN_CONFIDENCE = 0.5
MIN_EFFECT = 0.05          # a lever must lower risk by at least this much to count
UNBOOTSTRAPPED_STABILITY = 0.5
ROBUST_NOISE = 1.5         # fixes must also work if unexplained variation is 50% larger than measured
ENSEMBLE_QUANTILE = 0.8    # ...and for a pessimistic member of the bootstrap ensemble (model uncertainty)
SAFETY = 0.5               # size fixes to reach half the target risk: an engineering margin for model error
ACTIVE_WINDOW, ACTIVE_MIN = 3, 2   # failing in >= 2 of the last 3 minutes = an incident is active now
ANOMALY_Z = 4.0            # robust z-score above which a variable counts as abnormal right now
SHORT_STEPS = 4
REFUTE_PLACEBO = 0.5       # a placebo may keep at most half the effect
REFUTE_HALVES = 0.33       # each half of history must show at least a third of the effect
REFUTED_CONFIDENCE = 0.6   # confidence is cut when a check fails
MIN_LEVER_MOVES = 5        # a half of history is used for the stability check only if the lever changed this often            # in active-incident mode, levers are judged on their near-term effect


def _duration(steps: int, time_step: str) -> str:
    """A delay in the spec's own time unit: 2 steps of "1min" is "2 min", of "1h" is "2 h"."""
    sec = round(pd.Timedelta(time_step).total_seconds() * steps)
    if sec and sec % 86400 == 0:
        return f"{sec // 86400} d"
    if sec and sec % 3600 == 0:
        return f"{sec // 3600} h"
    return f"{sec // 60} min" if sec % 60 == 0 else f"{sec} s"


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
    refutation: dict | None = None   # placebo and half-data checks on this option's effect (top option only)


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
    # "risk": options compared by failure probability. "severity": an incident is active but the model expects
    # it to end by itself, which history cannot confirm; options compared by how far they push failure metrics down.
    mode: str = "risk"


class Recommender:
    def __init__(self, model: StructuralModel, graph: DiscoveredGraph, horizon: int | None = None,
                 n_samples: int = 200, seed: int = 0, settle: int = 2,
                 edge_reliability: dict[str, float] | None = None, robust_noise: float = ROBUST_NOISE,
                 ensemble: list[StructuralModel] | None = None, min_moves: dict[str, float] | None = None,
                 refute_top: bool = True):
        self.m, self.g = model, graph
        self.spec = model.spec
        self.H = horizon or self.spec.failure.horizon_steps
        self.S, self.seed, self.settle = n_samples, seed, settle
        self.robust_noise = robust_noise
        self.ensemble = ensemble or []
        self.reliability = edge_reliability or {}
        self.refute_top = refute_top
        self.min_moves = min_moves or {}          # learn.MoveMemory: lever -> signed size of a move that fell short
        self.escalated: set[str] = set()
        self.probes: dict[str, tuple[float, float]] = {}
        self.current = {v.id: float(model.prep.raw[v.id].iloc[-1]) for v in self.spec.variables}
        self._cache: dict[tuple, float] = {}
        self._sev_cache: dict[tuple, float] = {}
        self.n_evals = 0
        self.mode = "risk"
        self.root: str | None = None
        self.root_sign = 1.0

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

    def severity_of(self, changes: dict[str, float]) -> float:
        """Active-incident objective: near-term level of the root-cause variable (prepared scale, lower is better).

        Falls back to how far failure metrics sit above their limits when no root variable was localised.
        """
        key = tuple(sorted((k, round(v, 6)) for k, v in changes.items()))
        if key not in self._sev_cache:
            self._sev_cache[key] = self._severity_from(self.m.simulate(self.H, changes, self.S, self.seed))
            self.n_evals += 1
        return self._sev_cache[key]

    def _severity_from(self, r: Rollout) -> float:
        if self.root:
            z = r.z[self.root][:, self.settle - 1: self.settle - 1 + SHORT_STEPS]
            return float(np.mean(z)) * self.root_sign
        return _margin(self.spec, self.m.prep, r, self.settle)

    # ---- refutation: try to knock the top fix down before showing it --------------------------------
    def _margin(self, model: StructuralModel, changes: dict[str, float]) -> float:
        """How far past their limits the failure metrics sit, on the model's standardised scale (worst condition,
        averaged over samples and steps; above 0 means failing). Smooth, unlike a failure probability that
        jumps from 1 to 0, and safe for limits of any sign."""
        r = model.simulate(self.H, changes, self.S, self.seed)
        return _margin(self.spec, model.prep, r, self.settle)

    def refute(self, option: Option) -> dict:
        """Placebo: scramble the lever's history (in blocks) and refit the equations on the fix's path; a real
        effect should mostly vanish. Halves: refit them on each half of history; the fix should still help in
        both. Only the path's equations are refitted, with their chosen model types, so this takes seconds."""
        ch = {v: to for v, (_, to) in option.changes.items()}
        paths = [self.best_path(v) or [] for v in ch]   # every lever's own path, not only the weakest one shown
        nodes = {e.target for p in paths for e in p} - {FAILURE_NODE}
        effect = lambda m: self._margin(m, {}) - self._margin(m, ch)   # positive = the fix helps
        full = effect(self.m)
        names = [self.spec.var(v).label.lower() for v in ch]
        label = " and ".join(names)
        if full <= 1e-6:
            return {"checked": False, "passed": True, "note": "no effect to check"}
        placebo = effect(self.m.variant(nodes, scramble=set(ch), seed=self.seed))
        placebo_ok = placebo <= REFUTE_PLACEBO * full
        # a half of history in which the lever hardly moved says nothing about it: skip it rather than fail it
        moves = np.any([np.diff(self.m.prep.raw[v].to_numpy()) != 0 for v in ch], axis=0)
        mid = len(moves) // 2
        usable = [(0.0, 0.5)] * (int(moves[:mid].sum()) >= MIN_LEVER_MOVES) + [(0.5, 1.0)] * (int(moves[mid:].sum()) >= MIN_LEVER_MOVES)
        halves = [effect(self.m.variant(nodes, rows=h, seed=self.seed)) for h in usable]
        halves_ok = not halves or min(halves) >= REFUTE_HALVES * full
        halves_txt = ("holds on each half of the history" if len(halves) == 2 else
                      f"holds on the half of history where {label} changed enough to tell" if halves else
                      f"could not be checked on halves of the history ({label} changed too rarely)")
        if placebo_ok and halves_ok:
            whose = f"{label}'s history is" if len(names) == 1 else f"the history of {label} is"
            note = f"The effect disappears when {whose} scrambled, and {halves_txt}."
        elif not placebo_ok:
            note = (f"Scrambling {label}'s history leaves {placebo / full:.0%} of the effect, so it may not come "
                    f"from {label} itself.")
        else:
            note = (f"The effect is not stable across the history: on one half it is only "
                    f"{max(min(halves), 0) / full:.0%} of the full estimate.")
        # a link the person gave as knowledge is theirs to vouch for: report what the data say, do not overrule it
        given = any(p and p[0].origin == "knowledge" for p in paths)
        if given and not (placebo_ok and halves_ok):
            note = f"This fix relies on a link from your knowledge; the data alone do not confirm it. {note}"
        return {"checked": True, "passed": bool((placebo_ok and halves_ok) or given), "knowledge_link": given,
                "effect": round(full, 4),
                "placebo_effect": round(placebo, 4), "half_effects": [round(h, 4) for h in halves], "note": note}

    def _effect_sign(self, var: str) -> float | None:
        """Sign of var's effect on failure along its strongest causal path (product of link signs)."""
        path = self.best_path(var)
        if not path:
            return None
        sign = 1.0
        for e in path:
            if e.origin != "definition":
                sign *= 1.0 if e.strength >= 0 else -1.0
        # definition edges: '>' conditions mean "higher is worse"; '<' would flip
        last = path[-1]
        cond = next((c for c in self.spec.failure.any_of if c.var == last.source), None)
        if cond is not None and cond.op in ("<", "<="):
            sign = -sign
        return sign

    def localise_root(self) -> tuple[str | None, list[dict]]:
        """Where is the fire? Variables upstream of failure that are abnormal NOW (robust z vs their own history);
        the root is the abnormal one with no abnormal causal parent."""
        raw = self.m.prep.raw
        T = len(raw)
        upstream = _ancestors(self.g, FAILURE_NODE)
        cands = [v.id for v in self.spec.variables if v.role == "measured" and v.id in upstream]
        # "normal" = what is usual at this time of day (same minutes on previous days), else the whole history
        P = self.m.period
        idx = np.concatenate([np.arange(T - k * P - 15, T - k * P + 15) for k in range(1, T // P + 1)])
        idx = idx[(idx >= 0) & (idx < T - ACTIVE_WINDOW)]
        report, abnormal = [], {}
        for v in cands:
            x = raw[v].to_numpy()[idx] if len(idx) >= 60 else raw[v].to_numpy()[:-ACTIVE_WINDOW]
            med = float(np.median(x))
            mad = float(np.median(np.abs(x - med))) * 1.4826 or float(np.std(x)) or 1.0
            now = float(raw[v].iloc[-ACTIVE_WINDOW:].mean())
            z = (now - med) / mad
            sign = self._effect_sign(v)
            harmful = sign is not None and z * sign > 0   # deviating in the direction that raises failure
            report.append({"var": v, "z": round(z, 1), "now": round(now, 3), "normal": round(med, 3),
                           "harmful": harmful})
            if abs(z) >= ANOMALY_Z and harmful:
                abnormal[v] = z
        parents = {}
        for e in self.g.causal_edges():
            parents.setdefault(e.target, set()).add(e.source)
        symptoms = set(self.spec.failure_vars)   # failure metrics are symptoms: they never disqualify a root
        roots = [v for v in abnormal if not (parents.get(v, set()) & (set(abnormal) - symptoms))]
        # among roots prefer those not themselves failure metrics (the cause, not the symptom), then largest |z|
        roots.sort(key=lambda v: (v in self.spec.failure_vars, -abs(abnormal[v])))
        return (roots[0] if roots else None), report

    def objective(self, changes: dict[str, float]) -> float:
        return self.risk_of(changes) if self.mode == "risk" else self.severity_of(changes)

    def incident_active(self) -> bool:
        raw = self.m.prep.raw.iloc[-ACTIVE_WINDOW:]
        fail = np.zeros(len(raw), dtype=bool)
        for c in self.spec.failure.any_of:
            fail |= c.holds(raw[c.var].to_numpy())
        return int(fail.sum()) >= ACTIVE_MIN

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
            parts.append(f"{label.get(e.target, e.target).lower()} ({_duration(e.lag, self.spec.time_step)}, {how})")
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

    def _escalate(self, var: str, x: float) -> float:
        """A verified move on this lever fell short: never propose a smaller move in the same direction."""
        d = self.min_moves.get(var)
        cur = self.current[var]
        if not d or (x - cur) * d < 0 or abs(x - cur) >= abs(d):
            return x
        lo, hi = self._bounds(var)
        self.escalated.add(var)
        return self._snap(var, min(hi, max(lo, cur + d)))

    def _probe(self, var: str) -> None:
        """Best this lever does within its allowed step, for the record ("changing Z produces negligible improvement")."""
        lo, hi = self._bounds(var)
        cur = self.current[var]
        ends = [(x, self.objective({var: x})) for x in {self._snap(var, lo), self._snap(var, hi)} if x != cur]
        if ends:
            self.probes[var] = min(ends, key=lambda p: p[1])

    def lever_report(self, r0: float, options: list[Option], rejected: list[dict]) -> list[dict]:
        """Every lever: its best allowed setting, what it does to the objective, and the verdict."""
        why = {r["var"]: r["reason"] for r in rejected}
        out = []
        for v in self.spec.controllables:
            if v.id not in self.probes:
                continue
            to, after = self.probes[v.id]
            effect = (r0 - after) if self.mode == "risk" else ((r0 - after) / abs(r0) if r0 else 0.0)
            in_top = bool(options) and v.id in options[0].changes
            in_other = any(v.id in o.changes for o in options[1:])
            small = effect < (MIN_EFFECT if self.mode == "risk" else 0.05)
            verdict = ("recommended" if in_top else "alternative" if in_other else
                       "negligible" if small else "not chosen")
            out.append({"var": v.id, "from": self.current[v.id], "to": to,
                        "risk_after": round(after, 3) if self.mode == "risk" else None,
                        "effect": round(float(effect), 3), "verdict": verdict, "reason": why.get(v.id)})
        return out

    def search_single(self, var: str, target: float, r0: float) -> tuple[float, float] | None:
        res = self._search_single(var, target, r0)
        if res is None or var not in self.min_moves:
            return res
        x = self._escalate(var, res[0])
        return (x, self.objective({var: x})) if x != res[0] else res

    def _search_single(self, var: str, target: float, r0: float) -> tuple[float, float] | None:
        """Smallest change of one lever reaching target (or the best it can do). Returns (value, risk)."""
        lo, hi = self._bounds(var)
        cur = self.current[var]
        f = self.objective
        ends = [(x, f({var: x})) for x in {self._snap(var, lo), self._snap(var, hi)} if x != cur]
        if not ends:
            return None
        end, r_end = min(ends, key=lambda p: p[1])
        self.probes[var] = (end, r_end)   # what this lever can do at its best allowed setting
        if self.mode == "severity":
            gain = r0 - r_end
            if gain < 0.05 * r0:      # moves failure metrics by < 5%: not a lever for this incident
                return None
            target = r0 - 0.9 * gain  # smallest change that gets 90% of what this lever can do
        else:
            if r0 - r_end < MIN_EFFECT:
                return None
            # a fix must lower risk meaningfully, and is sized with a safety margin below the target
            target = min(target * SAFETY, r0 - MIN_EFFECT)
            if r_end > target:
                return end, r_end
        a, b = cur, end  # risk(a) > target >= risk(b); find the smallest change that reaches target
        for _ in range(12):
            mid = self._snap(var, (a + b) / 2)
            if mid in (a, b):
                break
            if f({var: mid}) <= target:
                b = mid
            else:
                a = mid
        return b, f({var: b})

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

    def _levers(self, target_risk: float, r0: float, rejected: list[dict]
                ) -> tuple[dict[str, tuple[float, float]], dict[str, list[GraphEdge]]]:
        """Each lever's smallest useful setting (or why it was rejected)."""
        singles: dict[str, tuple[float, float]] = {}
        paths: dict[str, list[GraphEdge]] = {}
        root_up = _ancestors(self.g, self.root) if self.mode == "severity" and self.root else None
        for v in self.spec.controllables:
            path = self.best_path(v.id)
            if path is None:
                rejected.append({"var": v.id, "reason": "no causal path to failure"})
                self._probe(v.id)
                continue
            if root_up is not None and v.id not in root_up:
                rejected.append({"var": v.id, "reason": f"does not affect {self.root}, where the problem is now"})
                self._probe(v.id)
                continue
            res = self.search_single(v.id, target_risk, r0)
            if res is None:
                what = f"moves {self.root} by < 5%" if self.mode == "severity" and self.root else \
                    f"lowers risk by < {MIN_EFFECT:.0%}"
                rejected.append({"var": v.id, "reason": f"changing it within its allowed step {what}"})
                continue
            singles[v.id], paths[v.id] = res, path
        return singles, paths

    # ---- main --------------------------------------------------------------------------------------
    def recommend(self, target_risk: float = 0.2) -> Recommendation:
        t0 = time.perf_counter()
        r0 = self.risk_of({})
        rec_id = "rec-" + uuid.uuid4().hex[:8]
        rejected: list[dict] = []
        active = self.incident_active()
        if active and r0 <= target_risk:
            # failing now, yet the model expects it to end by itself: history cannot confirm that (people
            # always intervened), so never answer "no action needed" during an active incident
            self.mode = "severity"
            self.root, anomaly_report = self.localise_root()
            if self.root:
                z_now = next(a["z"] for a in anomaly_report if a["var"] == self.root)
                self.root_sign = 1.0 if z_now > 0 else -1.0
            r0 = self.severity_of({})
        if not active and r0 <= target_risk:
            return Recommendation(rec_id, target_risk, r0, [], False, None, None,
                                  {"message": f"risk {r0:.0%} is already below the {target_risk:.0%} target",
                                   "time_taken_s": round(time.perf_counter() - t0, 2)})

        singles, paths = self._levers(target_risk, r0, rejected)
        saturated = False
        if active and self.mode == "risk" and not singles:
            # failing now and every option still shows ~100% risk: the probability of "fails at least once" is
            # saturated and cannot tell a lever that halves the failure from one that does nothing. Compare levers
            # by how far they pull the failure metrics back instead (the active-incident measure).
            saturated = True
            self.mode = "severity"
            self.root, report = self.localise_root()
            if self.root:
                z_now = next(a["z"] for a in report if a["var"] == self.root)
                self.root_sign = 1.0 if z_now > 0 else -1.0
            r0 = self.severity_of({})
            self.probes.clear()
            rejected = []
            singles, paths = self._levers(target_risk, r0, rejected)
        candidates: list[dict[str, float]] = [{v: val} for v, (val, _) in singles.items()]
        if self.mode == "risk" and singles and not any(r <= target_risk for _, r in singles.values()):
            candidates += self.search_pairs(singles, target_risk)
        options: list[Option] = []
        for ch in candidates:
            r = self.risk_of(ch) if self.mode == "risk" else min(self.risk_of(ch), 1.0)
            lever_paths = [paths[v] for v in ch]
            conf = min(self.confidence(p) for p in lever_paths)
            extrap = any(not (self.m.observed_min[v] <= x <= self.m.observed_max[v]) for v, x in ch.items())
            path = lever_paths[int(np.argmin([self.confidence(p) for p in lever_paths]))]
            options.append(Option(
                id="opt-" + uuid.uuid4().hex[:6],
                changes={v: (self.current[v], x) for v, x in ch.items()}, cost=self._cost(ch),
                risk_before=round(r0, 3), risk_after=round(r, 3), confidence=conf, extrapolation=extrap,
                path_edge_ids=[e.id for e in path],
                explanation="; ".join(self.explain(paths[v]) for v in ch) + "".join(
                    f". The last change to {self.spec.var(v).label.lower()} fell short of its forecast, so this "
                    "moves it at least as far again" for v in ch if v in self.escalated),
            ))
        if self.mode == "severity":
            sev = {o.id: self.severity_of({v: to for v, (_, to) in o.changes.items()}) for o in options}
            options.sort(key=lambda o: (sev[o.id], o.cost))
            for o in options:
                o.risk_before = 1.0   # it is failing now
        else:
            options.sort(key=lambda o: (o.risk_after > target_risk,
                                        o.cost if o.risk_after <= target_risk else o.risk_after))
        options = options[:3]
        if options and self.refute_top:
            options[0].refutation = self.refute(options[0])
            if not options[0].refutation["passed"]:
                options[0].confidence = round(options[0].confidence * REFUTED_CONFIDENCE, 3)
        abstain, reason, nxt = False, None, None
        if self.mode == "severity" and options:
            abstain = True
            where = (f" The problem is in {self.spec.var(self.root).label.lower()}, which is far from normal right now."
                     if self.root else "")
            if saturated:
                reason = (f"{self.spec.failure.label} now, and every change we tested still leaves another failure "
                          "likely soon, so failure risk cannot rank them." + where +
                          " This change pulls the failing signals back the most, so it is our best mitigation.")
            else:
                reason = (f"{self.spec.failure.label} now, but our model expects it to recover by itself, and the "
                          "history cannot confirm that: in past incidents people always stepped in." + where +
                          " This change acts on it most directly, so it is our best mitigation.")
            nxt = "Apply it, watch the next few minutes, and escalate if failures continue."
        elif not options:
            abstain = True
            reason = "No controllable change lowers the risk. The cause may be outside your levers or not in the data."
            nxt = "Look for a factor that is not in the data or not under your control, and collect data on it."
        else:
            best = options[0]
            if best.risk_after > target_risk:
                abstain = True
                reason = (f"No change we tested brings risk below {target_risk:.0%}; the best option leaves it at "
                          f"{best.risk_after:.0%}.")
                nxt = "Apply the best option as mitigation and escalate; the cause may be partly outside your levers."
            elif best.refutation and not best.refutation["passed"]:
                abstain = True
                reason = "The fix did not survive a check. " + best.refutation["note"]
                nxt = "Run a controlled test of this change for a few minutes before relying on it."
            elif best.confidence < MIN_CONFIDENCE:
                abstain = True
                path = [e for e in self.g.edges if e.id in set(best.path_edge_ids) and e.origin == "discovered"]
                tested = [e for e in path if e.n_boot]
                label = {n["id"]: n["label"] for n in self.g.nodes}
                if path and len(tested) == len(path):
                    w = min(tested, key=lambda e: e.stability)
                    reason = (f"Not enough evidence ({best.confidence:.0%} sure): the weakest link, "
                              f"{label.get(w.source, w.source).lower()} to {label.get(w.target, w.target).lower()}, held in "
                              f"{round(w.stability * w.n_boot)} of {w.n_boot} re-tests on resampled history.")
                else:
                    reason = (f"Not enough evidence yet ({best.confidence:.0%} sure): the links on this fix's path have "
                              "not been re-tested on resampled history.")
                nxt = "Run a controlled test of this change for a few minutes, or collect more data."
            elif best.extrapolation:
                (var, (_, to)), = list(best.changes.items())[:1]
                abstain = True
                reason = (f"Not enough evidence: we have no data with {self.spec.var(var).label.lower()} at {to:g} "
                          f"(seen {self.m.observed_min[var]:g}–{self.m.observed_max[var]:g}).")
                nxt = f"Run a controlled test raising {self.spec.var(var).label.lower()} to {to:g}, or collect more data."
        audit = {
            "risk_now": r0, "target_risk": target_risk, "mode": self.mode, "incident_active": active,
            "root": self.root, "current": {v.id: self.current[v.id] for v in self.spec.controllables},
            "rejected_candidates": rejected, "evaluations": self.n_evals,
            "escalated_after_shortfall": sorted(self.escalated),
            "risk_saturated": bool(saturated),
            "levers": self.lever_report(r0, options, rejected),
            "fit_quality": self.m.fit_quality, "time_taken_s": round(time.perf_counter() - t0, 2),
        }
        return Recommendation(rec_id, target_risk, round(1.0 if self.mode == "severity" else r0, 3), options,
                              abstain, reason, nxt, audit, self.mode)


def _ancestors(g: DiscoveredGraph, node: str | None) -> set[str]:
    if node is None:
        return set()
    parents: dict[str, set[str]] = {}
    for e in g.causal_edges(include_definition=True):
        parents.setdefault(e.target, set()).add(e.source)
    out, stack = set(), [node]
    while stack:
        for p in parents.get(stack.pop(), ()):
            if p not in out:
                out.add(p)
                stack.append(p)
    return out


def _margin(spec, prep, r: Rollout, settle: int) -> float:
    """Distance of the worst failure metric past its limit, standardised scale, mean over samples and steps."""
    worst = None
    for c in spec.failure.any_of:
        lim = float(prep.transform(c.var, [c.value])[0])
        d = r.z[c.var][:, settle:] - lim
        if c.op in ("<", "<="):
            d = -d
        worst = d if worst is None else np.maximum(worst, d)
    return float(np.mean(worst))
