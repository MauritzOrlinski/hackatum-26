"""IATI: the open registry of aid activities, used as the directory of who works where.

Two open access points, no key needed (verified 2026-11):
  activities  https://datastore.codeforiati.org/api/1/access/activity.csv?recipient-country=<ISO2>&stream=True
              (IATI Datastore Classic, run by Code for IATI): one row per activity with
              organisations by role, sectors with percentages, dates and totals in USD.
  locations   https://d-portal.org/q.json?from=act,country,location&country_code=<ISO2>&limit=-1
              (d-portal, run by IATI): coordinates reported for an activity.

What comes out is one `intervention` row per activity, sector and reported
location, and one `intervention_org` row per organisation and role.

Things to know about the data:
  - Only about a fifth of activities report coordinates; the rest are
    'country' precision and cannot be placed in a district.
  - Only about a third report a budget. `budget_usd` is the commitment, or
    disbursements plus expenditure when no commitment is reported, split by
    country percentage, sector percentage and number of locations.
  - The same money is often reported several times, by the donor, by an
    intermediary and by the implementer, and parent activities contain their
    children (`meta.hierarchy`). Budget sums therefore overcount.
  - A third of activities name the country only on their transactions
    (`meta.country_on_activity` = false); their budget is not split by country.
  - Organisation names are free text. An organisation without an IATI ref is
    keyed by its normalised name, so spelling variants stay separate.
"""

import csv
import io
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd

from waterpoint import config
from waterpoint.db import core as db
from waterpoint.pipeline.regions import COUNTRIES

ACTIVITIES_URL = (
    "https://datastore.codeforiati.org/api/1/access/activity.csv?recipient-country={iso2}&stream=True"
)
LOCATIONS_URL = (
    "https://d-portal.org/q.json?select=aid,location_name,location_longitude,location_latitude,"
    "location_precision&from=act,country,location&country_code={iso2}&limit=-1"
)

# IATI organisation type codes -> our coarse types.
ORG_TYPES = {
    "10": "government", "11": "government", "15": "government",
    "21": "ngo", "22": "ngo", "23": "ngo", "24": "ngo",
    "30": "private", "40": "multilateral", "60": "foundation",
    "70": "private", "71": "private", "72": "private", "73": "private",
    "80": "academic", "90": "other",
}  # fmt: skip
ROLES = {
    "Implementing": "implementing",
    "Funding": "funding",
    "Accountable": "accountable",
    "Extending": "extending",
}
COUNTRY_NAMES = {
    "UG": {"uganda"}, "KE": {"kenya"}, "TZ": {"tanzania", "united republic of tanzania", "tanzania, united republic of"},
    "RW": {"rwanda"}, "ET": {"ethiopia"},
}  # fmt: skip


# Organisations that republish other people's activities (with coordinates added)
# and so appear as "reporting organisation" without having funded or run anything.
# They are kept in intervention_org but never stand in as the organisation behind
# an intervention.
DATA_PUBLISHERS = {"US-501c3-522318905"}  # AidData


def sector_of(dac_code: str) -> str:
    """Our sector for an OECD DAC purpose code (5 digits) or category (3 digits)."""
    if dac_code.startswith("140"):
        return "water"
    if dac_code.startswith("312") or dac_code == "41030":  # forestry, biodiversity
        return "forest"
    if dac_code == "12262":  # malaria control
        return "malaria"
    if dac_code[:2] == "23":  # energy generation, distribution, policy
        return "energy"
    return "other"


def org_id(ref: str, name: str) -> str | None:
    ref, name = ref.strip(), name.strip()
    if ref:
        return ref
    key = re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()
    return f"name:{key[:80]}" if key else None


def _split(value: str) -> list[str]:
    return value.split(";") if value else []


def _number(value: str) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _shares(codes: list[str], percentages: list[str]) -> list[float]:
    """Fractions for a list of codes; an equal split when percentages are missing or unusable."""
    pct = [_number(p) for p in percentages] if len(percentages) == len(codes) else []
    total = sum(pct)
    if not pct or total <= 0:
        return [1 / len(codes)] * len(codes)
    return [p / total for p in pct]


