"""Economic outcome and control layer for Africa: wealth, loans, financial access.

Three outputs in data/econ/:
  econ_points.parquet     one row per source record (wealth tile, loan, project location), GeoParquet
  econ_panel.parquet      one row per unit and year; units are H3 cells and districts
  ngo_econ_links.parquet  per NGO activity location and distance band: the last value before the
                          activity started and the first value after it ended

Sources are the functions in SOURCES. Each returns point records with a reference year and a
`spatial_precision_m`. Only sources that can be downloaded without an account are built in; see
docs/econ-sources.md for the ones that need a registration (DHS, LSMS-ISA and others).

Rules that hold for every source:
  - a value keeps its reference year; years without data stay empty, nothing is interpolated
  - NGO sites are linked by distance band, never by exact distance
  - the Relative Wealth Index is relative within a country and partly trained on DHS surveys and
    satellite imagery: do not compare it across countries or treat it as independent validation

Run with: uv run python -m waterpoint.pipeline.econ
"""

import io
import json
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable

import duckdb
import pandas as pd
from shapely.geometry import shape

from waterpoint import config, countries
from waterpoint.pipeline import wealth

OUT = config.DATA_DIR / "econ"
NGO_ACTIVITIES = config.DATA_DIR / "ngo" / "ngo_activities.parquet"

# Everything a later analysis may want to vary
H3_RESOLUTION = 7  # cells of about 5 km2
DISTANCE_BANDS_KM = [(0, 5), (5, 10), (10, 25)]
RWI_YEAR = 2021  # release year of the Relative Wealth Index
RWI_TILE_M = 2400

# HOT OSM export "financial services", one file per country (ODbL, no account needed)
OSM_FINANCIAL_URL = (
    "https://production-raw-data-api.s3.amazonaws.com/ISO3/{ISO3}/financial_services/"
    "hotosm_{iso3}_financial_services_osm_geojson.zip"
)
# OpenStreetMap amenity -> our category of financial access point
ACCESS_CATEGORIES = {
    "bank": "bank_branch", "atm": "atm", "mobile_money_agent": "mobile_money_agent",
    "sacco": "sacco", "microfinance": "mfi", "bureau_de_change": "forex",
    "money_transfer": "money_transfer", "post_office": "post_office",
}  # fmt: skip
CACHE = config.CACHE_DIR / "econ"

ISO2_OF = dict(countries.ISO2)
POINT_COLUMNS = ["record_id", "source", "record_type", "year", "lat", "lon", "spatial_precision_m",
                 "country_iso2", "urban_rural", "weight", "variable", "value", "category", "name"]  # fmt: skip


def rwi_points(echo=print) -> pd.DataFrame:
    """Meta Relative Wealth Index: one record per 2.4 km tile, with the model's error."""
    frames = []
    for iso3, url in sorted(wealth.country_files().items()):
        tiles = wealth.cells(iso3, url)
        tiles = tiles.rename(columns={"latitude": "lat", "longitude": "lon"})
        tiles["country_iso2"] = ISO2_OF[iso3]
        tiles["record_id"] = [f"rwi:{iso3}:{i}" for i in range(len(tiles))]
        # long format: one row for the index, one for its error
        for variable, column in (("rwi", "rwi"), ("rwi_error", "error")):
            part = tiles[["record_id", "lat", "lon", "country_iso2"]].copy()
            part["variable"], part["value"] = variable, tiles[column]
            frames.append(part)
    out = pd.concat(frames, ignore_index=True)
    out["source"], out["record_type"] = "meta_rwi", "tile"
    out["year"], out["spatial_precision_m"] = RWI_YEAR, RWI_TILE_M
    echo(f"  meta_rwi: {out['record_id'].nunique()} tiles in {out['country_iso2'].nunique()} countries")
    return out


