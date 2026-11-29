# NGeo

*(working title)* An analysis tool for charitable work in Africa: who works
where, in which sector, and what changed there. It combines open registries of
activities with satellite indicators, and reports results as **evidence found /
inconclusive / no evidence**, never as a score.

- **Map.** Water points (WPDx), and analysed sites (wells, forest carbon
  projects, mini-grids) each with a comparison ring and indicator time series.
- **Organisations.** A directory of everyone named on an activity, and a page
  per organisation with its projects, counted outputs and effect estimates.

Sectors: water, forest, energy (plus "other" for the remaining aid activities).
Not built: merging duplicate organisations, deployment with the full database.

```
backend/    uv project, package `waterpoint`
  api/        FastAPI endpoints
  pipeline/   one loader per source, and the CLI (`uv run pipeline ...`)
  providers/  satellite indicators for an area (Sentinel-2, Earth Engine)
  db/         DuckDB schema and access
  impact.py   organisation profiles and effect estimates
  countries.py  the countries covered
frontend/   React Router v7 (SPA mode), Tailwind, MapLibre, Recharts
  app/routes/       map, organisations, organisation
  app/components/   ui/ (shared kit), layout/, map/, charts/, organisation/
  app/lib/          API client, formatting, labels, paths, theme
scripts/    build-db.sh (rebuild everything), pull-africa.sh (extend to all of Africa)
data/       the DuckDB file and download caches (not in git)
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
activities to organisations, is in [docs/overnight-report.md](docs/overnight-report.md).

The database is not committed any more (163 MB with everything loaded); rebuild
it with the commands above. The Docker image and Render setup below still
assume a committed database and need adapting.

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
(DHS, LSMS-ISA) need a registration; `docs/econ-sources.md` lists every source with its access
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

## How the map stays fast

The map page shows at once and loads only what the current view needs: the two heat maps at
the start (about 0.5 MB), the analysed sites in the background, and water points and financial
access points only once zoomed in. Water points are requested per map window (`bbox`), since
there are 440,000 of them. The large layers are compressed once per database version and
browsers may reuse them for five minutes.

## Run the app

```sh
cd backend  && uv run uvicorn waterpoint.api.main:app --reload   # http://127.0.0.1:8000
cd frontend && npm run dev                                       # http://localhost:5173
```

The Vite dev server proxies `/api/*` to the backend.

| Endpoint | Returns |
|---|---|
| `GET /health` | status and row counts |
| `GET /aois` | GeoJSON FeatureCollection of all site and control outlines, simplified for the map |
| `GET /aois/{id}/timeseries?indicator=ndvi_dry\|ntl` | site and control series plus `install_date`; `id` may be a point, site or control id |
| `GET /water-points?bbox=&org=` | WPDx points as slim GeoJSON (id, `status_id`, `install_year`); `bbox` (west,south,east,north) limits them to a map window, `org` (repeatable) to organisations |
| `GET /heatmap/activity?sectors=&org=`, `GET /heatmap/outcome?sectors=` | weighted grid points for the map's two heat maps; `sectors` is a comma-separated choice of water, forest, energy and (activity only) other, `org` (repeatable) limits the activity to organisations |
| `GET /top-ngos?bbox=&sectors=` | the NGOs with the most located activity in a map window (west,south,east,north) |
| `GET /regions/at?lon=&lat=` | the district at a point: yearly indicators and organisations with shares |
| `GET /water-points/{wpdx_id}` | details of one water point (URL-encode the `+` in the id) |
| `GET /organisations?q=&sector=&country=&org_type=&measured=` | organisation directory, largest first |
| `GET /organisations/{id}` | one organisation: projects, counted outputs and effect estimates with a verdict |

### The two heat maps

Zoomed out, the map shows two heat maps on top of each other
(`backend/src/waterpoint/heatmap.py`), both combining water, forest and energy:

- **Activity** (blue): water points, forest projects and mini-grids from the site registries,
  plus the cleaned NGO activity dataset in all sectors (`uv run pipeline load-ngo`, see "NGO
  activity dataset"), counted per 0.1° cell. Each sector has diminishing returns of its own,
  so 400,000 water points do not drown out the rest. The older IATI rows in `intervention`
  are the same activities from another access point; they feed the organisation pages and
  are not counted on the map.
- **Relative or absolute** (toggle under the orange layer's tabs): the orange layer can be
  drawn on two scales.
  - *Relative* (the default, described below): a district's rank among all districts. Half of
    them are always above the median, however little changed.
  - *Absolute*: the size of the measure itself. For a change, 0 is no improvement and the
    value of the best twentieth of districts is full strength; in between the scale is
    exponential (`heatmap.strength`, steepness 3), so half-way to the top shows as 18 %.
    Sectors are weighted by how well they are measured: night lights 1, forest loss 1, water
    0.5 (it compares different points visited in the two periods). National indicators do not
    add to the score here; they scale a district's own value by at most 25 % up or down
    (`heatmap.adjusted`). Averaged in as for the ranks, a country-wide gain painted every
    district of a country that had measured no change of its own. For wellbeing, night lights
    and walking time enter on a log scale, and the wealth index is left out, because it only
    ranks a district within its own country. On this scale most of the map is
    faint: 90 % of the grid points score below 0.07 on change.
- **Measured improvement** (bright orange): per district, how much each sector's measurement changed
  from 2016–20 to 2021–25, ranked among all districts of Africa and averaged over the sectors
  measured there. Forest: yearly forest loss; energy: night lights (see below); water: share of visited
  water points with water. Only districts that improved more than the median African district
  are coloured. Water barely contributes: a point carries only the status of its last visit,
  so the change compares different points, and only 81 districts have ten visits in both
  periods.

Each sector's rank counts only where that sector is measured: a district without forest is
ranked on the remaining sectors and is not pulled down. Land where none of the chosen sectors is measured stays uncoloured.

Countries without district boundaries (Libya, Mauritius) are handled at province level:
`uv run pipeline compute-regions --indicator all --level 1 --country LBY --country MUS`.

Night lights are scored in three steps (`remove_background`, `light_change`):

1. Each year's background is taken off: the monthly VIIRS composites carry a floor that is not
   light (districts without lights read about 0.00 in 2016, 0.20 in 2017, 0.30 in 2025). The
   background of a year is the value of the darkest tenth of districts.
2. The change is divided by the starting brightness plus 0.25. Plain percent rewards districts
   that started dark, plain difference rewards cities; with this constant the result is
   unrelated to the starting brightness across Africa.
3. A district without detectable light in both periods counts as unchanged.

The legend has a switch for the orange layer: **Change** (the improvement above) or **Economic wellbeing** (`GET /heatmap/outcome?mode=wellbeing`), how well off a district is today. It is the
mean of up to three ranks: night-light brightness in 2021–25 and walking time to health care,
each ranked among all African districts, and the Relative Wealth Index, ranked within the
country because it is only relative within a country. A district is scored on the parts it has.
The three are not independent (the wealth index is modelled from satellite imagery) and not on
one scale, so read it as a rough picture of where activity sits, not as a measurement. The
sector filter does not apply to this mode.

The four national indicators (adult literacy, under-five mortality, clean cooking access,
basic sanitation) count in both scores (`heatmap.national_ranks`, `heatmap.combine`):

- **Economic wellbeing** uses the latest observation of each, if at most ten years old.
- **Change** uses the mean of the observations in 2021–25 minus the mean of those in
  2016–20; one observation in each period is enough.
- Countries are ranked against each other, with lower mortality as better, and every district
  takes its country's rank.
- Each national indicator has a quarter of the weight of a local measurement
  (`NATIONAL_WEIGHT`), so the four together weigh as much as one. With full weight, four
  numbers that are the same in every district would turn the map into a map of countries.
- A district needs at least one local measurement to be scored: national figures adjust a
  score, they never make one.

They have no map mode of their own. `GET /regions/at` returns each with its value, year,
source and history; observations older than ten years stay in the history but are left out of
the scores. The district panel that showed this (`components/map/DistrictPanel.tsx`) is no
longer opened from the map: a click on the map used to open it, which got in the way.

Mortality is deaths before age five per 1,000 live births (lower is better); cooking is
population with access to clean cooking fuels and technologies, in percent (higher is better).
District cards show the latest value, year, source, published history and change
in the appropriate units. These histories do not establish NGO impact. Annual modelled estimates are not annual surveys.

Bundled World Bank series `SH.DYN.MORT` (UN IGME) and `EG.CFT.ACCS.ZS`
(Tracking SDG 7) both cover all 54 countries annually from 2000–2024; mortality
also includes earlier history where available. Refresh with
`backend/.venv/bin/python scripts/refresh-national.py` from the repository root,
then restart the API to clear caches. No database migration or runtime download
is needed. Sources: https://data.worldbank.org/indicator/SH.DYN.MORT and
https://data.worldbank.org/indicator/EG.CFT.ACCS.ZS. The World Bank labels both
CC BY 4.0; the clean-cooking source metadata additionally references CC BY-NC 3.0 IGO.

The bundled World Bank / UNESCO UIS snapshot (`SE.ADT.LITR.ZS`, adults 15+, both sexes)
was updated 2026-11-11: 53 countries have observations and 49 have at least two.
District details show the national value and year, inclusion status, all actual observations,
and first-to-last percentage-point change. Gaps are not interpolated. National data cannot establish district literacy
or attribute changes to NGOs. Data license: CC BY 4.0; source:
https://data.worldbank.org/indicator/SE.ADT.LITR.ZS.

Refresh from the repository root with
`backend/.venv/bin/python scripts/refresh-literacy.py`, then restart the API to clear caches.
The packaged JSON requires no database migration or network access at runtime.

Where both are strong, the blue is drawn over the orange. The improvement layer is a relative index of
three different measurements, not an effect estimate, and it is only as fine as a district.
A district can rank above the median and still have got worse in absolute terms. That activity
and improvement coincide does not show that one caused the other.

Single sites, comparison rings and water points appear from zoom 8 on, while the heat maps
fade out.

The bar at the top right of the map filters both heat maps by sector and searches
organisations. Picking organisations limits the activity layer and the water points to them
(an organisation counts for an activity whatever its role on it). The outcome layer is measured
per district and does not change with the organisation.

### Market

The second page treats every NGO as a borrower (`backend/src/waterpoint/market.py`).

- **Our rate** comes from a score out of 100. The largest part, 40 points, is impact: the
  share of the NGO's measured districts that improved (see "Did an NGO contribute?"), from no
  points at 10 % to all at 40 %. The share is pulled towards the 20 % chance rate as if ten
  more districts had done as chance would, so one district says little, and an NGO without a
  measured district is read as chance (a third of the points). The other 60 points are its
  record: track record 15, activities and sites 12, funders 12, recent activity 9, countries 6,
  reported budget 6. The score gives a rating from A to E (limits 40, 30, 22, 15), and
  `rate = risk-free rate + risk premium + probability of default × loss given default`.
  Premium and default probability move evenly between the rating limits, so every point of
  score lowers the rate: from 24.5 % at score 0 to 5.3 % at 100. That an NGO whose districts
  improve is a better borrower is our assumption; there is no repayment data to test it.
- **Quotes**: on an NGO's page anyone can enter the yearly rate at which they would lend.
- **Market rate**: our rate blended with the median quote. Our rate counts like five quotes, so
  a few quotes move it a little and many replace it. There is no floor: a market that quotes
  below our rate pulls it down.
- The list is sorted by lowest market rate.

The scorecard reads activity records, not accounts: we hold no income, debt or reserves for
these organisations. The risk-free rate, the default probabilities, the premiums and the loss
given default are placeholder assumptions at the top of `market.py`, and a quote is a statement
of interest, not money. Every NGO with at least one record is rated, about 15,400: aid
activities it implemented, water points, registry sites, or an entry in the NGO activity dataset.
Three quarters of them have so few records that they start at the lowest rating; funders and
budgets are only known for aid activities, so an NGO known from water points scores nothing there.

The NGO page is kept short: the market rate, our rate and the median quote; the quote form
with the order book; and one card on project success and impact. That card lists the success
rates counted in a registry (for water points, the share that had water at the last visit) and
each impact estimate with its value and verdict (water points against peers, sites against
their surroundings, districts against the country). How our rate is built and the repayment
stress test are folded away below. The lists of activities and districts are no longer shown;
`GET /organisations/{id}` still returns them.

| Endpoint | Returns |
|---|---|
| `GET /market?q=&limit=` | rated NGOs with our rate, market rate and number of quotes |
| `GET /market/{id}/book` | one NGO: scorecard, rate build-up, quotes |
| `POST /market/{id}/quotes` with `{"rate_pct": 7.5}` | records a quote, returns the updated book |
| `POST /market/{id}/repayment` with loan and finances | stress test of a loan at the market rate; nothing is stored |

**Could it repay?** On an NGO's page a loan (amount, years) and the NGO's finances (yearly
income, operating costs, cash, payments on existing debt) can be entered. The funding engine in
`backend/src/waterpoint/funding/` (see `docs/funding-review.md`) then runs 10,000 scenarios of
income swings, late funding and cost shocks at the NGO's market rate and reports the share
repaid on time, the debt cover (DSCR) and the largest affordable loan. `market.repayment_check`
turns the share of failing scenarios into a default rate per year and the loan rate that would
go with it. We hold no accounts, so the figures are whatever the user types, and the result is
a scenario rate under assumed conditions, not a validated probability of default. It does not
change the market rate.

### Did an NGO contribute?

`backend/src/waterpoint/contribution.py`, filled by `uv run pipeline compute-contribution`
(a second; needs no download). The server runs it by itself when the tables are empty; run it
again after loading new activities or night lights.

The unit is an **engagement**: one organisation in one district, from the year of its first
located activity there (NGO activity dataset and located interventions, water points included).

1. **Outcome**: the change in the district's night lights (background removed) from the
   3 years before the start to the 5 years from it. Needs 2 years on each side, so starts
   from 2016 to 2024 can be measured.
2. **Comparison**: the same change over the same years in the districts of the same country
   where no organisation has a located activity (all of Africa's where a country has fewer
   than 10). A district **improved** if it beat 80 % of them, **worsened** if it fell below
   80 % of them, and showed **no effect** in between. So a district without any NGO
   "improves" 20 % of the time: that is the chance rate.
3. **Ownership**: the organisation's share of the district, by budget where every organisation
   there reports one, otherwise by number of activities. An activity's budget is split evenly
   over its districts and implementers. "Owned improvements" is the sum of its shares in
   improved districts.
4. **Verdict**: a one-sided binomial test of improved districts against the chance rate.
   *Evidence found* at p < 0.05 with at least 5 measured districts; *no evidence* with 10 or
   more and no difference; otherwise *inconclusive*.

On the current data: 73,190 engagements of 11,570 organisations, 30,677 measured, 16 % of
them improved. 111 organisations get "evidence found", 653 "no evidence".

Limits, all of which make this "consistent with a contribution" and never proof:
organisations choose where they work; a share divides credit and does not show cause; night
lights respond weakly to water or health work; a project in one village is judged by its
whole district; the districts of one organisation in one country and year move together, so
the test is more confident than it should be; and only 3 % of engagements have budgets for
every organisation in the district, so nearly all shares are by number of activities.

#### Sites: the same question at the place itself

Where an NGO's place of work is known precisely, it also gets a site analysis like the
water points: a 1 km disc against the ring 2 to 5 km around it.

```
uv run pipeline add-ngo-sites --per-org 3            # up to 3 places per NGO, largest budget first
uv run pipeline compute --indicator ntl --aoi sector:ngo --workers 2   # Earth Engine, about 2.5 s per area, restartable
uv run pipeline compute-contribution                 # judges the sites and refreshes the scores
```

Places come from aid activities and water points with coordinates of precision "point", a start
between 2015 and 2024, and a coordinate that fewer than 25 activities share. The measure is the
change in night lights at the site minus the change in its ring. There are no analysed places
without an NGO, so sites are ranked against each other: the best fifth "improved", the worst
fifth "worsened". That keeps the chance rate at 20 %, so a site counts like a district in the
score and in the account impact score, but it is a ranking among NGO sites, not a comparison
with doing nothing. A first version tested each site on its own against its year-to-year
variation; it called 2 in 5 sites clearly better or worse, because towns and their outskirts
drift apart whoever works there, and was dropped.

Places of one NGO closer than about 2 km are one place: only the first is judged. On the
current data: 1,710 places of 810 NGOs analysed (3,420 areas, about 50 minutes), 1,457 sites
of 724 NGOs with night lights on both sides of their start and a result. On the map the sites
appear like the energy sites, with the night-light chart.

#### Carrying sites to another database

A database file also holds accounts, quotes and trackers, so it must not be copied over a
live one. A site run adds only areas and their indicator values, and those travel as two
Parquet files (about 19 MB for the 3,420 NGO areas):

```
uv run pipeline export-sites --aoi sector:ngo --out data/transfer    # where the run was
uv run pipeline import-sites data/transfer                           # where they should go
```

The import replaces rows with the same key, touches nothing else, and then recomputes the
contribution tables from that database's own activities.

### Accounts, portfolio and trackers

Quoting needs an account (`/account`, code in `backend/src/waterpoint/accounts.py`): a name
and a password, no e-mail, so a forgotten password cannot be reset. Passwords are stored as
salted scrypt hashes, a session as the hash of a random token kept in an http-only cookie
for 30 days.

- **Portfolio**: the account's positions. Buying one on an NGO's page states the rate at
  which you would lend, an amount and a confidence (slider). All positions of an account
  together are capped at EUR 1,000 (`accounts.BUDGET_EUR`); no money moves. A position counts
  in the NGO's market rate with the weight amount / 100 x confidence, so EUR 100 at full
  confidence is one quote and our own rate counts like five (`market.quote_weight`). Buying
  again replaces the position; cancelling removes the quote from the market rate.
- **Trackers**: NGOs the account follows without quoting, with the change of the market
  rate since it started.
- **Impact score**: the per cent of districts that improved where the portfolio's NGOs
  worked, each NGO weighted by the money in the position (see "Did an NGO contribute?").
  Picking blindly scores 20. NGOs without a measured district count neither for nor against.

Accounts and quotes live in `data/app.duckdb`: replacing that file on the server replaces
them too. There is no limit on sign-in attempts.

### Impressum and privacy notice

`/impressum` and `/privacy`, linked at the foot of every page and in the bottom left corner
of the map. **Fill in `frontend/app/lib/legal.ts` before the site is public**: operator name,
postal address, e-mail, hosting provider and how long the server keeps its access log. Until
then both pages say that they are not complete. The texts describe what the code does (one
session cookie, name and password hash, positions and trackers, map tiles from OpenFreeMap,
fonts from our own server); change them when the code changes. They were not checked by a
lawyer. An account can be deleted on its own page (`DELETE /account`).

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
