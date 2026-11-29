"""Organisation profiles: what an organisation does and what the data says about it.

Four kinds of numbers, kept apart on purpose:

  output    counted in a registry (water points, project area). Reported
            by the organisation or a third party; not an effect.
  site      for a site with a comparison ring: the site-minus-ring difference
            after the start, minus the same difference before it
            (difference in differences over calendar years).
  peers     for water points: the share that had water at the last visit,
            compared with other organisations' points in the same district
            that were as old when visited.
  district  for districts where the organisation has located activities: the
            district's change around the organisation's first start there,
            minus the average change of all districts in the country over the
            same years. The organisation's part of it follows the sharing
            rule of the view `region_sector_org`.

Every site, peer and district estimate carries a verdict instead of a score:
"evidence found" (the 95 % interval lies on the beneficial side of zero),
"no evidence" (the estimate itself is not on the beneficial side) or
"inconclusive" (beneficial, but the interval includes zero, or too little data).

None of this is causal proof. Sites are not randomly placed, rings can be
affected by the project (leakage), and district changes have many causes.
"""

import json
import math
import re
from statistics import mean, stdev

from waterpoint import config

REPORTED = "reported"
FOUND = "evidence found"
INCONCLUSIVE = "inconclusive"
NONE = "no evidence"

MIN_YEARS = 3  # calendar years needed before and after a start for a site estimate
MIN_UNITS = 3  # sites or districts needed for an interval across them
PEOPLE_PER_POINT = 500  # Sphere standard: at most 500 people per hand pump
MAX_PROJECTS = 200
MIN_POINTS = 5  # water points an organisation and its peers each need in a district to be compared
AGE_BANDS = (2, 5, 10, 20)  # upper ends, in years since installation at the visit; older is its own band
MAX_SITES = 40

# sector -> site indicators: (indicator, label, unit, factor, higher_is_better, months needed per year)
SITE_METRICS = {
    "forest": [
        ("forest_loss_pct", "Forest loss per year", "% of year-2000 forest", 1, False, 1),
        ("dw_trees", "Tree cover", "% of the area", 100, True, 1),
    ],
    "energy": [("ntl", "Night lights", "nW/cm²/sr", 1, True, 6)],
}

# sector -> district indicator: (indicator, label, unit, factor, higher_is_better, note)
DISTRICT_METRICS = {
    "forest": ("forest_loss_rate", "Forest loss per year", "% of year-2000 forest", 1, False, None),
    "energy": ("ntl_mean", "Night lights", "nW/cm²/sr", 1, True, None),
}
YEARS_BEFORE = 3
YEARS_AFTER = 5
MIN_FOREST_HA = 100  # districts with less year-2000 forest give meaningless loss rates

# two-sided 95 % critical values of Student's t
_T95 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262,
        10: 2.228, 12: 2.179, 15: 2.131, 20: 2.086, 30: 2.042, 60: 2.000}  # fmt: skip


def t95(df: float) -> float:
    if df > 120:
        return 1.96
    return _T95[max(k for k in _T95 if k <= max(df, 1))]


def mean_interval(values: list[float]) -> tuple[float, float | None, float | None]:
    """Mean with a 95 % interval; no interval below MIN_UNITS values."""
    m = mean(values)
    if len(values) < MIN_UNITS:
        return m, None, None
    half = t95(len(values) - 1) * stdev(values) / math.sqrt(len(values))
    return m, m - half, m + half


def change_interval(before: list[float], after: list[float]) -> tuple[float, float | None, float | None]:
    """mean(after) - mean(before) with a 95 % interval (Welch)."""
    effect = mean(after) - mean(before)
    if min(len(before), len(after)) < MIN_YEARS:
        return effect, None, None
    va, vb = stdev(after) ** 2 / len(after), stdev(before) ** 2 / len(before)
    if va + vb == 0:
        return effect, effect, effect
    df = (va + vb) ** 2 / (va**2 / (len(after) - 1) + vb**2 / (len(before) - 1))
    half = t95(df) * math.sqrt(va + vb)
    return effect, effect - half, effect + half