def osm_financial_points(echo=print) -> pd.DataFrame:
    """Banks, ATMs, mobile money agents and similar places mapped in OpenStreetMap.

    A snapshot, not a time series: the year is that of the export. OpenStreetMap is far from
    complete here (Kenya has about 190 mobile money agents mapped, of well over 100,000), so
    counts say where mappers have been as much as where services are.
    """
    rows = []
    for iso3 in sorted(countries.AFRICA):
        path = CACHE / "osm_financial" / f"{iso3}.zip"
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            try:
                url = OSM_FINANCIAL_URL.format(ISO3=iso3, iso3=iso3.lower())
                with urllib.request.urlopen(url, timeout=120) as response:
                    path.write_bytes(response.read())
            except urllib.error.HTTPError as e:
                echo(f"  osm_financial {iso3}: not available ({e.code})")
                continue
        with zipfile.ZipFile(path) as archive:
            features = json.load(io.TextIOWrapper(archive.open("financial_services.geojson"), "utf-8"))[
                "features"
            ]
            readme = archive.read("README.txt").decode()
        year = int(readme.split("Snapshot:")[1].split()[0][:4])
        for f in features:
            category = ACCESS_CATEGORIES.get(f["properties"].get("amenity") or "")
            if not category or not f.get("geometry"):
                continue
            centre = shape(f["geometry"]).centroid  # a building outline counts by its centre
            rows.append({
                "record_id": f"osm:{f['properties']['id']}", "lat": centre.y, "lon": centre.x,
                "country_iso2": ISO2_OF[iso3], "year": year, "category": category,
                "name": f["properties"].get("name"),
            })  # fmt: skip
    out = pd.DataFrame(rows).drop_duplicates("record_id")
    out["source"], out["record_type"] = "osm_financial", "access_point"
    out["variable"], out["value"], out["spatial_precision_m"] = "access_point", 1.0, 20
    echo(f"  osm_financial: {len(out)} places in {out['country_iso2'].nunique()} countries")
    return out


# name -> function returning records in the columns of POINT_COLUMNS (missing ones become empty)
SOURCES: dict[str, Callable[..., pd.DataFrame]] = {
    "meta_rwi": rwi_points,
    "osm_financial": osm_financial_points,
}

# The panel's value columns: name -> (SQL aggregate, SQL condition on the records it is taken over)
PANEL_COLUMNS = {
    "rwi_mean": ("avg(value)", "variable = 'rwi'"),
    "rwi_error": ("avg(value)", "variable = 'rwi_error'"),
    "n_bank_branches": ("count(*)", "category = 'bank_branch'"),
    "n_atms": ("count(*)", "category = 'atm'"),
    "n_mm_agents": ("count(*)", "category = 'mobile_money_agent'"),
    "n_access_points_total": ("count(*)", "variable = 'access_point'"),
}


def build_points(con, echo=print) -> None:
    """All sources into the table `points`, with the H3 cell and the district of each record."""
    frames = []
    for name, load in SOURCES.items():
        frame = load(echo=echo)
        frames.append(frame.reindex(columns=POINT_COLUMNS))
        echo(f"  {name}: {len(frame)} rows")
    records = pd.concat(frames, ignore_index=True)  # noqa: F841  (read by DuckDB below)
    con.execute(
        f"""CREATE OR REPLACE TABLE points AS
            SELECT r.*, h3_latlng_to_cell_string(r.lat, r.lon, {H3_RESOLUTION}) AS h3_index,
                   d.id AS adm2_id
            FROM records r LEFT JOIN districts d
              ON r.lon BETWEEN d.xmin AND d.xmax AND r.lat BETWEEN d.ymin AND d.ymax
             AND ST_Contains(d.geom, ST_Point(r.lon, r.lat))
            WHERE r.lat IS NOT NULL AND r.lon IS NOT NULL"""
    )
    con.execute(
        f"""COPY (SELECT *, ST_Point(lon, lat) AS geometry FROM points)
            TO '{OUT / "econ_points.parquet"}' (FORMAT parquet)"""
    )
    # the financial access points again as a small file for the map
    places = con.execute(
        "SELECT round(lon, 5), round(lat, 5), category, name FROM points WHERE variable = 'access_point'"
    ).fetchall()
    features = [
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]},
         "properties": {"category": category, "name": name}}
        for lon, lat, category, name in places
    ]  # fmt: skip
    (OUT / "financial_access_points.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": features}, separators=(",", ":"))
    )


