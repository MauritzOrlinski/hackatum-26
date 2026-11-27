"""Period helpers: dry seasons and calendar months."""

from calendar import monthrange
from datetime import date


def dry_seasons(months: list[int], start: date, end: date) -> list[tuple[int, date, date]]:
    """Dry seasons overlapping [start, end] as (label_year, season_start, season_end).

    `months` is a contiguous run that may wrap the year end, e.g. [12, 1, 2].
    A wrapping season is labelled by the year it ends in: season 2020 for
    [12, 1, 2] is 2019-12-01 .. 2020-02-29.
    """
    first, last = months[0], months[-1]
    wraps = first > last
    seasons = []
    for year in range(start.year, end.year + 2):
        s = date(year - 1 if wraps else year, first, 1)
        e = date(year, last, monthrange(year, last)[1])
        if e < start or s > end:
            continue
        seasons.append((year, s, e))
    return seasons


def month_end(d: date) -> date:
    return date(d.year, d.month, monthrange(d.year, d.month)[1])


def next_month(d: date) -> date:
    return date(d.year + (d.month == 12), d.month % 12 + 1, 1)
