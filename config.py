"""Settings: secrets come from .env, business details from shop.json."""
import json
import os
from pathlib import Path

BASE = Path(__file__).resolve().parent


def _load_env(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


_load_env(BASE / ".env")

BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
ADMIN_IDS = {int(x) for x in os.environ.get("ADMIN_IDS", "").replace(" ", "").split(",") if x}
DB_PATH = os.environ.get("DB_PATH", str(BASE / "bookings.db"))

SHOP = json.loads((BASE / "shop.json").read_text(encoding="utf-8"))
SERVICES = {s["id"]: s for s in SHOP["services"]}
MASTERS = {m["id"]: m for m in SHOP["masters"]}
