"""Water Point Data Exchange (WPdx+) ingestion.

Verified against the live portal (2026-11):
  portal   https://data.waterpointdata.org  (Socrata, no login)
  dataset  eqje-vguj  "Water Point Data Exchange - Plus (WPdx+)"
  One row per water point (`wpdx_id` is unique; rows are the latest report).

Things to know about the data (Uganda, 98,767 rows):
  - `installer` is filled for only ~4 % of rows. `source`, the organisation
    that reported the record, is always filled and is often the NGO itself.
  - `status_id` (was water available on the visit: Yes / No / Unknown) and
    `status_clean` (categorised condition) can disagree, so both are kept.
  - `install_year` contains a few impossible values (e.g. 2040). Values are
    stored as reported; filtering belongs to the analysis.
"""

import io
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd

from waterpoint import config
from waterpoint.countries import iso3_of
from waterpoint.db import core as db

PORTAL = "https://data.waterpointdata.org"
DATASET_ID = "eqje-vguj"
SOURCE = f"wpdx-plus/{DATASET_ID}"
PAGE_SIZE = 50_000

# water_point column -> WPdx+ field
FIELDS = {
    "wpdx_id": "wpdx_id",
    "lat": "lat_deg",
    "lon": "lon_deg",
    "country": "clean_country_name",
    "adm1": "clean_adm1",
    "adm2": "clean_adm2",
    "adm3": "clean_adm3",
    "install_year": "install_year",
    "installer": "installer",
    "source": "source",
    "report_date": "report_date",
    "status_id": "status_id",
    "status_clean": "status_clean",
    "water_source_category": "water_source_category",
    "water_source_clean": "water_source_clean",
    "water_tech_category": "_water_tech_category",
    "water_tech_clean": "water_tech_clean",
    "management_clean": "management_clean",
    "rehab_year": "rehab_year",
    "rehabilitator": "rehabilitator",
    "is_urban": "is_urban",
    "local_population": "local_population",
    "distance_to_town_m": "distance_to_town",
}


# Who is behind a water point: 'government' or 'ngo' (meaning non-governmental:
# NGOs, UN agencies, researchers, companies). WPDx has no such field, so this is
# a rule over two free-text columns:
#   1. a government installer                    -> government
#   2. any other named installer                 -> ngo
#   3. no usable installer (84 % of all rows):
#        reported by a government body           -> government
#        reported by anyone else                 -> ngo
# Step 3 is a guess from who *reported* the point, not who built it. The lists
# cover the large reporters and installers; the long tail (about 2,900 distinct
# installer spellings) falls through to 'ngo'.
GOVERNMENT_INSTALLERS = (
    "government", "local government", "central government", "govt", "local_govt", "central_govt",
    "gou", "grz", "dwe", "rwe", "water department", "salwaco", "gvwc", "ministry_of_ed", "nwsc",
    "national_water", "nusaf", "paf", "wdd", "nurp",
)  # fmt: skip
UNINFORMATIVE_INSTALLERS = (
    "other", "other (please specify)", ":don't know", "ngo", "community", "private", "4",
)  # fmt: skip
# Reporting organisations treated as government. The last four are national
# water point inventories or data programmes run with governments; that reading
# is mine and worth checking: WASH Liberia, Zimbabwe RWIMS, GRID3, Virtual Kenya.
GOVERNMENT_SOURCE_REGEX = (
    "ministry|department|water office|amhara region|^cwsa$|^wash liberia$"
    "|management information system|^grid3$|^virtual kenya$"
)


def _sql_list(values: tuple[str, ...]) -> str:
    return "(" + ", ".join("'" + v.replace("'", "''") + "'" for v in values) + ")"


ORG_TYPE_SQL = f"""CASE
    WHEN lower(installer) IN {_sql_list(GOVERNMENT_INSTALLERS)} THEN 'government'
    WHEN lower(installer) = 'ngo' THEN 'ngo'
    WHEN installer IS NOT NULL AND lower(installer) NOT IN {_sql_list(UNINFORMATIVE_INSTALLERS)} THEN 'ngo'
    WHEN regexp_matches(lower(source), '{GOVERNMENT_SOURCE_REGEX}') THEN 'government'
    ELSE 'ngo'
END"""


def fetch_country(country: str, refresh: bool = False) -> pd.DataFrame:
    """All WPdx+ rows of one country, cached as Parquet under data/cache/wpdx/."""
    path = cache_path(country)
    if path.exists() and not refresh:
        return pd.read_parquet(path)

    pages = []
    while True:
        page = _fetch_page(country, offset=sum(len(p) for p in pages))
        pages.append(page)
        if len(page) < PAGE_SIZE:
            break
    raw = pd.concat(pages, ignore_index=True)
    df = clean(raw)
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False)
    return df


