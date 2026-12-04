"""Event logs and mixed sampling rates in an upload."""
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from causaltwin.api import main
from causaltwin.api.heterogeneous import hold_slow_columns, merge_event_log
from causaltwin.api.settings import settings
from causaltwin.engine.spec import load_spec

SPEC = """
id: het
name: Het
time_step: 1min
variables:
  - {id: load, label: Load, role: exogenous}
  - {id: knob, label: Knob, role: controllable, bounds: [0, 10], cost_per_unit: 1}
  - {id: temp, label: Temperature, role: measured}
  - {id: slow, label: Slow sensor, role: measured}
events:
  - {id: deploy, label: Deploy, effect_window: 10}
failure:
  label: Hot
  any_of: [{var: temp, op: ">", value: 9}]
"""


def _frames(n=3000):
    rng = np.random.default_rng(0)
    t = pd.date_range("2026-12-01", periods=n, freq="1min")
    knob = np.repeat(rng.integers(0, 10, n // 100 + 1), 100)[:n].astype(float)
    temp = 0.5 * knob + rng.normal(0, 0.5, n)
    df = pd.DataFrame({"load": rng.normal(5, 1, n), "knob": knob, "temp": temp, "slow": np.nan}, index=t)
    df.loc[df.index[::5], "slow"] = temp[::5]           # a sensor read every 5 minutes
    log = pd.DataFrame({"event": ["Deploy", "deploy", "reboot", "DEPLOY"]},
                       index=pd.to_datetime(["2026-12-01 01:00:20", "2026-12-01 10:00:59", "2026-12-01 11:00:00",
                                             "2027-01-01 00:00:00"]))
    return df, log


def test_event_log_is_placed_on_the_grid_and_unknown_names_reported():
    spec = load_spec(SPEC)
    df, log = _frames()
    out, notes = merge_event_log(df, log, spec)
    hits = out.index[out["deploy"] == 1].strftime("%H:%M").tolist()
    assert hits == ["01:00", "10:00"]
    assert any("reboot" in n for n in notes) and any("outside" in n for n in notes)


def test_slow_sensor_is_held_between_readings_not_dropped():
    spec = load_spec(SPEC)
    df, _ = _frames()
    out, notes = hold_slow_columns(df, spec)
    assert out["slow"].isna().sum() == 0 and any("slow" in n for n in notes)
    assert out["temp"].equals(df["temp"])


@pytest.fixture(scope="module")
def client():
    settings.preload_demo = False
    settings.n_boot = 0
    with TestClient(main.app) as c:
        yield c


def test_upload_with_an_event_log(client):
    assert client.post("/api/v1/systems", content=SPEC).status_code == 200
    df, log = _frames()
    files = {"file": ("r.csv", df.rename_axis("time").reset_index().to_csv(index=False).encode(), "text/csv"),
             "events": ("e.csv", log.rename_axis("time").reset_index().to_csv(index=False).encode(), "text/csv")}
    r = client.post("/api/v1/systems/het/data", files=files)
    assert r.status_code == 200, r.text
    w = " ".join(r.json()["warnings"])
    assert "placed 2 events" in w and "held until the next" in w


def test_an_uploaded_system_survives_a_restart(client):
    """Spec and cleaned data are stored; after a restart the system is known again and a session can be rebuilt."""
    from causaltwin.api.main import SYSTEMS, load_systems
    assert client.post("/api/v1/systems", content=SPEC.replace("id: het", "id: het_keep")).status_code == 200
    df, _ = _frames()
    up = client.post("/api/v1/systems/het_keep/data",
                     files={"file": ("r.csv", df.rename_axis("time").reset_index().to_csv(index=False).encode(), "text/csv")})
    assert up.status_code == 200
    SYSTEMS.pop("het_keep")          # what a restart forgets
    load_systems()
    assert "het_keep" in SYSTEMS
    r = client.post("/api/v1/systems/het_keep/sessions", json={"scenario_id": "your-data"})
    assert r.status_code == 200 and r.json()["session_id"] != up.json()["session_id"]
    none = client.post("/api/v1/systems/het/sessions", json={"scenario_id": "your-data"})
    assert none.status_code in (200, 404)
