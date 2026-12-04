"""Pool the hard-generator seed blocks: per-block numbers, pooled 95% intervals, and a breakdown by trait.

Reads docs/results/generalization_hard_<seed>.json, writes docs/results/generalization_hard.{json,md}.
Run: cd backend && uv run python ../scripts/combine_hard.py
"""
from __future__ import annotations

import json
from pathlib import Path

from causaltwin.evaluate.generalization import SystemResult, _ci, by_trait, summarise, to_markdown

RES = Path(__file__).resolve().parents[1] / "docs" / "results"


def main() -> None:
    blocks = sorted(RES.glob("generalization_hard_[0-9]*.json"))
    per, rows, errors = [], [], 0
    for p in blocks:
        d = json.loads(p.read_text())
        (p.with_suffix(".md")).write_text(to_markdown(d))   # refresh wording
        rs = [SystemResult(**r) for r in d["systems"]]
        rows += rs
        errors += len(d["errors"])
        s = d["summary"]
        per.append({"seed": d["params"]["seed"], "n": s["n_systems"], "errors": len(d["errors"]),
                    "ancestral_precision": s["discovery"]["ancestral_precision"], "recall": s["discovery"]["recall"],
                    "causal_prevented": s["closed_loop"]["all"]["causal"]["prevented"],
                    "ml_prevented": s["closed_loop"]["all"]["ml"]["prevented"],
                    "causal_minutes_avoided": s["closed_loop"]["all"]["causal"]["mean_reduction"],
                    "ml_minutes_avoided": s["closed_loop"]["all"]["ml"]["mean_reduction"]})
    pooled = summarise(rows)
    pooled["engine_errors"] = errors
    pooled["by_trait"] = by_trait(rows)
    out = {"blocks": per, "pooled": pooled, "ci95": _ci(rows)}
    (RES / "generalization_hard.json").write_text(json.dumps(out, indent=2) + "\n")
    pc = lambda x: f"{x:.0%}"
    ci = out["ci95"]
    lines = [f"# Hard systems: {len(rows)} systems from the second generator, {len(per)} seed blocks", "",
             ("Each system has a random mix of heavy-tailed noise, interactions and thresholds, delays up to 5 steps, "
             "feedback loops, a regime change, extreme scales, missing data, and 30 s or hourly steps "
             "(sim/domains/hard_system.py, written separately from the first generator and the engine)."), "",
             ("| Seed block | Systems | Crashes | Ancestral precision | Recall | Causal: prevented | ML: prevented | "
             "Causal: minutes avoided | ML: minutes avoided |"), "|---|---|---|---|---|---|---|---|---|"]
    for b in per:
        lines.append(f"| {b['seed']} | {b['n']} | {b['errors']} | {b['ancestral_precision']:.2f} | {b['recall']:.2f} | "
                     f"{pc(b['causal_prevented'])} | {pc(b['ml_prevented'])} | {pc(b['causal_minutes_avoided'])} | "
                     f"{pc(b['ml_minutes_avoided'])} |")
    cl = pooled["closed_loop"]["all"]
    lines += [(f"| **All** | {len(rows)} | {errors} | {pooled['discovery']['ancestral_precision']:.2f} | "
              f"{pooled['discovery']['recall']:.2f} | {pc(cl['causal']['prevented'])} | {pc(cl['ml']['prevented'])} | "
              f"{pc(cl['causal']['mean_reduction'])} | {pc(cl['ml']['mean_reduction'])} |"), "",
              (f"95% bootstrap intervals over systems: causal prevented {pc(ci['causal_prevented'][0])}–"
               f"{pc(ci['causal_prevented'][1])}, ML prevented {pc(ci['ml_prevented'][0])}–{pc(ci['ml_prevented'][1])}, "
               f"difference {ci['difference'][0]:+.0%} to {ci['difference'][1]:+.0%}; ancestral precision "
               f"{ci['ancestral_precision'][0]:.2f}–{ci['ancestral_precision'][1]:.2f}."), "",
              ("Closed loop (scoreboard rules: act, observe 4 minutes, learn, act again), all incidents, including "
              "those no single lever can fix (there the engine is expected to abstain)."), "",
              "By trait (systems with the complication vs without):", "",
              ("| Trait | n with | Ancestral precision with / without | Causal prevented with / without | "
              "ML prevented with / without |"), "|---|---|---|---|---|"]
    for t, v in pooled["by_trait"].items():
        w, o = v.get("with"), v.get("without")
        if not w or not o:
            continue
        lines.append(f"| {t.replace('_', ' ')} | {w['n']} | {w['ancestral_precision']:.2f} / {o['ancestral_precision']:.2f} | "
                     f"{pc(w['causal_prevented'])} / {pc(o['causal_prevented'])} | {pc(w['ml_prevented'])} / "
                     f"{pc(o['ml_prevented'])} |")
    (RES / "generalization_hard.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
