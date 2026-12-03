"""Cloud simulator: determinism, physical sanity, true do() semantics, and the traps the demo relies on."""
import time

import numpy as np
import pandas as pd
import pytest

from causaltwin.sim.domains.cloud_checkout import SCENARIOS, CloudCheckoutSim, build_scenario


@pytest.fixture(scope="module")
def payment():
    sim, sc, fs = build_scenario("payment_slowdown_dinner")
    sim.run_until(fs)
    return sim, sc, fs


def _failing_steps(sim, start, n, changes=None):
    snap = sim.snapshot()
    if changes:
        sim.apply_intervention(changes, at=start)
    sim.run_until(start + n)
    k = int(sim.failing(start, start + n).sum())
    df = sim.history(start, start + n)
    sim.restore(snap)
    return k, df


def test_same_seed_same_data():
    a, _sc, _ = build_scenario("bad_deploy")
    b, _, _ = build_scenario("bad_deploy")
    a.run_until(2000)
    b.run_until(2000)
    pd.testing.assert_frame_equal(a.history(), b.history())


def test_different_seed_different_data():
    a, _, _ = build_scenario("bad_deploy")
    b, _, _ = build_scenario("bad_deploy", seed=999)
    a.run_until(500)
    b.run_until(500)
    assert not a.history().equals(b.history())


def test_latent_not_exported_and_columns_match_spec():
    sim, _, _ = build_scenario("cache_storm")
    sim.run_until(50)
    df = sim.history()
    assert "host_contention" not in df.columns
    assert list(df.columns) == sim.spec.column_ids


@pytest.mark.parametrize("seed", range(8))
def test_physical_sanity(seed):
    sim = CloudCheckoutSim()
    sim.reset(seed)
    sim.inject_fault("traffic_surge", at=300, duration=60)
    sim.inject_fault("cache_flush_storm", at=700, duration=60)
    sim.run_until(1500)
    df = sim.history()
    assert (df[["traffic_rps", "db_latency_ms", "payment_latency_ms", "p99_latency_ms", "error_rate_pct"]] >= 0).all().all()
    assert df["web_cpu_pct"].between(0, 100).all()
    assert df["cache_hit_rate"].between(0, 1).all()
    for v in sim.spec.controllables:
        lo, hi = v.bounds
        assert df[v.id].between(lo, hi).all(), v.id
    assert np.isfinite(df.to_numpy(dtype=float)).all()


def test_speed_seven_days_under_four_seconds():
    sim, sc, _ = build_scenario("payment_slowdown_dinner")
    t0 = time.perf_counter()
    sim.run_until(sc.history_steps)
    assert time.perf_counter() - t0 < 4.0


def test_snapshot_restore_is_exact(payment):
    sim, _, fs = payment
    snap = sim.snapshot()
    sim.run_until(fs + 30)
    first = sim.history(fs, fs + 30)
    sim.restore(snap)
    sim.run_until(fs + 30)
    pd.testing.assert_frame_equal(first, sim.history(fs, fs + 30))
    sim.restore(snap)


def test_do_changes_downstream_not_upstream(payment):
    sim, _, fs = payment
    _, base = _failing_steps(sim, fs, 30)
    _, do = _failing_steps(sim, fs, 30, {"payment_replicas": 10})
    pd.testing.assert_series_equal(base["traffic_rps"], do["traffic_rps"])  # upstream untouched
    pd.testing.assert_series_equal(base["db_latency_ms"], do["db_latency_ms"])  # unrelated branch untouched
    assert (do["payment_replicas"] == 10).all()
    assert do["payment_latency_ms"].iloc[2:].mean() < 0.5 * base["payment_latency_ms"].iloc[2:].mean()


def test_right_fix_prevents_failure_and_wrong_fix_does_not(payment):
    sim, sc, fs = payment
    n = sc.fault_duration
    none, _ = _failing_steps(sim, fs, n)
    right, _ = _failing_steps(sim, fs, n, {"payment_replicas": 10})
    wrong, _ = _failing_steps(sim, fs, n, {"web_replicas": 30})
    assert none >= 20
    assert right <= 2
    assert wrong >= none * 0.8


