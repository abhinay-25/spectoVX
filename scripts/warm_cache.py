"""Learn and cache every demo scenario's causal graph ahead of time (run while building the deploy image).

A visitor's first graph then comes from the disk cache (keyed by the data, so nothing is reused for other data)
instead of 30-40 s of discovery. Link re-tests are cached for each domain's opening scenario (they take minutes; for
the other scenarios they run in the background as usual). Kept short so a cloud build finishes in minutes.
Run: cd backend && uv run python ../scripts/warm_cache.py
"""
from __future__ import annotations

import time

from causaltwin.api.main import SIMULATORS, SYSTEMS, load_systems
from causaltwin.api.session import cached_discovery
from causaltwin.api.settings import settings
from causaltwin.engine.ingest import prepare

DEFAULT = {"cloud_checkout": "payment_slowdown_dinner", "factory_cell": "pump_failure_afternoon"}


def main() -> None:
    load_systems()
    for sid, mod in SIMULATORS.items():
        spec = SYSTEMS[sid]
        for sc_id in mod.SCENARIOS:
            t = time.time()
            sim, sc, _ = mod.build_scenario(sc_id, None)
            sim.run_until(sc.history_steps)
            prep = prepare(spec, sim.history().iloc[: sc.history_steps])
            cached_discovery(spec, prep, 0)
            if settings.n_boot and sc_id == DEFAULT.get(sid):   # re-tests are slow: only for each domain's opening scenario
                cached_discovery(spec, prep, settings.n_boot)
            print(f"{sid}/{sc_id}: {time.time() - t:.0f} s", flush=True)


if __name__ == "__main__":
    main()
