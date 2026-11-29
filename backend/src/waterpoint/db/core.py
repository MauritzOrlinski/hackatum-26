"""DuckDB access: one file, spatial extension, three tables.

DuckDB allows a single writing process at a time. Connections here are opened
for one short unit of work and closed again, so the pipeline (writer) and the
API (read-only) can run side by side.
"""

import json
import time
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import duckdb

from waterpoint import config
from waterpoint.providers.base import IndicatorRow

SCHEMA = """
-- One row per analysis geometry. `parent_point_id` groups the site and control
-- of one location; a later `water_point` table (WPDx) uses the same id as its
-- primary key, so no change is needed here when it arrives.
CREATE TABLE IF NOT EXISTS aoi (
    id              TEXT PRIMARY KEY,          -- '<parent_point_id>-site' | '-control'
    name            TEXT NOT NULL,
    kind            TEXT NOT NULL CHECK (kind IN ('site', 'control')),
    parent_point_id TEXT NOT NULL,
    geom            GEOMETRY NOT NULL,         -- EPSG:4326
    install_date    DATE,
    meta            JSON
);

CREATE TABLE IF NOT EXISTS indicator_value (
    aoi_id       TEXT NOT NULL,
    indicator    TEXT NOT NULL,                -- 'ndvi_dry' | 'ntl' | later ones
    period_start DATE NOT NULL,
    period_end   DATE NOT NULL,
    value        DOUBLE,                       -- NULL = no usable data
    quality      DOUBLE,                       -- meaning depends on the indicator
    source       TEXT NOT NULL,
    meta         JSON,
    computed_at  TIMESTAMP NOT NULL,
    PRIMARY KEY (aoi_id, indicator, period_start)
);

-- Water points from WPDx (see pipeline/wpdx.py). When a water point is analysed,
-- its AOIs use `wpdx_id` as `aoi.parent_point_id`.
CREATE TABLE IF NOT EXISTS water_point (
    wpdx_id               TEXT PRIMARY KEY,
    lat                   DOUBLE NOT NULL,
    lon                   DOUBLE NOT NULL,
    country               TEXT,
    adm1                  TEXT,
    adm2                  TEXT,
    adm3                  TEXT,
    install_year          INTEGER,           -- as reported; contains a few impossible years
    installer             TEXT,              -- who built it; filled for few rows
    source                TEXT,              -- who reported the record
    report_date           DATE,              -- date of the status observation
    status_id             TEXT,              -- water available on the visit: Yes | No | Unknown
    status_clean          TEXT,              -- categorised condition, can disagree with status_id
    water_source_category TEXT,
    water_source_clean    TEXT,
    water_tech_category   TEXT,
    water_tech_clean      TEXT,
    management_clean      TEXT,
    rehab_year            INTEGER,
    rehabilitator         TEXT,
    is_urban              BOOLEAN,
    local_population      DOUBLE,            -- people within 1 km
    distance_to_town_m    DOUBLE,
    geom                  GEOMETRY NOT NULL, -- EPSG:4326 point
    dataset               TEXT NOT NULL,
    loaded_at             TIMESTAMP NOT NULL
);

-- ---------------------------------------------------------------------------
-- Sector-neutral model: who did what, where, when, and what changed there.
-- ---------------------------------------------------------------------------

-- Administrative areas (geoBoundaries). Outcomes that cannot be tied to a
-- site are measured per region and shared between the organisations active
-- there (see pipeline/attribution.py).
CREATE TABLE IF NOT EXISTS region (
    id      TEXT PRIMARY KEY,          -- geoBoundaries shapeID
    country TEXT NOT NULL,             -- ISO3
    level   INTEGER NOT NULL,          -- 1 = province/region, 2 = district/county
    name    TEXT NOT NULL,
    geom    GEOMETRY NOT NULL,         -- EPSG:4326, simplified
    source  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS organisation (
    id       TEXT PRIMARY KEY,         -- IATI organisation ref, else 'name:<normalised name>'
    name     TEXT NOT NULL,
    org_type TEXT,                     -- 'ngo' | 'government' | 'multilateral' | 'private' | 'academic' | 'other'
    iati_type_code TEXT,
    source   TEXT NOT NULL
);

-- One row per (activity, sector, place). A site-level record from a sector
-- registry (a well, a mini-grid, a net distribution) is one row; an IATI
-- activity becomes one row per sector and reported location.
CREATE TABLE IF NOT EXISTS intervention (
    id                 TEXT PRIMARY KEY,
    sector             TEXT NOT NULL,   -- 'water' | 'forest' | 'energy' | 'other'
    source             TEXT NOT NULL,   -- 'iati' | 'wpdx' | ...
    source_id          TEXT NOT NULL,   -- id in the source (e.g. iati-identifier)
    title              TEXT,
    organisation_id    TEXT,            -- who carried it out (implementer if known, else reporter)
    org_role           TEXT,            -- 'implementing' | 'reporting' | 'operator' | ...
    country            TEXT NOT NULL,   -- ISO3
    lat                DOUBLE,
    lon                DOUBLE,
    location_name      TEXT,
    location_precision TEXT NOT NULL,   -- 'point' | 'place' | 'area' | 'country'
    region_id          TEXT,            -- level-2 region containing the point, if any
    start_date         DATE,
    end_date           DATE,
    budget_usd         DOUBLE,          -- this row's share of the activity budget
    meta               JSON
);

-- Boundary of an intervention that covers an area (a forest project), simplified.
CREATE TABLE IF NOT EXISTS intervention_area (
    intervention_id TEXT PRIMARY KEY,
    geom            GEOMETRY NOT NULL,  -- EPSG:4326
    area_km2        DOUBLE,
    parts           INTEGER,            -- number of separate polygons
    vertices        INTEGER
);

-- Every organisation named on an activity, with its role (an activity often
-- has a funder, an intermediary and an implementer).
CREATE TABLE IF NOT EXISTS intervention_org (
    source          TEXT NOT NULL,
    source_id       TEXT NOT NULL,
    organisation_id TEXT NOT NULL,
    role            TEXT NOT NULL,      -- 'reporting' | 'funding' | 'accountable' | 'extending' | 'implementing'
    PRIMARY KEY (source, source_id, organisation_id, role)
);

-- Outcome and context measurements per region and period.
CREATE TABLE IF NOT EXISTS region_indicator (
    region_id    TEXT NOT NULL,
    indicator    TEXT NOT NULL,
    period_start DATE NOT NULL,
    period_end   DATE NOT NULL,
    value        DOUBLE,
    source       TEXT NOT NULL,
    computed_at  TIMESTAMP NOT NULL,
    PRIMARY KEY (region_id, indicator, period_start)
);

-- Who shares a region's outcome in a sector, and with what weight.
--
-- A regional outcome (forest loss in a district, say) cannot be tied to one
-- organisation, so it is shared between the organisations with located
-- activities there: by reported budget when every one of them reports a
-- budget (`share_method` = 'budget'), otherwise equally ('equal'). This is a
-- sharing rule, not attribution: it says nothing about who caused what.
--
-- Rules: implementers stand for an activity, the reporter only when no
-- implementer is named; an activity's budget is divided equally between its
-- implementers; coordinates shared by 25 or more activities are treated as
-- placeholders (a capital, a head office) and left out.
CREATE OR REPLACE VIEW region_sector_org AS
WITH located AS (
    SELECT * FROM intervention
    WHERE region_id IS NOT NULL
      AND coalesce(TRY_CAST(json_extract(meta, '$.coordinate_shared_by') AS INTEGER), 1) < 25
),
actors AS (
    SELECT l.id, l.region_id, l.sector, l.source_id, l.budget_usd, l.start_date, l.end_date,
           coalesce(io.organisation_id, l.organisation_id) AS organisation_id,
           count(*) OVER (PARTITION BY l.id) AS n_actors
    FROM located l
    LEFT JOIN intervention_org io
           ON io.source = l.source AND io.source_id = l.source_id AND io.role = 'implementing'
),
per_org AS (
    SELECT region_id, sector, organisation_id,
           count(DISTINCT source_id) AS n_activities,
           sum(budget_usd / n_actors) AS budget_usd,
           count(*) FILTER (WHERE budget_usd IS NULL) AS rows_without_budget,
           min(start_date) AS first_start,
           max(end_date) AS last_end
    FROM actors
    WHERE organisation_id IS NOT NULL
    GROUP BY ALL
)
SELECT region_id, sector, organisation_id, n_activities, budget_usd, first_start, last_end,
       CASE WHEN bool_and(rows_without_budget = 0) OVER w THEN 'budget' ELSE 'equal' END AS share_method,
       CASE WHEN bool_and(rows_without_budget = 0) OVER w
            THEN budget_usd / sum(budget_usd) OVER w
            ELSE 1.0 / count(*) OVER w END AS share
FROM per_org
WINDOW w AS (PARTITION BY region_id, sector);

-- NGO activities for the map's activity layer, one row per activity and location
-- (see pipeline/ngo_load.py). Kept apart from `intervention`: the same IATI activities
-- are in there too, loaded from another access point for the organisation pages.
CREATE TABLE IF NOT EXISTS ngo_activity (
    activity_id        TEXT NOT NULL,
    source             TEXT NOT NULL,   -- 'iati' | 'hdx_3w'
    map_key            TEXT NOT NULL,   -- what counts as one activity on the map
    organisation_id    TEXT,            -- same keys as organisation.id
    org_name           TEXT,
    org_type           TEXT,
    sector             TEXT NOT NULL,   -- 'water' | 'forest' | 'energy' | 'other'
    sector_code        TEXT,
    country            TEXT,            -- ISO3
    lat                DOUBLE NOT NULL,
    lon                DOUBLE NOT NULL,
    location_precision TEXT,            -- 'point' | 'ADM2' | 'ADM1'
    start_date         DATE,
    end_date           DATE,
    budget_usd         DOUBLE,
    title              TEXT
);

-- Walking time to the nearest service at single analysed sites, estimated three ways
-- (see pipeline/access.py).
CREATE TABLE IF NOT EXISTS site_access (
    point_id          TEXT NOT NULL,     -- aoi.parent_point_id
    service           TEXT NOT NULL,     -- 'health'
    n_facilities      INTEGER,           -- facilities OpenStreetMap has within the search radius
    n_junctions       INTEGER,           -- size of the road network used
    grid_walk_min     DOUBLE,            -- travel-time model (MAP 2019), on foot
    grid_motor_min    DOUBLE,            -- same, motorised
    shortest_walk_min DOUBLE,            -- quickest route on the OpenStreetMap network
    walk_probability  DOUBLE,            -- share of random walks that reach a facility
    walk_min          DOUBLE,            -- mean walking time of those that do
    walk_steps        DOUBLE,
    on_network        BOOLEAN,           -- false: the site is too far from any mapped road
    params            JSON,
    computed_at       TIMESTAMP NOT NULL,
    PRIMARY KEY (point_id, service)
);

-- The order book of the market view: one row each time someone states the yearly rate at
-- which they would lend to an NGO (see market.py).
CREATE TABLE IF NOT EXISTS quote (
    organisation_id TEXT NOT NULL,
    rate_pct        DOUBLE NOT NULL,
    created_at      TIMESTAMP NOT NULL
);
-- Quotes made before there were accounts have no account.
ALTER TABLE quote ADD COLUMN IF NOT EXISTS account_id TEXT;
-- A quote of an account is a position: money it would lend at that rate, and how sure it is.
ALTER TABLE quote ADD COLUMN IF NOT EXISTS amount_eur DOUBLE;
ALTER TABLE quote ADD COLUMN IF NOT EXISTS confidence DOUBLE;  -- 0 to 1

-- People who quote (see accounts.py). The password is stored as a salted scrypt hash, a
-- session as the hash of the token in the visitor's cookie.
CREATE TABLE IF NOT EXISTS account (
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL,          -- as typed; unique without regard to case
    password_hash TEXT NOT NULL,
    created_at    TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS session (
    token_hash TEXT PRIMARY KEY,
    account_id TEXT NOT NULL,
    created_at TIMESTAMP NOT NULL
);

-- NGOs an account follows without having quoted, with the market rate on the day it started.
CREATE TABLE IF NOT EXISTS tracker (
    account_id      TEXT NOT NULL,
    organisation_id TEXT NOT NULL,
    rate_pct        DOUBLE NOT NULL,
    created_at      TIMESTAMP NOT NULL,
    PRIMARY KEY (account_id, organisation_id)
);

-- Whether the districts an organisation worked in improved, and its share of them (see
-- contribution.py, which fills both tables from scratch).
CREATE TABLE IF NOT EXISTS ngo_engagement (
    organisation_id TEXT NOT NULL,
    region_id       TEXT NOT NULL,
    start_year      INTEGER,           -- of its first located activity in the district
    activities      INTEGER NOT NULL,
    budget_usd      DOUBLE,
    share           DOUBLE NOT NULL,   -- of the district, among all organisations recorded there
    share_method    TEXT NOT NULL,     -- 'budget' | 'activities'
    other_orgs      INTEGER NOT NULL,
    change          DOUBLE,            -- night lights, before to after the start
    result          TEXT,              -- 'improved' | 'no effect' | 'worsened'; NULL = not measurable
    PRIMARY KEY (organisation_id, region_id)
);

CREATE TABLE IF NOT EXISTS ngo_contribution (
    organisation_id   TEXT PRIMARY KEY,
    districts         INTEGER NOT NULL,
    measured          INTEGER NOT NULL,
    improved          INTEGER NOT NULL,
    no_effect         INTEGER NOT NULL,
    worsened          INTEGER NOT NULL,
    budget_usd        DOUBLE,
    owned_improved    DOUBLE NOT NULL,   -- sum of its shares in improved districts
    owned_measured    DOUBLE NOT NULL,
    median_other_orgs DOUBLE NOT NULL,
    p_value           DOUBLE,
    verdict           TEXT NOT NULL      -- 'evidence found' | 'inconclusive' | 'no evidence'
);

-- The same question at single places: night lights at an NGO's site against the ring around
-- it, before and after the start (filled by contribution.py from the sites of
-- `pipeline add-ngo-sites`).
CREATE TABLE IF NOT EXISTS ngo_site (
    point_id        TEXT PRIMARY KEY,
    organisation_id TEXT NOT NULL,
    name            TEXT,
    start_year      INTEGER NOT NULL,
    change          DOUBLE NOT NULL,   -- nW/cm2/sr, site minus ring, after minus before
    low             DOUBLE,
    high            DOUBLE,
    result          TEXT NOT NULL      -- 'improved' | 'no effect' | 'worsened'
);
ALTER TABLE ngo_contribution ADD COLUMN IF NOT EXISTS sites INTEGER DEFAULT 0;
ALTER TABLE ngo_contribution ADD COLUMN IF NOT EXISTS sites_improved INTEGER DEFAULT 0;
ALTER TABLE ngo_contribution ADD COLUMN IF NOT EXISTS sites_worsened INTEGER DEFAULT 0;

CREATE TABLE IF NOT EXISTS pipeline_run (
    id          TEXT PRIMARY KEY,
    started_at  TIMESTAMP NOT NULL,
    finished_at TIMESTAMP,
    params      JSON,
    status      TEXT NOT NULL,                 -- 'running' | 'ok' | 'partial' | 'failed' | 'interrupted'
    log         TEXT
);
"""


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