# ---- the traps the demo depends on -----------------------------------------------------------------
@pytest.fixture(scope="module")
def history():
    sim, sc, _ = build_scenario("payment_slowdown_dinner")
    sim.run_until(sc.history_steps)
    df = sim.history()
    df["failing"] = sim.failing().astype(int)
    df["fail_soon"] = df["failing"][::-1].rolling(15, min_periods=1).max()[::-1]
    return sim, df


def test_trap_feedback_web_replicas_correlate_with_failure_yet_reduce_cpu(history, payment):
    _, df = history
    assert df["web_replicas"].corr(df["fail_soon"]) > 0.05
    sim, _, fs = payment
    _, base = _failing_steps(sim, fs, 20)
    _, more = _failing_steps(sim, fs, 20, {"web_replicas": 30})
    assert more["web_cpu_pct"].mean() < base["web_cpu_pct"].mean()


def test_reactive_operator_feedback_loop_exists(history):
    """On-call scaling creates a loop (latency -> replicas, lag 3) that discovery must untangle.

    Measured finding (3 Dec): in raw history corr(payment_replicas, failing) is about -0.10, i.e. this
    loop does NOT make the right lever look bad overall. We keep the realistic behaviour and do not tune
    the simulator to force a trap; the ML-vs-causal comparison in T06 reports whatever is true.
    """
    sim, df = history
    edges = {(e.source, e.target, e.lag) for e in sim.truth().edges}
    assert ("payment_latency_ms", "payment_replicas", 3) in edges
    assert ("db_latency_ms", "db_pool_size", 3) in edges
    # the loop actually fires in history: replicas rise within 10 min of a payment-latency spike
    spikes = np.flatnonzero(df["payment_latency_ms"].to_numpy() > 450)
    pr = df["payment_replicas"].to_numpy()
    assert any(pr[min(i + 10, len(pr) - 1)] > pr[max(i - 1, 0)] for i in spikes)


def test_trap_symptom_error_rate_predicts_but_causes_nothing(history):
    sim, df = history
    assert df["error_rate_pct"].corr(df["failing"]) > 0.4
    assert not [e for e in sim.truth().edges if e.source == "error_rate_pct"]
    assert "error_rate_pct" not in {v.id for v in sim.spec.controllables}


def test_trap_delayed_cause_bad_deploy_hits_db_after_three_steps():
    sim, _sc, fs = build_scenario("bad_deploy")
    sim.run_until(fs + 10)
    df = sim.history(fs - 3, fs + 10)
    assert df["deploy"].iloc[3] == 1
    before = df["db_latency_ms"].iloc[:5].max()   # up to fs+1
    after = df["db_latency_ms"].iloc[8:].min()    # from fs+5
    assert after > 3 * before


def test_trap_hidden_factor_moves_cpu_and_db_together():
    sim = CloudCheckoutSim()
    sim.reset(3)
    sim.run_until(600)
    base = sim.snapshot()
    sim.run_until(660)
    calm = sim.history(600, 660)
    sim.restore(base)
    sim.inject_fault("host_contention_burst", at=600, duration=60)
    sim.run_until(660)
    burst = sim.history(600, 660)
    assert burst["web_cpu_pct"].mean() > calm["web_cpu_pct"].mean()
    assert burst["db_latency_ms"].mean() > calm["db_latency_ms"].mean()
    truth = sim.truth()
    assert truth.latent == ["host_contention"]
    assert all(e.source not in truth.latent for e in truth.observed_edges())


@pytest.mark.parametrize("sid", list(SCENARIOS))
def test_every_scenario_fails_after_its_fault(sid):
    sim, sc, fs = build_scenario(sid)
    sim.run_until(fs + sc.fault_duration)
    assert sim.failing(fs, fs + sc.fault_duration).mean() > 0.25
    assert sim.failing(fs - 120, fs).mean() < 0.05  # healthy just before


def test_fault_levers_defined_for_every_fault():
    sim = CloudCheckoutSim()
    controllables = {v.id for v in sim.spec.controllables}
    for f in sim.FAULTS:
        assert set(sim.fault_levers(f)) <= controllables
