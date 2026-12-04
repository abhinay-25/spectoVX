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
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
from joblib import Parallel, delayed

from causaltwin.engine.baseline import fit_baseline
from causaltwin.engine.confidence import bootstrap_stability
from causaltwin.engine.discovery import DiscoveredGraph, discover
from causaltwin.engine.granger import granger_fix
from causaltwin.engine.ingest import prepare
from causaltwin.engine.learn import EdgeReliability, MoveMemory
from causaltwin.engine.recommend import Recommender
from causaltwin.engine.scm import StructuralModel
from causaltwin.evaluate.verify import OBSERVE_MINUTES, SETTLE, effective_levers
from causaltwin.sim.domains import cloud_checkout, factory_cell

DOMAINS = {"cloud_checkout": cloud_checkout, "factory_cell": factory_cell}

PAGE_DELAY = 8          # minutes from fault start until the engine is asked
OBSERVE = 4             # minutes between attempts
ATTEMPTS = 2
TARGET = 0.2
CHECK_EVERY = 4         # monitoring protocol: minutes between consultations
MONITOR_MINUTES = 40    # monitoring protocol: how long after the page the method keeps being consulted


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
    causal_monitor_failing: int | None = None      # monitoring protocol (ML acts whenever asked: unchanged)
    causal_monitor_levers: list[str] = field(default_factory=list)
    causal_monitor_changes: list[dict] = field(default_factory=list)
    causal_monitor_abstained: bool = False
    granger_failing: int | None = None              # second baseline: Granger-style root cause, same 2 attempts
    granger_levers: list[str] = field(default_factory=list)
    granger_changes: list[dict] = field(default_factory=list)


def _base(seed: int, domain: str = "cloud_checkout"):
    return DOMAINS[domain].scoreboard_base(seed)


def _cost(sim, t: int, ch: dict[str, float]) -> float:
    """Cost of moving levers from their current setting (spec cost per unit, per unit of each lever's range)."""
    cur = sim.history(t - 1, t).iloc[-1]
    return round(sum(sim.spec.var(v).cost_per_unit * abs(to - float(cur[v])) / sim.spec.var(v).range
                     for v, to in ch.items()), 4)


def total_cost(log: list[dict]) -> float:
    return round(sum(x.get("cost", 0.0) for x in log), 4)


def _failing_after(sim, now: int) -> int:
    return int(sim.failing(now + SETTLE, now + OBSERVE_MINUTES).sum())


def _causal_loop(sim, now, graph: DiscoveredGraph, monitor: bool = False
                 ) -> tuple[int, list[str], list[dict], bool, float]:
    """Paged (default): asked at the page and again 4 minutes later. Monitoring: consulted every CHECK_EVERY minutes
    for MONITOR_MINUTES, and may answer "not yet" until its risk forecast crosses the target. At most ATTEMPTS
    changes either way; after each change it observes OBSERVE minutes and learns. Outcome window is the same."""
    snap = sim.snapshot()
    rel, mem = EdgeReliability(), MoveMemory()
    levers, changes_log, abstained, t_first = [], [], False, None
    t, acts = now, 0
    stop = now + (MONITOR_MINUTES if monitor else ATTEMPTS * OBSERVE)
    while acts < ATTEMPTS and t < stop:
        sim.run_until(t)
        t0 = time.perf_counter()
        prep = prepare(sim.spec, sim.history(0, t))
        model = StructuralModel(sim.spec, prep, graph).fit()
        rec = Recommender(model, graph, edge_reliability=rel.as_dict(), min_moves=mem.shortfalls).recommend(TARGET)
        if t_first is None:
            t_first = time.perf_counter() - t0
        if not rec.options:
            if rec.abstain or not monitor:
                abstained = abstained or (acts == 0 and rec.abstain)
                break
            t += CHECK_EVERY   # risk below target: keep watching
            continue
        best = rec.options[0]
        if acts == 0 and rec.abstain and best.risk_after > TARGET and best.confidence < 0.3 \
                and not rec.audit.get("incident_active"):
            abstained = True  # nothing credible to try and nothing failing yet: hand back to humans
            break             # (while failing, the best partial fix is applied as mitigation, as the UI offers)
        ch = {v: to for v, (_, to) in best.changes.items()}
        cost = _cost(sim, t, ch)
        sim.apply_intervention(ch, at=t)
        levers += list(ch)
        changes_log.append({"attempt": acts + 1, "changes": ch, "predicted_risk": best.risk_after,
                            "abstain_flag": rec.abstain, "minutes_after_page": t - now, "cost": cost})
        sim.run_until(t + OBSERVE)
        window = sim.failing(t + SETTLE, t + OBSERVE)
        rel.update(best.path_edge_ids, best.risk_after, bool(window.any()), float(window.mean()))
        mem.record(best.changes, best.risk_after, bool(window.any()), float(window.mean()))
        acts += 1
        t += OBSERVE
    sim.run_until(now + OBSERVE_MINUTES)
    k = _failing_after(sim, now)
    sim.restore(snap)
    return k, sorted(set(levers)), changes_log, abstained, round(t_first or 0.0, 2)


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
        cost = _cost(sim, t, {f.var: f.to_value})
        sim.apply_intervention({f.var: f.to_value}, at=t)
        levers.append(f.var)
        log.append({"attempt": a + 1, "changes": {f.var: f.to_value}, "method": f.method, "cost": cost})
        sim.run_until(t + OBSERVE)
    sim.run_until(now + OBSERVE_MINUTES)
    k = _failing_after(sim, now)
    sim.restore(snap)
    return k, sorted(set(levers)), log


