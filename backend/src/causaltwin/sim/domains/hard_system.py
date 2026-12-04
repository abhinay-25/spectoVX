"""Hard systems: a second, independent generator, written to break assumptions the first one shares with the engine.

random_system.py invents tidy systems: Gaussian noise, one-parent-at-a-time additive effects, delays of 0-2 steps,
one-minute steps, unit scales, complete data. Real data is not like that. Each hard system draws a random subset
of these complications (listed in `sim.traits`, so results can be broken down by trait):

  heavy_tails     noise is Student-t with 3 degrees of freedom (rare large jolts)
  interactions    some effects are a product of two causes (x1 * x2), others are thresholds (only above a level)
  long_delays     delays up to 5 steps (the engine is told max_lag 5)
  feedback        a downstream variable feeds back into an upstream one (lag >= 2): a loop in time
  regime_change   half-way through history one link's strength changes (the system drifts; structure stays)
  scales          variables live on wildly different scales (1e-3 to 1e6, with offsets)
  missing         3% of measured values are missing at random, plus one outage block of 1-3% of history
  time_step       30-second or hourly steps instead of one minute (daily cycles follow the clock)

None of this code is shared with random_system.py or with the engine. Ground truth is exact, as before.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

import numpy as np
import pandas as pd
import yaml

from causaltwin.engine.spec import SystemSpec, load_spec
from causaltwin.sim.base import Scenario, StructuralSimulator, TrueEdge, TrueGraph

TRAITS = ("heavy_tails", "interactions", "long_delays", "feedback", "regime_change", "scales", "missing",
          "time_step")


@dataclass
class Effect:
    sources: tuple[str, ...]   # one source, or two for an interaction
    target: str
    lag: int
    coef: float
    form: str                  # linear | threshold | product | saturate


class HardSystemSim(StructuralSimulator):
    LATENT = ("shock",)
    FAULTS = ("shock",)
    FAULT_LABELS: ClassVar[dict[str, str]] = {"shock": "A hidden shock hits the system"}

    def __init__(self, spec: SystemSpec, effects: list[Effect], order: list[str], fault_node: str, traits: set[str],
                 scale: dict[str, tuple[float, float]], steps_per_day: int, regime: tuple[int, int, float] | None,
                 missing_seed: int, **kw):
        self.effects, self.order, self.fault_node, self.traits = effects, order, fault_node, traits
        self.scale, self.steps_per_day, self.regime, self.missing_seed = scale, steps_per_day, regime, missing_seed
        self.by_target = {n: [k for k, e in enumerate(effects) if e.target == n] for n in order}
        self.ctrl = {v.id: v for v in spec.controllables}
        self.unit: dict[str, float] = {}   # latent (unit-scale) state, before the per-variable scale is applied
        super().__init__(spec, **kw)

    def _init_params(self) -> None:
        self.p = {"settings": {k: float(np.mean(v.bounds)) for k, v in self.ctrl.items()},
                  "operators_until": 10**9, "ar": {}}

    def _params_state(self) -> dict:
        return {"settings": dict(self.p["settings"]), "operators_until": self.p["operators_until"],
                "ar": dict(self.p["ar"])}

    def _load_params_state(self, state: dict) -> None:
        self.p = {"settings": dict(state["settings"]), "operators_until": state["operators_until"],
                  "ar": dict(state["ar"])}

    def fault_levers(self, fault: str) -> list[str]:
        return []   # decided empirically

    def _u(self, name: str, t: int) -> float:
        """A variable in unit scale (what the equations use)."""
        if name in self.ctrl:
            lo, hi = self.ctrl[name].bounds
            return (self.get(name, t, (lo + hi) / 2) - (lo + hi) / 2) / ((hi - lo) / 4)
        a, b = self.scale.get(name, (1.0, 0.0))
        return (self.get(name, t, b) - b) / a

    def _noise(self, z: float, u: float) -> float:
        if "heavy_tails" in self.traits:   # Student-t(3) from a normal and a uniform-derived chi-square
            chi = -2.0 * np.log(max(u, 1e-12)) * 1.5
            return z / np.sqrt(chi / 3.0) * 0.6
        return z

    def _step(self, t: int) -> None:
        k = len(self.order) + 4
        u = self.rng.random(k)
        z = self.rng.normal(size=k)
        humans = t < self.p["operators_until"]
        if u[-1] < 1 / 300:
            self.buf["ev"][t] = 1.0
        self.set("shock", t, 2.5 * self.fault_level("shock", t))
        phase = 2 * np.pi * (t % self.steps_per_day) / self.steps_per_day
        for i, n in enumerate(self.order):
            if n == "ev":
                continue
            v = self.spec.var(n)
            if v.role == "exogenous":
                ar = 0.97 * self.p["ar"].get(n, 0.0) + 0.25 * self._noise(z[i], u[i])
                self.p["ar"][n] = ar
                self._put(n, t, 1.2 * np.sin(phase) + ar)
                continue
            if v.role == "controllable":
                if humans and u[i] < 1 / 120:
                    lo, hi = v.bounds
                    self.p["settings"][n] = float(lo + (hi - lo) * self.rng.random())
                self.set(n, t, self.p["settings"][n])
                continue
            val = 0.0
            for j in self.by_target[n]:
                e = self.effects[j]
                xs = [self._u(s, t - e.lag) for s in e.sources]
                coef = e.coef
                if self.regime and self.regime[1] == j and t >= self.regime[0]:
                    coef *= self.regime[2]
                if e.form == "linear":
                    val += coef * xs[0]
                elif e.form == "threshold":
                    val += coef * max(0.0, xs[0] - 0.3)
                elif e.form == "saturate":
                    val += coef * 2.0 * np.tanh(xs[0] / 2.0)
                else:   # product of two causes
                    val += coef * 0.6 * xs[0] * xs[1]
            k_ev = self.last_event("ev", t, 15)
            if n == self.order[-1] and k_ev is not None:
                val += 1.5 * np.exp(-k_ev / 5)
            if n == self.fault_node:
                val += self.get("shock", t)
            self._put(n, t, val + 0.35 * self._noise(z[i], u[i]))

    def _put(self, n: str, t: int, unit_value: float) -> None:
        a, b = self.scale.get(n, (1.0, 0.0))
        self.set(n, t, a * unit_value + b)

    MISSING_ROWS = 40_000

    def _missing_mask(self, n_cols: int) -> np.ndarray:
        """Fixed per system (same gaps every time the history is read); rows past MISSING_ROWS are complete."""
        if getattr(self, "_mask", None) is None or self._mask.shape[1] != n_cols:
            rng = np.random.default_rng(self.missing_seed)
            drop = rng.random((self.MISSING_ROWS, n_cols)) < 0.03
            a = int(rng.integers(600, 3000))
            drop[a: a + int(6000 * rng.uniform(0.01, 0.03)), :] = True   # an outage: everything missing a while
            self._mask = drop
        return self._mask

    def _truth(self) -> TrueGraph:
        edges = [TrueEdge(s, e.target, e.lag) for e in self.effects for s in e.sources]
        edges.append(TrueEdge("ev", self.order[-1], 0))
        edges.append(TrueEdge("shock", self.fault_node, 0, "hidden fault"))
        return TrueGraph(edges=edges, latent=["shock"])

    def history(self, start: int = 0, end: int | None = None, include_latent: bool = False) -> pd.DataFrame:
        """What a monitoring system would export: with gaps, if this system has the 'missing' trait."""
        df = super().history(start, end, include_latent)
        if "missing" not in self.traits or not len(df):
            return df
        measured = [v.id for v in self.spec.variables if v.role == "measured"]
        rows = np.arange(start, start + len(df))
        drop = self._missing_mask(len(measured))
        mask = drop[rows[rows < len(drop)]]
        out = df.copy()
        for k, c in enumerate(measured):
            col = out[c].to_numpy(dtype=float, copy=True)
            col[: len(mask)][mask[:, k]] = np.nan
            out[c] = col
        return out


def hard_system(seed: int, history: int = 6000) -> tuple[HardSystemSim, Scenario, int]:
    rng = np.random.default_rng(seed)
    traits = {t for t in TRAITS if rng.random() < 0.5}
    n = int(rng.integers(7, 12))
    n_exo, n_ctrl = int(rng.integers(1, 3)), int(rng.integers(2, 4))
    ids = [f"v{i}" for i in range(n)]
    roles = ["exogenous"] * n_exo + ["controllable"] * n_ctrl + ["measured"] * (n - n_exo - n_ctrl)
    measured = ids[n_exo + n_ctrl:]
    levers = ids[n_exo: n_exo + n_ctrl]
    max_lag = 5 if "long_delays" in traits else 2
    effects: list[Effect] = []
    forms = ["linear", "saturate"] + (["threshold", "product"] if "interactions" in traits else [])
    for j in range(n_exo + n_ctrl, n):
        cands = ids[:j]
        for src in rng.choice(cands, size=min(int(rng.integers(1, 3)), len(cands)), replace=False):
            form = str(rng.choice(forms))
            lag = int(rng.integers(1, max_lag + 1)) if rng.random() < 0.7 else 0
            sources = (str(src),)
            if form == "product":
                other = [c for c in cands if c != src]
                if not other:
                    form = "linear"
                else:
                    sources = (str(src), str(rng.choice(other)))
            effects.append(Effect(sources, ids[j], lag, float(rng.choice([-1, 1]) * rng.uniform(0.6, 1.1)), form))
    for c in levers:   # every lever matters to something
        if not any(c in e.sources for e in effects):
            effects.append(Effect((c,), str(rng.choice(measured)), 1, float(rng.choice([-1, 1]) * 0.9), "linear"))
    fail_var = measured[-1]
    if rng.random() < 0.6:   # often a lever acts on the failing variable, so some incidents are fixable
        lv = str(rng.choice(levers))
        effects.append(Effect((lv,), fail_var, 1, float(rng.choice([-1, 1]) * rng.uniform(1.0, 1.4)), "linear"))
    if "feedback" in traits and len(measured) >= 2:   # a later variable feeds back into an earlier one
        effects.append(Effect((measured[-1],), measured[0], int(rng.integers(2, max_lag + 1)),
                              float(rng.choice([-1, 1]) * 0.35), "linear"))
    order = list(ids)
    regime = (history // 2, int(rng.integers(0, len(effects))), float(rng.choice([0.4, 1.8]))) \
        if "regime_change" in traits else None
    scale = {}
    if "scales" in traits:
        for i in measured + ids[:n_exo]:
            scale[i] = (float(10 ** rng.uniform(-3, 6)), float(rng.choice([0.0, 10 ** rng.uniform(0, 6)])))
    step, per_day = ("1min", 1440)
    if "time_step" in traits:
        step, per_day = (("30s", 2880) if rng.random() < 0.5 else ("1h", 24))
    variables = []
    for i, r in zip(ids, roles, strict=True):
        v = {"id": i, "label": f"Signal {i[1:]}", "unit": "", "role": r}
        if r == "controllable":
            lo = float(rng.integers(0, 50))
            hi = lo + float(rng.integers(10, 100))
            v.update({"bounds": [lo, hi], "cost_per_unit": round(float(rng.uniform(0.5, 3)), 2),
                      "max_step_change": (hi - lo) * 0.6})
        variables.append(v)
    spec_d = {"id": f"hard_{seed}", "name": f"Hard system {seed}", "time_step": step, "variables": variables,
              "events": [{"id": "ev", "label": "Event", "effect_window": 15}],
              "failure": {"label": "Failure", "any_of": [{"var": fail_var, "op": ">", "value": 0.0}],
                          "horizon_steps": 15},
              "rules": {"max_lag": max_lag}}
    fault_node_cands = [m for m in measured if m != fail_var] + [fail_var]

    def make(spec: SystemSpec, node: str) -> HardSystemSim:
        return HardSystemSim(spec, effects, order + ["ev"], node, traits, scale, per_day, regime, seed + 7)

    spec = load_spec(yaml.safe_dump(spec_d))
    probe = make(spec, fault_node_cands[0])
    probe.reset(seed)
    probe.run_until(history)
    x = probe.buf[fail_var][:history]
    spec_d["failure"]["any_of"][0]["value"] = round(float(np.quantile(x, 0.99)), 6)
    spec = load_spec(yaml.safe_dump(spec_d))
    fault_start = history + 10
    sev = np.random.default_rng(seed + 1).uniform(0.8, 1.2, 4)

    def build(scale_: float, node: str) -> HardSystemSim:
        s_ = make(spec, node)
        s_.reset(seed)
        s_.p["operators_until"] = history
        for k in range(4):
            s_.inject_fault("shock", at=int(history * (k + 1) / 5), duration=60, severity=scale_ * sev[k])
        s_.inject_fault("shock", at=fault_start, duration=90, severity=scale_ * 1.3)
        return s_

    chosen, found = (16.0, fault_node_cands[-1]), False
    for node in fault_node_cands:
        for sc_ in (1.0, 2.0, 4.0, 8.0, 16.0):
            pr = build(sc_, node)
            pr.run_until(fault_start + 70)
            if pr.failing(fault_start + 10, fault_start + 70).sum() >= 30:
                chosen, found = (sc_, node), True
                break
        if found:
            break
    sim = build(*chosen)
    sim.fault_scale = chosen[0]  # type: ignore[attr-defined]
    sc = Scenario(f"hard_{seed}", f"Hard system {seed}", ", ".join(sorted(traits)), "shock", seed=seed,
                  history_steps=history, fault_duration=90, n_history_faults=4)
    return sim, sc, fault_start
