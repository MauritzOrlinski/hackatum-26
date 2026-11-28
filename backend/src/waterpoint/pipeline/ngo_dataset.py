"""NGO activities in Africa, step 2: clean the raw records into one row per activity and location.

Sources (step 1 or a plain download puts them under data/cache/ngo/):
  iati      iati_activities.jsonl from ngo_extract.py (IATI bulk archive, NGO activities in Africa)
  aiddata   AidData geocoded research releases (World Bank, AfDB, eight country AIMS), kept as a
            benchmark: these are donor projects geocoded by AidData, mostly not run by NGOs
  hdx_3w    HDX HAPI "Operational Presence" (who works in which admin unit, per snapshot)
Reference files in data/cache/ngo/ref/: administrative boundaries with P-codes (fieldmaps.io,
edge-matched humanitarian), capitals (Natural Earth), exchange rates and code lists (Code for IATI).

Cleaning rules, in this order, each counted in the coverage report:
  non_physical   drop general budget support, administration, advocacy and policy work
                 (NON_PHYSICAL_AID_TYPES, NON_PHYSICAL_SECTORS)
  start_date     drop activities without a start date
  coordinates    one row per reported location with coordinates inside an African country
  exactness      drop approximate locations (exactness 2) unless tied to an ADM2 unit or finer
  placeholder    drop locations designated as the country or its capital, and points within
                 1 km of the capital, the country's centroid or a coordinate that the data
                 itself labels as country or capital
  duplicate      the same project reported by several organisations: keep the implementer's row
Then the budget is divided equally over the remaining locations of an activity.

Output in data/ngo/: ngo_activities.parquet (GeoParquet), ngo_activities.csv,
coverage_report.md and final_points.png.

Run with: uv run python -m waterpoint.pipeline.ngo_dataset
"""

import csv
import json
import re
import zipfile
from collections import Counter, defaultdict
from math import cos, hypot, radians

import duckdb
import pandas as pd

from waterpoint import config, countries

CACHE = config.DATA_DIR / "cache" / "ngo"
REF = CACHE / "ref"
OUT = config.DATA_DIR / "ngo"

AFRICA_ISO2 = set(countries.ISO2.values())
ISO2_OF = dict(countries.ISO2)  # ISO3 -> ISO2

ORG_TYPE_NAMES = {
    "10": "Government", "11": "Local Government", "15": "Other Public Sector",
    "21": "International NGO", "22": "National NGO", "23": "Regional NGO",
    "24": "Partner Country based NGO", "30": "Public Private Partnership", "40": "Multilateral",
    "60": "Foundation", "70": "Private Sector", "71": "Private Sector in Provider Country",
    "72": "Private Sector in Aid Recipient Country", "73": "Private Sector in Third Country",
    "80": "Academic, Training and Research", "90": "Other",
}  # fmt: skip
NGO_TYPES = {"21", "22", "23", "24"}
IMPLEMENTING = {"4", "Implementing"}

# Rule "non_physical". Aid types: general and sector budget support, administrative costs,
# development awareness. Sectors (OECD DAC purpose codes): budget support, donors' administrative
# costs, development awareness, public sector policy and finance, macroeconomic policy, democratic
# participation and civil society, media, human rights. Names checked against the IATI code lists.
NON_PHYSICAL_AID_TYPES = {"A01", "A02", "G01", "H01"}
NON_PHYSICAL_SECTORS = {
    "51010", "91010", "99820", "15110", "15111", "15113", "15114", "15142", "15150", "15153", "15160",
}  # fmt: skip
COUNTRY_OR_CAPITAL = re.compile(r"^(PCL|PPLC)")  # feature designations PCLI, PCLD, ..., PPLC
PLACEHOLDER_KM = 1.0
AIDDATA_PRECISION = {"1": "point", "2": "point", "3": "ADM2"}  # 4 = ADM1, 5+ coarser: not kept

COLUMNS = [
    "activity_id", "source", "org_name", "org_type", "org_role", "country_iso2", "sector_code",
    "sector_name", "start_date", "end_date", "date_type", "budget_usd", "budget_split_method",
    "lat", "lon", "location_precision", "admin1_pcode", "admin2_pcode", "location_reach",
    "temporal_quality", "title", "budget_source", "org_ref",
]  # fmt: skip


