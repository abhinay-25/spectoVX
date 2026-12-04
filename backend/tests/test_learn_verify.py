"""Learning from outcomes and true-simulator verification."""
from causaltwin.engine.learn import EdgeReliability
from causaltwin.evaluate.verify import effective_levers, outcome, risk_trace
from causaltwin.sim.domains.cloud_checkout import build_scenario


def test_reliability_rises_with_success_and_falls_with_failure():
    r = EdgeReliability()
    path = ["a__b__1", "b__failure__0"]
    assert r.factor("a__b__1") == 0.8
    up = r.update(path, predicted_risk=0.1, observed_failed=False, observed_failure_share=0.0)
    assert [u["edge_id"] for u in up] == ["a__b__1"]  # definition edge untouched
    assert up[0]["after"] > up[0]["before"]
    down = r.update(path, predicted_risk=0.0, observed_failed=True, observed_failure_share=0.8)
    assert down[0]["after"] < down[0]["before"]
    # a fix that fails about as often as predicted is still a success
    ok = r.update(path, predicted_risk=0.5, observed_failed=True, observed_failure_share=0.5)
    assert ok[0]["after"] > ok[0]["before"]


def test_outcome_is_restore_safe_and_measures_the_right_fix():
    sim, _sc, fs = build_scenario("payment_slowdown_dinner")
    now = fs + 8
    sim.run_until(now)
    before = sim.history().copy()
    none = outcome(sim, now, {})
    fix = outcome(sim, now, {"payment_replicas": 9})
    wrong = outcome(sim, now, {"web_replicas": 13})
    assert sim.t == now and sim.history().equals(before)          # state untouched
    assert none.failing_minutes_with_fix == none.failing_minutes_no_action >= 30
    assert fix.prevented and fix.reduction > 0.9
    assert not wrong.prevented and wrong.reduction < 0.2
    trace = risk_trace(fix)
    assert trace and all(0 <= p["value"] <= 1 for p in trace)


def test_effective_levers_found_empirically():
    sim, _sc, fs = build_scenario("payment_slowdown_dinner")
    now = fs + 8
    sim.run_until(now)
    good, base = effective_levers(sim, now)
    assert base > 0 and good == {"payment_replicas"}


def test_move_memory_remembers_shortfalls_and_forgets_successes():
    from causaltwin.engine.learn import MoveMemory
    m = MoveMemory()
    assert m.record({"pool": (50, 86)}, predicted_risk=0.0, observed_failed=True, observed_failure_share=0.8) == {"pool": 36.0}
    # the follow-up worked: no constraint any more
    assert m.record({"pool": (86, 122)}, predicted_risk=0.1, observed_failed=False, observed_failure_share=0.0) == {}
    # a small miss within the forecast counts as success; a move of zero is not a lesson
    assert m.record({"ttl": (300, 400)}, 0.3, True, 0.2) == {}
    assert m.record({"ttl": (300, 300)}, 0.0, True, 1.0) == {}
