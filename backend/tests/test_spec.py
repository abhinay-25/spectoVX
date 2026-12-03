from pathlib import Path

import numpy as np
import pytest
import yaml
from hypothesis import given, settings
from hypothesis import strategies as st

from causaltwin.engine.spec import SpecError, dump_spec, load_spec

SPECS = Path(__file__).resolve().parents[2] / "specs"

MINIMAL = {
    "id": "toy",
    "name": "Toy",
    "variables": [
        {"id": "load", "label": "Load", "role": "exogenous"},
        {"id": "knob", "label": "Knob", "role": "controllable", "bounds": [0, 10], "cost_per_unit": 1.0},
        {"id": "temp", "label": "Temp", "role": "measured"},
    ],
    "events": [{"id": "restart", "label": "Restart"}],
    "failure": {"label": "Hot", "any_of": [{"var": "temp", "op": ">", "value": 5}]},
}


def _load(d):
    return load_spec(yaml.safe_dump(d))


def _mut(**changes):
    d = yaml.safe_load(yaml.safe_dump(MINIMAL))
    for path, value in changes.items():
        target = d
        keys = path.split("__")
        for k in keys[:-1]:
            target = target[int(k)] if k.isdigit() else target[k]
        last = keys[-1]
        if value is _DEL:
            del target[int(last) if last.isdigit() else last]
        else:
            target[int(last) if last.isdigit() else last] = value
    return d


_DEL = object()


def test_cloud_spec_loads():
    spec = load_spec(SPECS / "cloud_checkout.yaml")
    assert spec.id == "cloud_checkout"
    assert {v.id for v in spec.controllables} == {"web_replicas", "payment_replicas", "db_pool_size", "cache_ttl_s"}
    assert [v.id for v in spec.exogenous] == ["traffic_rps"]
    assert spec.failure_vars == ["p99_latency_ms", "error_rate_pct"]
    assert len(spec.column_ids) == 15


def test_minimal_loads_and_helpers():
    spec = _load(MINIMAL)
    assert spec.var("knob").range == 10
    with pytest.raises(KeyError):
        spec.var("nope")
    assert spec.is_source_only("load") and spec.is_source_only("restart") and not spec.is_source_only("temp")


@pytest.mark.parametrize(
    "changes, fragment",
    [
        ({"variables__1__bounds": _DEL}, "has no bounds"),
        ({"variables__1__cost_per_unit": _DEL}, "has no cost_per_unit"),
        ({"variables__1__bounds": [5, 5]}, "min must be smaller"),
        ({"variables__2__bounds": [0, 1]}, "Only controllable variables take bounds"),
        ({"variables__2__id": "load"}, "duplicate ids"),
        ({"events__0__id": "knob"}, "duplicate ids"),
        ({"failure__any_of__0__var": "ghost"}, "unknown variable 'ghost'"),
        ({"variables__0__id": "Bad-Id"}, "not a valid id"),
        ({"time_step": "fortnight"}, "not understood"),
        ({"rules": {"max_lag": 0}}, "between 1 and 30"),
        ({"rules": {"max_lag": 31}}, "between 1 and 30"),
        ({"rules": {"forbidden_edges": [{"source": "x", "target": "temp"}]}}, "unknown id 'x'"),
        ({"variables__1__role": "measured", "variables__1__bounds": _DEL, "variables__1__cost_per_unit": _DEL},
         "no controllable variables"),
        ({"unexpected": 1}, "Extra inputs"),
    ],
)
def test_invalid_specs_have_field_level_messages(changes, fragment):
    with pytest.raises(SpecError) as exc:
        _load(_mut(**changes))
    assert fragment in str(exc.value)


def test_bad_yaml_and_missing_file():
    with pytest.raises(SpecError, match="not valid YAML"):
        load_spec("a: [1, 2\nb: 3")
    with pytest.raises(SpecError, match="not found"):
        load_spec("does_not_exist.yaml")


def test_condition_holds_vectorised():
    spec = _load(MINIMAL)
    c = spec.failure.any_of[0]
    assert list(c.holds(np.array([4, 6]))) == [False, True]


def test_link_assumptions_respect_rules():
    d = _mut(rules={"forbidden_edges": [{"source": "temp", "target": "knob"}], "max_lag": 2})
    spec = _load(d)
    names = spec.column_ids  # load, knob, temp, restart
    la = spec.link_assumptions(names)
    i = {n: k for k, n in enumerate(names)}
    # exogenous and events have no parents except own lags
    # (contemporaneous mirror entries must all read '<?-', i.e. "this node may cause the other")
    entries = la[i["restart"]]
    assert {k for k in entries if k[1] < 0} == {(i["restart"], -1), (i["restart"], -2)}
    assert all(v == "<?-" for k, v in entries.items() if k[1] == 0)
    # exogenous variables: own lags and events only, never other variables
    entries = la[i["load"]]
    assert {k for k in entries if k[1] < 0} == {(i["load"], -1), (i["load"], -2), (i["restart"], -1), (i["restart"], -2)}
    assert la[i["load"]][(i["restart"], 0)] == "-?>"
    assert all(v == "<?-" for k, v in entries.items() if k[1] == 0 and k[0] != i["restart"])
    # forbidden edge removed at all lags; contemporaneous only knob -> temp possible
    assert (i["temp"], -1) not in la[i["knob"]]
    assert la[i["temp"]][(i["knob"], 0)] == "-?>"
    assert la[i["knob"]][(i["temp"], 0)] == "<?-"
    # exogenous -> measured contemporaneous allowed one way only
    assert la[i["temp"]][(i["load"], 0)] == "-?>"


def test_link_assumptions_unknown_column():
    spec = _load(MINIMAL)
    with pytest.raises(SpecError, match="not in the spec"):
        spec.link_assumptions(["load", "mystery"])


def test_link_assumptions_run_through_pcmci():
    from tigramite import data_processing as pp
    from tigramite.independence_tests.parcorr import ParCorr
    from tigramite.pcmci import PCMCI

    spec = load_spec(SPECS / "cloud_checkout.yaml")
    names = spec.column_ids
    rng = np.random.default_rng(1)
    data = rng.normal(size=(300, len(names)))
    pcmci = PCMCI(pp.DataFrame(data, var_names=names), ParCorr(), verbosity=0)
    res = pcmci.run_pcmciplus(tau_min=0, tau_max=2, pc_alpha=0.01, link_assumptions=spec.link_assumptions(names, 2))
    g = res["graph"]
    t = names.index("traffic_rps")
    # nothing may point into traffic (exogenous) from another variable
    for i in range(len(names)):
        if i != t:
            assert not any(g[i, t, lag] == "-->" for lag in range(3))


@settings(max_examples=25, deadline=None)
@given(
    n_measured=st.integers(1, 5),
    cost=st.floats(0, 100, allow_nan=False),
    lo=st.floats(-100, 100, allow_nan=False),
    width=st.floats(0.5, 100, allow_nan=False),
    max_lag=st.integers(1, 30),
)
def test_roundtrip_property(n_measured, cost, lo, width, max_lag):
    d = {
        "id": "gen",
        "name": "Generated",
        "variables": [{"id": "k", "label": "K", "role": "controllable", "bounds": [lo, lo + width], "cost_per_unit": cost}]
        + [{"id": f"m{i}", "label": f"M{i}", "role": "measured"} for i in range(n_measured)],
        "failure": {"label": "F", "any_of": [{"var": "m0", "op": ">=", "value": 1.0}]},
        "rules": {"max_lag": max_lag},
    }
    spec = _load(d)
    again = load_spec(dump_spec(spec))
    assert again == spec
