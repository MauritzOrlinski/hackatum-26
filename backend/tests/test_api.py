"""load-aois -> compute -> API, against a temporary DuckDB and a fake provider."""

import json
from datetime import date

import pytest
from fastapi.testclient import TestClient

from waterpoint import config
from waterpoint.pipeline import run
from waterpoint.providers.base import IndicatorRow

SEED = {
    "type": "FeatureCollection",
    "features": [
        {
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [33.2, 2.45]},
            "properties": {"id": "p1", "name": "Test point", "install_date": "2021-03-15"},
        }
    ],
}


class FakeProvider:
    indicator = "ntl"
    source = "fake"

    def fetch_timeseries(self, aoi_geometry, start, end):
        return [IndicatorRow(date(2024, 1, 1), date(2024, 1, 31), 0.5, 9.0)]


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.duckdb")
    seed = tmp_path / "seed.geojson"
    seed.write_text(json.dumps(SEED))
    run.load_aois(seed)
    run.load_aois(seed)  # idempotent
    monkeypatch.setattr(run, "make_provider", lambda indicator, aoi: FakeProvider())
    assert run.compute("ntl", "all", echo=lambda _: None) == "ok"

    from waterpoint.api.main import app

    with TestClient(app) as c:
        yield c


def test_health(client):
    assert client.get("/health").json() == {"status": "ok", "aois": 2, "indicator_values": 2}


def test_aois_is_a_feature_collection_of_site_and_control(client):
    fc = client.get("/aois").json()
    assert fc["type"] == "FeatureCollection"
    kinds = {f["properties"]["kind"]: f for f in fc["features"]}
    assert set(kinds) == {"site", "control"}
    assert kinds["site"]["properties"]["install_date"] == "2021-03-15"
    assert kinds["site"]["geometry"]["type"] == "Polygon"
    assert len(kinds["control"]["geometry"]["coordinates"]) == 2  # outer ring + hole


@pytest.mark.parametrize("aoi_id", ["p1-site", "p1-control", "p1"])
def test_timeseries_returns_site_and_control(client, aoi_id):
    body = client.get(f"/aois/{aoi_id}/timeseries", params={"indicator": "ntl"}).json()
    assert body["install_date"] == "2021-03-15"
    assert body["site"]["aoi_id"] == "p1-site"
    assert body["control"]["aoi_id"] == "p1-control"
    assert body["site"]["values"][0]["value"] == 0.5
    assert body["site"]["values"][0]["period_start"] == "2024-01-01"


def test_timeseries_errors(client):
    assert client.get("/aois/nope/timeseries", params={"indicator": "ntl"}).status_code == 404
    assert client.get("/aois/p1-site/timeseries", params={"indicator": "x"}).status_code == 422


def test_failed_aoi_is_logged_to_pipeline_run(client, monkeypatch):
    from waterpoint.db import core as db

    def boom(indicator, aoi):
        raise RuntimeError("no credentials")

    monkeypatch.setattr(run, "make_provider", boom)
    assert run.compute("ntl", "all", echo=lambda _: None) == "failed"
    with db.connect(read_only=True) as con:
        status, log = con.execute(
            "SELECT status, log FROM pipeline_run ORDER BY started_at DESC LIMIT 1"
        ).fetchone()
    assert status == "failed" and "no credentials" in log
