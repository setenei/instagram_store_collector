from __future__ import annotations

from pathlib import Path

APP_NAME = "Instagram Store Collector v4"
BASE_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BASE_DIR / "data"
LOG_DIR = BASE_DIR / "logs"
BROWSER_PROFILE_DIR = DATA_DIR / "browser_profile"
STATE_DB_PATH = DATA_DIR / "collector_state.sqlite3"
DEFAULT_EXCEL_PATH = BASE_DIR / "Instagram_Store_Database.xlsx"

DEFAULT_START_ROW = 57
MIN_START_ROW = 2
DEFAULT_BATCH_SIZE = 20
MIN_BATCH_SIZE = 1
MAX_BATCH_SIZE = 100
DEFAULT_DELAY_MIN = 4.0
DEFAULT_DELAY_MAX = 8.0

INSTAGRAM_BASE_URL = "https://www.instagram.com"

DATA_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR.mkdir(parents=True, exist_ok=True)
BROWSER_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
