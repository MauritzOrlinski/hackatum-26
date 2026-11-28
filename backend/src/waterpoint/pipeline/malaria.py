"""Malaria: bed net distributions, and what is known about malaria where they happened.

All sources are open, no login (verified 2026-11).

Interventions
  Against Malaria Foundation distributions: https://www.againstmalaria.com/Distributions.aspx
  One HTML table (no download or API): nets, free-text location, country,
  period, partner, status. No coordinates. A location is matched to a district
  or province by name where the text allows; most large campaigns only say
  e.g. "All 4 Regions" and stay at country level.

Outcomes, in decreasing order of independence
  1. Malaria Atlas Project survey points (WFS layer
     Malaria:202406_Global_Pf_Parasite_Rate_Surveys): measured parasite rates
     at a place and date. Sparse and irregular; Uganda ends in 2016.
  2. DHS Program API (https://api.dhsprogram.com/rest/dhs/data): survey
     estimates by survey region and year of household net ownership and of
     malaria in children by rapid test. Regions are larger than districts.
  3. Malaria Atlas Project modelled maps (WCS, ~5 km, yearly 2000-2025):
     parasite rate, incidence and net use. Stored per district as `pfpr`,
     `pf_incidence` and `itn_use`.

Caveat that decides how the modelled maps may be used: they are model outputs
fitted to surveys with environmental covariates AND intervention coverage as
inputs (Bhatt et al. 2015; Weiss et al. 2019). Comparing modelled prevalence
with net distributions is therefore partly circular. Only the survey points
and DHS estimates are independent of the nets.
"""

import csv
import html
import io
import json
import re
import time
import urllib.parse
import urllib.request
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np

from waterpoint import config
from waterpoint.db import core as db
from waterpoint.pipeline.iati import org_id
from waterpoint.pipeline.regions import COUNTRIES

AMF_URL = "https://www.againstmalaria.com/Distributions.aspx"
MAP_WCS = "https://data.malariaatlas.org/geoserver/{workspace}/wcs"
MAP_WFS = "https://data.malariaatlas.org/geoserver/Malaria/ows"
DHS_API = "https://api.dhsprogram.com/rest/dhs/data"

MAP_LAYERS = {  # region indicator -> (workspace, coverage id)
    "pfpr": ("Malaria", "Malaria__202608_Global_Pf_Parasite_Rate"),
    "pf_incidence": ("Malaria", "Malaria__202608_Global_Pf_Incidence_Rate"),
    "itn_use": ("Interventions", "Interventions__202608_Africa_Insecticide_Treated_Net_Use_Rate"),
}
MAP_YEARS = range(2000, 2026)
DHS_INDICATORS = {
    "ML_NETP_H_ITN": "dhs_itn_households_pct",  # households with at least one treated net
    "ML_PMAL_C_RDT": "dhs_child_malaria_rdt_pct",  # children 6-59 months positive by rapid test
}
COUNTRY_NAMES = {"Uganda": "UGA", "Kenya": "KEN", "Tanzania": "TZA", "Rwanda": "RWA", "Ethiopia": "ETH"}
MONTHS = {
    m: i + 1
    for i, m in enumerate(
        ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    )
}


def _get(url: str, cache_name: str | None = None, refresh: bool = False) -> bytes:
    path = config.CACHE_DIR / "malaria" / cache_name if cache_name else None
    if path and path.exists() and not refresh:
        return path.read_bytes()
    for attempt in range(5):  # these servers drop connections now and then
        try:
            with urllib.request.urlopen(url, timeout=600) as response:
                data = response.read()
            break
        except OSError:
            if attempt == 4:
                raise
            time.sleep(10 * (attempt + 1))
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return data


# --- Against Malaria Foundation ------------------------------------------------


def parse_when(text: str) -> tuple[date | None, date | None]:
    """'Nov 20-Mar 21' / 'Mar-Aug 26' / 'May 07' -> (first day of start month, of end month)."""
    months = [MONTHS[m] for m in re.findall(r"[A-Z][a-z]{2}", text) if m in MONTHS]
    years = [2000 + int(y) for y in re.findall(r"\b(\d{2})\b", text)]
    if not months or not years:
        return None, None
    return date(years[0], months[0], 1), date(years[-1], months[-1], 1)


