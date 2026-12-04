"""Cloud checkout service simulator. One step = 1 minute.

HIDDEN GROUND TRUTH lives here (and in docs/hidden-truth-cloud.md). The engine never imports this module.

Built-in traps that fool a purely predictive model:
1. Feedback trap (autoscaler): web_replicas rise *because* CPU rises with load, so replicas correlate
   with failures even though adding replicas lowers CPU.
2. Reactive-operator feedback loop: on-call engineers add payment replicas / DB connections 3 minutes
   *after* latency rises, so cause and effect run both ways in the data (measured: this loop alone does
   not make payment_replicas look bad overall, corr with failure is about -0.10).
3. Symptom trap: error_rate_pct predicts failure strongly but is an effect, not a cause, and not controllable.
4. Delayed cause: a bad deploy hurts DB latency only 3 steps after the deploy event.
5. Hidden factor: host_contention (not exported) moves web CPU and DB latency together.
"""
from __future__ import annotations

import argparse
import math
from pathlib import Path
from typing import ClassVar

import numpy as np

from causaltwin.engine.spec import SystemSpec, load_spec
from causaltwin.sim.base import Scenario, StructuralSimulator, TrueEdge, TrueGraph

SPEC_PATH = Path(__file__).resolve().parents[5] / "specs" / "cloud_checkout.yaml"

PER_REPLICA_RPS = 45.0        # web capacity per pod at 100% CPU
DB_RPS_PER_CONN = 8.0         # DB requests/s one pool connection can serve
PAY_RPS_PER_REPLICA = 60.0    # payment calls/s one payment pod can serve
CHECKOUT_SHARE = 0.35         # share of traffic that reaches the payment service


def _bump(m: int, centre: float, width: float) -> float:
    d = min(abs(m - centre), 1440 - abs(m - centre))
    return math.exp(-0.5 * (d / width) ** 2)


def _queue(rho: float, cap: float) -> float:
    r = min(max(rho, 0.0), cap)
    return r / (1.0 - r)


