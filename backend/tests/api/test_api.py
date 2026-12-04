"""HTTP API: contract parity, errors in the contract's shape, and the full demo flow end to end."""
import time

import pytest
from fastapi.testclient import TestClient

from causaltwin.api import main
from causaltwin.api.contract_app import build_contract_app
from causaltwin.api.settings import settings


@pytest.fixture(scope="module")
def client():
    settings.preload_demo = False
    settings.n_boot = 0
    settings.speed = 20.0
    with TestClient(main.app) as c:
        yield c


def _routes(app):
    out = set()
    for path, ops in app.openapi()["paths"].items():
        if path.startswith("/api/v1") and "_contract" not in path:
            out |= {(m.upper(), path) for m in ops}
    return out


def test_real_app_matches_contract():
    assert _routes(main.app) == _routes(build_contract_app())


def test_systems_and_scenarios(client):
    systems = client.get("/api/v1/systems").json()
    assert any(s["id"] == "cloud_checkout" and s["has_simulator"] for s in systems)
    sc = client.get("/api/v1/systems/cloud_checkout/scenarios").json()
    assert {x["id"] for x in sc} >= {"payment_slowdown_dinner", "bad_deploy", "cache_storm"}


def test_errors_use_contract_shape(client):
    r = client.get("/api/v1/systems/nope")
    assert r.status_code == 404 and r.json()["error"]["code"] == "unknown_system" and r.json()["error"]["hint"]
    r = client.post("/api/v1/systems", content="id: x\nname: X\nvariables: []\n")
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_spec"
    r = client.get("/api/v1/sessions/ses-missing/graph")
    assert r.status_code == 404
    r = client.post("/api/v1/systems/cloud_checkout/sessions", json={"scenario_id": "nope"})
    assert r.status_code == 404 and r.json()["error"]["field"] == "scenario_id"


def test_register_spec(client):
    spec = (settings.specs_dir / "cloud_checkout.yaml").read_text().replace("id: cloud_checkout", "id: my_copy")
    r = client.post("/api/v1/systems", content=spec)
    assert r.status_code == 200 and r.json() == {"id": "my_copy"}
    assert client.get("/api/v1/systems/my_copy/scenarios").json() == []


@pytest.mark.slow
def test_demo_flow_end_to_end(client):
    sid = client.post("/api/v1/systems/cloud_checkout/sessions",
                      json={"scenario_id": "payment_slowdown_dinner"}).json()["session_id"]
    deadline = time.time() + 240
    while time.time() < deadline:
        r = client.get(f"/api/v1/sessions/{sid}/graph")
        if r.status_code == 200:
            break
        assert r.status_code == 409 and r.json()["error"]["code"] in ("graph_not_ready",)
        time.sleep(2)
    g = r.json()
    assert any(e["kind"] == "correlation_only" for e in g["edges"]) and any(n["id"] == "failure" for n in g["nodes"])
    _wait_model(client, sid)
    # let the live loop pass the fault start (+10 min) and the page delay
    time.sleep(1.5)
    w = client.post(f"/api/v1/sessions/{sid}/whatif", json={"interventions": {"payment_replicas": 9}}).json()
    assert set(w["forecasts"]) >= {"p99_latency_ms"} and 0 <= w["risk_after"] <= 1
    bad = client.post(f"/api/v1/sessions/{sid}/whatif", json={"interventions": {"p99_latency_ms": 1}})
    assert bad.status_code == 422
    rec = client.get(f"/api/v1/sessions/{sid}/recommend").json()
    assert "options" in rec and "abstain" in rec
    base = client.get(f"/api/v1/sessions/{sid}/baseline").json()
    assert base["shap_ranking"] and base["naive_fix"]["changes"]
    v = client.post(f"/api/v1/sessions/{sid}/verify",
                    json={"option": "causal", "changes": {"payment_replicas": 9}}).json()
    assert v["failure_steps_after"] <= v["failure_steps_before"]
    assert client.get(f"/api/v1/sessions/{sid}/audit").json()
    assert client.post(f"/api/v1/sessions/{sid}/reset").json()["ok"]
    hist = client.get(f"/api/v1/sessions/{sid}/graph/history").json()
    assert hist and hist[0]["rev"] == 1
    ts = client.get(f"/api/v1/sessions/{sid}/truth-score").json()
    assert 0 <= ts["precision"] <= 1
    br = client.post(f"/api/v1/sessions/{sid}/break", json={"kind": "inject_fault",
                                                           "params": {"fault": "cache_flush_storm", "delay": 2}})
    assert br.json()["ok"]
    assert client.post(f"/api/v1/sessions/{sid}/break", json={"kind": "rewire", "params": {}}).status_code == 422


