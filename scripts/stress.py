"""Stress the live API the way a busy judging day would: a big upload, several users at once, a long run.

Starts its own API server (uvicorn, one process, as deployed), then:
  upload      a 20,000-row x 40-column CSV through POST /systems + /systems/{id}/data; time to the first graph,
              peak server memory
  concurrent  as many sessions as the server allows, each asking what-ifs and a recommendation at the same
              time; latencies; then one session more than the limit (the oldest is evicted: its next request
              must get a clean 404 in the contract's shape)
  soak        one live session run at high speed for SOAK_S seconds; server memory sampled throughout

Writes docs/results/stress.json.  Run: cd backend && uv run python ../scripts/stress.py [--soak 300]
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "results" / "stress.json"
PORT = 8765
BASE = f"http://127.0.0.1:{PORT}/api/v1"


def rss_mb(pid: int) -> tuple[float, float]:
    """Current and peak resident memory of a process (Linux /proc), in MB."""
    cur = peak = 0.0
    for line in Path(f"/proc/{pid}/status").read_text().splitlines():
        if line.startswith("VmRSS:"):
            cur = int(line.split()[1]) / 1024
        elif line.startswith("VmHWM:"):
            peak = int(line.split()[1]) / 1024
    return round(cur, 1), round(peak, 1)


def start_server(env: dict) -> subprocess.Popen:
    p = subprocess.Popen([sys.executable, "-m", "uvicorn", "causaltwin.api.main:app", "--port", str(PORT),
                          "--log-level", "warning"], cwd=ROOT / "backend", env={**os.environ, **env})
    for _ in range(240):
        try:
            if httpx.get(f"http://127.0.0.1:{PORT}/healthz", timeout=2).status_code == 200:
                return p
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    p.kill()
    raise RuntimeError("server did not start")


def wait_graph(c: httpx.Client, sid: str, limit: float = 1800) -> float:
    t0 = time.time()
    while time.time() - t0 < limit:
        if c.get(f"{BASE}/sessions/{sid}/graph").status_code == 200:
            return round(time.time() - t0, 1)
        time.sleep(1)
    raise TimeoutError(sid)


def big_csv(rows: int = 20_000, cols: int = 40, seed: int = 0) -> tuple[str, dict]:
    """A plausible plant: 3 settings, a load, a chain of measured signals, gaps and a failure metric."""
    rng = np.random.default_rng(seed)
    n_meas = cols - 4
    data = {"load": 50 + 10 * np.sin(np.arange(rows) * 2 * np.pi / 1440) + rng.normal(0, 2, rows).cumsum() * 0.05}
    for k in range(3):
        s = np.full(rows, 10.0 * (k + 1))
        for t in range(1, rows):
            s[t] = s[t - 1] if rng.random() > 1 / 200 else float(rng.integers(5, 40))
        data[f"setting_{k}"] = s
    prev = [data["load"], data["setting_0"], data["setting_1"], data["setting_2"]]
    for j in range(n_meas):
        parents = rng.choice(len(prev), size=min(2, len(prev)), replace=False)
        x = np.zeros(rows)
        for t in range(2, rows):
            x[t] = 0.6 * x[t - 1] + sum(0.3 * (prev[p][t - 1] - prev[p].mean()) / (prev[p].std() + 1e-9)
                                        for p in parents) + rng.normal(0, 1)
        prev.append(x)
        data[f"signal_{j:02d}"] = x
    df = pd.DataFrame(data)
    df.insert(0, "time", pd.date_range("2026-01-01", periods=rows, freq="1min").astype(str))
    df.loc[rng.random(rows) < 0.01, "signal_05"] = np.nan
    fail = f"signal_{n_meas - 1:02d}"
    thr = float(np.nanquantile(df[fail], 0.99))
    spec = {"id": "stress_plant", "name": "Stress plant", "time_step": "1min",
            "variables": [{"id": "load", "label": "Load", "role": "exogenous"}]
            + [{"id": f"setting_{k}", "label": f"Setting {k}", "role": "controllable", "bounds": [5, 40],
                "cost_per_unit": 1.0} for k in range(3)]
            + [{"id": f"signal_{j:02d}", "label": f"Signal {j}", "role": "measured"} for j in range(n_meas)],
            "failure": {"label": "Too high", "any_of": [{"var": fail, "op": ">", "value": round(thr, 4)}]},
            "rules": {"max_lag": 3}}
    return df.to_csv(index=False), spec


def upload(c: httpx.Client, pid: int) -> dict:
    csv, spec = big_csv()
    t0 = time.time()
    assert c.post(f"{BASE}/systems", json=spec).status_code == 200
    r = c.post(f"{BASE}/systems/stress_plant/data", files={"file": ("plant.csv", csv.encode(), "text/csv")},
               timeout=600)
    r.raise_for_status()
    sid = r.json()["session_id"]
    t_graph = wait_graph(c, sid)
    rec = c.get(f"{BASE}/sessions/{sid}/recommend", timeout=900)
    return {"rows": 20_000, "columns": 40, "csv_mb": round(len(csv) / 1e6, 1),
            "seconds_to_first_graph": round(time.time() - t0, 1), "graph_wait_s": t_graph,
            "recommend_status": rec.status_code, "server_rss_mb": rss_mb(pid)}


def concurrent(c: httpx.Client, pid: int, n: int) -> dict:
    sids, systems = [], {}
    for k in range(n):
        r = c.post(f"{BASE}/playground", json={"seed": 300 + k, "n_vars": 8}, timeout=600)
        r.raise_for_status()
        sids.append(r.json()["session_id"])
        systems[sids[-1]] = r.json()["system_id"]
    for sid in sids:
        wait_graph(c, sid)
    levers = {}
    for sid in sids:
        spec = c.get(f"{BASE}/systems/{systems[sid]}").json()
        v = next(x for x in spec["variables"] if x["role"] == "controllable")
        lo, hi = v["bounds"]
        levers[sid] = (v["id"], [lo + (hi - lo) * q for q in (0.25, 0.5, 0.75)])

    def user(sid: str) -> list[float]:
        out = []
        lever, values = levers[sid]
        with httpx.Client(timeout=900) as cc:
            for v in values:
                t = time.time()
                r = cc.post(f"{BASE}/sessions/{sid}/whatif", json={"interventions": {lever: v}})
                out.append(("whatif", r.status_code, time.time() - t))
            t = time.time()
            r = cc.get(f"{BASE}/sessions/{sid}/recommend")
            out.append(("recommend", r.status_code, time.time() - t))
        return out

    t0 = time.time()
    with cf.ThreadPoolExecutor(len(sids)) as ex:
        res = [x for part in ex.map(user, sids) for x in part]
    wall = time.time() - t0
    lat = {k: [round(t, 2) for kk, _, t in res if kk == k] for k in ("whatif", "recommend")}
    codes = sorted({code for _, code, _ in res})
    extra = c.post(f"{BASE}/playground", json={"seed": 999, "n_vars": 6}, timeout=600).json()["session_id"]
    evicted = c.get(f"{BASE}/sessions/{sids[0]}/graph")
    return {"sessions": len(sids), "status_codes": codes, "wall_s": round(wall, 1),
            "whatif_s": {"p50": float(np.median(lat["whatif"])), "max": max(lat["whatif"])},
            "recommend_s": {"p50": float(np.median(lat["recommend"])), "max": max(lat["recommend"])},
            "one_more_session": {"created": bool(extra), "oldest_now": evicted.status_code,
                                 "error_code": evicted.json().get("error", {}).get("code")},
            "server_rss_mb": rss_mb(pid)}


def soak(c: httpx.Client, pid: int, seconds: int) -> dict:
    sid = c.post(f"{BASE}/systems/cloud_checkout/sessions", json={"scenario_id": "payment_slowdown_dinner"}).json()[
        "session_id"]
    wait_graph(c, sid)
    samples, t0 = [], time.time()
    with c.stream("GET", f"{BASE}/sessions/{sid}/stream", timeout=None) as s:   # someone is watching
        it = s.iter_lines()
        last = 0.0
        while time.time() - t0 < seconds:
            next(it, None)
            if time.time() - last >= 15:
                last = time.time()
                samples.append({"t": round(last - t0), "rss_mb": rss_mb(pid)[0]})
    hist = c.get(f"{BASE}/sessions/{sid}/graph/history").json()
    rss = [x["rss_mb"] for x in samples]
    return {"seconds": seconds, "graph_revisions": len(hist), "rss_first_mb": rss[0], "rss_last_mb": rss[-1],
            "rss_max_mb": max(rss), "samples": samples, "server_rss_mb": rss_mb(pid)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--soak", type=int, default=300)
    ap.add_argument("--only", choices=["upload", "concurrent", "soak"])
    args = ap.parse_args()
    out = json.loads(OUT.read_text()) if OUT.exists() else {}
    env = {"CAUSALTWIN_PRELOAD_DEMO": "false", "CAUSALTWIN_N_BOOT": "0"}
    for part in ("upload", "concurrent", "soak"):
        if args.only and part != args.only:
            continue
        p = start_server({**env, **({"CAUSALTWIN_SPEED": "30", "CAUSALTWIN_REDISCOVER_EVERY": "240"}
                                    if part == "soak" else {})})
        try:
            with httpx.Client(timeout=600) as c:
                t = time.time()
                out[part] = (upload(c, p.pid) if part == "upload" else
                             concurrent(c, p.pid, 4) if part == "concurrent" else soak(c, p.pid, args.soak))
                out[part]["runtime_s"] = round(time.time() - t, 1)
                print(part, json.dumps({k: v for k, v in out[part].items() if k != "samples"}), flush=True)
        finally:
            p.terminate()
            p.wait(30)
    OUT.write_text(json.dumps(out, indent=2) + "\n")


if __name__ == "__main__":
    main()
