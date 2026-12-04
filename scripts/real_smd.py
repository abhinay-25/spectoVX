"""Real data: root-cause localisation on the Server Machine Dataset (SMD), scored against the operators' labels.

SMD (NetManAIOps, MIT licence; github.com/NetManAIOps/OmniAnomaly) holds 5 weeks of 38 real server metrics at one
-minute steps per machine, with labelled incidents and, for each incident, the metrics the operators marked as
involved ("interpretation labels"). The metrics are anonymised and there are no settings to change, so no fix can be
tested; what can be tested on real data is the first half of the engine's job during an incident: where is the
problem?

Per machine: the unchanged engine learns the causal graph from the last ROWS minutes of the normal (training) period.
For each labelled incident, each metric's deviation over its first WINDOW minutes is a robust z against the normal
period. The engine's root rule (Recommender.localise_root): among abnormal metrics (|z| >= Z), the root is one with
no abnormal causal parent in the graph; ties by |z|. It is scored hit@1 / hit@3 against the labels, beside the
baseline every dashboard implies: the most abnormal metric.

Run: cd backend && uv run python ../scripts/real_smd.py --smd /path/to/ServerMachineDataset
Writes docs/results/real_smd.json.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from causaltwin.engine.discovery import discover
from causaltwin.engine.ingest import prepare
from causaltwin.engine.spec import load_spec

OUT = Path(__file__).resolve().parents[1] / "docs" / "results" / "real_smd.json"
ROWS = 8000      # normal history used to learn the graph (latest minutes of the training period)
WINDOW = 10      # first minutes of an incident used to judge what is abnormal
Z = 3.0
MACHINES = ["machine-1-1", "machine-1-3", "machine-1-6", "machine-1-8", "machine-2-1", "machine-2-3", "machine-2-5",
            "machine-2-8", "machine-3-2", "machine-3-5", "machine-3-7", "machine-3-10"]


def spec_for(cols: list[str]) -> object:
    # SMD has no settings and no stated failure rule. The spec requires a lever and a failure rule: the lever is
    # independent random noise (it links to nothing and is never ranked), the rule never holds. Every metric is a
    # measured variable with no hints.
    return load_spec(yaml.safe_dump({
        "id": "smd", "name": "SMD server", "time_step": "1min",
        "variables": [{"id": c, "label": c.replace("m", "Metric ", 1), "role": "measured"} for c in cols]
        + [{"id": "placeholder_lever", "label": "Placeholder lever (noise)", "role": "controllable",
            "bounds": [0, 10], "cost_per_unit": 1.0}],
        "failure": {"label": "never", "any_of": [{"var": cols[0], "op": ">", "value": 1e9}]},
        "rules": {"max_lag": 3}}))


def robust_z(x_now: np.ndarray, x_ref: np.ndarray) -> float:
    med = float(np.median(x_ref))
    mad = 1.4826 * float(np.median(np.abs(x_ref - med))) or float(np.std(x_ref)) or 1e-3
    return (float(np.mean(x_now)) - med) / mad


def one_machine(smd: Path, name: str) -> dict:
    t0 = time.time()
    train = np.loadtxt(smd / "train" / f"{name}.txt", delimiter=",")
    test = np.loadtxt(smd / "test" / f"{name}.txt", delimiter=",")
    cols_all = [f"m{j + 1:02d}" for j in range(train.shape[1])]
    keep = [j for j in range(train.shape[1]) if np.std(train[-ROWS:, j]) > 1e-6]   # metrics that never move: dropped
    cols = [cols_all[j] for j in keep]
    hist = pd.DataFrame(train[-ROWS:, keep], columns=cols,
                        index=pd.date_range("2026-01-01", periods=ROWS, freq="1min"))
    rng = np.random.default_rng(0)
    hist["placeholder_lever"] = np.repeat(rng.integers(0, 11, ROWS // 60 + 1), 60)[:ROWS].astype(float)
    spec = spec_for(cols)
    prep = prepare(spec, hist)
    g = discover(spec, prep=prep)
    parents: dict[str, set[str]] = {}
    for e in g.causal_edges():
        parents.setdefault(e.target, set()).add(e.source)
    t_graph = time.time() - t0
    rows = []
    for line in (smd / "interpretation_label" / f"{name}.txt").read_text().split():
        span, dims = line.split(":")
        a, b = (int(x) for x in span.split("-"))
        labelled = {f"m{int(d):02d}" for d in dims.split(",")} & set(cols)
        if not labelled:
            continue
        z = {c: robust_z(test[a: a + WINDOW, keep[k]], train[-ROWS:, keep[k]]) for k, c in enumerate(cols)}
        abnormal = {c: v for c, v in z.items() if abs(v) >= Z}
        roots = [c for c in abnormal if not (parents.get(c, set()) & set(abnormal))]
        causal_rank = sorted(roots, key=lambda c: -abs(abnormal[c])) + \
            sorted(set(abnormal) - set(roots), key=lambda c: -abs(abnormal[c]))
        naive_rank = sorted(z, key=lambda c: -abs(z[c]))
        rows.append({"start": a, "minutes": b - a, "labelled": sorted(labelled), "n_abnormal": len(abnormal),
                     "causal_top3": causal_rank[:3], "naive_top3": naive_rank[:3],
                     "causal_hit1": bool(causal_rank[:1] and causal_rank[0] in labelled),
                     "causal_hit3": bool(set(causal_rank[:3]) & labelled),
                     "naive_hit1": naive_rank[0] in labelled, "naive_hit3": bool(set(naive_rank[:3]) & labelled)})
    n_causal = sum(e.kind == "causal" for e in g.edges)
    return {"machine": name, "metrics_used": len(cols), "metrics_constant": len(cols_all) - len(cols),
            "history_minutes": ROWS, "graph_seconds": round(t_graph, 1), "causal_links": n_causal,
            "incidents": rows}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--smd", type=Path, required=True)
    ap.add_argument("--machines", nargs="*", default=MACHINES)
    args = ap.parse_args()
    out = {"source": "SMD, github.com/NetManAIOps/OmniAnomaly (MIT)", "rows": ROWS, "window": WINDOW, "z": Z,
           "machines": []}
    for m in args.machines:
        r = one_machine(args.smd, m)
        out["machines"].append(r)
        inc = r["incidents"]
        print(m, len(inc), "incidents; causal hit@1", sum(x["causal_hit1"] for x in inc), "hit@3",
              sum(x["causal_hit3"] for x in inc), "| naive hit@1", sum(x["naive_hit1"] for x in inc), "hit@3",
              sum(x["naive_hit3"] for x in inc), f"| graph {r['graph_seconds']} s", flush=True)
    allinc = [x for r in out["machines"] for x in r["incidents"]]
    n = max(len(allinc), 1)
    out["summary"] = {"machines": len(out["machines"]), "incidents": len(allinc),
                      **{k: round(sum(x[k] for x in allinc) / n, 3)
                         for k in ("causal_hit1", "causal_hit3", "naive_hit1", "naive_hit3")}}
    OUT.write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out["summary"]))


if __name__ == "__main__":
    main()
