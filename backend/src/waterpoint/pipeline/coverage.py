"""Additional public NGO coverage, loaded without inventing intervention dates.

Bundled snapshots work offline. Refresh TerraMatch with --refresh-terramatch;
Mali's source workbook can be normalized with --mali-xlsx PATH. Source-only
coordinates describe approximate project locations, not verified site polygons.
"""

import argparse
import hashlib
import json
import math
import unicodedata
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

from waterpoint import countries
from waterpoint.db import core as db

SNAPSHOTS = Path(__file__).resolve().parents[1] / "data" / "coverage"
TERRA_URL = "https://api.terramatch.org/dashboard/v3/dashboardProjects"
MALI_URL = "https://data.humdata.org/dataset/mali-operational-presence"
SOURCES = {
    "terramatch": {
        "name": "TerraMatch / TerraFund",
        "url": "https://www.terramatch.org/dashboard",
        "status": "snapshot",
        "note": "Nonprofits only. Approximate project locations; dates and site boundaries unavailable in public listing.",
    },
    "hdx-mali": {
        "name": "OCHA Mali operational presence",
        "url": MALI_URL,
        "status": "snapshot",
        "note": "NGO presence by sector and reported district. June 2026 dataset coverage end; not intervention dates. No boundary-version crosswalk.",
    },
    "the-water-project": {
        "name": "The Water Project",
        "url": "https://thewaterproject.org/water-project-catalog2025",
        "status": "not_imported",
        "note": "Catalogue verified in browser; automated download returns HTTP 403. No bulk feed verified.",
    },
    "globalgiving": {
        "name": "GlobalGiving",
        "url": "https://www.globalgiving.org/api/",
        "status": "requires_api_key",
        "note": "API account/key required; not imported.",
    },
    "charity-water": {
        "name": "charity: water",
        "url": "https://www.charitywater.org/",
        "status": "not_imported",
        "note": "No current public bulk project feed verified; legacy country page excluded.",
    },
}


def normalize_name(value):
    return " ".join(
        "".join(
            c for c in unicodedata.normalize("NFKD", value.casefold()) if not unicodedata.combining(c)
        ).split()
    )


def parse_terramatch(payload):
    records = payload["data"]
    total = payload["meta"]["indices"][0]["total"]
    if len(records) != total:
        raise ValueError(f"Incomplete TerraMatch response: {len(records)} of {total}")
    result = []
    seen = set()
    for record in records:
        a = record["attributes"]
        if a["organisationType"] != "non-profit-organization":
            continue
        country_codes = a.get("level0Project") or [a.get("country")]
        # Do not split a multi-country project into invented locations.
        if len(country_codes) != 1 or country_codes[0] not in countries.AFRICA:
            raise ValueError(f"Unresolved country for {record['id']}")
        key = record["id"]
        if key in seen:
            raise ValueError(f"Duplicate project {key}")
        seen.add(key)
        lat, lon = a.get("lat"), a.get("long")
        valid = (
            isinstance(lat, (int, float))
            and isinstance(lon, (int, float))
            and math.isfinite(lat)
            and math.isfinite(lon)
            and -90 <= lat <= 90
            and -180 <= lon <= 180
            and (lat, lon) != (0, 0)
        )
        result.append(
            {
                "source": "terramatch",
                "source_id": key,
                "org_name": a["organisationName"].strip(),
                "country": country_codes[0],
                "sector": "forest",
                "title": a["name"],
                "lat": lat if valid else None,
                "lon": lon if valid else None,
                "location_precision": "place" if valid else "country",
                "location_name": None,
                "org_role": "implementing",
                "meta": {
                    "evidence_kind": "project_listing",
                    "source_url": SOURCES["terramatch"]["url"] + "?uuid=" + key,
                    "location_note": "Approximate project location, not a verified site boundary"
                    if valid
                    else "Country only",
                    "date_note": "Project start and end dates unavailable",
                    "reported_trees_planted": a.get("treesPlantedCount"),
                    "reported_hectares_restored": a.get("totalHectaresRestoredSum"),
                    "reported_sites": a.get("totalSites"),
                    "framework": a.get("frameworkKey"),
                    "measurement_note": "Publisher-reported cumulative figures, not independently measured outcomes",
                },
            }
        )
    return result


