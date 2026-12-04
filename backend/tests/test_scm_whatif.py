"""Structural model + what-if: analytic toy check, do() semantics, determinism, and the demo vs true sim."""
import numpy as np
import pandas as pd
import pytest
import yaml

from causaltwin.engine.discovery import discover
from causaltwin.engine.ingest import prepare
from causaltwin.engine.scm import StructuralModel, risk
from causaltwin.engine.spec import load_spec
from causaltwin.engine.whatif import what_if


def _toy():
    spec = load_spec(yaml.safe_dump({
        "id": "toy", "name": "Toy",
        "variables": [
            {"id": "k", "label": "Knob", "role": "controllable", "bounds": [-6, 6], "cost_per_unit": 1.0},
            {"id": "m", "label": "Mid", "role": "measured"},
            {"id": "y", "label": "Out", "role": "measured"},
        ],
        "failure": {"label": "High", "any_of": [{"var": "y", "op": ">", "value": 4.0}]},
        "rules": {"max_lag": 2},
    }))
    rng = np.random.default_rng(0)
    n = 4000
    k, m, y = np.zeros(n), np.zeros(n), np.zeros(n)
    for t in range(1, n):
        k[t] = k[t - 1] if rng.random() > 0.05 else rng.uniform(-4, 4)   # sticky setting, changed sometimes
        m[t] = 0.8 * k[t - 1] + rng.normal(0, 0.5)
        y[t] = 1.5 * m[t - 1] + rng.normal(0, 0.5)
    return spec, pd.DataFrame({"k": k, "m": m, "y": y})


def test_toy_do_effect_matches_analytic():
    spec, df = _toy()
    prep = prepare(spec, df)
    model = StructuralModel(spec, prep, discover(spec, prep=prep)).fit()
    base = model.simulate(6, {"k": 0.0}, 300, seed=3)
    up = model.simulate(6, {"k": 3.0}, 300, seed=3)
    effect = float(np.mean(up.raw["y"][:, -1] - base.raw["y"][:, -1]))
    analytic = 1.5 * 0.8 * 3.0  # do(k += 3) -> y changes by 3.6 after two steps
    assert abs(effect - analytic) / analytic < 0.10, effect


def test_intervention_clamps_variable_and_is_deterministic():
    spec, df = _toy()
    prep = prepare(spec, df)
    model = StructuralModel(spec, prep, discover(spec, prep=prep)).fit()
    a = model.simulate(5, {"k": 2.0}, 50, seed=9)
    b = model.simulate(5, {"k": 2.0}, 50, seed=9)
    assert np.allclose(a.raw["k"], 2.0)
    assert np.array_equal(a.raw["y"], b.raw["y"])


def test_whatif_validates_inputs():
    spec, df = _toy()
    prep = prepare(spec, df)
    model = StructuralModel(spec, prep, discover(spec, prep=prep)).fit()
    with pytest.raises(ValueError, match="not controllable"):
        what_if(model, {"y": 1.0})
    with pytest.raises(ValueError, match="outside its allowed range"):
        what_if(model, {"k": 99.0})
    w = what_if(model, {"k": 2.0}, horizon=5, n_samples=50)
    assert set(w.forecasts["y"]) == {"t", "p10", "p50", "p90"}
    assert all(lo <= mid <= hi for lo, mid, hi in zip(w.forecasts["y"]["p10"], w.forecasts["y"]["p50"],
                                                       w.forecasts["y"]["p90"], strict=True))


@pytest.mark.slow
def test_demo_whatif_matches_true_simulator():
    """Engine vs ground truth on the payment incident (measured 3 Dec: engine 1.00/0.00/0.99, truth 1.00/0.03/1.00)."""
    from causaltwin.sim.domains.cloud_checkout import build_scenario
    sim, _sc, fs = build_scenario("payment_slowdown_dinner")
    now = fs + 8
    sim.run_until(now)
    prep = prepare(sim.spec, sim.history())
    model = StructuralModel(sim.spec, prep, discover(sim.spec, prep=prep)).fit()
    r_none = risk(model.simulate(15, {}, 200, seed=1))
    r_pay = risk(model.simulate(15, {"payment_replicas": 9}, 200, seed=1))
    r_web = risk(model.simulate(15, {"web_replicas": 30}, 200, seed=1))
    assert r_none >= 0.8 and r_pay <= 0.15 and r_web >= 0.7


def test_with_data_reuses_equations_on_newer_data():
    from causaltwin.engine.ingest import prepare_like
    spec, df = _toy()
    prep = prepare(spec, df.iloc[:3000])
    model = StructuralModel(spec, prep, discover(spec, prep=prep)).fit()
    newer = model.with_data(prepare_like(prep, df))
    assert newer.prep.data.shape[0] == 4000 and newer.models["y"].model is model.models["y"].model
    assert np.allclose(newer.prep.means, prep.means)
    r = newer.simulate(5, {"k": 1.0}, 20, seed=1)
    assert r.raw["y"].shape == (20, 5)


def test_downstream_moves_descendants_only_even_when_correlated():
    """z is strongly correlated with the knob (operators set k from z), but setting k cannot move z."""
    spec = load_spec(yaml.safe_dump({
        "id": "toy2", "name": "Toy2",
        "variables": [
            {"id": "z", "label": "Load", "role": "measured"},
            {"id": "k", "label": "Knob", "role": "controllable", "bounds": [-6, 6], "cost_per_unit": 1.0},
            {"id": "y", "label": "Out", "role": "measured"},
        ],
        "failure": {"label": "High", "any_of": [{"var": "y", "op": ">", "value": 4.0}]},
        "rules": {"max_lag": 2},
    }))
    rng = np.random.default_rng(1)
    n = 4000
    z, k, y = np.zeros(n), np.zeros(n), np.zeros(n)
    for t in range(1, n):
        z[t] = 0.9 * z[t - 1] + rng.normal(0, 0.5)
        k[t] = k[t - 1] if rng.random() > 0.1 else float(np.clip(z[t - 1] + rng.normal(0, 0.5), -6, 6))
        y[t] = 1.2 * k[t - 1] + rng.normal(0, 0.5)
    df = pd.DataFrame({"z": z, "k": k, "y": y})
    assert np.corrcoef(z, k)[0, 1] > 0.5
    prep = prepare(spec, df)
    model = StructuralModel(spec, prep, discover(spec, prep=prep)).fit()
    w = what_if(model, {"k": 3.0}, horizon=8, n_samples=200, seed=0)
    by = {d["var"]: d for d in w.downstream}
    assert "k" not in by
    assert by["y"]["moved"] and by["y"]["after"] > by["y"]["before"]
    assert not by["z"]["moved"] and abs(by["z"]["change_sd"]) < 0.05
