# Impact Exchange

Employees decide where their company's donations go.

An add-on to NGeo, built for IMC's own giving. It runs on its own and shares no code,
data or deployment with the NGeo website and backend.

IMC gives about €30M a year to charity (2% of EBIT), which is about €10,000 for each of
its ~3,000 employees. Impact Exchange lets every employee direct that share, plus
whatever they raise on the Trading-for-Charity day. NGOs list concrete projects with a
price per unit ("a borehole: €6,200, 10 needed"). Employees fund them, either one project
directly or a whole cause, where the money goes to the most impact per euro first.

The demo data is made up: the NGOs are fictional and all prices and impact figures are
illustrative.

## Running it

```bash
python3 server.py            # http://127.0.0.1:8000, creates demo data on first start
python3 server.py --reset    # start over with fresh demo data
python3 -m unittest discover -s tests -t .
```

Needs Python 3.9 or newer and nothing else: no packages, no build step, works offline.
Data lives in `data/exchange.db` (SQLite). Only the solar panel detector in `solar/` needs
extra packages, and only for training and detection.

Switch between employees, NGOs and the charity committee with "Acting as" in the top
right. It's a demo switch, not a login.

## What's in it

- **Market**: all listed projects, cheapest impact first, with each NGO's rating and the
  expected SROI. Click one to see its funding tranches, why the NGO has its rating, the
  evidence for its impact (for solar projects: the panels found in satellite images), the
  bids waiting for it and the depth of its cause. The order ticket funds one project or
  "best value" in a cause. Every donation shows up on the live tape.
- **My portfolio**: split your budget across causes, e.g. €2,000 for water and €1,000 for
  health, and choose how certain the impact has to be (measured only, measured or
  reported, or also unproven projects). Before you confirm, you see what each part buys
  right now (€2,000 for water: 2.2 borehole repairs at CW.FIX, about 550 people with water
  restored). Where systems-change projects exist, a cause gets a second row for them.
  Money put on "Emergency" waits until the committee opens an emergency appeal. Below
  that: everything you've funded, by cause.
- **Impact**: the firm-wide view. Donations by cause, country, evidence and approach, what
  they pay for, and which causes nobody has picked yet. Meant as the basis for the giving
  report.
- **Submit**: NGOs register, list projects and add tranches. Employees nominate
  organisations they'd like to see on the platform and upvote each other's nominations.
- **Committee**: review and score new projects, fund wallets (annual allowance and
  charity-day PnL import), record impact measurements and co-funders, check solar
  projects against satellite images, and settle payouts as a CSV for finance.

## How matching works

- An NGO project is listed as asks: "one unit for €p, n units needed". Later tranches can
  cost more per unit.
- The committee scores each project in impact points per unit, one scale across all
  causes. **Price of impact** = unit price ÷ (points per unit × chance the NGO is still
  there in three years), in € per point. Lower is better. See "NGO rating" below.
- Employees place bids: on one project (optionally with a max price per unit) or on a cause
  (optionally with a max price per impact point and the evidence a project needs).
- Bids take the cheapest impact first; on a tie, the earlier listing goes first. The NGO
  always gets its own asking price.
- A bid that can't be filled waits in the book. When a new project or tranche is listed,
  or a measurement makes a project cheaper per point or gives it the evidence a bid asks
  for, waiting bids that now accept it fill straight away.
- Wallets: credited − committed = available. A bid reserves money, a fill spends it, a
  cancel gives back the unfilled part. All amounts are stored in cents.

The budget per employee is `GIVING_POOL_EUR / HEADCOUNT` in `app/service.py` (our figures:
€30M / 3,000 = €10,000). The committee can credit a different amount.

## Portfolio and risk

We follow the Charities Aid Foundation's guide *How to build a philanthropic portfolio*.
It looks at giving along two lines:

- **Approach**: direct help (goods and services for specific people: boreholes, bed nets,
  scholarships) or systems change (advocacy, policy, research that can help a whole
  population, but takes longer and is harder to see).
- **Risk**: not financial risk but how certain it is that a donation achieves its impact.
  Well-evidenced work is lower risk; new or untested work is higher risk, but can do
  outsized good.

It also suggests keeping part of the budget (around 20%) for reactive giving such as
emergency appeals, and gives 40% direct, 40% systems change, 20% reactive as an example.

