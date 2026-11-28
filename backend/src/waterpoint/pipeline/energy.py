"""Rural electrification sites: mini-grids and small power plants.

Source: WRI Energy Access Explorer, public GeoJSON files, no login (verified
2026-11). Listing: https://api.energyaccessexplorer.org/datasets

  country   layer         sites  start year   who
  Tanzania  mini-grids    143    most         operator, ownership, some funders
  Uganda    mini-grids     46    none         none
  Ethiopia  mini-grids    108    none         partner / owner
  Rwanda    power plants   49    most         owner
  Kenya     power plants   40    few          none

Only Tanzania and Rwanda give both a start year and an organisation, which is
what a before/after comparison needs. No open, script-fetchable mini-grid file
was found for Kenya (energydata.info blocks downloads behind a browser check).
Licences differ per file: CC-BY 4.0 (Tanzania, Uganda), CC0 (Kenya),
"copyright reserved, extracts with acknowledgement" (Ethiopia), "all rights
reserved" (Rwanda).
"""

import json
import urllib.request

from waterpoint import config
from waterpoint.db import core as db
from waterpoint.pipeline.iati import org_id

S3 = "https://wri-public-data.s3.amazonaws.com/EnergyAccess"
UPLOADS = "https://s3.amazonaws.com/wri-public-data/EnergyAccess/uploads"

# country -> (file name, url, field names: name, type, year, capacity (and its unit in kW), organisation, org role)
FILES = {
    "TZA": ("TZA_minigrids.geojson", f"{S3}/TZA/TZA_minigrids-op_092023.geojson",
            {"name": "Name", "type": "Type_", "year": "Year_", "capacity": ("Capacity_k", 1), "org": "Operators",
             "role": "operator", "kind": "mini-grid", "extra": ["Ownership", "Promoters", "Project_Fu", "District", "Status"]}),
    "UGA": ("UGA_minigrids.geojson", f"{UPLOADS}/1fef3d57-debe-4fea-b8d5-d2c5d4346d5e",
            {"name": "Location", "type": "Generation", "year": None, "capacity": ("Capacity", 1000), "org": None,
             "role": None, "kind": "mini-grid", "extra": ["District", "Status"]}),
    "ETH": ("ETH_minigrids.geojson", f"{UPLOADS}/e7b500f9-7366-4b29-8fea-74da046d3ba5",
            {"name": "Project_si", "type": "Source", "year": None, "capacity": ("PV_KWp", 1), "org": "Partner_Ow",
             "role": "partner / owner", "kind": "mini-grid", "extra": ["GENSET_kVA", "STORAGE_KW"]}),
    "RWA": ("RWA_powerplants.geojson", f"{S3}/RWA/PowerPlantsRwanda.geojson",
            {"name": "power_Plan", "type": "Type_Descr", "year": "Year_of_Co", "capacity": ("total_Capa", 1000),
             "org": "Owner", "role": "owner", "kind": "power plant", "extra": ["Status"]}),
    "KEN": ("KEN_powerplants.geojson", f"{S3}/KEN/Powerplants2021_KE_WB.geojson",
            {"name": "Name", "type": "Type", "year": "Year", "capacity": ("Capacity_M", 1000), "org": None,
             "role": None, "kind": "power plant", "extra": ["Status"]}),
}  # fmt: skip


def _text(value) -> str | None:
    text = str(value).strip() if value is not None else ""
    return text if text and text not in ("0", "None", "Unavailable") else None


def _number(value) -> float | None:
    try:
        number = float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def parse_site(props: dict, fields: dict) -> dict:
    year = _number(props.get(fields["year"])) if fields["year"] else None
    capacity_field, to_kw = fields["capacity"]
    capacity = _number(props.get(capacity_field))
    return {
        "name": _text(props.get(fields["name"])),
        "type": _text(props.get(fields["type"])),
        "year": int(year) if year and 1900 < year < 2100 else None,
        "capacity_kw": capacity * to_kw if capacity else None,
        "org": _text(props.get(fields["org"])) if fields["org"] else None,
        "extra": {k: _text(props.get(k)) for k in fields["extra"] if _text(props.get(k))},
    }


def load_energy_sites(refresh: bool = False, echo=print) -> int:
    """Load electrification sites of the five countries as interventions. Idempotent."""
    db.init_db()
    total = 0
    for iso3, (file_name, url, fields) in FILES.items():
        path = config.CACHE_DIR / "energy" / file_name
        if not path.exists() or refresh:
            path.parent.mkdir(parents=True, exist_ok=True)
            with urllib.request.urlopen(url, timeout=600) as response:
                path.write_bytes(response.read())
        features = [
            f
            for f in json.loads(path.read_text())["features"]
            if f.get("geometry") and len(f["geometry"].get("coordinates") or []) >= 2
        ]  # a few rows have no position
        with db.connect() as con:
            con.execute("DELETE FROM intervention WHERE source = 'wri-eae' AND country = ?", [iso3])
            for i, feature in enumerate(features):
                lon, lat = feature["geometry"]["coordinates"][:2]
                site = parse_site(feature["properties"], fields)
                oid = org_id("", site["org"]) if site["org"] else None
                if oid:
                    con.execute(
                        "INSERT OR IGNORE INTO organisation VALUES (?, ?, NULL, NULL, 'wri-eae')",
                        [oid, site["org"]],
                    )
                meta = {
                    "kind": fields["kind"],
                    "type": site["type"],
                    "capacity_kw": site["capacity_kw"],
                    **site["extra"],
                }
                con.execute(
                    """INSERT INTO intervention
                       SELECT ?, 'energy', 'wri-eae', ?, ?, ?, ?, ?, ?, ?, ?, 'point',
                              (SELECT r.id FROM region r WHERE r.country = ? AND r.level = 2
                                  AND ST_Contains(r.geom, ST_Point(?, ?)) LIMIT 1),
                              ?, NULL, NULL, ?""",
                    [f"energy:{iso3}:{i}", f"{iso3}:{i}", site["name"] or f"{fields['kind']} {i}", oid,
                     fields["role"] if oid else None, iso3, lat, lon, site["name"], iso3, lon, lat,
                     f"{site['year']}-07-01" if site["year"] else None, json.dumps(meta)],
                )  # fmt: skip
        with_year = sum(1 for f in features if parse_site(f["properties"], fields)["year"])
        echo(f"  {iso3}: {len(features)} sites ({fields['kind']}), {with_year} with a start year")
        total += len(features)
    return total
