"""HTTP API. Run with: uv run uvicorn waterpoint.api.main:app --reload"""

import gzip
import json
import threading
from contextlib import asynccontextmanager

from fastapi import APIRouter, Body, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from waterpoint import accounts, config, contribution, heatmap, impact, literacy, market, national
from waterpoint.db import core as db
from waterpoint.pipeline.run import INDICATORS
from waterpoint.pipeline.wpdx import ORG_TYPE_SQL


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    with db.connect() as con:  # a database from before the contribution test: fill it once
        if not con.execute("SELECT 1 FROM ngo_contribution LIMIT 1").fetchone():
            contribution.compute(con, echo=lambda _: None)
    threading.Thread(target=_warm_up, daemon=True).start()
    yield


def _warm_up() -> None:
    """Build what the map asks for first, so that the first visitor does not wait for it."""
    try:
        with db.connect(read_only=True) as con:
            heatmap.activity_geojson(con)
            heatmap.outcome_geojson(con)
    except Exception:  # noqa: BLE001, S110  start-up must not depend on it; the first request builds it instead
        pass


app = FastAPI(title="NGeo", lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=1000)  # /water-points is ~9 MB uncompressed
router = APIRouter()

GEOJSON = "application/geo+json"
MAP_SITE_TOLERANCE_DEG = 0.0005  # about 50 m: finer detail of a site outline is invisible on the map
MAX_POINTS_IN_VIEW = 30_000
_gzipped: dict = {}  # (database version, key) -> compressed body


def _geojson(request: Request, body: str, key=None) -> Response:
    """A GeoJSON response for the map. Browsers may reuse it for five minutes.

    With `key`, the compressed body is kept per database version, so a large layer is
    compressed once and not on every request.
    """
    headers = {"Cache-Control": "public, max-age=300", "Vary": "Accept-Encoding"}
    if key is None or "gzip" not in request.headers.get("accept-encoding", ""):
        return Response(body, media_type=GEOJSON, headers=headers)
    version = (config.DB_PATH.stat().st_mtime, key)
    if version not in _gzipped:
        for old in [k for k in _gzipped if k[0] != version[0]]:
            del _gzipped[old]
        _gzipped[version] = gzip.compress(body.encode(), 6)
    return Response(_gzipped[version], media_type=GEOJSON, headers={**headers, "Content-Encoding": "gzip"})


def _round_coords(coords, digits: int = 4):
    if isinstance(coords[0], (int, float)):
        return [round(c, digits) for c in coords]
    return [_round_coords(c, digits) for c in coords]


@router.get("/health")
def health() -> dict:
    with db.connect(read_only=True) as con:
        n_aois = con.execute("SELECT count(*) FROM aoi").fetchone()[0]
        n_values = con.execute("SELECT count(*) FROM indicator_value").fetchone()[0]
    return {"status": "ok", "aois": n_aois, "indicator_values": n_values}


@router.get("/aois")
def aois(request: Request) -> Response:
    """All site and control outlines as a GeoJSON FeatureCollection for the map: simplified
    to what can be seen (the exact geometries stay in the database), built once per database
    version."""

    def build() -> str:
        with db.connect(read_only=True) as con:
            rows = con.execute(
                f"""SELECT id, name, kind, parent_point_id, install_date, meta,
                           ST_AsGeoJSON(ST_SimplifyPreserveTopology(geom, {MAP_SITE_TOLERANCE_DEG})),
                           ST_AsGeoJSON(geom)
                    FROM aoi ORDER BY id"""
            ).fetchall()
        features = []
        for aoi_id, name, kind, point_id, install_date, meta, simplified, exact in rows:
            meta = json.loads(meta) if meta else {}
            geometry = json.loads(simplified)
            if not geometry.get("coordinates"):  # simplified away, or no longer a plain polygon
                geometry = json.loads(exact)
            if "coordinates" in geometry:
                geometry["coordinates"] = _round_coords(geometry["coordinates"])
            features.append({
                "type": "Feature",
                "id": aoi_id,
                "geometry": geometry,
                "properties": {
                    "id": aoi_id, "name": name, "kind": kind, "parent_point_id": point_id,
                    "install_date": install_date.isoformat() if install_date else None,
                    "lon": meta.get("lon"), "lat": meta.get("lat"),
                    # an NGO site has night lights only, which is what the map shows for energy sites
                    "sector": {"ngo": "energy"}.get(meta.get("sector"), meta.get("sector", "water")),
                },
            })  # fmt: skip
        return json.dumps({"type": "FeatureCollection", "features": features}, separators=(",", ":"))

    return _geojson(request, impact._cached("map-aois", build), key="aois")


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
def water_points(
    request: Request,
    org: list[str] = Query([]),  # noqa: B008
    bbox: str | None = Query(None, description="west,south,east,north"),
) -> Response:
    """WPDx water points as slim GeoJSON (id, status_id, install_year, org_type) for the map.

    `bbox` limits them to a map window, which is how the map asks: there are 440,000 points
    and it only ever shows the ones in view. `org` (may be repeated) keeps only the points
    linked to those organisations. Without either, every point is returned (built once per
    database version). Details of a single point come from /water-points/{wpdx_id}.
    """
    columns = f"wpdx_id, round(lon, 5), round(lat, 5), status_id, install_year, {ORG_TYPE_SQL}"
    where, params = [], []
    if bbox:
        try:
            west, south, east, north = (float(v) for v in bbox.split(","))
        except ValueError:
            raise HTTPException(422, "bbox is west,south,east,north") from None
        where.append("lon BETWEEN ? AND ? AND lat BETWEEN ? AND ?")
        params += [west, east, south, north]
    if org:
        where.append(
            f"""wpdx_id IN (SELECT source_id FROM intervention WHERE source = 'wpdx'
                            AND organisation_id IN ({", ".join("?" * len(org))}))"""
        )
        params += org
    if where:
        with db.connect(read_only=True) as con:
            rows = con.execute(
                f"SELECT {columns} FROM water_point WHERE {' AND '.join(where)} LIMIT {MAX_POINTS_IN_VIEW}",
                params,
            ).fetchall()
        return _geojson(request, _water_point_features(rows))

    def build() -> str:
        with db.connect(read_only=True) as con:
            return _water_point_features(con.execute(f"SELECT {columns} FROM water_point").fetchall())

    return _geojson(request, impact._cached("all-water-points", build), key="water-points")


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
        "literacy": literacy.context(region[1]),
        **{key: national.context(key, region[1]) for key in national.INDICATORS},
        "organisations": organisations,
        "located_interventions": dict(sites),
    }


