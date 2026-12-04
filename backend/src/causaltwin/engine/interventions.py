"""Links tested by intervention: past changes to a lever are experiments, and a verified fix is another one.

Discovery reads cause and effect from observational patterns. A change someone made to a lever is different in
kind: the lever was set (Pearl's do()), so if its effect follows, that is evidence by intervention rather than by
correlation. This module looks for those experiments in history and scores each lever link on them.

A past change counts when it is clean:
  * isolated: no other lever changed from WINDOW steps before it until the effect window ends;
  * calm: the link's effect variable was within CALM_Z robust standard deviations of its usual level for the
    WINDOW steps before (a change made in reaction to an incident would credit the lever with the recovery).
For each clean change the effect variable's mean over the WINDOW steps after the link's delay is compared with
its mean over the WINDOW steps before. The change agrees when the effect moved in the direction the link says
(sign of the link times sign of the change) by at least MIN_MOVE standard deviations, opposes when it moved the
other way by as much, and is neutral otherwise: no visible move is not evidence against a link (a queue with
spare capacity does not respond to more servers until it is busy).

A link is shown as confirmed by intervention when at least MIN_TESTS changes moved its effect and at least
CONFIRM_SHARE of those agree; contradicted when at most 1 - CONFIRM_SHARE agree. Anything in between is reported
with its counts and no verdict. What a change to a lever tests is its total effect on the variable (directly or
through others), which is what a fix relies on. A verified fix in the live twin adds one more test per link on its
path (`from_verified_fix`).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from causaltwin.engine.discovery import FAILURE_NODE, DiscoveredGraph
from causaltwin.engine.ingest import Prepared
from causaltwin.engine.spec import SystemSpec

WINDOW = 10
CALM_Z = 1.5
MIN_MOVE = 0.05
MIN_TESTS = 3
CONFIRM_SHARE = 0.7


@dataclass
class LinkTests:
    tested: int = 0     # clean changes examined
    agreed: int = 0     # the effect moved the way the link says
    opposed: int = 0    # it moved the other way (the rest: no visible move, e.g. a queue with spare capacity)

    @property
    def verdict(self) -> str | None:
        n = self.agreed + self.opposed
        if n < MIN_TESTS:
            return None
        share = self.agreed / n
        return "confirmed" if share >= CONFIRM_SHARE else "contradicted" if share <= 1 - CONFIRM_SHARE else None


def _robust_z(x: np.ndarray) -> np.ndarray:
    med = float(np.median(x))
    sd = 1.4826 * float(np.median(np.abs(x - med))) or float(x.std()) or 1.0
    return (x - med) / sd


def natural_experiments(spec: SystemSpec, prep: Prepared, graph: DiscoveredGraph,
                        window: int = WINDOW) -> dict[str, LinkTests]:
    """Edge id -> clean past lever changes tested and how many agreed with the link's direction."""
    levers = [v.id for v in spec.controllables if v.id in prep.names]
    if not levers:
        return {}
    raw = prep.raw
    T = len(raw)
    changed = {c: np.flatnonzero(np.abs(np.diff(raw[c].to_numpy(dtype=float))) > 1e-9) + 1 for c in levers}
    out: dict[str, LinkTests] = {}
    for e in graph.edges:
        if e.kind != "causal" or e.source not in levers or e.target == FAILURE_NODE or e.target in levers \
                or e.target not in prep.names or abs(e.strength) < 1e-6:
            continue
        y = raw[e.target].to_numpy(dtype=float)
        z = _robust_z(y)
        sd = float(np.std(y)) or 1.0
        res = LinkTests()
        x = raw[e.source].to_numpy(dtype=float)
        others = np.zeros(T, dtype=bool)   # changes to any OTHER lever (a job change that resets several is not clean)
        for c, idx in changed.items():
            if c != e.source:
                others[idx] = True
        own = np.zeros(T, dtype=bool)
        own[changed[e.source]] = True
        for k in changed[e.source]:
            a, b = k - window, k + e.lag + window
            if a < 1 or b > T:
                continue
            if others[a:b].any() or own[a:k].any() or own[k + 1:b].any() or np.abs(z[a:k]).max() > CALM_Z:
                continue
            move = (y[k + e.lag: b].mean() - y[a:k].mean()) / sd
            expected = np.sign(e.strength) * np.sign(x[k] - x[k - 1])
            res.tested += 1
            if abs(move) >= MIN_MOVE:
                res.agreed += int(np.sign(move) == expected)
                res.opposed += int(np.sign(move) != expected)
        if res.tested:
            out[e.id] = res
    return out


def from_verified_fix(edges, means_with: dict[str, float], means_without: dict[str, float],
                      sds: dict[str, float], records: dict[str, LinkTests]) -> list[str]:
    """One more test per causal link on a verified fix's path: did the effect move the way the link says?

    `means_with/without`: each variable's mean over the observed hour with and without the fix (the twin's
    simulator gives both). Returns the ids of the links that agreed."""
    agreed = []
    for e in edges:
        if e.kind != "causal" or e.origin == "definition" or e.target not in means_with or e.source not in means_with:
            continue
        sd = sds.get(e.target) or 1.0
        src_move = means_with[e.source] - means_without[e.source]
        tgt_move = (means_with[e.target] - means_without[e.target]) / sd
        if abs(src_move) < 1e-9:
            continue   # the fix did not move this link's cause: no test
        r = records.setdefault(e.id, LinkTests())
        r.tested += 1
        if abs(tgt_move) < MIN_MOVE:
            continue
        ok = bool(np.sign(tgt_move) == np.sign(e.strength) * np.sign(src_move))
        r.agreed += int(ok)
        r.opposed += int(not ok)
        if ok:
            agreed.append(e.id)
    return agreed
