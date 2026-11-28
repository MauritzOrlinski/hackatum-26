import json

import pytest

from waterpoint import config, impact
from waterpoint.db import core as db
from waterpoint.pipeline.coverage import SNAPSHOTS, load, parse_mali, parse_terramatch, source_status


def test_terramatch_nonprofits_and_missing_coordinates():
    record = {
        "id": "a",
        "attributes": {
            "organisationType": "non-profit-organization",
            "country": None,
            "level0Project": ["RWA"],
            "organisationName": "Example NGO",
            "name": "Restoration",
            "lat": None,
            "long": None,
        },
    }
    payload = {
        "meta": {"indices": [{"total": 2}]},
        "data": [record, {"id": "b", "attributes": {"organisationType": "for-profit-organization"}}],
    }
    rows = parse_terramatch(payload)
    assert len(rows) == 1
    assert rows[0]["country"] == "RWA"
    assert rows[0]["lat"] is None and rows[0]["location_precision"] == "country"
    payload["meta"]["indices"][0]["total"] = 3
    with pytest.raises(ValueError, match="Incomplete"):
        parse_terramatch(payload)


def test_presence_collapses_communes_and_excludes_un():
    row = {
        "Nom Organisation": "Example NGO",
        "Type Organisation": "ONG Nat ",
        "Cluster": "EHA*",
        "Cercle": "Gao",
        "admin2Pcod": "ML0701",
    }
    rows = parse_mali([row, row, {**row, "Type Organisation": "UN"}])
    assert len(rows) == 1
    assert rows[0]["sector"] == "water"
    assert rows[0]["lat"] is None
    assert rows[0]["meta"]["evidence_kind"] == "operational_presence"
    assert "start_date" not in rows[0]


def test_import_is_repeatable_and_does_not_touch_other_sources(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "coverage.duckdb")
    db.init_db()
    snapshot = json.loads((SNAPSHOTS / "terramatch.json").read_text())
    snapshot["records"] = snapshot["records"][:2]
    with db.connect() as con:
        con.execute("INSERT INTO organisation (id,name,source) VALUES ('existing','Existing','test')")
        con.execute("""INSERT INTO intervention (id,sector,source,source_id,country,location_precision)
                       VALUES ('keep','water','test','keep','KEN','country')""")
        load(con, {"terramatch": snapshot})
        load(con, {"terramatch": snapshot})
        assert con.execute("SELECT count(*) FROM intervention").fetchone()[0] == 3
        assert (
            con.execute(
                "SELECT count(*) FROM intervention WHERE start_date IS NOT NULL OR budget_usd IS NOT NULL"
            ).fetchone()[0]
            == 0
        )
        assert source_status(con)[0]["records"] == 2
        oid = con.execute(
            "SELECT organisation_id FROM intervention WHERE source='terramatch' LIMIT 1"
        ).fetchone()[0]
        project = impact._projects(con, oid)[0]
        assert project["source_url"].startswith("https://www.terramatch.org/")
        assert project["location_note"] and project["start_date"] is None
        bad = {"retrieved_on": "2026-11-28", "records": [snapshot["records"][0], snapshot["records"][0]]}
        with pytest.raises(ValueError):
            load(con, {"terramatch": bad})
        assert con.execute("SELECT count(*) FROM intervention").fetchone()[0] == 3
