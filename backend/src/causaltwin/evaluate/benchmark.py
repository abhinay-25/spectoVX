"""Scalability benchmark: how discovery time and accuracy change with the number of variables.

Random systems (sim/domains/random_system.py) of growing size, same history length. For each: discovery time
(PCMCI+), structural-model fit time, time to the first recommendation, and discovery accuracy against the exact
wiring. Single process, single thread per fit, so times are comparable across sizes on the same machine.

Run: uv run python -m causaltwin.evaluate.benchmark --sizes 10 20 30 40 --seeds 3
"""
from __future__ import annotations

import argparse
import json
import platform
import time
from pathlib import Path

import numpy as np

from causaltwin.engine.discovery import discover
from causaltwin.engine.ingest import prepare
from causaltwin.engine.recommend import Recommender
from causaltwin.engine.scm import StructuralModel
from causaltwin.evaluate.truth_score import score
from causaltwin.sim.domains.random_system import random_system

PAGE_DELAY = 8


def one(n_vars: int, seed: int) -> dict:
    sim, _sc, fault_start = random_system(seed, n_vars)
    sim.run_until(fault_start + PAGE_DELAY)
    prep = prepare(sim.spec, sim.history())
    t0 = time.perf_counter()
    g = discover(sim.spec, prep=prep)
    t_disc = time.perf_counter() - t0
    t0 = time.perf_counter()
    m = StructuralModel(sim.spec, prep, g).fit()
    t_fit = time.perf_counter() - t0
    t0 = time.perf_counter()
    Recommender(m, g).recommend(0.2)
    t_rec = time.perf_counter() - t0
    s = score(g, sim.truth())
    return {"n_vars": n_vars, "seed": seed, "n_steps": len(prep.raw), "discovery_s": round(t_disc, 2),
            "fit_s": round(t_fit, 2), "recommend_s": round(t_rec, 2), "precision": round(s.precision, 3),
            "recall": round(s.recall, 3), "ancestral_precision": round(s.ancestral_precision, 3)}


def run(sizes: list[int], seeds: int, seed0: int = 5000) -> dict:
    rows = [one(n, seed0 + 100 * n + k) for n in sizes for k in range(seeds)]
    by_size = {}
    for n in sizes:
        rs = [r for r in rows if r["n_vars"] == n]
        by_size[str(n)] = {k: round(float(np.mean([r[k] for r in rs])), 3)
                           for k in ("discovery_s", "fit_s", "recommend_s", "precision", "recall", "ancestral_precision")}
    return {"params": {"sizes": sizes, "seeds_per_size": seeds, "seed0": seed0,
                       "machine": f"{platform.processor() or platform.machine()}, {platform.system()}"},
            "by_size": by_size, "runs": rows}


def to_markdown(res: dict) -> str:
    lines = [f"# Scalability: random systems, {res['params']['seeds_per_size']} per size", "",
             "| Variables | Discovery (s) | Model fit (s) | Recommendation (s) | Precision | Recall | Ancestral precision |",
             "|---|---|---|---|---|---|---|"]
    for n, v in res["by_size"].items():
        lines.append(f"| {n} | {v['discovery_s']} | {v['fit_s']} | {v['recommend_s']} | {v['precision']:.2f} | "
                     f"{v['recall']:.2f} | {v['ancestral_precision']:.2f} |")
    lines += ["", (f"Machine: {res['params']['machine']}. History per system: "
                   f"{res['runs'][0]['n_steps']} minutes. Command: `uv run python -m causaltwin.evaluate.benchmark "
                   f"--sizes {' '.join(map(str, res['params']['sizes']))} --seeds {res['params']['seeds_per_size']}`"), ""]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sizes", type=int, nargs="+", default=[10, 20, 30, 40])
    ap.add_argument("--seeds", type=int, default=3)
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[4] / "docs" / "results")
    args = ap.parse_args()
    res = run(args.sizes, args.seeds)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "benchmark.json").write_text(json.dumps(res, indent=2) + "\n")
    (args.out / "benchmark.md").write_text(to_markdown(res))
    print(to_markdown(res))


if __name__ == "__main__":
    main()