def verdict(effect: float, low: float | None, high: float | None, higher_is_better: bool) -> str:
    sign = 1 if higher_is_better else -1
    if effect * sign <= 0:
        return NONE
    if low is None or high is None:
        return INCONCLUSIVE
    return FOUND if min(low * sign, high * sign) > 0 else INCONCLUSIVE


def weighted_mean_interval(
    values: list[float], weights: list[float]
) -> tuple[float, float | None, float | None]:
    """Weighted mean with a 95 % interval from the variation between the values."""
    total = sum(weights)
    w = [x / total for x in weights]
    m = sum(wi * v for wi, v in zip(w, values, strict=True))
    n = len(values)
    if n < MIN_UNITS:
        return m, None, None
    variance = n / (n - 1) * sum(wi**2 * (v - m) ** 2 for wi, v in zip(w, values, strict=True))
    half = t95(n - 1) * math.sqrt(variance)
    return m, m - half, m + half


def peer_difference(mine: dict, everyone: dict) -> tuple[float, int] | None:
    """One district: an organisation's working share minus what its peers' rates predict.

    `mine` and `everyone` map an age band to (points, working points); `everyone`
    includes the organisation's own. Bands without enough peers are left out.
    Returns the difference in percentage points and the number of points compared.
    """
    points = working = expected = 0.0
    for band, (n, ok) in mine.items():
        peers_n = everyone[band][0] - n
        if peers_n < MIN_POINTS:
            continue
        points += n
        working += ok
        expected += n * (everyone[band][1] - ok) / peers_n
    if points < MIN_POINTS:
        return None
    return 100 * (working - expected) / points, int(points)


def site_effect(site: dict[int, float], control: dict[int, float], start_year: int) -> dict | None:
    """Difference in differences for one site. The start year itself counts as neither."""
    diffs = {y: site[y] - control[y] for y in site if y in control}
    before = [d for y, d in diffs.items() if y < start_year]
    after = [d for y, d in diffs.items() if y > start_year]
    if not before or not after:
        return None
    effect, low, high = change_interval(before, after)
    return {"value": effect, "low": low, "high": high, "years_before": len(before), "years_after": len(after)}


def window_change(series: dict[int, float], start_year: int) -> tuple[float, int] | None:
    """Mean of the years from the start on minus the mean of the years before it."""
    before = [series[y] for y in range(start_year - YEARS_BEFORE, start_year) if y in series]
    after = [series[y] for y in range(start_year, start_year + YEARS_AFTER) if y in series]
    if len(before) < 2 or len(after) < 2:
        return None
    return mean(after) - mean(before), len(after)


# --- database access ---------------------------------------------------------

_cache: dict = {}  # (database mtime, key) -> value


def _cached(key, build):
    version = config.DB_PATH.stat().st_mtime
    if (version, key) not in _cache:
        for old in [k for k in _cache if k[0] != version]:
            del _cache[old]
        _cache[(version, key)] = build()
    return _cache[(version, key)]


def _district_series(con, indicator: str) -> dict[str, dict[int, float]]:
    """region id -> {year: value} for one district indicator."""

    def build():
        if indicator == "forest_loss_rate":
            sql = f"""SELECT l.region_id, year(l.period_start), 100 * l.value / f.value
                      FROM region_indicator l JOIN region_indicator f
                        ON f.region_id = l.region_id AND f.indicator = 'forest_2000_ha'
                      WHERE l.indicator = 'forest_loss_ha' AND f.value >= {MIN_FOREST_HA}"""
            rows = con.execute(sql).fetchall()
        else:
            rows = con.execute(
                """SELECT region_id, year(period_start), value FROM region_indicator
                   WHERE indicator = ? AND value IS NOT NULL""",
                [indicator],
            ).fetchall()
        out: dict[str, dict[int, float]] = {}
        for region_id, year, value in rows:
            if value is not None:
                out.setdefault(region_id, {})[year] = value
        return out

    return _cached(("district", indicator), build)


