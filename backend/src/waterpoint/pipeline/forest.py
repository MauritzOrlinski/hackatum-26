"""Forest carbon projects: reforestation (ARR) and avoided deforestation (REDD+).

Two open sources, no login (verified 2026-11):

  Karnik et al. 2024, "A global database of nature-based carbon offset project
  boundaries", Zenodo record 11459391, CC-BY-4.0. Polygons, developer and start
  date for 575 projects worldwide, a snapshot from 2024-06 and not a census.
    index     https://zenodo.org/api/records/11459391/files/carbon_projects_database_index.csv/content
    polygons  https://zenodo.org/api/records/11459391/files/africa.gpkg/content   (311 MB)

  Berkeley Carbon Trading Project, Voluntary Registry Offsets Database
  v2026-08, CC BY 4.0. A fuller project list with developers, but no location
  below the country.
    https://gspp.berkeley.edu/assets/uploads/page/Voluntary-Registry-Offsets-Database--v2026-08.xlsx

Projects with a boundary become interventions of precision 'area' with their
simplified polygon in `intervention_area`; the rest are 'country' precision.

Things to know:
  - Start dates in the boundary database are written MM/DD/YYYY, but some rows
    look day-first; `meta.start_date_raw` keeps the original text.
  - TIST (tree planting on thousands of smallholder plots) is 15 of the 33
    projects with boundaries in the five countries.
  - The project developer is whoever registered the carbon project, which may
    be a company or a government body, not always an NGO.
"""

import json
import urllib.request
from datetime import datetime
from pathlib import Path

from waterpoint import config
from waterpoint.db import core as db
from waterpoint.pipeline.iati import org_id

KARNIK_INDEX = "https://zenodo.org/api/records/11459391/files/carbon_projects_database_index.csv/content"
KARNIK_AFRICA = "https://zenodo.org/api/records/11459391/files/africa.gpkg/content"
BERKELEY = "https://gspp.berkeley.edu/assets/uploads/page/Voluntary-Registry-Offsets-Database--v2026-08.xlsx"

COUNTRY_ISO3 = {"Uganda": "UGA", "Kenya": "KEN", "Tanzania": "TZA", "Rwanda": "RWA", "Ethiopia": "ETH"}
PROJECT_TYPES = {
    "ARR": "afforestation / reforestation",
    "AD": "avoided deforestation",
    "IFM": "improved forest management",
}
SIMPLIFY_DEGREES = 0.0003  # about 30 m, the resolution of the forest loss data


def _cached(url: str, name: str, refresh: bool = False) -> Path:
    path = config.CACHE_DIR / "forest" / name
    if not path.exists() or refresh:
        path.parent.mkdir(parents=True, exist_ok=True)
        request = urllib.request.Request(url, headers={"User-Agent": "waterpoint-pipeline"})
        with urllib.request.urlopen(request, timeout=3600) as response:
            path.write_bytes(response.read())
    return path


def parse_start(text: str | None):
    """MM/DD/YYYY -> date; None when it cannot be read."""
    try:
        return datetime.strptime((text or "").strip(), "%m/%d/%Y").date()
    except ValueError:
        return None


