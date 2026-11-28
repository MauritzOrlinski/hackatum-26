"""Administrative boundaries from geoBoundaries (open, no login).

API: https://www.geoboundaries.org/api/current/gbOpen/<ISO3>/<ADM1|ADM2>/
The simplified geometries are used: small enough to keep in the database and
to send to Earth Engine, accurate enough to say which district a point is in.
"""

import json
import urllib.request

from waterpoint import config, countries
from waterpoint.db import core as db

API = "https://www.geoboundaries.org/api/current/gbOpen/{iso3}/ADM{level}/"

# The countries of the multi-sector work, ISO3 -> ISO2 (IATI uses ISO2).
COUNTRIES = countries.ISO2


def _get_json(url: str) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": "waterpoint-pipeline"})
    with urllib.request.urlopen(request, timeout=300) as response:
        return json.loads(response.read())


def fetch_boundaries(iso3: str, level: int, refresh: bool = False) -> tuple[dict, dict]:
    """(metadata, GeoJSON FeatureCollection) for one country and level, cached on disk."""
    path = config.CACHE_DIR / "geoboundaries" / f"{iso3}_ADM{level}.json"
    if path.exists() and not refresh:
        return json.loads(path.read_text())
    meta = _get_json(API.format(iso3=iso3, level=level))
    geojson = _get_json(meta["simplifiedGeometryGeoJSON"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([meta, geojson]))
    return meta, geojson


def load_regions(countries: list[str] | None = None, refresh: bool = False, echo=print) -> int:
    """Load level 1 and 2 boundaries for the given ISO3 codes into `region`. Idempotent."""
    db.init_db()
    total = 0
    for iso3 in countries or list(COUNTRIES):
        for level in (1, 2):
            try:
                meta, geojson = fetch_boundaries(iso3, level, refresh)
            except (OSError, KeyError, ValueError) as e:  # not every country publishes both levels
                echo(f"  {iso3} ADM{level}: not loaded ({type(e).__name__}: {e})")
                continue
            source = f"geoboundaries/{meta['boundaryID']} ({meta['boundaryYearRepresented']})"
            rows = [
                (
                    f["properties"]["shapeID"],
                    iso3,
                    level,
                    f["properties"]["shapeName"],
                    json.dumps(f["geometry"]),
                    source,
                )
                for f in geojson["features"]
            ]
            with db.connect() as con:
                con.execute("DELETE FROM region WHERE country = ? AND level = ?", [iso3, level])
                con.executemany(
                    "INSERT INTO region VALUES (?, ?, ?, ?, ST_MakeValid(ST_GeomFromGeoJSON(?)), ?)", rows
                )
            echo(f"  {iso3} ADM{level}: {len(rows)} regions ({meta['boundaryCanonical']}, {source})")
            total += len(rows)
    return total
