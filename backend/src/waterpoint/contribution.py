"""Did the districts an NGO worked in improve, and how much of that is its own?

The unit is an engagement: one organisation in one district, from the year of its first
located activity there. For each engagement:

  outcome     the change in the district's night lights (background removed, see
              heatmap.light_change) from the YEARS_BEFORE years before the start to the
              YEARS_AFTER years from it
  comparison  the same change, over the same years, in the districts of the same country
              where no organisation has a located activity. The engagement "improved" if its
              district did better than IMPROVED_QUANTILE of them, "worsened" if it did worse
              than the same share at the bottom, and showed "no effect" in between. By
              construction a district without any NGO improves BASE_RATE of the time.
  ownership   the organisation's share of the district: its budget there over the budgets of
              all organisations recorded there, or its share of the activities where a budget
              is missing. More organisations in a district leave each a smaller share. An
              activity's budget is split evenly over its districts and implementers.

Per organisation these add up to the districts that improved, showed no effect or worsened,
the money invested, the improvements it owns (the sum of its shares in improved districts),
and a verdict: is its share of improved districts higher than BASE_RATE by more than chance
(one-sided binomial test)?

Where an organisation's place of work is known precisely, the same question is asked at the
place itself (sites, see `pipeline add-ngo-sites`): the change in night lights within 1 km of
it, minus the same change in the ring 2 to 5 km around it. There are no analysed places
without an NGO to compare with, so sites are compared with each other: a site "improved" if
that difference is among the best fifth of all analysed sites, "worsened" if among the worst
fifth. That keeps the chance rate at BASE_RATE, so a site counts like a district in the
scores (PLACES), but it is a ranking among NGO sites, not a comparison with doing nothing.
(Testing each site on its own, by the year-to-year variation, called 2 in 5 sites clearly
better or worse: towns and their outskirts drift apart whoever works there.)

What this cannot do: organisations choose where they work, so a district that improved may
have improved without them; a budget share divides credit, it does not show cause; night
lights respond weakly to water or health work; and a project in one village is judged by
its whole district. The verdict is "consistent with a contribution", never proof of one.

Run with: uv run pipeline compute-contribution   (fills ngo_engagement and ngo_contribution)
"""

from statistics import mean, median

from scipy.stats import binomtest

from waterpoint import heatmap, impact

YEARS_BEFORE = 3
YEARS_AFTER = 5
MIN_YEARS = 2  # years of night lights needed on each side of the start
IMPROVED_QUANTILE = 0.8
BASE_RATE = 1 - IMPROVED_QUANTILE  # how often a district without an NGO counts as improved
MIN_COMPARISON = 10  # comparison districts a country needs; with fewer, all of Africa's are used
MIN_ENGAGEMENTS = 5  # measured districts below which an organisation gets no verdict
ENOUGH_ENGAGEMENTS = 10  # from here on, no difference means "no evidence" rather than "inconclusive"
ALPHA = 0.05

IMPROVED, NO_EFFECT, WORSENED = "improved", "no effect", "worsened"
MIN_MONTHS = 6  # months of night lights a year needs at a site to count
SAME_PLACE_DEG = 0.02  # about 2 km, the width of a site
# How districts and sites add up to the places an organisation is judged by, as SQL over
# ngo_contribution: every measured district and every analysed site.
PLACES = "measured + sites AS measured, improved + sites_improved AS improved"