def parse_amf(page: str) -> list[dict]:
    """Rows of the distributions table."""
    start = page.find("grdDistributions")
    table = page[start : page.find("</table>", start)]
    rows = []
    for tr in re.findall(r"<tr.*?</tr>", table, flags=re.DOTALL):
        cells = [
            html.unescape(re.sub(r"<[^>]+>", "", c)).strip()
            for c in re.findall(r"<td.*?</td>", tr, flags=re.DOTALL)
        ]
        proposal = re.search(r"ProposalID=(\d+)", tr)
        status = re.search(r"icon_dist_status[^>]*title='([^']*)'", tr)
        if len(cells) < 7 or not proposal:
            continue
        begin, end = parse_when(cells[4])
        rows.append(
            {
                "id": proposal.group(1),
                "nets": int(cells[0].replace(",", "") or 0),
                "location": cells[1],
                "country": cells[3],
                "when": cells[4],
                "start": begin,
                "end": end,
                "partner": cells[6],
                "status": status.group(1) if status else None,
            }
        )
    return rows


def _place_key(name: str) -> str:
    name = re.sub(
        r"\b(district|districts|region|province|county|sub-county|zone|rural|urban|municipality)\b",
        " ",
        name.lower(),
    )
    return re.sub(r"[^a-z]+", " ", name).strip()


def load_amf(refresh: bool = False, echo=print) -> int:
    page = _get(AMF_URL, "amf_distributions.html", refresh).decode("utf-8", errors="replace")
    rows = [r for r in parse_amf(page) if r["country"] in COUNTRY_NAMES]
    amf = org_id("", "Against Malaria Foundation")
    db.init_db()
    with db.connect() as con:
        regions = con.execute(
            "SELECT country, level, name, id, ST_X(ST_Centroid(geom)), ST_Y(ST_Centroid(geom)) FROM region"
        ).fetchall()
        # district names first, then provinces; a name used twice in a country is ambiguous and skipped
        lookup: dict[tuple, list] = {}
        for country, level, name, rid, lon, lat in regions:
            lookup.setdefault((country, _place_key(name)), []).append((level, rid, lon, lat))
        con.execute(
            "INSERT OR IGNORE INTO organisation VALUES (?, 'Against Malaria Foundation', 'ngo', NULL, 'amf')",
            [amf],
        )
        con.execute("DELETE FROM intervention WHERE source = 'amf'")
        matched = 0
        for r in rows:
            iso3 = COUNTRY_NAMES[r["country"]]
            place = _place_key(re.sub(r",?\s*\d{4}.*$", "", r["location"]))  # drop a trailing ", 2023"
            hits = lookup.get((iso3, place), [])
            hit = hits[0] if len(hits) == 1 else None
            matched += hit is not None
            con.execute(
                "INSERT INTO intervention VALUES (?, 'malaria', 'amf', ?, ?, ?, 'funder', ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?)",
                [
                    f"amf:{r['id']}", r["id"], f"{r['nets']:,} nets, {r['location']}", amf, iso3,
                    hit[3] if hit else None, hit[2] if hit else None, r["location"],
                    ("region" if hit else "country"),
                    hit[1] if hit and hit[0] == 2 else None,
                    r["start"], r["end"],
                    json.dumps({"nets": r["nets"], "partner": r["partner"], "when": r["when"], "status": r["status"],
                                "matched_region": hit[1] if hit else None}),
                ],
            )  # fmt: skip
    echo(
        f"  AMF: {len(rows)} distributions in the five countries, {matched} matched to a district or province by name"
    )
    return len(rows)


# --- Malaria Atlas Project: modelled maps per district ---------------------------


def load_map_rasters(countries: list[str] | None = None, refresh: bool = False, echo=print) -> int:
    """Yearly district means of modelled parasite rate, incidence and net use."""
    import rasterio
    from rasterio.mask import mask
    from shapely.geometry import shape

    db.init_db()
    total = 0
    for iso3 in countries or list(COUNTRIES):
        with db.connect(read_only=True) as con:
            regions = [
                (rid, shape(json.loads(g)))
                for rid, g in con.execute(
                    "SELECT id, ST_AsGeoJSON(geom) FROM region WHERE country = ? AND level = 2", [iso3]
                ).fetchall()
            ]
        west, south, east, north = (f(vals) for f, vals in zip(
            (min, min, max, max), zip(*[g.bounds for _, g in regions], strict=True), strict=True))  # fmt: skip
        rows = []
        for indicator, (workspace, coverage) in MAP_LAYERS.items():
            for year in MAP_YEARS:
                query = (
                    f"service=WCS&version=2.0.1&request=GetCoverage&coverageId={coverage}&format=image/tiff"
                    f"&subset=Long({west - 0.1:.3f},{east + 0.1:.3f})&subset=Lat({south - 0.1:.3f},{north + 0.1:.3f})"
                    f"&subset=time(%22{year}-01-01T00:00:00.000Z%22)"
                )
                data = _get(
                    f"{MAP_WCS.format(workspace=workspace)}?{query}",
                    f"map_{indicator}_{iso3}_{year}.tif",
                    refresh,
                )
                with rasterio.open(io.BytesIO(data)) as ds:
                    for rid, geom in regions:
                        try:
                            cells, _ = mask(ds, [geom], crop=True, all_touched=True, indexes=1, filled=False)
                        except ValueError:  # region outside the raster
                            continue
                        valid = cells.compressed()
                        valid = valid[valid > -9000]
                        value = float(np.mean(valid)) if valid.size else None
                        rows.append((rid, indicator, date(year, 1, 1), date(year, 12, 31), value))
        now = datetime.now(UTC).replace(tzinfo=None)
        with db.connect() as con:
            con.executemany(
                "INSERT OR REPLACE INTO region_indicator VALUES (?, ?, ?, ?, ?, 'malaria-atlas-project/202608 (modelled)', ?)",
                [(*r, now) for r in rows],
            )
        echo(f"  {iso3}: {len(rows)} district-year values of {', '.join(MAP_LAYERS)}")
        total += len(rows)
    return total


