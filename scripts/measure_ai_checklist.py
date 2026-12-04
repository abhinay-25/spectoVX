"""Measure the numbers the submission's AI checklist asks for, on this machine.

Three demo scenarios, each run several times (median reported): data in, graph (cold, and from the disk cache),
equations, recommendation (with its refutation checks), ML baseline, verify in the simulator. Also peak memory,
hardware and token use. Run on an otherwise idle machine; timings are wall-clock.

Run: cd backend && uv run python ../scripts/measure_ai_checklist.py --runs 5   (writes docs/results/ai-checklist.json)
"""
import argparse
import json
import os
import platform
import resource
import statistics
import tempfile
import time
from pathlib import Path

from causaltwin.api import session as sess
from causaltwin.api.settings import settings
from causaltwin.engine.baseline import fit_baseline
from causaltwin.engine.confidence import bootstrap_stability
from causaltwin.engine.discovery import discover
from causaltwin.engine.ingest import prepare
from causaltwin.engine.recommend import Recommender
from causaltwin.engine.scm import StructuralModel
from causaltwin.evaluate.verify import outcome
from causaltwin.sim.domains import cloud_checkout

OUT = Path(__file__).resolve().parents[1] / "docs" / "results" / "ai-checklist.json"
SCENARIOS = ("payment_slowdown_dinner", "bad_deploy", "cache_storm")


def _ram_gb() -> float | None:
    try:
        with open("/proc/meminfo") as f:
            return round(int(f.readline().split()[1]) / 1024 / 1024, 1)
    except OSError:
        return None


def one(scenario: str) -> dict:
    sim, _, fs = cloud_checkout.build_scenario(scenario)
    sim.run_until(fs + 12)
    t: dict[str, float] = {}
    s = time.perf_counter(); prep = prepare(sim.spec, sim.history()); t["prepare_s"] = time.perf_counter() - s
    s = time.perf_counter(); g = discover(sim.spec, prep=prep); t["graph_cold_s"] = time.perf_counter() - s
    with tempfile.TemporaryDirectory() as d:   # the disk cache the API uses: store once, then time a load
        settings.cache_dir = Path(d)
        sess.cached_discovery(sim.spec, prep, 0)
        s = time.perf_counter(); sess.cached_discovery(sim.spec, prep, 0); t["graph_cached_s"] = time.perf_counter() - s
    s = time.perf_counter(); m = StructuralModel(sim.spec, prep, g).fit(); t["equations_s"] = time.perf_counter() - s
    s = time.perf_counter(); ens = [m.bootstrap_copy(k) for k in range(3)]; t["ensemble_s"] = time.perf_counter() - s
    s = time.perf_counter(); rec = Recommender(m, g, ensemble=ens).recommend(0.2); t["recommend_s"] = time.perf_counter() - s
    s = time.perf_counter(); fit_baseline(sim.spec, prep); t["ml_baseline_s"] = time.perf_counter() - s
    ch = {k: v[1] for k, v in rec.options[0].changes.items()} if rec.options else {}
    s = time.perf_counter(); o = outcome(sim, sim.t, ch); t["verify_s"] = time.perf_counter() - s
    t["end_to_end_cold_s"] = sum(t[k] for k in ("prepare_s", "graph_cold_s", "equations_s", "ensemble_s", "recommend_s"))
    t["end_to_end_cached_s"] = t["end_to_end_cold_s"] - t["graph_cold_s"] + t["graph_cached_s"]
    return {"seconds": t, "fix": {k: list(v) for k, v in (rec.options[0].changes.items() if rec.options else [])},
            "failing_minutes": [o.failing_minutes_no_action, o.failing_minutes_with_fix]}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--runs", type=int, default=5)
    args = ap.parse_args()
    scen = {}
    for name in SCENARIOS:
        runs = [one(name) for _ in range(args.runs)]
        keys = runs[0]["seconds"]
        scen[name] = {"median_seconds": {k: round(statistics.median(r["seconds"][k] for r in runs), 2) for k in keys},
                      "fix": runs[0]["fix"], "failing_minutes_no_action_vs_fix": runs[0]["failing_minutes"],
                      "identical_fix_every_run": all(r["fix"] == runs[0]["fix"] for r in runs)}
    s0, _, f0 = cloud_checkout.build_scenario(SCENARIOS[0])
    s0.run_until(f0)
    p0 = prepare(s0.spec, s0.history())
    g0 = discover(s0.spec, prep=p0)
    s = time.perf_counter(); bootstrap_stability(s0.spec, p0, g0, n_boot=10, cache_dir=None); boot = time.perf_counter() - s
    res = {
        "runs_per_scenario": args.runs, "scenarios": scen,
        "history_rows": len(p0.raw), "variables_and_events": len(s0.spec.variables) + len(s0.spec.events),
        "retests_10_s": round(boot, 1),
        "peak_memory_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024),
        "machine": {"cpu": platform.processor() or platform.machine(), "logical_cpus": os.cpu_count(),
                    "ram_gb": _ram_gb(), "os": platform.system(), "python": platform.python_version(), "gpu": "none used"},
        "llm_tokens": 0,
    }
    OUT.write_text(json.dumps(res, indent=2) + "\n")
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
