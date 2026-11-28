"""load-aois -> compute -> API, against a temporary DuckDB and a fake provider."""

import json
from datetime import date

import pytest
from fastapi.testclient import TestClient

from waterpoint import config
from waterpoint.db import core as db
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

    with db.connect() as con:
        con.execute(
            """INSERT INTO water_point (wpdx_id, lat, lon, install_year, source, status_id, geom,
                                        dataset, loaded_at)
               VALUES ('6GGJ3MM6+44G', 0.0828, 32.66034, 2020, 'Living Water International', 'Yes',
                       ST_Point(32.66034, 0.0828), 'test', now()::TIMESTAMP)"""
        )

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
    def boom(indicator, aoi):
        raise RuntimeError("no credentials")

    monkeypatch.setattr(run, "make_provider", boom)
    assert run.compute("ntl", "all", echo=lambda _: None) == "failed"
    with db.connect(read_only=True) as con:
        status, log = con.execute(
            "SELECT status, log FROM pipeline_run ORDER BY started_at DESC LIMIT 1"
        ).fetchone()
    assert status == "failed" and "no credentials" in log


def test_water_points_slim_geojson_and_detail(client):
    res = client.get("/api/water-points")  # same routes are served under /api
    assert res.headers["content-type"].startswith("application/geo+json")
    assert res.json()["features"] == [
        {
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [32.66034, 0.0828]},
            "properties": {
                "id": "6GGJ3MM6+44G",
                "status_id": "Yes",
                "install_year": 2020,
                "org_type": "ngo",
            },
        }
    ]

    detail = client.get("/water-points/6GGJ3MM6%2B44G").json()  # '+' must be URL-encoded
    assert detail["source"] == "Living Water International"
    assert detail["installer"] is None
    assert client.get("/water-points/nope").status_code == 404


def test_real_water_point_becomes_site_and_control_and_can_be_removed(client):
    assert run.add_water_points(["6GGJ3MM6+44G"]) == 1
    assert run.add_water_points(["6GGJ3MM6+44G"]) == 1  # idempotent

    body = client.get("/aois/6GGJ3MM6%2B44G/timeseries", params={"indicator": "ntl"}).json()
    assert body["site"]["aoi_id"] == "6GGJ3MM6+44G-site"
    assert body["control"]["aoi_id"] == "6GGJ3MM6+44G-control"
    assert (body["install_date"], body["install_date_precision"]) == ("2020-07-01", "year")
    assert body["name"].endswith("(Living Water International)")

    assert run.remove_points(["p1"]) == 2  # the seed point from the fixture
    assert client.get("/health").json() == {"status": "ok", "aois": 2, "indicator_values": 0}
    with pytest.raises(ValueError, match="no water point"):
        run.add_water_points(["nope"])


def test_region_at_returns_indicators_and_shared_organisations(client):
    with db.connect() as con:
        con.execute(
            """INSERT INTO region VALUES ('r1', 'UGA', 2, 'Testshire',
                   ST_GeomFromText('POLYGON((33 2, 34 2, 34 3, 33 3, 33 2))'), 'test')"""
        )
        con.execute("INSERT INTO organisation VALUES ('ngo-a', 'NGO A', 'ngo', '21', 'test')")
        con.execute(
            """INSERT INTO intervention (id, sector, source, source_id, organisation_id, country,
                                         location_precision, region_id, budget_usd)
               VALUES ('i1', 'forest', 'test', 's1', 'ngo-a', 'UGA', 'point', 'r1', 500)"""
        )
        con.execute(
            "INSERT INTO region_indicator VALUES ('r1', 'forest_loss_ha', '2020-01-01', '2020-12-31', 12.5, 't', now()::TIMESTAMP)"
        )

    body = client.get("/regions/at", params={"lon": 33.2, "lat": 2.45}).json()
    assert body["region"] == {"id": "r1", "country": "UGA", "name": "Testshire"}
    assert body["indicators"] == {"forest_loss_ha": [{"year": 2020, "value": 12.5}]}
    assert body["located_interventions"] == {"forest": 1}
    org = body["organisations"][0]
    assert (org["name"], org["sector"], org["share"], org["share_method"]) == (
        "NGO A",
        "forest",
        1.0,
        "budget",
    )
    assert client.get("/regions/at", params={"lon": 0, "lat": 0}).status_code == 404


@pytest.mark.parametrize("mode", ["under_five_mortality", "clean_cooking", "basic_sanitation"])
def test_national_outcome_endpoint(client, mode):
    with db.connect() as con:
        con.execute(
            """INSERT INTO region (id, country, name, level, source, geom)
               VALUES ('test-UGA', 'UGA', 'Test province', 1, 'test',
                       ST_GeomFromText('POLYGON((32 0,33 0,33 1,32 1,32 0))'))"""
        )
    response = client.get('/heatmap/outcome', params={'mode': mode})
    assert response.status_code == 200
    features = response.json()['features']
    assert len(features) == 1
    assert features[0]['properties']['country'] == 'UGA'
    assert features[0]['properties']['value'] is not None
    assert features[0]['properties']['year'] == 2024
