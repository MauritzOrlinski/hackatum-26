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
from datetime import date
from math import expm1, log1p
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
INDICATORS = (
    "water", "forest", "energy", "health_access", "relative_wealth",
    "literacy", "under_five_mortality", "clean_cooking", "basic_sanitation",
)
MODES = ("change", "wellbeing")  # what the outcome layer shows
# How a district's value becomes its strength on the map:
#   relative  its rank among all districts: half of them are always "above the median",
#             however little changed, and the best district is full strength by definition
#   absolute  the size of the measure itself (strength): little change shows as little
SCALES = ("relative", "absolute")
STRENGTH_TOP = 0.95  # the value that is full strength; beyond it everything is "full"
STRENGTH_BOTTOM = 0.05  # for levels, the value that is no strength
STEEPNESS = 3.0  # of the exponential scale: half-way to the top shows as 18 %, not 50 %
# How much each measured change counts on the absolute scale, by how well it is measured:
# night lights and forest loss are yearly series for every district; the water figure
# compares different points visited in the two windows, so it counts half.
SECTOR_WEIGHTS = {"water": 0.5, "forest": 1.0, "energy": 1.0}
# On the absolute scale the national indicators scale a district's own measurement up or
# down by at most this share. Averaged in like the ranks, a country-wide gain in sanitation
# or child survival would paint every district of a country that measured no change of its own.
NATIONAL_SWING = 0.25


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


# National indicators (adult literacy, under-five mortality, clean cooking, basic sanitation)
# exist once per country. In a score each of them counts a quarter of a local measurement,
# so that the four together weigh as much as one: with full weight, four numbers that are
# the same in every district of a country would turn the map into a map of countries.
NATIONAL_WEIGHT = 0.25


def strength(values: dict[str, float], bottom: float | None = None) -> dict[str, float]:
    """Each key's value on an absolute, exponential scale from 0 to 1 (higher is better).

    0 is `bottom` (for a change: 0, no improvement; for a level, when None: the value of the
    lowest twentieth), 1 is the value of the best twentieth, so a few extreme districts do
    not set the scale. In between the scale is exponential (STEEPNESS): small values stay
    faint and the large ones stand out, unlike a rank, which spreads everything evenly.
    """
    if len(values) < MIN_DISTRICTS:
        return {}
    ordered = sorted(values.values())
    top = ordered[int(STRENGTH_TOP * (len(ordered) - 1))]
    if bottom is None:
        bottom = ordered[int(STRENGTH_BOTTOM * (len(ordered) - 1))]
    if top <= bottom:
        return {}
    return {
        k: expm1(STEEPNESS * min(1.0, max(0.0, (v - bottom) / (top - bottom)))) / expm1(STEEPNESS)
        for k, v in values.items()
    }


NATIONAL_LOWER_IS_BETTER = {"under_five_mortality"}


def _national_series() -> dict[str, dict[str, list[dict]]]:
    """indicator -> country -> observations [{year, value}], oldest first."""
    out = {"literacy": literacy.snapshot()["countries"]}
    for indicator in national.INDICATORS:
        out[indicator] = national.snapshot(indicator)["countries"]
    return out


def national_level(series: list[dict], year: int) -> float | None:
    """The latest observation, if it is at most ten years old."""
    past = [p for p in series if p["year"] <= year]
    return past[-1]["value"] if past and year - past[-1]["year"] <= national.MAX_AGE else None


def national_change(series: list[dict]) -> float | None:
    """Mean of the observations in the recent window minus the mean of those in the earlier
    one. One observation in each is enough: literacy is surveyed every few years only."""
    recent = [p["value"] for p in series if p["year"] in RECENT]
    earlier = [p["value"] for p in series if p["year"] in EARLIER]
    return mean(recent) - mean(earlier) if recent and earlier else None


def national_values(kind: str, year: int | None = None, indicators=None) -> list[dict[str, float]]:
    """One dict per national indicator: country -> its level today (`kind` "level") or its
    change between the windows ("change"), turned so that higher is better."""
    year = date.today().year if year is None else year
    out = []
    for indicator, by_country in _national_series().items():
        if indicators is not None and indicator not in indicators:
            continue
        sign = -1 if indicator in NATIONAL_LOWER_IS_BETTER else 1
        values = {}
        for country, series in by_country.items():
            value = national_level(series, year) if kind == "level" else national_change(series)
            if value is not None:
                values[country] = sign * value
        out.append(values)
    return out


def _per_district(by_country: dict[str, float], countries: dict[str, str]) -> dict[str, float]:
    return {r: by_country[c] for r, c in countries.items() if c in by_country}


def national_ranks(countries: dict[str, str], kind: str, year: int | None = None, indicators=None) -> list[dict[str, float]]:
    """One dict per national indicator: district -> rank of its country among the countries
    (1 = best). Countries are ranked once, so a country with many districts counts once."""
    return [_per_district(ranks(values), countries) for values in national_values(kind, year, indicators)]


