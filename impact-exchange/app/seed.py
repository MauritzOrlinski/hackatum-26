"""Demo data.

The NGOs below are fictional and every price and impact figure is
illustrative. Real NGOs join through the NGO sign-up flow, and employees can
nominate real organisations on the nomination board.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .service import Service

EMPLOYEES = [
    ("anna", "Anna Becker", "Options EU"),
    ("ben", "Ben Okafor", "Technology"),
    ("chen", "Chen Li", "ETF"),
    ("dana", "Dana Novak", "Options EU"),
    ("elif", "Elif Yilmaz", "Futures"),
    ("felix", "Felix Hartmann", "Technology"),
    ("grace", "Grace Mensah", "Risk"),
    ("hugo", "Hugo Laurent", "Futures"),
    ("isha", "Isha Patel", "ETF"),
    ("jan", "Jan Weber", "Operations"),
    ("kofi", "Kofi Asante", "Options EU"),
    ("lena", "Lena Fischer", "People"),
]

# Co-funders are other institutions backing the same NGO: (name, kind, EUR per year, since).
# They drive the NGO rating (app/rating.py). All names are made up.
NGOS = [
    dict(key="BP", name="Bright Pages", country="Tanzania", founded=2011, budget=1_200_000,
         funders=[("Lakeside Publishing Foundation", "foundation", 150_000, 2016),
                  ("Northwind Logistics", "company", 60_000, 2019)],
         description="Builds and stocks school libraries with books in Kiswahili and English and trains teacher-librarians."),
    dict(key="CW", name="Clearwater Collective", country="Uganda", founded=2009, budget=2_500_000,
         funders=[("Alpenrose Re Foundation", "foundation", 350_000, 2012),
                  ("Kestrel Pumps AG", "company", 200_000, 2015),
                  ("Rhinewater Utilities", "company", 120_000, 2018),
                  ("Equator Health Pool", "public", 80_000, 2020)],
         description="Drills and repairs community boreholes, run by local water committees."),
    dict(key="SB", name="SunBridge Energy", country="Kenya", founded=2016, budget=1_800_000,
         funders=[("Solaris Components", "company", 400_000, 2017),
                  ("Greengrid Fund", "foundation", 250_000, 2019)],
         description="Connects rural households to community solar mini-grids."),
    dict(key="SBA", name="SafeBirth Alliance", country="Malawi", founded=2013, budget=900_000,
         funders=[("Mothers First Foundation", "foundation", 200_000, 2014),
                  ("Equator Health Pool", "public", 150_000, 2019),
                  ("Halcyon Medical", "company", 100_000, 2018)],
         description="Clean birth kits and midwife training for rural health centres."),
    dict(key="GL", name="GirlsLearn Trust", country="India", founded=2008, budget=3_000_000,
         funders=[("Lotus Learning Fund", "foundation", 500_000, 2010),
                  ("Saffron Tech", "company", 300_000, 2014),
                  ("Open Futures Foundation", "foundation", 200_000, 2017),
                  ("Northwind Logistics", "company", 100_000, 2021)],
         description="Scholarships and mentoring that keep girls in secondary school."),
    dict(key="GB", name="GreenBelt Restoration", country="Ethiopia", founded=2019, budget=600_000,
         funders=[("Terra Carbon Partners", "company", 300_000, 2021)],
         description="Restores degraded farmland with terraces, check dams and native trees."),
    dict(key="IFR", name="Isar Food Rescue", country="Germany", founded=2015, budget=300_000,
         funders=[("Isarmarkt GmbH", "company", 50_000, 2016),
                  ("Stadtgarten Stiftung", "foundation", 40_000, 2018)],
         description="Collects surplus food from Munich supermarkets and bakeries for shelters."),
    dict(key="FR", name="Feeder Roads Initiative", country="Uganda", founded=2020, budget=1_000_000,
         funders=[("Open Roads Fund", "foundation", 100_000, 2024)],
         description="Builds all-weather feeder roads that connect villages to markets and clinics."),
    dict(key="NW", name="NetWorks Uganda", country="Uganda", status="pending", founded=2022, budget=400_000,
         funders=[("Equator Health Pool", "public", 120_000, 2023),
                  ("Northwind Logistics", "company", 80_000, 2024)],
         description="Distributes long-lasting insecticidal bed nets with community health workers."),
    dict(key="RL", name="ReliefLine", country="Malawi", founded=2012, budget=1_500_000,
         funders=[("Rapid Relief Pool", "public", 300_000, 2014),
                  ("Alpenrose Re Foundation", "foundation", 200_000, 2016),
                  ("Kestrel Pumps AG", "company", 50_000, 2022)],
         description="Emergency shelter and clean water after floods and storms, delivered with local volunteers."),
]

# mu: committee's impact points per EUR 1,000 at the first tranche price.
# source: how the impact claim is backed (satellite-measured, NGO-reported, estimate).
# approach: "direct" help unless marked "systems" change (advocacy, policy, research).
# solar_kwp: capacity the NGO reports for a solar site; the committee can check it (solar.py).
PROJECTS = [
    dict(ngo="BP", symbol="BP.LIB", title="School libraries, Mwanza", category="Education", country="Tanzania",
         lat=-2.52, lon=32.90, unit="library", metric="children with daily book access", ipu=350,
         mu=70, source="reported", tranches=[(2400, 12), (2900, 20)],
         description="A stocked library corner per primary school plus a trained teacher-librarian."),
    dict(ngo="CW", symbol="CW.BH", title="Community boreholes, Lira", category="Water", country="Uganda",
         lat=2.25, lon=32.90, unit="borehole", metric="people with safe water", ipu=300,
         mu=85, source="satellite", tranches=[(6200, 10), (7400, 15)],
         description="New hand-pump boreholes. Settlement growth around past boreholes measured from Open Buildings."),
    dict(ngo="CW", symbol="CW.FIX", title="Borehole repairs, Lira", category="Water", country="Uganda",
         lat=2.28, lon=32.95, unit="repair", metric="people with water restored", ipu=250,
         mu=110, source="reported", tranches=[(900, 30)],
         description="Rehabilitates broken hand pumps; cheaper per person than drilling, shorter lifetime."),
    dict(ngo="CW", symbol="CW.POL", title="Maintenance budgets for water points, Lira", category="Water",
         country="Uganda", lat=2.25, lon=32.90, unit="month of advocacy", metric="people covered if adopted",
         ipu=2500, mu=75, source="estimate", approach="systems", tranches=[(4000, 12)],
         description="Works with the district council to put pump repairs into the yearly budget, "
                     "so working water no longer depends on donors."),
    dict(ngo="SB", symbol="SB.GRID", title="Solar mini-grid connections, Kitui", category="Energy", country="Kenya",
         lat=-1.37, lon=38.01, unit="household connection", metric="people with electricity", ipu=5,
         mu=95, source="reported", solar_kwp=60, tranches=[(160, 400), (210, 600)],
         description="Household connections to the 60 kWp community mini-grid SunBridge built in 2025."),
    dict(ngo="SBA", symbol="SBA.KIT", title="Safe births, Zomba", category="Health", country="Malawi",
         lat=-15.39, lon=35.32, unit="supported birth", metric="safer births", ipu=1,
         mu=120, source="reported", tranches=[(28, 1500)],
         description="Clean birth kit plus a trained midwife present at delivery."),
    dict(ngo="GL", symbol="GL.SCH", title="Girls' secondary scholarships, Bihar", category="Education", country="India",
         lat=25.60, lon=85.10, unit="girl-year", metric="girl-years of secondary school", ipu=1,
         mu=75, source="reported", tranches=[(310, 200)],
         description="Fees, uniform and mentoring for one girl for one school year."),
    dict(ngo="GL", symbol="GL.POL", title="Campaign for free secondary school for girls, Bihar", category="Education",
         country="India", lat=25.60, lon=85.10, unit="month of campaigning", metric="girls covered if adopted",
         ipu=4000, mu=70, source="reported", approach="systems", tranches=[(6000, 10)],
         description="Brings parents, head teachers and data to the state government to make secondary "
                     "school free for girls. The NGO has run two smaller district campaigns before."),
    dict(ngo="GB", symbol="GB.LAND", title="Farmland restoration, Oromia", category="Climate", country="Ethiopia",
         lat=7.55, lon=39.25, unit="hectare", metric="hectares restored", ipu=1,
         mu=90, source="estimate", tranches=[(850, 120)],
         description="Terracing and native trees on degraded hillsides. Ready for NDVI verification from Sentinel-2."),
    dict(ngo="IFR", symbol="IFR.MEAL", title="Food rescue for Munich shelters", category="Local", country="Germany",
         lat=48.14, lon=11.58, unit="meal", metric="meals delivered", ipu=1,
         mu=40, source="reported", tranches=[(1.10, 20000)],
         description="Volunteer drivers collect surplus food and deliver it to shelters the same evening."),
    dict(ngo="FR", symbol="FR.ROAD", title="Feeder roads, Gulu", category="Infrastructure", country="Uganda",
         lat=2.78, lon=32.30, unit="km of road", metric="people connected to markets", ipu=900,
         mu=100, source="estimate", tranches=[(14000, 8)],
         description="All-weather murram roads linking villages to the Gulu market."),
    dict(ngo="NW", symbol="NW.NET", title="Bed nets, Gulu", category="Health", country="Uganda",
         lat=2.77, lon=32.31, unit="bed net", metric="people protected from malaria", ipu=1.8,
         mu=160, source="reported", tranches=[(4.50, 4000)], status="pending",
         description="Long-lasting insecticidal nets, hung and checked by community health workers."),
    # An emergency appeal that has just come in. Approving it releases the emergency
    # reserves employees have been keeping in the book.
    dict(ngo="RL", symbol="RL.FLOOD", title="Flood response, Nsanje", category="Emergency", country="Malawi",
         lat=-16.92, lon=35.26, unit="family shelter kit", metric="people sheltered", ipu=5,
         mu=110, source="reported", tranches=[(120, 300)], status="pending",
         description="Tarpaulin, blankets, a water filter and soap for one family displaced by the floods."),
]

ORDERS = [
    ("anna", dict(kind="category", category="Water", amount=700)),
    ("ben", dict(kind="direct", symbol="BP.LIB", amount=900)),
    ("chen", dict(kind="direct", symbol="SB.GRID", amount=700)),
    ("dana", dict(kind="category", category="Energy", amount=500, max_impact_price=10)),
    ("elif", dict(kind="direct", symbol="SBA.KIT", amount=600)),
    ("felix", dict(kind="category", category="Education", amount=800)),
    ("grace", dict(split={"Education": 500, "Water": 500, "Health": 500, "Emergency": 300})),
    ("ben", dict(kind="category", category="Emergency", amount=400)),
    ("hugo", dict(kind="direct", symbol="FR.ROAD", amount=1000)),
    ("isha", dict(kind="direct", symbol="GL.SCH", amount=620, anonymous=True)),
    ("jan", dict(kind="category", category="Health", amount=500, max_impact_price=8)),
    ("kofi", dict(kind="category", category="Climate", amount=400, min_evidence="satellite")),
    # Waits too: SunBridge reports its mini-grid, nobody has measured it yet.
    ("kofi", dict(kind="category", category="Energy", amount=500, min_evidence="satellite")),
    ("lena", dict(kind="direct", symbol="IFR.MEAL", amount=300)),
    ("lena", dict(kind="category", category="Emergency", amount=200)),
    ("hugo", dict(kind="category", category="Emergency", amount=300)),
    ("anna", dict(kind="direct", symbol="CW.BH", amount=500)),
    ("chen", dict(kind="category", category="Infrastructure", amount=400)),
    # Waits: Feeder Roads has one co-funder (CCC), so FR.ROAD costs EUR 13.33 per point after risk.
    ("isha", dict(kind="category", category="Infrastructure", amount=500, max_impact_price=12)),
    ("chen", dict(kind="category", category="Water", amount=600, approach="systems")),
    ("lena", dict(kind="category", category="Education", amount=400, approach="systems")),
    ("dana", dict(kind="direct", symbol="CW.BH", amount=800)),
]

NOMINATIONS = [
    ("chen", dict(ngo_name="Room to Read", website="https://www.roomtoread.org", category="Education",
                  reason="Our firm-wide literacy partner. If they list library projects here we can point "
                         "charity-day PnL straight at them."),
     ["anna", "ben", "felix", "isha", "kofi", "grace"]),
    ("lena", dict(ngo_name="Münchner Tafel", website="https://www.muenchner-tafel.de", category="Local",
                  reason="Munich food bank; several of us volunteer there on weekends."),
     ["jan", "anna", "hugo"]),
    ("felix", dict(ngo_name="Ingenieure ohne Grenzen", website="https://www.ingenieure-ohne-grenzen.org",
                   category="Water", reason="Engineers building water and energy infrastructure; "
                                            "they could bring satellite-checkable projects."),
     ["ben", "grace"]),
]


def seed(svc: Service) -> None:
    db = svc.db
    clock = [datetime.now(timezone.utc) - timedelta(hours=26)]
    svc.clock = lambda: clock[0]

    def tick(minutes: float) -> None:
        clock[0] += timedelta(minutes=minutes)

    with db.tx():
        ngo_ids = {}
        for n in NGOS:
            ngo_ids[n["key"]] = db.run(
                """INSERT INTO ngos (name, country, website, description, status, founded, annual_budget_cents,
                       created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (n["name"], n["country"], f"https://example.org/{n['key'].lower()}", n["description"],
                 n.get("status", "approved"), n["founded"], n["budget"] * 100, svc.now()),
            )
            for name, kind, annual, since in n["funders"]:
                db.run(
                    """INSERT INTO funders (ngo_id, name, kind, annual_cents, since, created_at)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (ngo_ids[n["key"]], name, kind, annual * 100, since, svc.now()),
                )
        admin_id = db.run("INSERT INTO users (handle, name, role) VALUES ('committee', 'Charity Committee', 'admin')")
        users = {}
        for handle, name, desk in EMPLOYEES:
            users[handle] = db.run(
                "INSERT INTO users (handle, name, role, desk) VALUES (?, ?, 'employee', ?)", (handle, name, desk)
            )
        for n in NGOS:
            db.run(
                "INSERT INTO users (handle, name, role, ngo_id) VALUES (?, ?, 'ngo', ?)",
                (f"ngo.{n['key'].lower()}", n["name"], ngo_ids[n["key"]]),
            )
        for p in PROJECTS:
            listed = p.get("status", "listed") == "listed"
            score = round(p["mu"] * p["tranches"][0][0] / 1000.0, 4)
            project_id = db.run(
                """INSERT INTO projects (ngo_id, symbol, title, description, category, country, lat, lon,
                       unit_name, impact_metric, impact_per_unit, impact_score_per_unit, proposed_score_per_unit,
                       impact_source, approach, solar_kwp, status, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (ngo_ids[p["ngo"]], p["symbol"], p["title"], p["description"], p["category"], p["country"],
                 p["lat"], p["lon"], p["unit"], p["metric"], p["ipu"], score if listed else None, score,
                 p["source"], p.get("approach", "direct"), p.get("solar_kwp"), "listed" if listed else "pending",
                 svc.now()),
            )
            for price, quantity in p["tranches"]:
                cents = int(round(price * 100))
                total = int(round(cents * quantity))
                db.run(
                    """INSERT INTO asks (project_id, unit_price_cents, quantity, total_cents, remaining_cents,
                           status, seq, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (project_id, cents, quantity, total, total, "open" if listed else "pending",
                     db.next_seq() if listed else 0, svc.now()),
                )

    tick(20)
    svc.distribute_profit_pool(admin_id, memo="2026 profit share")  # EUR 10,000 each (PER_EMPLOYEE_EUR)

    for handle, order in ORDERS:
        tick(41)
        order = dict(order)
        if "split" in order:
            svc.split_by_cause(users[handle], "profit_share", order["split"])
        else:
            svc.place_order(users[handle], source="profit_share", **order)

    for handle, data, voters in NOMINATIONS:
        tick(13)
        result = svc.nominate(users[handle], data)
        for voter in voters:
            svc.vote(users[voter], result["id"])

    svc.clock = lambda: datetime.now(timezone.utc)
