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
    for var in interventions:
        v = model.spec.var(var)  # raises KeyError for unknown variables
        if v.role != "controllable":
            raise ValueError(f"'{var}' is not controllable; only controllable variables can be set.")
        lo, hi = v.bounds
        if not lo <= interventions[var] <= hi:
            raise ValueError(f"{var}={interventions[var]} is outside its allowed range [{lo}, {hi}].")
    before = model.simulate(horizon, {}, n_samples, seed)
    after = model.simulate(horizon, interventions, n_samples, seed)
    variables = variables or [v.id for v in model.spec.variables if v.role != "exogenous"]
    return WhatIf(
        interventions=dict(interventions), horizon_steps=horizon,
        forecasts={v: band(after.raw[v]) for v in variables},
        risk_before=round(risk(before, settle), 3), risk_after=round(risk(after, settle), 3),
        extrapolation=extrapolation_report(model, interventions), clamped=after.clamped,
    )