def _district_info(con) -> dict[str, dict]:
    def build():
        rows = con.execute(
            """SELECT r.id, r.country, r.name, f.value FROM region r
               LEFT JOIN region_indicator f ON f.region_id = r.id AND f.indicator = 'forest_2000_ha'
               WHERE r.level = 2"""
        ).fetchall()
        return {r[0]: {"country": r[1], "name": r[2], "forest_2000_ha": r[3]} for r in rows}

    return _cached("districts", build)


def list_organisations(con) -> list[dict]:
    """Every organisation with the size of what is known about it. Cached per database version."""

    def build():
        rows = con.execute(
            """WITH acts AS (
                   SELECT organisation_id, source, source_id FROM intervention_org
                   UNION
                   SELECT organisation_id, source, source_id FROM intervention
                   WHERE organisation_id IS NOT NULL AND source <> 'wpdx'
               ),
               a AS (
                   SELECT a.organisation_id, count(DISTINCT a.source || '|' || a.source_id) AS n,
                          list(DISTINCT i.sector) AS sectors, list(DISTINCT i.country) AS countries
                   FROM acts a JOIN intervention i ON i.source = a.source AND i.source_id = a.source_id
                   GROUP BY 1
               ),
               w AS (
                   SELECT organisation_id, count(*) AS n, list(DISTINCT country) AS countries
                   FROM intervention WHERE source = 'wpdx' GROUP BY 1
               ),
               s AS (
                   SELECT organisation_id, count(*) AS n FROM intervention
                   WHERE source <> 'wpdx' AND id IN (SELECT parent_point_id FROM aoi) GROUP BY 1
               )
               SELECT o.id, o.name, o.org_type, coalesce(a.n, 0), coalesce(w.n, 0), coalesce(s.n, 0),
                      a.sectors, a.countries, w.countries
               FROM organisation o
               LEFT JOIN a ON a.organisation_id = o.id
               LEFT JOIN w ON w.organisation_id = o.id
               LEFT JOIN s ON s.organisation_id = o.id
               WHERE coalesce(a.n, 0) + coalesce(w.n, 0) > 0"""
        ).fetchall()
        orgs = [
            {
                "id": r[0],
                "name": r[1],
                "org_type": r[2],
                "activities": r[3],
                "water_points": r[4],
                "measured_sites": r[5],
                "sectors": sorted(set(r[6] or []) | ({"water"} if r[4] else set())),
                "countries": sorted(set(r[7] or []) | set(r[8] or [])),
            }
            for r in rows
        ]
        orgs.sort(key=lambda o: (-(o["activities"] + o["water_points"]), o["name"].lower()))
        return orgs

    return _cached("organisations", build)


def _projects(con, org_id: str) -> list[dict]:
    rows = con.execute(
        """WITH mine AS (
               SELECT source, source_id, string_agg(DISTINCT role, ', ' ORDER BY role) AS roles FROM (
                   SELECT source, source_id, role FROM intervention_org WHERE organisation_id = ?
                   UNION
                   SELECT source, source_id, coalesce(org_role, 'named') FROM intervention
                   WHERE organisation_id = ? AND source <> 'wpdx'
               ) GROUP BY ALL
           )
           SELECT i.source, i.source_id, any_value(i.title), list(DISTINCT i.sector ORDER BY i.sector),
                  list(DISTINCT i.country ORDER BY i.country), min(i.start_date), max(i.end_date),
                  sum(i.budget_usd), count(DISTINCT i.region_id), m.roles,
                  min(i.id) FILTER (WHERE i.id IN (SELECT parent_point_id FROM aoi)),
                  any_value(json_extract_string(i.meta, '$.source_url')),
                  any_value(json_extract_string(i.meta, '$.location_note')),
                  any_value(json_extract_string(i.meta, '$.date_note')),
                  any_value(json_extract_string(i.meta, '$.evidence_kind'))
           FROM intervention i JOIN mine m ON m.source = i.source AND m.source_id = i.source_id
           GROUP BY i.source, i.source_id, m.roles
           ORDER BY sum(i.budget_usd) DESC NULLS LAST, min(i.start_date) DESC NULLS LAST""",
        [org_id, org_id],
    ).fetchall()
    keys = ("source", "source_id", "title", "sectors", "countries", "start_date", "end_date",
            "budget_usd", "districts", "roles", "measured_site_id",
            "source_url", "location_note", "date_note", "evidence_kind")  # fmt: skip
    return [dict(zip(keys, r, strict=True)) for r in rows]


