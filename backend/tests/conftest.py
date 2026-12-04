"""Tests never write to the real store of uploaded systems."""
import tempfile
from pathlib import Path

from causaltwin.api.settings import settings

settings.store_dir = Path(tempfile.mkdtemp(prefix="causaltwin-store-"))
