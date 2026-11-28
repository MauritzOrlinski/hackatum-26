"""WPDx loader with the portal download (`_fetch_page`) mocked out."""

import pandas as pd
import pytest

from waterpoint import config
from waterpoint.db import core as db
from waterpoint.pipeline import wpdx


def raw_row(**overrides) -> dict:
    row = {field: "" for field in wpdx.FIELDS.values()}
    row.update(
        wpdx_id="6GGJ3MM6+44G",
        lat_deg="0.0828",
        lon_deg="32.66034",
        clean_country_name="Uganda",
        install_year="2020",
        source="Living Water International",
        report_date="2020-10-26T00:00:00.000",
        status_id="Yes",
        status_clean="Non-Functional",
        is_urban="False",
        local_population="242",
    )
    row.update(overrides)
    return row


@pytest.fixture
def portal(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.duckdb")
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(wpdx, "PAGE_SIZE", 2)
    rows = [
        raw_row(),
        raw_row(wpdx_id="6GGJ0000+AAA", installer=" World Vision ", install_year="", status_id="No"),
        raw_row(wpdx_id="6GGJ0000+BBB", install_year="2040"),
        raw_row(wpdx_id="6GGJ0000+CCC", lat_deg=""),  # no coordinates -> dropped
    ]
    calls = []

    def fetch_page(country, offset):
        calls.append(offset)
        return pd.DataFrame(rows[offset : offset + wpdx.PAGE_SIZE], dtype=str)

    monkeypatch.setattr(wpdx, "_fetch_page", fetch_page)
    return calls


def test_pages_until_a_short_page_and_caches(portal):
    assert wpdx.load_wpdx("Uganda") == 3
    assert portal == [0, 2, 4]  # two full pages, then an empty one
    assert wpdx.load_wpdx("Uganda") == 3  # idempotent, served from the Parquet cache
    assert portal == [0, 2, 4]


def test_rows_are_typed_and_stored_as_reported(portal):
    wpdx.load_wpdx("Uganda")
    with db.connect(read_only=True) as con:
        rows = con.execute(
            """SELECT wpdx_id, install_year, installer, source, status_id, status_clean,
                      CAST(report_date AS TEXT), is_urban, local_population, ST_X(geom), ST_Y(geom)
               FROM water_point ORDER BY wpdx_id"""
        ).fetchall()

    assert [r[0] for r in rows] == ["6GGJ0000+AAA", "6GGJ0000+BBB", "6GGJ3MM6+44G"]
    assert rows[0][1:5] == (None, "World Vision", "Living Water International", "No")
    assert rows[1][1] == 2040  # impossible year is kept, not silently fixed
    assert rows[2][1:] == (
        2020,
        None,
        "Living Water International",
        "Yes",
        "Non-Functional",
        "2020-10-26",
        False,
        242.0,
        pytest.approx(32.66034),
        pytest.approx(0.0828),
    )


@pytest.mark.parametrize(
    ("installer", "source", "expected"),
    [
        ("Govt", "The Water Trust", "government"),  # a government installer wins
        ("World Vision", "Ministry of Water and Environment, Uganda", "ngo"),  # named builder wins
        (None, "Ministry of Water and Environment, Uganda", "government"),  # guess from reporter
        ("Other", "Ministry of Water and Environment, Uganda", "government"),
        (None, "The Water Trust", "ngo"),
        ("NGO", "Ministry of Water and Environment, Uganda", "ngo"),
        (None, "Federal Ministry of Water Resources, Nigeria", "government"),
        (None, "eSwatini (Swaziland) Department of Affairs", "government"),
        (None, "CWSA", "government"),
        ("Local Government", "WaterAid", "government"),
        (":don't know", "WaterAid", "ngo"),
    ],
)
def test_org_type_rule(installer, source, expected):
    import duckdb

    sql = f"SELECT {wpdx.ORG_TYPE_SQL} FROM (SELECT ? AS installer, ? AS source)"
    assert duckdb.execute(sql, [installer, source]).fetchone()[0] == expected
