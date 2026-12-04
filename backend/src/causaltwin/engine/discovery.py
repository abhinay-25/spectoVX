"""Causal discovery: lagged causal graph from data + spec, with correlation-only look-alikes.

PCMCI+ (tigramite) with the spec's rules as link assumptions (who may cause whom, same-step tiers, known
engineering facts). One edge per (source, target) at its strongest lag. Unresolved same-step links are kept
as 'undirected' rather than guessed. Strong correlations that are NOT causal are reported separately,
because those are exactly what a purely predictive model latches onto.
"""
from __future__ import annotations

import hashlib
import time
from dataclasses import asdict, dataclass, field

import numpy as np
import pandas as pd
from tigramite import data_processing as pp
from tigramite.independence_tests.parcorr import ParCorr
from tigramite.pcmci import PCMCI

from causaltwin.engine.ingest import Prepared, prepare
from causaltwin.engine.spec import SystemSpec

FAILURE_NODE = "failure"


@dataclass
class GraphEdge:
    source: str
    target: str
    lag: int
    kind: str                     # causal | correlation_only | hidden_confounder | undirected
    strength: float               # partial correlation (causal) or correlation (correlation_only)
    p_value: float | None = None
    alt_lags: list[int] = field(default_factory=list)
    origin: str = "discovered"    # discovered | knowledge | definition
    stability: float = 0.0
    n_boot: int = 0
    tests: dict | None = None     # evidence by intervention (engine/interventions.py), set by the API layer

    @property
    def id(self) -> str:
        base = f"{self.source}__{self.target}__{self.lag}"
        if self.kind == "correlation_only":
            return base + "__corr"
        return base + "__hidden" if self.kind == "hidden_confounder" else base


@dataclass
class DiscoveredGraph:
    system_id: str
    nodes: list[dict]
    edges: list[GraphEdge]
    self_lags: dict[str, list[int]]     # autocorrelation lags kept per node (used by the SCM)
    params: dict
    data_window: dict
    runtime_s: float
    warnings: list[str] = field(default_factory=list)
    overall_stability: float = 0.0

    def causal_edges(self, include_definition: bool = False) -> list[GraphEdge]:
        return [e for e in self.edges if e.kind == "causal" and (include_definition or e.origin != "definition")]

    def parents(self, node: str) -> list[GraphEdge]:
        return [e for e in self.causal_edges() if e.target == node]

    def edge(self, edge_id: str) -> GraphEdge:
        for e in self.edges:
            if e.id == edge_id:
                return e
        raise KeyError(edge_id)

    def to_dict(self) -> dict:
        d = asdict(self)
        for e, src in zip(d["edges"], self.edges, strict=True):
            e["id"] = src.id
        return d


def data_hash(prep: Prepared) -> str:
    h = hashlib.sha256(prep.data.tobytes())
    if prep.mask is not None:
        h.update(prep.mask.tobytes())
    return h.hexdigest()[:16]


def run_pcmci(spec: SystemSpec, prep: Prepared, tau_max: int, alpha: float,
              data: np.ndarray | None = None, mask: np.ndarray | None = None) -> dict:
    """One PCMCI+ run. `data`/`mask` override prep's (used by the bootstrap)."""
    x = prep.data if data is None else data
    m = prep.mask if data is None else mask
    frame = pp.DataFrame(x, var_names=prep.names, mask=m)
    test = ParCorr(mask_type="y") if m is not None else ParCorr()
    pcmci = PCMCI(dataframe=frame, cond_ind_test=test, verbosity=0)
    return pcmci.run_pcmciplus(tau_min=0, tau_max=tau_max, pc_alpha=alpha,
                               link_assumptions=spec.link_assumptions(prep.names, tau_max))


def edges_from_result(spec: SystemSpec, names: list[str], res: dict, min_effect: float
                      ) -> tuple[list[GraphEdge], dict[str, list[int]]]:
    g, val, pv = res["graph"], res["val_matrix"], res["p_matrix"]
    n, _, nt = g.shape
    known = {(e.source, e.target) for e in spec.rules.required_edges}
    edges: list[GraphEdge] = []
    self_lags: dict[str, list[int]] = {}
    for i in range(n):
        lags = [t for t in range(1, nt) if g[i, i, t] == "-->"]
        if lags:
            self_lags[names[i]] = lags
    for i in range(n):
        for j in range(n):
            if i == j:
                continue
            src, tgt = names[i], names[j]
            lags = [t for t in range(nt) if g[i, j, t] == "-->"]
            is_known = (src, tgt) in known
            if lags:
                best = max(lags, key=lambda t: abs(val[i, j, t]))
                strength = float(val[i, j, best])
                if abs(strength) < min_effect and not is_known:
                    continue
                edges.append(GraphEdge(src, tgt, best, "causal", round(strength, 4), float(pv[i, j, best]),
                                       sorted(t for t in lags if t != best),
                                       "knowledge" if is_known else "discovered"))
            elif i < j and g[i, j, 0] in ("o-o", "x-x"):
                strength = float(val[i, j, 0])
                if abs(strength) < min_effect:
                    continue
                # orient the record by spec tier for display only; kind stays 'undirected'
                a, b = (src, tgt) if (spec.tier_of(src) or 0) <= (spec.tier_of(tgt) or 0) else (tgt, src)
                edges.append(GraphEdge(a, b, 0, "undirected", round(strength, 4), float(pv[i, j, 0])))
    return edges, self_lags


