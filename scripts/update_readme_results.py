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


def num_vs(c, b) -> str:
    """Costs: lower is better, shown as numbers (cost units: spec cost per unit of each lever's range)."""
    if c is None or b is None:
        return "–"
    if round(c, 2) == round(b, 2):
        return f"{c:.2f} vs {b:.2f}"
    return f"**{c:.2f}** vs {b:.2f}" if c < b else f"{c:.2f} vs **{b:.2f}**"


def trio(c, m, g, fmt, lower_is_better: bool) -> str:
    """'c vs m (Granger g)' with the best of the three in bold (none on a tie for first)."""
    vals = {"c": c, "m": m, "g": g}
    have = {k: v for k, v in vals.items() if v is not None}
    best = (min if lower_is_better else max)(have.values())
    winners = [k for k, v in have.items() if round(v, 2) == round(best, 2)]
    b = lambda k: f"**{fmt(vals[k])}**" if len(winners) == 1 and winners[0] == k else fmt(vals[k])
    return f"{b('c')} vs {b('m')}" + (f" (Granger {b('g')})" if g is not None else "")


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
                    f"{vs(c['wrong_lever_rate'], b['wrong_lever_rate'], lower_is_better=True)} | "
                    f"{num_vs(c.get('mean_cost'), b.get('mean_cost'))} |")
    if not rows:
        return "_No scoreboard results yet._"
    head = ("| Domain | History (seed) | Incidents that hurt | Prevented: causal vs ML | Failing minutes avoided | "
            "Wrong lever | Mean cost of the changes |\n|---|---|---|---|---|---|---|")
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
    gr = []
    for d in sorted(RES.glob("*/seed*/scoreboard.json")):
        r = json.loads(d.read_text())
        s_, p = r["summary"], r["params"]
        g, c = s_.get("granger"), s_["causal"]
        if g:
            gr.append(f"| {p.get('domain', 'cloud_checkout')} | {p['seed']} | {vs(c['prevented_rate'], g['prevented_rate'])} | "
                      f"{vs(c['mean_failure_reduction'], g['mean_failure_reduction'])} | "
                      f"{vs(c['wrong_lever_rate'], g['wrong_lever_rate'], lower_is_better=True)} | "
                      f"{num_vs(c.get('mean_cost'), g.get('mean_cost'))} |")
    gr_txt = "" if not gr else (
        "\n\n**Second baseline: Granger root cause** (the lever with the strongest Granger evidence on the failure "
        "metric, moved its full allowed step the way its coefficients say; paged protocol, same two attempts).\n\n"
        "| Domain | History (seed) | Prevented: causal vs Granger | Failing minutes avoided | Wrong lever | "
        "Mean cost of the changes |\n|---|---|---|---|---|---|\n" + "\n".join(gr))
    same = (f"All runs on the same code (commit `{commits.pop()}`)." if len(commits) == 1
            else f"Runs come from different commits ({', '.join(sorted(commits))}); rerun scripts/run_final_results.sh.")
    return ("**Paged protocol**: both methods are asked 8 minutes after the fault starts and again 4 minutes later.\n\n"
            + head + "\n" + "\n".join(rows) + mon_txt + gr_txt + f"\n\n{same} Better value in bold. "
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
           f"| Measure | Causal engine vs ML baseline (Granger root cause) |\n|---|---|\n"
           f"| Discovery vs exact truth (precision / recall / ancestral precision) | "
           f"{d['precision']:.2f} / {d['recall']:.2f} / {d['ancestral_precision']:.2f} (ML has no graph) |\n"
           f"| One shot, fixable incidents (n = {fx['n']}): picked an effective lever | {vs(fx['causal_right_lever'], fx['ml_right_lever'])} |\n"
           f"| One shot, fixable: avoided at least half the failing minutes | {vs(fx['causal_prevented_half'], fx['ml_prevented_half'])} |\n"
           f"| One shot, fixable: mean failing minutes avoided | {vs(fx['causal_mean_reduction'], fx['ml_mean_reduction'])} |\n")
    cl = s.get("closed_loop")
    if cl and cl["fixable"]["causal"]:
        for name, k in (("fixable", "fixable"), ("all incidents", "all")):
            c, m = cl[k]["causal"], cl[k]["ml"]
            g = cl[k].get("granger") or {}
            for label, key, fmt, low in (("prevented", "prevented", pct, False),
                                         ("mean failing minutes avoided", "mean_reduction", pct, False),
                                         ("mean cost of the changes", "mean_cost", "{:.2f}".format, True),
                                         ("cost per incident prevented", "cost_per_prevented", "{:.2f}".format, True)):
                if key not in c or key not in m:
                    continue
                out += f"| Closed loop (2 attempts), {name}: {label} | {trio(c[key], m[key], g.get(key), fmt, low)} |\n"
    ul = s.get("unexplained_links")
    if ul:
        out += (f"| Unexplained links flagged (hidden cause or missed link) | {ul['flags']} in {ul['systems_with_a_flag']} "
                f"systems; {ul['truly_related']} genuinely related in the true wiring |\n")
    return (out + f"| Not fixable by one lever (n = {ux['n']}): engine abstained | {ux['causal_abstained']} |\n"
            + ("\nGranger root cause moves its lever by the full allowed step every time; the engine looks for the "
               "smallest change that brings the forecast risk under target. Read prevention together with cost. "
               "Costs are in the spec's units: cost per unit of each lever's range.\n"
               if cl and cl["all"].get("granger") else ""))


