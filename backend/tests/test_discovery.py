"""Discovery + confidence: recovers known toy structures, respects the spec, reports honestly."""
import numpy as np
import pandas as pd
import pytest
import yaml

from causaltwin.engine.confidence import bootstrap_stability
from causaltwin.engine.discovery import FAILURE_NODE, discover
from causaltwin.engine.ingest import prepare
from causaltwin.engine.spec import SpecError, load_spec


def toy_spec(names, controllable="a", events=(), required=()):
    d = {
        "id": "toy", "name": "Toy",
        "variables": [
            {"id": n, "label": n, "role": "controllable", "bounds": [-10, 10], "cost_per_unit": 1.0}
            if n == controllable else {"id": n, "label": n, "role": "measured"} for n in names
        ],
        "events": [{"id": e, "label": e} for e in events],
        "failure": {"label": "F", "any_of": [{"var": names[-1], "op": ">", "value": 3}]},
        "rules": {"max_lag": 2, "required_edges": [dict(zip(("source", "target", "lag"), r, strict=True)) for r in required]},
    }
    return load_spec(yaml.safe_dump(d))


def simulate(kind: str, n=2500, seed=0):
    rng = np.random.default_rng(seed)
    a, b, c = np.zeros(n), np.zeros(n), np.zeros(n)
    for t in range(1, n):
        if kind == "chain":      # a -> b -> c
            a[t] = 0.4 * a[t - 1] + rng.normal()
            b[t] = 0.7 * a[t - 1] + rng.normal()
            c[t] = 0.7 * b[t - 1] + rng.normal()
        elif kind == "fork":     # a -> b, a -> c (b and c correlated, not causal)
            a[t] = 0.4 * a[t - 1] + rng.normal()
            b[t] = 0.8 * a[t - 1] + rng.normal()
            c[t] = 0.8 * a[t - 1] + rng.normal()
        elif kind == "collider":  # a -> c <- b
            a[t] = 0.4 * a[t - 1] + rng.normal()
            b[t] = 0.4 * b[t - 1] + rng.normal()
            c[t] = 0.6 * a[t - 1] + 0.6 * b[t - 1] + rng.normal()
    return pd.DataFrame({"a": a, "b": b, "c": c})


TRUE = {"chain": {("a", "b"), ("b", "c")}, "fork": {("a", "b"), ("a", "c")}, "collider": {("a", "c"), ("b", "c")}}


@pytest.mark.parametrize("kind", ["chain", "fork", "collider"])
def test_recovers_toy_structures(kind):
    spec = toy_spec(["a", "b", "c"])
    g = discover(spec, simulate(kind))
    found = {(e.source, e.target) for e in g.causal_edges() if e.origin == "discovered"}
    tp = found & TRUE[kind]
    p, r = len(tp) / max(len(found), 1), len(tp) / len(TRUE[kind])
    assert 2 * p * r / max(p + r, 1e-9) >= 0.9, (kind, found)


def test_fork_correlation_is_reported_as_lookalike_not_cause():
    spec = toy_spec(["a", "b", "c"])
    g = discover(spec, simulate("fork"))
    causal = {(e.source, e.target) for e in g.causal_edges()}
    assert ("b", "c") not in causal and ("c", "b") not in causal
    look = {frozenset((e.source, e.target)) for e in g.edges if e.kind == "correlation_only"}
    assert frozenset(("b", "c")) in look


def test_failure_definition_edges_and_nodes():
    spec = toy_spec(["a", "b", "c"])
    g = discover(spec, simulate("chain"))
    defs = [e for e in g.edges if e.origin == "definition"]
    assert [(e.source, e.target) for e in defs] == [("c", FAILURE_NODE)]
    assert any(n["id"] == FAILURE_NODE and n["role"] == "failure" for n in g.nodes)
    assert len({e.id for e in g.edges}) == len(g.edges)


def test_knowledge_edge_kept_and_measured():
    spec = toy_spec(["a", "b", "c"], required=[("a", "c", 2)])
    g = discover(spec, simulate("chain"))
    k = [e for e in g.edges if e.origin == "knowledge"]
    assert len(k) == 1 and (k[0].source, k[0].target, k[0].lag) == ("a", "c", 2)
    assert abs(k[0].strength) < 0.999  # measured, not tigramite's placeholder


def test_ingest_warnings_and_errors():
    spec = toy_spec(["a", "b", "c"], events=("restart",))
    df = simulate("chain", n=400)
    df["a"] = 1.0
    prep = prepare(spec, df)
    text = " ".join(prep.warnings)
    assert "never changed" in text and "restart" in text
    with pytest.raises(SpecError, match="missing spec variables"):
        prepare(spec, df.drop(columns=["b"]))
    with pytest.raises(SpecError, match="need at least"):
        prepare(spec, df.iloc[:40])


def test_ingest_log_transform_and_gaps():
    spec = toy_spec(["a", "b", "c"])
    df = simulate("chain", n=600)
    df["b"] = np.exp(df["b"])  # positive, skewed -> log
    df.index = pd.date_range("2026-12-01", periods=len(df), freq="1min")
    df = df.drop(df.index[100:102])  # 2-step gap gets filled
    prep = prepare(spec, df)
    assert prep.transforms["b"] == "log" and prep.transforms["a"] == "none"
    assert len(prep.index) == 600
    assert np.allclose(prep.inverse("b", prep.transform("b", [2.0, 5.0])), [2.0, 5.0])


def test_bootstrap_stability_bounds_and_cache(tmp_path):
    spec = toy_spec(["a", "b", "c"])
    df = simulate("chain", n=1500)
    prep = prepare(spec, df)
    g = discover(spec, prep=prep)
    bootstrap_stability(spec, prep, g, n_boot=4, n_jobs=1, cache_dir=tmp_path, block=200)
    causal = [e for e in g.causal_edges() if e.origin == "discovered"]
    assert all(0 <= e.stability <= 1 and e.n_boot == 4 for e in causal)
    strong = [e for e in causal if (e.source, e.target) in TRUE["chain"]]
    assert strong and min(e.stability for e in strong) >= 0.75
    assert list(tmp_path.glob("boot_*.json"))
    g2 = discover(spec, prep=prep)
    bootstrap_stability(spec, prep, g2, n_boot=4, n_jobs=1, cache_dir=tmp_path, block=200)  # from cache
    assert [e.stability for e in g2.edges] == [e.stability for e in g.edges]


def test_exogenous_and_events_have_no_variable_parents():
    from causaltwin.sim.domains.cloud_checkout import build_scenario
    sim, _sc, _ = build_scenario("payment_slowdown_dinner")
    sim.run_until(3000)
    g = discover(sim.spec, sim.history(), with_lookalikes=False)
    sources_only = {"traffic_rps"} | {e.id for e in sim.spec.events}
    for e in g.causal_edges():
        if e.target in sources_only:
            assert sim.spec.is_event(e.source), e