def correlation_lookalikes(spec: SystemSpec, prep: Prepared, causal: list[GraphEdge], tau_max: int,
                           top_n: int = 6, min_abs_r: float = 0.25) -> list[GraphEdge]:
    """Strong (lagged) correlations between variables that have NO causal edge between them.

    Prefers pairs whose target is a failure variable or whose source is controllable: those are the ones a
    predictive model would wrongly turn into a recommendation.
    """
    connected = {(e.source, e.target) for e in causal} | {(e.target, e.source) for e in causal}
    var_ids = [v.id for v in spec.variables]
    z = pd.DataFrame(prep.data[:, : len(var_ids)], columns=var_ids)
    out: list[tuple[float, GraphEdge]] = []
    failure_vars = set(spec.failure_vars)
    controllable = {v.id for v in spec.controllables}
    for src in var_ids:
        for tgt in var_ids:
            if src == tgt or (src, tgt) in connected:
                continue
            best_r, best_lag = 0.0, 0
            for lag in range(tau_max + 1):
                r = z[tgt].corr(z[src].shift(lag))
                if np.isfinite(r) and abs(r) > abs(best_r):
                    best_r, best_lag = float(r), lag
            if abs(best_r) < min_abs_r:
                continue
            priority = abs(best_r) + (0.5 if tgt in failure_vars else 0) + (0.5 if src in controllable else 0)
            out.append((priority, GraphEdge(src, tgt, best_lag, "correlation_only", round(best_r, 3))))
    out.sort(key=lambda p: -p[0])
    picked, seen = [], set()
    for _, e in out:
        key = frozenset((e.source, e.target))
        if key in seen:
            continue
        seen.add(key)
        picked.append(e)
        if len(picked) >= top_n:
            break
    return picked


def _measure_knowledge_edges(prep: Prepared, edges: list[GraphEdge]) -> None:
    """Forced (knowledge) links are not tested by PCMCI, so its value is a placeholder.

    Report a data-measured strength instead: the lagged partial correlation of target on source, controlling
    for the target's own previous value. The SCM later estimates the full effect.
    """
    for e in edges:
        if e.origin != "knowledge":
            continue
        y = prep.data[e.lag + 1:, prep.col(e.target)]
        x = prep.data[1: len(prep.data) - e.lag, prep.col(e.source)] if e.lag else prep.data[1:, prep.col(e.source)]
        ylag = prep.data[e.lag: len(prep.data) - 1, prep.col(e.target)]
        n = min(len(y), len(x), len(ylag))
        y, x, ylag = y[-n:], x[-n:], ylag[-n:]
        ry = y - np.polyval(np.polyfit(ylag, y, 1), ylag)
        rx = x - np.polyval(np.polyfit(ylag, x, 1), ylag)
        r = float(np.corrcoef(rx, ry)[0, 1]) if rx.std() > 0 and ry.std() > 0 else 0.0
        e.strength = round(r, 4)
        e.p_value = None


def build_nodes(spec: SystemSpec) -> list[dict]:
    nodes = [{"id": v.id, "label": v.label, "role": v.role, "unit": v.unit} for v in spec.variables]
    nodes += [{"id": e.id, "label": e.label, "role": "event", "unit": ""} for e in spec.events]
    nodes.append({"id": FAILURE_NODE, "label": spec.failure.label, "role": "failure", "unit": ""})
    return nodes


def discover(spec: SystemSpec, df: pd.DataFrame | None = None, *, prep: Prepared | None = None,
             tau_max: int | None = None, alpha: float = 0.001, min_effect: float = 0.05,
             with_lookalikes: bool = True) -> DiscoveredGraph:
    t0 = time.perf_counter()
    tau_max = tau_max or spec.rules.max_lag
    if prep is None:
        if df is None:
            raise ValueError("pass df or prep")
        prep = prepare(spec, df, tau_max)
    res = run_pcmci(spec, prep, tau_max, alpha)
    edges, self_lags = edges_from_result(spec, prep.names, res, min_effect)
    _measure_knowledge_edges(prep, edges)
    if with_lookalikes:
        edges += correlation_lookalikes(spec, prep, [e for e in edges if e.kind in ("causal", "undirected")], tau_max)
    for v in spec.failure_vars:
        edges.append(GraphEdge(v, FAILURE_NODE, 0, "causal", 1.0, None, [], "definition", 1.0, 0))
    idx = prep.index
    window = {"start": str(idx[0]), "end": str(idx[-1]), "n_steps": len(idx)}
    return DiscoveredGraph(
        system_id=spec.id, nodes=build_nodes(spec), edges=edges, self_lags=self_lags,
        params={"tau_max": tau_max, "alpha": alpha, "min_effect": min_effect, "method": "pcmciplus+parcorr",
                "transforms": prep.transforms, "data_hash": data_hash(prep)},
        data_window=window, runtime_s=round(time.perf_counter() - t0, 2), warnings=list(prep.warnings),
    )
