"""CNC machining cell simulator. One step = 1 minute. Second domain: same engine, different physics.

HIDDEN GROUND TRUTH lives here. Traps:
1. Symptom trap: vibration predicts trips best, but it is an effect of spindle heat (and speed, tool wear).
2. Reactive-operator trap: operators slow the spindle when it vibrates, so a slow spindle "goes with" trips.
3. Hidden factor: coolant pump health (not exported) decides how well coolant cools.
"""
from __future__ import annotations

import argparse
import math
from pathlib import Path
from typing import ClassVar

import numpy as np

from causaltwin.engine.spec import SystemSpec, load_spec
from causaltwin.sim.base import Scenario, StructuralSimulator, TrueEdge, TrueGraph

SPEC_PATH = Path(__file__).resolve().parents[5] / "specs" / "factory_cell.yaml"
HISTORY_STEPS = 7 * 1440
N_HISTORY_FAULTS = 12


def _bump(m: int, centre: float, width: float) -> float:
    d = min(abs(m - centre), 1440 - abs(m - centre))
    return math.exp(-0.5 * (d / width) ** 2)


class FactoryCellSim(StructuralSimulator):
    LATENT = ("pump_health",)
    FAULTS = ("pump_degradation", "ambient_heatwave", "dull_tool")
    FAULT_LABELS: ClassVar[dict[str, str]] = {
        "pump_degradation": "Coolant pump wears out (hidden)",
        "ambient_heatwave": "Heatwave on the shop floor",
        "dull_tool": "Tool goes dull",
    }
    _LEVERS: ClassVar[dict[str, list[str]]] = {
        "pump_degradation": ["coolant_flow_lpm", "spindle_speed_rpm", "feed_rate"],
        "ambient_heatwave": ["coolant_flow_lpm", "spindle_speed_rpm", "feed_rate"],
        "dull_tool": ["spindle_speed_rpm", "feed_rate"],
    }

    def __init__(self, spec: SystemSpec | None = None, **kw):
        super().__init__(spec or load_spec(SPEC_PATH), **kw)

    def _init_params(self) -> None:
        self.p = {"amb_noise": 0.0, "speed": 9000.0, "feed": 0.2, "coolant": 14.0, "operators_until": 10**9,
                  "next_tool_change": 360,
                  # production-run config applied before the scenario (then no job changes: a long run)
                  "config_at": -1, "config": (9000.0, 0.2, 12.0)}

    def _params_state(self) -> dict:
        return dict(self.p)

    def _load_params_state(self, state: dict) -> None:
        self.p = dict(state)

    def fault_levers(self, fault: str) -> list[str]:
        return list(self._LEVERS[fault])

    def _on_fault(self, fault) -> None:
        pass  # none of these faults announces itself with an event: the engine must infer them

    def _step(self, t: int) -> None:
        u = self.rng.random(10)
        z = self.rng.normal(size=10)
        g = self.get
        m = self.minute_of_day(t)
        humans = t < self.p["operators_until"]

        if t == self.p["config_at"]:
            self.p["speed"], self.p["feed"], self.p["coolant"] = self.p["config"]
        frozen = self.p["config_at"] >= 0 and t >= self.p["config_at"]
        # events: new jobs (~every 45 min) and scheduled tool changes
        if humans and not frozen and u[0] < 1 / 45:
            self.buf["job_change"][t] = 1.0
            self.p["speed"] = float(6000 + 500 * int(u[1] * 11))
            self.p["feed"] = round(0.10 + 0.05 * int(u[2] * 5), 2)
            self.p["coolant"] = float([10, 14, 18, 22][int(u[3] * 4)])
        if t >= self.p["next_tool_change"] or g("tool_wear", t - 1, 0) > 90:
            self.buf["tool_change"][t] = 1.0
            self.p["next_tool_change"] = t + 360

        # shop temperature: afternoon peak + slow noise (+ heatwave)
        self.p["amb_noise"] = 0.95 * self.p["amb_noise"] + 0.1 * z[0]
        amb = 27 + 5 * _bump(m, 900, 240) + self.p["amb_noise"] + 9 * self.fault_level("ambient_heatwave", t)
        amb = self.set("ambient_temp_c", t, amb)

        # hidden: coolant pump health
        h = g("pump_health", t - 1, 1.0)
        h = h + 0.002 * (1 - h) + 0.002 * z[1]
        if self.fault_level("pump_degradation", t):
            h *= 1 - 0.03 * self.fault_level("pump_degradation", t)
        h = self.set("pump_health", t, float(np.clip(h, 0.35, 1.0)))

        # operators (history only): slow the spindle when it vibrates, add coolant when it runs hot
        if humans and g("vibration_mm_s", t - 2, 0) > 6.0 and u[4] < 0.3:
            self.p["speed"] = max(3000.0, self.p["speed"] - 1500)
        if humans and g("spindle_temp_c", t - 2, 0) > 72 and u[5] < 0.2:
            self.p["coolant"] = min(30.0, self.p["coolant"] + 6)
        speed = self.set("spindle_speed_rpm", t, self.p["speed"])
        feed = self.set("feed_rate", t, self.p["feed"])
        cool = self.set("coolant_flow_lpm", t, self.p["coolant"])

        # spindle temperature relaxes towards an equilibrium set one minute earlier
        heat = 0.004 * g("spindle_speed_rpm", t - 1, speed) * g("feed_rate", t - 1, feed) / 0.2
        cooling = 1.4 * g("coolant_flow_lpm", t - 1, cool) * g("pump_health", t - 1, h)
        t_eq = amb + heat - cooling + 21
        temp_prev = g("spindle_temp_c", t - 1, t_eq)
        temp = self.set("spindle_temp_c", t, temp_prev + 0.3 * (t_eq - temp_prev) + 0.4 * z[2])

        # tool wear: grows with cutting work and heat; reset by a tool change
        if self.event("tool_change", t):
            wear = 2.0
        else:
            wear = g("tool_wear", t - 1, 10.0) + 0.02 * (g("spindle_speed_rpm", t - 1, speed) / 9000) \
                * (g("feed_rate", t - 1, feed) / 0.2) * (1 + max(0.0, g("spindle_temp_c", t - 1, temp) - 70) / 10)
        if self.fault_level("dull_tool", t) and not self.event("tool_change", t):
            wear = max(wear, 75.0 * self.fault_level("dull_tool", t))
        wear = self.set("tool_wear", t, min(wear, 100.0))

        # vibration: a symptom of heat, speed and wear
        vib = 1.2 + 0.00025 * speed + 0.18 * max(0.0, g("spindle_temp_c", t - 1, temp) - 60) \
            * (1 + g("tool_wear", t - 1, wear) / 100) + 0.15 * z[3]
        self.set("vibration_mm_s", t, max(vib, 0.0))

    def _truth(self) -> TrueGraph:
        E = TrueEdge
        return TrueGraph(latent=["pump_health"], edges=[
            E("ambient_temp_c", "spindle_temp_c", 0),
            E("spindle_speed_rpm", "spindle_temp_c", 1),
            E("feed_rate", "spindle_temp_c", 1),
            E("coolant_flow_lpm", "spindle_temp_c", 1),
            E("spindle_temp_c", "spindle_temp_c", 1),
            E("spindle_temp_c", "vibration_mm_s", 1),
            E("spindle_speed_rpm", "vibration_mm_s", 0),
            E("tool_wear", "vibration_mm_s", 1),
            E("spindle_speed_rpm", "tool_wear", 1),
            E("feed_rate", "tool_wear", 1),
            E("spindle_temp_c", "tool_wear", 1),
            E("tool_wear", "tool_wear", 1),
            E("tool_change", "tool_wear", 0),
            E("job_change", "spindle_speed_rpm", 0),
            E("job_change", "feed_rate", 0),
            E("job_change", "coolant_flow_lpm", 0),
            E("vibration_mm_s", "spindle_speed_rpm", 2, "operators slow down"),
            E("spindle_temp_c", "coolant_flow_lpm", 2, "operators add coolant"),
            E("pump_health", "spindle_temp_c", 1, "hidden"),
        ])