def parse_activity(row: dict, iso2: str) -> dict | None:
    """One CSV row -> the facts we keep. None if the activity is not in this country."""
    countries = _split(row["recipient-country-code"])
    if not countries:
        # The country is only named on the activity's transactions (a third of
        # rows). The datastore matched it to this country; its share is unknown.
        country_share, country_on_activity = 1.0, False
    elif iso2 in countries:
        shares = _shares(countries, _split(row["recipient-country-percentage"]))
        country_share, country_on_activity = shares[countries.index(iso2)], True
    else:
        return None

    # Sectors: keep OECD DAC vocabularies only ('1' five-digit, '2' three-digit; empty = '1').
    codes, vocabs = _split(row["sector-code"]), _split(row["sector-vocabulary-code"])
    pcts = _split(row["sector-percentage"])
    dac = [
        (code, pcts[i] if i < len(pcts) else "")
        for i, code in enumerate(codes)
        if (vocabs[i] if i < len(vocabs) else "") in ("", "1", "2")
    ]
    sectors: dict[str, float] = {}
    if dac:
        for (code, _), share in zip(dac, _shares([c for c, _ in dac], [p for _, p in dac]), strict=True):
            sectors[sector_of(code)] = sectors.get(sector_of(code), 0) + share
    else:
        sectors["other"] = 1.0

    commitment = _number(row["total-Commitment-USD"])
    spent = _number(row["total-Disbursement-USD"]) + _number(row["total-Expenditure-USD"])
    budget = commitment if commitment > 0 else (spent if spent > 0 else None)

    orgs = []  # (organisation id, name, IATI type code, role)
    reporter = org_id(row["reporting-org-ref"], row["reporting-org"])
    if reporter:
        orgs.append((reporter, row["reporting-org"].strip(), row["reporting-org-type-code"], "reporting"))
    for label, role in ROLES.items():
        names = _split(row[f"participating-org ({label})"])
        refs = _split(row[f"participating-org-ref ({label})"])
        types = _split(row[f"participating-org-type-code ({label})"])
        # The three lists are only paired by position when they have the same
        # length; the export drops empty entries, so otherwise the pairing is lost.
        refs = refs if len(refs) == len(names) else [""] * len(names)
        types = types if len(types) == len(names) else [""] * len(names)
        for name, ref, type_code in zip(names, refs, types, strict=True):
            oid = org_id(ref, name)
            if oid:
                orgs.append((oid, name.strip()[:160], type_code, role))

    return {
        "aid": row["iati-identifier"],
        "title": row["title"][:300],
        "start": row["start-actual"] or row["start-planned"] or None,
        "end": row["end-actual"] or row["end-planned"] or None,
        "budget": budget * country_share if budget else None,
        "sectors": sectors,
        "dac_codes": [c for c, _ in dac],
        "orgs": orgs,
        "status": row["activity-status-code"],
        "hierarchy": row["hierarchy"],
        "country_on_activity": country_on_activity,
    }


def build_rows(activities: list[dict], locations: dict[str, list[dict]], iso2: str, iso3: str):
    """(intervention rows, organisation rows, intervention_org rows) for one country."""
    coordinate_use: dict[tuple, set] = {}
    for aid, locs in locations.items():
        for loc in locs:
            coordinate_use.setdefault((round(loc["lon"], 3), round(loc["lat"], 3)), set()).add(aid)

    interventions, organisations, links = [], {}, set()
    for act in activities:
        implementers = [o for o in act["orgs"] if o[3] == "implementing"]
        actors = implementers or [o for o in act["orgs"] if o[0] not in DATA_PUBLISHERS]
        lead = (actors or [(None, None, None, None)])[0]
        for oid, name, type_code, role in act["orgs"]:
            organisations.setdefault(
                oid, (oid, name, ORG_TYPES.get(type_code, None), type_code or None, "iati")
            )
            links.add(("iati", act["aid"], oid, role))

        places = locations.get(act["aid"]) or [None]
        for sector, sector_share in act["sectors"].items():
            for idx, loc in enumerate(places):
                if loc is None:
                    lat = lon = name = None
                    precision, shared = "country", None
                else:
                    lat, lon, name = loc["lat"], loc["lon"], loc["name"]
                    shared = len(coordinate_use[(round(lon, 3), round(lat, 3))])
                    is_country = (name or "").strip().lower() in COUNTRY_NAMES[iso2]
                    precision = "country" if is_country else ("point" if loc["precision"] == 1 else "place")
                budget = act["budget"] * sector_share / len(places) if act["budget"] else None
                interventions.append(
                    {
                        "id": f"iati:{act['aid']}:{iso3}:{sector}:{idx}",
                        "sector": sector,
                        "source": "iati",
                        "source_id": act["aid"],
                        "title": act["title"],
                        "organisation_id": lead[0],
                        "org_role": lead[3],
                        "country": iso3,
                        "lat": lat,
                        "lon": lon,
                        "location_name": name,
                        "location_precision": precision,
                        "start_date": act["start"],
                        "end_date": act["end"],
                        "budget_usd": budget,
                        "meta": json.dumps(
                            {
                                "dac_codes": act["dac_codes"],
                                "status": act["status"],
                                "hierarchy": act["hierarchy"],
                                "country_on_activity": act["country_on_activity"],
                                "sector_share": round(sector_share, 4),
                                # how many activities report this exact coordinate; a high
                                # number means a placeholder (capital, district centre)
                                "coordinate_shared_by": shared,
                            }
                        ),
                    }
                )
    return interventions, list(organisations.values()), sorted(links)