class CloudCheckoutSim(StructuralSimulator):
    LATENT = ("host_contention",)
    FAULTS = (
        "payment_provider_slowdown",
        "bad_deploy_query",
        "cache_flush_storm",
        "traffic_surge",
        "host_contention_burst",
    )
    FAULT_LABELS: ClassVar[dict[str, str]] = {
        "payment_provider_slowdown": "Payment provider slows down",
        "bad_deploy_query": "Bad deploy with a slow database query",
        "cache_flush_storm": "Cache is flushed again and again",
        "traffic_surge": "Traffic surge",
        "host_contention_burst": "Noisy neighbour on the hosts (hidden)",
    }
    REWIRES: ClassVar[dict[str, tuple[str, TrueEdge]]] = {
        "payment_on_web_hosts": ("The payment service is moved onto the web servers, so it slows when they are busy",
                                 TrueEdge("web_cpu_pct", "payment_latency_ms", 1, "rewired")),
    }
    _LEVERS: ClassVar[dict[str, list[str]]] = {
        "payment_provider_slowdown": ["payment_replicas"],
        "bad_deploy_query": ["db_pool_size", "cache_ttl_s"],
        "cache_flush_storm": ["db_pool_size"],
        "traffic_surge": ["payment_replicas", "db_pool_size", "web_replicas"],
        "host_contention_burst": ["web_replicas"],
    }

    def __init__(self, spec: SystemSpec | None = None, **kw):
        super().__init__(spec or load_spec(SPEC_PATH), **kw)

    # ---- parameters / mutable operator state ---------------------------------------------------
    def _init_params(self) -> None:
        self.p = {
            "traffic_noise": 0.0,
            "burst_left": 0,
            "pay_base": 5.0,
            "pool_base": 40.0,
            "ttl": 300.0,
            # humans (random retunes + reactive on-call scaling) act only before this step;
            # in the live window the on-call engineer has just been paged and has not acted yet
            "operators_until": 10**9,
            # optional "evening config" the team applies before the peak: (step, ttl, pool, payment)
            "config_at": -1,
            "config": (300.0, 40.0, 5.0),
            # how often humans retune config in history (1.0 = baseline rates below)
            "retune_rate": 1.0,
        }

    def _params_state(self) -> dict:
        return dict(self.p)

    def _load_params_state(self, state: dict) -> None:
        self.p = dict(state)

    def fault_levers(self, fault: str) -> list[str]:
        return list(self._LEVERS[fault])

    def _on_fault(self, fault) -> None:
        if fault.name == "payment_provider_slowdown":
            self.schedule_event("provider_degradation", fault.start)
        elif fault.name == "bad_deploy_query":
            self.schedule_event("deploy", fault.start)
        elif fault.name == "cache_flush_storm":
            for t in range(fault.start, fault.end, 8):
                self.schedule_event("cache_flush", t)
        elif fault.name == "traffic_surge":
            self.schedule_event("campaign_start", fault.start)

    def _bad_deploy_level(self, t: int) -> float:
        # the bad query's effect starts 3 steps after the deploy (delayed cause)
        return max((f.severity for f in self.faults
                    if f.name == "bad_deploy_query" and f.start + 3 <= t < f.end), default=0.0)

    # ---- one minute ------------------------------------------------------------------------------
    def _step(self, t: int) -> None:
        u = self.rng.random(12)        # fixed number of draws per step => common random numbers
        z = self.rng.normal(size=12)
        m = self.minute_of_day(t)
        g = self.get
        if t == self.p["config_at"]:
            ttl0, pool0, pay0 = self.p["config"]
            self.p["ttl"], self.p["pool_base"], self.p["pay_base"] = ttl0, pool0, pay0

        # random everyday events (observable)
        if 600 <= m <= 1080 and u[0] < 4 / 480:
            self.buf["deploy"][t] = 1.0
        if u[1] < 1.5 / 1440:
            self.buf["cache_flush"][t] = 1.0
        if 660 <= m <= 1200 and u[2] < 0.8 / 540:
            self.buf["campaign_start"][t] = 1.0

        # traffic (exogenous; only events may drive it)
        base = 60 + 200 * _bump(m, 780, 60) + 560 * _bump(m, 1230, 75)
        self.p["traffic_noise"] = 0.92 * self.p["traffic_noise"] + 0.03 * z[0]
        k = self.last_event("campaign_start", t, 60)
        surge = 1.0 + (0.6 * math.exp(-k / 25) if k is not None else 0.0)
        surge *= 1.0 + 0.8 * self.fault_level("traffic_surge", t)
        traffic = self.set("traffic_rps", t, base * math.exp(self.p["traffic_noise"]) * surge)

        # hidden factor: noisy-neighbour host contention (NOT exported)
        if self.p["burst_left"] <= 0 and u[3] < 1 / 1500:
            self.p["burst_left"] = 30
        burst = 0.5 if self.p["burst_left"] > 0 else 0.0
        self.p["burst_left"] -= 1
        c = 0.9 * g("host_contention", t - 1) + 0.02 * z[1] + 0.1 * burst
        c += 0.09 * self.fault_level("host_contention_burst", t)
        c = self.set("host_contention", t, max(c, 0.0))

        # web replicas: autoscaler reacts to CPU two minutes ago (feedback loop) + rare operator overrides
        prev = g("web_replicas", t - 1, 6.0)
        cpu2 = g("web_cpu_pct", t - 2, 50.0)
        if cpu2 > 70:      # scale out quickly towards ~60% CPU
            new = prev + min(3, max(1, math.ceil(prev * cpu2 / 60.0 - prev)))
        elif cpu2 < 40:    # scale in slowly (hysteresis band 40-70%)
            new = prev - 1
        else:
            new = prev
        humans = t < self.p["operators_until"]
        # change freeze before the peak: no random retunes after the evening config is applied
        retunes = humans and (self.p["config_at"] < 0 or t < self.p["config_at"])
        if retunes and u[4] < self.p["retune_rate"] / 900:
            new += int(np.floor(z[2] * 3))
        reps = self.set("web_replicas", t, float(min(max(round(new), 2), 30)))

        cpu = 100.0 * traffic / (reps * PER_REPLICA_RPS) * (1 + 0.9 * c) + 2.0 * z[3]
        cpu = self.set("web_cpu_pct", t, min(max(cpu, 3.0), 100.0))

        # cache: operators occasionally retune TTL
        if retunes and u[5] < self.p["retune_rate"] / 500:
            self.p["ttl"] = float(self.rng_choice([60, 120, 300, 600], u[6]))
        ttl = self.set("cache_ttl_s", t, self.p["ttl"])
        hit = 0.95 * (1 - math.exp(-g("cache_ttl_s", t - 1, ttl) / 200.0))
        k = self.last_event("cache_flush", t, 40)
        if k is not None:
            hit *= 1 - 0.85 * math.exp(-k / 7)
        hit = self.set("cache_hit_rate", t, min(max(hit + 0.01 * z[4], 0.01), 0.99))

        # DB pool: random retunes + reactive on-call scaling 3 min after latency spikes, slow decay
        pool = g("db_pool_size", t - 1, self.p["pool_base"])
        if t == self.p["config_at"]:
            pool = self.p["pool_base"]
        if retunes and u[7] < self.p["retune_rate"] / 450:
            self.p["pool_base"] = float(self.rng_choice([20, 30, 40, 60, 80], u[6]))
            pool = self.p["pool_base"]
        db3 = g("db_latency_ms", t - 3, 30.0)
        if not humans:
            pass
        elif db3 > 250 and u[8] < 0.25:
            pool = min(pool + 20, 120)
        elif db3 < 60 and pool > self.p["pool_base"] and u[8] < 1 / 40:
            pool = max(pool - 10, self.p["pool_base"])
        pool = self.set("db_pool_size", t, pool)

        load = g("traffic_rps", t - 1, traffic) * (1 - g("cache_hit_rate", t - 1, hit))
        load *= 1 + 3.0 * self._bad_deploy_level(t)
        util = load / (g("db_pool_size", t - 1, pool) * DB_RPS_PER_CONN)
        db = (8 + 20 * _queue(util, 0.97)) * (1 + 1.2 * c) * math.exp(0.06 * z[5])
        db = self.set("db_latency_ms", t, db)

        # payment replicas: random retunes + reactive scaling 3 min after payment latency spikes
        pr = g("payment_replicas", t - 1, self.p["pay_base"])
        if t == self.p["config_at"]:
            pr = self.p["pay_base"]
        if retunes and u[9] < self.p["retune_rate"] / 350:
            self.p["pay_base"] = float(self.rng_choice([3, 4, 5, 6, 7], u[6]))
            pr = self.p["pay_base"]
        pay3 = g("payment_latency_ms", t - 3, 150.0)
        if not humans:
            pass
        elif pay3 > 450 and u[10] < 0.3:
            pr = min(pr + 2, 12)
        elif pay3 < 220 and pr > self.p["pay_base"] and u[10] < 1 / 30:
            pr = max(pr - 1, self.p["pay_base"])
        pr = self.set("payment_replicas", t, pr)

        degr = 1 + 0.8 * self.fault_level("payment_provider_slowdown", t)
        cap = g("payment_replicas", t - 1, pr) * PAY_RPS_PER_REPLICA / degr
        rho = CHECKOUT_SHARE * g("traffic_rps", t - 1, traffic) / cap
        pay = (60 + 40 * _queue(rho, 0.95)) * math.exp(0.05 * z[6])
        if self.rewired("payment_on_web_hosts", t):   # payment now shares CPU with the web tier
            pay += 4.0 * max(0.0, g("web_cpu_pct", t - 1, cpu) - 30.0)
        pay = self.set("payment_latency_ms", t, pay)

        # user-facing p99 and errors
        cpu_term = 15 * _queue(cpu / 100.0, 0.95)
        p99 = (40 + 0.9 * pay + 1.2 * db + cpu_term) * math.exp(0.04 * z[7])
        self.set("p99_latency_ms", t, p99)
        p99_1 = g("p99_latency_ms", t - 1, p99)
        err = 0.15 + 3.5 / (1 + math.exp(-(p99_1 - 950) / 70)) + 0.004 * max(0.0, g("db_latency_ms", t - 1, db) - 150)
        self.set("error_rate_pct", t, max(err + 0.05 * z[8], 0.0))

    @staticmethod
    def rng_choice(options: list[float], u: float) -> float:
        return options[min(int(u * len(options)), len(options) - 1)]

    # ---- ground truth ----------------------------------------------------------------------------
    def _truth(self) -> TrueGraph:
        E = TrueEdge
        return TrueGraph(
            latent=["host_contention"],
            edges=[
                E("campaign_start", "traffic_rps", 0, "campaign surge, decays over ~25 min"),
                E("traffic_rps", "traffic_rps", 1, "autocorrelated demand"),
                E("traffic_rps", "web_cpu_pct", 0),
                E("web_replicas", "web_cpu_pct", 0, "more pods, less CPU each"),
                E("web_cpu_pct", "web_replicas", 2, "autoscaler feedback"),
                E("web_replicas", "web_replicas", 1),
                E("cache_ttl_s", "cache_hit_rate", 1),
                E("cache_flush", "cache_hit_rate", 0),
                E("traffic_rps", "db_latency_ms", 1),
                E("cache_hit_rate", "db_latency_ms", 1),
                E("db_pool_size", "db_latency_ms", 1),
                E("deploy", "db_latency_ms", 3, "bad deploys only"),
                E("db_latency_ms", "db_pool_size", 3, "on-call reaction"),
                E("db_pool_size", "db_pool_size", 1),
                E("traffic_rps", "payment_latency_ms", 1),
                E("payment_replicas", "payment_latency_ms", 1),
                E("provider_degradation", "payment_latency_ms", 0),
                E("payment_latency_ms", "payment_replicas", 3, "on-call reaction"),
                E("payment_replicas", "payment_replicas", 1),
                E("web_cpu_pct", "p99_latency_ms", 0),
                E("db_latency_ms", "p99_latency_ms", 0),
                E("payment_latency_ms", "p99_latency_ms", 0),
                E("p99_latency_ms", "error_rate_pct", 1),
                E("db_latency_ms", "error_rate_pct", 1),
                E("host_contention", "web_cpu_pct", 0, "hidden"),
                E("host_contention", "db_latency_ms", 0, "hidden"),
            ],
        )