SCENARIOS: dict[str, Scenario] = {
    s.id: s for s in [
        Scenario("pump_failure_afternoon", "Coolant pump failing in the afternoon heat",
                 "The coolant pump starts losing pressure at 15:00, the hottest time of day.",
                 "pump_degradation", seed=5, start_minute_of_day=15 * 60 - 10, history_steps=HISTORY_STEPS,
                 n_history_faults=N_HISTORY_FAULTS, fault_duration=120),
        Scenario("heatwave", "Heatwave on the shop floor", "The shop is 9 °C hotter than usual from 14:00.",
                 "ambient_heatwave", seed=6, start_minute_of_day=14 * 60 - 10, history_steps=HISTORY_STEPS,
                 n_history_faults=N_HISTORY_FAULTS, fault_duration=120),
    ]
}


def _history_faults(sim: StructuralSimulator, sc: Scenario) -> None:
    rng = np.random.default_rng(sc.seed + 10_000)
    taken: list[int] = []
    while len(taken) < sc.n_history_faults:
        t = int(rng.integers(120, sc.history_steps - 420))
        if any(abs(t - x) < 240 for x in taken):
            continue
        taken.append(t)
        sim.inject_fault(sim.FAULTS[int(rng.integers(0, len(sim.FAULTS)))], at=t,
                         duration=int(rng.integers(60, 120)), severity=float(rng.uniform(0.8, 1.1)))


