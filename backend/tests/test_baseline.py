"""The predictive baseline: strong at predicting, and what it recommends (measured honestly)."""
import numpy as np
import pytest

from causaltwin.engine.baseline import compare, fit_baseline
from causaltwin.engine.ingest import prepare


@pytest.fixture(scope="module")
def demo():
    from causaltwin.sim.domains.cloud_checkout import build_scenario
    sim, _sc, fs = build_scenario("payment_slowdown_dinner")
    now = fs + 8
    sim.run_until(now)
    prep = prepare(sim.spec, sim.history())
    return sim, now, prep, fit_baseline(sim.spec, prep)


def test_baseline_predicts_well(demo):
    _, _, _, b = demo
    assert b.auc >= 0.85  # measured 0.86 on 3 Dec


def test_shap_ranking_is_normalised_and_marks_controllables(demo):
    sim, _, _, b = demo
    assert abs(sum(r["importance"] for r in b.shap_ranking) - 1) < 1e-6
    ctrl = {v.id for v in sim.spec.controllables}
    assert all(r["controllable"] == (r["var"] in ctrl) for r in b.shap_ranking)


def test_ml_blames_web_replicas_and_its_fix_fails_in_reality(demo):
    """The autoscaler trap, measured: SHAP ranks web_replicas first; the fix it implies does not help."""
    sim, now, _, b = demo
    assert b.shap_ranking[0]["var"] == "web_replicas"
    f = b.naive_fix
    assert f.var == "web_replicas" and f.to_value < f.from_value  # "fewer replicas" read off the SHAP plot
    snap = sim.snapshot()
    fails = []
    for k in range(10):
        sim.restore(snap)
        sim.rng = np.random.default_rng(1000 + k)
        sim.apply_intervention({f.var: f.to_value}, at=now)
        sim.run_until(now + 15)
        fails.append(sim.failing(now + 2, now + 15).any())
    sim.restore(snap)
    assert np.mean(fails) >= 0.9


def test_compare(demo):
    _, _, _, b = demo
    c = compare(b, "payment_replicas")
    assert c == {"ml_lever": "web_replicas", "causal_lever": "payment_replicas", "agree": False,
                 "ml_top_variable": "web_replicas"}


def test_granger_baseline_picks_the_lever_that_leads_the_metric_and_moves_it_the_right_way():
    import numpy as np
    import pandas as pd
    import yaml

    from causaltwin.engine.granger import granger_fix, granger_ranking
    from causaltwin.engine.ingest import prepare
    from causaltwin.engine.spec import load_spec
    spec = load_spec(yaml.safe_dump({
        "id": "g", "name": "G",
        "variables": [
            {"id": "a", "label": "A", "role": "controllable", "bounds": [0, 10], "cost_per_unit": 1.0},
            {"id": "b", "label": "B", "role": "controllable", "bounds": [0, 10], "cost_per_unit": 1.0},
            {"id": "y", "label": "Y", "role": "measured"},
        ],
        "failure": {"label": "High", "any_of": [{"var": "y", "op": ">", "value": 5.0}]},
        "rules": {"max_lag": 2},
    }))
    rng = np.random.default_rng(3)
    n = 3000
    a, b, y = np.full(n, 5.0), np.full(n, 5.0), np.zeros(n)
    for t in range(1, n):
        a[t] = a[t - 1] if rng.random() > 0.05 else float(rng.integers(0, 11))
        b[t] = b[t - 1] if rng.random() > 0.05 else float(rng.integers(0, 11))
        y[t] = 0.5 * y[t - 1] - 0.8 * a[t - 1] + rng.normal(0, 0.5)   # more A -> lower Y
    df = pd.DataFrame({"a": a, "b": b, "y": y})
    prep = prepare(spec, df)
    assert granger_ranking(spec, prep)[0]["var"] == "a"
    fix = granger_fix(spec, prep, {"a": 4.0, "b": 5.0, "y": 0.0})
    assert fix.var == "a" and fix.to_value > 4.0