def _output_estimates(con, org_id: str) -> tuple[list[dict], dict | None]:
    """Counted outputs from the site registries, and the water point summary."""
    out = []
    wp = con.execute(
        f"""SELECT count(*), count(*) FILTER (WHERE w.status_id = 'Yes'),
                   count(*) FILTER (WHERE w.status_id = 'No'),
                   count(*) FILTER (WHERE i.org_role = 'installer'),
                   sum(least(w.local_population, {PEOPLE_PER_POINT})) FILTER (WHERE w.status_id = 'Yes'),
                   median(year(w.report_date)), min(year(i.start_date)), max(year(i.start_date))
            FROM intervention i JOIN water_point w ON w.wpdx_id = i.source_id
            WHERE i.source = 'wpdx' AND i.organisation_id = ?""",
        [org_id],
    ).fetchone()
    water = None
    if wp[0]:
        total, working, broken, as_installer, people, report_year, first, last = wp
        role = (
            "named as the installer"
            if as_installer == total
            else "named as the reporting organisation, which is not always the builder"
            if as_installer == 0
            else f"named as installer for {as_installer:,}, as reporting organisation for the rest"
        )
        water = {
            "total": total,
            "working": working,
            "not_working": broken,
            "unknown": total - working - broken,
            "as_installer": as_installer,
            "median_report_year": int(report_year) if report_year else None,
            "first_install_year": first,
            "last_install_year": last,
        }
        checked = f"Status as of the last recorded visit (median year {water['median_report_year']})."
        out.append(
            _output("water", "Water points in the registry", total, "", f"WPDx; the organisation is {role}.")
        )
        if working + broken:
            out.append(
                _output("water", "Had water at the last visit", 100 * working / (working + broken), "%",
                        f"{working:,} of {working + broken:,} points with a known status. {checked}")
            )  # fmt: skip
        if people:
            out.append(
                _output("water", "People the working points can serve, at most", people, "people",
                        f"{PEOPLE_PER_POINT} per working point (the Sphere standard for a hand pump), or the number "
                        "living within 1 km where that is lower. An upper bound: points close together count the "
                        "same people twice.")
            )  # fmt: skip

    forest = con.execute(
        """SELECT count(*), sum(a.area_km2) FROM intervention i
           LEFT JOIN intervention_area a ON a.intervention_id = i.id
           WHERE i.source IN ('karnik2024', 'berkeley-vrod') AND i.organisation_id = ?""",
        [org_id],
    ).fetchone()
    if forest[0]:
        out.append(_output("forest", "Forest carbon projects", forest[0], "", "Listed in offset registries."))
        if forest[1]:
            out.append(
                _output("forest", "Project area", forest[1], "km²", "From the published project boundaries.")
            )

    energy = con.execute(
        """SELECT count(*), sum(TRY_CAST(json_extract(meta, '$.capacity_kw') AS DOUBLE))
           FROM intervention WHERE source = 'wri-eae' AND organisation_id = ?""",
        [org_id],
    ).fetchone()
    if energy[0]:
        out.append(
            _output(
                "energy", "Mini-grids and small power plants", energy[0], "", "WRI Energy Access Explorer."
            )
        )
        if energy[1]:
            out.append(
                _output("energy", "Installed capacity", energy[1], "kW", "Where the registry gives one.")
            )
    return out, water