PEAKS = (14 * 60 + 30, 16 * 60)   # the hot afternoon: when overheating hurts
PEAK_WEIGHTS = (0.5, 0.5)


def scoreboard_base(seed: int) -> tuple[FactoryCellSim, int]:
    sc = Scenario("scoreboard", "Scoreboard base", "", "pump_degradation", seed=seed, history_steps=HISTORY_STEPS,
                  n_history_faults=N_HISTORY_FAULTS, start_minute_of_day=0)
    sim = FactoryCellSim(start_minute_of_day=0)
    sim.reset(seed)
    sim.p["operators_until"] = sc.history_steps
    sim.p["config_at"] = sc.history_steps - 240
    _history_faults(sim, sc)
    sim.run_until(sc.history_steps)
    return sim, sc.history_steps


def build_scenario(scenario_id: str, seed: int | None = None) -> tuple[FactoryCellSim, Scenario, int]:
    if scenario_id not in SCENARIOS:
        raise KeyError(f"unknown scenario '{scenario_id}'. Known: {list(SCENARIOS)}")
    sc = SCENARIOS[scenario_id]
    sim = FactoryCellSim(start_minute_of_day=sc.start_minute_of_day)
    sim.reset(sc.seed if seed is None else seed)
    sim.p["operators_until"] = sc.history_steps
    sim.p["config_at"] = sc.history_steps - 240
    _history_faults(sim, sc)
    fault_start = sc.history_steps + sc.fault_delay
    sim.inject_fault(sc.fault, at=fault_start, duration=sc.fault_duration, severity=sc.severity)
    return sim, sc, fault_start


def main() -> None:
    ap = argparse.ArgumentParser(description="Run a factory cell scenario and export the observed data.")
    ap.add_argument("--scenario", default="pump_failure_afternoon", choices=list(SCENARIOS))
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    sim, sc, _fs = build_scenario(args.scenario)
    sim.run_until(sc.history_steps + 120)
    sim.history().to_csv(args.out)
    f = sim.failing()
    print(f"{sc.id}: failure rate {f.mean():.2%} overall, {f[sc.history_steps:].mean():.0%} after history")


if __name__ == "__main__":
    main()
