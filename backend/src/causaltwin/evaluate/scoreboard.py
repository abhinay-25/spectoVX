"""Impact scoreboard: many random incidents, causal engine vs the ML baseline, judged by the true simulator.

For each incident: inject a random fault at a random lunch/dinner peak, wait 8 minutes (the on-call engineer is
paged), then run each method's closed loop: recommend -> apply -> observe 4 minutes -> learn -> recommend again.
Both methods get the same two attempts. Outcomes are measured in the true simulator over the next hour.
"Correct lever" is decided empirically per incident: levers that, on their own, avoid at least half the failure.

Run: uv run python -m causaltwin.evaluate.scoreboard --n 30 --seed 1
"""
from __future__ import annotations

import argparse
import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
from joblib import Parallel, delayed

from causaltwin.engine.baseline import fit_baseline
from causaltwin.engine.confidence import bootstrap_stability
from causaltwin.engine.discovery import DiscoveredGraph, discover
from causaltwin.engine.ingest import prepare
from causaltwin.engine.learn import EdgeReliability
from causaltwin.engine.recommend import Recommender
from causaltwin.engine.scm import StructuralModel
from causaltwin.evaluate.verify import OBSERVE_MINUTES, SETTLE, effective_levers
from causaltwin.sim.base import Scenario
from causaltwin.sim.domains.cloud_checkout import (
    HISTORY_STEPS,
    N_HISTORY_FAULTS,
    CloudCheckoutSim,
    _history_faults,
)

PAGE_DELAY = 8          # minutes from fault start until the engine is asked
OBSERVE = 4             # minutes between attempts
ATTEMPTS = 2
TARGET = 0.2
PEAKS = (13 * 60, 20 * 60 + 30)


@dataclass
class IncidentResult:
    fault: str
    at_minute_of_day: int
    severity: float
    failing_no_action: int
    effective_levers: list[str]
    causal_failing: int
    causal_levers: list[str]
    causal_changes: list[dict]
    causal_abstained: bool
    causal_time_s: float
    ml_failing: int
    ml_levers: list[str]
    ml_changes: list[dict]


def _base(seed: int) -> tuple[CloudCheckoutSim, Scenario]:
    sc = Scenario("scoreboard", "Scoreboard base", "", "payment_provider_slowdown", seed=seed,
                  history_steps=HISTORY_STEPS, n_history_faults=N_HISTORY_FAULTS, start_minute_of_day=0)
    sim = CloudCheckoutSim(start_minute_of_day=0)
    sim.reset(seed)
    sim.p["operators_until"] = sc.history_steps
    sim.p["config_at"] = sc.history_steps - 240
    sim.p["config"] = (300.0, 50.0, 5.0)
    _history_faults(sim, sc)
    sim.run_until(sc.history_steps)
    return sim, sc


def _failing_after(sim, now: int) -> int:
    return int(sim.failing(now + SETTLE, now + OBSERVE_MINUTES).sum())


def _causal_loop(sim, now, graph: DiscoveredGraph) -> tuple[int, list[str], list[dict], bool, float]:
    snap = sim.snapshot()
    rel = EdgeReliability()
    levers, changes_log, abstained, t_first = [], [], False, 0.0
    for a in range(ATTEMPTS):
        t = now + a * OBSERVE
        sim.run_until(t)
        t0 = time.perf_counter()
        prep = prepare(sim.spec, sim.history(0, t))
        model = StructuralModel(sim.spec, prep, graph).fit()
        rec = Recommender(model, graph, edge_reliability=rel.as_dict()).recommend(TARGET)
        if a == 0:
            t_first = time.perf_counter() - t0
        if not rec.options:
            abstained = abstained or (a == 0 and rec.abstain)
            break
        best = rec.options[0]
        if a == 0 and rec.abstain and best.risk_after > TARGET and best.confidence < 0.3:
            abstained = True  # nothing credible to try: hand back to humans
            break
        ch = {v: to for v, (_, to) in best.changes.items()}
        sim.apply_intervention(ch, at=t)
        levers += list(ch)
        changes_log.append({"attempt": a + 1, "changes": ch, "predicted_risk": best.risk_after,
                            "abstain_flag": rec.abstain})
        sim.run_until(t + OBSERVE)
        window = sim.failing(t + SETTLE, t + OBSERVE)
        rel.update(best.path_edge_ids, best.risk_after, bool(window.any()), float(window.mean()))
    sim.run_until(now + OBSERVE_MINUTES)
    k = _failing_after(sim, now)
    sim.restore(snap)
    return k, sorted(set(levers)), changes_log, abstained, round(t_first, 2)