def _output(sector, metric, value, unit, basis) -> dict:
    return {"sector": sector, "level": "output", "metric": metric, "value": value, "unit": unit,
            "low": None, "high": None, "evidence": REPORTED, "basis": basis}  # fmt: skip


def _water_status_counts(con) -> tuple[dict, dict]:
    """Water points with a known status and age, counted by district and age band.

    Returns (per organisation, everyone): organisation id -> district -> band -> (points, working),
    and district -> band -> (points, working).
    """

    def build():
        band = " ".join(f"WHEN age <= {a} THEN {i}" for i, a in enumerate(AGE_BANDS))
        rows = con.execute(
            f"""WITH p AS (
                    SELECT i.organisation_id, i.region_id, w.status_id,
                           year(w.report_date) - year(i.start_date) AS age
                    FROM intervention i JOIN water_point w ON w.wpdx_id = i.source_id
                    WHERE i.source = 'wpdx' AND i.region_id IS NOT NULL
                      AND w.status_id IN ('Yes', 'No')
                )
                SELECT organisation_id, region_id, CASE {band} ELSE {len(AGE_BANDS)} END,
                       count(*), count(*) FILTER (WHERE status_id = 'Yes')
                FROM p WHERE age >= 0 GROUP BY ALL"""
        ).fetchall()
        by_org: dict = {}
        everyone: dict = {}
        for org, region, b, n, ok in rows:
            by_org.setdefault(org, {}).setdefault(region, {})[b] = (n, ok)
            old_n, old_ok = everyone.setdefault(region, {}).get(b, (0, 0))
            everyone[region][b] = (old_n + n, old_ok + ok)
        return by_org, everyone

    return _cached("water status", build)


def _peer_estimates(con, org_id: str) -> list[dict]:
    by_org, everyone = _water_status_counts(con)
    mine = by_org.get(org_id, {})
    districts = [d for region, bands in mine.items() if (d := peer_difference(bands, everyone[region]))]
    if not districts:
        return []
    value, low, high = weighted_mean_interval([d[0] for d in districts], [d[1] for d in districts])
    points = sum(d[1] for d in districts)
    basis = (
        f"{points:,} of its water points in {len(districts)} of {len(mine)} districts. Share that had water at "
        "the last visit, minus the share among other organisations' points in the same district that were "
        f"as old when visited (age bands up to {', '.join(map(str, AGE_BANDS))} years, and older). "
    )
    basis += (
        "The interval comes from the variation between districts. "
        if len(districts) >= MIN_UNITS
        else "Too few districts for an interval. "
    )
    basis += (
        "Not corrected for water source or technology, and a status is often reported by the "
        "organisation itself, which can flatter its own points."
    )
    return [
        {"sector": "water", "level": "peers", "metric": "Points with water, against comparable points nearby",
         "value": value, "unit": "percentage points", "low": low, "high": high,
         "evidence": verdict(value, low, high, True), "higher_is_better": True,
         "n": len(districts), "n_total": len(mine), "basis": basis}
    ]  # fmt: skip


def _yearly(con, aoi_ids: list[str], indicator: str, min_periods: int) -> dict[str, dict[int, float]]:
    rows = con.execute(
        """SELECT aoi_id, year(period_start), avg(value) FROM indicator_value
           WHERE indicator = ? AND list_contains(?, aoi_id) AND value IS NOT NULL
             AND coalesce(json_extract_string(meta, '$.partial_period'), 'false') <> 'true'
           GROUP BY ALL HAVING count(value) >= ?""",
        [indicator, aoi_ids, min_periods],
    ).fetchall()
    out: dict[str, dict[int, float]] = {}
    for aoi_id, year, value in rows:
        out.setdefault(aoi_id, {})[year] = value
    return out


