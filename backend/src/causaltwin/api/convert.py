"""Engine objects -> API contract models (the only place that knows both)."""
from __future__ import annotations

from datetime import UTC, datetime

from causaltwin.api import schemas as S
from causaltwin.engine.discovery import DiscoveredGraph
from causaltwin.engine.recommend import Recommendation
from causaltwin.engine.whatif import WhatIf


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def graph(g: DiscoveredGraph, rev: int, created_at: str, trigger: str, added: list[str] | None = None,
          removed: list[str] | None = None, change_note: str | None = None) -> S.CausalGraph:
    edges = [
        S.Edge(id=e.id, source=e.source, target=e.target, lag=e.lag, kind=e.kind, strength=float(e.strength),
               stability=float(min(max(e.stability, 0.0), 1.0)), n_boot=int(e.n_boot),
               p_value=None if e.p_value is None else float(e.p_value), alt_lags=list(e.alt_lags), origin=e.origin,
               tests=S.InterventionEvidence(**e.tests) if e.tests else None)
        for e in g.edges
    ]
    nodes = [S.Node(**n) for n in g.nodes]
    return S.CausalGraph(system_id=g.system_id, rev=rev, created_at=created_at,
                         data_window=S.DataWindow(**g.data_window), nodes=nodes, edges=edges,
                         overall_stability=float(min(max(g.overall_stability, 0.0), 1.0)), trigger=trigger,
                         added=added or [], removed=removed or [], change_note=change_note)


def whatif(w: WhatIf) -> S.WhatIfResult:
    return S.WhatIfResult(
        interventions=w.interventions, horizon_steps=w.horizon_steps,
        forecasts={k: S.Band(**v) for k, v in w.forecasts.items()},
        risk_before=w.risk_before, risk_after=w.risk_after,
        extrapolation=[S.Extrapolation(**x) for x in w.extrapolation],
        downstream=[S.DownstreamEffect(**x) for x in w.downstream],
    )


def option(o) -> S.InterventionOption:
    return S.InterventionOption(
        id=o.id, changes={k: S.Change(**{"from": a, "to": b}) for k, (a, b) in o.changes.items()},
        cost=o.cost, risk_before=min(o.risk_before, 1.0), risk_after=min(o.risk_after, 1.0),
        confidence=o.confidence, extrapolation=o.extrapolation, path_edge_ids=o.path_edge_ids,
        explanation=o.explanation,
        refutation=S.Refutation(**o.refutation) if getattr(o, "refutation", None) else None,
    )


def recommendation(r: Recommendation) -> S.Recommendation:
    a = r.audit or {}
    return S.Recommendation(id=r.id, target_risk=r.target_risk, options=[option(o) for o in r.options],
                            abstain=r.abstain, abstain_reason=r.abstain_reason, next_step=r.next_step,
                            mode=r.mode, root=a.get("root"),
                            rejected=[S.RejectedLever(**x) for x in a.get("rejected_candidates", [])],
                            escalated=list(a.get("escalated_after_shortfall", [])), time_taken_s=a.get("time_taken_s"),
                            levers=[S.LeverEffect(**x) for x in a.get("levers", [])])
