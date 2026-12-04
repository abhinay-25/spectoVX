"""Unexplained links: pairs that move together beyond what the causal graph explains.

If the graph says two measured variables do not affect each other, then what each one's equation leaves unexplained
(its innovations: residuals with their own persistence removed) should be uncorrelated. When they still move
together, something the graph does not contain links them: a hidden common cause (a factor that is not in the data),
or a link that discovery missed. Both are worth knowing, and this check cannot tell them apart, so it reports
"unexplained link" and never uses it to recommend a fix.

Validated on ground truth (see DECISIONS.md, 4 Dec): the cloud simulator's hidden host contention (driving web CPU
and DB latency) is flagged on 2 of 3 histories with nothing else flagged; on 20 random systems with no hidden common
cause of two variables, 5 pairs were flagged and all 5 are genuinely related in the true wiring (a causal path or a
shared cause the graph did not capture).

How strength matters (toy with a hidden factor driving two variables, tests/test_hidden.py): a weak hidden factor
is flagged here; a moderate one shows in discovery as "linked, direction unknown"; a strong one is drawn by PCMCI+ as
a direct link, because PCMCI+ assumes no hidden causes. That last case is a stated limit (LPCMCI would address it).
"""
from __future__ import annotations

import itertools
from math import erfc, sqrt

import numpy as np

from causaltwin.engine.discovery import DiscoveredGraph, GraphEdge
from causaltwin.engine.scm import StructuralModel

MIN_R = 0.03      # smaller dependence is not worth a person's attention, however significant
ALPHA = 0.01      # family-wise, Bonferroni over the pairs tested


def unexplained_links(model: StructuralModel, graph: DiscoveredGraph, min_r: float = MIN_R,
                      alpha: float = ALPHA) -> list[GraphEdge]:
    """Edges of kind 'hidden_confounder' (lag 0) between measured variables the graph leaves unconnected."""
    inn = model.innovations
    linked = {frozenset((e.source, e.target)) for e in graph.edges}
    measured = [v.id for v in model.spec.variables if v.role == "measured" and v.id in inn]
    pairs = [(a, b) for a, b in itertools.combinations(measured, 2) if frozenset((a, b)) not in linked]
    out: list[GraphEdge] = []
    for a, b in pairs:
        n = min(len(inn[a]), len(inn[b]))
        if n < 100:
            continue
        x, y = inn[a][-n:], inn[b][-n:]   # every series ends at the last row, so aligning from the end is exact
        if x.std() == 0 or y.std() == 0:
            continue
        r = float(np.corrcoef(x, y)[0, 1])
        p = min(1.0, erfc(abs(r) * sqrt(n - 3) / sqrt(2)) * len(pairs))
        if abs(r) >= min_r and p < alpha:
            out.append(GraphEdge(a, b, 0, "hidden_confounder", round(r, 4), p_value=p, origin="discovered"))
    return out
