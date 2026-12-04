"""Past lever changes as experiments: a real effect is confirmed; a lever with no effect is not."""
import numpy as np
import pandas as pd
import yaml

from causaltwin.engine.discovery import GraphEdge, discover
from causaltwin.engine.ingest import prepare
from causaltwin.engine.interventions import LinkTests, from_verified_fix, natural_experiments
from causaltwin.engine.spec import load_spec


def _spec():
    return load_spec(yaml.safe_dump({
        "id": "ne", "name": "NE",
        "variables": [
            {"id": "k", "label": "Knob", "role": "controllable", "bounds": [0, 10], "cost_per_unit": 1.0},
            {"id": "d", "label": "Dud", "role": "controllable", "bounds": [0, 10], "cost_per_unit": 1.0},
            {"id": "y", "label": "Out", "role": "measured"},
        ],
        "failure": {"label": "High", "any_of": [{"var": "y", "op": ">", "value": 30.0}]},
        "rules": {"max_lag": 2},
    }))


def test_clean_changes_confirm_a_real_effect_and_not_a_dud():
    rng = np.random.default_rng(0)
    n = 5000
    k, d, y = np.full(n, 5.0), np.full(n, 5.0), np.zeros(n)
    for t in range(1, n):
        k[t] = k[t - 1] if rng.random() > 1 / 80 else float(rng.integers(0, 11))
        d[t] = d[t - 1] if rng.random() > 1 / 80 else float(rng.integers(0, 11))
        y[t] = 0.5 * y[t - 1] + 1.0 * k[t - 1] + rng.normal(0, 0.5)
    spec = _spec()
    prep = prepare(spec, pd.DataFrame({"k": k, "d": d, "y": y}))
    g = discover(spec, prep=prep)
    # the dud is tested as if the graph had (wrongly) drawn d -> y
    g.edges.append(GraphEdge("d", "y", 1, "causal", 0.2))
    res = natural_experiments(spec, prep, g)
    real = next(v for key, v in res.items() if key.startswith("k__y"))
    assert real.verdict == "confirmed" and real.agreed >= 10
    dud = res["d__y__1"]
    assert dud.verdict != "confirmed"


def test_a_verified_fix_counts_as_one_more_test_per_link():
    rec: dict[str, LinkTests] = {}
    edges = [GraphEdge("k", "y", 1, "causal", 0.8), GraphEdge("d", "y", 1, "causal", 0.3)]
    ok = from_verified_fix(edges, {"k": 8.0, "d": 5.0, "y": 9.0}, {"k": 5.0, "d": 5.0, "y": 6.0}, {"y": 2.0}, rec)
    assert ok == ["k__y__1"] and rec["k__y__1"].agreed == 1 and "d__y__1" not in rec   # d did not move: no test
