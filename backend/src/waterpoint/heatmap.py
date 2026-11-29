"""The two heat maps: where the activity is, and where measured outcomes are good.

Both combine the sectors water, forest and energy and are served as weighted points
on a regular grid, which the map blurs into a continuous surface.

- activity: located activities and sites, counted per grid cell.
- outcome:  per district, how much each sector's measurement improved from 2016-20 to
            2021-25, ranked among all districts of Africa (0 = worst change, 1 = best) and
            averaged over the sectors measured there. Every grid point inside the district
            carries that value.

The outcome is a relative index made of three different measurements, not an effect
estimate. Where the two maps overlap, activity and improvement coincide; that does
not say one caused the other.
"""

import json
from math import log1p
from statistics import mean

from waterpoint import impact, literacy, national

SECTORS = ("water", "forest", "energy")  # sectors with a measured outcome
ACTIVITY_SECTORS = (*SECTORS, "other")  # the activity layer also knows everything else
ACTIVITY_CELL_DEG = 0.1  # about 11 km
OUTCOME_CELL_DEG = 0.3  # outcomes are per district and blurred on the map; a finer grid only adds weight
AFRICA_BBOX = (-18.0, -35.0, 52.0, 38.0)  # west, south, east, north
MIN_DISTRICTS = 3  # fewer districts with a value than this cannot be ranked
MIN_WATER_POINTS = 10  # visits with a known status in each window, for a share to mean something
RECENT = range(2021, 2026)  # windows for the outcomes that are a change
EARLIER = range(2016, 2021)
MIN_YEARS = 3  # years needed in each window
# Night lights (see night_lights): what counts as light at all, and the damping of the change
LIGHT_BACKGROUND_QUANTILE = 0.10  # the darkest tenth of districts is land without lights
MIN_LIGHT = 0.05  # nW/cm2/sr above the background; below it in both windows, nothing is lit
LIGHT_DAMPING = 0.25  # change / (start + this): unrelated to how bright a district started

# sector -> (what changed from 2016-20 to 2021-25, higher is better)
OUTCOMES = {
    "water": ("share of visited water points with water, in percentage points", True),
    "forest": ("yearly forest loss, in percentage points of year-2000 forest", False),
    "energy": ("night lights, relative to where the district started (see light_change)", True),
}
MODES = ("change", "wellbeing", "literacy", *national.INDICATORS)  # what the outcome layer shows


def ranks(values: dict[str, float]) -> dict[str, float]:
    """Each key's position among the values, from 0 (lowest) to 1 (highest); ties share the lower one."""
    if len(values) < MIN_DISTRICTS:
        return {}
    ordered = sorted(values.values())
    first_index: dict[float, int] = {}
    for i, v in enumerate(ordered):
        first_index.setdefault(v, i)
    return {k: first_index[v] / (len(ordered) - 1) for k, v in values.items()}


def window_change(series: dict[int, float], relative: bool) -> float | None:
    """Mean of the recent years minus the mean of the earlier ones (in % of it if `relative`)."""
    recent = [series[y] for y in RECENT if y in series]
    earlier = [series[y] for y in EARLIER if y in series]
    if len(recent) < MIN_YEARS or len(earlier) < MIN_YEARS:
        return None
    if not relative:
        return mean(recent) - mean(earlier)
    return 100 * (mean(recent) / mean(earlier) - 1) if mean(earlier) > 0 else None


def outcome_index(outcomes: dict[str, dict[str, float]]) -> dict[str, float]:
    """District -> mean rank among all districts over the sectors measured there (1 = most improved)."""
    by_district: dict[str, list[float]] = {}
    for sector, values in outcomes.items():
        sign = 1 if OUTCOMES[sector][1] else -1
        for r, rank in ranks({r: sign * v for r, v in values.items()}).items():
            by_district.setdefault(r, []).append(rank)
    return {r: mean(rs) for r, rs in by_district.items()}


def activity_weight(counts: dict[str, int], scale: float) -> float:
    """0-1 from the counts per sector. Each sector has diminishing returns of its own,
    so 400,000 water points do not drown out a few forest projects."""
    return min(1.0, sum(log1p(n) for n in counts.values()) / scale)


