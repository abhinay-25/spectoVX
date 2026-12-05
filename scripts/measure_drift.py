"""Does the twin notice when a system starts working differently, and does it cry wolf when nothing changed?

For each system: learn the graph and equations on history, then run 6 more hours either unchanged (control) or
with one new cause-and-effect link switched on at the start (rewired), and ask engine.drift.new_links.
A rewired run counts as detected when the true new link is reported (right cause, right effect); every other
reported link is a false alarm. Random systems are invented per seed, so nothing here was tuned on them.

Writes docs/results/drift.json.  Run: cd backend && uv run python ../scripts/measure_drift.py [--n 30]
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from causaltwin.engine.discovery import discover
from causaltwin.engine.drift import WINDOW, new_links
from causaltwin.engine.ingest import prepare, prepare_like
from causaltwin.engine.scm import StructuralModel

OUT = Path(__file__).resolve().parents[1] / "docs" / "results" / "drift.json"


def run(sim, start: int, rewire: str | None) -> dict:
    sim.run_until(start)
    spec = sim.spec
    prep = prepare(spec, sim.history())
    model = StructuralModel(spec, prep, discover(spec, prep=prep)).fit()
    if rewire:
        sim.rewire(rewire)
    sim.step(WINDOW)
    found = new_links(model, prepare_like(prep, sim.history()))
    truth = sim.rewires_available()[rewire][1] if rewire else None
    hit = [lk for lk in found if truth and (lk.source, lk.target) == (truth.source, truth.target)]
    # a reported link that is a real link of the system the graph had missed is not a false alarm
    real = {(e.source, e.target) for e in sim.truth().edges}
    missed = [lk for lk in found if lk not in hit and (lk.source, lk.target) in real]
    return {"system": spec.id, "rewired": bool(rewire), "detected": bool(hit),
            "missed_real_links": len(missed), "false_alarms": len(found) - len(hit) - len(missed),
            "found": [f"{lk.source}->{lk.target} lag {lk.lag} r={lk.r}" for lk in found],
            "true": f"{truth.source}->{truth.target}" if truth else None}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=30, help="random systems")
    args = ap.parse_args()
    from causaltwin.sim.domains import cloud_checkout, factory_cell
    from causaltwin.sim.domains.random_system import random_system
    t0 = time.time()
    rows = []
    for rewire in (None, "x"):
        for seed in range(args.n):
            sim, _, fault_start = random_system(1000 + seed)
            if not sim.rewires_available():
                continue
            # learn on history only; the window after it holds the system's next incident, as in real life
            rows.append(run(sim, fault_start - 10, "new_link" if rewire else None))
        for seed in (1, 2, 3):   # the cloud demo's rewire, on three histories
            sim, sc, _ = cloud_checkout.build_scenario("payment_slowdown_dinner", seed=seed)
            rows.append(run(sim, sc.history_steps, "payment_on_web_hosts" if rewire else None))
        if rewire is None:       # the factory has no rewire (see docs/DECISIONS.md); its control runs still count
            for seed in (1, 2, 3):
                sim, sc, _ = factory_cell.build_scenario("pump_failure_afternoon", seed=seed)
                rows.append(run(sim, sc.history_steps, None))
        print(f"{'rewired' if rewire else 'control'} done in {time.time() - t0:.0f}s", flush=True)

    def summary(sel):
        rw = [r for r in sel if r["rewired"]]
        ct = [r for r in sel if not r["rewired"]]
        return {"rewired_runs": len(rw), "detected": sum(r["detected"] for r in rw),
                "control_runs": len(ct), "control_runs_with_false_alarm": sum(r["false_alarms"] > 0 for r in ct),
                "false_alarms_total": sum(r["false_alarms"] for r in sel),
                "real_links_the_graph_had_missed": sum(r["missed_real_links"] for r in sel)}
    out = {"window_steps": WINDOW, "random": summary([r for r in rows if r["system"].startswith("random")]),
           "domains": summary([r for r in rows if not r["system"].startswith("random")]),
           "runs": rows, "runtime_s": round(time.time() - t0, 1)}
    OUT.write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps({k: out[k] for k in ("random", "domains")}, indent=2))


if __name__ == "__main__":
    main()
