"""Generalisation test: the unchanged engine on systems invented at random (never designed by us).

For each random system: discovery is scored against the exact ground truth, then an incident is injected and both
the causal engine and the ML baseline get one recommendation, verified in the true system over the next hour.
Then the same incident is replayed as a closed loop (the scoreboard's rules: act, observe 4 minutes, learn, act
again), so the learning step is also tested on systems it was never tuned on.
A lever counts as effective if, tried alone, it avoids at least half the failing minutes. When no lever is
effective, the right answer is to abstain or to mitigate, and we score that separately.

Run: uv run python -m causaltwin.evaluate.generalization --n 30 --seed 1000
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
from causaltwin.engine.discovery import discover
from causaltwin.engine.hidden import unexplained_links
from causaltwin.engine.ingest import prepare
from causaltwin.engine.recommend import Recommender
from causaltwin.engine.scm import StructuralModel
from causaltwin.evaluate.scoreboard import _causal_loop, _granger_loop, _ml_loop, total_cost
from causaltwin.evaluate.truth_score import score
from causaltwin.evaluate.verify import effective_levers, outcome
from causaltwin.sim.domains.hard_system import hard_system
from causaltwin.sim.domains.random_system import random_system

GENERATORS = {"random": random_system, "hard": hard_system}

PAGE_DELAY = 8


@dataclass
class SystemResult:
    seed: int
    n_vars: int
    precision: float
    recall: float
    ancestral_precision: float
    failing_no_action: int
    effective: list[str]
    causal_lever: list[str]
    causal_reduction: float
    causal_abstained: bool
    ml_lever: list[str]
    ml_reduction: float
    causal_loop_failing: int     # closed loop, 2 attempts: failing minutes in the hour (no action: failing_no_action)
    ml_loop_failing: int
    seconds: float
    unexplained_flags: int = 0             # engine/hidden.py flags in this system
    unexplained_truly_related: int = 0     # ...of which the pair is related in the true wiring (path or shared cause)
    traits: list[str] | None = None        # hard systems: which complications this one has
    granger_loop_failing: int | None = None   # second baseline (Granger root cause), same closed loop
    causal_loop_cost: float | None = None     # total cost of the changes each method made in the closed loop
    ml_loop_cost: float | None = None
    granger_loop_cost: float | None = None


def _truly_related(truth, a: str, b: str) -> bool:
    """In the true wiring, one causes the other (any path) or they share a cause (observed or hidden)."""
    parents: dict[str, set[str]] = {}
    for e in truth.edges:
        parents.setdefault(e.target, set()).add(e.source)

    def ancestors(n: str) -> set[str]:
        out, todo = set(), [n]
        while todo:
            for p in parents.get(todo.pop(), ()):
                if p not in out:
                    out.add(p)
                    todo.append(p)
        return out

    aa, ab = ancestors(a), ancestors(b)
    return a in ab or b in aa or bool(aa & ab)


def one(seed: int, generator: str = "random") -> SystemResult | None:
    t0 = time.perf_counter()
    sim, _sc, fs = GENERATORS[generator](seed)
    now = fs + PAGE_DELAY
    sim.run_until(now)
    good, base = effective_levers(sim, now)
    if base < 10:
        return None
    prep = prepare(sim.spec, sim.history())
    g = discover(sim.spec, prep=prep)
    s = score(g, sim.truth())
    model = StructuralModel(sim.spec, prep, g).fit()
    flags = unexplained_links(model, g)
    related = sum(_truly_related(sim.truth(), e.source, e.target) for e in flags)
    rec = Recommender(model, g).recommend(0.2)
    c_lever, c_red = [], 0.0
    if rec.options:
        ch = {k: v[1] for k, v in rec.options[0].changes.items()}
        c_lever, c_red = list(ch), outcome(sim, now, ch).reduction
    m_lever, m_red = [], 0.0
    try:
        b = fit_baseline(sim.spec, prep)
        if b.naive_fix and b.naive_fix.to_value != b.naive_fix.from_value:
            m_lever = [b.naive_fix.var]
            m_red = outcome(sim, now, {b.naive_fix.var: b.naive_fix.to_value}).reduction
    except ValueError:
        pass
    k_c, _, log_c, *_ = _causal_loop(sim, now, g)
    k_m, _, log_m = _ml_loop(sim, now)
    k_g, _, log_g = _granger_loop(sim, now)
    return SystemResult(seed, len(sim.spec.variables), s.precision, s.recall, s.ancestral_precision, base,
                        sorted(good), c_lever, round(c_red, 3), bool(rec.abstain and not rec.options),
                        m_lever, round(m_red, 3), k_c, k_m, round(time.perf_counter() - t0, 1), len(flags), related,
                        sorted(getattr(sim, "traits", [])) or None, k_g, total_cost(log_c), total_cost(log_m),
                        total_cost(log_g))


def summarise(rows: list[SystemResult]) -> dict:
    fixable = [r for r in rows if r.effective]
    unfixable = [r for r in rows if not r.effective]

    def hit(levers, r):
        return bool(levers) and bool(set(levers) & set(r.effective))

    def loop(rs: list[SystemResult], which: str) -> dict | None:
        if not rs:
            return None
        k = [getattr(r, f"{which}_loop_failing") for r in rs]
        red = [max(0.0, 1 - ki / r.failing_no_action) for ki, r in zip(k, rs, strict=True)]
        prevented = [ki <= max(2, 0.1 * r.failing_no_action) for ki, r in zip(k, rs, strict=True)]
        costs = [getattr(r, f"{which}_loop_cost") for r in rs]
        out = {"mean_reduction": round(float(np.mean(red)), 3), "prevented": round(float(np.mean(prevented)), 3)}
        if all(c is not None for c in costs):
            out["mean_cost"] = round(float(np.mean(costs)), 3)
            out["cost_per_prevented"] = round(float(np.sum(costs)) / max(int(np.sum(prevented)), 1), 3)
        return out

    return {
        "n_systems": len(rows),
        "discovery": {"precision": round(float(np.mean([r.precision for r in rows])), 3),
                      "recall": round(float(np.mean([r.recall for r in rows])), 3),
                      "ancestral_precision": round(float(np.mean([r.ancestral_precision for r in rows])), 3)},
        "fixable": {
            "n": len(fixable),
            "causal_right_lever": round(float(np.mean([hit(r.causal_lever, r) for r in fixable])), 3) if fixable else None,
            "ml_right_lever": round(float(np.mean([hit(r.ml_lever, r) for r in fixable])), 3) if fixable else None,
            "causal_mean_reduction": round(float(np.mean([r.causal_reduction for r in fixable])), 3) if fixable else None,
            "ml_mean_reduction": round(float(np.mean([r.ml_reduction for r in fixable])), 3) if fixable else None,
            "causal_prevented_half": round(float(np.mean([r.causal_reduction >= 0.5 for r in fixable])), 3) if fixable else None,
            "ml_prevented_half": round(float(np.mean([r.ml_reduction >= 0.5 for r in fixable])), 3) if fixable else None,
        },
        "closed_loop": {"fixable": {"causal": loop(fixable, "causal"), "ml": loop(fixable, "ml"),
                                    "granger": _maybe(loop, fixable, "granger")},
                        "all": {"causal": loop(rows, "causal"), "ml": loop(rows, "ml"),
                                "granger": _maybe(loop, rows, "granger")}},
        "unfixable_by_one_lever": {
            "n": len(unfixable),
            "causal_abstained": int(sum(r.causal_abstained for r in unfixable)),
            "causal_mean_reduction": round(float(np.mean([r.causal_reduction for r in unfixable])), 3) if unfixable else None,
            "ml_mean_reduction": round(float(np.mean([r.ml_reduction for r in unfixable])), 3) if unfixable else None,
        },
        "unexplained_links": {"flags": int(sum(r.unexplained_flags for r in rows)),
                              "truly_related": int(sum(r.unexplained_truly_related for r in rows)),
                              "systems_with_a_flag": int(sum(r.unexplained_flags > 0 for r in rows))},
        "mean_seconds_per_system": round(float(np.mean([r.seconds for r in rows])), 1),
        "ci95": _ci(rows),
    }


def _maybe(loop, rs, which):
    return loop(rs, which) if rs and all(getattr(r, f"{which}_loop_failing") is not None for r in rs) else None


def _ci(rows: list[SystemResult], n_boot: int = 2000) -> dict:
    """95% bootstrap intervals over systems: closed-loop prevented share (all incidents) and the difference."""
    if len(rows) < 5:
        return {}
    c = np.array([r.causal_loop_failing <= max(2, 0.1 * r.failing_no_action) for r in rows], dtype=float)
    m = np.array([r.ml_loop_failing <= max(2, 0.1 * r.failing_no_action) for r in rows], dtype=float)
    ap = np.array([r.ancestral_precision for r in rows])
    rng = np.random.default_rng(0)
    idx = rng.integers(0, len(rows), (n_boot, len(rows)))

    def iv(x):
        b = x[idx].mean(axis=1)
        return [round(float(np.percentile(b, 2.5)), 3), round(float(np.percentile(b, 97.5)), 3)]
    return {"causal_prevented": iv(c), "ml_prevented": iv(m), "difference": iv(c - m), "ancestral_precision": iv(ap)}


def by_trait(rows: list[SystemResult]) -> dict:
    """For each complication: systems with it vs without, on discovery and on the closed loop."""
    out = {}
    names = sorted({t for r in rows for t in (r.traits or [])})
    for t in names:
        sel = {"with": [r for r in rows if t in (r.traits or [])], "without": [r for r in rows if t not in (r.traits or [])]}
        out[t] = {}
        for k, rs in sel.items():
            if not rs:
                continue
            prevented_c = [r.causal_loop_failing <= max(2, 0.1 * r.failing_no_action) for r in rs]
            prevented_m = [r.ml_loop_failing <= max(2, 0.1 * r.failing_no_action) for r in rs]
            prevented_g = [r.granger_loop_failing <= max(2, 0.1 * r.failing_no_action) for r in rs
                           if r.granger_loop_failing is not None]
            out[t][k] = {"n": len(rs), "ancestral_precision": round(float(np.mean([r.ancestral_precision for r in rs])), 3),
                         "recall": round(float(np.mean([r.recall for r in rs])), 3),
                         "causal_prevented": round(float(np.mean(prevented_c)), 3),
                         "ml_prevented": round(float(np.mean(prevented_m)), 3),
                         "granger_prevented": round(float(np.mean(prevented_g)), 3) if prevented_g else None}
    return out


def to_markdown(res: dict) -> str:
    s = res["summary"]
    d, f, u, cl = s["discovery"], s["fixable"], s["unfixable_by_one_lever"], s["closed_loop"]
    pc = lambda x: "–" if x is None else f"{x:.0%}"
    hard = res["params"].get("generator") == "hard"
    return "\n".join([
        f"# Generalisation: {s['n_systems']} {'hard' if hard else 'random'} systems (seeds {res['params']['seed']}..)",
        "",
        ("Systems from the second, independent generator (sim/domains/hard_system.py): each has a random mix of "
         "heavy-tailed noise, interactions and thresholds, delays up to 5 steps, feedback loops, a regime change, "
         "extreme scales, missing data, and 30 s or hourly steps. " if hard else
         "Systems invented at random (size, wiring, delays, nonlinear effects, levers, costs, failure rule). ")
        + "No tiers, no knowledge links: everything discovered from data.",
        "",
        (f"Discovery vs exact truth: precision {d['precision']:.2f}, recall {d['recall']:.2f}, "
        f"ancestral precision {d['ancestral_precision']:.2f}"),
        "",
        f"| Incidents a single lever can fix (n = {f['n']}) | Causal engine | ML baseline |",
        "|---|---|---|",
        f"| Picked an effective lever | {pc(f['causal_right_lever'])} | {pc(f['ml_right_lever'])} |",
        f"| Avoided at least half the failing minutes | {pc(f['causal_prevented_half'])} | {pc(f['ml_prevented_half'])} |",
        f"| Mean share of failing minutes avoided | {pc(f['causal_mean_reduction'])} | {pc(f['ml_mean_reduction'])} |",
        "",
        "Closed loop (act, observe 4 minutes, learn, act again; scoreboard rules):",
        "",
        ("| Incidents | Causal: prevented | ML: prevented | Granger: prevented | Causal: mean minutes avoided | "
        "ML: mean minutes avoided | Granger: mean minutes avoided |"),
        "|---|---|---|---|---|---|---|",
        *[f"| {name} (n = {n_}) | {pc(cl[k_]['causal']['prevented'])} | {pc(cl[k_]['ml']['prevented'])} | "
          f"{pc((cl[k_].get('granger') or {}).get('prevented'))} | "
          f"{pc(cl[k_]['causal']['mean_reduction'])} | {pc(cl[k_]['ml']['mean_reduction'])} | "
          f"{pc((cl[k_].get('granger') or {}).get('mean_reduction'))} |"
          for name, k_, n_ in (("Fixable by one lever", "fixable", f['n']), ("All", "all", s['n_systems']))
          if cl[k_]['causal'] is not None],
        "",
        (f"Incidents no single lever can fix (n = {u['n']}): the engine abstained on {u['causal_abstained']}; "
        f"mean failing minutes avoided: causal {pc(u['causal_mean_reduction'])}, ML {pc(u['ml_mean_reduction'])}."),
        "",
        *([] if "unexplained_links" not in s else [
            (f"Unexplained links flagged: {s['unexplained_links']['flags']} in {s['unexplained_links']['systems_with_a_flag']} "
             f"systems; {s['unexplained_links']['truly_related']} of them are related in the true wiring."), ""]),
        f"Engine errors (crashes): {s.get('engine_errors', 0)}.",
        "",
        (f"Mean time per system (generate, discover, fit, recommend, verify): {s['mean_seconds_per_system']} s. "
        f"Command: `uv run python -m causaltwin.evaluate.generalization --n {res['params']['n']} --seed {res['params']['seed']}"
        f"{' --generator hard' if hard else ''}`"),
        "",
    ])


def _safe(seed: int, generator: str = "random"):
    try:
        return one(seed, generator)
    except Exception as exc:  # noqa: BLE001 - an engine crash on unseen data is a result we must report
        return {"seed": seed, "error": f"{type(exc).__name__}: {exc}"}


def run(n: int = 30, seed: int = 1000, n_jobs: int = -1, generator: str = "random") -> dict:
    raw = Parallel(n_jobs=n_jobs)(delayed(_safe)(seed + k, generator) for k in range(n))
    errors = [r for r in raw if isinstance(r, dict)]
    rows = [r for r in raw if isinstance(r, SystemResult)]
    summary = summarise(rows)
    summary["engine_errors"] = len(errors)
    if generator == "hard":
        summary["by_trait"] = by_trait(rows)
    return {"params": {"n": n, "seed": seed, "generator": generator, "skipped_harmless": n - len(rows) - len(errors)},
            "summary": summary,
            "systems": [asdict(r) for r in rows], "errors": errors}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--seed", type=int, default=1000)
    ap.add_argument("--generator", choices=list(GENERATORS), default="random")
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[4] / "docs" / "results")
    args = ap.parse_args()
    res = run(args.n, args.seed, generator=args.generator)
    args.out.mkdir(parents=True, exist_ok=True)
    name = "generalization" if args.generator == "random" else f"generalization_{args.generator}_{args.seed}"
    (args.out / f"{name}.json").write_text(json.dumps(res, indent=2) + "\n")
    (args.out / f"{name}.md").write_text(to_markdown(res))
    print(to_markdown(res))


if __name__ == "__main__":
    main()