def remove_background(series: dict[str, dict[int, float]]) -> dict[str, dict[int, float]]:
    """Night lights with each year's background taken off, never below zero.

    The monthly VIIRS composites carry a floor that is not light: districts without any
    lights read about 0.00 in 2016, 0.20 in 2017 and 0.30 in 2025. Left in, that floor
    looks like growth everywhere. The background of a year is the value of the darkest
    tenth of districts in that year.
    """
    by_year: dict[int, list[float]] = {}
    for values in series.values():
        for year, value in values.items():
            by_year.setdefault(year, []).append(value)
    background = {
        year: sorted(values)[int(LIGHT_BACKGROUND_QUANTILE * (len(values) - 1))]
        for year, values in by_year.items()
    }
    return {
        r: {year: max(0.0, value - background[year]) for year, value in values.items()}
        for r, values in series.items()
    }


def _window_means(series: dict[int, float]) -> tuple[float, float] | None:
    """(mean of the earlier years, mean of the recent years), or None with too few years."""
    recent = [series[y] for y in RECENT if y in series]
    earlier = [series[y] for y in EARLIER if y in series]
    if len(recent) < MIN_YEARS or len(earlier) < MIN_YEARS:
        return None
    return mean(earlier), mean(recent)


def light_change(earlier: float, recent: float) -> float:
    """Change in background-free night lights, scaled so that it depends neither on how
    bright a district started nor on its size.

    Plain percent rewards districts that started dark, plain difference rewards cities;
    dividing by the start plus LIGHT_DAMPING sits between the two (the constant was chosen
    so that the result is uncorrelated with the starting brightness across Africa). A
    district without detectable light in both windows has not changed: 0.
    """
    if earlier < MIN_LIGHT and recent < MIN_LIGHT:
        return 0.0
    return (recent - earlier) / (earlier + LIGHT_DAMPING)


def _night_lights(con) -> dict[str, tuple[float, float]]:
    """District -> (earlier, recent) mean of background-free night lights."""
    series = remove_background(impact._district_series(con, "ntl_mean"))
    return {r: means for r, s in series.items() if (means := _window_means(s))}


def economic_state(con) -> dict[str, float]:
    """District -> rank of its current night-light brightness (2021-25) among all districts,
    0 = darkest, 1 = brightest. Night lights stand in for economic activity; they say
    nothing about how income is spread."""
    return ranks({r: recent for r, (_, recent) in _night_lights(con).items()})


def relative_wealth(con) -> dict[str, float]:
    """District -> rank of its Relative Wealth Index among the districts of the same
    country, 0 = poorest, 1 = wealthiest.

    Ranked within the country because the index itself is only relative within a country:
    its values must not be compared across borders. It is a model trained on surveys and
    satellite imagery, so it is not independent of the night lights.
    """
    rows = con.execute(
        """SELECT r.id, r.country, i.value FROM region_indicator i JOIN region r ON r.id = i.region_id
           WHERE i.indicator = 'rwi' AND i.value IS NOT NULL"""
    ).fetchall()
    by_country: dict[str, dict[str, float]] = {}
    for region_id, country, value in rows:
        by_country.setdefault(country, {})[region_id] = value
    return {r: rank for values in by_country.values() for r, rank in ranks(values).items()}


def health_access(con) -> dict[str, float]:
    """District -> rank of its walking time to the nearest hospital or clinic among all
    districts, 0 = longest walk, 1 = shortest. From a model of travel times for 2019
    (Malaria Atlas Project), averaged over the district's area, not over where people live."""
    rows = con.execute(
        "SELECT region_id, value FROM region_indicator WHERE indicator = 'health_walk_min' AND value IS NOT NULL"
    ).fetchall()
    return ranks({region_id: -minutes for region_id, minutes in rows})