def _ml_loop(sim, now) -> tuple[int, list[str], list[dict]]:
    snap = sim.snapshot()
    levers, log = [], []
    for a in range(ATTEMPTS):
        t = now + a * OBSERVE
        sim.run_until(t)
        prep = prepare(sim.spec, sim.history(0, t))
        try:
            b = fit_baseline(sim.spec, prep)
        except ValueError:
            break
        f = b.naive_fix
        if f is None or f.to_value == f.from_value:
            break
        sim.apply_intervention({f.var: f.to_value}, at=t)
        levers.append(f.var)
        log.append({"attempt": a + 1, "changes": {f.var: f.to_value}, "method": f.method})
        sim.run_until(t + OBSERVE)
    sim.run_until(now + OBSERVE_MINUTES)
    k = _failing_after(sim, now)
    sim.restore(snap)
    return k, sorted(set(levers)), log


def _one_incident(seed: int, k: int, graph: DiscoveredGraph) -> IncidentResult | None:
    sim, sc = _base(seed)
    rng = np.random.default_rng(seed * 1000 + k)
    day = int(rng.integers(0, 2))
    peak = PEAKS[1] if rng.random() < 0.75 else PEAKS[0]   # most incidents that matter happen at dinner rush
    minute = int(peak + rng.normal(0, 25))
    fault_t = sc.history_steps + day * 1440 + minute
    fault = sim.FAULTS[int(rng.integers(0, len(sim.FAULTS)))]
    severity = float(rng.uniform(1.0, 1.3))
    sim.run_until(fault_t)
    sim.inject_fault(fault, at=fault_t, duration=75, severity=severity)
    now = fault_t + PAGE_DELAY
    sim.run_until(now)
    good, base_fail = effective_levers(sim, now)
    if base_fail == 0:
        return None  # this incident never hurt users: nothing to prevent
    c_fail, c_levers, c_log, c_abst, c_time = _causal_loop(sim, now, graph)
    m_fail, m_levers, m_log = _ml_loop(sim, now)
    return IncidentResult(fault, minute % 1440, round(severity, 2), base_fail, sorted(good), c_fail, c_levers, c_log,
                          c_abst, c_time, m_fail, m_levers, m_log)


def _prevented(failing: int, base: int) -> bool:
    return failing <= max(2, int(0.1 * base))


def summarise(rows: list[IncidentResult]) -> dict:
    def stats(fail_key, lever_key, abst_key=None, time_key=None):
        prevented = [_prevented(getattr(r, fail_key), r.failing_no_action) for r in rows]
        reduction = [1 - getattr(r, fail_key) / r.failing_no_action for r in rows]
        fixable = [r for r in rows if r.effective_levers]
        wrong = [bool(getattr(r, lever_key)) and not set(getattr(r, lever_key)) & set(r.effective_levers)
                 for r in fixable]
        acted = [r for r in fixable if getattr(r, lever_key)]
        out = {
            "prevented_rate": round(float(np.mean(prevented)), 3),
            "mean_failure_reduction": round(float(np.mean(reduction)), 3),
            "wrong_lever_rate": round(float(np.sum(wrong) / max(len(acted), 1)), 3),
            "acted_rate": round(len([r for r in rows if getattr(r, lever_key)]) / len(rows), 3),
        }
        if abst_key:
            out["abstain_rate"] = round(float(np.mean([getattr(r, abst_key) for r in rows])), 3)
        if time_key:
            out["mean_time_to_recommendation_s"] = round(float(np.mean([getattr(r, time_key) for r in rows])), 2)
        return out

    by_fault = {}
    for f in sorted({r.fault for r in rows}):
        rs = [r for r in rows if r.fault == f]
        by_fault[f] = {
            "n": len(rs),
            "causal_prevented": int(sum(_prevented(r.causal_failing, r.failing_no_action) for r in rs)),
            "ml_prevented": int(sum(_prevented(r.ml_failing, r.failing_no_action) for r in rs)),
            "fixable_by_a_lever": int(sum(bool(r.effective_levers) for r in rs)),
        }
    return {"n_incidents": len(rows), "causal": stats("causal_failing", "causal_levers", "causal_abstained", "causal_time_s"),
            "baseline": stats("ml_failing", "ml_levers"), "by_fault": by_fault}


