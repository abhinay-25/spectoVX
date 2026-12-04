"""Record a REAL session into fixtures/ for the web's "Recorded session" mode.

Drives the actual API (FastAPI test client) on the demo scenario: learns the graph, moves to 8 minutes into the
incident, then records the real recommendation, ML baseline, what-if, both verifications (each from the same
moment), the audit trail, and the minute-by-minute stream with the engine's own risk estimate.
Nothing here is hand-written: every number comes from the engine or the simulator.

Run: cd backend && uv run python ../scripts/record_session.py   (takes a few minutes)
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from fastapi.testclient import TestClient

from causaltwin.api import main
from causaltwin.api.settings import settings
from causaltwin.engine.ingest import prepare_like
from causaltwin.engine.scm import risk

OUT = Path(__file__).resolve().parents[1] / "fixtures"
SCENARIO = "payment_slowdown_dinner"
PAGE_DELAY = 8          # minutes into the incident when the engineer asks
BEFORE, AFTER = 100, 100


def dump(name: str, payload) -> None:
    body = {"_fixture": True, **payload} if isinstance(payload, dict) else {"_fixture": True, "items": payload}
    (OUT / name).write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")
    print("wrote", name)


def copy_results() -> None:
    """Bundle every saved result (scoreboards for all domains, generalisation) for the recorded mode."""
    from causaltwin.api.main import load_results
    res_dir = Path(__file__).resolve().parents[1] / "docs" / "results"
    dump("results.json", load_results(res_dir).model_dump(mode="json"))


def main_() -> None:
    settings.preload_demo = False
    settings.speed = 0.001          # the live loop must not move the clock while we record
    settings.n_boot = int(__import__("os").environ.get("CAUSALTWIN_N_BOOT", "50"))
    t0 = time.perf_counter()
    with TestClient(main.app) as c:
        sid = c.post("/api/v1/systems/cloud_checkout/sessions", json={"scenario_id": SCENARIO}).json()["session_id"]
        while c.get(f"/api/v1/sessions/{sid}/graph").status_code != 200:
            time.sleep(2)
        # the first graph arrives before its links are re-tested; record the re-tested revision
        while settings.n_boot and not any(e["n_boot"] for e in c.get(f"/api/v1/sessions/{sid}/graph").json()["edges"]):
            time.sleep(2)
        while c.post(f"/api/v1/sessions/{sid}/whatif", json={"interventions": {}}).status_code == 409:
            time.sleep(1)
        s = main.SESSIONS[sid]
        s.paused = True
        fs = s.fault_start
        now = fs + PAGE_DELAY
        with s.lock:
            s.sim.run_until(fs + AFTER)       # run ahead once to record the no-action future for the stream...
            future = s.sim.history(fs - BEFORE, fs + AFTER)
        s.reset()                             # ...then go back and stop at "now"
        with s.lock:
            s.sim.run_until(now)
        print(f"graph + setup {time.perf_counter() - t0:.0f}s")

        dump("spec.json", c.get("/api/v1/systems/cloud_checkout").json())
        dump("graph.json", c.get(f"/api/v1/sessions/{sid}/graph").json())
        dump("graph_history.json", c.get(f"/api/v1/sessions/{sid}/graph/history").json())
        rec = c.get(f"/api/v1/sessions/{sid}/recommend").json()
        dump("recommendation.json", rec)
        dump("baseline.json", c.get(f"/api/v1/sessions/{sid}/baseline").json())
        best = rec["options"][0]
        changes = {k: v["to"] for k, v in best["changes"].items()}
        dump("whatif.json", c.post(f"/api/v1/sessions/{sid}/whatif", json={"interventions": changes}).json())
        dump("audit.json", c.get(f"/api/v1/sessions/{sid}/audit").json())
        base = c.get(f"/api/v1/sessions/{sid}/baseline").json()
        ml_changes = {k: v["to"] for k, v in base["naive_fix"]["changes"].items()}
        dump("whatif_baseline.json", c.post(f"/api/v1/sessions/{sid}/whatif", json={"interventions": ml_changes}).json())
        dump("verify_causal.json", c.post(f"/api/v1/sessions/{sid}/verify",
                                          json={"option": "causal", "changes": changes}).json())
        c.post(f"/api/v1/sessions/{sid}/reset")
        with s.lock:
            s.sim.run_until(now)
        dump("verify_baseline.json", c.post(f"/api/v1/sessions/{sid}/verify",
                                            json={"option": "baseline", "changes": ml_changes}).json())

        # the stream: real ticks; the engine's own risk estimate every 2 minutes (equations fixed, data up to t)
        lines = []
        with s.lock:
            s.reset()
            s.sim.run_until(fs + AFTER)
            full = s.sim.history(0, fs + AFTER)
        model = s.model
        last_risk = None
        for i, (ts, row) in enumerate(future.iterrows()):
            t = fs - BEFORE + i
            evs = [e.id for e in s.spec.events if int(row[e.id]) == 1]
            vals = {v.id: round(float(row[v.id]), 3) for v in s.spec.variables}
            lines.append(json.dumps({"event": "tick", "data": {"t": t, "time": ts.isoformat(), "values": vals, "events": evs}}))
            if i % 2 == 0:
                m = model.with_data(prepare_like(s.prep, full.iloc[: t + 1]))
                last_risk = risk(m.simulate(s.spec.failure.horizon_steps, {}, 100, seed=0))
            lines.append(json.dumps({"event": "risk", "data": {"t": t, "risk": round(last_risk, 3),
                                                               "horizon_steps": s.spec.failure.horizon_steps}}))
        (OUT / "stream_sample.ndjson").write_text(json.dumps({"_fixture": True}) + "\n" + "\n".join(lines) + "\n")
        print("wrote stream_sample.ndjson")

    copy_results()
    print(f"done in {time.perf_counter() - t0:.0f}s")


if __name__ == "__main__":
    import sys
    copy_results() if "--results-only" in sys.argv else main_()
