# NGeo

**Where do NGOs work in Africa, did anything change there, and which of them would you back?**

NGeo puts open registries of charitable work on a map, measures what changed in the same
places from satellite data, and turns the result into a market: every NGO gets a loan rate
that depends on its record and on whether the places it worked in improved, and visitors
move that rate by saying where they would put their money.

Built at hackaTUM 2026 by M. Orlinski, Y. Lim, J. Schlemminger and N. Prüfer.

![The map: NGO activity in blue, measured improvement in orange](docs/img/map.png)

## What it does

**Map.** Two heat maps over Africa. Blue is where NGOs are active: 440,000 water points,
forest and energy projects, and 54,000 located aid activities in 53 countries. Orange is
where measurements improved from 2016–20 to 2021–25 (night lights, forest loss, water
points with water), or how well off a district is today. Zoomed in, the heat gives way to
single water points, analysed sites and the most active NGOs in view.

**Market.** About 15,400 NGOs, each with a rating from A to E and a yearly loan rate.
40 of the 100 score points come from impact, the rest from the NGO's record (years active,
activities, funders, countries, budget). The list can be searched and sorted, and loads as
you scroll.

| | |
|---|---|
| ![The market list](docs/img/market.png) | ![One NGO: rates, quotes and impact](docs/img/ngo.png) |

**Impact per NGO.** For every district an NGO worked in, the change in night lights around
its start is compared with districts of the same country where no organisation works. A
district counts as improved, unchanged or worsened; the NGO's share of it goes by budget,
or by number of activities where a budget is missing. Where the place of work is known
precisely, the same is done at the site itself, against the ring around it. The verdict is
**evidence found**, **inconclusive** or **no evidence**, never proof.

**Accounts.** With a name and a password (no e-mail) you can buy positions: a rate, an
amount and a confidence. Each account has 1,000 euros of play money; nothing is paid.
Positions move an NGO's market rate, and your portfolio gets an impact score from the
places its NGOs worked in.

## Read this before trusting a number

- **Nothing here proves that an NGO caused a change.** NGOs choose where they work, and a
  district can improve without them. Results are "consistent with a contribution" at best.
- **Night lights are a weak measure** for most of the work on record. About 90 % of the
  located activities are health, protection, governance or nutrition, which would not be
  expected to show in night lights. It is the only yearly, continent-wide measure we have.
- **The rates are a model, not a credit assessment.** The risk-free rate, default
  probabilities and premiums are placeholder assumptions. We hold no accounts of any NGO.
  That an NGO whose districts improve is a safer borrower is our assumption.
- **No money moves.** Amounts are statements of interest. This is a student project and
  not a financial service.
- **More than half of the NGOs have no located activity**, only country-level records, so
  there is nothing to measure for them.

On the current data: 73,190 engagements (one organisation in one district) of 11,570
organisations, 30,677 of them measurable; 16 % improved, where chance alone gives 20 %.
111 organisations get "evidence found", 653 "no evidence", the rest are inconclusive.
1,457 sites of 724 NGOs are analysed at the place itself.

## Run it

Requirements: [uv](https://docs.astral.sh/uv/) and Node 20 or newer.

```sh
cd backend && uv sync
cd ../frontend && npm install

# development: two terminals
cd backend  && uv run uvicorn waterpoint.api.main:app --reload   # API on http://127.0.0.1:8000
cd frontend && npm run dev                                       # site on http://localhost:5173

# or everything from one port, as in production
cd frontend && npm run build
cd ../backend && uv run uvicorn waterpoint.api.main:app          # http://127.0.0.1:8000
```

The app needs the database `data/app.duckdb`, which is not in the repository (about 650 MB).
Copy it from someone who has it, or build it with `scripts/build-db.sh` (about three hours,
needs a free Google Earth Engine project; see [docs/data-pipeline.md](docs/data-pipeline.md)).
Without it the app starts with an empty map.

Tests: `cd backend && uv run pytest` (182 tests). Every API endpoint is listed at `/docs`
of a running server.

## Deploy

One Docker container serves the site and the API:

```sh
docker build -t ngeo .
docker run -p 8000:8000 -v "$PWD/data:/app/data" ngeo
```

- **Mount `data/` as a volume**, as above. The image also copies `data/app.duckdb` in at
  build time, but accounts and positions are written to that file: without the volume they
  are lost with every rebuild.
- **Fill in `frontend/app/lib/legal.ts` before the site is public** (operator, address,
  e-mail, hosting provider). Until then the Impressum and the privacy notice say that they
  are not complete.
- To add analysed sites to a running server without replacing its database, see
  "Carrying sites to another database" in [docs/methods.md](docs/methods.md).

`render.yaml` is from an earlier set-up with the database committed to the repository and
does not work as it is.

## How it is built

```
backend/     Python 3.12, FastAPI, DuckDB with the spatial extension   (package `waterpoint`)
  api/         the HTTP API, which also serves the built site
  pipeline/    one loader per source and the command line (`uv run pipeline --help`)
  providers/   satellite indicators for an area (Sentinel-2, Earth Engine)
  heatmap.py   the two heat maps
  contribution.py   did an NGO's districts and sites improve
  market.py    scores, rates and the quotes
  accounts.py  sign-in, portfolio, trackers, impact score
  funding/     repayment stress test (Monte Carlo)
frontend/    React Router 7 (single-page), TypeScript, Tailwind, MapLibre
  app/routes/       map, market, one NGO, account, Impressum, privacy
  app/components/   map/, market/, account/, legal/, ui/
scripts/     build-db.sh and helpers to refresh the bundled national indicators
docs/        methods, data pipeline, notes
data/        the database and download caches (not in git)
```

## Data

All sources are open and need no paid account.

| What | Source |
|---|---|
| Water points | Water Point Data Exchange (WPdx+) |
| Aid activities and organisations | IATI registry (bulk archive), HDX operational presence |
| Forest and energy projects | Karnik et al. 2024 project boundaries, Berkeley Voluntary Registry Offsets Database, TerraMatch, WRI Energy Access Explorer |
| Night lights, forest loss, land cover, rainfall | VIIRS, Hansen Global Forest Change, Dynamic World, CHIRPS, via Google Earth Engine |
| Vegetation at single sites | Sentinel-2 (Element 84 Earth Search) |
| Wealth, health access | Meta Relative Wealth Index, Malaria Atlas Project travel times |
| National indicators | World Bank (literacy, under-five mortality, clean cooking, sanitation) |
| Boundaries, base map | geoBoundaries, OpenFreeMap and OpenStreetMap |

Licences differ by source; the Relative Wealth Index, for one, is CC BY-NC. The team's
register of sources is in [docs/data-sources-register.txt](docs/data-sources-register.txt).

## More

- [docs/methods.md](docs/methods.md): how every number on the map and in the market is
  computed, with its limits.
- [docs/data-pipeline.md](docs/data-pipeline.md): credentials, every loading step, how the
  indicators are computed, the data model.
- [docs/ngeo_probability_notes.pdf](docs/ngeo_probability_notes.pdf): the probabilistic
  models behind the project (Y. Lim). It describes the intended models; not all of it is
  implemented.
- [docs/econ-sources.md](docs/econ-sources.md), [docs/funding-review.md](docs/funding-review.md),
  [docs/overnight-report.md](docs/overnight-report.md): notes from the build.
