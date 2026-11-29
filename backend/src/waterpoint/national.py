"""National health and household-energy context, bundled for offline use."""

import json
from datetime import date
from functools import lru_cache
from pathlib import Path

WEIGHT = 0.25  # share of one local measurement in the scores; heatmap.NATIONAL_WEIGHT
MAX_AGE = 10
INDICATORS = {
    "under_five_mortality": "SH.DYN.MORT",
    "clean_cooking": "EG.CFT.ACCS.ZS",
    "basic_sanitation": "SH.STA.BASS.ZS",
}


@lru_cache(maxsize=3)
def snapshot(indicator):
    return json.loads((Path(__file__).parent / "data" / f"{indicator}.json").read_text())


def context(indicator, country, *, year=None):
    year = date.today().year if year is None else year
    data = snapshot(indicator)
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
        "change": series[-1]["value"] - series[0]["value"] if len(series) >= 2 else None,
    }
