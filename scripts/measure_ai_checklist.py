"""Measure the numbers the submission's AI checklist asks for, on this machine, for the demo scenario.

Run: cd backend && uv run python ../scripts/measure_ai_checklist.py   (writes docs/results/ai-checklist.json)
"""
import json
import os
import platform
import resource
import time
from pathlib import Path

from causaltwin.engine.baseline import fit_baseline
from causaltwin.engine.confidence import bootstrap_stability
from causaltwin.engine.discovery import discover
from causaltwin.engine.ingest import prepare
from causaltwin.engine.recommend import Recommender
from causaltwin.engine.scm import StructuralModel
from causaltwin.evaluate.verify import outcome
from causaltwin.sim.domains import cloud_checkout

OUT = Path(__file__).resolve().parents[1] / "docs" / "results" / "ai-checklist.json"


def main() -> None:
    sim, _, fs = cloud_checkout.build_scenario("payment_slowdown_dinner")
    sim.run_until(fs + 12)
    t = {}
    s = time.perf_counter(); prep = prepare(sim.spec, sim.history()); t["prepare_s"] = time.perf_counter() - s
    s = time.perf_counter(); g = discover(sim.spec, prep=prep); t["discovery_s"] = time.perf_counter() - s
    s = time.perf_counter(); bootstrap_stability(sim.spec, prep, g, n_boot=10, cache_dir=None); t["retests_10_s"] = time.perf_counter() - s
    s = time.perf_counter(); m = StructuralModel(sim.spec, prep, g).fit(); t["model_fit_s"] = time.perf_counter() - s
    s = time.perf_counter(); ens = [m.bootstrap_copy(k) for k in range(3)]; t["ensemble_s"] = time.perf_counter() - s
    s = time.perf_counter(); rec = Recommender(m, g, ensemble=ens).recommend(0.2); t["recommend_s"] = time.perf_counter() - s
    s = time.perf_counter(); fit_baseline(sim.spec, prep); t["ml_baseline_s"] = time.perf_counter() - s
    ch = {k: v[1] for k, v in rec.options[0].changes.items()}
    s = time.perf_counter(); o = outcome(sim, sim.t, ch); t["verify_in_simulator_s"] = time.perf_counter() - s
    res = {
        "scenario": "cloud_checkout / payment_slowdown_dinner",
        "history_rows": len(prep.raw), "variables": len(sim.spec.variables) + len(sim.spec.events),
        "seconds": {k: round(v, 2) for k, v in t.items()},
        "time_to_first_recommendation_s": round(t["prepare_s"] + t["discovery_s"] + t["model_fit_s"] + t["ensemble_s"] + t["recommend_s"], 1),
        "peak_memory_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 0),
        "machine": {"cpu": platform.processor() or platform.machine(), "logical_cpus": os.cpu_count(), "os": platform.system(),
                    "python": platform.python_version(), "gpu": "none used"},
        "llm_tokens": 0,
        "fix": {k: list(v) for k, v in rec.options[0].changes.items()}, "verified_failing_minutes": [o.failing_minutes_no_action, o.failing_minutes_with_fix],
    }
    OUT.write_text(json.dumps(res, indent=2) + "\n")
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
