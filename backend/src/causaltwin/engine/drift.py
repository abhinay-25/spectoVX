"""New links: cause and effect that appeared in recent data and the learned equations do not contain.

A system can change how it works (a deploy adds a dependency, a part wears in a new way). Rediscovering the
whole graph on all history hides such a change for days, because the old behaviour outweighs the new; running
discovery on only the recent window loses every link whose cause happened not to vary lately (levers nobody
touched). So the check is targeted: keep the learned equations, and ask of each one whether what it now leaves
unexplained, over the recent window, is predicted by the recent past of a variable it does not use.

For each modelled variable and each candidate cause (measured or outside, not already an input) at lags 1..max_lag:
the equation's recent innovations (residuals with their own persistence removed) are correlated with the
candidate's prewhitened recent values, both winsorised so an incident in the window cannot dominate. (Tried
and dropped: correlating levels with Bartlett's effective sample size. It kept slow causes such as wear, but
during an incident it flagged feedback through the effect's own past as new links on most control runs.)
So a slow-drifting new cause is a stated limit of this check. A link is reported when the
correlation is large (|r| >= MIN_R), significant after Bonferroni over every pair and lag tested (p < ALPHA),
and was absent before the window (|r| on the older history at most a third of the recent one). Causes are
taken one at a time, strongest first, and each is regressed out before the next is tested, so a variable that
merely moves with the real new cause is not reported with it. Only lagged links are tested, so the
direction is the time order. Each new link is then added to its equation as a correction term fitted on the
recent window (`augment`), so what-ifs and fixes use the system as it works now.

Measured on random systems (scripts/measure_drift.py): see docs/results/drift.json.
"""
from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from math import erfc, sqrt

import numpy as np

from causaltwin.engine.ingest import Prepared
from causaltwin.engine.scm import NodeModel, StructuralModel

WINDOW = 360       # recent rows examined (6 h at one-minute steps)
MIN_R = 0.2        # smaller dependence is not a change worth redrawing the graph for
ALPHA = 1e-3       # family-wise, Bonferroni over every (cause, effect, lag) tested
WAS_ABSENT = 1 / 3  # the same dependence on older history must be at most this share of the recent one


@dataclass
class NewLink:
    source: str
    target: str
    lag: int
    r: float          # recent correlation of the cause with the effect's innovations
    r_before: float   # the same on older history
    p: float          # Bonferroni-corrected
    coef: float       # correction term, in the effect equation's own space


class _Augmented:
    """An equation plus correction terms for links that appeared later (inputs appended at the end)."""

    def __init__(self, base, coefs: list[float]):
        self.base, self.coefs = base, np.asarray(coefs, dtype=float)

    def predict(self, X):
        X = np.asarray(X, dtype=float)
        k = len(self.coefs)
        return self.base.predict(X[:, :-k]) + X[:, -k:] @ self.coefs


def _residuals(m: StructuralModel, prep: Prepared, node: str, nm: NodeModel) -> tuple[np.ndarray, int]:
    """Residuals of `node`'s equation on every row of `prep` (in prepared space), and the first row they cover."""
    X, y = m._design(node, nm.inputs, nm.space)
    pred = nm.model.predict(X)
    if nm.space == "raw":
        pred = prep.transform(node, np.clip(pred, 1e-9, None))
        y = prep.transform(node, y)
    maxlag = max([lag for _, lag, _ in nm.inputs] + [1])
    return y - pred, maxlag


def _clip(x: np.ndarray) -> np.ndarray:
    """Winsorise at 3 robust standard deviations: an incident in the window must not drown a steady new link."""
    med = float(np.median(x))
    sd = 1.4826 * float(np.median(np.abs(x - med))) or float(x.std()) or 1.0
    return np.clip(x, med - 3 * sd, med + 3 * sd)


def _corr(a: np.ndarray, b: np.ndarray) -> float:
    a, b = _clip(a), _clip(b)
    if a.std() == 0 or b.std() == 0:
        return 0.0
    return float(np.corrcoef(a, b)[0, 1])


def _pw(x: np.ndarray) -> np.ndarray:
    """Prewhiten: remove AR(1) persistence so two slow-moving series do not look related by accident."""
    rho = float(np.clip(_rho(x), 0.0, 0.99))
    return x[1:] - rho * x[:-1]


def _rho(x: np.ndarray) -> float:
    if len(x) < 4 or x.std() == 0:
        return 0.0
    return float(np.clip(np.corrcoef(x[:-1], x[1:])[0, 1], -0.99, 0.99))


def _p(r: float, n: int, rho_a: float, rho_b: float, n_tests: int) -> float:
    """Bonferroni p of a correlation between two persistent series (Bartlett's effective sample size)."""
    k = rho_a * rho_b
    n_eff = max(4.0, n * (1 - k) / (1 + k))
    return min(1.0, erfc(abs(r) * sqrt(n_eff - 3) / sqrt(2)) * n_tests)


MAX_PER_EFFECT = 2


