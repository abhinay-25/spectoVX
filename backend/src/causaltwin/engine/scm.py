"""Structural causal model learned from the discovered graph, and Monte Carlo do() roll-outs.

Each modelled node gets one equation from its causal parents (at their lags), its own discovered lags,
and the "recently happened" window of any event that causes it. Equations are fitted in the prepared space
(log where skewed, standardised). Ridge and gradient boosting are both tried; time-ordered validation picks.

Unexplained deviations persist: real incidents (a degraded provider, a bad host) stay until they end. Each
node's residual is modelled as an AR(1) process whose persistence is estimated from history, so the current
incident's deviation carries into the forecast instead of vanishing on the next step.

do(): an intervened variable is clamped from the intervention step on; its own equation is ignored.
Common random numbers: the same noise draws are used for every scenario compared under one seed.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from sklearn.dummy import DummyRegressor
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from threadpoolctl import threadpool_limits

from causaltwin.engine.discovery import FAILURE_NODE, DiscoveredGraph
from causaltwin.engine.ingest import Prepared
from causaltwin.engine.spec import SystemSpec

RANGE_SLACK = 0.2
MIN_STABILITY = 0.5      # only stable links become equations (when a bootstrap has run)
PARSIMONY_R2 = 0.02      # keep a node's own past only if it improves validation R2 by more than this
SELECT_STEPS = 8         # equations are chosen by how well they forecast this many steps ahead
STRESS_WEIGHT = 10.0     # ...weighting minutes near or during failure this much more than calm minutes


@dataclass
class NodeModel:
    node: str
    inputs: list[tuple[str, int, str]]   # (source, lag, kind) kind: "value" | "window"
    model: object
    kind: str                             # "ridge" | "hgb" | "hgb_fine" | "mean" (no known causes)
    space: str                            # "z" (prepared: log/standardised) | "raw" (original units)
    r2: float
    resid_sd: float
    resid_rho: float
    big_rho: float = 0.0       # persistence of LARGE deviations (incidents), estimated separately
    big_threshold: float = 0.0  # |deviation| above which big_rho applies (2 residual sd)


@dataclass
class Rollout:
    z: dict[str, np.ndarray]              # node -> (S, H) values in prepared space
    raw: dict[str, np.ndarray]            # node -> (S, H) raw units
    failing: np.ndarray                   # (S, H) bool
    clamped: list[str] = field(default_factory=list)


def _topo_order(nodes: list[str], same_step: list[tuple[str, str]], spec: SystemSpec) -> list[str]:
    """Order nodes so that every same-step parent is computed first. Breaks rare cycles by spec tier."""
    remaining = set(nodes)
    deps = {n: {s for s, t in same_step if t == n and s in remaining} for n in nodes}
    order: list[str] = []
    while remaining:
        ready = sorted([n for n in remaining if not (deps[n] & remaining)],
                       key=lambda n: (spec.tier_of(n) if spec.tier_of(n) is not None else 99, n))
        if not ready:  # cycle: take the lowest tier node
            ready = [min(remaining, key=lambda n: (spec.tier_of(n) if spec.tier_of(n) is not None else 99, n))]
        n = ready[0]
        order.append(n)
        remaining.discard(n)
    return order


class StructuralModel:
    def __init__(self, spec: SystemSpec, prep: Prepared, graph: DiscoveredGraph):
        self.spec, self.prep, self.graph = spec, prep, graph
        self.names = prep.names
        self.event_ids = [e.id for e in spec.events]
        self.windows = {e.id: e.effect_window for e in spec.events}
        self.models: dict[str, NodeModel] = {}
        self.innovations: dict[str, np.ndarray] = {}
        self._controllable = {v.id for v in spec.controllables}
        raw = prep.raw
        self.observed_min = {c: float(raw[c].min()) for c in raw.columns}
        self.observed_max = {c: float(raw[c].max()) for c in raw.columns}
        self.observed_std = {c: float(raw[c].std()) or 1.0 for c in raw.columns}
        self.period = self._period()

    # ---- design ---------------------------------------------------------------------------------
    def _period(self) -> int:
        ts = self.spec.time_step
        minutes = int(ts[:-3]) if ts.endswith("min") else (int(ts[:-1]) * 60 if ts.endswith("h") else 1)
        return max(1, 1440 // max(minutes, 1))

    def modelled_nodes(self) -> list[str]:
        return [v.id for v in self.spec.variables if v.role != "exogenous"]

    def _usable(self, e) -> bool:
        if e.origin in ("knowledge", "definition"):
            return True
        return e.n_boot == 0 or e.stability >= MIN_STABILITY

    def _inputs(self, node: str, own_lags: bool = True) -> list[tuple[str, int, str]]:
        ins: list[tuple[str, int, str]] = []
        for e in self.graph.parents(node):
            if e.source == FAILURE_NODE or not self._usable(e):
                continue
            if e.source in self.event_ids:
                ins.append((e.source, 0, "window"))
                continue
            for lag in [e.lag, *e.alt_lags]:
                ins.append((e.source, lag, "value"))
        if own_lags:
            for lag in self.graph.self_lags.get(node, []):
                ins.append((node, lag, "value"))
        if not any(s == node for s, _, _ in ins) and self._needs_own_lag(node):
            ins.append((node, 1, "value"))
        return list(dict.fromkeys(ins))

    def _needs_own_lag(self, node: str) -> bool:
        # controllables are sticky settings: their previous value is always informative
        return self.spec.var(node).role == "controllable"

    def _window_series(self, ev: str) -> np.ndarray:
        x = self.prep.raw[ev].to_numpy()
        w = self.windows[ev]
        c = np.convolve(x, np.ones(w), mode="full")[: len(x)]
        return (c > 0).astype(float)

    def _raw_filled(self) -> np.ndarray:
        """Raw values with missing cells at the column's typical level (where the prepared data puts them: z = 0)."""
        arr = self.prep.raw.to_numpy(dtype=float)
        bad = ~np.isfinite(arr)
        if bad.any():
            arr = arr.copy()
            for j in np.flatnonzero(bad.any(axis=0)):
                name = str(self.prep.raw.columns[j])
                arr[bad[:, j], j] = float(np.asarray(self.prep.inverse(name, np.array([0.0])))[0])
        return arr

    def _design(self, node: str, inputs, space: str = "z") -> tuple[np.ndarray, np.ndarray]:
        z = self.prep.data if space == "z" else self._raw_filled()
        T = z.shape[0]
        maxlag = max([lag for _, lag, _ in inputs] + [1])
        cols = []
        for src, lag, kind in inputs:
            if kind == "window":
                s = self._window_series(src)
            else:
                s = z[:, self.prep.col(src)]
            cols.append(s[maxlag - lag: T - lag] if lag else s[maxlag:])
        X = np.column_stack(cols) if cols else np.zeros((T - maxlag, 0))
        y = z[maxlag:, self.prep.col(node)]
        if self.prep.mask is not None:
            ok = ~self.prep.mask[maxlag:, self.prep.col(node)]
            X, y = X[ok], y[ok]
        return X, y

    # ---- fit ------------------------------------------------------------------------------------
    def fit(self, seed: int = 0) -> StructuralModel:
        # small data: one thread per fit is faster and avoids oversubscribing cores shared with other work
        with threadpool_limits(limits=1):
            return self._fit(seed)

    def _fit(self, seed: int) -> StructuralModel:
        self._stress = self._stress_mask()
        for node in self.modelled_nodes():
            best = None  # (score, kind, r2, inputs)
            variants = [False, True] if self.graph.self_lags.get(node) else [True]
            spaces = ["z", "raw"] if self.prep.transforms.get(node) == "log" else ["z"]
            for own in variants:
                inputs = self._inputs(node, own_lags=own)
                _, yz = self._design(node, inputs, "z")
                cut = int(len(yz) * 0.8)
                for space in spaces:
                    X, y = self._design(node, inputs, space)
                    # no known causes: model the variable as its typical level plus persistent deviations
                    kinds = ("ridge", "hgb", "hgb_fine") if X.shape[1] else ("mean",)
                    for kind in kinds:
                        mdl = self._new(kind, seed)
                        mdl.fit(X[:cut], y[:cut])
                        r2 = self._multistep_r2(node, inputs, space, mdl, X, y, yz, cut)
                        # parsimony: own-past inertia must earn its place over explaining by causes
                        score = r2 - (PARSIMONY_R2 if own and len(variants) == 2 else 0.0)
                        score -= 0.005 if kind != "ridge" else 0.0  # prefer the simpler model on ties
                        if best is None or score > best[0]:
                            best = (score, kind, r2, inputs, space)
            _, kind, r2, inputs, space = best
            X, y = self._design(node, inputs, space)
            mdl = self._new(kind, seed)
            mdl.fit(X, y)
            pred_all = mdl.predict(X)
            if space == "raw":
                pred_all = self.prep.transform(node, np.clip(pred_all, 1e-9, None))
                y = self.prep.transform(node, y)
            resid = y - pred_all
            rho = float(np.corrcoef(resid[:-1], resid[1:])[0, 1]) if len(resid) > 3 and resid.std() > 0 else 0.0
            rho = float(np.clip(rho, 0.0, 0.98))
            innov_sd = float(resid.std() * np.sqrt(max(1 - rho**2, 1e-4)))
            # incidents are a regime: large deviations persist far longer than everyday noise
            thr = 2.0 * float(resid.std())
            big = np.abs(resid[:-1]) > thr
            if big.sum() >= 10:
                a, b = resid[:-1][big], resid[1:][big]
                big_rho = float(np.clip(np.sum(a * b) / np.sum(a * a), rho, 0.99))
            else:
                big_rho = rho
            self.models[node] = NodeModel(node, inputs, mdl, kind, space, round(r2, 4), innov_sd, rho,
                                          round(big_rho, 4), thr)
            self.models[node].resid_tail = resid[-10:]  # type: ignore[attr-defined]
            # what this equation leaves unexplained, with its own persistence removed (used by engine/hidden.py)
            self.innovations[node] = resid[1:] - rho * resid[:-1]
        self._exo_noise, self._exo_method, self._exo_rho = {}, {}, {}
        H = self.spec.failure.horizon_steps
        for v in self.spec.exogenous:
            s = self.prep.data[:, self.prep.col(v.id)]
            rho = float(np.clip(np.corrcoef(s[:-1], s[1:])[0, 1], 0, 0.999)) if s.std() > 0 else 0.0
            # pick the forecast that predicts history better H steps ahead: same time yesterday, or
            # the current level decaying towards normal (AR(1))
            err_ar = np.mean(np.abs(s[H:] - (rho ** H) * s[:-H]))
            err_season = np.mean(np.abs(s[self.period:] - s[: -self.period])) if len(s) > 2 * self.period else np.inf
            method = "seasonal" if err_season < err_ar else "ar1"
            self._exo_method[v.id], self._exo_rho[v.id] = method, rho
            if method == "seasonal":
                d = s[self.period:] - s[: -self.period]
                self._exo_noise[v.id] = float(np.std(d)) * 0.5
            else:
                self._exo_noise[v.id] = float(s.std() * np.sqrt(max(1 - rho**2, 1e-4)))
        return self

    def _stress_mask(self) -> np.ndarray:
        """Minutes that are failing, or fail within the next horizon (from the spec's failure rule)."""
        raw = self.prep.raw
        fail = np.zeros(len(raw), dtype=bool)
        for c in self.spec.failure.any_of:
            fail |= c.holds(raw[c.var].to_numpy())
        H = self.spec.failure.horizon_steps
        soon = np.convolve(fail.astype(float), np.ones(H + 1), mode="full")[H: H + len(fail)] > 0
        return fail | soon

    def _multistep_r2(self, node, inputs, space, mdl, X, y, yz, cut, k: int = SELECT_STEPS,
                      stride: int = 8) -> float:
        """R2 of forecasts 1..k steps ahead on held-out data (prepared scale).

        Own-past inputs are fed with the model's own earlier predictions (as in a real forecast); other inputs
        use observed values. The unexplained deviation at the forecast origin carries forward as rho^j, with
        rho estimated on training residuals. This is what the equation is used for, so it is how we choose it.
        """
        to_z = (lambda v: self.prep.transform(node, np.clip(v, 1e-9, None))) if space == "raw" else (lambda v: v)
        train_pred = mdl.predict(X[:cut])
        r_tr = to_z(y[:cut]) - to_z(train_pred)
        rho = float(np.clip(np.corrcoef(r_tr[:-1], r_tr[1:])[0, 1], 0, 0.98)) if r_tr.std() > 0 else 0.0
        own_cols = [(c, lag) for c, (src, lag, kind) in enumerate(inputs) if src == node and kind == "value"]
        starts = np.arange(cut + max([lag for _, lag in own_cols] + [1]) + 1, len(y) - k, stride)
        if not len(starts):
            return -np.inf
        r0 = to_z(y[starts - 1]) - to_z(mdl.predict(X[starts - 1]))   # deviation at the forecast origin
        preds = np.zeros((len(starts), k))   # in model space
        for j in range(k):
            rows = X[starts + j].copy()
            for c, lag in own_cols:
                if j - lag >= 0:
                    rows[:, c] = preds[:, j - lag]
            preds[:, j] = mdl.predict(rows)
        fz = np.column_stack([to_z(preds[:, j]) + (rho ** (j + 1)) * r0 for j in range(k)])
        truth = np.column_stack([yz[starts + j] for j in range(k)])
        # accuracy where it matters: forecasts that start near or during failure count STRESS_WEIGHT times more
        offset = len(self.prep.raw) - len(yz)
        w = np.where(self._stress[starts + offset], STRESS_WEIGHT, 1.0)[:, None]
        mean = np.sum(w * truth) / np.sum(w * np.ones_like(truth))
        ss = float(np.sum(w * (truth - mean) ** 2)) or 1.0
        return 1 - float(np.sum(w * (truth - fz) ** 2)) / ss

    def with_data(self, prep: Prepared) -> StructuralModel:
        """Same fitted equations, newer data (prepared with prepare_like). Cheap: no refitting.

        Residual state is re-anchored on the newest minute so ongoing incidents persist in the forecast.
        """
        clone = StructuralModel.__new__(StructuralModel)
        clone.__dict__.update(self.__dict__)
        clone.prep = prep
        clone.models = {}
        for node, nm in self.models.items():
            new = NodeModel(node, nm.inputs, nm.model, nm.kind, nm.space, nm.r2, nm.resid_sd, nm.resid_rho, nm.big_rho, nm.big_threshold)
            new.resid_tail = np.array([clone._last_residual(node, nm)])  # type: ignore[attr-defined]
            clone.models[node] = new
        return clone

    def _last_residual(self, node: str, nm: NodeModel) -> float:
        X, y = self._design(node, nm.inputs, nm.space)
        if not len(y):
            return 0.0
        pred = nm.model.predict(X[-1:])
        if nm.space == "raw":
            return float(self.prep.transform(node, [max(float(y[-1]), 1e-9)])[0]
                         - self.prep.transform(node, [max(float(pred[0]), 1e-9)])[0])
        return float(y[-1] - pred[0])

    def bootstrap_copy(self, seed: int, block: int = 360) -> StructuralModel:
        """Same equations (inputs, model type, space) refitted on block-resampled history rows.

        Members disagree where data is thin (e.g. the few minutes of each past incident): that spread is the
        model's uncertainty about the learned function, used to make recommendations robust.
        """
        with threadpool_limits(limits=1):
            return self._bootstrap_copy(seed, block)

    def _bootstrap_copy(self, seed: int, block: int) -> StructuralModel:
        rng = np.random.default_rng(seed)
        clone = StructuralModel(self.spec, self.prep, self.graph)
        clone._stress = getattr(self, "_stress", None)
        clone._exo_noise, clone._exo_method, clone._exo_rho = self._exo_noise, self._exo_method, self._exo_rho
        for node, nm in self.models.items():
            X, y = self._design(node, nm.inputs, nm.space)
            n = len(y)
            starts = rng.integers(0, max(n - block, 1), size=int(np.ceil(n / block)))
            rows = np.concatenate([np.arange(st, min(st + block, n)) for st in starts])
            mdl = self._new(nm.kind, seed)
            mdl.fit(X[rows], y[rows])
            new = NodeModel(node, nm.inputs, mdl, nm.kind, nm.space, nm.r2, nm.resid_sd, nm.resid_rho, nm.big_rho, nm.big_threshold)
            new.resid_tail = nm.resid_tail  # type: ignore[attr-defined]
            clone.models[node] = new
        return clone

    def variant(self, nodes: set[str], rows: tuple[float, float] | None = None, scramble: set[str] | None = None,
                seed: int = 0, block: int = 360) -> StructuralModel:
        """Same equations (inputs, model type, space), refitted for `nodes` only; other nodes keep their models.

        rows: fit on a share of history, e.g. (0, 0.5) for the first half (does the effect hold on each half?).
        scramble: block-shuffle these inputs' history before fitting (placebo: does the effect vanish when their
        real history is replaced by their own values in random order?).
        """
        with threadpool_limits(limits=1):
            rng = np.random.default_rng(seed)
            clone = StructuralModel.__new__(StructuralModel)
            clone.__dict__.update(self.__dict__)
            clone.models = dict(self.models)
            for node in nodes:
                nm = self.models.get(node)
                if nm is None:
                    continue
                X, y = self._design(node, nm.inputs, nm.space)
                n = len(y)
                if scramble:
                    cols = [k for k, (src, _, kind) in enumerate(nm.inputs) if src in scramble and kind != "window"]
                    if cols:
                        X = X.copy()
                        starts = rng.permutation(np.arange(0, n, block))
                        order = np.concatenate([np.arange(st, min(st + block, n)) for st in starts])
                        X[:, cols] = X[order][:, cols]
                lo, hi = (0, n) if rows is None else (int(rows[0] * n), int(rows[1] * n))
                mdl = self._new(nm.kind, seed)
                mdl.fit(X[lo:hi], y[lo:hi])
                new = NodeModel(node, nm.inputs, mdl, nm.kind, nm.space, nm.r2, nm.resid_sd, nm.resid_rho,
                                nm.big_rho, nm.big_threshold)
                new.resid_tail = nm.resid_tail  # type: ignore[attr-defined]
                clone.models[node] = new
            return clone

    @staticmethod
    def _new(kind: str, seed: int):
        """ridge: linear. hgb: boosting with default leaves. hgb_fine: small leaves, so rare incident rows
        (a few minutes per incident) can form their own branches. Validation picks per node."""
        if kind == "mean":
            return DummyRegressor(strategy="mean")
        if kind == "ridge":
            return Ridge(alpha=1.0)
        leaf = 4 if kind == "hgb_fine" else 20
        return HistGradientBoostingRegressor(max_iter=120, learning_rate=0.12, max_leaf_nodes=31,
                                             l2_regularization=1.0, random_state=seed, min_samples_leaf=leaf)

    @property
    def fit_quality(self) -> dict[str, float]:
        return {n: m.r2 for n, m in self.models.items()}

    # ---- simulate -------------------------------------------------------------------------------
    def simulate(self, horizon: int, interventions: dict[str, float] | None = None, n_samples: int = 200,
                 seed: int = 0, end: int | None = None, noise_scale: float = 1.0,
                 exo_stress: float = 1.0) -> Rollout:
        """Roll forward `horizon` steps from the end of the data (or from index `end`).

        noise_scale > 1 widens every node's unexplained variation: used to test that a fix still works when the
        model is somewhat wrong (robust search), not for the displayed forecast.
        exo_stress > 1 scales every exogenous input (e.g. traffic +15%): a fix should keep working if load grows.
        """
        with threadpool_limits(limits=1):
            return self._simulate(horizon, interventions, n_samples, seed, end, noise_scale, exo_stress)

    def _simulate(self, horizon, interventions, n_samples, seed, end, noise_scale, exo_stress) -> Rollout:
        interventions = interventions or {}
        z_hist = self.prep.data if end is None else self.prep.data[:end]
        T = z_hist.shape[0]
        rng = np.random.default_rng(seed)
        nodes = self.modelled_nodes()
        exo = [v.id for v in self.spec.exogenous]
        noise = noise_scale * rng.standard_normal((len(nodes) + len(exo), n_samples, horizon))
        S, H = n_samples, horizon
        maxlag = max([lag for m in self.models.values() for _, lag, _ in m.inputs] + [1])
        buf: dict[str, np.ndarray] = {}
        for c in self.names:
            hist = z_hist[T - maxlag:, self.prep.col(c)]
            buf[c] = np.concatenate([np.tile(hist, (S, 1)), np.zeros((S, H))], axis=1)
        win_hist = {ev: self._window_series(ev)[:T][T - maxlag:] for ev in self.event_ids}
        win = {ev: np.concatenate([np.tile(win_hist[ev], (S, 1)),
                                   np.tile(self._future_window(ev, T, H), (S, 1))], axis=1) for ev in self.event_ids}
        # residual state: start from the last observed residual of each node (incident persistence)
        state = {n: np.full(S, float(self.models[n].resid_tail[-1])) for n in nodes}  # type: ignore[attr-defined]
        z_int = {k: float(self.prep.transform(k, [v])[0]) for k, v in interventions.items()}
        same_step = [(s, n) for n in nodes for s, lag, kind in self.models[n].inputs if lag == 0 and kind == "value"]
        order = _topo_order(nodes, same_step, self.spec)
        for h in range(H):
            t = maxlag + h
            for k, v in enumerate(exo):
                if v in z_int:
                    buf[v][:, t] = z_int[v]
                    continue
                if self._exo_method.get(v) == "seasonal" and T > self.period + H:
                    src = z_hist[T - self.period + h, self.prep.col(v)]
                else:
                    src = self._exo_rho.get(v, 0.9) * buf[v][:, t - 1]
                val = src + self._exo_noise[v] * noise[len(nodes) + k, :, h]
                if exo_stress != 1.0:
                    val = self.prep.transform(v, self.prep.inverse(v, val) * exo_stress)
                buf[v][:, t] = val
            for ev in self.event_ids:
                buf[ev][:, t] = 0.0
            for n in order:
                if n in z_int:
                    buf[n][:, t] = z_int[n]
                    continue
                m = self.models[n]
                X = np.column_stack([
                    win[src][:, t] if kind == "window" else buf[src][:, t - lag]
                    for src, lag, kind in m.inputs
                ]) if m.inputs else np.zeros((S, 0))
                ki = nodes.index(n)
                if n in self._controllable:
                    # settings follow their learned policy (e.g. an autoscaler) but never drift at random:
                    # in "do nothing" nobody retunes them
                    state[n] = np.zeros(S)
                else:
                    persist = np.where(np.abs(state[n]) > m.big_threshold, m.big_rho, m.resid_rho)
                    state[n] = persist * state[n] + m.resid_sd * noise[ki, :, h]
                if m.space == "raw":
                    Xr = np.column_stack([
                        X[:, k] if kind == "window" else self.prep.inverse(src, X[:, k])
                        for k, (src, _, kind) in enumerate(m.inputs)
                    ]) if m.inputs else X
                    base = self.prep.transform(n, np.clip(m.model.predict(Xr), 1e-9, None))
                else:
                    base = m.model.predict(X)
                buf[n][:, t] = base + state[n]
        out_z = {c: buf[c][:, maxlag:] for c in self.names}
        raw = {}
        clamped = []
        for v in self.spec.variables:
            r = self.prep.inverse(v.id, out_z[v.id])
            lo, hi = self.observed_min[v.id], self.observed_max[v.id]
            span = (hi - lo) or abs(hi) or 1.0
            lo2, hi2 = lo - RANGE_SLACK * span, hi + RANGE_SLACK * span
            if v.id not in interventions and ((r < lo2).any() or (r > hi2).any()):
                clamped.append(v.id)
            raw[v.id] = r if v.id in interventions else np.clip(r, lo2, hi2)
        failing = np.zeros((S, H), dtype=bool)
        for c in self.spec.failure.any_of:
            failing |= c.holds(raw[c.var])
        return Rollout(out_z, raw, failing, clamped)

    def _future_window(self, ev: str, T: int, H: int) -> np.ndarray:
        """Event windows continue into the future if the event happened recently (no new events assumed)."""
        x = self.prep.raw[ev].to_numpy()[:T]
        w = self.windows[ev]
        hits = np.flatnonzero(x[max(0, T - w):] > 0.5)
        if not len(hits):
            return np.zeros(H)
        last = T - w + hits[-1] if T >= w else hits[-1]
        remaining = (last + w) - T
        return (np.arange(H) < remaining).astype(float)


def risk(rollout: Rollout, settle: int = 2) -> float:
    """P(failure at least once between step `settle` and the end of the horizon)."""
    return float(rollout.failing[:, settle:].any(axis=1).mean())
