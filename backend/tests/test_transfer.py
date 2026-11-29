"""Carrying analysed sites to another database without replacing it."""

from datetime import date

from waterpoint import config
from waterpoint.db import core as db
from waterpoint.pipeline import transfer
from waterpoint.providers.base import IndicatorRow

SQUARE = "POLYGON((0 0,1 0,1 1,0 1,0 0))"


def use(monkeypatch, folder):
    monkeypatch.setattr(config, "DATA_DIR", folder)
    monkeypatch.setattr(config, "DB_PATH", folder / "test.duckdb")
    db.init_db()


def test_sites_travel_and_the_other_database_keeps_what_it_had(tmp_path, monkeypatch):
    here, there = tmp_path / "here", tmp_path / "there"
    here.mkdir(), there.mkdir()

    use(monkeypatch, here)
    with db.connect() as con:
        for sector, point in (("ngo", "ngo1-a"), ("energy", "other")):
            db.upsert_aoi(con, id=f"{point}-site", name="A site", kind="site", parent_point_id=point,
                          geom_wkt=SQUARE, install_date=date(2020, 1, 1), meta={"sector": sector})  # fmt: skip
            rows = [IndicatorRow(date(2020, m, 1), date(2020, m, 28), float(m), 1.0) for m in (1, 2)]
            db.upsert_indicator_values(con, f"{point}-site", "ntl", "t", rows)
    assert transfer.export("sector:ngo", tmp_path / "out") == (1, 2)  # the energy site stays behind

    use(monkeypatch, there)
    with db.connect() as con:
        con.execute("INSERT INTO account VALUES ('u1', 'someone', 'hash', now()::TIMESTAMP)")
        con.execute(
            "INSERT INTO quote (organisation_id, rate_pct, created_at, account_id) VALUES ('N', 5, now()::TIMESTAMP, 'u1')"
        )
    assert transfer.load(tmp_path / "out", echo=lambda _: None) == (1, 2)
    assert transfer.load(tmp_path / "out", echo=lambda _: None) == (1, 2)  # again: replaced, not doubled
    with db.connect(read_only=True) as con:
        assert con.execute("SELECT id, ST_Area(geom) FROM aoi").fetchall() == [("ngo1-a-site", 1.0)]
        assert con.execute("SELECT count(*), sum(value) FROM indicator_value").fetchone() == (2, 3.0)
        assert con.execute(
            "SELECT (SELECT count(*) FROM account), (SELECT count(*) FROM quote)"
        ).fetchone() == (1, 1)