def build_panel(con, echo=print) -> None:
    """One row per unit (H3 cell or district) and year, with the number of records per source."""
    columns = ",\n".join(
        f"{aggregate} FILTER (WHERE {condition}) AS {name}"
        for name, (aggregate, condition) in PANEL_COLUMNS.items()
    )
    units = (("h3_index", f"h3_{H3_RESOLUTION}"), ("adm2_id", "adm2"))
    selects = [
        f"""SELECT {unit} AS unit_id, '{unit_type}' AS unit_type, year, {columns},
                   count(DISTINCT record_id) AS n_records,
                   string_agg(DISTINCT source, ',' ORDER BY source) AS sources
            FROM points WHERE {unit} IS NOT NULL AND year IS NOT NULL GROUP BY ALL"""
        for unit, unit_type in units
    ]
    con.execute(f"CREATE OR REPLACE TABLE panel AS {' UNION ALL '.join(selects)}")
    con.execute(f"COPY panel TO '{OUT / 'econ_panel.parquet'}' (FORMAT parquet)")
    for unit_type, n in con.execute("SELECT unit_type, count(*) FROM panel GROUP BY 1 ORDER BY 1").fetchall():
        echo(f"  panel: {n} rows for {unit_type}")


def build_links(con, echo=print) -> None:
    """For every NGO activity location and distance band: per variable, the latest year with
    data before the activity started (baseline) and the first after it ended (follow-up)."""
    con.execute(
        f"""CREATE OR REPLACE TABLE sites AS
            SELECT activity_id, lat, lon, year(CAST(start_date AS DATE)) AS start_year,
                   year(CAST(end_date AS DATE)) AS end_year
            FROM read_parquet('{NGO_ACTIVITIES}')
            WHERE source = 'iati' AND lat IS NOT NULL AND start_date IS NOT NULL"""
    )
    outer_km = max(high for _, high in DISTANCE_BANDS_KM)
    bands = " ".join(f"WHEN km < {high} THEN '{low}-{high} km'" for low, high in DISTANCE_BANDS_KM)
    aggregates = ", ".join(
        f"{aggregate} FILTER (WHERE {condition}) AS {name}"
        for name, (aggregate, condition) in PANEL_COLUMNS.items()
    )
    names = list(PANEL_COLUMNS)
    # One degree of latitude is 111.2 km; the box is a first cut, the distance decides.
    con.execute(
        f"""CREATE OR REPLACE TABLE near AS
            WITH pairs AS (
                SELECT s.activity_id, s.lat, s.lon, s.start_year, s.end_year, p.year, p.variable, p.value, p.category,
                       111.2 * sqrt(pow(s.lat - p.lat, 2) + pow((s.lon - p.lon) * cos(radians(s.lat)), 2)) AS km
                FROM sites s JOIN points p
                  ON p.lat BETWEEN s.lat - {outer_km / 111.2} AND s.lat + {outer_km / 111.2}
                 AND p.lon BETWEEN s.lon - {outer_km / 111.2} / cos(radians(s.lat))
                               AND s.lon + {outer_km / 111.2} / cos(radians(s.lat))
            )
            SELECT activity_id, lat, lon, start_year, end_year, CASE {bands} END AS distance_band, year,
                   {aggregates}
            FROM pairs p WHERE km < {outer_km} GROUP BY ALL"""
    )
    baseline = ", ".join(f"arg_max({n}, year) FILTER (WHERE year < start_year AND {n} IS NOT NULL AND {n} <> 0) AS baseline_{n}" for n in names)  # fmt: skip
    followup = ", ".join(f"arg_min({n}, year) FILTER (WHERE year > coalesce(end_year, start_year) AND {n} IS NOT NULL AND {n} <> 0) AS followup_{n}" for n in names)  # fmt: skip
    con.execute(
        f"""COPY (
                SELECT activity_id, lat, lon, distance_band, start_year, end_year,
                       max(year) FILTER (WHERE year < start_year) AS baseline_year, {baseline},
                       min(year) FILTER (WHERE year > coalesce(end_year, start_year)) AS followup_year, {followup},
                       min(year) FILTER (WHERE year > coalesce(end_year, start_year))
                         - max(year) FILTER (WHERE year < start_year) AS years_gap
                FROM near GROUP BY ALL ORDER BY activity_id, distance_band
            ) TO '{OUT / "ngo_econ_links.parquet"}' (FORMAT parquet)"""
    )
    n = con.execute(f"SELECT count(*) FROM read_parquet('{OUT / 'ngo_econ_links.parquet'}')").fetchone()[0]
    echo(f"  links: {n} rows (activity location x distance band)")


