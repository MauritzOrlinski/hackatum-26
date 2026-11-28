"""HTTP API. Run with: uv run uvicorn waterpoint.api.main:app --reload"""

import json
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, HTTPException, Query, Response
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles

from waterpoint import config
from waterpoint.db import core as db
from waterpoint.pipeline.run import INDICATORS
from waterpoint.pipeline.wpdx import ORG_TYPE_SQL


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    yield


app = FastAPI(title="Water point indicators", lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=1000)  # /water-points is ~9 MB uncompressed
router = APIRouter()


@router.get("/health")
def health() -> dict:
    with db.connect(read_only=True) as con:
        n_aois = con.execute("SELECT count(*) FROM aoi").fetchone()[0]
        n_values = con.execute("SELECT count(*) FROM indicator_value").fetchone()[0]
    return {"status": "ok", "aois": n_aois, "indicator_values": n_values}


@router.get("/aois")
def aois() -> dict:
    """All site and control geometries as a GeoJSON FeatureCollection."""
    with db.connect(read_only=True) as con:
        rows = db.list_aois(con)
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "id": a["id"],
                "geometry": a["geometry"],
                "properties": {
                    "id": a["id"],
                    "name": a["name"],
                    "kind": a["kind"],
                    "parent_point_id": a["parent_point_id"],
                    "install_date": a["install_date"],
                    "lon": a["meta"].get("lon"),
                    "lat": a["meta"].get("lat"),
                },
            }
            for a in rows
        ],
    }


@router.get("/aois/{aoi_id}/timeseries")
def timeseries(aoi_id: str, indicator: str = Query(...)) -> dict:
    """Site vs. control series. `aoi_id` may be a site, a control or a point id."""
    if indicator not in INDICATORS:
        raise HTTPException(422, f"indicator must be one of {', '.join(INDICATORS)}")
    with db.connect(read_only=True) as con:
        matched = db.list_aois(con, aoi_id)
        if not matched:
            raise HTTPException(404, f"no AOI {aoi_id!r}")
        point_id = matched[0]["parent_point_id"]
        pair = {a["kind"]: a for a in db.list_aois(con, point_id)}
        series = {
            kind: {"aoi_id": a["id"], "values": db.get_series(con, a["id"], indicator)}
            for kind, a in pair.items()
        }
    first = next(iter(pair.values()))
    return {
        "point_id": point_id,
        "name": first["name"],
        "install_date": first["install_date"],
        # "year" for WPDx points, where only the install year is known
        "install_date_precision": first["meta"].get("install_date_precision", "day"),
        "indicator": indicator,
        "site": series.get("site"),
        "control": series.get("control"),
    }


_water_points_cache: dict = {}  # database file mtime -> serialized GeoJSON


@router.get("/water-points")
def water_points() -> Response:
    """Every WPDx water point as slim GeoJSON (id, status_id, install_year, org_type) for the map.

    The body is built once per database version and reused; details of a single
    point come from /water-points/{wpdx_id}.
    """
    version = config.DB_PATH.stat().st_mtime
    if version not in _water_points_cache:
        with db.connect(read_only=True) as con:
            rows = con.execute(
                f"""SELECT wpdx_id, round(lon, 5), round(lat, 5), status_id, install_year, {ORG_TYPE_SQL}
                    FROM water_point"""
            ).fetchall()
        features = [
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [lon, lat]},
                "properties": {
                    "id": wpdx_id,
                    "status_id": status_id,
                    "install_year": year,
                    "org_type": org_type,  # 'government' | 'ngo', see pipeline/wpdx.py
                },
            }
            for wpdx_id, lon, lat, status_id, year, org_type in rows
        ]
        _water_points_cache.clear()
        _water_points_cache[version] = json.dumps(
            {"type": "FeatureCollection", "features": features}, separators=(",", ":")
        )
    return Response(_water_points_cache[version], media_type="application/geo+json")


WATER_POINT_DETAIL = [
    "wpdx_id", "lat", "lon", "adm1", "adm2", "adm3", "install_year", "installer", "source",
    "report_date", "status_id", "status_clean", "water_source_clean", "water_tech_clean",
    "management_clean", "rehab_year", "rehabilitator", "is_urban", "local_population",
]  # fmt: skip


@router.get("/water-points/{wpdx_id}")
def water_point(wpdx_id: str) -> dict:
    with db.connect(read_only=True) as con:
        row = con.execute(
            f"SELECT {', '.join(WATER_POINT_DETAIL)}, {ORG_TYPE_SQL} FROM water_point WHERE wpdx_id = ?",
            [wpdx_id],
        ).fetchone()
    if row is None:
        raise HTTPException(404, f"no water point {wpdx_id!r}")
    return dict(zip([*WATER_POINT_DETAIL, "org_type"], row, strict=True))


# The API answers at the root (dev: Vite proxies /api/* here) and under /api,
# which is what the frontend calls when this app also serves it in production.
app.include_router(router)
app.include_router(router, prefix="/api")

# Production: serve the built frontend (frontend/build/client) from the same
# process. Mounted last so API routes win.
if config.FRONTEND_DIST.is_dir():
    app.mount("/", StaticFiles(directory=config.FRONTEND_DIST, html=True), name="frontend")
