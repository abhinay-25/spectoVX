"""Turn raw time-series + events into the clean, standardised matrix discovery works on.

Generic for any spec: aligns to the spec's time step, handles gaps, turns events into 0/1 series,
log-transforms positive skewed variables (multiplicative systems become additive), standardises,
and reports anything that limits what can be learned.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy.stats import skew

from causaltwin.engine.spec import SpecError, SystemSpec

MAX_FFILL = 3
SKEW_FOR_LOG = 0.75


@dataclass
class Prepared:
    names: list[str]
    data: np.ndarray            # standardised, shape (T, N)
    mask: np.ndarray | None     # True = missing / excluded, shape (T, N)
    transforms: dict[str, str]  # column -> "log" | "none"
    means: np.ndarray
    stds: np.ndarray
    index: pd.Index
    raw: pd.DataFrame           # aligned, untransformed values (for SCM and ranges)
    warnings: list[str] = field(default_factory=list)

    def col(self, name: str) -> int:
        return self.names.index(name)

    def transform(self, name: str, values):
        v = np.asarray(values, dtype=float)
        if self.transforms.get(name) == "log":
            v = np.log(np.clip(v, 1e-9, None))
        k = self.col(name)
        return (v - self.means[k]) / self.stds[k]

    def inverse(self, name: str, z):
        k = self.col(name)
        v = np.asarray(z, dtype=float) * self.stds[k] + self.means[k]
        return np.exp(v) if self.transforms.get(name) == "log" else v


def prepare(spec: SystemSpec, df: pd.DataFrame, tau_max: int | None = None) -> Prepared:
    tau_max = tau_max or spec.rules.max_lag
    var_ids = [v.id for v in spec.variables]
    event_ids = [e.id for e in spec.events]
    missing = [c for c in var_ids if c not in df.columns]
    if missing:
        raise SpecError(f"data is missing spec variables {missing}. Provide these columns or remove them from the spec.")
    warnings: list[str] = []
    extra = [c for c in df.columns if c not in var_ids and c not in event_ids]
    if extra:
        warnings.append(f"ignored columns not in the spec: {extra}")

    df = df.copy()
    for ev in event_ids:
        if ev not in df.columns:
            df[ev] = 0
            warnings.append(f"event '{ev}' not in data; assumed it never happened")
    df = df[var_ids + event_ids]

    # align to a regular grid if we have timestamps
    if isinstance(df.index, pd.DatetimeIndex):
        step = pd.Timedelta(spec.time_step)
        full = pd.date_range(df.index.min(), df.index.max(), freq=step)
        if len(full) != len(df) or not df.index.equals(full):
            df = df[~df.index.duplicated()].reindex(full)
    gap = df[var_ids].isna()
    df[var_ids] = df[var_ids].ffill(limit=MAX_FFILL)
    df[event_ids] = df[event_ids].fillna(0).clip(0, 1)
    still_missing = df[var_ids].isna()
    if gap.to_numpy().any():
        n_long = int(still_missing.to_numpy().sum())
        warnings.append(f"filled short gaps (≤{MAX_FFILL} steps); {n_long} values in longer gaps are masked")

    if len(df) < 50 * tau_max:
        raise SpecError(f"only {len(df)} rows; need at least {50 * tau_max} for max_lag {tau_max}. "
                        "Collect more history or lower rules.max_lag.")

    raw = df.astype(float)
    transforms: dict[str, str] = {}
    vals = raw.copy()
    for c in var_ids:
        x = raw[c].dropna()
        if x.nunique() <= 1:
            warnings.append(f"'{c}' is constant in this data; its effects cannot be learned")
        if spec.var(c).role == "controllable" and x.nunique() <= 1:
            warnings.append(f"effect of '{c}' cannot be learned: it never changed. Try a controlled change.")
        elif spec.var(c).role == "controllable" and (x.diff().fillna(0) != 0).sum() < 5:
            warnings.append(f"'{c}' changed fewer than 5 times; its effect estimate will be uncertain")
        if x.min() > 0 and x.nunique() > 2 and float(skew(x)) > SKEW_FOR_LOG:
            transforms[c] = "log"
            vals[c] = np.log(raw[c])
        else:
            transforms[c] = "none"
    for ev in event_ids:
        transforms[ev] = "none"
        if raw[ev].sum() == 0:
            warnings.append(f"event '{ev}' never happens in this data; its effects cannot be learned")

    arr = vals.to_numpy(dtype=float)
    means = np.nanmean(arr, axis=0)
    stds = np.nanstd(arr, axis=0)
    stds[~np.isfinite(stds) | (stds == 0)] = 1.0
    z = (arr - means) / stds
    mask = None
    if still_missing.to_numpy().any():
        mask = np.zeros_like(z, dtype=bool)
        mask[:, : len(var_ids)] = still_missing.to_numpy()
        z = np.where(mask, 0.0, z)
    return Prepared(names=var_ids + event_ids, data=z, mask=mask, transforms=transforms, means=means,
                    stds=stds, index=df.index, raw=raw, warnings=warnings)


def prepare_like(ref: Prepared, df: pd.DataFrame) -> Prepared:
    """Prepare new data with the SAME transforms and scaling as `ref` (so fitted equations still apply).

    Used for live updates: equations are refitted occasionally, but risk and what-ifs must use the latest minute.
    """
    df = df[ref.names].copy()
    raw = df.astype(float)
    vals = raw.copy()
    for c, tr in ref.transforms.items():
        if tr == "log":
            vals[c] = np.log(np.clip(raw[c], 1e-9, None))
    z = (vals.to_numpy(dtype=float) - ref.means) / ref.stds
    mask = None
    if np.isnan(z).any():
        mask = np.isnan(z)
        z = np.where(mask, 0.0, z)
    return Prepared(names=list(ref.names), data=z, mask=mask, transforms=dict(ref.transforms), means=ref.means,
                    stds=ref.stds, index=df.index, raw=raw, warnings=[])
