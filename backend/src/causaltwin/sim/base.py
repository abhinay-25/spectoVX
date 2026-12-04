"""Generic structural simulator with true do() interventions, faults, snapshots and hidden ground truth.

A domain subclass implements `_step(t)` and writes every node with `self.set(name, t, value)`.
`set` enforces interventions: a clamped variable ignores its own equation from the intervention time on,
which is exactly Pearl's do() operator. Ground truth (`truth()`) is for evaluate/ only — never the engine.
"""
from __future__ import annotations

import copy
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from causaltwin.engine.spec import SystemSpec

EPOCH = pd.Timestamp("2026-12-01 00:00:00")


@dataclass(frozen=True)
class TrueEdge:
    source: str
    target: str
    lag: int
    note: str = ""


@dataclass
class TrueGraph:
    edges: list[TrueEdge]
    latent: list[str] = field(default_factory=list)

    def observed_edges(self, exclude_self: bool = True) -> list[TrueEdge]:
        """Edges between observed nodes only (the fair target for discovery)."""
        return [
            e for e in self.edges
            if e.source not in self.latent and e.target not in self.latent
            and not (exclude_self and e.source == e.target)
        ]


@dataclass
class Fault:
    name: str
    start: int
    end: int
    severity: float = 1.0

    def active(self, t: int) -> bool:
        return self.start <= t < self.end


@dataclass(frozen=True)
class Scenario:
    id: str
    name: str
    description: str
    fault: str
    seed: int
    history_steps: int = 4320
    fault_delay: int = 10
    fault_duration: int = 75
    severity: float = 1.0
    start_minute_of_day: int = 0
    n_history_faults: int = 9