def _site_estimates(con, org_id: str) -> list[dict]:
    sites = con.execute(
        """SELECT id, sector, title, year(start_date) FROM intervention
           WHERE organisation_id = ? AND source <> 'wpdx' AND start_date IS NOT NULL
             AND id IN (SELECT parent_point_id FROM aoi)
           ORDER BY title""",
        [org_id],
    ).fetchall()
    out = []
    for sector, metrics in SITE_METRICS.items():
        mine = [s for s in sites if s[1] == sector]
        if not mine:
            continue
        aoi_ids = [f"{s[0]}-{kind}" for s in mine for kind in ("site", "control")]
        for indicator, label, unit, factor, better, min_periods in metrics:
            series = _yearly(con, aoi_ids, indicator, min_periods)
            rows = []
            for site_id, _, title, start_year in mine:
                e = site_effect(
                    series.get(f"{site_id}-site", {}), series.get(f"{site_id}-control", {}), start_year
                )
                if e is None:
                    continue
                e = {
                    k: v * factor if k in ("value", "low", "high") and v is not None else v
                    for k, v in e.items()
                }
                rows.append({"site_id": site_id, "name": title, "start_year": start_year, **e,
                             "evidence": verdict(e["value"], e["low"], e["high"], better)})  # fmt: skip
            if not rows:
                continue
            if len(rows) == 1:
                value, low, high = rows[0]["value"], rows[0]["low"], rows[0]["high"]
                basis = (f"One site, {rows[0]['years_before']} years before and {rows[0]['years_after']} after its "
                         "start. The interval comes from the year-to-year variation.")  # fmt: skip
            else:
                value, low, high = mean_interval([r["value"] for r in rows])
                basis = (
                    f"Average over {len(rows)} sites; the interval comes from the variation between sites."
                )
                if len(rows) < MIN_UNITS:
                    basis = f"Average over {len(rows)} sites, too few for an interval."
            out.append(
                {"sector": sector, "level": "site", "metric": label, "value": value, "unit": unit,
                 "low": low, "high": high, "evidence": verdict(value, low, high, better),
                 "higher_is_better": better, "n": len(rows), "n_total": len(mine),
                 "basis": basis + " Change at the site relative to its comparison ring, after the start "
                                  "compared with before.",
                 "sites": rows[:MAX_SITES]}
            )  # fmt: skip
    return out


def _district_estimates(con, org_id: str, districts: list[dict]) -> list[dict]:
    info = _district_info(con)
    out = []
    for sector, (indicator, label, unit, factor, better, note) in DISTRICT_METRICS.items():
        mine = [d for d in districts if d["sector"] == sector and d["first_start"] is not None]
        if not mine:
            continue
        series = _district_series(con, indicator)
        country_change: dict[tuple[str, int], float | None] = {}

        def baseline(country: str, year: int, series=series, cache=country_change) -> float | None:
            if (country, year) not in cache:
                changes = [
                    c[0]
                    for rid, s in series.items()
                    if info.get(rid, {}).get("country") == country and (c := window_change(s, year))
                ]
                cache[(country, year)] = mean(changes) if changes else None
            return cache[(country, year)]

        excess, shared_ha = [], 0.0
        for d in mine:
            year = d["first_start"].year
            change = window_change(series.get(d["region_id"], {}), year)
            base = baseline(d["country"], year)
            if change is None or base is None:
                continue
            excess.append((change[0] - base) * factor)
            if sector == "forest":
                forest_ha = info[d["region_id"]]["forest_2000_ha"] or 0
                shared_ha += d["share"] * -(change[0] - base) / 100 * forest_ha * change[1]
        if not excess:
            continue
        value, low, high = mean_interval(excess)
        basis = (f"{len(excess)} of {len(mine)} districts with located activities and enough years of data. "
                 f"Change from the {YEARS_BEFORE} years before the first start there to the years after "
                 f"(up to {YEARS_AFTER}), minus the average change of all districts in the same country.")  # fmt: skip
        if len(excess) < MIN_UNITS:
            basis += " Too few districts for an interval."
        if note:
            basis += " " + note
        out.append(
            {"sector": sector, "level": "district", "metric": label, "value": value, "unit": unit,
             "low": low, "high": high, "evidence": verdict(value, low, high, better),
             "higher_is_better": better, "n": len(excess), "n_total": len(mine), "basis": basis}
        )  # fmt: skip
        if sector == "forest":
            out.append(
                {"sector": sector, "level": "district", "metric": "Avoided forest loss, the organisation's share",
                 "value": shared_ha, "unit": "ha", "low": None, "high": None,
                 "evidence": verdict(value, low, high, better), "higher_is_better": True,
                 "n": len(excess), "n_total": len(mine),
                 "basis": "The district result above in hectares, divided between the organisations active in "
                          "each district by the sharing rule (by budget where all report one, otherwise equally). "
                          "A share is not evidence of who caused what."}
            )  # fmt: skip
    return out


