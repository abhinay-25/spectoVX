"""The "normal ML" baseline: a strong predictive model + SHAP, used the way a team typically would.

It predicts failure well. Its recommended fix is what a team would derive from it: take the most important
variable they can control and move it in the direction the model says lowers predicted risk. That step is
where prediction and causation part ways, and the comparison makes it visible.
"""
from __future__ import annotations

import warnings
from dataclasses import dataclass

import lightgbm as lgb
import numpy as np
import pandas as pd
import shap
from sklearn.metrics import roc_auc_score

from causaltwin.engine.ingest import Prepared
from causaltwin.engine.spec import SystemSpec


@dataclass
class BaselineFix:
    var: str
    from_value: float
    to_value: float
    cost: float
    risk_before: float
    risk_after: float
    method: str            # "model_search" (predictive what-if) or "shap_direction" (reading the SHAP plot)


@dataclass
class Baseline:
    auc: float
    shap_ranking: list[dict]
    naive_fix: BaselineFix | None
    features: list[str]
    model: object


def _features(prep: Prepared, max_lag: int) -> pd.DataFrame:
    raw = prep.raw
    cols = {}
    for c in raw.columns:
        for lag in range(max_lag + 1):
            cols[f"{c}__l{lag}"] = raw[c].shift(lag)
    return pd.DataFrame(cols, index=raw.index)


def _labels(spec: SystemSpec, prep: Prepared, horizon: int) -> pd.Series:
    fail = np.zeros(len(prep.raw), dtype=bool)
    for cond in spec.failure.any_of:
        fail |= cond.holds(prep.raw[cond.var].to_numpy())
    s = pd.Series(fail.astype(int), index=prep.raw.index)
    # failure at any point in the next `horizon` steps (not including now)
    return s[::-1].rolling(horizon, min_periods=1).max()[::-1].shift(-1)


def _base_var(feature: str) -> str:
    return feature.rsplit("__l", 1)[0]


def fit_baseline(spec: SystemSpec, prep: Prepared, seed: int = 0, shap_rows: int = 2000) -> Baseline:
    horizon = spec.failure.horizon_steps
    X = _features(prep, spec.rules.max_lag)
    y = _labels(spec, prep, horizon)
    ok = X.notna().all(axis=1) & y.notna()
    X, y = X[ok], y[ok].astype(int)
    n = len(y)
    cut, es = int(n * 0.8), int(n * 0.7)
    params = {"n_estimators": 600, "learning_rate": 0.05, "num_leaves": 31, "min_child_samples": 10, "subsample": 0.8,
                  "subsample_freq": 1, "colsample_bytree": 0.8, "random_state": seed, "verbose": -1, "n_jobs": 1}
    if y.nunique() < 2 or y.sum() < 10:
        raise ValueError("not enough failures in history to train a predictive baseline")
    model = lgb.LGBMClassifier(**params)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        if y[:es].nunique() == 2 and y[es:cut].nunique() == 2:
            model.fit(X[:es], y[:es], eval_set=[(X[es:cut], y[es:cut])],
                      callbacks=[lgb.early_stopping(50, verbose=False)])
            best = model.best_iteration_ or params["n_estimators"]
        else:  # no failures in the early-stopping slice: use a fixed, modest number of trees
            model = lgb.LGBMClassifier(**{**params, "n_estimators": 200}).fit(X[:cut], y[:cut])
            best = 200
    test_ok = y[cut:].nunique() > 1
    auc = float(roc_auc_score(y[cut:], model.predict_proba(X[cut:])[:, 1])) if test_ok else float("nan")
    # refit on everything up to the end with the chosen number of trees
    model = lgb.LGBMClassifier(**{**params, "n_estimators": best}).fit(X, y)

    rng = np.random.default_rng(seed)
    idx = np.sort(rng.choice(len(X), size=min(shap_rows, len(X)), replace=False))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        sv = shap.TreeExplainer(model).shap_values(X.iloc[idx])
    sv = sv[1] if isinstance(sv, list) else sv
    sample = X.iloc[idx]
    # direction a team reads from the SHAP dependence plot: do higher values push predicted risk up or down?
    direction = {}
    for k, col in enumerate(X.columns):
        if col.endswith("__l0") and sample[col].std() > 0 and np.std(sv[:, k]) > 0:
            direction[_base_var(col)] = float(np.sign(np.corrcoef(sample[col], sv[:, k])[0, 1]))
    imp = pd.Series(np.abs(sv).mean(axis=0), index=X.columns).groupby(_base_var).sum()
    imp = imp / imp.sum()
    controllable = {v.id for v in spec.controllables}
    ranking = [{"var": v, "importance": round(float(s), 4), "controllable": v in controllable}
               for v, s in imp.sort_values(ascending=False).items()]
    fix = _naive_fix(spec, model, X.iloc[[-1]].copy(), ranking, direction)
    return Baseline(round(auc, 4), ranking, fix, list(X.columns), model)


def _naive_fix(spec: SystemSpec, model, row: pd.DataFrame, ranking: list[dict],
               direction: dict[str, float]) -> BaselineFix | None:
    """Move the top-SHAP controllable within its bounds/max step to minimise the model's predicted risk.

    If the predictive model is flat around the current state, fall back to how teams read SHAP plots:
    if higher values go with higher risk, lower it by the maximum allowed step; otherwise raise it.
    """
    top = next((r["var"] for r in ranking if r["controllable"]), None)
    if top is None:
        return None
    v = spec.var(top)
    lo, hi = v.bounds
    current = float(row[f"{top}__l0"].iloc[0])
    step = v.max_step_change or (hi - lo)
    grid = np.linspace(max(lo, current - step), min(hi, current + step), 25)
    if v.dtype == "int":
        grid = np.unique(np.round(grid))
    lag_cols = [c for c in row.columns if _base_var(c) == top]
    base_risk = float(model.predict_proba(row)[:, 1][0])
    best_val, best_risk = current, base_risk
    for g in grid:
        r = row.copy()
        r[lag_cols] = g  # "as if it had been set to g": all of its recent values become g
        p = float(model.predict_proba(r)[:, 1][0])
        if p < best_risk - 1e-6:
            best_val, best_risk = float(g), p
    method = "model_search"
    if best_val == current:
        sign = direction.get(top, 1.0)
        target = current - step if sign > 0 else current + step
        best_val = float(np.clip(round(target) if v.dtype == "int" else target, lo, hi))
        r = row.copy()
        r[lag_cols] = best_val
        best_risk = float(model.predict_proba(r)[:, 1][0])
        method = "shap_direction"
    cost = v.cost_per_unit * abs(best_val - current) / v.range
    return BaselineFix(top, current, best_val, round(cost, 4), round(base_risk, 3), round(best_risk, 3), method)


def compare(baseline: Baseline, causal_lever: str | None) -> dict:
    ml_lever = baseline.naive_fix.var if baseline.naive_fix else None
    return {"ml_lever": ml_lever, "causal_lever": causal_lever, "agree": ml_lever == causal_lever,
            "ml_top_variable": baseline.shap_ranking[0]["var"] if baseline.shap_ranking else None}