# --- small helpers -----------------------------------------------------------


def km_between(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distance for points that are close together (flat-earth approximation)."""
    return 111.2 * hypot(lat1 - lat2, (lon1 - lon2) * cos(radians((lat1 + lat2) / 2)))


def is_non_physical(aid_types: list[str], sectors: list[list]) -> bool:
    """True for budget support, administration, advocacy and policy work."""
    if aid_types and all(a in NON_PHYSICAL_AID_TYPES for a in aid_types):
        return True
    dac = [(code, _float(pct)) for vocabulary, code, pct in sectors if vocabulary in ("1", None) and code]
    if not dac:
        return False
    if all(pct is None for _, pct in dac):
        return all(code in NON_PHYSICAL_SECTORS for code, _ in dac)
    return sum(pct or 0 for code, pct in dac if code in NON_PHYSICAL_SECTORS) >= 50


def main_sector(sectors: list[list]) -> str | None:
    """The DAC purpose code with the largest share (5 digits before 3 digits)."""
    for vocabulary in ("1", "2"):
        mine = [(code, _float(pct) or 0) for v, code, pct in sectors if v == vocabulary and code]
        if mine:
            return max(mine, key=lambda s: s[1])[0]
    return None


def location_precision(loc: dict) -> str:
    """'point', 'ADM2' or 'ADM1' from the feature designation, class and administrative levels.

    An administrative unit whose level is not stated counts as ADM1, the coarser reading.
    """
    feature = loc.get("feature") or ""
    levels = [int(level) for _, level, _ in loc.get("admin", []) if level and level.isdigit()]
    if feature == "ADM1":
        return "ADM1"
    if feature in ("ADM2", "ADM3", "ADM4", "ADM5"):
        return "ADM2"  # ADM2 and finer
    # ADMD is an administrative division of unstated level; class 1 is an administrative region
    if feature.startswith("ADM") or loc.get("class") == "1":
        return "ADM2" if levels and max(levels) >= 2 else "ADM1"
    return "point"


def keeps_exactness(loc: dict) -> bool:
    """Rule "exactness": approximate locations stay only when tied to an ADM2 unit or finer."""
    if loc.get("exactness") != "2":
        return True
    levels = [int(level) for _, level, _ in loc.get("admin", []) if level and level.isdigit()]
    return location_precision(loc) == "ADM2" or any(level >= 2 for level in levels)


def norm_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).strip()


def _float(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


class Rates:
    """Monthly exchange rates (currency units per USD). The file ends in October 2021;
    later dates use the last rate of the currency, earlier ones the first."""

    def __init__(self, path):
        sums: dict = defaultdict(lambda: [0.0, 0])
        with open(path, newline="") as f:
            for row in csv.DictReader(f):
                cell = sums[(row["Currency"], row["Date"][:7])]
                cell[0] += float(row["Rate"])
                cell[1] += 1
        self.rate = {key: total / n for key, (total, n) in sums.items()}
        self.months: dict = defaultdict(list)
        for currency, month in sorted(self.rate):
            self.months[currency].append(month)

    def to_usd(self, amount: float, currency: str | None, date: str | None) -> float | None:
        if currency == "USD":
            return amount
        months = self.months.get(currency or "")
        if not months:
            return None
        month = min(max((date or "")[:7] or months[-1], months[0]), months[-1])
        if (currency, month) not in self.rate:  # a gap inside the series
            month = max(m for m in months if m <= month)
        return amount / self.rate[(currency, month)]


def budget_usd(record: dict, rates: Rates) -> tuple[float | None, str | None]:
    """Total budget in USD and where it came from: revised budgets if any, else original
    budgets, else the sum of commitments."""
    budgets = record["budgets"]
    revised = [b for b in budgets if b[0] == "2"]
    for label, items in (("budget", revised or budgets), ("commitments", record["commitments"])):
        usd = [rates.to_usd(amount, currency, date) for _, currency, date, amount in items]
        if usd and all(u is not None for u in usd) and sum(usd) > 0:
            return sum(usd), label
    return None, None


# --- the three sources -------------------------------------------------------


def iati_candidates(rates: Rates, sector_names: dict, log) -> tuple[list[dict], set]:
    """IATI location rows after the activity-level rules (non_physical, start_date), before
    the location rules. Also returns the coordinates the data labels as country or capital."""
    rows, labelled, seen = [], set(), set()
    counts = {step: Counter() for step in ("raw", "non_physical", "start_date")}
    with (CACHE / "iati_activities.jsonl").open(encoding="utf-8") as f:
        for line in f:
            a = json.loads(line)
            if a["id"] in seen:  # the same activity published in two files
                continue
            seen.add(a["id"])
            recipients = [(c, _float(p)) for c, p in a["recipients"] if c in AFRICA_ISO2]
            for loc in a["locations"]:
                if loc["lat"] is not None and COUNTRY_OR_CAPITAL.match(loc.get("feature") or ""):
                    labelled.add((round(loc["lat"], 2), round(loc["lon"], 2)))

            def count(step, recipients=recipients):
                for country, _ in recipients:
                    counts[step][country] += 1

            count("raw")
            if is_non_physical(a["aid_types"], a["sectors"]):
                continue
            count("non_physical")
            dates = a["dates"]
            start = dates.get("start_actual") or dates.get("start_planned")
            if not start:
                continue
            count("start_date")

            implementers = [o for o in a["orgs"] if o["role"] in IMPLEMENTING]
            ngo = next((o for o in implementers if o["type"] in NGO_TYPES), None)
            reporting = a["reporting"]
            org = ngo or reporting
            total, source = budget_usd(a, rates)
            sector = main_sector(a["sectors"])
            base = {
                "activity_id": a["id"],
                "source": "iati",
                "org_name": org["name"] or org.get("ref"),
                "org_ref": org.get("ref") or None,
                "org_type": ORG_TYPE_NAMES.get(org.get("type") or "", org.get("type")),
                "org_role": "implementing" if ngo else "reporting",
                "sector_code": sector,
                "sector_name": sector_names.get(sector),
                "start_date": start[:10],
                "end_date": (dates.get("end_actual") or dates.get("end_planned") or "")[:10] or None,
                "date_type": "actual" if dates.get("start_actual") else "planned",
                "temporal_quality": "activity_dates",
                "title": a["title"],
                "budget_source": source,
                # for the later steps, dropped before writing
                "_budget_total": total,
                "_recipients": dict(recipients),
                "_n_recipients": len(a["recipients"]),
                "_reporter_implements": (
                    any(o.get("ref") and o["ref"] == reporting["ref"] for o in implementers)
                    or (not implementers and reporting["type"] in NGO_TYPES)
                ),
                "_hierarchy": int(a["hierarchy"]) if (a["hierarchy"] or "").isdigit() else 1,
                "_updated": a["updated"] or "",
                "_links": [ref for _, ref in a["related"] if ref] + a["provider_activities"]
                + [o["activity_id"] for o in a["orgs"] if o.get("activity_id")],
                "_has_location": bool(a["locations"]),
            }  # fmt: skip
            located = [loc for loc in a["locations"] if loc["lat"] is not None]
            for loc in located or [None]:
                row = dict(base)
                if loc:
                    row |= {
                        "lat": loc["lat"],
                        "lon": loc["lon"],
                        "location_precision": location_precision(loc),
                        "location_reach": {"1": "activity", "2": "beneficiary"}.get(loc.get("reach") or ""),
                        "_feature": loc.get("feature"),
                        "_keeps_exactness": keeps_exactness(loc),
                    }  # fmt: skip
                rows.append(row)
    for step, by_country in counts.items():
        for country, n in by_country.items():
            log.append(
                {"source": "iati", "step": step, "country_iso2": country, "activities": n, "rows": None}
            )
    return rows, labelled


def aiddata_candidates(log) -> list[dict]:
    """AidData level 1a rows for African countries with precision 1-3 and a start date."""
    rows = []
    for path in sorted((CACHE / "aiddata").glob("*Level1*.zip")):
        release = path.name.split("_")[0]
        with zipfile.ZipFile(path) as archive:
            name = next(n for n in archive.namelist() if n.endswith("level_1a.csv") and "MACOSX" not in n)
            frame = pd.read_csv(archive.open(name), dtype=str, encoding="utf-8-sig").fillna("")
        frame = frame[frame["recipients_iso3"].isin(ISO2_OF)]
        steps = {"raw": frame}
        steps["precision_1_to_3"] = frame = frame[frame["precision_code"].isin(AIDDATA_PRECISION)]
        steps["start_date"] = frame = frame[frame["start_actual_isodate"] != ""]
        for step, f in steps.items():
            for iso3, group in f.groupby("recipients_iso3"):
                log.append({"source": f"aiddata:{release}", "step": step, "country_iso2": ISO2_OF[iso3],
                            "activities": group["project_id"].nunique(), "rows": len(group)})  # fmt: skip
        for r in frame.to_dict("records"):
            rows.append({
                "activity_id": r["project_id"],
                "source": f"aiddata:{release}",
                "org_name": r["donors"],
                "org_type": None,
                "org_role": "funding",
                "sector_code": r["ad_sector_codes"].split("|")[0] or None,
                "sector_name": r["ad_sector_names"].split("|")[0] or None,
                "start_date": r["start_actual_isodate"][:10],
                "end_date": r["end_actual_isodate"][:10] or None,
                "date_type": "actual" if r["start_actual_type"] == "start-actual" else "planned",
                "temporal_quality": "activity_dates",
                "title": r["project_title"],
                # AidData's own equal split of the commitments over a project's locations
                "budget_usd": _float(r["even_split_commitments"]),
                "budget_split_method": "equal",
                "budget_source": "aiddata_even_split_commitments",
                "lat": _float(r["latitude"]),
                "lon": _float(r["longitude"]),
                "location_precision": AIDDATA_PRECISION[r["precision_code"]],
                "location_reach": None,
                "_feature": r["location_type_code"],
                "_keeps_exactness": True,
            })  # fmt: skip
    rows += _afdb_candidates(log)
    return rows


def _afdb_candidates(log) -> list[dict]:
    """The AfDB 2009-2010 release is a workbook with its own columns. Funding is in the bank's
    unit of account, not USD, so no budget is taken from it."""
    path = CACHE / "aiddata" / "afdb" / "AfDB_2009_2010_AllApprovedProjects.xlsx"
    if not path.exists():
        return []
    frame = pd.read_excel(path)
    source = "aiddata:AfDB"
    log.append({"source": source, "step": "raw", "country_iso2": None,
                "activities": frame["Project Definition"].nunique(), "rows": len(frame)})  # fmt: skip
    frame = frame[frame["Precision"].astype(str).isin(AIDDATA_PRECISION)]
    log.append({"source": source, "step": "precision_1_to_3", "country_iso2": None,
                "activities": frame["Project Definition"].nunique(), "rows": len(frame)})  # fmt: skip
    frame = frame[frame["Start Date"].notna() & frame["Latitude"].notna()]
    log.append({"source": source, "step": "start_date", "country_iso2": None,
                "activities": frame["Project Definition"].nunique(), "rows": len(frame)})  # fmt: skip
    return [
        {
            "activity_id": r["Project Definition"],
            "source": source,
            "org_name": "African Development Bank",
            "org_type": "Multilateral",
            "org_role": "funding",
            "sector_code": None,
            "sector_name": r["Sector Name"] if isinstance(r["Sector Name"], str) else None,
            "start_date": str(r["Start Date"])[:10],
            "end_date": str(r["Finish Date"])[:10] if pd.notna(r["Finish Date"]) else None,
            "date_type": "actual",
            "temporal_quality": "activity_dates",
            "title": r["Project Name"],
            "budget_usd": None,
            "budget_split_method": None,
            "budget_source": None,
            "lat": float(r["Latitude"]),
            "lon": float(r["Longitude"]),
            "location_precision": AIDDATA_PRECISION[str(r["Precision"])],
            "location_reach": None,
            "_feature": None,
            "_keeps_exactness": True,
        }
        for r in frame.to_dict("records")
    ]


def hdx_rows(con, log) -> pd.DataFrame:
    """HDX operational presence in Africa: one row per organisation, sector, admin unit and
    snapshot, placed on the centroid of the admin unit (matched by P-code)."""
    path = CACHE / "hdx" / "operational_presence_global.csv"
    frame = pd.read_csv(path, dtype=str).fillna("")
    frame = frame[frame["location_code"].isin(ISO2_OF) & (frame["location_code"] != "")]
    for iso3, group in frame.groupby("location_code"):
        log.append({"source": "hdx_3w", "step": "raw", "country_iso2": ISO2_OF[iso3],
                    "activities": None, "rows": len(group)})  # fmt: skip
    frame = frame[frame["admin_level"].isin(["1", "2"])]
    con.register("hdx_raw", frame)
    out = con.execute(
        """WITH adm2 AS (SELECT adm2_src AS code, any_value(centre) AS centre FROM bounds GROUP BY 1),
                adm1 AS (SELECT adm1_src AS code, ST_Centroid(ST_Union_Agg(geometry)) AS centre
                         FROM bounds GROUP BY 1)
           SELECT h.org_name || CASE WHEN h.org_acronym <> '' THEN ' (' || h.org_acronym || ')' ELSE '' END
                      AS org_name,
                  nullif(h.org_type_description, '') AS org_type, h.location_code AS iso3,
                  h.sector_code, h.sector_name, h.reference_period_start AS start_date,
                  h.reference_period_end AS end_date, h.admin_level,
                  nullif(h.admin1_code, '') AS admin1_pcode, nullif(h.admin2_code, '') AS admin2_pcode,
                  ST_Y(coalesce(a2.centre, a1.centre)) AS lat, ST_X(coalesce(a2.centre, a1.centre)) AS lon
           FROM hdx_raw h
           LEFT JOIN adm2 a2 ON h.admin_level = '2' AND a2.code = h.admin2_code
           LEFT JOIN adm1 a1 ON a1.code = h.admin1_code"""
    ).df()
    out["country_iso2"] = out["iso3"].map(ISO2_OF)
    out["activity_id"] = (
        "hdx:" + out["iso3"] + ":" + out["org_name"] + ":" + out["sector_code"] + ":"
        + out["admin2_pcode"].fillna(out["admin1_pcode"]) + ":" + out["start_date"]
    )  # fmt: skip
    out["source"] = "hdx_3w"
    out["org_role"] = "operational presence"
    out["date_type"] = "actual"
    out["location_precision"] = out["admin_level"].map({"1": "ADM1", "2": "ADM2"})
    out["temporal_quality"] = "snapshot"
    for column in (
        "budget_usd",
        "budget_split_method",
        "location_reach",
        "title",
        "budget_source",
        "org_ref",
    ):
        out[column] = None
    for iso2, group in out.groupby("country_iso2"):
        log.append({"source": "hdx_3w", "step": "final", "country_iso2": iso2, "activities": None,
                    "rows": len(group), "without_coordinates": int(group["lat"].isna().sum())})  # fmt: skip
    return out[COLUMNS]


# --- cleaning ----------------------------------------------------------------


def placeholder_points(con) -> dict[str, list[tuple[float, float]]]:
    """Per country: its capital (Natural Earth) and its centroid."""
    points: dict[str, list] = defaultdict(list)
    capitals = json.loads((REF / "capitals.geojson").read_text())["features"]
    for feature in capitals:
        p = feature["properties"]
        if p["featurecla"].startswith("Admin-0 capital") and p["iso_a2"] in AFRICA_ISO2:
            points[p["iso_a2"]].append((p["latitude"], p["longitude"]))
    for iso2, lat, lon in con.execute(
        """SELECT iso_2, ST_Y(c), ST_X(c) FROM (
               SELECT iso_2, ST_Centroid(ST_Union_Agg(geometry)) AS c FROM bounds GROUP BY 1)"""
    ).fetchall():
        points[iso2].append((lat, lon))
    return points


def is_placeholder(row: dict, points: dict, labelled: set) -> bool:
    feature = row.get("_feature")  # missing values arrive as NaN from pandas
    if isinstance(feature, str) and COUNTRY_OR_CAPITAL.match(feature):
        return True
    if (round(row["lat"], 2), round(row["lon"], 2)) in labelled:
        return True
    return any(
        km_between(row["lat"], row["lon"], lat, lon) <= PLACEHOLDER_KM
        for lat, lon in points.get(row["country_iso2"], [])
    )


def drop_duplicates(frame: pd.DataFrame) -> pd.DataFrame:
    """Rule "duplicate" for IATI rows.

    Activities are grouped when one links to the other (related activity, provider activity)
    or when they share country, title and start year. Inside a group, a location (to 0.01
    degrees, about 1 km) is kept once: from the record whose reporting organisation is the
    implementer, then the more detailed level of a hierarchy, then the latest update.
    Repeated coordinates inside one activity are also reduced to one row.
    """
    frame = frame.copy()
    frame["_cell"] = list(
        zip(frame["country_iso2"], frame["lat"].round(2), frame["lon"].round(2), strict=True)
    )
    frame = frame.drop_duplicates(["activity_id", "_cell"])

    parent: dict[str, str] = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    activities = frame.drop_duplicates("activity_id")
    known = set(activities["activity_id"])
    for activity_id, links in zip(activities["activity_id"], activities["_links"], strict=True):
        for other in links:
            if other in known and other != activity_id:
                parent[find(activity_id)] = find(other)
    keys = frame.assign(_title=frame["title"].map(norm_title), _year=frame["start_date"].str[:4])
    keys = keys[keys["_title"].str.len() >= 10].drop_duplicates(["activity_id", "country_iso2"])
    for _, group in keys.groupby(["country_iso2", "_title", "_year"]):
        ids = group["activity_id"].tolist()
        for other in ids[1:]:
            parent[find(ids[0])] = find(other)

    frame["_group"] = frame["activity_id"].map(find)
    frame = frame.sort_values(
        ["_reporter_implements", "_hierarchy", "_updated"], ascending=False, kind="stable"
    )
    return frame.drop_duplicates(["_group", "_cell"])


def split_budget(frame: pd.DataFrame) -> pd.DataFrame:
    """Rule 6: an activity's budget, times the country's share, divided equally over the
    activity's remaining locations in that country."""
    frame = frame.copy()
    n_locations = frame.groupby(["activity_id", "country_iso2"])["lat"].transform("size")

    def country_share(row) -> float:
        pct = row["_recipients"].get(row["country_iso2"])
        return pct / 100 if pct else 1 / max(row["_n_recipients"], 1)

    share = frame.apply(country_share, axis=1)
    frame["budget_usd"] = (frame["_budget_total"] * share / n_locations).round(2)
    equal = (n_locations > 1) | ((share < 1) & frame["_recipients"].map(lambda r: not any(r.values())))
    frame["budget_split_method"] = equal.map({True: "equal", False: "none"})
    frame.loc[frame["budget_usd"].isna(), "budget_split_method"] = None
    return frame


def add_admin_units(con, frame: pd.DataFrame) -> pd.DataFrame:
    """Country and P-codes of the admin unit containing each point (points outside Africa get none)."""
    frame = frame.reset_index(drop=True)
    frame["_row"] = frame.index
    con.register("pts", frame[["_row", "lat", "lon"]])
    found = con.execute(
        """SELECT p._row, any_value(b.iso_2) AS country_iso2, any_value(b.adm1_src) AS admin1_pcode,
                  any_value(b.adm2_src) AS admin2_pcode
           FROM pts p JOIN bounds b
             ON p.lon BETWEEN b.xmin AND b.xmax AND p.lat BETWEEN b.ymin AND b.ymax
            AND ST_Contains(b.geometry, ST_Point(p.lon, p.lat))
           GROUP BY p._row"""
    ).df()
    con.unregister("pts")
    return frame.merge(found, on="_row", how="left").drop(columns="_row")


def _log_rows(log, frame: pd.DataFrame, step: str) -> None:
    for (source, country), group in frame.groupby(["source", "country_iso2"], dropna=False):
        log.append({"source": source, "step": step, "country_iso2": country,
                    "activities": group["activity_id"].nunique(), "rows": len(group)})  # fmt: skip


def build(echo=print) -> pd.DataFrame:
    OUT.mkdir(parents=True, exist_ok=True)
    log: list[dict] = []
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    echo("loading admin boundaries of Africa")
    iso2_list = ", ".join(f"'{c}'" for c in sorted(AFRICA_ISO2))
    con.execute(
        f"""CREATE TABLE bounds AS
            SELECT iso_2, iso_3, adm1_src, adm2_src, geometry, ST_Centroid(geometry) AS centre,
                   geometry_bbox.xmin AS xmin, geometry_bbox.xmax AS xmax,
                   geometry_bbox.ymin AS ymin, geometry_bbox.ymax AS ymax
            FROM read_parquet('{REF / "adm2_polygons.parquet"}') WHERE iso_2 IN ({iso2_list})"""
    )
    rates = Rates(REF / "exchange_rates.csv")
    sector_names = {s["code"]: s["name"] for s in json.loads((REF / "Sector.json").read_text())["data"]}

    echo("reading IATI activities")
    iati, labelled = iati_candidates(rates, sector_names, log)
    echo("reading AidData releases")
    aiddata = aiddata_candidates(log)

    frame = pd.DataFrame(iati + aiddata)
    without = frame[frame["lat"].isna()]
    coverage = {
        "iati_activities_before_coordinates": int(frame[frame["source"] == "iati"]["activity_id"].nunique()),
        "iati_activities_without_any_location": int(without[~without["_has_location"].fillna(False).astype(bool)]["activity_id"].nunique()),
        "iati_activities_location_without_coordinates": int(without[without["_has_location"].fillna(False).astype(bool)]["activity_id"].nunique()),
    }  # fmt: skip
    frame = frame[frame["lat"].notna() & frame["lat"].between(-90, 90) & frame["lon"].between(-180, 180)]
    frame = frame[~((frame["lat"] == 0) & (frame["lon"] == 0))]
    echo(f"placing {len(frame)} points in admin units")
    frame = add_admin_units(con, frame)
    coverage["rows_with_coordinates_outside_africa"] = int(frame["country_iso2"].isna().sum())
    frame = frame[frame["country_iso2"].notna()]
    coverage["iati_activities_with_usable_coordinates"] = int(
        frame[frame["source"] == "iati"]["activity_id"].nunique()
    )
    _log_rows(log, frame, "coordinates")

    frame = frame[frame["_keeps_exactness"].astype(bool)]
    _log_rows(log, frame, "exactness")

    points = placeholder_points(con)
    placeholder = frame.apply(lambda r: is_placeholder(r, points, labelled), axis=1)
    frame = frame[~placeholder]
    _log_rows(log, frame, "placeholder")

    is_iati = frame["source"] == "iati"
    frame = pd.concat([drop_duplicates(frame[is_iati]), frame[~is_iati].drop_duplicates(
        ["source", "activity_id", "lat", "lon"])])  # fmt: skip
    _log_rows(log, frame, "duplicate")

    is_iati = frame["source"] == "iati"
    frame = pd.concat([split_budget(frame[is_iati]), frame[~is_iati]])
    echo("reading HDX operational presence")
    final = pd.concat([frame[COLUMNS], hdx_rows(con, log)], ignore_index=True)
    _log_rows(log, final[final["source"] != "hdx_3w"], "final")

    final = final.sort_values(["source", "country_iso2", "activity_id"]).reset_index(drop=True)
    final.to_csv(OUT / "ngo_activities.csv", index=False)
    con.register("final", final)
    con.execute(
        f"""COPY (SELECT *, CASE WHEN lat IS NOT NULL THEN ST_Point(lon, lat) END AS geometry FROM final)
            TO '{OUT / "ngo_activities.parquet"}' (FORMAT parquet)"""
    )
    pd.DataFrame(log).to_csv(OUT / "cleaning_steps.csv", index=False)
    (OUT / "coverage.json").write_text(json.dumps(coverage, indent=2))
    echo(f"wrote {len(final)} rows to {OUT}")
    return final


if __name__ == "__main__":
    build()