# ---- scenarios ------------------------------------------------------------------------------------
# 7 days of history: with 3 days, rarely-changed levers (replica counts) were not identifiable on 2 of 3
# seeds; with 7 days the payment lever is found on all tested seeds (measured 3 Dec, see DECISIONS.md).
HISTORY_STEPS = 7 * 1440
N_HISTORY_FAULTS = 15
SCENARIOS: dict[str, Scenario] = {
    s.id: s
    for s in [
        Scenario("payment_slowdown_dinner", "Payment slowdown at dinner rush",
                 "The payment provider degrades at 20:00 on the busiest evening.",
                 "payment_provider_slowdown", seed=7, start_minute_of_day=20 * 60 - 10,
                 history_steps=HISTORY_STEPS, n_history_faults=N_HISTORY_FAULTS),
        Scenario("bad_deploy", "Bad deploy before dinner",
                 "A deploy ships a slow query at 19:30; DB latency climbs three minutes later.",
                 "bad_deploy_query", seed=11, start_minute_of_day=19 * 60 + 20,
                 history_steps=HISTORY_STEPS, n_history_faults=N_HISTORY_FAULTS),
        Scenario("cache_storm", "Cache flush storm",
                 "A misconfigured job flushes the cache every 8 minutes during the evening peak.",
                 "cache_flush_storm", seed=23, start_minute_of_day=20 * 60 + 20,
                 history_steps=HISTORY_STEPS, n_history_faults=N_HISTORY_FAULTS),
    ]
}