def clean(raw: pd.DataFrame) -> pd.DataFrame:
    """Rename to our column names and give every column its type."""
    df = raw.rename(columns={v: k for k, v in FIELDS.items()})[list(FIELDS)].copy()
    for col in ("lat", "lon", "local_population", "distance_to_town_m"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    for col in ("install_year", "rehab_year"):
        df[col] = pd.to_numeric(df[col], errors="coerce").astype("Int64")
    df["report_date"] = pd.to_datetime(df["report_date"], errors="coerce").dt.date
    df["is_urban"] = df["is_urban"].map({"True": True, "False": False}).astype("boolean")
    typed = ["lat", "lon", "local_population", "distance_to_town_m", "install_year", "rehab_year"]
    for col in df.columns.difference([*typed, "report_date", "is_urban"]):
        stripped = df[col].astype("string").str.strip()
        df[col] = stripped.mask(stripped == "")  # empty -> missing
    return df.dropna(subset=["wpdx_id", "lat", "lon"]).drop_duplicates("wpdx_id")


def load_wpdx(country: str = "Uganda", refresh: bool = False) -> int:
    """Fetch one country and upsert it into the `water_point` table. Idempotent."""
    df = fetch_country(country, refresh)
    db.init_db()
    with db.connect() as con:
        con.execute(
            f"""INSERT OR REPLACE INTO water_point
                SELECT {", ".join(FIELDS)}, ST_Point(lon, lat), ?, now()::TIMESTAMP FROM df""",
            [SOURCE],
        )
    return len(df)


def load_all(refresh: bool = False, echo=print) -> int:
    """Load every country WPDx has. Returns the total number of water points."""
    total = 0
    for country, n_expected in list_countries():
        n = load_wpdx(country, refresh)
        total += n
        echo(f"  {country}: {n}" + ("" if n == n_expected else f" (portal lists {n_expected})"))
    return total


def _sql_text(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def water_points_to_interventions(countries: list[str] | None = None, echo=print) -> int:
    """Copy WPDx water points into `intervention` (sector 'water') so that water is
    traceable to organisations the same way as the other sectors.

    The organisation is the installer when one is named, otherwise the
    reporting organisation (`org_role` says which). `meta.org_type` is the
    rule-based government / ngo guess (see ORG_TYPE_SQL).
    """
    from waterpoint.pipeline.regions import COUNTRIES

    db.init_db()
    with db.connect(read_only=True) as con:
        spelled = [r[0] for r in con.execute("SELECT DISTINCT country FROM water_point").fetchall()]
    # WPDx country name -> ISO3, for the African countries (WPDx also covers a few elsewhere)
    names = {n: iso3 for n in spelled if (iso3 := iso3_of(n))}
    wanted = [n for n, iso3 in names.items() if iso3 in (countries or list(COUNTRIES))]
    unusable = _sql_list(UNINFORMATIVE_INSTALLERS)
    db.init_db()
    with db.connect() as con:
        con.execute("DELETE FROM intervention WHERE source = 'wpdx'")
        con.execute(
            f"""CREATE OR REPLACE TEMP TABLE wp AS
                SELECT w.*, {ORG_TYPE_SQL} AS org_type_guess,
                       installer IS NOT NULL AND lower(installer) NOT IN {unusable} AS has_installer,
                       CASE country {" ".join(f"WHEN {_sql_text(n)} THEN '{i}'" for n, i in names.items())} END AS iso3
                FROM water_point w WHERE list_contains(?, country)""",
            [wanted],
        )
        con.execute(
            """CREATE OR REPLACE TEMP TABLE wp_org AS
               SELECT *, 'name:' || left(trim(regexp_replace(lower(
                          CASE WHEN has_installer THEN installer ELSE source END), '[^a-z0-9]+', ' ', 'g')), 80) AS oid,
                      CASE WHEN has_installer THEN installer ELSE source END AS org_name
               FROM wp"""
        )
        con.execute(
            """INSERT OR IGNORE INTO organisation
               SELECT oid, any_value(org_name), mode(org_type_guess), NULL, 'wpdx' FROM wp_org GROUP BY oid"""
        )
        con.execute(
            """INSERT INTO intervention
               SELECT 'wpdx:' || wpdx_id, 'water', 'wpdx', wpdx_id,
                      coalesce(water_tech_clean, water_source_clean, 'Water point'), oid,
                      CASE WHEN has_installer THEN 'installer' ELSE 'reporter' END,
                      iso3, lat, lon, concat_ws(', ', adm3, adm2), 'point',
                      (SELECT r.id FROM region r WHERE r.country = iso3 AND r.level = 2
                          AND ST_Contains(r.geom, w.geom) LIMIT 1),
                      CASE WHEN install_year BETWEEN 1900 AND 2026 THEN make_date(install_year, 7, 1) END,
                      NULL, NULL,
                      json_object('status_id', status_id, 'status_clean', status_clean,
                                  'report_date', report_date, 'org_type', org_type_guess)
               FROM wp_org w"""
        )
        n = con.execute("SELECT count(*) FROM intervention WHERE source = 'wpdx'").fetchone()[0]
    echo(f"  {n} water points copied into intervention")
    return n


# --- network (mocked in tests) -------------------------------------------------


def _fetch_page(country: str, offset: int) -> pd.DataFrame:
    query = urllib.parse.urlencode(
        {
            "$select": ",".join(FIELDS.values()),
            "$where": f"clean_country_name='{country.replace(chr(39), chr(39) * 2)}'",
            "$order": "row_id",
            "$limit": PAGE_SIZE,
            "$offset": offset,
        }
    )
    url = f"{PORTAL}/resource/{DATASET_ID}.csv?{query}"
    with urllib.request.urlopen(url, timeout=300) as response:
        return pd.read_csv(io.BytesIO(response.read()), dtype=str, keep_default_na=False)


def list_countries() -> list[tuple[str, int]]:
    """(country, row count) for every country in the dataset, largest first."""
    query = urllib.parse.urlencode(
        {
            "$select": "clean_country_name,count(*) as n",
            "$where": "clean_country_name is not null",
            "$group": "clean_country_name",
            "$order": "n desc",
        }
    )
    url = f"{PORTAL}/resource/{DATASET_ID}.csv?{query}"
    with urllib.request.urlopen(url, timeout=300) as response:
        df = pd.read_csv(io.BytesIO(response.read()))
    return [(r.clean_country_name, int(r.n)) for r in df.itertuples()]


def cache_path(country: str) -> Path:
    return config.CACHE_DIR / "wpdx" / f"{country.lower().replace(' ', '_')}.parquet"