# One row per organisation and district: the first year, the number of activities and the
# budget. Sources: the NGO activity dataset (points, placed in a district here) and the
# located interventions (already placed; coordinates shared by 25 or more activities are a
# capital or a centroid, not a place of work).
ENGAGEMENTS = """
WITH located AS (
    SELECT a.source || ':' || a.activity_id AS activity, a.organisation_id, r.id AS region_id,
           year(a.start_date) AS start_year, a.budget_usd
    FROM ngo_activity a JOIN region r ON r.level = 2 AND ST_Contains(r.geom, ST_Point(a.lon, a.lat))
    UNION ALL
    SELECT l.source || ':' || l.source_id, coalesce(io.organisation_id, l.organisation_id), l.region_id,
           year(l.start_date), l.budget_usd
    FROM intervention l LEFT JOIN intervention_org io
      ON io.source = l.source AND io.source_id = l.source_id AND io.role = 'implementing'
    WHERE l.region_id IS NOT NULL
      AND coalesce(TRY_CAST(json_extract(l.meta, '$.coordinate_shared_by') AS INTEGER), 1) < 25
), places AS (  -- an activity once per organisation and district
    SELECT activity, organisation_id, region_id, min(start_year) AS start_year, max(budget_usd) AS budget_usd
    FROM located WHERE organisation_id IS NOT NULL GROUP BY ALL
), split AS (
    SELECT *, budget_usd / count(*) OVER (PARTITION BY activity) AS budget_here FROM places
)
SELECT organisation_id, region_id, min(start_year), count(*), sum(budget_here),
       count(*) FILTER (WHERE budget_here IS NULL)
FROM split GROUP BY ALL
"""


def window_change(series: dict[int, float], start_year: int) -> float | None:
    """Change in a district's night lights from the years before `start_year` to the years
    from it; None when either side has fewer than MIN_YEARS years."""
    before = [series[y] for y in range(start_year - YEARS_BEFORE, start_year) if y in series]
    after = [series[y] for y in range(start_year, start_year + YEARS_AFTER) if y in series]
    if len(before) < MIN_YEARS or len(after) < MIN_YEARS:
        return None
    return heatmap.light_change(mean(before), mean(after))


def classify(change: float, comparison: list[float]) -> str:
    """Where a change lies among the changes of the comparison districts (sorted)."""
    low = comparison[round((1 - IMPROVED_QUANTILE) * (len(comparison) - 1))]
    high = comparison[round(IMPROVED_QUANTILE * (len(comparison) - 1))]
    return IMPROVED if change > high else WORSENED if change < low else NO_EFFECT


def shares(district: list[dict]) -> None:
    """Give each engagement of one district its `share` and `share_method`: by budget when
    every organisation there reports one, otherwise by number of activities."""
    by_budget = all(e["without_budget"] == 0 for e in district) and sum(e["budget_usd"] for e in district) > 0
    key = "budget_usd" if by_budget else "activities"
    total = sum(e[key] for e in district)
    for e in district:
        e["share"] = e[key] / total
        e["share_method"] = "budget" if by_budget else "activities"
        e["other_orgs"] = len(district) - 1


def verdict(measured: int, improved: int) -> tuple[float | None, str]:
    """(p-value, verdict) for `improved` of `measured` districts against BASE_RATE."""
    if measured < MIN_ENGAGEMENTS:
        return None, impact.INCONCLUSIVE
    p = binomtest(improved, measured, BASE_RATE, alternative="greater").pvalue
    if p < ALPHA:
        return p, impact.FOUND
    return p, impact.NONE if measured >= ENOUGH_ENGAGEMENTS else impact.INCONCLUSIVE


