"""Ground-truth scoring and the real discovery result on the demo scenario (evaluation only)."""
import pytest

from causaltwin.engine.discovery import DiscoveredGraph, GraphEdge, discover
from causaltwin.evaluate.truth_score import score
from causaltwin.sim.base import TrueEdge, TrueGraph


def _g(pairs, kinds=None):
    edges = [GraphEdge(s, t, 1, "causal", 0.5) for s, t in pairs]
    return DiscoveredGraph("x", [], edges, {}, {}, {}, 0.0)


def test_score_perfect_and_partial():
    truth = TrueGraph([TrueEdge("a", "b", 1), TrueEdge("b", "c", 1), TrueEdge("a", "a", 1)])
    s = score(_g([("a", "b"), ("b", "c")]), truth)
    assert (s.precision, s.recall, s.f1, s.shd) == (1.0, 1.0, 1.0, 0)
    s = score(_g([("a", "b"), ("a", "c")]), truth)  # a->c is indirect but real
    assert s.precision == 0.5 and s.recall == 0.5 and s.ancestral_precision == 1.0
    s = score(_g([("c", "b")]), truth)  # reversed
    assert s.shd == 2  # one missing (a->b) + one reversed


def test_latent_edges_not_required():
    truth = TrueGraph([TrueEdge("h", "a", 0), TrueEdge("h", "b", 0), TrueEdge("a", "b", 1)], latent=["h"])
    assert score(_g([("a", "b")]), truth).recall == 1.0


@pytest.mark.slow
def test_demo_scenario_discovery_quality():
    """Real numbers on the demo history. Thresholds are floors under the measured values (3 Dec):
    strict P 0.55 / R 0.67, ancestral precision 0.91 (deterministic after the BFS fix)."""
    from causaltwin.sim.domains.cloud_checkout import build_scenario
    sim, sc, _ = build_scenario("payment_slowdown_dinner")
    sim.run_until(sc.history_steps)
    g = discover(sim.spec, sim.history())
    s = score(g, sim.truth())
    assert s.recall >= 0.6 and s.ancestral_precision >= 0.8
    causal = {(e.source, e.target): e for e in g.causal_edges()}
    assert ("payment_replicas", "payment_latency_ms") in causal              # the demo lever
    assert causal[("web_replicas", "web_cpu_pct")].strength < 0               # more pods, less CPU
    look = {frozenset((e.source, e.target)) for e in g.edges if e.kind == "correlation_only"}
    assert any("web_replicas" in pair for pair in look)                      # the trap is visible


def test_ancestors_with_feedback_loop_are_order_independent():
    from causaltwin.evaluate.truth_score import _ancestors
    edges = {("a", "b"), ("b", "c"), ("c", "b"), ("c", "d"), ("x", "a")}
    anc = _ancestors(edges)
    assert anc["d"] == {"a", "b", "c", "x"}
    assert anc["b"] == {"a", "b", "c", "x"}  # b is its own ancestor through the loop
    for _ in range(5):
        assert _ancestors(set(sorted(edges, key=lambda e: hash(str(e)) % 7))) == anc
