"""Second baseline: Granger-style root cause, the classic statistical answer without a structural model.

For each lever, test whether its recent past helps predict the failure metric beyond the metric's own past
(an F-test on lagged least squares, lags 1..max_lag). The lever with the strongest evidence (smallest p) is
the "root cause"; the fix moves it by its largest allowed step in the direction its summed coefficient says
lowers the metric. This is what a competent analyst does with a time-series toolbox: it uses time order (so it
beats plain correlation) but it does not model paths, confounders, or what happens after the lever is set.
"""
from __future__ import annotations

import numpy as np
from scipy import stats

from causaltwin.engine.baseline import BaselineFix
from causaltwin.engine.ingest import Prepared
from causaltwin.engine.spec import SystemSpec


def _lagged(x: np.ndarray, lags: int) -> np.ndarray:
    return np.column_stack([x[lags - k: len(x) - k] for k in range(1, lags + 1)])


def granger_ranking(spec: SystemSpec, prep: Prepared, lags: int | None = None) -> list[dict]:
    """Levers by Granger evidence on the (first) failure metric: [{var, p, effect}], strongest first."""
    lags = lags or spec.rules.max_lag
    cond = spec.failure.any_of[0]
    y = prep.data[:, prep.col(cond.var)]
    Y = y[lags:]
    own = _lagged(y, lags)
    ones = np.ones((len(Y), 1))
    X0 = np.hstack([ones, own])
    rss0 = float(np.sum((Y - X0 @ np.linalg.lstsq(X0, Y, rcond=None)[0]) ** 2))
    out = []
    for v in spec.controllables:
        if v.id not in prep.names:
            continue
        x = prep.data[:, prep.col(v.id)]
        if x.std() == 0:
            continue
        X1 = np.hstack([X0, _lagged(x, lags)])
        beta = np.linalg.lstsq(X1, Y, rcond=None)[0]
        rss1 = float(np.sum((Y - X1 @ beta) ** 2))
        df1, df2 = lags, len(Y) - X1.shape[1]
        f = ((rss0 - rss1) / df1) / max(rss1 / df2, 1e-12)
        out.append({"var": v.id, "p": float(stats.f.sf(f, df1, df2)), "effect": float(beta[-lags:].sum())})
    return sorted(out, key=lambda r: r["p"])


def granger_fix(spec: SystemSpec, prep: Prepared, current: dict[str, float]) -> BaselineFix | None:
    """Move the top Granger lever by its largest allowed step, the way that lowers the failure metric."""
    rank = granger_ranking(spec, prep)
    if not rank:
        return None
    top = rank[0]
    v = spec.var(top["var"])
    lo, hi = v.bounds
    cur = float(current[v.id])
    step = v.max_step_change or (hi - lo)
    worse_when_high = spec.failure.any_of[0].op in (">", ">=")
    # raising the lever raises the metric when effect > 0; we want the metric to move away from its limit
    up = (top["effect"] < 0) == worse_when_high
    to = float(np.clip(cur + step if up else cur - step, lo, hi))
    if v.dtype == "int":
        to = float(round(to))
    cost = v.cost_per_unit * abs(to - cur) / v.range
    return BaselineFix(v.id, cur, to, round(cost, 4), float("nan"), float("nan"), "granger")
