"""Heterogeneous uploads: an event log beside the readings, and readings sampled at different rates.

Monitoring data rarely arrives as one tidy table. Deploys, alarms and shift changes are logged as rows of
(time, event) at irregular moments; some sensors report every minute and others every five or fifteen. Both are
turned into the one grid the engine works on, before cleaning:

* events: each log row becomes a 1 in that event's column at the step that contains its time (0 elsewhere).
  Names match the spec's event ids or labels, case-insensitively; unknown names are reported, not guessed.
* slow columns: a column whose own readings are spaced more than 1.5 steps apart is held at its last reading
  until the next one (what the sensor last said), up to its own spacing; longer gaps stay missing.
"""
from __future__ import annotations

import pandas as pd

from causaltwin.api.session import ApiError
from causaltwin.engine.spec import SystemSpec

EVENT_NAMES = ("event", "events", "name", "type", "kind")


def merge_event_log(df: pd.DataFrame, log: pd.DataFrame, spec: SystemSpec) -> tuple[pd.DataFrame, list[str]]:
    """Add the log's events to the readings (both indexed by time)."""
    if not isinstance(df.index, pd.DatetimeIndex) or not isinstance(log.index, pd.DatetimeIndex):
        raise ApiError(422, "event_log_needs_time", "An event log needs a time column in both files.",
                       hint="Give the readings and the event log a time column (ISO times).")
    col = next((c for c in log.columns if c.lower() in EVENT_NAMES), log.columns[0] if len(log.columns) else None)
    if col is None:
        raise ApiError(422, "invalid_event_log", "The event log has no event column.",
                       hint="Use two columns: time, event.")
    by_name = {e.id.lower(): e.id for e in spec.events} | {e.label.lower(): e.id for e in spec.events}
    step = pd.Timedelta(spec.time_step)
    out = df.copy()
    for e in spec.events:
        if e.id not in out.columns:
            out[e.id] = 0.0
    names = log[col].astype(str).str.strip()
    unknown = sorted({n for n in names if n.lower() not in by_name})
    out = out.sort_index()
    start, end = out.index.min(), out.index.max()
    placed = outside = 0
    for t, n in zip(log.index, names, strict=True):
        eid = by_name.get(n.lower())
        if eid is None:
            continue
        if t < start or t > end + step:
            outside += 1
            continue
        k = int(out.index.searchsorted(t, side="right")) - 1   # the reading at or just before the event
        out.iloc[max(k, 0), out.columns.get_loc(eid)] = 1.0
        placed += 1
    notes = [f"event log: placed {placed} events on the grid"]
    if unknown:
        notes.append(f"event log: {len(unknown)} event names not in the system and ignored: {', '.join(unknown[:5])}"
                     + ("…" if len(unknown) > 5 else ""))
    if outside:
        notes.append(f"event log: {outside} events fall outside the readings' time range and were ignored")
    return out, notes


def hold_slow_columns(df: pd.DataFrame, spec: SystemSpec) -> tuple[pd.DataFrame, list[str]]:
    """Columns sampled less often than the time step: hold each reading until the next (within its own spacing)."""
    if not isinstance(df.index, pd.DatetimeIndex) or len(df) < 3:
        return df, []
    step = pd.Timedelta(spec.time_step)
    grid_spacing = pd.Series(df.index).diff().median()
    if pd.isna(grid_spacing) or grid_spacing > step * 1.5:
        return df, []   # the table itself is coarse: ingest reports that
    out, notes = df.copy(), []
    for v in spec.variables:
        if v.id not in out.columns or v.role == "controllable":
            continue
        s = pd.to_numeric(out[v.id], errors="coerce")
        seen = s.dropna()
        if len(seen) < 3:
            continue
        own = pd.Series(seen.index).diff().median()
        if own > step * 1.5:
            limit = max(1, round(own / grid_spacing) - 1)
            out[v.id] = s.ffill(limit=limit)
            notes.append(f"'{v.id}' is read every {own}; each reading is held until the next")
    return out, notes
