"""Local service paths and versioned API contract."""

import json
import os
from pathlib import Path

ROOT = Path(__file__).parent
SPEC = json.loads((ROOT / "shared/openapi.json").read_text())
FIXTURE = json.loads((ROOT / "shared/fixtures.json").read_text())
DB = os.getenv("CARAVAN_DB", str(ROOT / "demo.sqlite3"))
ITEMS = {
    i["id"]: {**i, "imageUrl": "/assets/" + i["id"] + ".svg"} for i in FIXTURE["items"]
}
OUTFITS = {"moon": "u_seller", "forest": "u_buyer"}
