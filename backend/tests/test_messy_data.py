"""Real-world data is messy. Every case either runs end to end (prepare, discover, fit, recommend) or fails with a
SpecError that names the column and the fix. Never a raw pandas/numpy traceback, never NaN in a result."""
import numpy as np
import pandas as pd
import pytest
import yaml

from causaltwin.engine.discovery import discover
from causaltwin.engine.ingest import prepare
from causaltwin.engine.recommend import Recommender
from causaltwin.engine.scm import StructuralModel
from causaltwin.engine.spec import SpecError, load_spec


def _spec(**over):
    d = {
        "id": "toy", "name": "Toy", "time_step": "1min",
        "variables": [
            {"id": "u", "label": "Load", "role": "exogenous"},
            {"id": "k", "label": "Knob", "role": "controllable", "bounds": [0, 10], "cost_per_unit": 1.0},
            {"id": "y", "label": "Out", "role": "measured"},
        ],
        "events": [{"id": "ev", "label": "Deploy", "effect_window": 10}],
        "failure": {"label": "High", "any_of": [{"var": "y", "op": ">", "value": 3.0}]},
        "rules": {"max_lag": 2},
    }
    d.update(over)
    return load_spec(yaml.safe_dump(d))


def _data(n=3000, seed=0, freq="1min"):
    rng = np.random.default_rng(seed)
    u, k, y = np.zeros(n), np.zeros(n), np.zeros(n)
    k[0] = 5
    for t in range(1, n):
        u[t] = 0.9 * u[t - 1] + rng.normal(0, 0.45)
        k[t] = k[t - 1] if rng.random() > 0.03 else rng.integers(0, 11)
        y[t] = 1.2 * u[t - 1] - 0.6 * (k[t - 1] - 5) + rng.normal(0, 0.4)
    ev = (rng.random(n) < 0.01).astype(int)
    idx = pd.date_range("2026-01-01", periods=n, freq=freq)
    df = pd.DataFrame({"u": u, "k": k, "y": y, "ev": ev}, index=idx)
    df.iloc[-6:, df.columns.get_loc("u")] = 3.0
    df.iloc[-6:, df.columns.get_loc("y")] = 3.8
    return df


def _end_to_end(spec, df):
    prep = prepare(spec, df)
    g = discover(spec, prep=prep)
    m = StructuralModel(spec, prep, g).fit()
    rec = Recommender(m, g, n_samples=60).recommend(0.2)
    assert np.isfinite(rec.risk_now)
    for o in rec.options:
        assert np.isfinite(o.risk_after) and np.isfinite(o.confidence)
        assert all(np.isfinite(a) and np.isfinite(b) for a, b in o.changes.values())
    return prep, g, rec


def test_clean_data_baseline():
    _, _, rec = _end_to_end(_spec(), _data())
    assert rec.options and "k" in rec.options[0].changes


def test_text_values_and_thousands_separators_are_coerced_with_a_warning():
    df = _data().astype(object)
    df.iloc[100, 0] = "N/A"
    df.iloc[200, 2] = "error"
    df["k"] = df["k"].map(lambda v: f"{v:,.0f}")
    prep, _, _ = _end_to_end(_spec(), df)
    assert any("'u'" in w and "not numbers" in w for w in prep.warnings)


def test_mostly_text_column_is_refused_by_name():
    df = _data().astype(object)
    df["y"] = "high"
    with pytest.raises(SpecError, match="'y'"):
        prepare(_spec(), df)


def test_infinities_are_treated_as_missing():
    df = _data()
    df.iloc[50:53, 2] = np.inf
    df.iloc[60, 0] = -np.inf
    prep, _, _ = _end_to_end(_spec(), df)
    assert np.isfinite(prep.data).all() and np.isfinite(prep.means).all()


def test_all_empty_column_is_refused_by_name():
    df = _data()
    df["u"] = np.nan
    with pytest.raises(SpecError, match="'u'"):
        prepare(_spec(), df)


