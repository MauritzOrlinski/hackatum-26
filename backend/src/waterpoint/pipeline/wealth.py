"""Relative Wealth Index per district (context, one point in time).

Source: Meta Data for Good "Relative Wealth Index", published on the
Humanitarian Data Exchange, open download without login (verified 2026-11):
https://data.humdata.org/dataset/relative-wealth-index

A grid of about 2.4 km cells with a wealth score relative to the rest of the
same country (mean 0), predicted from satellite imagery and connectivity data
and trained on DHS surveys. Stored per district as indicator `rwi`, dated 2021
(the release year; the underlying surveys are older and differ by country), together
with `rwi_error`, the mean of the model's error estimate.

One file per country; 50 of the 54 African countries have one (none for Seychelles,
Somalia, South Sudan and Sudan). The file list is read from the HDX API.

Things to know: it is a single snapshot, so it can describe where
organisations work but not what changed; scores are not comparable between
countries; and it is itself a satellite-based model, so it is not independent
of the satellite indicators. Licence: CC BY-NC 4.0, so no commercial use.
"""

import json
import urllib.request
from datetime import UTC, date, datetime

import pandas as pd

from waterpoint import config, countries
from waterpoint.db import core as db

PACKAGE = "https://data.humdata.org/api/3/action/package_show?id=relative-wealth-index"
# HDX names most files by ISO3 or by country name; these three are spelled differently
ALIASES = {"cape verde": "CPV", "republic of congo": "COG", "swaziland": "SWZ"}
SOURCE = "meta-relative-wealth-index/hdx (snapshot, modelled)"
CACHE = config.CACHE_DIR / "wealth"


def _get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "waterpoint-pipeline"})
    with urllib.request.urlopen(request, timeout=600) as response:
        return response.read()


def country_files(refresh: bool = False) -> dict[str, str]:
    """ISO3 -> download URL of the country's file, for the African countries that have one."""
    listing = CACHE / "hdx_package.json"
    if not listing.exists() or refresh:
        listing.parent.mkdir(parents=True, exist_ok=True)
        listing.write_bytes(_get(PACKAGE))
    by_name = {name.lower(): iso3 for iso3, name in countries.NAME.items()} | ALIASES
    files = {}
    for resource in json.loads(listing.read_text())["result"]["resources"]:
        label = resource["name"].lower().split("_relative")[0]
        iso3 = label.upper() if label.upper() in countries.AFRICA else by_name.get(label)
        if iso3:
            files[iso3] = resource["url"]
    return files


def cells(iso3: str, url: str, refresh: bool = False) -> pd.DataFrame:
    """The country's grid cells: latitude, longitude, rwi, error. Downloaded once."""
    path = CACHE / f"{iso3}_rwi.csv"
    if not path.exists() or refresh:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(_get(url))
    return pd.read_csv(path)[["latitude", "longitude", "rwi", "error"]]


def load_wealth(refresh: bool = False, echo=print) -> int:
    """Mean Relative Wealth Index (and mean error) of the grid cells in each district, or in
    each province where a country has no districts. Idempotent."""
    db.init_db()
    total = 0
    for iso3, url in sorted(country_files(refresh).items()):
        grid = cells(iso3, url, refresh)
        now = datetime.now(UTC).replace(tzinfo=None)
        with db.connect() as con:
            level = con.execute("SELECT max(level) FROM region WHERE country = ?", [iso3]).fetchone()[0]
            con.execute(
                """DELETE FROM region_indicator WHERE indicator IN ('rwi', 'rwi_error')
                   AND region_id IN (SELECT id FROM region WHERE country = ?)""",
                [iso3],
            )
            for indicator, column in (("rwi", "rwi"), ("rwi_error", "error")):
                con.execute(
                    f"""INSERT INTO region_indicator
                        SELECT r.id, ?, ?, ?, avg(c.{column}), ?, ?
                        FROM region r JOIN grid c ON ST_Contains(r.geom, ST_Point(c.longitude, c.latitude))
                        WHERE r.country = ? AND r.level = ? GROUP BY r.id""",
                    [indicator, date(2021, 1, 1), date(2021, 12, 31), SOURCE, now, iso3, level],
                )
            n = con.execute(
                """SELECT count(*) FROM region_indicator i JOIN region r ON r.id = i.region_id
                   WHERE i.indicator = 'rwi' AND r.country = ?""",
                [iso3],
            ).fetchone()[0]
        echo(f"  {iso3}: {len(grid)} grid cells -> {n} districts")
        total += n
    return total
