"""Robustness on data we did not design: random systems and deliberately messy inputs."""
import numpy as np
import pandas as pd
import pytest

from causaltwin.engine.discovery import discover
from causaltwin.engine.ingest import prepare
from causaltwin.engine.recommend import Recommender
from causaltwin.engine.scm import StructuralModel
from causaltwin.engine.spec import SpecError
from causaltwin.evaluate.truth_score import score
from causaltwin.sim.domains.random_system import random_system


def test_generator_is_deterministic_and_valid():
    a, _, fa = random_system(7, history=2000)
    b, _, fb = random_system(7, history=2000)
    a.run_until(2100)
    b.run_until(2100)
    pd.testing.assert_frame_equal(a.history(), b.history())
    assert fa == fb and a.spec.failure_vars
    assert "shock" not in a.history().columns


def test_failure_is_rare_normally_and_the_incident_hurts():
    sim, sc, fs = random_system(11, history=3000)
    sim.run_until(fs + 70)
    assert sim.failing(200, sc.history_steps // 5 - 10).mean() < 0.05   # normal operation, before any incident
    assert sim.failing(fs + 10, fs + 70).sum() >= 20


@pytest.mark.parametrize("seed", [3, 21])
def test_engine_runs_end_to_end_on_random_systems(seed):
    sim, _sc, fs = random_system(seed, history=3000)
    sim.run_until(fs + 8)
    prep = prepare(sim.spec, sim.history())
    g = discover(sim.spec, prep=prep)
    s = score(g, sim.truth())
    assert s.ancestral_precision >= 0.5, s
    rec = Recommender(StructuralModel(sim.spec, prep, g).fit(), g, n_samples=80).recommend(0.2)
    assert rec.options or rec.abstain   # it always gives a fix or an explicit, reasoned refusal
    for o in rec.options:
        for var, (_, to) in o.changes.items():
            lo, hi = sim.spec.var(var).bounds
            assert lo <= to <= hi


def _messy(df: pd.DataFrame, rng) -> pd.DataFrame:
    df = df.copy()
    df.index = pd.date_range("2026-12-01", periods=len(df), freq="1min")
    cols = list(df.columns)
    rng.shuffle(cols)
    df = df[cols]                                          # columns in a random order
    df["unrelated_extra"] = rng.normal(size=len(df))       # a column the spec does not know
    m = df.columns[0] if df.columns[0] != "unrelated_extra" else df.columns[1]
    df.loc[df.index[100:102], m] = np.nan                  # a short gap
    df.loc[df.index[500:540], m] = np.nan                  # a long gap
    df = pd.concat([df, df.iloc[[300]]]).sort_index()      # a duplicated timestamp
    df = df.drop(df.index[700:703])                        # missing rows
    return df


@pytest.mark.parametrize("seed", [5, 9])
def test_engine_survives_messy_data(seed):
    rng = np.random.default_rng(seed)
    sim, _sc, fs = random_system(seed, history=2500)
    sim.run_until(fs + 8)
    df = _messy(sim.history(), rng)
    prep = prepare(sim.spec, df)
    text = " ".join(prep.warnings)
    assert "unrelated_extra" in text and "gaps" in text
    assert np.isfinite(prep.data).all()
    g = discover(sim.spec, prep=prep)
    m = StructuralModel(sim.spec, prep, g).fit()
    r = m.simulate(10, {}, 30, seed=0)
    assert all(np.isfinite(v).all() for v in r.raw.values())


def test_constant_lever_is_reported_not_crashing():
    sim, _sc, fs = random_system(13, history=2500)
    sim.run_until(fs + 8)
    df = sim.history()
    lever = sim.spec.controllables[0].id
    df[lever] = df[lever].iloc[0]
    prep = prepare(sim.spec, df)
    assert any("never changed" in w for w in prep.warnings)
    g = discover(sim.spec, prep=prep)
    StructuralModel(sim.spec, prep, g).fit()


def test_clear_errors_for_unusable_data():
    sim, _sc, _fs = random_system(13, history=2500)
    sim.run_until(2600)
    df = sim.history()
    with pytest.raises(SpecError, match="missing spec variables"):
        prepare(sim.spec, df.drop(columns=[sim.spec.failure_vars[0]]))
    with pytest.raises(SpecError, match="need at least"):
        prepare(sim.spec, df.iloc[:50])
