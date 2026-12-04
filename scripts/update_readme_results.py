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


def vs(c, b, lower_is_better: bool = False) -> str:
    """'c vs b' with the better of the two in bold (no bold on a tie): the table must not flatter either side."""
    if c is None or b is None or round(c, 2) == round(b, 2):
        return f"{pct(c)} vs {pct(b)}"
    c_wins = (c < b) if lower_is_better else (c > b)
    return f"**{pct(c)}** vs {pct(b)}" if c_wins else f"{pct(c)} vs **{pct(b)}**"


def scoreboard_table() -> str:
    rows, commits = [], set()
    for d in sorted(RES.glob("*/seed*/scoreboard.json")):
        r = json.loads(d.read_text())
        s, p = r["summary"], r["params"]
        c, b = s["causal"], s["baseline"]
        mark = d.parent / "COMMIT"
        commits.add(mark.read_text().strip() if mark.exists() else "unknown")
        rows.append(f"| {p.get('domain', 'cloud_checkout')} | {p['seed']} | {s['n_incidents']} | "
                    f"{vs(c['prevented_rate'], b['prevented_rate'])} | "
                    f"{vs(c['mean_failure_reduction'], b['mean_failure_reduction'])} | "
                    f"{vs(c['wrong_lever_rate'], b['wrong_lever_rate'], lower_is_better=True)} |")
    if not rows:
        return "_No scoreboard results yet._"
    head = ("| Domain | History (seed) | Incidents that hurt | Prevented: causal vs ML | Failing minutes avoided | "
            "Wrong lever |\n|---|---|---|---|---|---|")
    mon = []
    for d in sorted(RES.glob("*/seed*/scoreboard.json")):
        r = json.loads(d.read_text())
        s_, p = r["summary"], r["params"]
        w, b = s_.get("causal_monitoring"), s_["baseline"]
        if w:
            mon.append(f"| {p.get('domain', 'cloud_checkout')} | {p['seed']} | {s_['n_incidents']} | "
                       f"{vs(w['prevented_rate'], b['prevented_rate'])} | "
                       f"{vs(w['mean_failure_reduction'], b['mean_failure_reduction'])} | "
                       f"{vs(w['wrong_lever_rate'], b['wrong_lever_rate'], lower_is_better=True)} |")
    mon_txt = "" if not mon else (
        "\n\n**Monitoring protocol**: each method is consulted every 4 minutes for 40 minutes after the page and may "
        "make at most two changes. The engine may answer \"not yet\" until its risk forecast crosses the target (this "
        "is how the live control room works). The ML baseline proposes a fix whenever it is asked, so its numbers are "
        "the same as above.\n\n"
        "| Domain | History (seed) | Incidents that hurt | Prevented: causal vs ML | Failing minutes avoided | "
        "Wrong lever |\n|---|---|---|---|---|---|\n" + "\n".join(mon))
    same = (f"All runs on the same code (commit `{commits.pop()}`)." if len(commits) == 1
            else f"Runs come from different commits ({', '.join(sorted(commits))}); rerun scripts/run_final_results.sh.")
    return ("**Paged protocol**: both methods are asked 8 minutes after the fault starts and again 4 minutes later.\n\n"
            + head + "\n" + "\n".join(rows) + mon_txt + f"\n\n{same} Better value in bold. "
            "Outcomes measured in the simulator over the hour after the page, against doing nothing from the same moment.")


def generalization_block() -> str:
    f = RES / "generalization.json"
    if not f.exists():
        return "_No generalisation results yet._"
    r = json.loads(f.read_text())
    s = r["summary"]
    d, fx, ux = s["discovery"], s["fixable"], s["unfixable_by_one_lever"]
    out = (f"{s['n_systems']} systems invented at random (seeds {r['params']['seed']}+, never used during development), "
           f"no tiers and no knowledge links. Engine crashes: **{s.get('engine_errors', 0)}**.\n\n"
           f"| Measure | Causal engine vs ML baseline |\n|---|---|\n"
           f"| Discovery vs exact truth (precision / recall / ancestral precision) | "
           f"{d['precision']:.2f} / {d['recall']:.2f} / {d['ancestral_precision']:.2f} (ML has no graph) |\n"
           f"| One shot, fixable incidents (n = {fx['n']}): picked an effective lever | {vs(fx['causal_right_lever'], fx['ml_right_lever'])} |\n"
           f"| One shot, fixable: avoided at least half the failing minutes | {vs(fx['causal_prevented_half'], fx['ml_prevented_half'])} |\n"
           f"| One shot, fixable: mean failing minutes avoided | {vs(fx['causal_mean_reduction'], fx['ml_mean_reduction'])} |\n")
    cl = s.get("closed_loop")
    if cl and cl["fixable"]["causal"]:
        for name, k in (("fixable", "fixable"), ("all incidents", "all")):
            c, m = cl[k]["causal"], cl[k]["ml"]
            out += (f"| Closed loop (2 attempts), {name}: prevented | {vs(c['prevented'], m['prevented'])} |\n"
                    f"| Closed loop (2 attempts), {name}: mean failing minutes avoided | "
                    f"{vs(c['mean_reduction'], m['mean_reduction'])} |\n")
    ul = s.get("unexplained_links")
    if ul:
        out += (f"| Unexplained links flagged (hidden cause or missed link) | {ul['flags']} in {ul['systems_with_a_flag']} "
                f"systems; {ul['truly_related']} genuinely related in the true wiring |\n")
    return out + f"| Not fixable by one lever (n = {ux['n']}): engine abstained | {ux['causal_abstained']} |\n"


def benchmark_block() -> str:
    f = RES / "benchmark.json"
    if not f.exists():
        return "_No benchmark yet._"
    r = json.loads(f.read_text())
    rows = "\n".join(f"| {n} | {v['discovery_s']} | {v['fit_s']} | {v['recommend_s']} | {v['precision']:.2f} | "
                     f"{v['recall']:.2f} | {v['ancestral_precision']:.2f} |" for n, v in r["by_size"].items())
    return ("| Variables | Discovery (s) | Model fit (s) | Recommendation (s) | Precision | Recall | Ancestral precision |\n"
            "|---|---|---|---|---|---|---|\n" + rows +
            f"\n\nRandom systems, {r['params']['seeds_per_size']} per size, same history length; machine: "
            f"{r['params']['machine']}.")


def main() -> None:
    p = ROOT / "README.md"
    s = p.read_text()
    for tag, body in (("SCOREBOARD", scoreboard_table()), ("GENERALIZATION", generalization_block()),
                      ("BENCHMARK", benchmark_block())):
        s = re.sub(rf"<!-- {tag} -->.*?<!-- /{tag} -->", f"<!-- {tag} -->\n{body}\n<!-- /{tag} -->", s, flags=re.DOTALL)
    p.write_text(s)
    print("README results updated")


if __name__ == "__main__":
    main()