# evening config applied 4 h before the fault: (cache_ttl_s, db_pool_size, payment_replicas)
EVENING_CONFIG = {
    "payment_slowdown_dinner": (300.0, 60.0, 5.0),   # healthy: only the payment path will break
    "bad_deploy": (300.0, 40.0, 5.0),                # tight DB headroom
    "cache_storm": (300.0, 40.0, 5.0),
}


def _history_faults(sim: StructuralSimulator, sc: Scenario) -> None:
    """Past incidents during the history window (give the ML baseline something to learn)."""
    rng = np.random.default_rng(sc.seed + 10_000)
    peaks = [780, 1230]
    taken: list[int] = []
    tries = 0
    while len(taken) < sc.n_history_faults and tries < 500:
        tries += 1
        day = rng.integers(0, max(sc.history_steps // 1440, 1) + 1)
        centre = peaks[rng.integers(0, 2)] + int(rng.normal(0, 45))
        t = day * 1440 + centre - sc.start_minute_of_day
        if not 60 <= t <= sc.history_steps - 420 or any(abs(t - x) < 180 for x in taken):
            continue
        taken.append(int(t))
        name = sim.FAULTS[rng.integers(0, len(sim.FAULTS))]
        sim.inject_fault(name, at=int(t), duration=int(rng.integers(40, 90)), severity=float(rng.uniform(0.8, 1.2)))


PEAKS = (13 * 60, 20 * 60 + 30)    # lunch and dinner rush: when incidents hurt
PEAK_WEIGHTS = (0.25, 0.75)


def scoreboard_base(seed: int) -> tuple[CloudCheckoutSim, int]:
    """A fresh 7-day history (with past incidents), ready for random incidents after it."""
    sc = Scenario("scoreboard", "Scoreboard base", "", "payment_provider_slowdown", seed=seed,
                  history_steps=HISTORY_STEPS, n_history_faults=N_HISTORY_FAULTS, start_minute_of_day=0)
    sim = CloudCheckoutSim(start_minute_of_day=0)
    sim.reset(seed)
    sim.p["operators_until"] = sc.history_steps
    sim.p["config_at"] = sc.history_steps - 240
    sim.p["config"] = (300.0, 50.0, 5.0)
    _history_faults(sim, sc)
    sim.run_until(sc.history_steps)
    return sim, sc.history_steps


def build_scenario(scenario_id: str, seed: int | None = None) -> tuple[CloudCheckoutSim, Scenario, int]:
    """Create a simulator with history incidents and the scenario's fault scheduled.

    Returns (sim, scenario, fault_start). The sim is reset but not yet run.
    """
    if scenario_id not in SCENARIOS:
        raise KeyError(f"unknown scenario '{scenario_id}'. Known: {list(SCENARIOS)}")
    sc = SCENARIOS[scenario_id]
    sim = CloudCheckoutSim(start_minute_of_day=sc.start_minute_of_day)
    sim.reset(sc.seed if seed is None else seed)
    sim.p["operators_until"] = sc.history_steps
    sim.p["config_at"] = sc.history_steps - 240
    sim.p["config"] = EVENING_CONFIG.get(sc.id, (300.0, 40.0, 5.0))
    _history_faults(sim, sc)
    fault_start = sc.history_steps + sc.fault_delay
    sim.inject_fault(sc.fault, at=fault_start, duration=sc.fault_duration, severity=sc.severity)
    return sim, sc, fault_start


def main() -> None:
    ap = argparse.ArgumentParser(description="Run a cloud checkout scenario and export the observed data.")
    ap.add_argument("--scenario", default="payment_slowdown_dinner", choices=list(SCENARIOS))
    ap.add_argument("--after", type=int, default=120, help="steps to run after the history window")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--plot", type=Path, default=None)
    args = ap.parse_args()

    sim, sc, fault_start = build_scenario(args.scenario)
    sim.run_until(sc.history_steps + args.after)
    df = sim.history()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(args.out)
    fail = sim.failing()
    print(f"{sc.id}: {len(df)} steps, failure rate {fail.mean():.3%} overall, "
          f"{fail[sc.history_steps:].mean():.1%} after history; fault at step {fault_start}")
    if args.plot:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        w = df.iloc[-720:]
        fig, axes = plt.subplots(5, 1, figsize=(11, 9), sharex=True)
        for ax, col in zip(axes, ["traffic_rps", "payment_replicas", "payment_latency_ms", "p99_latency_ms",
                                  "error_rate_pct"]):
            ax.plot(w.index, w[col], lw=1)
            ax.set_ylabel(col, fontsize=8)
        axes[3].axhline(800, color="red", lw=0.8)
        fig.tight_layout()
        args.plot.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(args.plot, dpi=110)
        print(f"plot written to {args.plot}")


if __name__ == "__main__":
    main()
