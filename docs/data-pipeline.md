# Data pipeline

How the database is built: credentials, every loading step, how each indicator is computed,
and what to know about the sources. The overview is in the [README](../README.md).

## Credentials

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
and electrification sites (first built for Uganda, Kenya, Tanzania, Rwanda and
Ethiopia; `scripts/pull-africa.sh` extends everything but energy to all of Africa), a directory of organisations from IATI, and yearly indicators for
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

In the app, clicking a site shows the charts of its sector. Once zoomed in (zoom 8 and closer), a card under
the layers panel lists the NGOs with the most activity on record in the part of the map on
screen, each linked to its page in the market. It counts records in view (activities, sites,
water points); that says who is present, not who is largest or most effective.

What was found while collecting this, including the limits of tracing
activities to organisations, is in [overnight-report.md](overnight-report.md).

The database is not in the repository (about 650 MB with everything loaded); rebuild it with
the commands above or copy the file.

## NGO activity dataset (for the night-light analysis)

One row per NGO activity and location in Africa, with dates, budget and admin P-codes.

```sh
cd backend
# once: download https://bulk-data.iatistandard.org/iati-data.zip to data/cache/ngo/ (0.8 GB)
uv run python -m waterpoint.pipeline.ngo_extract   # IATI bulk archive -> NGO activities in Africa, ~10 min
uv run python -m waterpoint.pipeline.ngo_dataset   # cleaning -> data/ngo/ngo_activities.parquet and .csv
uv run python -m waterpoint.pipeline.ngo_report    # data/ngo/coverage_report.md and final_points.png
```

Sources: the official IATI bulk archive (no key needed, unlike the IATI Datastore API), ten
AidData geocoded research releases as a benchmark, and HDX HAPI operational presence. The
cleaning rules and their order are described at the top of `pipeline/ngo_dataset.py`; the
reference files it needs (boundaries with P-codes from fieldmaps.io, capitals from Natural
Earth, exchange rates and code lists from Code for IATI) go to `data/cache/ngo/ref/`.

## Economic layer (wealth and financial access)

```sh
cd backend
uv run pipeline load-wealth                 # Relative Wealth Index per district, 50 countries
uv run python -m waterpoint.pipeline.econ   # data/econ/: points, panel per H3 cell and district, links to NGO sites
```

Loaded are the two sources that need no account: Meta's Relative Wealth Index and the places
OpenStreetMap knows as banks, ATMs and money agents. The survey sources of measured outcomes
(DHS, LSMS-ISA) need a registration; [econ-sources.md](econ-sources.md) lists every source with its access
and licence, and `data/econ/coverage_report.md` what the outputs cover.

On the map, the wealth index is one part of the orange layer's **Economic wellbeing** mode, and
the financial access points appear as yellow dots when zoomed in (`GET /financial-points`).

### Walking time to health care

The walking time to the nearest hospital or clinic per district is one part of the orange
layer's **Economic wellbeing** mode. It comes from the Malaria Atlas Project's travel-time model for 2019
(`uv run pipeline compute-regions --indicator health_access`). The catalogue entry
`Oxford/MAP/accessibility_to_healthcare_2019` is deprecated and fails as "corrupted"; the
pipeline uses its successors under `projects/malariaatlasproject/assets/accessibility/`.

For single analysed sites the same time is estimated on the road network, three ways side by
side (`uv run pipeline compute-site-access --site <point id>`, `pipeline/access.py`, shown in the
site panel):

- **Travel-time model**: the grid value at the site.
- **Shortest route**: the quickest walk on today's OpenStreetMap roads and paths to the nearest
  facility, at 5 km/h.
- **Random walk**: the Markov-chain walk of `pipeline/markov.py`: the share of walks that reach a
  facility and how long those wander. It says how easy a facility is to stumble upon and is far
  above the shortest route.

Facilities come from the public list of 98,745 health facilities in sub-Saharan Africa (Maina
et al. 2019, HDX, CC BY) plus OpenStreetMap. Rural networks in OpenStreetMap are thin, so site
and facilities are attached to their nearest junction within 2.5 km and the straight stretch is
added. The first site needed almost five minutes of downloads; later runs use the cache.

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

### Basic sanitation

The district card shows the national percentage of
people using at least basic sanitation: improved facilities not shared with other
households (World Bank `SH.STA.BASS.ZS`, WHO/UNICEF JMP, CC BY 4.0).
Higher is better. The card includes the observation year, source and published history without filling gaps.
Coverage spans 54 countries, with 49 reporting a 2024 estimate; years differ by country.
Refresh only this snapshot with
`backend/.venv/bin/python scripts/refresh-national.py --indicator basic_sanitation`,
then restart the API. Source: https://data.worldbank.org/indicator/SH.STA.BASS.ZS.

## Additional NGO coverage

Load the bundled TerraMatch and OCHA Mali snapshots (offline, repeatable):

```sh
cd backend
uv run python -m waterpoint.pipeline.coverage
```

The snapshot adds 198 nonprofit restoration project listings from TerraMatch
(25 countries) and 1,863 NGO-sector-district presence records from OCHA Mali.
The latter collapses repeated commune records and excludes government, UN and
Red Cross movement records. Presence is not a project count. Snapshot provenance
and source links appear in organisation project lists; `GET /coverage/sources`
reports imported coverage and the sources not yet imported.

TerraMatch's available coordinates are approximate project locations and feed the
activity heatmap, not analysed site AOIs. Country-only records remain in the
organisation directory. No project dates, budgets, district assignments or outcome
estimates are inferred. Mali's reporting coverage ends June 2026; district names
and P-codes are retained, but mapping awaits a validated administrative-boundary
crosswalk. Publisher-reported restoration totals remain metadata, not ML labels.
Exact normalized full organisation names are reused only when unambiguous.
Source IDs deduplicate repeated imports; cross-source project identity is not
resolved automatically.

Refresh TerraMatch with `uv run python -m waterpoint.pipeline.coverage --refresh-terramatch`.
To re-normalize the **same Mali Q2 2026 resource**, use
`--mali-xlsx ../data/cache/coverage/mali-3w.xlsx`. A new reporting period requires
updating the source period in the parser. Sources:
[TerraMatch public listing](https://api.terramatch.org/dashboard/v3/dashboardProjects),
[OCHA Mali](https://data.humdata.org/dataset/mali-operational-presence)
(CC BY-IGO 3.0). TerraMatch reuse terms have not been established as an open-data licence.

The Water Project is not imported (direct downloads returned HTTP 403), GlobalGiving
requires an API key, and no current bulk charity: water feed was verified. These
sources are explicitly marked as unavailable in the coverage endpoint.