def build(echo=print) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial; INSTALL h3 FROM community; LOAD h3;")
    con.execute(f"ATTACH '{config.DB_PATH}' AS app (READ_ONLY)")
    # districts, and provinces where a country has no districts, with a bounding box for the join
    con.execute(
        """CREATE TABLE districts AS
           SELECT id, country, geom, ST_XMin(geom) AS xmin, ST_XMax(geom) AS xmax,
                  ST_YMin(geom) AS ymin, ST_YMax(geom) AS ymax
           FROM app.region r
           WHERE level = (SELECT max(level) FROM app.region x WHERE x.country = r.country)"""
    )
    con.execute("DETACH app")
    echo("points")
    build_points(con, echo)
    echo("panel")
    build_panel(con, echo)
    echo("links to NGO activities")
    build_links(con, echo)


def report(echo=print) -> None:
    """data/econ/coverage_report.md: which source covers which country and year, and how thin
    the units are. Access and licence of every source: docs/econ-sources.md."""
    con = duckdb.connect()
    points, panel, links = (f"read_parquet('{OUT / name}')" for name in
                            ("econ_points.parquet", "econ_panel.parquet", "ngo_econ_links.parquet"))  # fmt: skip
    name_of = {iso2: countries.NAME[iso3] for iso3, iso2 in ISO2_OF.items()}

    def table(frame: pd.DataFrame) -> str:
        head = "| " + " | ".join(map(str, frame.columns)) + " |\n|" + "---|" * len(frame.columns)
        rows = ("| " + " | ".join("" if pd.isna(v) else f"{v:,}" if isinstance(v, (int, float)) else str(v)
                                  for v in row) + " |" for row in frame.itertuples(index=False))  # fmt: skip
        return "\n".join([head, *rows])

    by_country = con.execute(
        f"""PIVOT (SELECT country_iso2, source || ' ' || year AS source_year, record_id FROM {points})
            ON source_year USING count(DISTINCT record_id) GROUP BY country_iso2 ORDER BY country_iso2"""
    ).df()
    by_country.insert(0, "country", by_country.pop("country_iso2").map(lambda c: name_of.get(c, c)))
    thin = con.execute(
        f"""SELECT unit_type, count(*) AS "rows (unit and year)", count(*) FILTER (WHERE n_records < 3) AS "fewer than 3 records",
                   count(*) FILTER (WHERE rwi_mean IS NOT NULL) AS "with wealth index",
                   count(*) FILTER (WHERE n_access_points_total > 0) AS "with a financial access point"
            FROM {panel} GROUP BY 1 ORDER BY 1"""
    ).df()
    linked = con.execute(
        f"""SELECT distance_band, count(*) AS "activity locations",
                   count(baseline_year) AS "with a baseline", count(followup_year) AS "with a follow-up"
            FROM {links} GROUP BY 1 ORDER BY 1"""
    ).df()
    text = [
        "# Economic layer: coverage report", "",
        ("Sources, access and licences: `docs/econ-sources.md`. Only two sources are loaded, both single "
        "snapshots, so the panel has one year per source and no change over time."), "",
        "## Records per country, source and year", "", table(by_country), "",
        "## Units in the panel", "",
        ("A value from fewer than 3 records is thin; for the wealth index a 5 km2 cell holds about one tile, "
        "so thin cells are the rule there and districts are the safer unit."), "", table(thin), "",
        "## Links to NGO activity locations", "",
        ("Baseline is the last year with data before the activity started, follow-up the first after it "
        "ended. With snapshots from 2021 and 2026 most activities have one or the other, rarely both."), "",
        table(linked), "",
        "## Not in this report", "",
        ("The map of loan density against NGO activity density needs the Kiva loans, which are not loaded "
        "(see `docs/econ-sources.md`)."), "",
    ]  # fmt: skip
    (OUT / "coverage_report.md").write_text("\n".join(text), encoding="utf-8")
    echo(f"wrote {OUT / 'coverage_report.md'}")


if __name__ == "__main__":
    build()
    report()
