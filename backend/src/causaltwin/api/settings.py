"""Runtime settings from environment variables (prefix CAUSALTWIN_)."""
from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CAUSALTWIN_")

    specs_dir: Path = ROOT / "specs"
    cache_dir: Path = ROOT / "backend" / ".cache"
    store_dir: Path = ROOT / "backend" / ".store"
    web_dir: Path | None = None   # a built web app to serve from "/" (one-container deploy)   # uploaded systems (spec + cleaned data), kept across restarts
    results_dir: Path = ROOT / "docs" / "results"
    speed: float = 2.0                 # simulated minutes per real second in live sessions
    n_boot: int = 10                   # bootstrap resamples for the first graph of a session (cached on disk)
    rediscover_every: int = 240        # simulated minutes between automatic re-discovery
    drift_window: int = 360            # recent minutes checked for links that appeared lately (engine/drift.py)
    risk_every: int = 2                # emit a risk estimate every N simulated minutes
    max_upload_rows: int = 20000       # discovery cost grows with history; keep the latest rows
    max_upload_mb: float = 50.0
    idle_pause_s: float = 30.0         # pause a session's live loop when nobody has looked at it for this long
    preload_demo: bool = True          # warm the demo scenario's graph at startup
    allowed_origins: str = "*"
    max_sessions: int = 4


settings = Settings()
