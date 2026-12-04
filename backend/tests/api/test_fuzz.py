"""Hostile input: every body-taking route gets malformed, extreme and nonsense values. None may answer 500.

A 4xx in the contract's error shape is the right answer to garbage; a 500 is a bug. The cases are generated from a
fixed seed so a failure is reproducible.
"""
import json
import math
import random

import pytest
from fastapi.testclient import TestClient

from causaltwin.api import main
from causaltwin.api.settings import settings

WEIRD = [None, "", "x" * 5000, -1, 0, 1e308, -1e308, 10**30, True, [], {}, [1, 2], {"a": 1}, "NaN", "Infinity",
         "-Infinity", "1e999", "../../etc/passwd", "<script>", "\u0000", "ü😀", 3.5, -0.0]


@pytest.fixture(scope="module")
def client():
    settings.preload_demo = False
    settings.n_boot = 0
    settings.speed = 20.0
    with TestClient(main.app) as c:
        yield c


def _ok(r):
    assert r.status_code < 500, f"{r.request.method} {r.request.url} -> {r.status_code}: {r.text[:300]}"
    if r.status_code >= 400:
        body = r.json()
        assert "error" in body and "code" in body["error"] and "message" in body["error"], body


def _bodies(rng: random.Random, keys: list[str], n: int = 25):
    for _ in range(n):
        yield {k: rng.choice(WEIRD) for k in keys if rng.random() < 0.8}
    yield {}
    yield []
    yield "not json"


def test_fuzz_session_routes(client):
    rng = random.Random(7)
    sid = client.post("/api/v1/playground", json={"seed": 77, "n_vars": 6}).json()["session_id"]
    for body in _bodies(rng, ["interventions", "horizon_steps"]):
        _ok(client.post(f"/api/v1/sessions/{sid}/whatif", content=json.dumps(body)))
    for body in _bodies(rng, ["option", "changes"]):
        _ok(client.post(f"/api/v1/sessions/{sid}/verify", content=json.dumps(body)))
    for body in _bodies(rng, ["kind", "params"]):
        _ok(client.post(f"/api/v1/sessions/{sid}/break", content=json.dumps(body)))
    for kind in ("inject_fault", "rewire"):
        for v in WEIRD:
            _ok(client.post(f"/api/v1/sessions/{sid}/break", json={"kind": kind, "params": {"fault": v, "rewire": v,
                                                                                            "duration": v, "delay": v}}))
    for body in _bodies(rng, ["tau_max", "alpha", "n_boot"]):
        _ok(client.post(f"/api/v1/sessions/{sid}/discover", content=json.dumps(body)))
    # well-formed shape, hostile values
    for v in WEIRD:
        if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
            _ok(client.post(f"/api/v1/sessions/{sid}/whatif", json={"interventions": {"x3": v}, "horizon_steps": 15}))
        _ok(client.post(f"/api/v1/sessions/{sid}/whatif", content=json.dumps({"interventions": {str(v): 1.0}})))
        _ok(client.get(f"/api/v1/sessions/{sid}/recommend", params={"target_risk": str(v)}))
    for q in ("-1", "2", "nan", "abc", "1e-300"):
        _ok(client.get(f"/api/v1/sessions/{sid}/recommend", params={"target_risk": q}))
    _ok(client.get("/api/v1/sessions/%2e%2e/graph"))
    _ok(client.get(f"/api/v1/sessions/{'z' * 3000}/graph"))


def test_fuzz_system_and_data_routes(client):
    rng = random.Random(11)
    for body in ("", "{", "- - -", "id: 1\nname: 2", "variables: x", json.dumps({"id": "a" * 500}), "\u0000" * 10,
                 yaml_bomb()):
        _ok(client.post("/api/v1/systems", content=body))
    for body in _bodies(rng, ["seed", "n_vars"]):
        _ok(client.post("/api/v1/playground", content=json.dumps(body)))
    for body in _bodies(rng, ["scenario_id", "seed"]):
        _ok(client.post("/api/v1/systems/cloud_checkout/sessions", content=json.dumps(body)))
    for body in _bodies(rng, ["n_faults", "seed"], n=10):
        _ok(client.post("/api/v1/systems/cloud_checkout/scoreboard", content=json.dumps(body)))
    spec = (settings.specs_dir / "cloud_checkout.yaml").read_text().replace("id: cloud_checkout", "id: fuzz_copy")
    assert client.post("/api/v1/systems", content=spec).status_code == 200
    for csv in ("", "a,b\n", "\n\n\n", "x" * 100000, "time,p99_latency_ms\n1,2\n", "\u0000,\u0000\n1,2",
                "p99_latency_ms\n" + "nan\n" * 50, "p99_latency_ms;traffic_rps\n1;2\n3;4\n"):
        _ok(client.post("/api/v1/systems/fuzz_copy/data", files={"file": ("h.csv", csv.encode(), "text/csv")}))
    _ok(client.post("/api/v1/systems/fuzz_copy/data", files={"file": ("h.bin", bytes(range(256)) * 50, "x/y")}))


def yaml_bomb() -> str:
    """A billion-laughs style YAML: must be rejected or handled, never expanded into memory."""
    lines = ['a: &a ["lol","lol","lol","lol","lol","lol","lol","lol","lol"]']
    prev = "a"
    for k in "bcdefghi":
        lines.append(f"{k}: &{k} [{','.join(['*' + prev] * 9)}]")
        prev = k
    return "\n".join(lines) + "\n"