@router.get("/heatmap/{layer}")
def heatmap_layer(
    request: Request,
    layer: str,
    sectors: str | None = None,
    org: list[str] = Query([]),  # noqa: B008
    mode: str = "change",
    scale: str = "relative",
    indicators: str | None = None,
) -> Response:
    """Weighted grid points for the map's heat layers: `activity` or `outcome`
    (see waterpoint/heatmap.py).

    `sectors` is a comma-separated choice of water, forest, energy and, for the
    activity only, other (default: all).
    `org` may be repeated and limits the activity to those organisations; the
    outcome is measured per district and cannot be limited to an organisation.
    `mode` chooses what the outcome shows: `change` (improvement over time) or `wellbeing`
    (how well off a district is today). Both include the national indicators.
    `indicators` selects comma-separated outcome indicators (default: all; empty: none).
    `scale` chooses how the outcome is drawn: `relative` (rank among all districts) or
    `absolute` (the size of the measure itself, on an exponential scale).
    """
    if layer not in ("activity", "outcome"):
        raise HTTPException(404, "layer is 'activity' or 'outcome'")
    if mode not in heatmap.MODES:
        raise HTTPException(422, f"mode is one of {', '.join(heatmap.MODES)}")
    if scale not in heatmap.SCALES:
        raise HTTPException(422, f"scale is one of {', '.join(heatmap.SCALES)}")
    selected_indicators = None if indicators is None else tuple(filter(None, indicators.split(",")))
    if selected_indicators is not None and set(selected_indicators) - set(heatmap.INDICATORS):
        raise HTTPException(422, f"indicators must be among {', '.join(heatmap.INDICATORS)}")
    chosen = None if sectors is None else sectors.split(",")
    with db.connect(read_only=True) as con:
        if layer == "activity":
            body = heatmap.activity_geojson(con, chosen, org)
        else:
            body = heatmap.outcome_geojson(con, chosen, mode, scale, indicators=selected_indicators)
    # filters by organisation are too many to keep; everything else is compressed once
    key = (
        None
        if org
        else (layer, tuple(chosen) if chosen is not None else None, mode, scale, selected_indicators)
    )
    return _geojson(request, body, key=key)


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
def market_listing(q: str = "", sort: str = "rate", limit: int = Query(50, le=500), offset: int = 0) -> dict:
    """The NGOs rated as borrowers, with our rate and the market rate, in the order asked for
    (market.SORTS; lowest market rate first by default)."""
    if sort not in market.SORTS:
        raise HTTPException(422, f"sort is one of {', '.join(market.SORTS)}")
    with db.connect(read_only=True) as con:
        rows = market.listing(con, q, sort)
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
def market_quote(
    org_id: str,
    request: Request,
    rate_pct: float = Body(...),
    amount_eur: float = Body(100, gt=0),
    confidence: float = Body(1.0, gt=0, le=1),
) -> dict:
    """Buy a position: the yearly rate, in per cent, at which you would lend to this NGO, how
    much, and how sure you are (see accounts.buy). It replaces your earlier position in the
    NGO. Needs an account. Returns the book with the new market rate."""
    with db.connect() as con:
        account = _signed_in(con, request)
        try:
            accounts.buy(con, account["id"], org_id, rate_pct, amount_eur, confidence)
        except KeyError:
            raise HTTPException(404, f"no rated NGO {org_id!r}") from None
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
        return market.book(con, org_id)


@router.get("/market/{org_id:path}/contribution")
def market_contribution(org_id: str) -> dict:
    """Whether the districts this organisation worked in improved, and its share of them
    (see waterpoint/contribution.py). {"contribution": null} without a located activity."""
    with db.connect(read_only=True) as con:
        return {"contribution": contribution.of_organisation(con, org_id)}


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


