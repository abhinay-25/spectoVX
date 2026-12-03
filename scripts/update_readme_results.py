"""Fill the README's results tables from docs/results/*.json, so no number in the README is typed by hand.

Run after any scoreboard or generalisation run: python scripts/update_readme_results.py
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "docs" / "results"


def pct(x) -> str:
    return "–" if x is None else f"{(0.0 if abs(x) < 0.005 else x):.0%}"


def scoreboard_table() -> str:
    rows = []
    for d in sorted(RES.glob("*/seed*/scoreboard.json")) + sorted(RES.glob("seed*/scoreboard.json")):
        r = json.loads(d.read_text())
        s, p = r["summary"], r["params"]
        c, b = s["causal"], s["baseline"]
        rows.append(f"| {p.get('domain', 'cloud_checkout')} | {p['seed']} | {s['n_incidents']} | "
                    f"**{pct(c['prevented_rate'])}** vs {pct(b['prevented_rate'])} | "
                    f"**{pct(c['mean_failure_reduction'])}** vs {pct(b['mean_failure_reduction'])} | "
                    f"**{pct(c['wrong_lever_rate'])}** vs {pct(b['wrong_lever_rate'])} |")
    if not rows:
        return "_No scoreboard results yet._"
    head = ("| Domain | History (seed) | Incidents that hurt | Prevented: causal vs ML | Failing minutes avoided | "
            "Wrong lever |\n|---|---|---|---|---|---|")
    commit = (RES / "COMMIT").read_text().strip() if (RES / "COMMIT").exists() else "see git log"
    return head + "\n" + "\n".join(rows) + f"\n\nAll runs on the same code (commit `{commit}`). " \
        "Each method gets two attempts; outcomes measured in the simulator over the next hour, against doing nothing."


def generalization_block() -> str:
    f = RES / "generalization.json"
    if not f.exists():
        return "_No generalisation results yet._"
    r = json.loads(f.read_text())
    s = r["summary"]
    d, fx, ux = s["discovery"], s["fixable"], s["unfixable_by_one_lever"]
    return (f"{s['n_systems']} systems invented at random (seeds {r['params']['seed']}+, never used during development), "
            f"no tiers and no knowledge links. Engine crashes: **{s.get('engine_errors', 0)}**.\n\n"
            f"| Measure | Causal engine | ML baseline |\n|---|---|---|\n"
            f"| Discovery vs exact truth (precision / recall / ancestral precision) | "
            f"{d['precision']:.2f} / {d['recall']:.2f} / {d['ancestral_precision']:.2f} | – |\n"
            f"| Fixable incidents (n = {fx['n']}): picked an effective lever | **{pct(fx['causal_right_lever'])}** | {pct(fx['ml_right_lever'])} |\n"
            f"| Fixable incidents: avoided at least half the failing minutes | **{pct(fx['causal_prevented_half'])}** | {pct(fx['ml_prevented_half'])} |\n"
            f"| Fixable incidents: mean failing minutes avoided | **{pct(fx['causal_mean_reduction'])}** | {pct(fx['ml_mean_reduction'])} |\n"
            f"| Not fixable by one lever (n = {ux['n']}): abstained | {ux['causal_abstained']} | – |\n")


def main() -> None:
    p = ROOT / "README.md"
    s = p.read_text()
    for tag, body in (("SCOREBOARD", scoreboard_table()), ("GENERALIZATION", generalization_block())):
        s = re.sub(rf"<!-- {tag} -->.*?<!-- /{tag} -->", f"<!-- {tag} -->\n{body}\n<!-- /{tag} -->", s, flags=re.S)
    p.write_text(s)
    print("README results updated")


if __name__ == "__main__":
    main()
