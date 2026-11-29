"""Carry analysed sites from one database to another without replacing the other.

A database also holds what cannot be recomputed (accounts, quotes, trackers), so the file
itself must not be copied over a live one. What a site run adds is two kinds of rows: the
areas (table aoi) and their indicator values (table indicator_value). `export` writes those
to two Parquet files; `load` adds them to the database it is run against, replacing rows
with the same key and touching nothing else, and then recomputes the contribution tables
from that database's own activities.

Run with:
  uv run pipeline export-sites --aoi sector:ngo --out data/transfer    (where the run was)
  uv run pipeline import-sites data/transfer                           (where they should go)
"""

from pathlib import Path

from waterpoint import contribution
from waterpoint.db import core as db

AOI_COLUMNS = "id, name, kind, parent_point_id, install_date, meta"
VALUE_COLUMNS = "aoi_id, indicator, period_start, period_end, value, quality, source, meta, computed_at"


def export(selector: str, out: Path) -> tuple[int, int]:
    """Write the areas matching `selector` ('all', 'sector:<name>' or a point id) and all
    their indicator values to `out`. Returns (areas, values)."""
    out.mkdir(parents=True, exist_ok=True)
    with db.connect(read_only=True) as con:
        ids = [a["id"] for a in db.list_aois(con, selector)]
        con.execute("CREATE TEMP TABLE chosen AS SELECT unnest(?) AS id", [ids])
        # a geometry travels as well-known binary, which every version reads
        con.execute(
            f"""COPY (SELECT {AOI_COLUMNS}, ST_AsWKB(geom) AS geom_wkb FROM aoi WHERE id IN (FROM chosen))
                TO '{out / "aoi.parquet"}' (FORMAT parquet)"""
        )
        con.execute(
            f"""COPY (SELECT {VALUE_COLUMNS} FROM indicator_value WHERE aoi_id IN (FROM chosen))
                TO '{out / "indicator_value.parquet"}' (FORMAT parquet)"""
        )
        values = con.execute(f"SELECT count(*) FROM '{out / 'indicator_value.parquet'}'").fetchone()[0]
    return len(ids), values


def load(source: Path, echo=print) -> tuple[int, int]:
    """Add the exported areas and values to this database and recompute the contribution
    tables. Rows with the same key are replaced; everything else stays. Returns (areas, values)."""
    db.init_db()
    with db.connect() as con:
        areas = con.execute(
            f"""INSERT OR REPLACE INTO aoi (id, name, kind, parent_point_id, geom, install_date, meta)
                SELECT id, name, kind, parent_point_id, ST_GeomFromWKB(geom_wkb), install_date, meta
                FROM '{source / "aoi.parquet"}' RETURNING id"""
        ).fetchall()
        values = con.execute(
            f"""INSERT OR REPLACE INTO indicator_value ({VALUE_COLUMNS})
                SELECT {VALUE_COLUMNS} FROM '{source / "indicator_value.parquet"}' RETURNING aoi_id"""
        ).fetchall()
        contribution.compute(con, echo=echo)
    return len(areas), len(values)