def load_iati(countries: list[str] | None = None, refresh: bool = False, echo=print) -> int:
    """Load IATI activities of the given ISO3 countries. Idempotent per country."""
    db.init_db()
    total = 0
    for iso3 in countries or list(COUNTRIES):
        iso2 = COUNTRIES[iso3]
        activities = [a for row in _fetch_activities(iso2, refresh) if (a := parse_activity(row, iso2))]
        locations = _fetch_locations(iso2, refresh)
        interventions, organisations, links = build_rows(activities, locations, iso2, iso3)
        df = pd.DataFrame(interventions)  # noqa: F841  (queried by DuckDB below)
        orgs = pd.DataFrame(organisations, columns=["id", "name", "org_type", "iati_type_code", "source"])  # noqa: F841
        link_df = pd.DataFrame(links, columns=["source", "source_id", "organisation_id", "role"])  # noqa: F841
        with db.connect() as con:
            con.execute("DELETE FROM intervention WHERE source = 'iati' AND country = ?", [iso3])
            con.execute(
                """INSERT INTO intervention
                   SELECT d.id, d.sector, d.source, d.source_id, d.title, d.organisation_id, d.org_role,
                          d.country, d.lat, d.lon, d.location_name, d.location_precision,
                          (SELECT r.id FROM region r
                            WHERE r.country = d.country AND r.level = 2 AND d.location_precision <> 'country'
                              AND ST_Contains(r.geom, ST_Point(d.lon, d.lat)) LIMIT 1),
                          TRY_CAST(d.start_date AS DATE), TRY_CAST(d.end_date AS DATE), d.budget_usd, d.meta
                   FROM df d"""
            )
            # keep the first name seen for an organisation; later countries add new ones only
            con.execute("INSERT OR IGNORE INTO organisation SELECT * FROM orgs")
            con.execute("INSERT OR IGNORE INTO intervention_org SELECT * FROM link_df")
        located = sum(1 for a in activities if a["aid"] in locations)
        echo(
            f"  {iso3}: {len(activities)} activities ({located} with coordinates) -> "
            f"{len(interventions)} intervention rows, {len(organisations)} organisations"
        )
        total += len(interventions)
    return total


# --- network (mocked in tests) -------------------------------------------------


def _download(url: str, path: Path, refresh: bool) -> bytes:
    if path.exists() and not refresh:
        return path.read_bytes()
    request = urllib.request.Request(url, headers={"User-Agent": "waterpoint-pipeline"})
    with urllib.request.urlopen(request, timeout=1800) as response:
        data = response.read()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return data


def _fetch_activities(iso2: str, refresh: bool) -> list[dict]:
    path = config.CACHE_DIR / "iati" / f"{iso2}_activities.csv"
    data = _download(ACTIVITIES_URL.format(iso2=urllib.parse.quote(iso2)), path, refresh)
    csv.field_size_limit(10**9)
    return list(csv.DictReader(io.StringIO(data.decode("utf-8"))))


def _fetch_locations(iso2: str, refresh: bool) -> dict[str, list[dict]]:
    """activity id -> [{name, lat, lon, precision}] for activities that report coordinates."""
    path = config.CACHE_DIR / "iati" / f"{iso2}_locations.json"
    rows = json.loads(_download(LOCATIONS_URL.format(iso2=urllib.parse.quote(iso2)), path, refresh))["rows"]
    out: dict[str, list[dict]] = {}
    for r in rows:
        lon, lat = r["location_longitude"], r["location_latitude"]
        if lon is None or lat is None or not (-180 <= lon <= 180 and -90 <= lat <= 90):
            continue
        place = {"name": r["location_name"], "lat": lat, "lon": lon, "precision": r["location_precision"]}
        if place not in out.setdefault(r["aid"], []):  # d-portal repeats identical locations
            out[r["aid"]].append(place)
    return out
