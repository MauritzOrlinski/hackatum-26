"""Bundled World Bank / UNESCO adult literacy observations; national context only."""

import json
from datetime import date
from functools import lru_cache
from pathlib import Path

WEIGHT = 0.25  # share of one local measurement in the scores; heatmap.NATIONAL_WEIGHT
MAX_AGE = 10


@lru_cache(maxsize=1)
def snapshot():
    return json.loads((Path(__file__).parent / "data" / "literacy.json").read_text())


def context(country: str, *, year: int | None = None) -> dict:
    year = date.today().year if year is None else year
    data = snapshot()
    series = [p for p in data["countries"].get(country, []) if p["year"] <= year]
    latest = series[-1] if series else None
    eligible = latest is not None and year - latest["year"] <= MAX_AGE
    return {
        "scope": "national",
        "source": data["source"],
        "updated": data["updated"],
        "series": series,
        "latest": latest,
        "eligible": eligible,
        "status": "included" if eligible else "stale" if latest else "missing",
        "max_age": MAX_AGE,
        "weight": WEIGHT if eligible else 0,
        "change_pp": series[-1]["value"] - series[0]["value"] if len(series) >= 2 else None,
    }


def district_ranks(con) -> dict[str, float]:
    # Rank countries once, so countries with more districts do not dominate the ranking.
    from waterpoint.heatmap import ranks

    current = {c: context(c) for c in snapshot()["countries"]}
    ranked = ranks({c: d["latest"]["value"] for c, d in current.items() if d["eligible"]})
    return {r: ranked[c] for r, c in con.execute("SELECT id, country FROM region").fetchall() if c in ranked}


def map_geojson(con) -> str:
    """Province geometry, coloured by the same fresh national rate in every province.

    Missing/stale countries remain present with null values for an explicit no-data colour.
    """
    features = []
    for country, geometry in con.execute(
        "SELECT country, ST_AsGeoJSON(ST_SimplifyPreserveTopology(geom, 0.02)) FROM region WHERE level = 1"
    ).fetchall():
        data = context(country)
        features.append(
            {
                "type": "Feature",
                "geometry": json.loads(geometry),
                "properties": {
                    "country": country,
                    "value": data["latest"]["value"] if data["eligible"] else None,
                    "year": data["latest"]["year"] if data["latest"] else None,
                    "status": data["status"],
                },
            }
        )
    return json.dumps({"type": "FeatureCollection", "features": features}, separators=(",", ":"))