def economic_wellbeing(con) -> dict[str, float]:
    """District -> how well off it is today, 0 to 1: the rank of the mean of up to three ranks.

    - night lights today, ranked among all districts (economic_state)
    - walking time to health care, ranked among all districts (health_access)
    - Relative Wealth Index, ranked within the country (relative_wealth)

    National literacy, child mortality and clean cooking are displayed separately
    and do not contribute to this score.
    A district is scored on the parts it has. The three are not independent: the wealth
    index is itself modelled from satellite imagery. And they are not on one scale: the
    wealth rank compares a district with its own country, the other two with all of Africa.
    """
    parts = (economic_state(con), health_access(con), relative_wealth(con))
    districts = set().union(*parts)
    combined = {r: mean(part[r] for part in parts if r in part) for r in districts}
    # Averages of ranks bunch up in the middle; ranking them again spreads the districts
    # evenly from 0 to 1, so that the map's "median" is the median district.
    return ranks(combined)


def _district_outcomes(con) -> dict[str, dict[str, float]]:
    """sector -> district -> change from the earlier to the recent window.

    Water has no time series: each point carries the status of its last visit only. Its
    change compares the points visited in the recent years with those visited in the
    earlier years, which are different points, and few districts have enough of both.
    """
    recent, earlier = (
        f"year(w.report_date) BETWEEN {years[0]} AND {years[-1]}" for years in (RECENT, EARLIER)
    )
    water = con.execute(
        f"""SELECT i.region_id,
                   100.0 * count(*) FILTER (WHERE w.status_id = 'Yes' AND {recent})
                         / count(*) FILTER (WHERE {recent})
                 - 100.0 * count(*) FILTER (WHERE w.status_id = 'Yes' AND {earlier})
                         / count(*) FILTER (WHERE {earlier})
            FROM intervention i JOIN water_point w ON w.wpdx_id = i.source_id
            WHERE i.source = 'wpdx' AND i.region_id IS NOT NULL AND w.status_id IN ('Yes', 'No')
            GROUP BY 1
            HAVING count(*) FILTER (WHERE {recent}) >= {MIN_WATER_POINTS}
               AND count(*) FILTER (WHERE {earlier}) >= {MIN_WATER_POINTS}"""
    ).fetchall()
    forest = {
        r: change
        for r, series in impact._district_series(con, "forest_loss_rate").items()
        if (change := window_change(series, relative=False)) is not None
    }
    energy = {r: light_change(*means) for r, means in _night_lights(con).items()}
    return {"water": dict(water), "forest": forest, "energy": energy}


def _points(rows) -> str:
    """GeoJSON points with a weight `w` from (lon, lat, weight) rows."""
    features = [
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [round(float(lon), 3), round(float(lat), 3)]},
         "properties": {"w": round(w, 3)}}
        for lon, lat, w in rows
    ]  # fmt: skip
    return json.dumps({"type": "FeatureCollection", "features": features}, separators=(",", ":"))


def _sectors(sectors, known=SECTORS) -> tuple[str, ...]:
    """The known sectors among `sectors`, in the fixed order; all of them for None."""
    return known if sectors is None else tuple(s for s in known if s in sectors)


