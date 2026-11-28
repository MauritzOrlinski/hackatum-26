"""HTTP API. Run with: uv run uvicorn waterpoint.api.main:app --reload"""

import json
from contextlib import asynccontextmanager

from fastapi import APIRouter, Body, FastAPI, HTTPException, Query, Response
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from waterpoint import config, heatmap, impact, market
from waterpoint.db import core as db
from waterpoint.pipeline.run import INDICATORS
from waterpoint.pipeline.wpdx import ORG_TYPE_SQL


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    yield


app = FastAPI(title="NGeo", lifespan=lifespan)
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
                    "sector": a["meta"].get("sector", "water"),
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
        "sector": first["meta"].get("sector", "water"),
        "site": series.get("site"),
        "control": series.get("control"),
    }


_water_points_cache: dict = {}  # database file mtime -> serialized GeoJSON


def _water_point_features(rows) -> str:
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
    return json.dumps({"type": "FeatureCollection", "features": features}, separators=(",", ":"))


@router.get("/water-points")
def water_points(org: list[str] = Query([])) -> Response:  # noqa: B008
    """Every WPDx water point as slim GeoJSON (id, status_id, install_year, org_type) for the map.

    With `org` (may be repeated), only the points linked to those organisations.
    The full body is built once per database version and reused; details of a
    single point come from /water-points/{wpdx_id}.
    """
    columns = f"wpdx_id, round(lon, 5), round(lat, 5), status_id, install_year, {ORG_TYPE_SQL}"
    if org:
        with db.connect(read_only=True) as con:
            rows = con.execute(
                f"""SELECT {columns} FROM water_point
                    WHERE wpdx_id IN (SELECT source_id FROM intervention WHERE source = 'wpdx'
                                      AND organisation_id IN ({", ".join("?" * len(org))}))""",
                org,
            ).fetchall()
        return Response(_water_point_features(rows), media_type="application/geo+json")
    version = config.DB_PATH.stat().st_mtime
    if version not in _water_points_cache:
        with db.connect(read_only=True) as con:
            rows = con.execute(f"SELECT {columns} FROM water_point").fetchall()
        _water_points_cache.clear()
        _water_points_cache[version] = _water_point_features(rows)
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


@router.get("/regions/at")
def region_at(lon: float, lat: float) -> dict:
    """The district containing a point: its yearly indicators and who works there.

    `organisations` applies the sharing rule (view `region_sector_org`): a share is
    how a regional outcome would be divided, not evidence of who caused it.
    """
    with db.connect(read_only=True) as con:
        region = con.execute(
            """SELECT id, country, name FROM region
               WHERE ST_Contains(geom, ST_Point(?, ?))
               ORDER BY level DESC LIMIT 1  -- the district, or the province where there are none""",
            [lon, lat],
        ).fetchone()
        if region is None:
            raise HTTPException(404, "no district at this location (districts are loaded for Africa)")
        region_id = region[0]
        indicators: dict[str, list] = {}
        for indicator, year, value in con.execute(
            """SELECT indicator, year(period_start), value FROM region_indicator
               WHERE region_id = ? ORDER BY indicator, period_start""",
            [region_id],
        ).fetchall():
            indicators.setdefault(indicator, []).append({"year": year, "value": value})
        organisations = [
            dict(zip(("sector", "organisation_id", "name", "org_type", "activities", "budget_usd",
                      "share", "share_method", "first_start", "last_end"), row, strict=True))
            for row in con.execute(
                """SELECT s.sector, s.organisation_id, o.name, o.org_type, s.n_activities, s.budget_usd,
                          s.share, s.share_method, s.first_start, s.last_end
                   FROM region_sector_org s LEFT JOIN organisation o ON o.id = s.organisation_id
                   WHERE s.region_id = ? ORDER BY s.sector, s.share DESC, s.n_activities DESC""",
                [region_id],
            ).fetchall()
        ]  # fmt: skip
        sites = con.execute(
            """SELECT sector, count(*) FROM intervention
               WHERE region_id = ? AND location_precision IN ('point', 'area') GROUP BY sector""",
            [region_id],
        ).fetchall()
    return {
        "region": {"id": region_id, "country": region[1], "name": region[2]},
        "indicators": indicators,
        "organisations": organisations,
        "located_interventions": dict(sites),
    }


@router.get("/heatmap/{layer}")
def heatmap_layer(
    layer: str,
    sectors: str | None = None,
    org: list[str] = Query([]),  # noqa: B008
    mode: str = "change",
) -> Response:
    """Weighted grid points for the map's heat layers: `activity` or `outcome`
    (see waterpoint/heatmap.py).

    `sectors` is a comma-separated choice of water, forest, energy and, for the
    activity only, other (default: all).
    `org` may be repeated and limits the activity to those organisations; the
    outcome is measured per district and cannot be limited to an organisation.
    `mode` chooses what the outcome shows: `change` (improvement over time) or `wellbeing`
    (night lights, walking time to health care and wealth today, combined).
    """
    if layer not in ("activity", "outcome"):
        raise HTTPException(404, "layer is 'activity' or 'outcome'")
    if mode not in heatmap.MODES:
        raise HTTPException(422, f"mode is one of {', '.join(heatmap.MODES)}")
    chosen = None if sectors is None else sectors.split(",")
    with db.connect(read_only=True) as con:
        if layer == "activity":
            body = heatmap.activity_geojson(con, chosen, org)
        else:
            body = heatmap.outcome_geojson(con, chosen, mode)
    return Response(body, media_type="application/geo+json")


SITE_ACCESS = ["n_facilities", "grid_walk_min", "grid_motor_min", "shortest_walk_min",
               "walk_probability", "walk_min", "on_network"]  # fmt: skip