def run(n: int = 30, seed: int = 1, n_boot: int = 10, n_jobs: int = -1, cache_dir: str = ".cache/discovery") -> dict:
    t0 = time.perf_counter()
    sim, _ = _base(seed)
    prep = prepare(sim.spec, sim.history())
    graph = discover(sim.spec, prep=prep)
    if n_boot:
        bootstrap_stability(sim.spec, prep, graph, n_boot=n_boot, cache_dir=cache_dir)
    t_graph = time.perf_counter() - t0
    raw = Parallel(n_jobs=n_jobs)(delayed(_one_incident)(seed, k, graph) for k in range(n))
    rows = [r for r in raw if r is not None]
    result = {
        "params": {"n_requested": n, "seed": seed, "n_boot": n_boot, "attempts": ATTEMPTS, "observe_min": OBSERVE,
                   "page_delay_min": PAGE_DELAY, "target_risk": TARGET, "harmless_skipped": n - len(rows)},
        "summary": summarise(rows),
        "incidents": [asdict(r) for r in rows],
        "runtime_s": {"graph": round(t_graph, 1), "total": round(time.perf_counter() - t0, 1)},
    }
    return result


def to_markdown(res: dict) -> str:
    s = res["summary"]
    c, b = s["causal"], s["baseline"]
    lines = [
        f"# Impact scoreboard ({s['n_incidents']} incidents that hurt users; seed {res['params']['seed']})",
        "",
        "| Metric | Causal engine | ML baseline (LightGBM + SHAP) |",
        "|---|---|---|",
        f"| Incidents prevented (≥90% of failing minutes avoided) | {c['prevented_rate']:.0%} | {b['prevented_rate']:.0%} |",
        f"| Mean share of failing minutes avoided | {c['mean_failure_reduction']:.0%} | {b['mean_failure_reduction']:.0%} |",
        f"| Wrong lever (when it acted on a fixable incident) | {c['wrong_lever_rate']:.0%} | {b['wrong_lever_rate']:.0%} |",
        f"| Acted at all | {c['acted_rate']:.0%} | {b['acted_rate']:.0%} |",
        f"| Abstained (handed back to humans) | {c.get('abstain_rate', 0):.0%} | — |",
        f"| Time to first recommendation | {c['mean_time_to_recommendation_s']} s | — |",
        "",
        "| Fault | Incidents | Fixable by one lever | Causal prevented | ML prevented |",
        "|---|---|---|---|---|",
    ]
    for f, v in s["by_fault"].items():
        lines.append(f"| {f} | {v['n']} | {v['fixable_by_a_lever']} | {v['causal_prevented']} | {v['ml_prevented']} |")
    lines += ["", (f"Runtime: {res['runtime_s']['total']} s. Command: `uv run python -m causaltwin.evaluate.scoreboard "
              f"--n {res['params']['n_requested']} --seed {res['params']['seed']}`")]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--n-boot", type=int, default=10)
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[4] / "docs" / "results")
    args = ap.parse_args()
    res = run(args.n, args.seed, args.n_boot)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "scoreboard.json").write_text(json.dumps(res, indent=2) + "\n")
    (args.out / "scoreboard.md").write_text(to_markdown(res))
    print(to_markdown(res))


if __name__ == "__main__":
    main()