def national_strengths(
    countries: dict[str, str], kind: str, year: int | None = None, indicators=None
) -> list[dict[str, float]]:
    """The same on the absolute scale: for a change, 0 is no improvement."""
    bottom = 0.0 if kind == "change" else None
    return [_per_district(strength(values, bottom), countries) for values in national_values(kind, year, indicators)]


def weighted_mean(
    local: list[tuple[float, dict[str, float]]], country_wide: list[dict[str, float]]
) -> dict[str, float]:
    """District -> weighted mean of its parts: local measurements with their own weight,
    national indicators with NATIONAL_WEIGHT. A district needs at least one local measurement:
    national figures adjust a district's score, they never make one."""
    out = {}
    for r in set().union(*(p for _, p in local)) if local else set():
        parts = [(w, p[r]) for w, p in local if r in p]
        parts += [(NATIONAL_WEIGHT, p[r]) for p in country_wide if r in p]
        out[r] = sum(w * v for w, v in parts) / sum(w for w, _ in parts)
    return out


def adjusted(local: dict[str, float], country_wide: list[dict[str, float]]) -> dict[str, float]:
    """District -> its own strength, scaled by how its country did on the national indicators:
    up to NATIONAL_SWING more where they are all at their best, as much less where they are
    all at their worst, unchanged in the middle or without any. Never above 1."""
    out = {}
    for r, value in local.items():
        national = [p[r] for p in country_wide if r in p]
        factor = 1 + NATIONAL_SWING * (2 * mean(national) - 1) if national else 1.0
        out[r] = min(1.0, value * factor)
    return out


def combine(local: list[dict[str, float]], country_wide: list[dict[str, float]]) -> dict[str, float]:
    """weighted_mean with every local measurement counting 1: what the ranks use."""
    return weighted_mean([(1.0, p) for p in local], country_wide)


def _countries(con) -> dict[str, str]:
    return impact._cached(
        "region-countries", lambda: dict(con.execute("SELECT id, country FROM region").fetchall())
    )


def sector_ranks(outcomes: dict[str, dict[str, float]]) -> list[dict[str, float]]:
    """One dict per sector: district -> rank of its change among all districts (1 = most improved)."""
    return [
        ranks({r: (1 if OUTCOMES[sector][1] else -1) * v for r, v in values.items()})
        for sector, values in outcomes.items()
    ]


def outcome_index(
    outcomes: dict[str, dict[str, float]], country_wide: list[dict[str, float]] | None = None
) -> dict[str, float]:
    """District -> how much it improved, 0 to 1: the mean rank over the sectors measured there,
    adjusted by the change in the national indicators of its country (`country_wide`)."""
    return combine(sector_ranks(outcomes), country_wide or [])


def outcome_strength(
    outcomes: dict[str, dict[str, float]], country_wide: list[dict[str, float]] | None = None
) -> dict[str, float]:
    """District -> how much it improved on the absolute scale, 0 to 1: per sector the size of
    the improvement (strength, 0 = none or worse), weighted by SECTOR_WEIGHTS, then scaled
    by the national indicators (adjusted)."""
    local = [
        (
            SECTOR_WEIGHTS[sector],
            strength({r: (1 if OUTCOMES[sector][1] else -1) * v for r, v in values.items()}, 0.0),
        )
        for sector, values in outcomes.items()
    ]
    return adjusted(weighted_mean(local, []), country_wide or [])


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


def economic_wellbeing(con, indicators=None) -> dict[str, float]:
    """District -> how well off it is today, 0 to 1: the rank of a weighted mean of ranks.

    Local measurements, weight 1 each:
    - night lights today, ranked among all districts (economic_state)
    - walking time to health care, ranked among all districts (health_access)
    - Relative Wealth Index, ranked within the country (relative_wealth)
    National indicators, weight NATIONAL_WEIGHT each, the country's rank among countries:
    - adult literacy, under-five mortality, clean cooking access, basic sanitation

    A district is scored on the parts it has. The parts are not independent (the wealth index
    is itself modelled from satellite imagery) and not on one scale: the wealth rank compares
    a district with its own country, the national ones compare countries, the other two
    compare all districts of Africa.
    """
    selected = _sectors(indicators, INDICATORS)
    local = [
        compute(con)
        for indicator, compute in (
            ("energy", economic_state), ("health_access", health_access), ("relative_wealth", relative_wealth)
        )
        if indicator in selected
    ]
    combined = combine(local, national_ranks(_countries(con), "level", indicators=selected))
    # Averages of ranks bunch up in the middle; ranking them again spreads the districts
    # evenly from 0 to 1, so that the map's "median" is the median district.
    return ranks(combined)