def _granger_loop(sim, now) -> tuple[int, list[str], list[dict]]:
    """Same protocol as the ML baseline: act when asked, observe 4 minutes, ask again."""
    snap = sim.snapshot()
    levers, log = [], []
    for a in range(ATTEMPTS):
        t = now + a * OBSERVE
        sim.run_until(t)
        hist = sim.history(0, t)
        prep = prepare(sim.spec, hist)
        f = granger_fix(sim.spec, prep, hist.iloc[-1].to_dict())
        if f is None or f.to_value == f.from_value:
            break
        cost = _cost(sim, t, {f.var: f.to_value})
        sim.apply_intervention({f.var: f.to_value}, at=t)
        levers.append(f.var)
        log.append({"attempt": a + 1, "changes": {f.var: f.to_value}, "method": f.method, "cost": cost})
        sim.run_until(t + OBSERVE)
    sim.run_until(now + OBSERVE_MINUTES)
    k = _failing_after(sim, now)
    sim.restore(snap)
    return k, sorted(set(levers)), log


def _one_incident(seed: int, k: int, graph: DiscoveredGraph, domain: str = "cloud_checkout") -> IncidentResult | None:
    mod = DOMAINS[domain]
    sim, history_steps = _base(seed, domain)
    rng = np.random.default_rng(seed * 1000 + k)
    day = int(rng.integers(0, 2))
    peak = mod.PEAKS[int(rng.choice(len(mod.PEAKS), p=mod.PEAK_WEIGHTS))]   # when incidents hurt in this domain
    minute = int(peak + rng.normal(0, 25))
    fault_t = history_steps + day * 1440 + minute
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
    w_fail, w_levers, w_log, w_abst, _ = _causal_loop(sim, now, graph, monitor=True)
    g_fail, g_levers, g_log = _granger_loop(sim, now)
    return IncidentResult(fault, minute % 1440, round(severity, 2), base_fail, sorted(good), c_fail, c_levers, c_log,
                          c_abst, c_time, m_fail, m_levers, m_log, w_fail, w_levers, w_log, w_abst,
                          g_fail, g_levers, g_log)


def _prevented(failing: int, base: int) -> bool:
    return failing <= max(2, int(0.1 * base))


def summarise(rows: list[IncidentResult]) -> dict:
    def stats(fail_key, lever_key, abst_key=None, time_key=None):
        log_key = lever_key.replace("_levers", "_changes")
        costs = [total_cost(getattr(r, log_key)) for r in rows]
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
            "mean_cost": round(float(np.mean(costs)), 3),
            "cost_per_prevented": round(float(np.sum(costs)) / max(int(np.sum(prevented)), 1), 3),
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
            "causal_monitor_prevented": int(sum(_prevented(r.causal_monitor_failing, r.failing_no_action) for r in rs)),
            "granger_prevented": int(sum(_prevented(r.granger_failing, r.failing_no_action) for r in rs
                                         if r.granger_failing is not None)),
            "fixable_by_a_lever": int(sum(bool(r.effective_levers) for r in rs)),
        }
    return {"n_incidents": len(rows), "causal": stats("causal_failing", "causal_levers", "causal_abstained", "causal_time_s"),
            "baseline": stats("ml_failing", "ml_levers"), "by_fault": by_fault,
            "causal_monitoring": stats("causal_monitor_failing", "causal_monitor_levers", "causal_monitor_abstained"),
            **({"granger": stats("granger_failing", "granger_levers")}
               if rows and all(r.granger_failing is not None for r in rows) else {})}


