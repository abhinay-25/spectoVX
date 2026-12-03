"""Edge confidence by block bootstrap: re-run discovery on resampled data, count how often each edge returns.

Blocks of contiguous time keep the time structure. The first tau_max steps of each block are masked,
so no lagged relation is ever computed across a seam between two unrelated blocks.
stability = fraction of resamples in which the edge (same source -> target) is found.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np
from joblib import Parallel, delayed

from causaltwin.engine.discovery import (
    DiscoveredGraph,
    data_hash,
    edges_from_result,
    run_pcmci,
)
from causaltwin.engine.ingest import Prepared
from causaltwin.engine.spec import SystemSpec

DEFAULT_BLOCK = 360  # 6 hours of 1-minute data


def _resample(prep: Prepared, tau_max: int, block: int, seed: int) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    T = prep.data.shape[0]
    block = max(min(block, T // 4), 4 * tau_max)
    n_blocks = int(np.ceil(T / block))
    starts = rng.integers(0, T - block + 1, size=n_blocks)
    rows = np.concatenate([np.arange(s, s + block) for s in starts])[:T]
    data = prep.data[rows]
    mask = np.zeros_like(data, dtype=bool) if prep.mask is None else prep.mask[rows].copy()
    for k in range(n_blocks):
        seam = k * block
        mask[seam: seam + tau_max, :] = True
    return data, mask


def _one(spec: SystemSpec, prep: Prepared, tau_max: int, alpha: float, min_effect: float,
         block: int, seed: int) -> list[tuple[str, str, str]]:
    data, mask = _resample(prep, tau_max, block, seed)
    res = run_pcmci(spec, prep, tau_max, alpha, data=data, mask=mask)
    edges, _ = edges_from_result(spec, prep.names, res, min_effect)
    return [(e.source, e.target, e.kind) for e in edges]


def _cache_path(cache_dir: Path, key: str) -> Path:
    return cache_dir / f"boot_{key}.json"


def bootstrap_stability(spec: SystemSpec, prep: Prepared, graph: DiscoveredGraph, n_boot: int = 20,
                        block: int = DEFAULT_BLOCK, seed: int = 0, n_jobs: int | None = None,
                        cache_dir: str | Path | None = None) -> DiscoveredGraph:
    """Fill edge.stability / edge.n_boot in place and return the graph."""
    p = graph.params
    key = f"{data_hash(prep)}_{p['tau_max']}_{p['alpha']}_{p['min_effect']}_{n_boot}_{block}_{seed}"
    counts: dict[str, float] | None = None
    if cache_dir is not None:
        path = _cache_path(Path(cache_dir), key)
        if path.exists():
            counts = json.loads(path.read_text())
    if counts is None:
        n_jobs = n_jobs or max(1, (os.cpu_count() or 2))
        runs = Parallel(n_jobs=n_jobs)(
            delayed(_one)(spec, prep, p["tau_max"], p["alpha"], p["min_effect"], block, seed + k)
            for k in range(n_boot)
        )
        counts = {}
        for run in runs:
            for src, tgt, kind in set(run):
                k = f"{src}|{tgt}" if kind == "causal" else "u|" + "|".join(sorted((src, tgt)))
                counts[k] = counts.get(k, 0) + 1
        if cache_dir is not None:
            Path(cache_dir).mkdir(parents=True, exist_ok=True)
            _cache_path(Path(cache_dir), key).write_text(json.dumps(counts))
    for e in graph.edges:
        if e.origin == "definition":
            continue
        if e.kind == "causal":
            c = counts.get(f"{e.source}|{e.target}", 0)
        elif e.kind == "undirected":
            c = counts.get("u|" + "|".join(sorted((e.source, e.target))), 0)
        else:
            continue  # correlation-only edges are not discovery claims
        e.stability = round(c / n_boot, 3)
        e.n_boot = n_boot
    causal = [e.stability for e in graph.edges if e.kind == "causal" and e.origin == "discovered"]
    graph.overall_stability = round(float(np.mean(causal)), 3) if causal else 0.0
    graph.params = {**graph.params, "n_boot": n_boot, "block": block}
    return graph
