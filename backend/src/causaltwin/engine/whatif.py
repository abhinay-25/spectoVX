"""What-if: forecast bands and failure risk with and without an intervention (common random numbers)."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from causaltwin.engine.scm import StructuralModel, risk

DEFAULT_SETTLE = 2


@dataclass
class WhatIf:
    interventions: dict[str, float]
    horizon_steps: int
    forecasts: dict[str, dict[str, list]]
    risk_before: float
    risk_after: float
    extrapolation: list[dict]
    clamped: list[str]
    downstream: list[dict]


# a node whose forecast moves less than this share of its usual spread counts as unaffected
MOVED_SD = 0.1


def downstream(model: StructuralModel, before, after, variables: list[str], settle: int,
               interventions: dict[str, float]) -> list[dict]:
    """How each variable's median forecast over the horizon changes, largest first.

    With common random numbers, a variable the intervention cannot reach comes out exactly unchanged:
    that is what tells a downstream effect from a mere correlation."""
    out = []
    for v in variables:
        if v in interventions:
            continue
        b = float(np.median(before.raw[v][:, settle:].mean(axis=1)))
        a = float(np.median(after.raw[v][:, settle:].mean(axis=1)))
        sd = model.observed_std.get(v, 1.0)
        z = (a - b) / sd
        out.append({"var": v, "before": round(b, 3), "after": round(a, 3), "change_sd": round(z, 3),
                    "moved": abs(z) >= MOVED_SD})
    return sorted(out, key=lambda d: -abs(d["change_sd"]))


def band(values: np.ndarray) -> dict[str, list]:
    return {
        "t": list(range(1, values.shape[1] + 1)),
        "p10": np.percentile(values, 10, axis=0).round(3).tolist(),
        "p50": np.percentile(values, 50, axis=0).round(3).tolist(),
        "p90": np.percentile(values, 90, axis=0).round(3).tolist(),
    }


def extrapolation_report(model: StructuralModel, interventions: dict[str, float]) -> list[dict]:
    out = []
    for var, value in interventions.items():
        lo, hi = model.observed_min[var], model.observed_max[var]
        if value < lo or value > hi:
            out.append({"var": var, "value": float(value), "observed_min": lo, "observed_max": hi})
    return out


def what_if(model: StructuralModel, interventions: dict[str, float], horizon: int | None = None,
            n_samples: int = 200, seed: int = 0, settle: int = DEFAULT_SETTLE,
            variables: list[str] | None = None) -> WhatIf:
    horizon = horizon or model.spec.failure.horizon_steps
    for var, value in interventions.items():
        v = model.spec.var(var)  # raises KeyError for unknown variables
        if v.role != "controllable":
            raise ValueError(f"'{var}' is not controllable; only controllable variables can be set.")
        lo, hi = v.bounds
        if not lo <= value <= hi:
            raise ValueError(f"{var}={value} is outside its allowed range [{lo}, {hi}].")
    before = model.simulate(horizon, {}, n_samples, seed)
    after = model.simulate(horizon, interventions, n_samples, seed)
    variables = variables or [v.id for v in model.spec.variables if v.role != "exogenous"]
    for r in (before, after):   # a signal never seen below zero (latency, a rate) is not forecast below zero
        for v in variables:
            if model.observed_min.get(v, -1.0) >= 0:
                r.raw[v] = np.maximum(r.raw[v], 0.0)
    return WhatIf(
        interventions=dict(interventions), horizon_steps=horizon,
        risk_before=round(risk(before, settle), 3), risk_after=round(risk(after, settle), 3),
        forecasts={v: band(after.raw[v]) for v in variables},
        extrapolation=extrapolation_report(model, interventions), clamped=after.clamped,
        downstream=downstream(model, before, after, variables, min(settle, horizon - 1), interventions),
    )
