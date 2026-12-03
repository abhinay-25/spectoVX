"""Score a discovered graph against the simulator's hidden truth (evaluation only, never used by the engine).

Pair-level scoring (direction must match; self-loops, knowledge edges and definition edges excluded):
- strict: the found direct edge is a true direct edge
- ancestral precision: the found edge's source is a true ancestor of its target (real but indirect effect)
"""
from __future__ import annotations

import argparse
import time
from dataclasses import asdict, dataclass

from causaltwin.engine.discovery import DiscoveredGraph
from causaltwin.sim.base import TrueGraph


@dataclass
class TruthScore:
    precision: float
    recall: float
    f1: float
    shd: int
    n_true: int
    n_found: int
    ancestral_precision: float
    missed: list[tuple[str, str]]
    extra: list[tuple[str, str]]


def _ancestors(edges: set[tuple[str, str]]) -> dict[str, set[str]]:
    """All ancestors of every node. Plain BFS per node: correct with feedback loops and order-independent."""
    parents: dict[str, set[str]] = {}
    for s, t in edges:
        parents.setdefault(t, set()).add(s)
    nodes = {n for e in edges for n in e}
    out: dict[str, set[str]] = {}
    for n in nodes:
        seen: set[str] = set()
        frontier = list(parents.get(n, ()))
        while frontier:
            p = frontier.pop()
            if p in seen:
                continue
            seen.add(p)
            frontier.extend(parents.get(p, ()))
        out[n] = seen
    return out


def score(graph: DiscoveredGraph, truth: TrueGraph) -> TruthScore:
    known = {(e.source, e.target) for e in graph.causal_edges() if e.origin == "knowledge"}
    true_pairs = {(e.source, e.target) for e in truth.observed_edges()} - known
    found = {(e.source, e.target) for e in graph.causal_edges() if e.origin == "discovered"}
    undirected = {frozenset((e.source, e.target)) for e in graph.edges if e.kind == "undirected"}
    tp = found & true_pairs
    p = len(tp) / len(found) if found else 0.0
    r = len(tp) / len(true_pairs) if true_pairs else 0.0
    f1 = 2 * p * r / (p + r) if p + r else 0.0
    anc = _ancestors({(e.source, e.target) for e in truth.edges if e.source != e.target})
    anc_ok = [pair for pair in found if pair[0] in anc.get(pair[1], set())]
    reversed_ = {(s, t) for s, t in found if (t, s) in true_pairs and (s, t) not in true_pairs}
    missing = true_pairs - found - {(t, s) for s, t in reversed_}   # a reversal counts once, not twice
    extra = found - true_pairs - reversed_
    # SHD: missing + extra + reversed; an undirected edge covering a true edge counts half-right (as missing)
    shd = len(missing) + len(extra) + len(reversed_)
    return TruthScore(round(p, 3), round(r, 3), round(f1, 3), shd, len(true_pairs), len(found),
                      round(len(anc_ok) / len(found), 3) if found else 0.0,
                      sorted(missing - {tuple(sorted(u)) for u in undirected}), sorted(extra))


def main() -> None:
    from causaltwin.engine.confidence import bootstrap_stability
    from causaltwin.engine.discovery import discover
    from causaltwin.engine.ingest import prepare
    from causaltwin.sim.domains.cloud_checkout import build_scenario

    ap = argparse.ArgumentParser(description="Discover on a scenario's history and score against hidden truth.")
    ap.add_argument("--scenario", default="payment_slowdown_dinner")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--n-boot", type=int, default=0)
    args = ap.parse_args()
    sim, sc, _ = build_scenario(args.scenario, seed=args.seed)
    sim.run_until(sc.history_steps)
    df = sim.history()
    t0 = time.perf_counter()
    prep = prepare(sim.spec, df)
    g = discover(sim.spec, prep=prep)
    t_disc = time.perf_counter() - t0
    if args.n_boot:
        t1 = time.perf_counter()
        bootstrap_stability(sim.spec, prep, g, n_boot=args.n_boot, cache_dir=".cache/discovery")
        print(f"bootstrap {args.n_boot} runs: {time.perf_counter() - t1:.1f}s, overall stability {g.overall_stability}")
    s = score(g, sim.truth())
    print(f"discovery {t_disc:.1f}s on {len(df)} steps x {len(df.columns)} columns")
    print({k: v for k, v in asdict(s).items() if k not in ("missed", "extra")})
    print("missed:", s.missed)
    print("extra:", s.extra)
    for e in sorted(g.edges, key=lambda e: (e.kind, e.source)):
        print(f"  {e.kind:16s} {e.origin:10s} {e.source:22s} -> {e.target:20s} lag {e.lag} "
              f"strength {e.strength:+.2f} stability {e.stability:.2f}")


if __name__ == "__main__":
    main()