def _wait_model(client, sid: str, timeout: float = 300) -> None:
    """The what-if endpoint answers 409 until the structural model is fitted; fail loudly instead of hanging."""
    deadline = time.time() + timeout
    while client.post(f"/api/v1/sessions/{sid}/whatif", json={"interventions": {}}).status_code == 409:
        assert time.time() < deadline, "model never became ready"
        time.sleep(1)


def _wait_graph(client, sid: str, timeout: float = 240) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        r = client.get(f"/api/v1/sessions/{sid}/graph")
        if r.status_code == 200:
            return r.json()
        assert r.status_code == 409
        time.sleep(1)
    raise AssertionError("graph never became ready")


def test_playground_rejects_bad_sizes(client):
    r = client.post("/api/v1/playground", json={"n_vars": 99})
    assert r.status_code == 422


@pytest.mark.slow
def test_playground_invents_a_system_and_runs_the_loop(client):
    """A system nobody designed: same seed gives the same system; the engine finds its graph and acts on it."""
    a = client.post("/api/v1/playground", json={"seed": 2024, "n_vars": 7}).json()
    assert a["system_id"] == "random_2024" and a["n_variables"] == 7
    spec = client.get(f"/api/v1/systems/{a['system_id']}").json()
    assert any(v["role"] == "controllable" for v in spec["variables"])
    assert any(s["id"] == "random_2024" and s["has_simulator"] for s in client.get("/api/v1/systems").json())
    g = _wait_graph(client, a["session_id"])
    assert any(e["kind"] == "causal" for e in g["edges"])
    ts = client.get(f"/api/v1/sessions/{a['session_id']}/truth-score").json()
    assert ts["n_true"] > 0 and 0 <= ts["ancestral_precision"] <= 1 and isinstance(ts["missed"], list)
    _wait_model(client, a['session_id'])
    rec = client.get(f"/api/v1/sessions/{a['session_id']}/recommend").json()
    assert "options" in rec and "abstain" in rec
    b = client.post("/api/v1/playground", json={"seed": 2024, "n_vars": 7}).json()
    assert client.get(f"/api/v1/systems/{b['system_id']}").json() == spec


def _factory_csv(rows: int = 4000, sep: str = ",", time_name: str = "time", messy: bool = False) -> bytes:
    from causaltwin.sim.domains import factory_cell
    sim, _, _ = factory_cell.build_scenario("pump_failure_afternoon", seed=3)
    sim.run_until(rows)
    df = sim.history(0, rows)
    if messy:   # what real exports look like: a sensor dropout written as text, a duplicated row
        df = df.astype(object)
        df.iloc[[10, 500, 1500], df.columns.get_loc("spindle_temp_c")] = "N/A"
        df = df.iloc[list(range(len(df))) + [42]]
    df.index.name = time_name
    return df.reset_index().to_csv(sep=sep, index=False).encode()


def test_upload_rejects_empty_and_unreadable_files(client):
    r = client.post("/api/v1/systems/factory_cell/data", files={"file": ("x.csv", b"", "text/csv")})
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_csv"
    bad = b"time,spindle_speed_rpm\nnot-a-time,1\nalso-not,2\n" * 10
    r = client.post("/api/v1/systems/factory_cell/data", files={"file": ("x.csv", bad, "text/csv")})
    assert r.status_code == 422 and r.json()["error"]["field"] == "time"


def test_upload_names_missing_columns(client):
    csv = b"time,spindle_speed_rpm\n" + b"".join(f"2026-01-01 00:{i // 60:02d}:{i % 60:02d},1\n".encode() for i in range(600))
    r = client.post("/api/v1/systems/factory_cell/data", files={"file": ("x.csv", csv, "text/csv")})
    assert r.status_code == 422 and "missing spec variables" in r.json()["error"]["message"]


@pytest.mark.slow
def test_bring_your_own_csv_semicolons_and_any_time_name(client):
    """T22 acceptance: a history exported from the factory simulator, uploaded as a CSV, gives a graph and a fix."""
    r = client.post("/api/v1/systems/factory_cell/data",
                    files={"file": ("factory.csv", _factory_csv(sep=";", time_name="Timestamp", messy=True), "text/csv")})
    assert r.status_code == 200, r.text
    up = r.json()
    assert up["rows"] == 4000 and "spindle_temp_c" in up["columns"]
    g = _wait_graph(client, up["session_id"])
    assert any(e["kind"] == "causal" for e in g["edges"])
    _wait_model(client, up["session_id"])
    rec = client.get(f"/api/v1/sessions/{up['session_id']}/recommend").json()
    assert "options" in rec and "abstain" in rec
    lever = next(o for o in rec["options"][0]["changes"]) if rec["options"] else "coolant_flow_lpm"
    w = client.post(f"/api/v1/sessions/{up['session_id']}/whatif", json={"interventions": {lever: 20}})
    assert w.status_code == 200 and 0 <= w.json()["risk_after"] <= 1
    backlog = main.SESSIONS[up["session_id"]].data_backlog()
    assert backlog[-1][0] == "risk" and sum(e == "tick" for e, _ in backlog) == 360
    # no simulator behind uploaded data: verifying a fix needs a controlled test, and the API says so
    v = client.post(f"/api/v1/sessions/{up['session_id']}/verify", json={"option": "causal", "changes": {}})
    assert v.status_code == 409