# --- accounts -------------------------------------------------------------------

SESSION_COOKIE = "ngeo_session"


def _signed_in(con, request: Request) -> dict:
    """The account of the request's session cookie; 401 without one."""
    account = accounts.account_of(con, request.cookies.get(SESSION_COOKIE))
    if account is None:
        raise HTTPException(401, "sign in first")
    return account


def _start_session(con, request: Request, response: Response, account_id: str) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        accounts.start_session(con, account_id),
        max_age=accounts.SESSION_DAYS * 86400,
        httponly=True,
        samesite="lax",
        # behind the proxy of the live site the request itself arrives over plain http
        secure=request.headers.get("x-forwarded-proto", request.url.scheme) == "https",
    )


@router.get("/account")
def account_overview(request: Request) -> dict:
    """The signed-in account with its portfolio, trackers and impact score (see
    waterpoint/accounts.py); {"account": null} when nobody is signed in."""
    with db.connect(read_only=True) as con:
        account = accounts.account_of(con, request.cookies.get(SESSION_COOKIE))
        return accounts.overview(con, account) if account else {"account": None}


@router.post("/account/register")
def account_register(
    request: Request, response: Response, name: str = Body(...), password: str = Body(...)
) -> dict:
    with db.connect() as con:
        try:
            account = accounts.register(con, name.strip(), password)
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
        _start_session(con, request, response, account["id"])
        return accounts.overview(con, account)


@router.post("/account/login")
def account_login(
    request: Request, response: Response, name: str = Body(...), password: str = Body(...)
) -> dict:
    with db.connect() as con:
        account = accounts.check_login(con, name.strip(), password)
        if account is None:
            raise HTTPException(401, "Name or password is wrong.")
        _start_session(con, request, response, account["id"])
        return accounts.overview(con, account)


@router.post("/account/logout")
def account_logout(request: Request, response: Response) -> dict:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        with db.connect() as con:
            accounts.end_session(con, token)
    response.delete_cookie(SESSION_COOKIE)
    return {"account": None}


@router.delete("/account")
def account_delete(request: Request, response: Response) -> dict:
    """Erase the signed-in account with its positions, trackers and sessions."""
    with db.connect() as con:
        accounts.delete(con, _signed_in(con, request)["id"])
    response.delete_cookie(SESSION_COOKIE)
    return {"account": None}


@router.put("/account/trackers/{org_id:path}")
def account_track(org_id: str, request: Request) -> dict:
    """Follow an NGO. Returns the account as it is afterwards, like the two below."""
    with db.connect() as con:
        account = _signed_in(con, request)
        try:
            accounts.track(con, account["id"], org_id)
        except KeyError:
            raise HTTPException(404, f"no rated NGO {org_id!r}") from None
        return accounts.overview(con, account)


@router.delete("/account/trackers/{org_id:path}")
def account_untrack(org_id: str, request: Request) -> dict:
    with db.connect() as con:
        account = _signed_in(con, request)
        accounts.untrack(con, account["id"], org_id)
        return accounts.overview(con, account)


@router.delete("/account/portfolio/{org_id:path}")
def account_withdraw(org_id: str, request: Request) -> dict:
    """Cancel your position in an NGO; your quote leaves its market rate."""
    with db.connect() as con:
        account = _signed_in(con, request)
        accounts.withdraw(con, account["id"], org_id)
        return accounts.overview(con, account)


@router.get("/top-ngos")
def top_ngos(
    bbox: str = Query(..., description="west,south,east,north"),
    sectors: str | None = None,
    limit: int = Query(8, ge=1, le=50),
) -> dict:
    """The NGOs with the most located activity inside a map window (heatmap.top_ngos)."""
    try:
        west, south, east, north = (float(v) for v in bbox.split(","))
    except ValueError:
        raise HTTPException(422, "bbox is west,south,east,north") from None
    chosen = None if sectors is None else sectors.split(",")
    with db.connect(read_only=True) as con:
        return {"ngos": heatmap.top_ngos(con, (west, south, east, north), chosen, limit)}


@router.get("/financial-points")
def financial_points(request: Request) -> Response:
    """Banks, ATMs, mobile money agents and similar places from OpenStreetMap as GeoJSON
    (category, name), written by pipeline/econ.py. Empty until that has run."""
    path = config.DATA_DIR / "econ" / "financial_access_points.geojson"
    if not path.exists():
        return _geojson(request, '{"type":"FeatureCollection","features":[]}')
    return _geojson(request, path.read_text(), key=("financial", path.stat().st_mtime))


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
@app.get("/coverage/sources")
def coverage_sources():
    """Imported NGO coverage and sources still awaiting usable data."""
    from waterpoint.pipeline.coverage import source_status

    with db.connect(read_only=True) as con:
        return source_status(con)


class Frontend(StaticFiles):
    async def get_response(self, path, scope):
        try:
            response = await super().get_response(path, scope)
            if path.startswith("assets/"):  # file names carry a hash of their content
                response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
            return response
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
