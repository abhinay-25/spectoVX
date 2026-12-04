"""Random systems: invented on the fly, never seen by the engine's author. The generalisation test.

Each system gets a random size, random causal wiring with random delays and random nonlinear effects, random
levers with random bounds and costs, one event, a failure rule on a downstream variable, and faults that push an
upstream variable off normal (an unobserved cause). The spec carries NO tiers and NO knowledge edges: the engine
must discover everything from data. Ground truth is exact, so discovery and every fix can be scored.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

import numpy as np
import yaml

from causaltwin.engine.spec import SystemSpec, load_spec
from causaltwin.sim.base import Scenario, StructuralSimulator, TrueEdge, TrueGraph

NONLINEAR = ("linear", "tanh", "softplus", "saturating")


def _f(kind: str, x: float) -> float:
    if kind == "linear":
        return x
    if kind == "tanh":
        return 1.5 * float(np.tanh(x))
    if kind == "softplus":
        return float(np.log1p(np.exp(min(x, 30.0)))) - 0.7
    return x / (1.0 + abs(x) / 2.0)   # saturating


@dataclass
class Link:
    source: str
    target: str
    lag: int
    coef: float
    kind: str


class RandomSystemSim(StructuralSimulator):
    """A random structural system. Build with `random_system(seed)`."""

    LATENT = ("shock",)
    FAULTS = ("shock",)
    FAULT_LABELS: ClassVar[dict[str, str]] = {"shock": "A hidden shock hits the system"}

    def __init__(self, spec: SystemSpec, links: list[Link], order: list[str], fault_node: str,
                 event_target: str, **kw):
        self.links, self.order, self.fault_node, self.event_target = links, order, fault_node, event_target
        self.parents = {n: [lk for lk in links if lk.target == n] for n in order}
        self.ctrl = {v.id: v for v in spec.controllables}
        super().__init__(spec, **kw)

    def _init_params(self) -> None:
        self.p = {"settings": {k: float(np.mean(v.bounds)) for k, v in self.ctrl.items()},
                  "operators_until": 10**9, "noise": {}}

    def _params_state(self) -> dict:
        return {"settings": dict(self.p["settings"]), "operators_until": self.p["operators_until"], "noise": dict(self.p["noise"])}

    def _load_params_state(self, state: dict) -> None:
        self.p = {"settings": dict(state["settings"]), "operators_until": state["operators_until"], "noise": dict(state["noise"])}

    def fault_levers(self, fault: str) -> list[str]:
        return []   # decided empirically (evaluate.verify.effective_levers)

    rewire_link: Link | None = None   # set by random_system(): the link a rewire adds

    def rewires_available(self) -> dict[str, tuple[str, TrueEdge]]:
        lk = self.rewire_link
        if lk is None:
            return {}
        return {"new_link": (f"{self.spec.var(lk.source).label} starts to drive {self.spec.var(lk.target).label}",
                             TrueEdge(lk.source, lk.target, lk.lag, "rewired"))}

    def _step(self, t: int) -> None:
        u = self.rng.random(len(self.order) + 4)
        z = self.rng.normal(size=len(self.order) + 4)
        humans = t < self.p["operators_until"]
        if u[-1] < 1 / 400:
            self.buf["ev"][t] = 1.0
        self.set("shock", t, 2.5 * self.fault_level("shock", t))
        m = self.minute_of_day(t)
        for k, n in enumerate(self.order):
            v = self.spec.var(n) if n != "ev" else None
            if v is not None and v.role == "exogenous":
                prev = self.p["noise"].get(n, 0.0)
                self.p["noise"][n] = 0.95 * prev + 0.3 * z[k]
                self.set(n, t, 1.2 * np.sin(2 * np.pi * m / 1440) + self.p["noise"][n])
                continue
            if v is not None and v.role == "controllable":
                if humans and u[k] < 1 / 150:   # routine retunes give the data variation to learn from
                    lo, hi = v.bounds
                    self.p["settings"][n] = float(lo + (hi - lo) * self.rng.random())
                self.set(n, t, self.p["settings"][n])
                continue
            val = 0.0
            for lk in self.parents[n]:
                x = self.get(lk.source, t - lk.lag, 0.0)
                if lk.source in self.ctrl:     # levers enter in centred units
                    lo, hi = self.ctrl[lk.source].bounds
                    x = (x - (lo + hi) / 2) / ((hi - lo) / 4)
                val += lk.coef * _f(lk.kind, x)
            if n == self.event_target:
                k_ev = self.last_event("ev", t, 20)
                if k_ev is not None:
                    val += 2.0 * np.exp(-k_ev / 6)
            lk = self.rewire_link
            if lk is not None and lk.target == n and self.rewired("new_link", t):
                val += lk.coef * _f(lk.kind, self.get(lk.source, t - lk.lag, 0.0))
            if n == self.fault_node:
                val += self.get("shock", t)
            self.set(n, t, val + 0.35 * z[k])

    def _truth(self) -> TrueGraph:
        edges = [TrueEdge(lk.source, lk.target, lk.lag) for lk in self.links]
        edges.append(TrueEdge("ev", self.event_target, 0))
        edges.append(TrueEdge("shock", self.fault_node, 0, "hidden fault"))
        return TrueGraph(edges=edges, latent=["shock"])


def _rewire_link(seed: int, links: list[Link], sources: list[str], targets: list[str]) -> Link | None:
    """A link the system does not have yet, between observed non-lever variables (used by a rewire)."""
    rng = np.random.default_rng(seed + 99)
    have = {(lk.source, lk.target) for lk in links}
    pairs = [(a, b) for a in sources for b in targets if a != b and (a, b) not in have and (b, a) not in have]
    if not pairs:
        return None
    a, b = pairs[int(rng.integers(0, len(pairs)))]
    return Link(a, b, 1, float(rng.choice([-1, 1])), "linear")


def random_system(seed: int, n_vars: int | None = None, history: int = 6000) -> tuple[RandomSystemSim, Scenario, int]:
    """Invent a system, run its history, and schedule a harmful fault right after it."""
    rng = np.random.default_rng(seed)
    n = int(n_vars or rng.integers(6, 12))
    n_exo, n_ctrl = int(rng.integers(1, 3)), int(rng.integers(2, 4))
    ids = [f"x{i}" for i in range(n)]
    roles = ["exogenous"] * n_exo + ["controllable"] * n_ctrl + ["measured"] * (n - n_exo - n_ctrl)
    order = list(ids)   # topological order: sources first
    links: list[Link] = []
    for j in range(n_exo + n_ctrl, n):
        k = int(rng.integers(1, 4))
        cands = order[:j]
        for src in rng.choice(cands, size=min(k, len(cands)), replace=False):
            lag = int(rng.integers(1, 3)) if rng.random() < 0.6 else 0
            coef = float(rng.choice([-1, 1]) * rng.uniform(0.5, 1.0))
            links.append(Link(str(src), ids[j], lag, coef, str(rng.choice(NONLINEAR))))
    # every lever must matter to something, and the failure variable must have something upstream
    measured = ids[n_exo + n_ctrl:]
    for c in ids[n_exo: n_exo + n_ctrl]:
        if not any(lk.source == c for lk in links):
            links.append(Link(c, str(rng.choice(measured)), 1, float(rng.choice([-1, 1]) * 0.8), "linear"))
    fail_var = measured[-1]
    if not any(lk.target == fail_var for lk in links):
        links.append(Link(measured[0], fail_var, 1, 0.8, "linear"))
    # in half the systems a lever acts directly and strongly on the failure variable (so some incidents are
    # fixable by one lever); in the rest, whether any lever can compensate is left to chance
    levers = ids[n_exo: n_exo + n_ctrl]
    if rng.random() < 0.5:
        lv = str(rng.choice(levers))
        if not any(lk.source == lv and lk.target == fail_var for lk in links):
            links.append(Link(lv, fail_var, 1, float(rng.choice([-1, 1]) * rng.uniform(1.0, 1.4)), "linear"))
    upstream = sorted(_ancestors(links, fail_var) & set(measured))
    fault_candidates = [str(x) for x in rng.permutation(upstream)] + [fail_var] if upstream else [fail_var]
    event_target = str(rng.choice(measured))
    fault_node = fault_candidates[0]
    variables = []
    for i, r in zip(ids, roles, strict=True):
        v = {"id": i, "label": f"Variable {i[1:]}", "unit": "", "role": r}
        if r == "controllable":
            lo = float(rng.integers(0, 20))
            hi = lo + float(rng.integers(10, 50))
            v.update({"bounds": [lo, hi], "cost_per_unit": round(float(rng.uniform(0.5, 3)), 2),
                      "max_step_change": (hi - lo) * 0.6})
        variables.append(v)
    spec_d = {"id": f"random_{seed}", "name": f"Random system {seed}", "time_step": "1min",
              "variables": variables, "events": [{"id": "ev", "label": "Event", "effect_window": 20}],
              "failure": {"label": "Failure", "any_of": [{"var": fail_var, "op": ">", "value": 0.0}],
                          "horizon_steps": 15},
              "rules": {"max_lag": 3}}
    spec = load_spec(yaml.safe_dump(spec_d))
    # calibrate the failure threshold on a dry run: normal operation fails ~1% of the time
    probe = RandomSystemSim(spec, links, order + ["ev"], fault_node, event_target)
    probe.reset(seed)
    probe.run_until(history)
    thr = float(np.quantile(probe.history()[fail_var], 0.99))
    spec_d["failure"]["any_of"][0]["value"] = round(thr, 3)
    spec = load_spec(yaml.safe_dump(spec_d))
    fault_start = history + 10
    sev_rng = np.random.default_rng(seed + 1)
    hist_sev = [float(sev_rng.uniform(0.8, 1.2)) for _ in range(4)]

    def build(scale: float, node: str) -> RandomSystemSim:
        s_ = RandomSystemSim(spec, links, order + ["ev"], node, event_target)
        s_.reset(seed)
        s_.p["operators_until"] = history
        for k in range(4):   # past incidents of the same kind (people fixed them by retuning levers)
            s_.inject_fault("shock", at=int(history * (k + 1) / 5), duration=60, severity=scale * hist_sev[k])
        s_.inject_fault("shock", at=fault_start, duration=90, severity=scale * 1.3)
        return s_

    # calibrate: the first fault location (upstream first) and the smallest strength that really hurts
    # (>= 30 failing minutes in the hour); if none does, keep the strongest try and let callers skip it
    chosen = (16.0, fault_candidates[-1])
    found = False
    for node in fault_candidates:
        for scale in (1.0, 2.0, 4.0, 8.0, 16.0):
            probe = build(scale, node)
            probe.run_until(fault_start + 70)
            if probe.failing(fault_start + 10, fault_start + 70).sum() >= 30:
                chosen, found = (scale, node), True
                break
        if found:
            break
    sim = build(*chosen)
    sim.fault_scale = chosen[0]  # type: ignore[attr-defined]
    sim.rewire_link = _rewire_link(seed, links, ids[:n_exo] + measured, measured)
    sc = Scenario(f"random_{seed}", f"Random system {seed}", "", "shock", seed=seed, history_steps=history,
                  fault_duration=90, n_history_faults=4)
    return sim, sc, fault_start


def _ancestors(links: list[Link], node: str) -> set[str]:
    out, stack = set(), [node]
    while stack:
        cur = stack.pop()
        for lk in links:
            if lk.target == cur and lk.source not in out:
                out.add(lk.source)
                stack.append(lk.source)
    return out
