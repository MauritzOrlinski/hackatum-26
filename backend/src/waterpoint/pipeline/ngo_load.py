"""Load the cleaned NGO activity dataset (data/ngo/ngo_activities.parquet, built by
ngo_dataset.py) into the table `ngo_activity`, which feeds the map's activity layer.

Only the NGO rows are loaded: IATI activities reported or implemented by an NGO, and
HDX operational presence. The AidData releases in the same file are donor projects kept
as a benchmark and stay out of the map.

HDX presence is a row per organisation, sector, admin unit and snapshot, placed on the
centre of the admin unit. On the map all snapshots of one organisation, sector and admin
unit count once (`map_key`).
"""

import pandas as pd

from waterpoint import config
from waterpoint.db import core as db
from waterpoint.pipeline.iati import COUNTRIES, org_id, sector_of

DATASET = config.DATA_DIR / "ngo" / "ngo_activities.parquet"
ISO3_OF = {iso2: iso3 for iso3, iso2 in COUNTRIES.items()}
HDX_SECTORS = {"WSH": "water"}  # humanitarian cluster code -> our sector; the rest is "other"
COLUMNS = ["activity_id", "source", "map_key", "organisation_id", "org_name", "org_type", "sector",
           "sector_code", "country", "lat", "lon", "location_precision", "start_date", "end_date",
           "budget_usd", "title"]  # fmt: skip


def prepare(frame: pd.DataFrame) -> pd.DataFrame:
    """The rows for `ngo_activity` from the dataset's columns."""
    frame = frame[frame["source"].isin(["iati", "hdx_3w"]) & frame["lat"].notna()].copy()
    hdx = frame["source"] == "hdx_3w"
    code = frame["sector_code"].fillna("").astype(str)
    frame["sector"] = [
        HDX_SECTORS.get(c, "other") if is_hdx else sector_of(c) for c, is_hdx in zip(code, hdx, strict=True)
    ]
    frame["organisation_id"] = [
        org_id(ref if isinstance(ref, str) else "", name if isinstance(name, str) else "")
        for ref, name in zip(frame["org_ref"], frame["org_name"], strict=True)
    ]
    place = frame["admin2_pcode"].fillna(frame["admin1_pcode"]).fillna("")
    frame["map_key"] = frame["activity_id"].where(
        ~hdx, "hdx:" + frame["org_name"].fillna("") + ":" + code + ":" + place
    )
    frame["country"] = frame["country_iso2"].map(ISO3_OF)
    for column in ("start_date", "end_date"):
        frame[column] = pd.to_datetime(frame[column], errors="coerce").dt.date
    return frame[COLUMNS]


def load_ngo(echo=print) -> int:
    rows = prepare(pd.read_parquet(DATASET, columns=[
        "activity_id", "source", "org_name", "org_ref", "org_type", "country_iso2", "sector_code",
        "start_date", "end_date", "budget_usd", "lat", "lon", "location_precision",
        "admin1_pcode", "admin2_pcode", "title",
    ]))  # fmt: skip
    db.init_db()
    with db.connect() as con:
        con.register("rows", rows)
        con.execute("BEGIN; DELETE FROM ngo_activity")
        con.execute(f"INSERT INTO ngo_activity ({', '.join(COLUMNS)}) SELECT {', '.join(COLUMNS)} FROM rows")
        con.execute("COMMIT")
    for source, n in rows["source"].value_counts().items():
        echo(f"  {source}: {n} rows, {rows[rows['source'] == source]['map_key'].nunique()} activities")
    return len(rows)