def run(n: int = 30, seed: int = 1, n_boot: int = 10, n_jobs: int = -1, cache_dir: str = ".cache/discovery",
        domain: str = "cloud_checkout") -> dict:
    t0 = time.perf_counter()
    sim, _ = _base(seed, domain)
    prep = prepare(sim.spec, sim.history())
    graph = discover(sim.spec, prep=prep)
    if n_boot:
        bootstrap_stability(sim.spec, prep, graph, n_boot=n_boot, cache_dir=cache_dir)
    t_graph = time.perf_counter() - t0
    raw = Parallel(n_jobs=n_jobs)(delayed(_one_incident)(seed, k, graph, domain) for k in range(n))
    rows = [r for r in raw if r is not None]
    result = {
        "params": {"domain": domain, "n_requested": n, "seed": seed, "n_boot": n_boot, "attempts": ATTEMPTS, "observe_min": OBSERVE,
                   "page_delay_min": PAGE_DELAY, "target_risk": TARGET, "harmless_skipped": n - len(rows),
                   "monitoring": {"check_every_min": CHECK_EVERY, "window_min": MONITOR_MINUTES}},
        "summary": summarise(rows),
        "incidents": [asdict(r) for r in rows],
        "runtime_s": {"graph": round(t_graph, 1), "total": round(time.perf_counter() - t0, 1)},
    }
    return result


def _g(s: dict, key: str) -> str:
    return f"{s['granger'][key]:.0%}" if "granger" in s else "–"


def to_markdown(res: dict) -> str:
    s = res["summary"]
    c, b = s["causal"], s["baseline"]
    lines = [
        f"# Impact scoreboard: {res['params'].get('domain', 'cloud_checkout')} ({s['n_incidents']} incidents that hurt; seed {res['params']['seed']})",
        "",
        "| Metric | Causal engine | ML baseline (LightGBM + SHAP) | Granger root cause |",
        "|---|---|---|---|",
        f"| Incidents prevented (≥90% of failing minutes avoided) | {c['prevented_rate']:.0%} | {b['prevented_rate']:.0%} | {_g(s, 'prevented_rate')} |",
        f"| Mean share of failing minutes avoided | {c['mean_failure_reduction']:.0%} | {b['mean_failure_reduction']:.0%} | {_g(s, 'mean_failure_reduction')} |",
        f"| Wrong lever (when it acted on a fixable incident) | {c['wrong_lever_rate']:.0%} | {b['wrong_lever_rate']:.0%} | {_g(s, 'wrong_lever_rate')} |",
        f"| Acted at all | {c['acted_rate']:.0%} | {b['acted_rate']:.0%} | {_g(s, 'acted_rate')} |",
        f"| Abstained (handed back to humans) | {c.get('abstain_rate', 0):.0%} | — | — |",
        f"| Time to first recommendation | {c['mean_time_to_recommendation_s']} s | — | — |",
        "",
        *([] if "causal_monitoring" not in s else [
            (f"Monitoring protocol (each method consulted every {CHECK_EVERY} min for {MONITOR_MINUTES} min, at most "
             f"{ATTEMPTS} changes; the ML baseline proposes a fix whenever asked, so its row is the same as above): "
             f"causal engine prevented {s['causal_monitoring']['prevented_rate']:.0%}, avoided "
             f"{s['causal_monitoring']['mean_failure_reduction']:.0%} of failing minutes, wrong lever "
             f"{s['causal_monitoring']['wrong_lever_rate']:.0%}."), ""]),
        "| Fault | Incidents | Fixable by one lever | Causal prevented | ML prevented | Causal prevented, monitoring | Granger prevented |",
        "|---|---|---|---|---|---|---|",
    ]
    for f, v in s["by_fault"].items():
        lines.append(f"| {f} | {v['n']} | {v['fixable_by_a_lever']} | {v['causal_prevented']} | {v['ml_prevented']} | "
                     f"{v.get('causal_monitor_prevented', '–')} | {v.get('granger_prevented', '–') if 'granger' in s else '–'} |")
    lines += ["", (f"Runtime: {res['runtime_s']['total']} s. Command: `uv run python -m causaltwin.evaluate.scoreboard "
              f"--n {res['params']['n_requested']} --seed {res['params']['seed']}`")]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--n-boot", type=int, default=10)
    ap.add_argument("--domain", default="cloud_checkout", choices=list(DOMAINS))
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[4] / "docs" / "results")
    args = ap.parse_args()
    res = run(args.n, args.seed, args.n_boot, domain=args.domain)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "scoreboard.json").write_text(json.dumps(res, indent=2) + "\n")
    (args.out / "scoreboard.md").write_text(to_markdown(res))
    print(to_markdown(res))


if __name__ == "__main__":
    main()
