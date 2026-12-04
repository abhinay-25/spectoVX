"""Recommender: picks causal levers over correlated decoys, abstains honestly, explains itself."""
import numpy as np
import pandas as pd
import pytest
import yaml

from causaltwin.engine.discovery import discover
from causaltwin.engine.ingest import prepare
from causaltwin.engine.recommend import Recommender
from causaltwin.engine.scm import StructuralModel
from causaltwin.engine.spec import load_spec


def _spec(failure_var="y"):
    return load_spec(yaml.safe_dump({
        "id": "toy", "name": "Toy",
        "variables": [
            {"id": "u", "label": "Load", "role": "exogenous"},
            {"id": "k", "label": "Knob", "role": "controllable", "bounds": [0, 10], "cost_per_unit": 1.0},
            {"id": "d", "label": "Decoy", "role": "controllable", "bounds": [0, 10], "cost_per_unit": 0.1},
            {"id": "y", "label": "Out", "role": "measured"},
        ],
        "failure": {"label": "High", "any_of": [{"var": failure_var, "op": ">", "value": 3.0}]},
        "rules": {"max_lag": 2},
    }))


def _data(n=5000, seed=0, knob_effect=-0.6):
    """u drives y and (via a reactive operator) the decoy d. Only k truly affects y."""
    rng = np.random.default_rng(seed)
    u, k, d, y = (np.zeros(n) for _ in range(4))
    k[0], d[0] = 5, 5
    for t in range(1, n):
        u[t] = 0.9 * u[t - 1] + rng.normal(0, 0.45)
        k[t] = k[t - 1] if rng.random() > 0.03 else rng.integers(0, 11)
        d[t] = np.clip(5 + 2.0 * u[t - 1] + rng.normal(0, 0.3), 0, 10)  # decoy follows load
        y[t] = 1.2 * u[t - 1] + knob_effect * (k[t - 1] - 5) + rng.normal(0, 0.4)
    df = pd.DataFrame({"u": u, "k": k, "d": d, "y": y})
    # end in an incident: high load now
    df.loc[df.index[-6:], "u"] = 3.0
    df.loc[df.index[-6:], "y"] = 3.8
    df.loc[df.index[-6:], "d"] = 10.0
    df.loc[df.index[-6:], "k"] = 5.0
    return df


def _rec(spec, df, target=0.2, **kw):
    prep = prepare(spec, df)
    g = discover(spec, prep=prep)
    m = StructuralModel(spec, prep, g).fit()
    return Recommender(m, g, n_samples=100, **kw).recommend(target), g


def test_picks_causal_lever_not_correlated_decoy():
    spec, df = _spec(), _data()
    assert df["d"].corr(df["y"]) > df["k"].corr(df["y"]) + 0.3  # the decoy looks far more related
    rec, _ = _rec(spec, df)
    levers = [next(iter(o.changes)) for o in rec.options]
    assert levers and levers[0] == "k"
    assert rec.options[0].changes["k"][1] > 5  # raising k lowers y (negative effect)
    assert "d" not in levers
    assert any(r["var"] == "d" for r in rec.audit["rejected_candidates"])


def test_abstains_when_no_lever_can_help():
    spec, df = _spec(), _data(knob_effect=0.0)
    rec, _ = _rec(spec, df)
    assert rec.abstain and rec.abstain_reason and rec.next_step


def test_no_action_when_risk_already_low():
    spec, df = _spec(), _data()
    df.loc[df.index[-6:], ["u", "y"]] = [0.0, 0.0]
    rec, _ = _rec(spec, df, target=0.4)  # this toy has ~20% background risk of crossing the line by noise
    assert rec.options == [] and not rec.abstain and "already below" in rec.audit["message"]


def test_option_fields_and_explanation():
    spec, df = _spec(), _data()
    rec, g = _rec(spec, df)
    o = rec.options[0]
    ids = {e.id for e in g.edges}
    assert set(o.path_edge_ids) <= ids and o.path_edge_ids[-1].endswith("__failure__0")
    assert o.explanation.startswith("knob") and o.explanation.endswith("failure")
    assert 0 <= o.confidence <= 1 and o.cost > 0 and o.risk_after <= rec.risk_now


