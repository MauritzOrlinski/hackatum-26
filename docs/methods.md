# Methods

What the map and the market show and how each number is computed, with its limits. The
overview is in the [README](../README.md).

## The two heat maps

Zoomed out, the map shows two heat maps on top of each other
(`backend/src/waterpoint/heatmap.py`), both combining water, forest and energy:

- **Activity** (blue): water points, forest projects and mini-grids from the site registries,
  plus the cleaned NGO activity dataset in all sectors (`uv run pipeline load-ngo`, see "NGO
  activity dataset"), counted per 0.1° cell. Each sector has diminishing returns of its own,
  so 400,000 water points do not drown out the rest. The older IATI rows in `intervention`
  are the same activities from another access point; they feed the organisation pages and
  are not counted on the map.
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

## Market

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
- **Quotes**: on an NGO's page a signed-in account buys a position: the yearly rate at which it
  would lend, an amount and a confidence (see "Accounts, portfolio and trackers").
- **Market rate**: our rate blended with the weighted median quote. Our rate counts like five quotes, so
  a few quotes move it a little and many replace it. There is no floor: a market that quotes
  below our rate pulls it down.
- The list loads as you scroll and can be sorted by lowest rate, best rating, most activity,
  most places improved, most quoted, or name.

The scorecard reads activity records, not accounts: we hold no income, debt or reserves for
these organisations. The risk-free rate, the default probabilities, the premiums and the loss
given default are placeholder assumptions at the top of `market.py`, and a quote is a statement
of interest, not money. Every NGO with at least one record is rated, about 15,400: aid
activities it implemented, water points, registry sites, or an entry in the NGO activity dataset.
Three quarters of them have so few records that they start at the lowest rating; funders and
budgets are only known for aid activities, so an NGO known from water points scores nothing there.

The NGO page is kept short: the market rate, our rate and the median quote; the buy form with
the quotes on a rate axis; and an Impact card with the contribution test (districts and sites,
see below), followed by the success rates counted in a registry and the older estimates where
an organisation has them. How our rate is built and the repayment stress test are folded away
below. "To map" opens the map limited to the NGO and zoomed to its activity.

| Endpoint | Returns |
|---|---|
| `GET /market?q=&sort=&limit=&offset=` | rated NGOs with our rate, market rate and number of quotes |
| `GET /market/{id}/book` | one NGO: scorecard, rate build-up, quotes |
| `GET /market/{id}/contribution` | the contribution test of one NGO: districts, sites, verdict |
| `POST /market/{id}/quotes` with `{"rate_pct": 7.5, "amount_eur": 100, "confidence": 0.7}` | buys or replaces the account's position, returns the updated book |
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

## Did an NGO contribute?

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

### Sites: the same question at the place itself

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

### Carrying sites to another database

A database file also holds accounts, quotes and trackers, so it must not be copied over a
live one. A site run adds only areas and their indicator values, and those travel as two
Parquet files (about 19 MB for the 3,420 NGO areas):

```
uv run pipeline export-sites --aoi sector:ngo --out data/transfer    # where the run was
uv run pipeline import-sites data/transfer                           # where they should go
```

The import replaces rows with the same key, touches nothing else, and then recomputes the
contribution tables from that database's own activities.

## Accounts, portfolio and trackers

Buying a position needs an account (`/account`, code in `backend/src/waterpoint/accounts.py`): a name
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
them too. There is no limit on sign-in attempts. Every endpoint is listed with its parameters
at `/docs` of a running server.

## Impressum and privacy notice

`/impressum` and `/privacy`, linked at the foot of every page and in the bottom left corner
of the map. **Fill in `frontend/app/lib/legal.ts` before the site is public**: operator name,
postal address, e-mail, hosting provider and how long the server keeps its access log. Until
then both pages say that they are not complete. The texts describe what the code does (one
session cookie, name and password hash, positions and trackers, map tiles from OpenFreeMap,
fonts from our own server); change them when the code changes. They were not checked by a
lawyer. An account can be deleted on its own page (`DELETE /account`).

## How the map stays fast

The map page shows at once and loads only what the current view needs: the two heat maps at
the start (about 0.5 MB), the analysed sites in the background, and water points and financial
access points only once zoomed in. Water points are requested per map window (`bbox`), since
there are 440,000 of them. The large layers are compressed once per database version and
browsers may reuse them for five minutes.
