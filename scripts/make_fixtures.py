"""Generate JSON fixtures for the web (VITE_API_MODE=fixtures).

Where possible the data comes from the real simulator (stream, what-if bands, verify traces) and the true
graph. Engine-only quantities (stability, SHAP, recommendation, scoreboard) are PLAUSIBLE PLACEHOLDERS.
Every file carries "_fixture": true so it can never be mistaken for real engine output.

Run: cd backend && uv run python ../scripts/make_fixtures.py
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from causaltwin.sim.domains.cloud_checkout import build_scenario

OUT = Path(__file__).resolve().parents[1] / "fixtures"
RNG = np.random.default_rng(42)
H = 15
SETTLE = 2  # minutes before any intervention can act (max lag on the shortest fix path + 1)


def dump(name: str, payload) -> None:
    if isinstance(payload, dict):
        payload = {"_fixture": True, **payload}
    else:
        payload = {"_fixture": True, "items": payload}
    (OUT / name).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def edge_id(s, t, lag):
    return f"{s}__{t}__{lag}"


def main() -> None:
    OUT.mkdir(exist_ok=True)
    sim, sc, fs = build_scenario("payment_slowdown_dinner")
    sim.run_until(fs + 5)  # 5 minutes into the incident
    spec = sim.spec
    now = fs + 5
    hist = sim.history()
    t_iso = lambda i: hist.index[min(i, len(hist) - 1)].isoformat()

    # ---- graph -------------------------------------------------------------------------------
    nodes = []
    for v in spec.variables:
        nodes.append({"id": v.id, "label": v.label, "role": v.role, "unit": v.unit})
    for e in spec.events:
        nodes.append({"id": e.id, "label": e.label, "role": "event", "unit": ""})
    nodes.append({"id": "failure", "label": spec.failure.label, "role": "failure", "unit": ""})
    nodes.append({"id": "hidden_1", "label": "Hidden factor (inferred)", "role": "hidden", "unit": ""})

    strength = {
        ("web_replicas", "web_cpu_pct"): -0.62, ("payment_replicas", "payment_latency_ms"): -0.71,
        ("db_pool_size", "db_latency_ms"): -0.44, ("cache_hit_rate", "db_latency_ms"): -0.52,
    }
    edges = []
    for e in sim.truth().observed_edges():
        if e.source == "deploy":
            continue  # pretend discovery missed the rare bad-deploy edge (realistic miss)
        stab = float(np.clip(RNG.normal(0.9, 0.07), 0.55, 1.0))
        edges.append({
            "id": edge_id(e.source, e.target, e.lag), "source": e.source, "target": e.target, "lag": e.lag,
            "kind": "causal", "strength": strength.get((e.source, e.target), round(float(RNG.uniform(0.25, 0.8)), 2)),
            "stability": round(stab, 2), "n_boot": 50, "p_value": round(float(RNG.uniform(0, 0.004)), 5),
            "alt_lags": [],
        })
    for var in spec.failure_vars:
        edges.append({"id": edge_id(var, "failure", 0), "source": var, "target": "failure", "lag": 0,
                      "kind": "causal", "strength": 1.0, "stability": 1.0, "n_boot": 50, "p_value": None,
                      "alt_lags": []})
    for s, t, r in [("web_replicas", "p99_latency_ms", 0.41), ("web_replicas", "error_rate_pct", 0.33),
                    ("traffic_rps", "error_rate_pct", 0.38)]:
        edges.append({"id": edge_id(s, t, 0) + "__corr", "source": s, "target": t, "lag": 0,
                      "kind": "correlation_only", "strength": r, "stability": 0.0, "n_boot": 50,
                      "p_value": None, "alt_lags": []})
    for t in ["web_cpu_pct", "db_latency_ms"]:
        edges.append({"id": edge_id("hidden_1", t, 0), "source": "hidden_1", "target": t, "lag": 0,
                      "kind": "hidden_confounder", "strength": 0.3, "stability": 0.64, "n_boot": 50,
                      "p_value": None, "alt_lags": []})
    causal = [e["stability"] for e in edges if e["kind"] == "causal"]
    graph = {
        "system_id": spec.id, "rev": 14, "created_at": t_iso(now),
        "data_window": {"start": t_iso(0), "end": t_iso(now), "n_steps": now},
        "nodes": nodes, "edges": edges, "overall_stability": round(float(np.mean(causal)), 2),
        "trigger": "event: provider_degradation",
    }
    dump("graph.json", graph)
    ids = [e["id"] for e in edges]
    dump("graph_history.json", [
        {"rev": 12, "created_at": t_iso(now - 600), "n_edges": len(ids) - 3, "added": [], "removed": [],
         "trigger": "schedule"},
        {"rev": 13, "created_at": t_iso(now - 300), "n_edges": len(ids) - 1, "added": ids[-3:-1], "removed": [],
         "trigger": "schedule"},
        {"rev": 14, "created_at": t_iso(now), "n_edges": len(ids), "added": [ids[-1]], "removed": [],
         "trigger": "event: provider_degradation"},
    ])

    # ---- what-if bands from real simulator rollouts --------------------------------------------
    snap = sim.snapshot()

    def rollouts(changes: dict[str, float], n=30):
        p99, pay, fails = [], [], []
        for k in range(n):
            sim.restore(snap)
            sim.rng = np.random.default_rng(1000 + k)
            if changes:
                sim.apply_intervention(changes, at=now)
            sim.run_until(now + H)
            h = sim.history(now, now + H)
            p99.append(h["p99_latency_ms"].to_numpy())
            pay.append(h["payment_latency_ms"].to_numpy())
            fails.append(sim.failing(now + SETTLE, now + H).any())  # risk after a fix could act
        sim.restore(snap)
        return np.array(p99), np.array(pay), float(np.mean(fails))

    def band(a):
        return {"t": list(range(1, H + 1)), "p10": np.percentile(a, 10, 0).round(1).tolist(),
                "p50": np.percentile(a, 50, 0).round(1).tolist(), "p90": np.percentile(a, 90, 0).round(1).tolist()}

    _, _, risk0 = rollouts({})
    fix_p99, fix_pay, risk1 = rollouts({"payment_replicas": 9})
    _, _, risk_web = rollouts({"web_replicas": 30})
    dump("whatif.json", {
        "interventions": {"payment_replicas": 9}, "horizon_steps": H,
        "forecasts": {"p99_latency_ms": band(fix_p99), "payment_latency_ms": band(fix_pay)},
        "risk_before": round(risk0, 2), "risk_after": round(risk1, 2), "extrapolation": [],
    })

    # ---- recommendation / baseline (placeholders shaped like the engine's output) --------------
    path = [edge_id("payment_replicas", "payment_latency_ms", 1), edge_id("payment_latency_ms", "p99_latency_ms", 0),
            edge_id("p99_latency_ms", "failure", 0)]
    pr_now = float(hist["payment_replicas"].iloc[-1])
    wr_now = float(hist["web_replicas"].iloc[-1])
    opt1 = {"id": "opt-1", "changes": {"payment_replicas": {"from": pr_now, "to": 9}},
            "cost": round(4 * (9 - pr_now) / 11, 3), "risk_before": round(risk0, 2), "risk_after": round(risk1, 2),
            "confidence": 0.86, "extrapolation": False, "path_edge_ids": path,
            "explanation": "payment replicas → payment latency (1 min, 48/50) → p99 latency (0 min, 50/50) → failure"}
    opt2 = {"id": "opt-2", "changes": {"payment_replicas": {"from": pr_now, "to": 8},
                                       "db_pool_size": {"from": 60, "to": 80}},
            "cost": round(4 * (8 - pr_now) / 11 + 0.15 * 20 / 110, 3), "risk_before": round(risk0, 2),
            "risk_after": 0.14, "confidence": 0.79, "extrapolation": False, "path_edge_ids": path,
            "explanation": "Fewer payment replicas plus DB headroom; slightly cheaper on payment, less certain."}
    dump("recommendation.json", {"id": "rec-1", "target_risk": 0.2, "options": [opt1, opt2], "abstain": False,
                                 "abstain_reason": None, "next_step": None})
    dump("recommendation_abstain.json", {
        "id": "rec-2", "target_risk": 0.2, "options": [{**opt1, "id": "opt-x", "confidence": 0.41,
                                                        "changes": {"payment_replicas": {"from": pr_now, "to": 12}},
                                                        "extrapolation": True}],
        "abstain": True,
        "abstain_reason": "Not enough evidence: we have no data with payment replicas above 7.",
        "next_step": "Run a controlled test raising payment replicas to 9 for 10 minutes, or collect more data.",
    })
    naive = {"id": "naive-1", "changes": {"web_replicas": {"from": wr_now, "to": min(wr_now + 8, 30)}},
             "cost": round(2 * 8 / 28, 3), "risk_before": round(risk0, 2), "risk_after": round(risk_web, 2),
             "confidence": 0.0, "extrapolation": False, "path_edge_ids": [edge_id("web_replicas", "p99_latency_ms", 0) + "__corr"],
             "explanation": "Top controllable feature by SHAP; the predictive model says more web replicas lowers risk."}
    dump("baseline.json", {"shap_ranking": [
        {"var": "error_rate_pct", "importance": 0.31, "controllable": False},
        {"var": "p99_latency_ms", "importance": 0.24, "controllable": False},
        {"var": "web_replicas", "importance": 0.14, "controllable": True},
        {"var": "traffic_rps", "importance": 0.11, "controllable": False},
        {"var": "payment_latency_ms", "importance": 0.08, "controllable": False},
        {"var": "payment_replicas", "importance": 0.04, "controllable": True}],
        "naive_fix": naive, "model_auc": 0.93})

    # ---- verify from the real simulator --------------------------------------------------------
    def verify(option, changes, cost):
        n = sc.fault_duration - 5
        sim.restore(snap)
        sim.run_until(now + n)
        before = int(sim.failing(now, now + n).sum())
        sim.restore(snap)
        sim.apply_intervention(changes, at=now)
        sim.run_until(now + n)
        fail = sim.failing(now, now + n)
        p99 = sim.history(now, now + n)["p99_latency_ms"].to_numpy()
        sim.restore(snap)
        trace = [{"t": i, "value": round(float(min(p99[i] / 1000, 1.0)), 3)} for i in range(0, n, 3)]
        upd = [{"edge_id": path[0], "before": 0.96, "after": 0.98}] if fail.sum() < before else []
        return {"option": option, "prevented": bool(fail.sum() <= 2), "risk_trace": trace,
                "failure_steps_before": before, "failure_steps_after": int(fail.sum()), "cost": cost,
                "confidence_update": upd}

    dump("verify_causal.json", verify("causal", {"payment_replicas": 9}, opt1["cost"]))
    dump("verify_baseline.json", verify("baseline", {"web_replicas": min(wr_now + 8, 30)}, naive["cost"]))

    # ---- scoreboard placeholder (shape only) ---------------------------------------------------
    faults = ["payment_provider_slowdown", "bad_deploy_query", "cache_flush_storm", "traffic_surge",
              "host_contention_burst"]
    per = []
    for k in range(50):
        f = faults[k % 5]
        ab = f == "host_contention_burst" and k % 2 == 0
        per.append({"fault": f, "causal_prevented": (not ab) and RNG.random() < 0.86,
                    "baseline_prevented": RNG.random() < 0.3, "causal_cost": round(float(RNG.uniform(0.2, 1.2)), 3),
                    "baseline_cost": round(float(RNG.uniform(0.3, 1.5)), 3), "abstained": ab})

    def stats(key, cost_key, abstain):
        return {"prevented_rate": float(np.mean([p[key] for p in per])), "wrong_lever_rate": 0.0 if abstain else 0.6,
                "mean_cost": float(np.mean([p[cost_key] for p in per])),
                "abstain_rate": float(np.mean([p["abstained"] for p in per])) if abstain else 0.0,
                "mean_time_to_recommendation_s": 3.2 if abstain else 0.4}
    dump("scoreboard.json", {"n_faults": 50, "causal": stats("causal_prevented", "causal_cost", True),
                             "baseline": stats("baseline_prevented", "baseline_cost", False), "per_fault": per})

    dump("audit.json", [{"recommendation_id": "rec-1", "created_at": t_iso(now), "evidence_edges": path,
                         "stabilities": {p: 0.96 for p in path}, "fit_quality": {"payment_latency_ms": 0.91,
                                                                                 "p99_latency_ms": 0.88},
                         "rejected_candidates": [{"var": "web_replicas", "reason": "no causal path to failure under this fault"},
                                                 {"var": "cache_ttl_s", "reason": "effect on risk < 1%"}],
                         "chosen_option_id": "opt-1", "outcome": None, "time_taken_s": 2.7}])

    # ---- SSE stream sample from the real simulator (100 min before to 100 min after the fault) -
    sim.restore(snap)
    sim.run_until(fs + 100)
    h = sim.history(fs - 100, fs + 100)
    fail = sim.failing(fs - 100, fs + 100)
    lines = []
    for i, (ts, row) in enumerate(h.iterrows()):
        t = fs - 100 + i
        evs = [e.id for e in spec.events if row[e.id] == 1]
        vals = {v.id: round(float(row[v.id]), 3) for v in spec.variables}
        lines.append(json.dumps({"event": "tick", "data": {"t": t, "time": ts.isoformat(), "values": vals,
                                                           "events": evs}}))
        soon = float(fail[i:i + H].any())
        lines.append(json.dumps({"event": "risk", "data": {"t": t, "risk": round(0.05 + 0.9 * soon, 2),
                                                           "horizon_steps": H}}))
    (OUT / "stream_sample.ndjson").write_text(
        json.dumps({"_fixture": True}) + "\n" + "\n".join(lines) + "\n", encoding="utf-8")
    print(f"fixtures written to {OUT} (risk now {risk0:.2f}, with payment fix {risk1:.2f}, with web fix {risk_web:.2f})")


if __name__ == "__main__":
    main()