@pytest.mark.slow
def test_demo_recommends_payment_replicas_and_learns_from_outcome():
    """Measured 3 Dec: first fix 5 -> 7 (true risk 0.65, failures -77%); after 4 min of new data: 7 -> 8."""
    from causaltwin.sim.domains.cloud_checkout import build_scenario
    sim, _sc, fs = build_scenario("payment_slowdown_dinner")
    now = fs + 8
    sim.run_until(now)
    prep = prepare(sim.spec, sim.history())
    g = discover(sim.spec, prep=prep)
    rec = Recommender(StructuralModel(sim.spec, prep, g).fit(), g).recommend(0.2)
    first = rec.options[0]
    assert list(first.changes) == ["payment_replicas"]
    assert any(r["var"] == "web_replicas" for r in rec.audit["rejected_candidates"])
    sim.apply_intervention({"payment_replicas": first.changes["payment_replicas"][1]}, at=now)
    sim.run_until(now + 4)
    prep2 = prepare(sim.spec, sim.history())
    rec2 = Recommender(StructuralModel(sim.spec, prep2, g).fit(), g).recommend(0.2)
    if rec2.options:  # if the first fix was not enough, the engine asks for more of the same lever
        assert list(rec2.options[0].changes) == ["payment_replicas"]
        assert rec2.options[0].changes["payment_replicas"][1] > first.changes["payment_replicas"][1]


def test_a_move_that_fell_short_is_never_repeated_smaller():
    """Closed loop: after a verified shortfall the next move on that lever is at least as large again."""
    spec, df = _spec(), _data()
    first, _ = _rec(spec, df)
    to = first.options[0].changes["k"][1]
    assert to < 9   # the unconstrained fix is a modest raise, so escalation has room to show
    rec, _ = _rec(spec, df, min_moves={"k": 4.0})
    o = next(o for o in rec.options if "k" in o.changes)
    assert o.changes["k"][1] >= 9 and "fell short" in o.explanation
    assert rec.audit["escalated_after_shortfall"] == ["k"]
    # a shortfall recorded in the other direction never forces the lever the wrong way
    rec, _ = _rec(spec, df, min_moves={"k": -3.0})
    assert next(o for o in rec.options if "k" in o.changes).changes["k"][1] > 5
    assert rec.audit["escalated_after_shortfall"] == []


def test_refutation_passes_a_real_lever():
    rec, _ = _rec(_spec(), _data())
    ref = rec.options[0].refutation
    assert ref["checked"] and ref["passed"] and ref["placebo_effect"] < 0.5 * ref["effect"]


def test_refutation_catches_a_lever_that_stopped_working():
    """The knob mattered in the first half of history and not since: the fix is refuted, not recommended."""
    rng = np.random.default_rng(3)
    n = 5000
    u, k, d, y = (np.zeros(n) for _ in range(4))
    k[0], d[0] = 5, 5
    for t in range(1, n):
        u[t] = 0.9 * u[t - 1] + rng.normal(0, 0.45)
        k[t] = k[t - 1] if rng.random() > 0.03 else rng.integers(0, 11)
        d[t] = np.clip(5 + 2.0 * u[t - 1] + rng.normal(0, 0.3), 0, 10)
        effect = -0.9 if t < n // 2 else 0.0
        y[t] = 1.2 * u[t - 1] + effect * (k[t - 1] - 5) + rng.normal(0, 0.4)
    df = pd.DataFrame({"u": u, "k": k, "d": d, "y": y})
    df.loc[df.index[-6:], ["u", "y", "k"]] = [3.0, 3.8, 5.0]
    rec, _ = _rec(_spec(), df)
    k_opts = [o for o in rec.options if "k" in o.changes]
    assert k_opts   # measured 4 Dec: still proposed on the full history (effect 0.23), so the check must catch it
    ref = k_opts[0].refutation
    assert ref and not ref["passed"] and rec.abstain
    assert ref["half_effects"][1] < 0.33 * ref["effect"] < ref["half_effects"][0]   # recent half: the knob stopped


def test_every_lever_is_reported_with_its_effect():
    """The problem statement's example: X cuts the risk by Y, while changing Z produces negligible improvement."""
    rec, _ = _rec(_spec(), _data())
    levers = {x["var"]: x for x in rec.audit["levers"]}
    assert levers["k"]["verdict"] == "recommended" and levers["k"]["effect"] > 0.2
    assert levers["d"]["verdict"] == "negligible" and levers["d"]["effect"] < 0.05
    assert levers["d"]["risk_after"] >= rec.risk_now - 0.05   # the decoy leaves the risk where it is