def wellbeing_strength(con, indicators=None) -> dict[str, float]:
    """District -> how well off it is today on the absolute scale, 0 to 1.

    Night lights and walking time enter by their size (on a log scale: a district ten times
    brighter is not ten times better off); the national indicators scale the result by
    their level (adjusted). The wealth index is left out: it only says where a district
    stands within its own country, and as a plain rank next to two exponential strengths it
    decided the picture, lighting up the best-off corner of every poor country.
    """
    selected = _sectors(indicators, INDICATORS)
    local = []
    if "energy" in selected:
        lights = strength({r: log1p(recent) for r, (_, recent) in _night_lights(con).items()})
        local.append((1.0, lights))
    if "health_access" in selected:
        minutes = con.execute(
            "SELECT region_id, value FROM region_indicator WHERE indicator = 'health_walk_min' AND value IS NOT NULL"
        ).fetchall()
        health = strength({r: -log1p(m) for r, m in minutes})
        local.append((1.0, health))
    return adjusted(
        weighted_mean(local, []), national_strengths(_countries(con), "level", indicators=selected)
    )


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


def outcome_geojson(con, sectors=None, mode: str = "change", scale: str = "relative", indicators=None) -> str:
    """Grid points on land, weighted by one of two things (`mode`):

    change     how much the chosen sectors improved from 2016-20 to 2021-25, adjusted by the
               change in the national indicators (outcome_index)
    wellbeing  how well off the district is today: night lights, walking time to health
               care, wealth and the national indicators combined (economic_wellbeing);
               sectors play no part

    `scale` chooses between the rank among all districts ("relative") and the size of the
    measure itself on an exponential scale ("absolute", see SCALES).

    Only points inside a district with a value are returned, each with the value as `w`.
    """
    sectors = _sectors(sectors)
    indicators = _sectors(indicators, INDICATORS)

    def build() -> str:
        absolute = scale == "absolute"
        if mode == "wellbeing":
            index = wellbeing_strength(con, indicators) if absolute else economic_wellbeing(con, indicators)
        else:
            outcomes = {s: v for s, v in _district_outcomes(con).items() if s in sectors and s in indicators}
            countries = _countries(con)
            if absolute:
                index = outcome_strength(outcomes, national_strengths(countries, "change", indicators=indicators))
            else:
                index = outcome_index(outcomes, national_ranks(countries, "change", indicators=indicators))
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

    return impact._cached(("heatmap-outcome", sectors, mode, scale, indicators), build)


def top_ngos(con, bbox: tuple[float, float, float, float], sectors=None, limit: int = 8) -> list[dict]:
    """The NGOs with the most located activity inside a map window (west, south, east, north).

    Counted is what the activity heat map counts: the cleaned NGO activities, and water
    points and registry sites whose organisation is typed as an NGO. Republishers of other
    people's data (AidData) are left out. "Most activity" is a count of records, not a
    measure of size or of impact: one organisation's 500 water points outrank another's
    single large programme.
    """
    from waterpoint.pipeline.iati import DATA_PUBLISHERS

    sectors = _sectors(sectors, ACTIVITY_SECTORS)
    if not sectors:
        return []
    west, south, east, north = bbox
    marks = ", ".join("?" * len(sectors))
    rows = con.execute(
        f"""WITH acts AS (
                SELECT organisation_id, map_key AS key, org_name AS name, false AS water_point
                FROM ngo_activity
                WHERE lon BETWEEN ? AND ? AND lat BETWEEN ? AND ? AND sector IN ({marks})
                  AND org_type ILIKE '%NGO%' AND organisation_id IS NOT NULL
                UNION ALL
                SELECT i.organisation_id, i.source || ':' || i.source_id, NULL, i.source = 'wpdx'
                FROM intervention i JOIN organisation o ON o.id = i.organisation_id
                WHERE i.source <> 'iati' AND o.org_type = 'ngo'
                  AND i.lon BETWEEN ? AND ? AND i.lat BETWEEN ? AND ? AND i.sector IN ({marks})
            )
            SELECT a.organisation_id, coalesce(any_value(o.name), any_value(a.name)),
                   count(DISTINCT a.key), count(DISTINCT a.key) FILTER (WHERE a.water_point)
            FROM acts a LEFT JOIN organisation o ON o.id = a.organisation_id
            GROUP BY 1 ORDER BY 3 DESC, 2 LIMIT ?""",
        [
            west,
            east,
            south,
            north,
            *sectors,
            west,
            east,
            south,
            north,
            *sectors,
            limit + len(DATA_PUBLISHERS),
        ],
    ).fetchall()
    return [
        {"id": org_id, "name": name, "activities": n, "water_points": water}
        for org_id, name, n, water in rows
        if org_id not in DATA_PUBLISHERS
    ][:limit]