@contextmanager
def connect(read_only: bool = False):
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    # Another process may hold the file lock for a while (a bulk load, say), and inside one
    # process DuckDB refuses a read-only and a writing connection at the same moment (a
    # visitor loading the map while another submits a quote). Wait up to two minutes for either.
    for attempt in range(240):
        try:
            con = duckdb.connect(str(config.DB_PATH), read_only=read_only)
            break
        except (duckdb.IOException, duckdb.ConnectionException):
            if attempt == 239:
                raise
            time.sleep(0.5)
    try:
        con.execute("INSTALL spatial; LOAD spatial; SET geometry_always_xy = true;")  # lon, lat order
        yield con
    finally:
        con.close()


def init_db() -> None:
    with connect() as con:
        con.execute(SCHEMA)


# --- aoi ---------------------------------------------------------------------


def upsert_aoi(con, *, id, name, kind, parent_point_id, geom_wkt, install_date, meta) -> None:
    con.execute(
        "INSERT OR REPLACE INTO aoi VALUES (?, ?, ?, ?, ST_GeomFromText(?), ?, ?)",
        [id, name, kind, parent_point_id, geom_wkt, install_date, json.dumps(meta)],
    )


AOI_COLUMNS = "id, name, kind, parent_point_id, ST_AsGeoJSON(geom), install_date, meta"


