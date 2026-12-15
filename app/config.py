import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
_data_env = os.environ.get("AUCTION_DATA_DIR")
DATA_DIR = Path(_data_env).expanduser() if _data_env else BASE_DIR / "data"
DB_PATH = DATA_DIR / "auction.db"
UPLOAD_DIR = DATA_DIR / "uploads"

SECRET_KEY = os.environ.get("AUCTION_SECRET_KEY", "yellampalli-dev-change-in-production")
ADMIN_USER = os.environ.get("ADMIN_USER", "admin")
ADMIN_PASS = os.environ.get("ADMIN_PASS", "admin123")
ADMIN_PIN = os.environ.get("ADMIN_PIN", "2506")

DEFAULT_PURSE = 2_000_000
DEFAULT_BASE = 20_000
DEFAULT_MIN_BID = 1_000
DEFAULT_SQUAD_MIN = 10
DEFAULT_SQUAD_MAX = 16
DEFAULT_SQUAD_TARGET = 11
LOT_SECONDS = 30