@router.get("/sites/{point_id:path}/access")
def site_access(point_id: str) -> dict:
    """Walking time to the nearest health facility at one analysed site, estimated three
    ways (pipeline/access.py). `health` is null for a site that has not been computed."""
    with db.connect(read_only=True) as con:
        row = con.execute(
            f"SELECT {', '.join(SITE_ACCESS)} FROM site_access WHERE point_id = ? AND service = 'health'",
            [point_id],
        ).fetchone()
    return {"health": dict(zip(SITE_ACCESS, row, strict=True)) if row else None}


@router.get("/market")
def market_listing(q: str = "", limit: int = Query(50, le=500), offset: int = 0) -> dict:
    """The NGOs rated as borrowers, with our rate and the market rate, lowest market rate
    first (see waterpoint/market.py)."""
    with db.connect(read_only=True) as con:
        rows = market.listing(con, q)
    return {"total": len(rows), "assumptions": market.ASSUMPTIONS, "ngos": rows[offset : offset + limit]}


@router.get("/market/{org_id:path}/book")
def market_book(org_id: str) -> dict:
    """One NGO as a borrower: what the rate is built from, and the quotes so far."""
    with db.connect(read_only=True) as con:
        found = market.book(con, org_id)
    if found is None:
        raise HTTPException(404, f"no rated NGO {org_id!r}")
    return found


@router.post("/market/{org_id:path}/quotes")
def market_quote(org_id: str, rate_pct: float = Body(..., embed=True)) -> dict:
    """Quote the yearly rate, in per cent, at which you would lend to this NGO. Returns the
    book with the new market rate."""
    with db.connect() as con:
        try:
            market.add_quote(con, org_id, rate_pct)
        except KeyError:
            raise HTTPException(404, f"no rated NGO {org_id!r}") from None
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
        return market.book(con, org_id)


@router.post("/market/{org_id:path}/repayment")
def market_repayment(
    org_id: str,
    loan_amount: float = Body(..., gt=0),
    years: int = Body(..., ge=1, le=30),
    annual_income: float | None = Body(None, ge=0),
    operating_costs: float | None = Body(None, ge=0),
    available_cash: float | None = Body(None, ge=0),
    existing_debt_service: float | None = Body(None, ge=0),
) -> dict:
    """Stress-test a loan to this NGO at its market rate with the finances given in the request
    (see market.repayment_check). Nothing is stored."""
    finances = {"annual_income": annual_income, "operating_costs": operating_costs,
                "available_cash": available_cash, "existing_debt_service": existing_debt_service}  # fmt: skip
    with db.connect(read_only=True) as con:
        result = market.repayment_check(con, org_id, finances, loan_amount, years)
    if result is None:
        raise HTTPException(404, f"no rated NGO {org_id!r}")
    return result


@router.get("/financial-points")
def financial_points() -> Response:
    """Banks, ATMs, mobile money agents and similar places from OpenStreetMap as GeoJSON
    (category, name), written by pipeline/econ.py. Empty until that has run."""
    path = config.DATA_DIR / "econ" / "financial_access_points.geojson"
    body = path.read_text() if path.exists() else '{"type":"FeatureCollection","features":[]}'
    return Response(body, media_type="application/geo+json")


@router.get("/organisations")
def organisations(
    q: str = "",
    sector: str | None = None,
    country: str | None = None,
    org_type: str | None = None,
    measured: bool = False,
    limit: int = Query(50, le=500),
    offset: int = 0,
) -> dict:
    """Search the organisation directory, largest first.

    `measured` keeps only organisations with a site that has a comparison ring.
    """
    with db.connect(read_only=True) as con:
        orgs = impact.list_organisations(con)
    needle = q.strip().lower()
    hits = [
        o
        for o in orgs
        if (not needle or needle in o["name"].lower())
        and (not sector or sector in o["sectors"])
        and (not country or country in o["countries"])
        and (not org_type or o["org_type"] == org_type)
        and (not measured or o["measured_sites"] > 0)
    ]
    return {"total": len(hits), "organisations": hits[offset : offset + limit]}


@router.get("/organisations/{org_id:path}")
def organisation(org_id: str) -> dict:
    """What one organisation does, and what the data says about it (see waterpoint/impact.py)."""
    with db.connect(read_only=True) as con:
        profile = impact.organisation_profile(con, org_id)
    if profile is None:
        raise HTTPException(404, f"no organisation {org_id!r}")
    return profile


# The API answers at the root (dev: Vite proxies /api/* here) and under /api,
# which is what the frontend calls when this app also serves it in production.
app.include_router(router)
app.include_router(router, prefix="/api")


# Production: serve the built frontend (frontend/build/client) from the same
# process. Mounted last so API routes win. Paths that are not files (/ngos, say)
# get index.html, because the frontend does its own routing.
class Frontend(StaticFiles):
    async def get_response(self, path, scope):
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as e:
            if e.status_code != 404:
                raise
            return await super().get_response("index.html", scope)


if config.FRONTEND_DIST.is_dir():
    app.mount("/", Frontend(directory=config.FRONTEND_DIST, html=True), name="frontend")

    @app.middleware("http")
    async def pages_before_api(request, call_next):
        """A browser opening or reloading a page gets the website, even where the path is
        also an API route without the /api prefix (/organisations is both)."""
        path = request.url.path
        wants_page = request.method == "GET" and "text/html" in request.headers.get("accept", "")
        is_api = path.startswith(("/api", "/docs", "/redoc"))  # /docs: FastAPI's own pages
        if wants_page and not is_api and "." not in path.rsplit("/", 1)[-1]:
            return FileResponse(config.FRONTEND_DIST / "index.html")
        return await call_next(request)
