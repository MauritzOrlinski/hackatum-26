"""Relative Wealth Index per district (context, one point in time).

Source: Meta Data for Good "Relative Wealth Index", published on the
Humanitarian Data Exchange, open download without login (verified 2026-11):
https://data.humdata.org/dataset/relative-wealth-index

A grid of about 2.4 km cells with a wealth score relative to the rest of the
same country (mean 0), predicted from satellite imagery and connectivity data
and trained on DHS surveys. Stored per district as indicator `rwi`, dated 2021
(the release year; the underlying surveys are older and differ by country).

Things to know: it is a single snapshot, so it can describe where
organisations work but not what changed; scores are not comparable between
countries; and it is itself a satellite-based model, so it is not independent
of the satellite indicators. HDX lists the licence as "Other": check the terms
before publishing.
"""

import io
import urllib.request
from datetime import UTC, date, datetime

import pandas as pd

from waterpoint import config
from waterpoint.db import core as db

HDX = "https://data.humdata.org/dataset/76f2a2ea-ba50-40f5-b79c-db95d668b843/resource"
FILES = {
    "UGA": f"{HDX}/ae47ca7e-de1b-40f5-8b30-81ba30bed89b/download/uga_relative_wealth_index.csv",
    "KEN": f"{HDX}/15d09fc4-8d0e-46f4-8a6b-c7580f9387b8/download/ken_relative_wealth_index.csv",
    "TZA": f"{HDX}/9ef607e3-891e-4385-8c7f-bf84e72b55ff/download/tza_relative_wealth_index.csv",
    "RWA": f"{HDX}/254e5daf-1ab0-47db-b40d-4abc2476e4ab/download/rwa_relative_wealth_index.csv",
    "ETH": f"{HDX}/b6f16f54-3f80-47d6-8cf0-a17e4633b0f1/download/eth_relative_wealth_index.csv",
}
SOURCE = "meta-relative-wealth-index/hdx (snapshot, modelled)"


def load_wealth(refresh: bool = False, echo=print) -> int:
    """Mean Relative Wealth Index of the grid cells in each district. Idempotent."""
    db.init_db()
    total = 0
    for iso3, url in FILES.items():
        path = config.CACHE_DIR / "wealth" / f"{iso3}_rwi.csv"
        if not path.exists() or refresh:
            path.parent.mkdir(parents=True, exist_ok=True)
            request = urllib.request.Request(url, headers={"User-Agent": "waterpoint-pipeline"})
            with urllib.request.urlopen(request, timeout=600) as response:
                path.write_bytes(response.read())
        cells = pd.read_csv(io.BytesIO(path.read_bytes()))[["latitude", "longitude", "rwi"]]
        now = datetime.now(UTC).replace(tzinfo=None)
        with db.connect() as con:
            con.execute(
                "DELETE FROM region_indicator WHERE indicator = 'rwi' AND region_id IN (SELECT id FROM region WHERE country = ?)",
                [iso3],
            )
            con.execute(
                """INSERT INTO region_indicator
                   SELECT r.id, 'rwi', ?, ?, avg(c.rwi), ?, ?
                   FROM region r JOIN cells c ON ST_Contains(r.geom, ST_Point(c.longitude, c.latitude))
                   WHERE r.country = ? AND r.level = 2 GROUP BY r.id""",
                [date(2021, 1, 1), date(2021, 12, 31), SOURCE, now, iso3],
            )
            n = con.execute(
                "SELECT count(*) FROM region_indicator i JOIN region r ON r.id = i.region_id WHERE i.indicator = 'rwi' AND r.country = ?",
                [iso3],
            ).fetchone()[0]
        echo(f"  {iso3}: {len(cells)} grid cells -> {n} districts")
        total += n
    return total