def parse_mali(rows):
    result = {}
    for row in rows:
        if (row.get("Type Organisation") or "").strip() not in {"ONG Nat", "ONG Int"}:
            continue
        name = (row.get("Nom Organisation") or row.get("Organisation Accronyme") or "").strip()
        cluster = (row.get("Cluster") or "").strip()
        district = (row.get("Cercle") or "").strip()
        pcode = (row.get("admin2Pcod") or "").strip()
        if not all((name, cluster, district)):
            raise ValueError("NGO presence row lacks organisation, sector or district")
        # Collapse repeated commune/subdistrict rows into one NGO-sector-district presence.
        place_key = pcode or normalize_name((row.get("Region") or "") + "/" + district)
        signature = "|".join((normalize_name(name), cluster.casefold(), place_key))
        key = hashlib.sha256(signature.encode()).hexdigest()[:24]
        result[key] = {
            "source": "hdx-mali",
            "source_id": key,
            "org_name": name,
            "country": "MLI",
            "sector": "water" if cluster == "EHA*" else "other",
            "title": f"{cluster} — {district} (operational presence)",
            "lat": None,
            "lon": None,
            "location_precision": "area",
            "location_name": district,
            "org_role": "reported presence",
            "meta": {
                "evidence_kind": "operational_presence",
                "source_url": MALI_URL,
                "admin1_name": row.get("Region"),
                "admin1_pcode": row.get("admin1Pcod"),
                "admin2_name": district,
                "admin2_pcode": pcode,
                "sector_name": cluster,
                "dataset_coverage_end": "2026-06-30",
                "date_note": "Reporting snapshot; project dates unknown",
                "location_note": "Reported district; no coordinates or validated boundary crosswalk",
                "license": "CC BY-IGO 3.0",
                "publisher": "OCHA Mali",
            },
        }
    return list(result.values())


def write_snapshot(source, rows):
    if not rows:
        raise ValueError("Refusing to replace a snapshot with no records")
    target = SNAPSHOTS / f"{source}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(
            {"retrieved_on": datetime.now(UTC).date().isoformat(), "records": rows},
            ensure_ascii=False,
            indent=2,
        )
        + "\n"
    )


def load(con, snapshots):
    """Atomic source-scoped upsert; unrelated sources and budgets remain untouched."""
    con.execute("BEGIN")
    try:
        for source, snapshot in snapshots.items():
            if source not in {"terramatch", "hdx-mali"} or not snapshot["records"]:
                raise ValueError(f"Invalid or empty source {source}")
            rows = snapshot["records"]
            ids = set()
            for row in rows:
                if (
                    row["source"] != source
                    or row["source_id"] in ids
                    or row["country"] not in countries.AFRICA
                ):
                    raise ValueError("Invalid source, duplicate ID or non-African country")
                ids.add(row["source_id"])
            con.execute("DELETE FROM intervention_org WHERE source = ?", [source])
            con.execute("DELETE FROM intervention WHERE source = ?", [source])
            # Reuse an existing organisation only when its normalized full name is unambiguous.
            existing = {}
            for oid, name in con.execute("SELECT id, name FROM organisation").fetchall():
                existing.setdefault(normalize_name(name), []).append(oid)
            for row in rows:
                matches = existing.get(normalize_name(row["org_name"]), [])
                oid = (
                    matches[0]
                    if len(matches) == 1
                    else "coverage-org:"
                    + hashlib.sha256(normalize_name(row["org_name"]).encode()).hexdigest()[:24]
                )
                con.execute(
                    "INSERT INTO organisation (id,name,org_type,source) VALUES (?,?,?,?) ON CONFLICT DO NOTHING",
                    [oid, row["org_name"], "ngo", source],
                )
                meta = {**row["meta"], "retrieved_on": snapshot["retrieved_on"]}
                # Dates/budgets stay NULL. Approximate points do not establish a district or an AOI.
                con.execute(
                    """INSERT INTO intervention
                    (id,sector,source,source_id,title,organisation_id,org_role,country,lat,lon,
                     location_name,location_precision,meta)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    [
                        f"{source}:{row['source_id']}",
                        row["sector"],
                        source,
                        row["source_id"],
                        row["title"],
                        oid,
                        row["org_role"],
                        row["country"],
                        row["lat"],
                        row["lon"],
                        row["location_name"],
                        row["location_precision"],
                        json.dumps(meta),
                    ],
                )
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return source_status(con)


def source_status(con):
    counts = {
        r[0]: r[1:]
        for r in con.execute("""SELECT source,count(*),count(DISTINCT organisation_id),
              count(DISTINCT country),count(lat) FROM intervention GROUP BY source""").fetchall()
    }
    return [
        {
            "source": key,
            **value,
            "records": counts.get(key, (0, 0, 0, 0))[0],
            "organisations": counts.get(key, (0, 0, 0, 0))[1],
            "countries": counts.get(key, (0, 0, 0, 0))[2],
            "mapped_records": counts.get(key, (0, 0, 0, 0))[3],
        }
        for key, value in SOURCES.items()
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh-terramatch", action="store_true")
    parser.add_argument("--mali-xlsx", type=Path)
    args = parser.parse_args()
    if args.refresh_terramatch:
        with urllib.request.urlopen(TERRA_URL, timeout=60) as response:
            write_snapshot("terramatch", parse_terramatch(json.load(response)))
    if args.mali_xlsx:
        import pandas as pd

        frame = pd.read_excel(args.mali_xlsx, sheet_name="ML_3W", dtype=str).fillna("")
        write_snapshot("hdx-mali", parse_mali(frame.to_dict("records")))
    snapshots = {p.stem: json.loads(p.read_text()) for p in SNAPSHOTS.glob("*.json")}
    if not snapshots:
        raise ValueError("No coverage snapshots available")
    db.init_db()
    with db.connect() as con:
        print(json.dumps(load(con, snapshots), indent=2))


if __name__ == "__main__":
    main()
