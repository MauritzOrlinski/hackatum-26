# Indirect satellite indicators for NGO impact

Phase 1: the satellite data foundation. Given a set of points (later: NGO-built
water points), fetch, compute, store and display two indicator time series for
a **site** (1 km disc) and a **control** (2–5 km ring) around each point:

| Indicator | Source | Granularity |
|---|---|---|
| `ndvi_dry` – dry-season vegetation | Sentinel-2 L2A, 10 m, via Element 84 Earth Search (no login) | one value per dry season |
| `ntl` – night lights | VIIRS DNB monthly composites via Google Earth Engine | one value per month |
| five cheaper ones | MODIS, Dynamic World, Open Buildings, CHIRPS via Earth Engine | per season or year, see below |

WPDx water points for Uganda are loaded into the database but not yet analysed.
Not yet built: functional/non-functional validation,
difference-in-differences statistics, NGO aggregation, building growth.

```
backend/   uv project (package `waterpoint`: api/, pipeline/, providers/, db/) + tests/
frontend/  React Router v7 (SPA mode) + MapLibre + Recharts
data/      seed_aois.geojson, the DuckDB file, and caches (gitignored)
```

## Setup

Requirements: [uv](https://docs.astral.sh/uv/), Node 20+.

```sh
cp .env.example .env          # then fill in EE_PROJECT, see below
cd backend && uv sync         # installs Python 3.12 and dependencies
cd ../frontend && npm install
```

If uv refuses to download Python, run `uv python install 3.12` once.

### Credentials

**Sentinel-2 needs none.**

**Night lights need a Google Earth Engine project** (free for non-commercial use):

1. Create or pick a Google Cloud project and register it for Earth Engine at
   <https://code.earthengine.google.com/register>.
2. Put its id in `.env` as `EE_PROJECT=...`.
3. Authenticate, either
   - as yourself: `cd backend && uv run earthengine authenticate` (opens a browser once), or
   - with a service account: set `EE_SERVICE_ACCOUNT_KEY=/path/to/key.json` in `.env`
     (the account needs the *Earth Engine Resource Viewer* role and must be
     registered for Earth Engine).

No NASA Earthdata login is used.

## Run the pipeline

```sh
cd backend
uv run pipeline load-aois                               # seed points -> site + control AOIs
uv run pipeline compute --indicator ndvi_dry --aoi all  # first run: ~15 min for the 5 seed points
uv run pipeline compute --indicator ntl --aoi all       # seconds
```

`--aoi` takes `all`, a point id (`ug-otuke-01`, both geometries) or one AOI id
(`ug-otuke-01-site`). Every command is safe to re-run: rows are upserted, and
finished dry seasons and already published months come from `data/cache/`.
Each run is logged in the `pipeline_run` table (status, parameters, log).

Seed points live in `data/seed_aois.geojson`. Properties per point: `id`,
`name`, `install_date`, and optionally `dry_season_months` (default
`[12, 1, 2]`; the Isingiro point uses `[6, 7, 8]`). Any other property is kept
in `aoi.meta`.

## Water points (WPDx)

```sh
cd backend
uv run pipeline load-wpdx --country Uganda   # ~1 min first time, then cached; --refresh to re-download
uv run pipeline load-wpdx --country all      # all 19 countries, 440k points, ~6 min
```

Loads every water point of the country from WPdx+ (dataset `eqje-vguj` on
<https://data.waterpointdata.org>, no login) into the `water_point` table:
location, install year, installer, reporting organisation, report date and
functional status. The app shows them as a clustered map layer with a details
popup.

To analyse real water points, turn them into site and control AOIs and compute:

```sh
uv run pipeline add-water-points 6GHJM2XH+PWG 6GHJW385+FM8   # WPDx ids
uv run pipeline compute --indicator ntl --aoi all
uv run pipeline compute --indicator ndvi_dry --aoi all
uv run pipeline remove-points ug-otuke-01                     # drop a point and its values
```

WPDx only records the install *year*, so the install marker in the charts sits
at 1 July of that year. The database currently holds six wells reported by The
Water Trust in Kiryandongo and Masindi (installed 2020-21, visited early 2022):
three without water and three functional ones matched by district and install
year. The five hand-made points in `data/seed_aois.geojson` are no longer
loaded; `load-aois` still works for testing.

The map's "NGO only" toggle hides points classified as governmental. WPDx has
no such field; the rule (`ORG_TYPE_SQL` in `pipeline/wpdx.py`) uses a government
installer where one is named and otherwise treats points reported by a
government body as governmental. Across all 19 countries that gives 270,474
government and 169,796 non-governmental points (NGOs, UN agencies, researchers,
companies). For most points it is a guess from who reported the record.

Caveats in the data: `installer` is filled for only ~4 % of Ugandan rows
(`source`, the reporting organisation, is always filled); `status_id` and
`status_clean` can disagree; a few install years are impossible (e.g. 2040)
and are stored as reported.

## Rebuilding the database

The database is not in the repository. `scripts/build-db.sh` builds it from
scratch by running every pipeline step below in order (about 3 hours on a first
run; needs Earth Engine access). It can be rerun after a failure.

## Other sectors and organisations

Beyond water points the database holds forest projects
and electrification sites for Uganda, Kenya, Tanzania, Rwanda and
Ethiopia, a directory of organisations from IATI, and yearly indicators for
every district. All sources are open and need no login.

```sh
cd backend
uv run pipeline load-regions      # district and province boundaries (geoBoundaries)
uv run pipeline load-iati         # aid activities: who works where, in which sector
uv run pipeline load-forest       # forest carbon projects, with boundaries where published
uv run pipeline load-energy       # mini-grids and small power plants
uv run pipeline load-wealth       # Meta's Relative Wealth Index per district (context)
uv run pipeline compute-regions --indicator all                       # district indicators, ~1 h
uv run pipeline compute --indicator forest_loss_pct --aoi sector:forest
uv run pipeline compute --indicator dw_trees --aoi sector:forest
uv run pipeline compute --indicator ntl --aoi sector:energy --workers 3
```

Tables: `region`, `organisation`, `intervention` (one row per activity, sector
and place, from any source), `intervention_org`, `intervention_area`,
`region_indicator`. The view `region_sector_org` shares a
district's outcome between the organisations with located activities there: by
reported budget when all of them report one, otherwise equally. It is a sharing
rule, not attribution.

In the app, clicking a site shows the charts of its sector, and clicking
anywhere else opens the district with its indicators and organisations.

What was found while collecting this, including the limits of tracing
activities to organisations, is in [docs/overnight-report.md](docs/overnight-report.md).

The database is not committed any more (163 MB with everything loaded); rebuild
it with the commands above. The Docker image and Render setup below still
assume a committed database and need adapting.

## Run the app

```sh
cd backend  && uv run uvicorn waterpoint.api.main:app --reload   # http://127.0.0.1:8000
cd frontend && npm run dev                                       # http://localhost:5173
```

The Vite dev server proxies `/api/*` to the backend.

| Endpoint | Returns |
|---|---|
| `GET /health` | status and row counts |
| `GET /aois` | GeoJSON FeatureCollection of all site and control geometries |
| `GET /aois/{id}/timeseries?indicator=ndvi_dry\|ntl` | site and control series plus `install_date`; `id` may be a point, site or control id |
| `GET /water-points` | all WPDx points as slim GeoJSON (id, `status_id`, `install_year`), gzip-compressed |
| `GET /regions/at?lon=&lat=` | the district at a point: yearly indicators and organisations with shares |
| `GET /water-points/{wpdx_id}` | details of one water point (URL-encode the `+` in the id) |
| `GET /organisations?q=&sector=&country=&org_type=&measured=` | organisation directory, largest first |
| `GET /organisations/{id}` | one organisation: projects, counted outputs and effect estimates with a verdict |

### Organisation pages

`/ngos` lists the organisations, `/ngo?id=…` shows one. The numbers come from
`backend/src/waterpoint/impact.py`, which documents the method. In short:

- **Counted** outputs come from registries (water points, project area).
- **Site estimates** are the change at a site relative to its comparison ring, after the
  start compared with before, over calendar years.
- **District estimates** are the change in a district around the organisation's first start
  there, minus the average change of all districts in the country.

Each estimate has a 95 % interval and a verdict: *evidence found*, *inconclusive* or
*no evidence*. They are observational and prove no causation.

Tests: `cd backend && uv run pytest` (network is mocked).

## Deploy (Render, free plan)

One Docker container serves both the website (`/`) and the API (`/api/*`). The
database is baked into the image, so the deployed site shows whatever
`data/app.duckdb` contained at build time. The pipeline does not run on Render.

1. Compute locally, then commit `data/app.duckdb` and push to GitHub.
2. In Render: **New > Blueprint**, pick the repository. `render.yaml` defines the service.
3. To update the data: rerun the pipeline, commit the database, push. Render redeploys.

No secrets are needed on Render; Earth Engine is only used by the pipeline.
The free plan sleeps after about 15 idle minutes and takes around a minute to
wake, so open the site shortly before a demo.

Try the container locally: `docker build -t waterpoint . && docker run -p 8000:8000 waterpoint`,
then open <http://localhost:8000>.

## How the indicators are computed

**`ndvi_dry`** (`providers/sentinel2.py`). For each dry season, every scene
with tile cloud cover below 80 % is read for the AOI's bounding box only (COG
range requests, never whole tiles). Per scene, pixels inside the AOI that the
SCL band classes as clear give a median NDVI = (B08 − B04) / (B08 + B04) and a
valid-pixel fraction. The season value is the median of the per-scene medians
over scenes that are at least 50 % clear. `quality` is the mean valid-pixel
fraction over all scenes covering the AOI. A season is labelled by the year it
ends in, and a season with no usable scene is stored with `value = NULL`.

**`ntl`** (`providers/viirs.py`). Mean `avg_rad` over the AOI for each monthly
composite of `NOAA/VIIRS/DNB/MONTHLY_V1/VCMSLCFG`, computed server-side by
Earth Engine. `quality` is the mean `cf_cvg`, the number of cloud-free
observations behind the composite. The collection lags about two months.

**Cheap Earth Engine indicators** (`providers/gee.py`). Five more indicators are
computed entirely inside Earth Engine, a few seconds per AOI with nothing
downloaded. They need the same credentials as night lights.

| Indicator | Source | Value |
|---|---|---|
| `ndvi_dry_modis` | MODIS MOD13Q1, 250 m, from 2012 | median dry-season NDVI |
| `dw_crops_dry` | Dynamic World, 10 m, from 2016 | mean cropland probability in the dry season |
| `dw_built` | Dynamic World, 10 m, from 2016 | mean built-up probability per year |
| `buildings` | Open Buildings Temporal, 2016-2023 | buildings per km2 per year |
| `rain` | CHIRPS v3, 5.5 km, from 2012 | rainfall per year in mm (context, not an outcome) |

```sh
for i in ndvi_dry_modis dw_crops_dry dw_built rain; do
  uv run pipeline compute --indicator $i --aoi all --workers 4
done
uv run pipeline compute --indicator buildings --aoi all   # heavy: Earth Engine rejects parallel runs
```

All indicators sit behind one interface, `fetch_timeseries(aoi_geometry, start, end) -> rows`
(`providers/base.py`), so a source can be swapped without touching the pipeline.

**`library_walk_probability`** (`pipeline/markov.py`). For each settlement, simulate
`n_walks` independent random walks of up to `max_steps` moves along the current
OSM `walk` network, choosing uniformly among outgoing neighbours, and count the
fraction of walks that step within `snap_tolerance_m` of a mapped library.
The same random draws are reused across scenarios, so a scenario with more
libraries never scores below one with fewer. Library positions come from the
free ohsome API (HeiGIT), which replays OSM edit history, so a yearly series is
possible back to 2007; the road graph is the current one, since rural roads
change slowly. This is a screening heuristic, not routing, and OSM-mapped
libraries reflect mapper effort as well as real facilities.

```sh
cd backend
uv run pipeline compute-walk-accessibility --country UG            # single snapshot
uv run pipeline compute-walk-accessibility-by-year --country UG \
  --years 2016-2026                                                # yearly series
```

Persisted as `indicator_value.indicator = 'library_walk_probability'` with
`source = 'osm_random_walk'`, `period_start = 1 January` of each year (yearly
mode) or the road-graph snapshot date (single mode), and `meta.caveat =
"approximation, not routing"`.



## Data model (DuckDB, `data/app.duckdb`)

- `aoi(id, name, kind, parent_point_id, geom, install_date, meta)`: `kind` is
  `site` or `control`; `parent_point_id` groups the two geometries of a point.
- `indicator_value(aoi_id, indicator, period_start, period_end, value, quality, source, meta, computed_at)`,
  primary key `(aoi_id, indicator, period_start)`.
- `pipeline_run(id, started_at, finished_at, params, status, log)`.

- `water_point(wpdx_id, lat, lon, install_year, installer, source, report_date, status_id, status_clean, ..., geom)`:
  one row per WPDx point. When a water point is analysed, its AOIs will use
  `wpdx_id` as `aoi.parent_point_id`.

New indicators are just new `indicator` values.

## Things to know

- **Earth Search reflectance offset.** Its metadata advertises a −0.1 offset
  for newer scenes, but the pixels already have it applied, also where the
  `earthsearch:boa_offset_applied` flag says false (checked against Planetary
  Computer on 13 scenes). NDVI therefore uses the pixel values as they are.
- **DuckDB allows one writer.** The pipeline and API open short-lived
  connections so they can run side by side; do not run two `compute` commands
  at the same time.
- **Small sites and night lights.** A 1 km disc covers roughly 15 VIIRS
  pixels, and rural radiance is close to the sensor's noise floor, so single
  months are noisy.