# --- independent observations: survey points and DHS -------------------------------


def load_survey_points(echo=print, refresh: bool = False) -> int:
    """Measured parasite-rate surveys (point, date, people examined, share positive)."""
    db.init_db()
    total = 0
    for name, iso3 in COUNTRY_NAMES.items():
        query = urllib.parse.urlencode(
            {
                "service": "WFS", "version": "2.0.0", "request": "GetFeature", "outputFormat": "csv",
                "typeName": "Malaria:202406_Global_Pf_Parasite_Rate_Surveys", "CQL_FILTER": f"country='{name}'",
            }
        )  # fmt: skip
        text = _get(f"{MAP_WFS}?{query}", f"map_surveys_{iso3}.csv", refresh).decode("utf-8")
        rows = []
        for r in csv.DictReader(io.StringIO(text)):
            try:
                lat, lon, pr = float(r["latitude"]), float(r["longitude"]), float(r["pf_pr"])
                start = date(int(r["year_start"]), int(r["month_start"] or 1), 1)
                end = date(
                    int(r["year_end"] or r["year_start"]), int(r["month_end"] or r["month_start"] or 1), 1
                )
            except (ValueError, TypeError):
                continue  # no coordinates, date or result
            meta = {"site": r["site_name"], "method": r["method"], "ages": [r["lower_age"], r["upper_age"]],
                    "citation": re.sub(r"<[^>]+>", "", r["citation1"])[:300]}  # fmt: skip
            rows.append((f"map-pr:{r['id']}", "pfpr_survey", iso3, lat, lon, None, start, end, pr,
                         float(r["examined"] or 0) or None, "malaria-atlas-project/pr-surveys-202406", json.dumps(meta)))  # fmt: skip
        with db.connect() as con:
            con.execute("DELETE FROM observation WHERE indicator = 'pfpr_survey' AND country = ?", [iso3])
            con.executemany(
                """INSERT INTO observation
                   SELECT ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                          (SELECT r.id FROM region r WHERE r.country = ? AND r.level = 2
                              AND ST_Contains(r.geom, ST_Point(?, ?)) LIMIT 1), ?, ?""",
                [(*r[:10], r[2], r[4], r[3], *r[10:]) for r in rows],
            )
        echo(f"  {iso3}: {len(rows)} parasite-rate survey points")
        total += len(rows)
    return total


def load_dhs(echo=print, refresh: bool = False) -> int:
    """DHS survey estimates by survey region: net ownership and malaria in children."""
    db.init_db()
    total = 0
    for iso3, iso2 in COUNTRIES.items():
        query = urllib.parse.urlencode(
            {"indicatorIds": ",".join(DHS_INDICATORS), "countryIds": iso2, "breakdown": "subnational",
             "f": "json", "perpage": 5000}
        )  # fmt: skip
        records = json.loads(_get(f"{DHS_API}?{query}", f"dhs_{iso3}.json", refresh))["Data"]
        rows = [
            (
                f"dhs:{r['DataId']}", DHS_INDICATORS[r["IndicatorId"]], iso3, None, None,
                r["CharacteristicLabel"].lstrip("."), date(r["SurveyYear"], 1, 1), date(r["SurveyYear"], 12, 31),
                r["Value"], r.get("DenominatorWeighted"), None, f"dhs-api/{r['SurveyId']}",
                json.dumps({"survey": r["SurveyId"], "dhs_region_id": r.get("RegionId"), "level": r.get("LevelRank")}),
            )
            for r in records
        ]  # fmt: skip
        with db.connect() as con:
            con.execute("DELETE FROM observation WHERE source LIKE 'dhs-api/%' AND country = ?", [iso3])
            con.executemany("INSERT INTO observation VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
        echo(f"  {iso3}: {len(rows)} DHS regional estimates")
        total += len(rows)
    return total


def cache_dir() -> Path:
    return config.CACHE_DIR / "malaria"
