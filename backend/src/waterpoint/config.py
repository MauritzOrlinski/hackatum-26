"""Paths and defaults. Everything is overridable through the repo-root `.env`."""

import os
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[3]
load_dotenv(REPO_ROOT / ".env")

DATA_DIR = Path(os.getenv("DATA_DIR", REPO_ROOT / "data"))
DB_PATH = DATA_DIR / "app.duckdb"
CACHE_DIR = DATA_DIR / "cache"
SEED_AOIS = DATA_DIR / "seed_aois.geojson"
# Built frontend; when present the API also serves the website (single-container deploy).
FRONTEND_DIST = Path(os.getenv("FRONTEND_DIST", REPO_ROOT / "frontend" / "build" / "client"))

# Time range: 2019 -> present.
START_DATE = date(2019, 1, 1)

# AOI geometry (metres, buffered in the local UTM zone).
SITE_RADIUS_M = 1000
CONTROL_INNER_M = 2000
CONTROL_OUTER_M = 5000

# Solar check (providers/solar.py): very-high-resolution GeoTIFFs per site and date, and the
# detector's weights (solar/train.py). Both stay out of git like the rest of data/.
VHR_DIR = Path(os.getenv("VHR_DIR", DATA_DIR / "vhr"))
SOLAR_WEIGHTS = Path(os.getenv("SOLAR_WEIGHTS", DATA_DIR / "models" / "solar.pt"))

# Dry season is configurable per point via the `dry_season_months` property in
# the seed GeoJSON. Months must be contiguous and may wrap the year end.
DEFAULT_DRY_SEASON_MONTHS = [12, 1, 2]
