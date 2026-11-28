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
    for attempt in range(10):
        try:
            con = duckdb.connect(str(config.DB_PATH), read_only=read_only)
            break
        except duckdb.IOException:  # another process holds the file lock
            if attempt == 9:
                raise
            time.sleep(0.3)
    try:
        con.execute("INSTALL spatial; LOAD spatial;")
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
    """AOIs matching `selector`: 'all', an aoi id, or a parent point id."""
    sql = f"SELECT {AOI_COLUMNS} FROM aoi"
    params = []
    if selector != "all":
        sql += " WHERE id = ? OR parent_point_id = ?"
        params = [selector, selector]
    return [_aoi_dict(r) for r in con.execute(sql + " ORDER BY id", params).fetchall()]


# --- indicator_value -----------------------------------------------------------


def upsert_indicator_values(
    con, aoi_id: str, indicator: str, source: str, rows: list[IndicatorRow]
) -> None:
    now = _now()
    con.executemany(
        "INSERT OR REPLACE INTO indicator_value VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            [aoi_id, indicator, r.period_start, r.period_end, r.value, r.quality,
             source, json.dumps(r.meta), now]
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