def activity_geojson(con, sectors=None, orgs=()) -> str:
    """Grid cells with located activity, optionally of some sectors or organisations only.

    Counted are the site registries (water points, forest projects, mini-grids) and the
    cleaned NGO activity dataset (`ngo_activity`). The older IATI rows in `intervention`
    are the same activities from another access point and are left out, as are places
    shared by 25+ activities, which are placeholders. An organisation counts for an
    activity whatever its role on it. The busiest cells of what is selected are always
    "full", so a single organisation is not invisible next to everyone.
    """
    sectors, orgs = _sectors(sectors, ACTIVITY_SECTORS), tuple(orgs)

    def build() -> str:
        if not sectors:
            return _points([])
        cell = ACTIVITY_CELL_DEG
        sector_marks = ", ".join("?" * len(sectors))
        org_marks = ", ".join("?" * len(orgs))
        registry_orgs = f"""AND (organisation_id IN ({org_marks}) OR (source, source_id) IN (
                                SELECT source, source_id FROM intervention_org
                                WHERE organisation_id IN ({org_marks})))"""
        rows = con.execute(
            f"""WITH located AS (
                    SELECT lon, lat, sector, source || ':' || source_id AS key FROM intervention
                    WHERE lat IS NOT NULL AND location_precision <> 'country' AND source <> 'iati'
                      AND sector IN ({sector_marks})
                      AND coalesce(TRY_CAST(json_extract(meta, '$.coordinate_shared_by') AS INTEGER), 1) < 25
                      {registry_orgs if orgs else ""}
                    UNION ALL
                    SELECT lon, lat, sector, map_key FROM ngo_activity
                    WHERE sector IN ({sector_marks})
                      {f"AND organisation_id IN ({org_marks})" if orgs else ""}
                )
                SELECT round(lon / {cell}) * {cell}, round(lat / {cell}) * {cell}, sector, count(DISTINCT key)
                FROM located GROUP BY ALL""",
            [*sectors, *orgs, *orgs, *sectors, *orgs],
        ).fetchall()
        cells: dict[tuple[float, float], dict[str, int]] = {}
        for lon, lat, sector, n in rows:
            cells.setdefault((lon, lat), {})[sector] = n
        if not cells:
            return _points([])
        raw = sorted(sum(log1p(n) for n in c.values()) for c in cells.values())
        scale = raw[int(0.99 * (len(raw) - 1))]  # the busiest 1 % of cells are all "full"
        return _points((lon, lat, activity_weight(c, scale)) for (lon, lat), c in cells.items())

    # searches for organisations are too many to keep; they take a fraction of a second
    return build() if orgs else impact._cached(("heatmap-activity", sectors), build)


def _unit_condition(con) -> str:
    """SQL condition on `region r` for the units of the map: districts, and provinces in
    the countries that have no district boundaries (Libya, Mauritius)."""

    def build() -> str:
        rows = con.execute(
            "SELECT DISTINCT country FROM region WHERE country NOT IN (SELECT country FROM region WHERE level = 2)"
        ).fetchall()
        provinces = ", ".join(f"'{c}'" for (c,) in rows) or "''"
        return f"(r.level = 2 OR (r.level = 1 AND r.country IN ({provinces})))"

    return impact._cached("map-units", build)


def outcome_geojson(con, sectors=None, mode: str = "change") -> str:
    """Grid points on land, weighted by one of two things (`mode`):

    change     how much the chosen sectors improved from 2016-20 to 2021-25 (outcome_index)
    wellbeing  how well off the district is today: night lights, walking time to health
               care and wealth combined (economic_wellbeing); sectors play no part

    Only points inside a district with a value are returned, each with the value as `w`.
    """
    # national indicators: filled countries, built once per database version
    if mode in national.INDICATORS:
        return impact._cached(("national-map", mode), lambda: national.map_geojson(con, mode))
    if mode == "literacy":
        return impact._cached(("national-map", mode), lambda: literacy.map_geojson(con))
    sectors = _sectors(sectors)

    def build() -> str:
        if mode == "wellbeing":
            index = economic_wellbeing(con)
        else:
            outcomes = _district_outcomes(con)
            index = outcome_index({s: outcomes[s] for s in sectors})
        west, south, east, north = AFRICA_BBOX
        cell = OUTCOME_CELL_DEG
        # every grid point inside a province or district, with its district if it has one
        grid = con.execute(
            f"""WITH g AS (SELECT {west} + {cell} * i AS x, {south} + {cell} * j AS y
                           FROM range({int((east - west) / cell) + 1}) a(i),
                                range({int((north - south) / cell) + 1}) b(j))
                SELECT g.x, g.y, max(r.id) FILTER (WHERE {_unit_condition(con)}) AS unit
                FROM g JOIN region r ON ST_Contains(r.geom, ST_Point(g.x, g.y))
                GROUP BY g.x, g.y
                -- a point in a province but in no district lies in a sliver between the two
                -- boundary files; the blur of its neighbours covers it
                HAVING unit IS NOT NULL"""
        ).fetchall()
        return _points((x, y, index[r]) for x, y, r in grid if r in index)

    return impact._cached(("heatmap-outcome", sectors, mode), build)
