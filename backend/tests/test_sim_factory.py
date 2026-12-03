"""Second domain (CNC machining cell): same engine, different physics. Proves the engine is generic."""
import numpy as np
import pandas as pd
import pytest

from causaltwin.evaluate.verify import effective_levers, outcome
from causaltwin.sim.domains.factory_cell import SCENARIOS, FactoryCellSim, build_scenario


def test_deterministic_and_sane():
    a, _, _ = build_scenario("pump_failure_afternoon")
    b, _, _ = build_scenario("pump_failure_afternoon")
    a.run_until(3000)
    b.run_until(3000)
    pd.testing.assert_frame_equal(a.history(), b.history())
    df = a.history()
    assert "pump_health" not in df.columns
    for v in a.spec.controllables:
        lo, hi = v.bounds
        assert df[v.id].between(lo, hi).all(), v.id
    assert df["tool_wear"].between(0, 100).all() and (df["vibration_mm_s"] >= 0).all()


@pytest.mark.parametrize("sid", list(SCENARIOS))
def test_scenarios_fail_and_are_fixable(sid):
    sim, sc, fs = build_scenario(sid)
    now = fs + 15
    sim.run_until(now)
    good, base = effective_levers(sim, now)
    assert base >= 20                       # the incident really hurts
    assert good and good <= set(sim.fault_levers(sc.fault))
    assert sim.failing(fs - 120, fs).mean() < 0.05


def test_speeding_up_makes_it_worse():
    sim, _sc, fs = build_scenario("pump_failure_afternoon")
    now = fs + 15
    sim.run_until(now)
    assert outcome(sim, now, {"spindle_speed_rpm": 12000}).failing_minutes_with_fix >= \
        outcome(sim, now, {}).failing_minutes_with_fix


def test_symptom_trap_vibration_predicts_but_causes_nothing():
    sim = FactoryCellSim()
    sim.reset(1)
    sim.p["operators_until"] = 10**9
    for t in range(500, 9000, 900):
        sim.inject_fault("pump_degradation", at=t, duration=90)
    sim.run_until(9500)
    df = sim.history()
    fail = pd.Series(sim.failing().astype(int), index=df.index)
    assert df["vibration_mm_s"].corr(fail) > 0.3
    assert not [e for e in sim.truth().edges if e.source == "vibration_mm_s" and e.target != "spindle_speed_rpm"]


@pytest.mark.slow
def test_unchanged_engine_works_on_factory():
    """Measured 3 Dec: discovery precision 0.82-1.0, ancestral 1.0; recommended levers all effective."""
    from causaltwin.engine.discovery import discover
    from causaltwin.engine.ingest import prepare
    from causaltwin.engine.recommend import Recommender
    from causaltwin.engine.scm import StructuralModel
    from causaltwin.evaluate.truth_score import score
    sim, _sc, fs = build_scenario("heatwave")
    now = fs + 15
    sim.run_until(now)
    prep = prepare(sim.spec, sim.history())
    g = discover(sim.spec, prep=prep)
    assert score(g, sim.truth()).ancestral_precision >= 0.9
    rec = Recommender(StructuralModel(sim.spec, prep, g).fit(), g).recommend(0.2)
    good, _ = effective_levers(sim, now)
    assert rec.options and set(rec.options[0].changes) <= good
    best = {k: v[1] for k, v in rec.options[0].changes.items()}
    assert outcome(sim, now, best).reduction > 0.8
    assert np.isfinite(rec.options[0].confidence)
