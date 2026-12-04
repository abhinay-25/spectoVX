"""Apply a fix in the true simulator and measure what really happens (vs doing nothing from the same state)."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from causaltwin.sim.base import StructuralSimulator

OBSERVE_MINUTES = 60
SETTLE = 2
PREVENTED_MAX_FAILING = 2   # at most 2 failing minutes in the next hour counts as prevented


@dataclass
class Outcome:
    changes: dict[str, float]
    failing_minutes_no_action: int
    failing_minutes_with_fix: int
    prevented: bool
    reduction: float                 # share of failing minutes avoided vs doing nothing
    p99_trace: list[float]
    failing_trace: list[int]
    means_with: dict[str, float] | None = None      # each variable's mean over the hour, with the fix
    means_without: dict[str, float] | None = None   # and doing nothing (only when both runs were made here)


def outcome(sim: StructuralSimulator, now: int, changes: dict[str, float], minutes: int = OBSERVE_MINUTES,
            settle: int = SETTLE, baseline_failing: int | None = None) -> Outcome:
    """Restore-safe: the simulator is returned to its state at call time."""
    snap = sim.snapshot()
    without = None
    if baseline_failing is None:
        sim.run_until(now + minutes)
        baseline_failing = int(sim.failing(now + settle, now + minutes).sum())
        without = sim.history(now + settle, now + minutes).mean().to_dict()
        sim.restore(snap)
    if changes:
        sim.apply_intervention(changes, at=now)
    sim.run_until(now + minutes)
    fail = sim.failing(now + settle, now + minutes)
    h = sim.history(now, now + minutes)
    p99 = h[sim.spec.failure_vars[0]].round(1).tolist()
    with_ = h.iloc[settle:].mean().to_dict()
    sim.restore(snap)
    k = int(fail.sum())
    red = 1.0 - k / baseline_failing if baseline_failing else 0.0
    return Outcome(dict(changes), baseline_failing, k, k <= PREVENTED_MAX_FAILING, round(red, 3), p99,
                   [int(x) for x in fail], with_ if without is not None else None, without)


def effective_levers(sim: StructuralSimulator, now: int, minutes: int = OBSERVE_MINUTES,
                     min_reduction: float = 0.5) -> tuple[set[str], int]:
    """Which controllables can genuinely fix this incident? Try each at its max allowed step, both ways."""
    base = outcome(sim, now, {}, minutes)
    good: set[str] = set()
    for v in sim.spec.controllables:
        lo, hi = v.bounds
        cur = float(sim.history(now - 1, now)[v.id].iloc[-1])
        step = v.max_step_change or (hi - lo)
        for target in (min(hi, cur + step), max(lo, cur - step)):
            if target == cur:
                continue
            o = outcome(sim, now, {v.id: target}, minutes, baseline_failing=base.failing_minutes_no_action)
            if base.failing_minutes_no_action and o.reduction >= min_reduction:
                good.add(v.id)
                break
    return good, base.failing_minutes_no_action


def risk_trace(o: Outcome, window: int = 5) -> list[dict]:
    """Share of failing minutes in a rolling window: a simple 'how bad is it now' line for the UI."""
    f = np.array(o.failing_trace, dtype=float)
    if not len(f):
        return []
    r = np.convolve(f, np.ones(window) / window, mode="full")[: len(f)]
    return [{"t": i + SETTLE, "value": round(float(v), 3)} for i, v in enumerate(r)]