def _aoi_dict(row) -> dict:
    return {
        "id": row[0],
        "name": row[1],
        "kind": row[2],
        "parent_point_id": row[3],
        "geometry": json.loads(row[4]),
        "install_date": row[5],
        "meta": json.loads(row[6]) if row[6] else {},
    }


def list_aois(con, selector: str = "all") -> list[dict]:
    """AOIs matching `selector`: 'all', an aoi id, a parent point id, or 'sector:<name>'."""
    sql = f"SELECT {AOI_COLUMNS} FROM aoi"
    params = []
    if selector.startswith("sector:"):
        sql += " WHERE json_extract_string(meta, '$.sector') = ?"
        params = [selector.removeprefix("sector:")]
    elif selector != "all":
        sql += " WHERE id = ? OR parent_point_id = ?"
        params = [selector, selector]
    return [_aoi_dict(r) for r in con.execute(sql + " ORDER BY id", params).fetchall()]


# --- indicator_value -----------------------------------------------------------


def upsert_indicator_values(con, aoi_id: str, indicator: str, source: str, rows: list[IndicatorRow]) -> None:
    now = _now()
    con.executemany(
        "INSERT OR REPLACE INTO indicator_value VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            [
                aoi_id,
                indicator,
                r.period_start,
                r.period_end,
                r.value,
                r.quality,
                source,
                json.dumps(r.meta),
                now,
            ]
            for r in rows
        ],
    )