def test_break_it_lists_faults_and_validates_names(client):
    sid = client.post("/api/v1/playground", json={"seed": 77, "n_vars": 6}).json()["session_id"]
    faults = client.get(f"/api/v1/sessions/{sid}/faults").json()
    assert faults[0] == {"id": "shock", "label": "A hidden shock hits the system", "kind": "inject_fault"}
    assert [f["kind"] for f in faults[1:]] == ["rewire"]
    r = client.post(f"/api/v1/sessions/{sid}/break", json={"kind": "rewire", "params": {"rewire": "nope"}})
    assert r.status_code == 422 and r.json()["error"]["field"] == "params.rewire"
    r = client.post(f"/api/v1/sessions/{sid}/break", json={"kind": "inject_fault", "params": {"fault": "meteor"}})
    assert r.status_code == 422 and r.json()["error"]["field"] == "params.fault"
    ok = client.post(f"/api/v1/sessions/{sid}/break", json={"kind": "inject_fault", "params": {"fault": "shock"}})
    assert ok.status_code == 200 and ok.json()["message"].startswith("A hidden shock")


@pytest.mark.slow
def test_graph_is_usable_before_re_tests_and_re_tested_after(client):
    """The first revision arrives without waiting for the bootstrap; a second one carries the re-test counts."""
    old = settings.n_boot
    settings.n_boot = 2
    try:
        sid = client.post("/api/v1/playground", json={"seed": 515, "n_vars": 6}).json()["session_id"]
        _wait_graph(client, sid)
        first = client.get(f"/api/v1/sessions/{sid}/graph/history").json()[0]
        assert first["rev"] == 1 and first["trigger"] == "initial history"   # shown before any re-test
        deadline = time.time() + 300
        while time.time() < deadline:
            hist = client.get(f"/api/v1/sessions/{sid}/graph/history").json()
            if len(hist) >= 2:
                break
            time.sleep(2)
        g = client.get(f"/api/v1/sessions/{sid}/graph").json()
        assert g["rev"] >= 2 and any(e["n_boot"] == 2 for e in g["edges"])
        assert g["trigger"].startswith("re-tested")
    finally:
        settings.n_boot = old


@pytest.mark.slow
def test_rewire_is_noticed_as_a_new_link_and_undone_by_reset(client):
    """Change how an invented system works; the twin redraws its graph with the true new link, marked recent."""
    sid = client.post("/api/v1/playground", json={"seed": 1003, "n_vars": 8}).json()["session_id"]
    first = _wait_graph(client, sid)
    rw = next(f for f in client.get(f"/api/v1/sessions/{sid}/faults").json() if f["kind"] == "rewire")
    ok = client.post(f"/api/v1/sessions/{sid}/break", json={"kind": "rewire", "params": {"rewire": rw["id"]}})
    assert ok.status_code == 200
    again = client.post(f"/api/v1/sessions/{sid}/break", json={"kind": "rewire", "params": {"rewire": rw["id"]}})
    assert again.status_code == 409
    deadline, g = time.time() + 600, first
    while time.time() < deadline:
        g = client.get(f"/api/v1/sessions/{sid}/graph").json()
        if any(e["origin"] == "recent" for e in g["edges"]):
            break
        time.sleep(3)
    recent = [e for e in g["edges"] if e["origin"] == "recent"]
    from causaltwin.api.main import SESSIONS
    truth = SESSIONS[sid].sim.rewire_link
    assert [(e["source"], e["target"]) for e in recent][:1] == [(truth.source, truth.target)]
    assert recent[0]["id"] in g["added"] and g["change_note"].startswith("New link:")
    assert client.post(f"/api/v1/sessions/{sid}/reset").status_code == 200
    after = client.get(f"/api/v1/sessions/{sid}/graph").json()
    assert not any(e["origin"] == "recent" for e in after["edges"]) and after["trigger"] == "scenario reset"