def load_forest_projects(refresh: bool = False, echo=print) -> int:
    """Load forest carbon projects of the five countries as interventions. Idempotent."""
    gpkg = _cached(KARNIK_AFRICA, "karnik_africa.gpkg", refresh)
    xlsx = _cached(BERKELEY, "berkeley_vrod.xlsx", refresh)
    countries = list(COUNTRY_ISO3)
    db.init_db()
    with db.connect() as con:
        con.execute("INSTALL excel; LOAD excel;")
        boundaries = con.execute(
            f"""SELECT "ProjectID", "Project Name", "Country", "Project Type", "Registry Name", "Methodology",
                       "Project Developer Name", "Project Start Date", "Project End Date",
                       ST_AsText(ST_MakeValid(ST_SimplifyPreserveTopology(ST_Force2D(geom), {SIMPLIFY_DEGREES}))),
                       ST_NumGeometries(geom), ST_X(ST_Centroid(geom)), ST_Y(ST_Centroid(geom))
                FROM ST_Read(?) WHERE list_contains(?, "Country")""",
            [str(gpkg), countries],
        ).fetchall()
        listed = con.execute(
            """SELECT "Project ID", "Project Name", "Country", "Type", "Voluntary Registry", "Project Developer",
                      "Voluntary Status", "First Year of Project (Vintage)"
               FROM read_xlsx(?, sheet = 'PROJECTS', range = 'A4:CZ13000', header = true, all_varchar = true)
               WHERE list_contains(?, "Country") AND "Scope" = 'Forestry & Land Use'""",
            [str(xlsx), countries],
        ).fetchall()

        con.execute("DELETE FROM intervention_area WHERE intervention_id LIKE 'forest:%'")
        con.execute("DELETE FROM intervention WHERE source IN ('karnik2024', 'berkeley-vrod')")
        seen = set()
        for (
            pid,
            name,
            country,
            ptype,
            registry,
            method,
            developer,
            start,
            end,
            wkt,
            parts,
            lon,
            lat,
        ) in boundaries:
            seen.add(pid)
            iid = f"forest:{pid}"
            oid = org_id("", developer or "")
            if oid:
                con.execute(
                    "INSERT OR IGNORE INTO organisation VALUES (?, ?, NULL, NULL, 'karnik2024')",
                    [oid, developer],
                )
            meta = {
                "registry": registry, "project_type": PROJECT_TYPES.get(ptype, ptype), "methodology": method,
                "start_date_raw": start, "parts": parts,
            }  # fmt: skip
            con.execute(
                """INSERT INTO intervention
                   SELECT ?, 'forest', 'karnik2024', ?, ?, ?, 'developer', ?, ?, ?, NULL, 'area',
                          (SELECT r.id FROM region r WHERE r.country = ? AND r.level = 2
                              AND ST_Contains(r.geom, ST_Point(?, ?)) LIMIT 1),
                          ?, ?, NULL, ?""",
                [iid, pid, name, oid, COUNTRY_ISO3[country], lat, lon, COUNTRY_ISO3[country], lon, lat,
                 parse_start(start), parse_start(end), json.dumps(meta)],
            )  # fmt: skip
            con.execute(
                """INSERT INTO intervention_area
                   SELECT ?, g, ST_Area_Spheroid(g) / 1e6, ST_NumGeometries(g), ST_NPoints(g)
                   FROM (SELECT ST_GeomFromText(?) AS g)""",
                [iid, wkt],
            )
        n_listed = 0
        for pid, name, country, ptype, registry, developer, status, first_year in listed:
            if pid in seen:  # already loaded with its boundary
                continue
            n_listed += 1
            oid = org_id("", developer or "")
            if oid:
                con.execute(
                    "INSERT OR IGNORE INTO organisation VALUES (?, ?, NULL, NULL, 'berkeley-vrod')",
                    [oid, developer],
                )
            year = int(float(first_year)) if first_year and first_year.replace(".", "").isdigit() else None
            con.execute(
                """INSERT INTO intervention VALUES (?, 'forest', 'berkeley-vrod', ?, ?, ?, 'developer', ?, NULL, NULL,
                                                    NULL, 'country', NULL, ?, NULL, NULL, ?)""",
                [f"forest:{pid}", pid, name, oid, COUNTRY_ISO3[country],
                 f"{year}-01-01" if year else None,
                 json.dumps({"registry": registry, "project_type": ptype, "status": status})],
            )  # fmt: skip
    echo(f"  {len(boundaries)} projects with boundaries, {n_listed} more listed at country level")
    return len(boundaries) + n_listed


def _polygons_only(geom):
    """A valid (multi)polygon: Earth Engine rejects self-intersections, slivers and stray lines."""
    import shapely
    from shapely.ops import unary_union

    parts = []
    # force_2d: the source polygons carry a height coordinate that Earth Engine rejects
    for part in shapely.get_parts(shapely.make_valid(shapely.force_2d(geom)), return_index=False).tolist():
        for piece in shapely.get_parts(part).tolist():
            if piece.geom_type == "Polygon" and piece.area > 1e-10:  # about one square metre
                parts.append(piece)
    return unary_union(parts)


MAX_VERTICES = 20_000  # larger boundaries are too heavy to send to Earth Engine in one request


def add_forest_aois(echo=print) -> int:
    """Create a site (the project area) and a control ring (1-5 km outside) per project boundary.

    The AOIs carry `meta.sector = 'forest'`, so they can be computed with
    `pipeline compute --indicator forest_loss_pct --aoi sector:forest`.
    """
    from shapely import wkt

    from waterpoint.pipeline.geometry import reproject, utm_epsg

    with db.connect() as con:
        projects = con.execute(
            """SELECT i.id, i.title, i.start_date, i.lon, i.lat, ST_AsText(a.geom), a.vertices
               FROM intervention i JOIN intervention_area a ON a.intervention_id = i.id
               WHERE i.sector = 'forest'"""
        ).fetchall()
        added = 0
        for iid, title, start, lon, lat, geom_wkt, vertices in projects:
            if vertices > MAX_VERTICES:
                echo(f"  skipped {iid} ({title}): {vertices} vertices, too fragmented")
                continue
            site = _polygons_only(wkt.loads(geom_wkt))
            epsg = utm_epsg(lon, lat)
            site_m = reproject(site, 4326, epsg)
            ring_m = site_m.buffer(5000).difference(site_m.buffer(1000))
            control = _polygons_only(reproject(ring_m, epsg, 4326))
            meta = {"lon": lon, "lat": lat, "sector": "forest"}
            for kind, geom in (("site", site), ("control", control)):
                db.upsert_aoi(
                    con, id=f"{iid}-{kind}", name=title, kind=kind, parent_point_id=iid,
                    geom_wkt=geom.wkt, install_date=start, meta=meta,
                )  # fmt: skip
            added += 1
    return added