In the app, risk needs no invented numbers, only the evidence a project already has:

| Evidence | Risk | Example |
|---|---|---|
| Satellite-measured | lower | CW.BH: settlement growth around past boreholes |
| NGO-reported | medium | SBA.KIT: births recorded by the clinics |
| Estimate | higher | GB.LAND: restoration not verified yet |

- A cause split (and any "best value" bid via the API) can require measured impact or at
  least reported impact. Money that asks for evidence waits until a project has it, so a
  satellite measurement can release it.
- Every project is marked as direct help or systems change. A plain "best value" order only
  buys direct help; systems change has to be chosen on purpose, so a speculative policy
  campaign is never compared with boreholes by accident. In the split, a cause with
  systems-change projects gets its own row for them (in the demo: CW.POL, water
  maintenance budgets, and GL.POL, a campaign for free secondary school for girls).
- "40 / 40 / 20" fills the split like the guide's example: 40% direct help, 40% systems
  change, 20% on **Emergency**. "Even + reserve" puts 80% on direct help. The line under
  the table shows the resulting mix.
- Emergency money sits in the book; when the committee approves an emergency appeal, all
  reserves fill at once.
- The Impact page shows how the firm's giving splits by evidence and by approach.

## NGO rating: pricing a donation like a loan

A donation works a bit like a loan. We don't expect the money back, but we do care that
the NGO is still there afterwards to keep the impact going, and that each euro buys as
much social return (SROI) as possible. So the exchange rates every NGO the way a lender
rates a borrower, and prices that risk into every point of impact.

The main signal is **co-funding**: if other companies, foundations and public funders back
an NGO, they have done their own due diligence, and an NGO with several funders survives
losing one. A scorecard (`app/rating.py`) turns that into a grade:

| Points | For |
|---|---|
| 40 | starting score |
| +10 each | independent co-funders, up to 4 |
| up to +30 | share of the NGO's yearly budget they cover |
| −10 | one co-funder gives more than 60% of that money |
| +2 per year | track record, up to 20 |

Like a bank's master scale, each grade maps to the probability that the NGO is gone
within three years: AAA 1%, AA 2%, A 3%, BBB 5%, BB 9%, B 15%, CCC 25%. Then:

- **SROI** = social value per euro = impact points per euro × €50 per point.
- **Expected SROI** = SROI × (1 − risk). The market, the split preview and the Impact page
  show it.
- **Price of impact** = unit price ÷ (points per unit × (1 − risk)). The book ranks by this
  price, so "best value" prefers NGOs that are well backed. In the demo, Feeder Roads looks
  cheap on paper (SROI 5.0) but has one co-funder (CCC, 25% risk), so its expected SROI is
  3.75 and it drops in the ranking.
- When the committee records a new co-funder, the grade and prices change at once and
  waiting bids that now accept the price fill. In the demo, adding Northwind Logistics
  (€150,000 a year) to Feeder Roads lifts it from CCC to BB, and Isha's waiting
  infrastructure bid fills.

The weights, the master scale and the €50 per point are our assumptions; they should be
calibrated with real data. Co-funders can come from NGO annual reports, IATI and 360Giving
(published grants), and from other companies using the exchange: the more firms join, the
better the signal.

## Impact measurement

Projects have coordinates (`lat`/`lon`). Once the satellite pipeline has measured a
project's outcome (settlement growth from Open Buildings, night lights from VIIRS,
vegetation from Sentinel-2), send the measured score:

```bash
curl -X POST localhost:8000/api/admin/projects/7/impact -H 'X-User: 1' \
  -H 'Content-Type: application/json' \
  -d '{"impact_source": "satellite", "score_per_unit": 110}'
```

or a whole CSV (`symbol,score_per_unit,impact_source`):

```bash
python3 tools/import_impact.py tools/sample_measurements.csv
```

The project is then marked as satellite-measured and its price of impact changes. In the
demo, Kofi only funds climate projects with measured impact, so measuring GB.LAND fills
his waiting climate bid. Every measurement is logged and shown on the project page.

## Solar check: are the panels there?

For a solar project the NGO reports the capacity of the site in kWp (SB.GRID: a 60 kWp
mini-grid). The detector in `solar/` finds solar arrays in a satellite image of the site
from before the project and one from after, and the exchange compares them
(`app/solar.py`):

