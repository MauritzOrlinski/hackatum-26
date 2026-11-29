"""Refresh the bundled national literacy snapshot using the public World Bank API.

Run from the repository root: backend/.venv/bin/python scripts/refresh-literacy.py
Restart the API after refreshing to clear the snapshot and heatmap caches.
"""

import json
from pathlib import Path
from urllib.request import urlopen

from waterpoint.countries import AFRICA

URL = "https://api.worldbank.org/v2/country/all/indicator/SE.ADT.LITR.ZS?format=json&per_page=30000"
with urlopen(URL, timeout=120) as response:
    metadata, rows = json.load(response)
if metadata["pages"] != 1:
    raise RuntimeError("API response is paginated; refusing an incomplete snapshot")
series = {c: [] for c in AFRICA}
for row in rows:
    code = row["countryiso3code"]
    if code in series and row["value"] is not None:
        value = float(row["value"])
        if not 0 <= value <= 100:
            raise ValueError(f"Invalid literacy rate for {code}")
        series[code].append({"year": int(row["date"]), "value": value})
for observations in series.values():
    observations.sort(key=lambda point: point["year"])
if sum(bool(s) for s in series.values()) < 40:
    raise RuntimeError("Unexpectedly low coverage; keeping the existing snapshot")
output = (
    Path(__file__).resolve().parents[1] / "backend/src/waterpoint/data/literacy.json"
)
output.write_text(
    json.dumps(
        {
            "indicator": "SE.ADT.LITR.ZS",
            "source": "https://data.worldbank.org/indicator/SE.ADT.LITR.ZS",
            "updated": metadata["lastupdated"],
            "countries": series,
        },
        indent=2,
    )
    + "\n"
)
print(f"Updated {output}")
