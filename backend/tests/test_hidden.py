"""Unexplained links: a hidden factor that drives two measured variables is flagged; without one, nothing is."""
import numpy as np
import pandas as pd
import yaml

from causaltwin.engine.discovery import discover
from causaltwin.engine.hidden import unexplained_links
from causaltwin.engine.ingest import prepare
from causaltwin.engine.scm import StructuralModel
from causaltwin.engine.spec import load_spec

SPEC = load_spec(yaml.safe_dump({
    "id": "toy", "name": "Toy",
    "variables": [
        {"id": "u", "label": "Load", "role": "exogenous"},
        {"id": "k", "label": "Knob", "role": "controllable", "bounds": [0, 10], "cost_per_unit": 1.0},
        {"id": "a", "label": "A", "role": "measured"},
        {"id": "b", "label": "B", "role": "measured"},
        {"id": "y", "label": "Out", "role": "measured"},
    ],
    "failure": {"label": "High", "any_of": [{"var": "y", "op": ">", "value": 4.0}]},
    "rules": {"max_lag": 2},
}))


def _data(hidden: float, n: int = 5000, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    u, k, a, b, y, h = (np.zeros(n) for _ in range(6))
    k[0] = 5
    for t in range(1, n):
        h[t] = 0.7 * h[t - 1] + rng.normal(0, 1)             # never exported
        u[t] = 0.9 * u[t - 1] + rng.normal(0, 0.4)
        k[t] = k[t - 1] if rng.random() > 0.03 else rng.integers(0, 11)
        a[t] = 0.8 * u[t - 1] + hidden * h[t] + rng.normal(0, 0.5)
        b[t] = -0.5 * (k[t - 1] - 5) + hidden * h[t] + rng.normal(0, 0.5)
        y[t] = 0.7 * a[t - 1] + 0.6 * b[t - 1] + rng.normal(0, 0.4)
    return pd.DataFrame({"u": u, "k": k, "a": a, "b": b, "y": y},
                        index=pd.date_range("2026-01-01", periods=n, freq="1min"))


def _links(df):
    prep = prepare(SPEC, df)
    g = discover(SPEC, prep=prep)
    m = StructuralModel(SPEC, prep, g).fit()
    return g, unexplained_links(m, g)


def test_weak_hidden_common_cause_is_flagged_between_the_right_pair():
    g, links = _links(_data(hidden=0.08))
    assert [frozenset((e.source, e.target)) for e in links] == [frozenset(("a", "b"))]
    assert links[0].kind == "hidden_confounder" and links[0].lag == 0 and links[0].id.endswith("__hidden")


def test_moderate_hidden_cause_is_never_silent():
    """Measured 4 Dec: 0.10-0.12 shows as 'linked, direction unknown'; from 0.15 PCMCI+ draws a direct link
    (it assumes no hidden causes: a stated limit). Either way the pair is never reported as unrelated."""
    for h in (0.08, 0.10, 0.12):
        g, links = _links(_data(hidden=h))
        shown = {frozenset((e.source, e.target)) for e in [*g.edges, *links]}
        assert frozenset(("a", "b")) in shown, h


def test_nothing_flagged_without_a_hidden_cause():
    _, links = _links(_data(hidden=0.0))
    assert links == []
