"""Refresh national wellbeing snapshots: backend/.venv/bin/python scripts/refresh-national.py."""
import argparse
import json
from pathlib import Path
from urllib.request import urlopen

from waterpoint.countries import AFRICA
from waterpoint.national import INDICATORS

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--indicator", choices=INDICATORS)
args = parser.parse_args()

for name, code in INDICATORS.items():
    if args.indicator and name != args.indicator:
        continue
    url = f"https://api.worldbank.org/v2/country/all/indicator/{code}?format=json&per_page=30000"
    with urlopen(url, timeout=120) as response:
        metadata, rows = json.load(response)
    if metadata["pages"] != 1:
        raise RuntimeError("Incomplete paginated response")
    series = {c: [] for c in AFRICA}
    for row in rows:
        country = row["countryiso3code"]
        if country in series and row["value"] is not None:
            value = float(row["value"])
            maximum = 1000 if name == "under_five_mortality" else 100
            if not 0 <= value <= maximum:
                raise ValueError(f"Invalid value for {name}/{country}")
            series[country].append({"year": int(row["date"]), "value": value})
    for observations in series.values():
        observations.sort(key=lambda p: p["year"])
    if sum(bool(s) for s in series.values()) < 50:
        raise RuntimeError("Unexpectedly low country coverage")
    output = Path(__file__).resolve().parents[1] / "backend/src/waterpoint/data" / f"{name}.json"
    payload = {"indicator": code, "source": f"https://data.worldbank.org/indicator/{code}",
               "updated": metadata["lastupdated"], "countries": series}
    temporary = output.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, indent=2) + "\n")
    temporary.replace(output)
    print(f"Updated {name}: {sum(map(len, series.values()))} observations")
