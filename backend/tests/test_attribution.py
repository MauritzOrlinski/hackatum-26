"""The budget-or-equal sharing rule (view `region_sector_org`)."""

import json

import pytest

from waterpoint import config
from waterpoint.db import core as db


@pytest.fixture
def con(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.duckdb")
    db.init_db()
    with db.connect() as con:
        yield con


def add(con, source_id, region, sector, org, budget, implementers=(), shared_by=1):
    con.execute(
        """INSERT INTO intervention (id, sector, source, source_id, organisation_id, country,
                                     location_precision, region_id, budget_usd, meta)
           VALUES (?, ?, 'iati', ?, ?, 'UGA', 'point', ?, ?, ?)""",
        [f"{source_id}:{sector}:{region}", sector, source_id, org, region, budget,
         json.dumps({"coordinate_shared_by": shared_by})],
    )  # fmt: skip
    for implementer in implementers:
        con.execute(
            "INSERT OR IGNORE INTO intervention_org VALUES ('iati', ?, ?, 'implementing')",
            [source_id, implementer],
        )


def shares(con, region, sector):
    rows = con.execute(
        "SELECT organisation_id, share_method, share FROM region_sector_org WHERE region_id = ? AND sector = ?",
        [region, sector],
    ).fetchall()
    return {org: (method, pytest.approx(share)) for org, method, share in rows}


def test_budget_shares_when_everyone_reports_a_budget(con):
    add(con, "a1", "r1", "water", "ngo-a", 300.0)
    add(con, "a2", "r1", "water", "ngo-b", 100.0)
    assert shares(con, "r1", "water") == {"ngo-a": ("budget", 0.75), "ngo-b": ("budget", 0.25)}


def test_equal_shares_as_soon_as_one_budget_is_missing(con):
    add(con, "a1", "r1", "water", "ngo-a", 300.0)
    add(con, "a2", "r1", "water", "ngo-b", None)
    assert shares(con, "r1", "water") == {"ngo-a": ("equal", 0.5), "ngo-b": ("equal", 0.5)}


def test_implementers_replace_the_reporter_and_split_the_budget(con):
    add(con, "a1", "r1", "forest", "donor", 200.0, implementers=["ngo-a", "ngo-b"])
    add(con, "a2", "r1", "forest", "ngo-a", 200.0)  # no implementer named: the reporter stands in
    assert shares(con, "r1", "forest") == {"ngo-a": ("budget", 0.75), "ngo-b": ("budget", 0.25)}


def test_sectors_and_regions_are_kept_apart_and_placeholders_dropped(con):
    add(con, "a1", "r1", "water", "ngo-a", 100.0)
    add(con, "a2", "r2", "water", "ngo-b", 100.0)
    add(con, "a3", "r1", "energy", "ngo-c", 100.0)
    add(con, "a4", "r1", "water", "ngo-hq", 900.0, shared_by=40)  # a capital-city placeholder
    assert shares(con, "r1", "water") == {"ngo-a": ("budget", 1.0)}
    assert shares(con, "r1", "energy") == {"ngo-c": ("budget", 1.0)}