def site_results(con) -> list[dict]:
    """Every NGO site with night lights on both sides of its start: the change at the site
    minus the change in its ring, and where that lies among all sites."""
    rows = con.execute(
        """SELECT parent_point_id, json_extract_string(meta, '$.organisation_id'), name, year(install_date),
                  CAST(meta->>'$.lat' AS DOUBLE), CAST(meta->>'$.lon' AS DOUBLE)
           FROM aoi WHERE kind = 'site' AND json_extract_string(meta, '$.sector') = 'ngo'
           ORDER BY parent_point_id"""
    ).fetchall()
    # Places of one organisation closer than a site is wide are one place: only the first
    # (its largest budget, by the order of the ids) is judged.
    sites, kept = [], {}
    for point, org, name, start_year, lat, lon in rows:
        near = kept.setdefault(org, [])
        if all(abs(lat - a) > SAME_PLACE_DEG or abs(lon - b) > SAME_PLACE_DEG for a, b in near):
            near.append((lat, lon))
            sites.append((point, org, name, start_year))
    ids = [f"{point}-{kind}" for point, *_ in sites for kind in ("site", "control")]
    lights = impact._yearly(con, ids, "ntl", MIN_MONTHS) if ids else {}
    out = []
    for point, org, name, start_year in sites:
        at_site = window_change(lights.get(f"{point}-site", {}), start_year)
        around = window_change(lights.get(f"{point}-control", {}), start_year)
        if at_site is not None and around is not None:
            out.append({"point_id": point, "organisation_id": org, "name": name, "start_year": start_year,
                        "change": at_site - around})  # fmt: skip
    everyone = sorted(site["change"] for site in out)
    for site in out:
        site["result"] = classify(site["change"], everyone)
    return out


def summarise(engagements: list[dict], sites: list[dict] = ()) -> dict:
    """One organisation's engagements and sites added up. The verdict is on the districts."""
    measured = [e for e in engagements if e["result"]]
    count = {r: sum(e["result"] == r for e in measured) for r in (IMPROVED, NO_EFFECT, WORSENED)}
    p, found = verdict(len(measured), count[IMPROVED])
    budgets = [e["budget_usd"] for e in engagements if e["budget_usd"]]
    return {
        "districts": len(engagements),
        "measured": len(measured),
        "improved": count[IMPROVED],
        "no_effect": count[NO_EFFECT],
        "worsened": count[WORSENED],
        "budget_usd": sum(budgets) if budgets else None,
        # the improvements it owns: a district it has to itself counts 1, a tenth of one 0.1
        "owned_improved": sum(e["share"] for e in measured if e["result"] == IMPROVED),
        "owned_measured": sum(e["share"] for e in measured),
        "median_other_orgs": median(e["other_orgs"] for e in engagements),
        "p_value": p,
        "verdict": found,
        "sites": len(sites),
        "sites_improved": sum(s["result"] == IMPROVED for s in sites),
        "sites_worsened": sum(s["result"] == WORSENED for s in sites),
    }


def engagements(con) -> list[dict]:
    """Every organisation-district engagement with its share and, where the night lights
    cover the years around its start, its result."""
    keys = ("organisation_id", "region_id", "start_year", "activities", "budget_usd", "without_budget")
    rows = [dict(zip(keys, r, strict=True)) for r in con.execute(ENGAGEMENTS).fetchall()]
    by_region: dict[str, list[dict]] = {}
    for e in rows:
        by_region.setdefault(e["region_id"], []).append(e)
    for district in by_region.values():
        shares(district)

    lights = heatmap.remove_background(impact._district_series(con, "ntl_mean"))
    country = dict(con.execute("SELECT id, country FROM region WHERE level = 2").fetchall())
    untouched = [r for r in lights if r not in by_region]

    comparisons: dict[tuple[int, str | None], list[float] | None] = {}

    def comparison(year: int, where: str | None) -> list[float] | None:
        """Sorted changes around `year` of the districts without any organisation, in one
        country or (where=None) all of Africa."""
        if (year, where) not in comparisons:
            changes = [
                c
                for r in untouched
                if where in (None, country.get(r)) and (c := window_change(lights[r], year)) is not None
            ]
            comparisons[(year, where)] = sorted(changes) if len(changes) >= MIN_COMPARISON else None
        return comparisons[(year, where)]

    for e in rows:
        e["change"] = e["result"] = None
        year = e["start_year"]
        if year is None or e["region_id"] not in lights:
            continue
        change = window_change(lights[e["region_id"]], year)
        against = comparison(year, country.get(e["region_id"])) or comparison(year, None)
        if change is not None and against:
            e["change"], e["result"] = change, classify(change, against)
    return rows


