"""Write the example CSV used by "Your data" (web/public/example-machine-history.csv).

A CNC machining cell's history exported from the factory simulator, ending 40 minutes into a coolant pump
failure, with headers written the way people write them ("Spindle temperature (°C)"), so the upload path is
exercised exactly as a user's own export would be. The hidden pump health is not exported.

Run: cd backend && uv run python ../scripts/make_example_csv.py
"""
from pathlib import Path

from causaltwin.sim.domains import factory_cell

ROWS = 6000
OUT = Path(__file__).resolve().parents[1] / "web" / "public" / "example-machine-history.csv"


def main() -> None:
    sim, _, fault_start = factory_cell.build_scenario("pump_failure_afternoon")
    end = fault_start + 40
    sim.run_until(end)
    df = sim.history(end - ROWS, end)
    names = {}
    for v in sim.spec.variables:
        names[v.id] = f"{v.label} ({v.unit})" if v.unit else v.label
    for e in sim.spec.events:
        names[e.id] = e.label
    df = df[list(names)].rename(columns=names).round(3)
    df.index.name = "Timestamp"
    df.to_csv(OUT)
    print(f"wrote {OUT} ({len(df)} rows, {OUT.stat().st_size // 1024} KB); columns: {list(df.columns)}")


if __name__ == "__main__":
    main()