class StructuralSimulator(ABC):
    """Base class. Subclasses define LATENT names, `_init_params`, `_step`, `_truth`, `fault_levers`."""

    LATENT: tuple[str, ...] = ()
    FAULTS: tuple[str, ...] = ()
    # structural changes ("change how the system works"): id -> (label, the true edge it adds)
    REWIRES: dict[str, tuple[str, TrueEdge]] = {}  # noqa: RUF012 - overridden per domain, never mutated

    def __init__(self, spec: SystemSpec, capacity: int = 20_000, start_minute_of_day: int = 0):
        self.spec = spec
        self.capacity = capacity
        self.start_minute_of_day = start_minute_of_day
        self.columns = spec.column_ids
        self._event_ids = [e.id for e in spec.events]
        self.reset(0)

    # ---- lifecycle ---------------------------------------------------------------------------
    def reset(self, seed: int) -> None:
        self.seed = seed
        self.rng = np.random.default_rng(seed)
        names = list(self.columns) + list(self.LATENT)
        self.buf: dict[str, np.ndarray] = {n: np.zeros(self.capacity) for n in names}
        self.t = 0
        self.interventions: dict[str, tuple[float, int]] = {}
        self.faults: list[Fault] = []
        self.scheduled_events: dict[int, set[str]] = {}
        self.rewires: dict[str, int] = {}   # rewire id -> step it took effect
        self._init_params()

    @abstractmethod
    def _init_params(self) -> None: ...

    @abstractmethod
    def _step(self, t: int) -> None:
        """Compute every node at time t (use self.get / self.set)."""

    @abstractmethod
    def _truth(self) -> TrueGraph: ...

    def truth(self) -> TrueGraph:
        """The true graph now, including links added by any rewire that has taken effect."""
        g = self._truth()
        return TrueGraph(edges=g.edges + self.rewire_edges(), latent=g.latent)

    @abstractmethod
    def fault_levers(self, fault: str) -> list[str]:
        """Controllable variables that genuinely mitigate this fault (for scoring)."""

    # ---- structural change ---------------------------------------------------------------------
    def rewire(self, name: str, at: int | None = None) -> None:
        """From step `at` on, the system works differently: a new cause-and-effect link exists."""
        if name not in self.rewires_available():
            raise KeyError(name)
        self.rewires[name] = self.t if at is None else at

    def rewires_available(self) -> dict[str, tuple[str, TrueEdge]]:
        return dict(self.REWIRES)

    def rewired(self, name: str, t: int) -> bool:
        at = self.rewires.get(name)
        return at is not None and t >= at

    def rewire_edges(self) -> list[TrueEdge]:
        """True edges added by rewires active now (append these in `truth()`)."""
        avail = self.rewires_available()
        return [avail[n][1] for n in self.rewires if self.rewired(n, self.t - 1)]

    # ---- node access -------------------------------------------------------------------------
    def get(self, name: str, t: int, default: float = 0.0) -> float:
        return float(self.buf[name][t]) if t >= 0 else default

    def set(self, name: str, t: int, value: float) -> float:
        iv = self.interventions.get(name)
        if iv is not None and t >= iv[1]:
            value = iv[0]
        self.buf[name][t] = value
        return float(self.buf[name][t])

    def event(self, name: str, t: int) -> bool:
        return t >= 0 and self.buf[name][t] > 0.5

    def last_event(self, name: str, t: int, window: int) -> int | None:
        """Steps since the most recent event within window (0 = this step), else None."""
        for k in range(window + 1):
            if t - k >= 0 and self.buf[name][t - k] > 0.5:
                return k
        return None

    def fault_level(self, name: str, t: int) -> float:
        return max((f.severity for f in self.faults if f.name == name and f.active(t)), default=0.0)

    def minute_of_day(self, t: int) -> int:
        return (self.start_minute_of_day + t) % 1440

    # ---- control -----------------------------------------------------------------------------
    def step(self, n: int = 1) -> None:
        if self.t + n > self.capacity:
            self._grow(self.t + n)
        for _ in range(n):
            t = self.t
            for ev in self._event_ids:
                self.buf[ev][t] = 1.0 if ev in self.scheduled_events.get(t, ()) else 0.0
            self._step(t)
            self.t += 1

    def run_until(self, t_end: int) -> None:
        if t_end > self.t:
            self.step(t_end - self.t)

    def schedule_event(self, name: str, t: int) -> None:
        if name not in self._event_ids:
            raise KeyError(f"unknown event '{name}'")
        self.scheduled_events.setdefault(t, set()).add(name)

    def inject_fault(self, name: str, at: int | None = None, duration: int = 75, severity: float = 1.0) -> Fault:
        if name not in self.FAULTS:
            raise KeyError(f"unknown fault '{name}'. Known: {list(self.FAULTS)}")
        start = self.t if at is None else at
        fault = Fault(name, start, start + duration, severity)
        self.faults.append(fault)
        self._on_fault(fault)
        return fault

    def _on_fault(self, fault: Fault) -> None:
        """Hook: schedule the observable events a fault produces."""

    def apply_intervention(self, changes: dict[str, float], at: int | None = None) -> None:
        start = self.t if at is None else at
        for name, value in changes.items():
            if name not in self.buf:
                raise KeyError(f"unknown variable '{name}'")
            self.interventions[name] = (float(value), start)

    def clear_interventions(self) -> None:
        self.interventions.clear()

    # ---- snapshots ---------------------------------------------------------------------------
    def snapshot(self) -> dict:
        return {
            "t": self.t,
            "buf": {k: v[: self.t].copy() for k, v in self.buf.items()},
            "rng": copy.deepcopy(self.rng.bit_generator.state),
            "interventions": dict(self.interventions),
            "faults": copy.deepcopy(self.faults),
            "scheduled_events": copy.deepcopy(self.scheduled_events),
            "params": copy.deepcopy(self._params_state()),
            "rewires": dict(self.rewires),
        }

    def restore(self, snap: dict) -> None:
        self.t = snap["t"]
        for k, v in snap["buf"].items():
            self.buf[k][:] = 0.0
            self.buf[k][: len(v)] = v
        self.rng.bit_generator.state = copy.deepcopy(snap["rng"])
        self.interventions = dict(snap["interventions"])
        self.faults = copy.deepcopy(snap["faults"])
        self.scheduled_events = copy.deepcopy(snap["scheduled_events"])
        self._load_params_state(copy.deepcopy(snap["params"]))
        self.rewires = dict(snap.get("rewires", {}))

    def _params_state(self) -> dict:
        return {}

    def _load_params_state(self, state: dict) -> None:
        pass

    # ---- output ------------------------------------------------------------------------------
    def history(self, start: int = 0, end: int | None = None, include_latent: bool = False) -> pd.DataFrame:
        end = self.t if end is None else min(end, self.t)
        cols = list(self.columns) + (list(self.LATENT) if include_latent else [])
        df = pd.DataFrame({c: self.buf[c][start:end] for c in cols})
        step = pd.Timedelta(self.spec.time_step.replace("min", "min"))
        df.index = EPOCH + pd.Timedelta(minutes=self.start_minute_of_day) + step * np.arange(start, end)
        df.index.name = "time"
        for v in self.spec.variables:
            if v.dtype == "int":
                df[v.id] = df[v.id].round().astype(int)
        for ev in self._event_ids:
            df[ev] = df[ev].astype(int)
        return df

    def failing(self, start: int = 0, end: int | None = None) -> np.ndarray:
        end = self.t if end is None else min(end, self.t)
        out = np.zeros(end - start, dtype=bool)
        for c in self.spec.failure.any_of:
            out |= c.holds(self.buf[c.var][start:end])
        return out

    def _grow(self, needed: int) -> None:
        new_cap = max(needed, self.capacity * 2)
        for k, v in self.buf.items():
            nb = np.zeros(new_cap)
            nb[: self.capacity] = v
            self.buf[k] = nb
        self.capacity = new_cap