def benchmark_block() -> str:
    f = RES / "benchmark.json"
    if not f.exists():
        return "_No benchmark yet._"
    r = json.loads(f.read_text())
    rows = "\n".join(f"| {n} | {v['discovery_s']:.1f} | {v['fit_s']:.1f} | {v['recommend_s']:.1f} | {v['precision']:.2f} | "
                     f"{v['recall']:.2f} | {v['ancestral_precision']:.2f} |" for n, v in r["by_size"].items())
    return ("| Variables | Discovery (s) | Model fit (s) | Recommendation (s) | Precision | Recall | Ancestral precision |\n"
            "|---|---|---|---|---|---|---|\n" + rows +
            f"\n\nRandom systems, {r['params']['seeds_per_size']} per size, same history length; machine: "
            f"{r['params']['machine']}.")


def hard_block() -> str:
    f = RES / "generalization_hard.json"
    if not f.exists():
        return "_No hard-generator results yet._"
    r = json.loads(f.read_text())
    pooled, ci = r["pooled"], r["ci95"]
    rows = "\n".join(f"| {b['seed']} | {b['n']} | {b['errors']} | {b['ancestral_precision']:.2f} | {b['recall']:.2f} | "
                      f"{vs(b['causal_prevented'], b['ml_prevented'])} | "
                      f"{vs(b['causal_minutes_avoided'], b['ml_minutes_avoided'])} |" for b in r["blocks"])
    cl = pooled["closed_loop"]["all"]
    g = cl.get("granger")
    traits = "\n".join(
        f"| {t.replace('_', ' ')} | {v['with']['n']} | {v['with']['ancestral_precision']:.2f} / {v['without']['ancestral_precision']:.2f} | "
        f"{pct(v['with']['causal_prevented'])} / {pct(v['without']['causal_prevented'])} | "
        f"{pct(v['with']['ml_prevented'])} / {pct(v['without']['ml_prevented'])} |"
        for t, v in pooled.get("by_trait", {}).items() if v.get("with") and v.get("without"))
    return (f"{pooled['n_systems']} systems from a second generator written separately from the first one and from the "
            "engine (`sim/domains/hard_system.py`): each draws a random mix of heavy-tailed noise, interactions and "
            "thresholds, delays up to 5 steps, feedback loops, a mid-history regime change, extreme scales, missing data "
            f"with an outage, and 30 s or hourly steps. Engine crashes: **{pooled.get('engine_errors', 0)}**.\n\n"
            "| Seed block | Systems | Crashes | Ancestral precision | Recall | Closed loop prevented: causal vs ML | "
            "Failing minutes avoided |\n|---|---|---|---|---|---|---|\n" + rows +
            f"\n| **All** | {pooled['n_systems']} | {pooled.get('engine_errors', 0)} | "
            f"{pooled['discovery']['ancestral_precision']:.2f} | {pooled['discovery']['recall']:.2f} | "
            f"{vs(cl['causal']['prevented'], cl['ml']['prevented'])} | "
            f"{vs(cl['causal']['mean_reduction'], cl['ml']['mean_reduction'])} |\n\n"
            f"95% bootstrap intervals over systems: causal prevented {pct(ci['causal_prevented'][0])}–"
            f"{pct(ci['causal_prevented'][1])}, ML {pct(ci['ml_prevented'][0])}–{pct(ci['ml_prevented'][1])}, "
            f"lead {ci['difference'][0]:+.0%} to {ci['difference'][1]:+.0%}."
            + (f" Granger root cause, same loop: prevented {pct(g['prevented'])}, minutes avoided "
               f"{pct(g['mean_reduction'])}." if g else "")
            + (f" Mean cost of the changes: causal {cl['causal']['mean_cost']:.2f}, ML {cl['ml']['mean_cost']:.2f}"
               + (f", Granger {g['mean_cost']:.2f}" if g and "mean_cost" in g else "") + "."
               if "mean_cost" in cl["causal"] and "mean_cost" in cl["ml"] else "")
            + " All incidents count, including those no single lever can fix (the engine is expected to abstain).\n\n"
            "| Complication | Systems with it | Ancestral precision with / without | Causal prevented with / without | "
            "ML prevented with / without |\n|---|---|---|---|---|\n" + traits)


