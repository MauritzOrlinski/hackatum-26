"""HTTP API. Run with: uv run uvicorn waterpoint.api.main:app --reload"""

from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles

from waterpoint import config
from waterpoint.db import core as db
from waterpoint.pipeline.run import INDICATORS


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    yield


app = FastAPI(title="Water point indicators", lifespan=lifespan)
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
        "indicator": indicator,
        "site": series.get("site"),
        "control": series.get("control"),
    }


# The API answers at the root (dev: Vite proxies /api/* here) and under /api,
# which is what the frontend calls when this app also serves it in production.
app.include_router(router)
app.include_router(router, prefix="/api")

# Production: serve the built frontend (frontend/build/client) from the same
# process. Mounted last so API routes win.
if config.FRONTEND_DIST.is_dir():
    app.mount("/", StaticFiles(directory=config.FRONTEND_DIST, html=True), name="frontend")