def organisation_profile(con, org_id: str) -> dict | None:
    org = con.execute("SELECT id, name, org_type, source FROM organisation WHERE id = ?", [org_id]).fetchone()
    if org is None:
        return None
    norm = re.sub(r"[^a-z0-9]+", " ", org[1].lower()).strip()
    same_name = con.execute(
        """SELECT id, name FROM organisation
           WHERE id <> ? AND trim(regexp_replace(lower(name), '[^a-z0-9]+', ' ', 'g')) = ? LIMIT 10""",
        [org_id, norm],
    ).fetchall()

    projects = _projects(con, org_id)
    districts = [
        dict(zip(("sector", "region_id", "name", "country", "activities", "budget_usd", "share",
                  "share_method", "first_start", "last_end"), r, strict=True))
        for r in con.execute(
            """SELECT s.sector, s.region_id, r.name, r.country, s.n_activities, s.budget_usd, s.share,
                      s.share_method, s.first_start, s.last_end
               FROM region_sector_org s JOIN region r ON r.id = s.region_id
               WHERE s.organisation_id = ? ORDER BY s.sector, s.n_activities DESC, r.name""",
            [org_id],
        ).fetchall()
    ]  # fmt: skip
    outputs, water = _output_estimates(con, org_id)
    estimates = (
        outputs
        + _peer_estimates(con, org_id)
        + _site_estimates(con, org_id)
        + _district_estimates(con, org_id, districts)
    )

    years = [p[k].year for p in projects for k in ("start_date", "end_date") if p[k]]
    if water and water["first_install_year"]:
        years += [water["first_install_year"], water["last_install_year"]]
    budgets = [p["budget_usd"] for p in projects if p["budget_usd"]]
    return {
        "organisation": {
            "id": org[0],
            "name": org[1],
            "org_type": org[2],
            "source": org[3],
            "same_name": [{"id": i, "name": n} for i, n in same_name],
        },
        "summary": {
            "activities": len(projects),
            "water_points": water["total"] if water else 0,
            "sectors": sorted({s for p in projects for s in p["sectors"]} | ({"water"} if water else set())),
            "countries": sorted(
                {c for p in projects for c in p["countries"]} | {d["country"] for d in districts}
            ),
            "districts": len({d["region_id"] for d in districts}),
            "budget_usd": sum(budgets) if budgets else None,
            "activities_with_budget": len(budgets),
            "first_year": min(years) if years else None,
            "last_year": max(years) if years else None,
        },
        "estimates": json.loads(json.dumps(estimates, default=str)),
        "projects": projects[:MAX_PROJECTS],
        "districts": districts,
    }


def impact_estimates(con, org_id: str) -> list[dict]:
    """The estimates of an organisation that carry a verdict: everything but registry counts."""
    profile = _cached(("profile", org_id), lambda: organisation_profile(con, org_id))
    return [e for e in profile["estimates"] if e["level"] != "output"] if profile else []
