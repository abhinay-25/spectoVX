"""Write docs/openapi.json from the contract app. Run: cd backend && uv run python ../scripts/export_openapi.py"""
import json
from pathlib import Path

from causaltwin.api.contract_app import build_contract_app

out = Path(__file__).resolve().parents[1] / "docs" / "openapi.json"
out.write_text(json.dumps(build_contract_app().openapi(), indent=2) + "\n", encoding="utf-8")
print(f"wrote {out}")