def test_unsorted_and_duplicated_timestamps():
    df = _data()
    df = pd.concat([df, df.iloc[100:110]]).sample(frac=1.0, random_state=0)
    prep, _, _ = _end_to_end(_spec(), df)
    assert prep.index.is_monotonic_increasing and not prep.index.duplicated().any()
    assert any("duplicate" in w for w in prep.warnings)


def test_finer_sampling_is_averaged_to_the_spec_step():
    df = _data(n=6000, freq="30s")
    prep, _, _ = _end_to_end(_spec(), df)
    assert len(prep.raw) == 3000
    assert any("resampled" in w for w in prep.warnings)


def test_coarser_sampling_is_refused_with_the_right_time_step():
    df = _data(n=3000, freq="5min")
    with pytest.raises(SpecError, match="5min|time_step"):
        prepare(_spec(), df)


def test_jittered_timestamps_are_snapped():
    df = _data()
    jitter = pd.to_timedelta(np.random.default_rng(1).integers(-9, 10, len(df)), unit="s")
    df.index = df.index + jitter
    prep, _, _ = _end_to_end(_spec(), df)
    assert len(prep.raw) == pytest.approx(3000, abs=2)


def test_long_gaps_are_masked_not_invented():
    df = _data()
    df = df.drop(df.index[1000:1200])
    prep, _, _ = _end_to_end(_spec(), df)
    assert prep.mask is not None and prep.mask[1000 + 3:1200, prep.col("y")].all()   # first 3 steps are filled


def test_leading_missing_values():
    df = _data()
    df.iloc[:20, 0] = np.nan
    _end_to_end(_spec(), df)


def test_timezone_aware_timestamps():
    df = _data()
    df.index = df.index.tz_localize("Asia/Kolkata")
    _end_to_end(_spec(), df)


def test_no_timestamps_at_all():
    df = _data().reset_index(drop=True)
    _end_to_end(_spec(), df)


def test_event_column_as_text_or_counts():
    df = _data()
    df["ev"] = df["ev"].map({0: "false", 1: "true"})
    prep, _, _ = _end_to_end(_spec(), df)
    assert set(np.unique(prep.raw["ev"])) <= {0.0, 1.0}
    df = _data()
    df["ev"] = df["ev"] * 3
    prep, _, _ = _end_to_end(_spec(), df)
    assert prep.raw["ev"].max() == 1.0


def test_lever_that_never_changes_is_not_recommended():
    df = _data()
    df["k"] = 5.0
    prep, _, rec = _end_to_end(_spec(), df)
    assert any("never changed" in w for w in prep.warnings)
    assert not any("k" in o.changes and not o.extrapolation for o in rec.options)


def test_failure_variable_constant_is_explained():
    df = _data()
    df["y"] = 1.0
    prep = prepare(_spec(), df)
    assert any("'y'" in w and "constant" in w for w in prep.warnings)


def test_too_short_is_refused_with_the_minimum():
    with pytest.raises(SpecError, match="rows"):
        prepare(_spec(), _data(n=60))


def test_missing_spec_column_is_refused_by_name():
    with pytest.raises(SpecError, match="'k'|k"):
        prepare(_spec(), _data().drop(columns=["k"]))


def test_huge_values_and_tiny_variance():
    df = _data()
    df["u"] = df["u"] * 1e9 + 1e12
    df["y"] = df["y"] * 1e-9
    spec = _spec(failure={"label": "High", "any_of": [{"var": "y", "op": ">", "value": 3e-9}]})
    _end_to_end(spec, df)


def test_no_controllable_levers_is_refused_at_load():
    with pytest.raises(SpecError, match="controllable"):
        _spec(variables=[
            {"id": "u", "label": "Load", "role": "exogenous"},
            {"id": "k", "label": "Knob", "role": "measured"},
            {"id": "y", "label": "Out", "role": "measured"},
        ])