def compute(con, echo=print) -> None:
    """Fill ngo_engagement, ngo_site and ngo_contribution from scratch."""
    rows = engagements(con)
    sites = site_results(con)
    con.execute("DELETE FROM ngo_engagement; DELETE FROM ngo_contribution; DELETE FROM ngo_site")
    if not rows:
        echo("no located activities")
        return
    by_org: dict[str, list[dict]] = {}
    for e in rows:
        by_org.setdefault(e["organisation_id"], []).append(e)
    sites_of: dict[str, list[dict]] = {}
    for site in sites:
        sites_of.setdefault(site["organisation_id"], []).append(site)
    summaries = {org: summarise(own, sites_of.get(org, [])) for org, own in by_org.items()}

    columns = ("organisation_id", "region_id", "start_year", "activities", "budget_usd", "share",
               "share_method", "other_orgs", "change", "result")  # fmt: skip
    con.executemany(
        f"INSERT INTO ngo_engagement ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})",
        [[e[c] for c in columns] for e in rows],
    )
    first = next(iter(summaries.values()))
    con.executemany(
        f"INSERT INTO ngo_contribution (organisation_id, {', '.join(first)}) VALUES ({', '.join('?' * (len(first) + 1))})",
        [[org, *s.values()] for org, s in summaries.items()],
    )
    if sites:
        con.executemany(
            f"INSERT INTO ngo_site ({', '.join(sites[0])}) VALUES ({', '.join('?' * len(sites[0]))})",
            [list(site.values()) for site in sites if site["organisation_id"] in by_org],
        )
        echo(f"{len(sites)} sites of {len(sites_of)} organisations: "
             + ", ".join(f"{sum(s['result'] == r for s in sites)} {r}" for r in (IMPROVED, NO_EFFECT, WORSENED)))  # fmt: skip
    measured = [e for e in rows if e["result"]]
    echo(f"{len(rows)} engagements of {len(by_org)} organisations, {len(measured)} measured")
    echo(f"improved: {sum(e['result'] == IMPROVED for e in measured) / max(1, len(measured)):.0%} of them "
         f"(a district without any organisation: {BASE_RATE:.0%})")  # fmt: skip
    for kind in (impact.FOUND, impact.NONE, impact.INCONCLUSIVE):
        echo(f"  {kind}: {sum(s['verdict'] == kind for s in summaries.values())} organisations")


MAX_LISTED = 50


def of_organisation(con, org_id: str) -> dict | None:
    """The stored summary of one organisation and its engagements, largest share of budget
    first; None when it has no located activity."""
    summary = con.execute("SELECT * FROM ngo_contribution WHERE organisation_id = ?", [org_id]).fetchone()
    if summary is None:
        return None
    names = [d[0] for d in con.description]
    listed = con.execute(
        """SELECT r.name, r.country, e.start_year, e.activities, e.budget_usd, e.share, e.share_method,
                  e.other_orgs, e.result
           FROM ngo_engagement e JOIN region r ON r.id = e.region_id
           WHERE e.organisation_id = ? ORDER BY e.budget_usd DESC NULLS LAST, e.activities DESC, r.name LIMIT ?""",
        [org_id, MAX_LISTED],
    ).fetchall()
    keys = ("district", "country", "start_year", "activities", "budget_usd", "share", "share_method",
            "other_orgs", "result")  # fmt: skip
    site_keys = ("point_id", "name", "start_year", "change", "result")
    sites = con.execute(
        f"SELECT {', '.join(site_keys)} FROM ngo_site WHERE organisation_id = ? ORDER BY start_year, name",
        [org_id],
    ).fetchall()
    return {
        **dict(zip(names[1:], summary[1:], strict=True)),
        "site_results": [dict(zip(site_keys, row, strict=True)) for row in sites],
        "base_rate": round(BASE_RATE, 2),
        "engagements": [dict(zip(keys, row, strict=True)) for row in listed],
    }