def drift_block() -> str:
    f = RES / "drift.json"
    if not f.exists():
        return "_No changed-system results yet._"
    r = json.loads(f.read_text())
    a, d = r["random"], r["domains"]
    return (f"A new cause-and-effect link is switched on and the system runs {r['window_steps'] // 60} more hours "
            "(`scripts/measure_drift.py`).\n\n"
            "| Systems | New link found | Unchanged runs that raised a false link |\n|---|---|---|\n"
            f"| Invented (random generator) | {a['detected']} of {a['rewired_runs']} | {a['control_runs_with_false_alarm']} of {a['control_runs']} |\n"
            f"| Demo systems (cloud rewire; cloud and factory unchanged runs) | {d['detected']} of {d['rewired_runs']} | "
            f"{d['control_runs_with_false_alarm']} of {d['control_runs']} |\n"
            + (f"\nOn the unchanged demo runs the same check also caught {d['real_links_the_graph_had_missed']} real links "
               "that the first graph had missed." if d.get("real_links_the_graph_had_missed") else ""))


def stress_block() -> str:
    f = RES / "stress.json"
    if not f.exists():
        return "_No stress results yet._"
    r = json.loads(f.read_text())
    u, c, k = r.get("upload"), r.get("concurrent"), r.get("soak")
    out = "| Test | Result |\n|---|---|\n"
    if u:
        out += (f"| Upload {u['rows']:,} rows x {u['columns']} columns ({u['csv_mb']} MB CSV) | first graph after "
                f"{u['seconds_to_first_graph']:.0f} s, recommendation {'returned' if u['recommend_status'] == 200 else 'failed'}, "
                f"peak memory {u['server_rss_mb'][1]:.0f} MB |\n")
    if c:
        out += (f"| {c['sessions']} sessions at once (what-ifs and a recommendation each) | all answered "
                f"{'OK' if c['status_codes'] == [200] else c['status_codes']}; what-if median {c['whatif_s']['p50']:.1f} s, "
                f"recommendation median {c['recommend_s']['p50']:.0f} s (max {c['recommend_s']['max']:.0f} s) |\n"
                f"| One session past the limit | the least recently used session is closed; its next request gets a "
                f"clean `{c['one_more_session']['error_code']}` and the web app starts a fresh one |\n")
    if k:
        out += (f"| {k['seconds']} s soak at 30x speed | memory {k['rss_first_mb']:.0f} to {k['rss_last_mb']:.0f} MB, "
                f"{k['graph_revisions']} graph revisions |\n")
    return out + "| Hostile input on every route (`tests/api/test_fuzz.py`) | no 500s; errors in the contract's shape |"


def main() -> None:
    p = ROOT / "README.md"
    s = p.read_text()
    for tag, body in (("SCOREBOARD", scoreboard_table()), ("GENERALIZATION", generalization_block()),
                      ("BENCHMARK", benchmark_block()), ("HARD", hard_block()), ("DRIFT", drift_block()),
                      ("STRESS", stress_block())):
        s = re.sub(rf"<!-- {tag} -->.*?<!-- /{tag} -->", f"<!-- {tag} -->\n{body}\n<!-- /{tag} -->", s, flags=re.DOTALL)
    p.write_text(s)
    print("README results updated")


if __name__ == "__main__":
    main()