- Arrays within 300 m of the project's coordinates count, from 50% detector confidence.
  An array that is already in the first image is not new.
- Capacity = box area × 0.75 (boxes include gaps and roof) × 0.2 kWp per m² of panel.
- Share found = new capacity ÷ reported capacity. From 90% the project is verified and
  keeps its score. Below that the score drops in proportion (45% found: half the score),
  so its price of impact rises and "best value" money goes elsewhere.
- Either way the project is now satellite-measured, so money waiting for measured impact
  can fill.
- Images coarser than 0.6 m per pixel are refused. Solar panels can't be seen at 10 m
  (Sentinel-2), so an empty result there would be wrong, not evidence.

The project page shows the result with a map of the arrays before and after. In the demo,
upload `solar/samples/SB.GRID.json` under Committee → Solar check. The file is synthetic,
made up for the demo. Result: 25 new arrays, about 56 of 60 kWp, verified, and Kofi's €500
for measured energy projects fills. From the command line:

```bash
python3 tools/import_solar.py solar/samples/SB.GRID.json
```

Training the detector, running it on real images, and its limits: `solar/README.md`.

## Five-minute demo

1. **Market** as Anna (€10,000 allowance, €8,800 left). Projects are sorted by price of
   impact after NGO risk. Click FR.ROAD: good SROI on paper, but its NGO has one co-funder
   (CCC), so the expected SROI is lower. The rating card shows why.
2. **My portfolio**: press "40 / 40 / 20", switch between "Measured only" and "Also
   unproven" and watch where the money would go, then place the orders. The breakdown by
   cause updates.
3. **Impact**: what the firm has funded so far, by cause, country, evidence and approach.
   Climate and Emergency have no donations yet.
4. **Committee**: approve the flood appeal RL.FLOOD, and €1,200 of emergency reserves from
   four employees fill at once. Approve the bed-net project NW.NET, and Jan's waiting
   Health bid fills. Save GB.LAND as measured, and Kofi's measured-only climate bid fills.
   Under Solar check, upload `solar/samples/SB.GRID.json`: about 56 of the 60 kWp SunBridge
   reports are found, SB.GRID is verified and Kofi's measured-only energy bid fills too. Its
   project page now shows the arrays before and after.
   Under NGO ratings, add "Northwind Logistics", company, €150,000 a year to Feeder Roads:
   CCC becomes BB and Isha's infrastructure bid fills. Import the charity-day PnL, then
   settle and download the payout CSV.
5. **Submit**: as an NGO, list a project; as an employee, nominate an organisation.

## API

| Method | Path | Who |
|---|---|---|
| GET | `/api/market`, `/api/projects/{id}`, `/api/categories/{c}/book`, `/api/tape`, `/api/impact`, `/api/ngos/ratings`, `/api/solar/sites` | anyone |
| GET/POST | `/api/orders`, `/api/orders/{id}/cancel` | employee |
| POST | `/api/portfolio/preview`, `/api/portfolio/split`; GET `/api/impact?scope=mine` | employee |
| POST | `/api/ngos/register`, `/api/projects`, `/api/projects/{id}/tranches`; GET `/api/ngo/projects` | NGO |
| GET/POST | `/api/nominations`, `/api/nominations/{id}/vote` | employee |
| GET | `/api/admin/overview`, `/api/admin/settlements/{id}.csv` | committee |
| POST | `/api/admin/projects/{id}/approve\|reject\|impact\|solar`, `/api/admin/ngos/{id}/funders`, `/api/admin/profit-pool`, `/api/admin/charity-day`, `/api/admin/settle`, `/api/admin/nominations/{id}/status` | committee |

Requests identify the user with an `X-User: <id>` header (or `?as=<id>` in links).

## Layout

```
server.py          HTTP server (standard library) and static files
app/engine.py      matching engine, no I/O
app/rating.py      NGO rating from co-funding, SROI, risk pricing (no I/O)
app/solar.py       solar check: capacity added at a site vs. what the NGO reports (no I/O)
app/service.py     wallets, orders, causes, listings, settlement
app/api.py         routes
app/db.py          SQLite schema
app/seed.py        demo data
static/            front end (plain JavaScript, SVG charts)
solar/             solar panel detector: dataset, training, detection (needs ultralytics)
tests/             engine, rating, solar and service tests
tools/             import_impact.py, import_solar.py: measurements -> exchange
```