def new_links(model: StructuralModel, prep: Prepared, window: int = WINDOW, min_r: float = MIN_R,
              alpha: float = ALPHA) -> list[NewLink]:
    """Links that appeared in the last `window` rows of `prep` (prepared like the model's data)."""
    T = prep.data.shape[0]
    if T < 2 * window or window < 60:
        return []
    tau = model.spec.rules.max_lag
    events = set(model.event_ids)
    # causes tested: measured and outside variables. Levers are left out: their history is set by people and
    # autoscalers reacting to the system, so in a short window a lever looks like the cause of whatever it
    # reacts to (it flagged false links on every control run). A link from a lever shows up in rediscovery instead.
    cands = [c for c in prep.names if c not in events and c not in model._controllable]
    m = model.with_data(dataclasses.replace(prep, mask=None))   # same equations, every row (none skipped)
    work = []
    for node, nm in model.models.items():
        if node in model._controllable:
            continue
        resid, start = _residuals(m, prep, node, nm)
        used = {src for src, _, _ in nm.inputs}
        work.append((node, nm, resid, start, [c for c in cands if c != node and c not in used]))
    n_tests = max(1, sum(len(w[4]) for w in work) * tau)
    found: dict[frozenset, NewLink] = {}
    for node, nm, resid, start, causes in work:
        rows = np.arange(start, T)
        cut = len(rows) - window
        inn = resid[1:] - nm.resid_rho * resid[:-1]     # innovations: what is new each step
        e_rec, e_old = inn[cut:].copy(), inn[:cut - 1]
        series = {(c, lag): prep.data[rows - lag, prep.col(c)] for c in causes for lag in range(1, tau + 1)}
        white = {k: (_pw(v[cut:]), _pw(v[:cut])) for k, v in series.items()}   # aligned with e_rec, e_old
        chosen: list[tuple[str, int, float, float, float]] = []
        for _ in range(MAX_PER_EFFECT):
            best = None
            for (c, lag), (w_rec, _) in white.items():
                if any(c == ch[0] for ch in chosen) or series[(c, lag)][cut:].std() < 1e-6:
                    continue
                r = _corr(e_rec, w_rec)
                if best is None or abs(r) > abs(best[2]):
                    best = (c, lag, r, _p(r, len(e_rec), 0.0, 0.0, n_tests))
            if best is None:
                break
            c, lag, r, p = best
            r_old = _corr(e_old, white[(c, lag)][1])
            if abs(r) < min_r or p >= alpha or abs(r_old) > WAS_ABSENT * abs(r):
                break
            chosen.append((c, lag, r, r_old, p))
            # take this cause out before looking for another one (a correlate of it must not ride along)
            x = _clip(white[(c, lag)][0])
            x = x - x.mean()
            e_rec = e_rec - (np.dot(x, _clip(e_rec)) / max(np.dot(x, x), 1e-12)) * x
        if not chosen:
            continue
        # correction terms in the equation's own space: joint least squares of recent residuals on the causes
        if nm.space == "raw":
            X, y = m._design(node, nm.inputs, nm.space)
            target = (y - nm.model.predict(X))[-window:]
            cols = [prep.raw[c].to_numpy(dtype=float)[rows - lag][-window:] for c, lag, *_ in chosen]
        else:
            target = resid[cut:]
            cols = [series[(c, lag)][cut:] for c, lag, *_ in chosen]
        A = np.column_stack([col - col.mean() for col in cols])
        coefs, *_ = np.linalg.lstsq(A, _clip(target) - _clip(target).mean(), rcond=None)
        for (c, lag, r, r_old, p), coef in zip(chosen, coefs, strict=True):
            link = NewLink(c, node, lag, round(r, 4), round(r_old, 4), p, float(coef))
            key = frozenset((c, node))
            if key not in found or abs(link.r) > abs(found[key].r):
                found[key] = link   # of a->b and b->a, keep the stronger
    return sorted(found.values(), key=lambda lk: -abs(lk.r))


def augment(model: StructuralModel, links: list[NewLink]) -> StructuralModel:
    """Add each new link to its effect's equation as a fitted correction term (in place; returns the model)."""
    by_target: dict[str, list[NewLink]] = {}
    for lk in links:
        by_target.setdefault(lk.target, []).append(lk)
    for node, lks in by_target.items():
        nm = model.models.get(node)
        if nm is None:
            continue
        base, coefs, inputs = nm.model, [], list(nm.inputs)
        if isinstance(base, _Augmented):
            base, coefs = base.base, list(base.coefs)
        for lk in lks:
            inputs.append((lk.source, lk.lag, "value"))
            coefs.append(lk.coef)
        # a new object swapped in at once: a forecast running in another thread sees the old or the new, never half
        new = dataclasses.replace(nm, inputs=inputs, model=_Augmented(base, coefs))
        new.resid_tail = getattr(nm, "resid_tail", np.zeros(1))  # type: ignore[attr-defined]
        model.models[node] = new
    return model