def get_series(con, aoi_id: str, indicator: str) -> list[dict]:
    rows = con.execute(
        """SELECT period_start, period_end, value, quality, source, meta
           FROM indicator_value WHERE aoi_id = ? AND indicator = ?
           ORDER BY period_start""",
        [aoi_id, indicator],
    ).fetchall()
    return [
        {
            "period_start": r[0],
            "period_end": r[1],
            "value": r[2],
            "quality": r[3],
            "source": r[4],
            "meta": json.loads(r[5]) if r[5] else {},
        }
        for r in rows
    ]


# --- pipeline_run ----------------------------------------------------------------


def start_run(params: dict) -> str:
    run_id = uuid.uuid4().hex[:12]
    with connect() as con:
        # A run still marked 'running' after half a day was killed before it
        # could record its end.
        con.execute(
            """UPDATE pipeline_run SET status = 'interrupted', finished_at = ?
               WHERE status = 'running' AND started_at < ?""",
            [_now(), _now() - timedelta(hours=12)],
        )
        con.execute(
            "INSERT INTO pipeline_run VALUES (?, ?, NULL, ?, 'running', '')",
            [run_id, _now(), json.dumps(params)],
        )
    return run_id


def finish_run(run_id: str, status: str, log: str) -> None:
    with connect() as con:
        con.execute(
            "UPDATE pipeline_run SET finished_at = ?, status = ?, log = ? WHERE id = ?",
            [_now(), status, log, run_id],
        )
